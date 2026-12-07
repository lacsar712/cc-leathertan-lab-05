# -*- coding: utf-8 -*-
"""LT05 红源 C · test_lt05_crpenrace.py

工单口径（争用 + 双写对账）：
  两个中和工（双终端/两路并发脚本）抢同一鼓号落渗透，
  渗透主表与渗透边都只能留一笔；靠 SQLite 立即事务 + 鼓号唯一索引兜底，
  与铬阈值表解耦——“半修只拧阈值表”不可能顺带救绿争用红。
  铬指针 tan_drum 与渗透边 cr_pen_edge 跨表双写，须有对账联查：
  主表/边/指针三方一致，漂移可报告、可修复。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from lt05_support import (
    BACKEND_DIR,
    REPO_ROOT,
    call_api,
    login_headers,
    lt_db,  # noqa: F401
    set_drum_reading,
)

RACE_DRUM = "DRUM-RACE-09"
RACE_CHROME = 12.0


def _count_drum(drum_no: str, table: str, col: str = "drum_no") -> int:
    from db import connect
    with connect() as conn:
        return conn.execute(
            f"SELECT COUNT(*) AS c FROM {table} WHERE {col}=?", (drum_no,)
        ).fetchone()["c"]


def _run_two_threads(target, workers: int = 2):
    barrier = threading.Barrier(workers)
    results: list = []
    errors: list = []

    def worker(idx: int):
        barrier.wait()
        try:
            results.append((idx, target(idx)))
        except Exception as exc:  # 争用失败方
            errors.append((idx, exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(not t.is_alive() for t in threads), "并发线程超时未结束"
    return results, errors


# ---------------------------------------------------------------------------
# 1. 服务层两路并发抢同一鼓：只留一笔
# ---------------------------------------------------------------------------
def test_01_two_workers_race_same_drum_only_one_formal_row(lt_db):
    set_drum_reading(RACE_DRUM, "HIDE-RACE-09", RACE_CHROME)
    from services import neuts_svc
    from services.crpen_ledger import PenetrationConflict

    def post(idx: int):
        return neuts_svc.post_penetration(
            {
                "neut_no": f"NEUT-RACE-{idx}",
                "drum_no": RACE_DRUM,
                "retan_pct": 3.5 + idx * 0.1,
                "form": "A",
                "note": f"抢鼓工{idx}",
            },
            actor=f"race-worker-{idx}",
        )

    results, errors = _run_two_threads(post)
    assert len(results) == 1, f"应有且仅有一个成功，实际成功 {len(results)}"
    assert len(errors) == 1, f"应有一个争用失败，实际错误 {len(errors)}"
    _idx, exc = errors[0]
    assert isinstance(exc, PenetrationConflict), f"失败方应为争用冲突，实际 {type(exc)}: {exc}"
    assert getattr(exc, "code", "") == "DRUM_PEN_EXISTS"

    assert _count_drum(RACE_DRUM, "neutral_retan") == 1
    assert _count_drum(RACE_DRUM, "cr_pen_edge") == 1
    # 唯一留下的那笔来自成功方，票/行齐全
    edge_row = None
    from db import connect
    with connect() as conn:
        edge_row = dict(conn.execute(
            "SELECT * FROM cr_pen_edge WHERE drum_no=?", (RACE_DRUM,)
        ).fetchone())
    assert edge_row["source"] == "direct"
    assert edge_row["chrome_at_post"] == RACE_CHROME


# ---------------------------------------------------------------------------
# 2. 反“半修只拧阈值表”：把门槛拧到 0，争用仍必须只留一笔
#    （配色绿可能被阈值松动带过，但争用红由唯一事务/索引独立救绿）
# ---------------------------------------------------------------------------
def test_02_threshold_tweak_alone_cannot_fix_race(lt_db, monkeypatch):
    from services import cr_gate, neuts_svc
    monkeypatch.setattr(cr_gate, "CR_MIN_PCT", 0.0)
    lowish = "DRUM-RACE-10"
    set_drum_reading(lowish, "HIDE-RACE-10", 6.0)  # 按原门槛是低铬，拧表后“达标”

    def post(idx: int):
        return neuts_svc.post_penetration(
            {"neut_no": f"NEUT-TWIST-{idx}", "drum_no": lowish,
             "retan_pct": 3.0, "form": "A"},
            actor=f"twist-worker-{idx}",
        )

    results, errors = _run_two_threads(post)
    assert len(results) == 1
    assert len(errors) == 1
    assert _count_drum(lowish, "neutral_retan") == 1
    assert _count_drum(lowish, "cr_pen_edge") == 1
    # 数据库层确有鼓号唯一索引（争用守卫不依赖阈值常量）
    from db import connect
    with connect() as conn:
        idx = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='cr_pen_edge'"
        ).fetchall()
    assert any("drum" in r["name"].lower() or "ux" in r["name"].lower() for r in idx)


# ---------------------------------------------------------------------------
# 3. HTTP 双终端并发：一个 200 一个 409/400，库中一笔
# ---------------------------------------------------------------------------
def test_03_http_two_terminals_race_same_drum(lt_db):
    set_drum_reading(RACE_DRUM, "HIDE-RACE-09", RACE_CHROME)
    token = login_headers()["X-Leathertan-Token"]
    outcomes: list = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def terminal(idx: int):
        barrier.wait()
        st, body = call_api(
            "POST", "/api/neuts/penetrate",
            {"neut_no": f"NEUT-HTTP-{idx}", "drum_no": RACE_DRUM,
             "retan_pct": 3.3, "form": "A"},
            headers={"X-Leathertan-Token": token},
        )
        with lock:
            outcomes.append((idx, st, body))

    ts = [threading.Thread(target=terminal, args=(i,)) for i in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=30)

    statuses = sorted(st for _i, st, _b in outcomes)
    assert statuses == [200, 400] or statuses == [200, 409], outcomes
    rejected = [b for _i, st, b in outcomes if st >= 400]
    assert rejected and rejected[0].get("code") == "DRUM_PEN_EXISTS", outcomes
    assert _count_drum(RACE_DRUM, "neutral_retan") == 1
    assert _count_drum(RACE_DRUM, "cr_pen_edge") == 1


# ---------------------------------------------------------------------------
# 4. 两路并发脚本（真实子进程）抢同一鼓渗透，输出可机读对账结果
# ---------------------------------------------------------------------------
def test_04_concurrency_script_two_paths_one_penalty(lt_db, tmp_path):
    data_dir = tmp_path / "race_script_data"
    script = REPO_ROOT / "scripts" / "lt05_crpen_race.py"
    assert script.is_file(), "缺少两路并发脚本 scripts/lt05_crpen_race.py"
    env = dict(os.environ)
    env["LEATHERTAN_DATA"] = str(data_dir)
    env["PYTHONPATH"] = str(BACKEND_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, str(script), "--mode", "service",
         "--drum", "DRUM-SCRIPT-08", "--chrome", "12.0", "--workers", "2"],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, f"脚本失败 rc={proc.returncode}\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    report = json.loads(proc.stdout.strip().splitlines()[-1])
    assert report["success"] == 1, report
    assert report["rejected"] == 1, report
    assert report["main_rows"] == 1, report
    assert report["edge_rows"] == 1, report
    assert report["reconcile"]["ok"] is True, report["reconcile"]


# ---------------------------------------------------------------------------
# 5. 铬指针 ↔ 渗透边跨表双写对账联查：一致 / 漂移 / 修复
# ---------------------------------------------------------------------------
def test_05_reconcile_cross_table_pointer_edge_main(lt_db):
    from services import crpen_ledger, neuts_svc
    # 正常一笔：三方一致
    set_drum_reading("DRUM-OK-01", "HIDE-OK-01", 11.0)
    neuts_svc.post_penetration(
        {"neut_no": "NEUT-OK-01", "drum_no": "DRUM-OK-01", "retan_pct": 3.0, "form": "A"},
        "worker-ok",
    )
    rep = crpen_ledger.reconcile()
    assert rep["ok"] is True, rep["drift"]

    # 漂移一：主表有正式中和行、渗透边缺失（模拟旧口/漏双写），鼓指针达标
    set_drum_reading("DRUM-DRIFT-02", "HIDE-DRIFT-02", 11.0)
    from db import connect, now_iso
    ts = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO neutral_retan(neut_no,drum_no,retan_pct,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("NEUT-DRIFT-02", "DRUM-DRIFT-02", 3.0, "正式", "漏边", "legacy", ts, ts),
        )
        conn.commit()
    rep2 = crpen_ledger.reconcile()
    kinds = {(d["drum_no"], d["kind"]) for d in rep2["drift"]}
    assert ("DRUM-DRIFT-02", "main_without_edge") in kinds, rep2["drift"]

    # 修复：回填渗透边（双写补齐），再次对账干净
    fixed = crpen_ledger.reconcile(repair=True)
    assert fixed["ok"] is True, fixed["drift"]
    assert _count_drum("DRUM-DRIFT-02", "cr_pen_edge") == 1

    # 漂移二：渗透边存在但主表缺失（孤儿边）
    with connect() as conn:
        conn.execute(
            "INSERT INTO cr_pen_edge(edge_no,drum_no,neut_no,source,voucher,chrome_at_post,actor,created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("EDGE-ORPHAN", "DRUM-ORPHAN-03", "NEUT-ORPHAN-03", "direct", None, 11.0, "x", ts),
        )
        conn.commit()
    rep3 = crpen_ledger.reconcile()
    assert any(d["drum_no"] == "DRUM-ORPHAN-03" and d["kind"] == "edge_without_main"
               for d in rep3["drift"]), rep3["drift"]

    # HTTP 对账面
    st, body = call_api("GET", "/api/crpen/reconcile", headers=login_headers())
    assert st == 200 and "drift" in body and "ok" in body
