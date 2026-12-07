#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LT05 · 两路并发抢同一鼓渗透脚本。

用法：
  # 服务层两路并发（pytest test_lt05_crpenrace.py::test_04 调用）
  python scripts/lt05_crpen_race.py --mode service --drum DRUM-SCRIPT-08 --chrome 12.0

  # HTTP 双终端（先起 backend：LEATHERTAN_DATA=/tmp/lt-smoke python -m main）
  python scripts/lt05_crpen_race.py --mode http --base http://127.0.0.1:14604 \
      --username dispatcher --password leathertan --drum DRUM-HTTP-RACE --chrome 12.0

  # 仅对账
  python scripts/lt05_crpen_race.py --reconcile-only --data /tmp/lt-race-data

最后一行 stdout 为机读 JSON；争用守卫成立时退出码 0（成功 1 / 拒绝 1 / 主表 1 / 边 1）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.request
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _setup_db(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["LEATHERTAN_DATA"] = str(data_dir)
    import db  # noqa: E402
    db.DATA = data_dir
    db.DB_PATH = data_dir / "leathertan.sqlite3"
    db.ensure_db()


def _counts(drum_no: str) -> dict[str, int]:
    import db  # noqa: E402
    with db.connect() as conn:
        main_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM neutral_retan WHERE drum_no=?", (drum_no,)
        ).fetchone()["c"]
        edge_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM cr_pen_edge WHERE drum_no=?", (drum_no,)
        ).fetchone()["c"]
        wish_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM neut_wish WHERE drum_no=?", (drum_no,)
        ).fetchone()["c"]
        shadow_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM cr_pen_shadow WHERE drum_no=?", (drum_no,)
        ).fetchone()["c"]
        reading_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM tan_drum WHERE drum_no=?", (drum_no,)
        ).fetchone()["c"]
    return {"main_rows": main_rows, "edge_rows": edge_rows,
            "wish_rows": wish_rows, "shadow_rows": shadow_rows,
            "reading_rows": reading_rows}


def run_service(args: argparse.Namespace) -> dict:
    data_dir = Path(args.data or os.environ.get("LEATHERTAN_DATA") or "/tmp/lt05-crpen-race")
    _setup_db(data_dir)
    from services import drums_svc, neuts_svc, crpen_ledger  # noqa: E402

    drums_svc.create_item({
        "drum_no": args.drum, "hide_lot": f"HIDE-{args.drum}",
        "chrome_pct": args.chrome, "status": "进行中", "note": "并发脚本夹具",
    }, "race-seeder")

    workers = max(2, int(args.workers))
    barrier = threading.Barrier(workers)
    outcomes: list[dict] = []
    lock = threading.Lock()

    def worker(idx: int) -> None:
        barrier.wait()
        try:
            res = neuts_svc.post_penetration({
                "neut_no": f"NEUT-RACE-{uuid.uuid4().hex[:8].upper()}-{idx}",
                "drum_no": args.drum,
                "retan_pct": 3.0 + idx * 0.05,
                "form": "A",
                "note": f"并发抢鼓工{idx}",
            }, actor=f"race-worker-{idx}")
            with lock:
                outcomes.append({"idx": idx, "ok": True, "outcome": res.get("outcome")})
        except Exception as exc:  # 争用败方
            with lock:
                outcomes.append({"idx": idx, "ok": False,
                                 "error": str(exc),
                                 "code": getattr(exc, "code", type(exc).__name__)})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    counts = _counts(args.drum)
    report = crpen_ledger.reconcile()
    success = sum(1 for o in outcomes if o["ok"])
    rejected = sum(1 for o in outcomes if not o["ok"])
    return {
        "mode": "service",
        "drum": args.drum,
        "workers": workers,
        "success": success,
        "rejected": rejected,
        "outcomes": outcomes,
        **counts,
        "reconcile": {"ok": report["ok"], "drift": report["drift"],
                       "promoted_shadows": report["promoted_shadows"],
                       "counts": report["counts"]},
        "data_dir": str(data_dir),
    }


def _http_json(url: str, payload: dict | None = None, token: str | None = None,
               method: str | None = None) -> tuple[int, dict]:
    data = None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Leathertan-Token"] = token
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        method = method or "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        except Exception:
            return exc.code, {"error": str(exc)}


def run_http(args: argparse.Namespace) -> dict:
    base = args.base.rstrip("/")
    st, login = _http_json(f"{base}/api/login",
                           {"username": args.username, "password": args.password})
    if st != 200 or not login.get("token"):
        raise SystemExit(f"登录失败: {st} {login}")
    token = login["token"]

    # 确保读点达标（走 HTTP 转鼓写口；若鼓号已存在低读点，追加达标读点）
    st, _ = _http_json(f"{base}/api/drums", {
        "drum_no": args.drum, "hide_lot": f"HIDE-{args.drum}",
        "chrome_pct": args.chrome, "status": "进行中", "note": "并发脚本HTTP夹具",
    }, token=token)
    if st != 200:
        raise SystemExit(f"转鼓读点夹具失败: {st}")

    barrier = threading.Barrier(2)
    outcomes: list[dict] = []
    lock = threading.Lock()

    def terminal(idx: int) -> None:
        barrier.wait()
        code, body = _http_json(f"{base}/api/neuts/penetrate", {
            "neut_no": f"NEUT-HTTP-{uuid.uuid4().hex[:8].upper()}-{idx}",
            "drum_no": args.drum, "retan_pct": 3.2, "form": "A",
        }, token=token)
        with lock:
            outcomes.append({"terminal": idx, "status": code,
                             "code": body.get("code"), "error": body.get("error")})

    threads = [threading.Thread(target=terminal, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    st, recon = _http_json(f"{base}/api/crpen/reconcile", token=token, method="GET")
    statuses = sorted(o["status"] for o in outcomes)
    return {
        "mode": "http", "base": base, "drum": args.drum,
        "statuses": statuses, "outcomes": outcomes,
        "reconcile_status": st,
        "reconcile_ok": recon.get("ok"), "drift": recon.get("drift"),
        "counts": recon.get("counts"),
    }


def run_reconcile_only(args: argparse.Namespace) -> dict:
    data_dir = Path(args.data or os.environ.get("LEATHERTAN_DATA") or "/data")
    _setup_db(data_dir)
    from services import crpen_ledger
    return crpen_ledger.reconcile(repair=bool(args.repair))


def main() -> int:
    ap = argparse.ArgumentParser(description="LT05 同鼓渗透两路并发争用脚本")
    ap.add_argument("--mode", choices=["service", "http"], default="service")
    ap.add_argument("--data", default="", help="sqlite 数据目录（service 模式）")
    ap.add_argument("--drum", default="DRUM-RACE-09")
    ap.add_argument("--chrome", type=float, default=12.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--base", default="http://127.0.0.1:14604")
    ap.add_argument("--username", default="dispatcher")
    ap.add_argument("--password", default="leathertan")
    ap.add_argument("--reconcile-only", action="store_true")
    ap.add_argument("--repair", action="store_true")
    args = ap.parse_args()

    if args.reconcile_only:
        report = run_reconcile_only(args)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report.get("ok") else 2
    if args.mode == "http":
        report = run_http(args)
        ok = report["statuses"] == [200, 400] or report["statuses"] == [200, 409]
        print(json.dumps(report, ensure_ascii=False))
        return 0 if ok else 1
    report = run_service(args)
    print(json.dumps(report, ensure_ascii=False))
    ok = (report["success"] == 1 and report["rejected"] == report["workers"] - 1
          and report["main_rows"] == 1 and report["edge_rows"] == 1
          and report["reconcile"]["ok"])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
