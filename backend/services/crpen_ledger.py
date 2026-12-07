# -*- coding: utf-8 -*-
"""LT05 · 铬指针—渗透边跨表账册（事务门闩 / 争用唯一 / 双写对账）。

三条救绿防线分属不同服务，互不替代：
  1. services.cr_gate   —— 铬指针门槛与三表面同码看板（读态）；
  2. services.neuts_svc —— 中和落账写口：甲形态整笔回撤 / 乙形态旁路影子；
  3. 本模块 crpen_ledger —— cr_pen_edge 渗透边 + neutral_retan 主表同事务
     双写、drum_no 唯一索引 + BEGIN IMMEDIATE 争用守卫、跨表对账联查。

“两中和工抢同一鼓号只留一笔”由数据库唯一约束与立即事务兜底，
不依赖门槛常量——只拧阈值表救不了争用红。
"""
from __future__ import annotations

import sqlite3
import uuid
from typing import Any

import db
from db import connect, now_iso
from services import cr_gate


class CrPenError(ValueError):
    """渗透账册业务错误基类（带机读 code）。"""

    code = "CR_PEN_ERROR"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        if code:
            self.code = code


class LowChromeError(CrPenError):
    code = "LOW_CHROME"


class PenetrationConflict(CrPenError):
    code = "DRUM_PEN_EXISTS"


class ShadowStateError(CrPenError):
    code = "SHADOW_STATE"


def _new_token(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def _immediate() -> sqlite3.Connection:
    """自动提交模式 + 显式 BEGIN IMMEDIATE：并发写串行化，抢鼓者快速见冲突。"""
    conn = sqlite3.connect(str(db.DB_PATH), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=8000")
    conn.execute("BEGIN IMMEDIATE")
    return conn


def _row_dict(conn, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def _insert_formal_locked(
    conn: sqlite3.Connection,
    *,
    neut_no: str,
    drum_no: str,
    retan_pct: float,
    actor: str,
    note: str,
    source: str,
    voucher: str | None,
    chrome_at_post: float | None,
) -> tuple[int, int]:
    """在已持有写锁的事务内双写：中和主表 neutral_retan + 渗透边 cr_pen_edge + 审计。"""
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO neutral_retan(neut_no,drum_no,retan_pct,status,note,actor,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (neut_no, drum_no, float(retan_pct), "正式", note or f"LT05渗透({source})",
         actor or "system", ts, ts),
    )
    main_id = int(cur.lastrowid)
    edge_no = _new_token("EDGE")
    cur2 = conn.execute(
        "INSERT INTO cr_pen_edge(edge_no,drum_no,neut_no,source,voucher,chrome_at_post,actor,created_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (edge_no, drum_no, neut_no, source, voucher, chrome_at_post, actor or "system", ts),
    )
    edge_id = int(cur2.lastrowid)
    conn.execute(
        "INSERT INTO audit_log(table_name,row_id,action,detail,actor,created_at)"
        " VALUES (?,?,?,?,?,?)",
        ("neutral_retan", main_id, "penetration_formal",
         f"{source}|drum={drum_no}|neut={neut_no}|voucher={voucher or ''}",
         actor or "system", ts),
    )
    return main_id, edge_id


def record_formal(
    *,
    neut_no: str,
    drum_no: str,
    retan_pct: float,
    actor: str = "system",
    note: str = "",
    source: str = "direct",
    voucher: str | None = None,
) -> dict[str, Any]:
    """甲形态：低铬在同一事务内整笔回撤（任何行都不留下）；达标则主表+渗透边双写。"""
    neut_no = str(neut_no or "").strip()
    drum_no = str(drum_no or "").strip()
    if not neut_no:
        raise ValueError("neut_no不能为空")
    if not drum_no:
        raise ValueError("drum_no不能为空")
    if retan_pct in (None, ""):
        raise ValueError("retan_pct不能为空")
    retan_pct = float(retan_pct)

    conn = _immediate()
    try:
        drum_row = cr_gate.latest_drum_row(conn, drum_no)
        if drum_row is None:
            raise CrPenError(
                f"转鼓读点不存在: {drum_no}；请先在鞣制转鼓登记铬指针读点",
                code="NO_READ_POINT",
            )
        info = cr_gate.classify(drum_row.get("chrome_pct"))
        if info["low"]:
            # 此刻尚未执行任何 INSERT；抛错 -> rollback 释放写锁，边路皆不动。
            raise LowChromeError(
                f"铬指针 {info['chrome_pct']}% 仍在门槛 {info['threshold']:g}% 下，"
                f"甲形态整笔回撤：鼓号 {drum_no} 的正式渗透不入账"
            )
        existing = conn.execute(
            "SELECT id, neut_no FROM cr_pen_edge WHERE drum_no=?", (drum_no,)
        ).fetchone()
        if existing is not None:
            raise PenetrationConflict(
                f"鼓号 {drum_no} 已有正式渗透（{existing['neut_no']}）；"
                "两个中和工抢同一鼓号只留一笔"
            )
        try:
            _main_id, edge_id = _insert_formal_locked(
                conn, neut_no=neut_no, drum_no=drum_no, retan_pct=retan_pct,
                actor=actor, note=note, source=source, voucher=voucher,
                chrome_at_post=info["chrome_pct"],
            )
        except sqlite3.IntegrityError as exc:
            # 并发下唯一索引兜底：败方在此转为争用冲突（事务回滚）。
            raise PenetrationConflict(
                f"鼓号 {drum_no} 的正式渗透已被另一终端落账（唯一约束），本次争用失败"
            ) from exc
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    with connect() as c:
        neutral = _row_dict(c, "SELECT * FROM neutral_retan WHERE neut_no=?", (neut_no,))
        edge = _row_dict(c, "SELECT * FROM cr_pen_edge WHERE id=?", (edge_id,))
    return {"outcome": "formal", "neutral": neutral, "edge": edge, "cr": info}


def record_shadow(
    *,
    neut_no: str,
    drum_no: str,
    retan_pct: float,
    actor: str = "system",
    note: str = "",
) -> dict[str, Any]:
    """乙形态：中和心愿写旁路账册 neut_wish，并凭凭证物化影子渗透条 cr_pen_shadow。

    主中和表 neutral_retan 与正式渗透边 cr_pen_edge 均不写；
    影子不是正式渗透引用，染色读集合永不直接读取它。
    """
    neut_no = str(neut_no or "").strip()
    drum_no = str(drum_no or "").strip()
    if not neut_no:
        raise ValueError("neut_no不能为空")
    if not drum_no:
        raise ValueError("drum_no不能为空")
    retan_pct = float(retan_pct)

    conn = _immediate()
    try:
        drum_row = cr_gate.latest_drum_row(conn, drum_no)
        if drum_row is None:
            raise CrPenError(
                f"转鼓读点不存在: {drum_no}；乙形态也需要挂接铬指针读点",
                code="NO_READ_POINT",
            )
        info = cr_gate.classify(drum_row.get("chrome_pct"))
        ts = now_iso()
        voucher = _new_token("VCH")
        wish_no = _new_token("WISH")
        shadow_no = _new_token("SHAD")
        cur = conn.execute(
            "INSERT INTO neut_wish(wish_no,drum_no,neut_no,retan_pct,voucher,form,status,"
            "actor,note,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (wish_no, drum_no, neut_no, retan_pct, voucher, "B", "logged",
             actor or "system", note or "乙形态中和心愿", ts, ts),
        )
        wish_id = int(cur.lastrowid)
        cur2 = conn.execute(
            "INSERT INTO cr_pen_shadow(shadow_no,voucher,wish_id,drum_no,neut_no,retan_pct,"
            "chrome_at_wish,status,actor,note,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (shadow_no, voucher, wish_id, drum_no, neut_no, retan_pct,
             info["chrome_pct"], "shadow", actor or "system", note or "影子渗透条", ts, ts),
        )
        shadow_id = int(cur2.lastrowid)
        conn.execute(
            "INSERT INTO audit_log(table_name,row_id,action,detail,actor,created_at)"
            " VALUES (?,?,?,?,?,?)",
            ("cr_pen_shadow", shadow_id, "penetration_shadow",
             f"wish={wish_no}|drum={drum_no}|voucher={voucher}|chrome={info['chrome_pct']}",
             actor or "system", ts),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    with connect() as c:
        wish = _row_dict(c, "SELECT * FROM neut_wish WHERE id=?", (wish_id,))
        shadow = _row_dict(c, "SELECT * FROM cr_pen_shadow WHERE id=?", (shadow_id,))
    return {"outcome": "shadowed", "wish": wish, "shadow": shadow, "cr": info}


def _load_shadow(conn, ref: Any) -> dict[str, Any] | None:
    if isinstance(ref, int) or (isinstance(ref, str) and str(ref).isdigit()):
        return _row_dict(conn, "SELECT * FROM cr_pen_shadow WHERE id=?", (int(ref),))
    return _row_dict(
        conn,
        "SELECT * FROM cr_pen_shadow WHERE shadow_no=? OR voucher=?",
        (str(ref), str(ref)),
    )


def promote_shadow(ref: Any, actor: str = "dispatcher") -> dict[str, Any]:
    """越线后把影子转正：同事务双写主中和行 + 正式渗透边（带原凭证）。"""
    conn = _immediate()
    try:
        sh = _load_shadow(conn, ref)
        if sh is None:
            raise CrPenError(f"影子渗透条不存在: {ref}", code="SHADOW_NOT_FOUND")
        if sh["status"] != "shadow":
            raise ShadowStateError(
                f"影子条 {sh['shadow_no']} 当前状态={sh['status']}，仅 shadow 在途可转正"
            )
        drum_row = cr_gate.latest_drum_row(conn, sh["drum_no"])
        info = cr_gate.classify(drum_row.get("chrome_pct") if drum_row else None)
        if info["low"]:
            raise LowChromeError(
                f"铬指针 {info['chrome_pct']}% 仍未越门槛 {info['threshold']:g}%，"
                f"影子 {sh['shadow_no']} 不得转正"
            )
        existing = conn.execute(
            "SELECT id FROM cr_pen_edge WHERE drum_no=?", (sh["drum_no"],)
        ).fetchone()
        if existing is not None:
            raise PenetrationConflict(
                f"鼓号 {sh['drum_no']} 已有正式渗透边，影子 {sh['shadow_no']} 不可重复转正"
            )
        ts = now_iso()
        try:
            _main_id, edge_id = _insert_formal_locked(
                conn,
                neut_no=sh["neut_no"] or f"NEUT-{sh['drum_no']}",
                drum_no=sh["drum_no"],
                retan_pct=sh["retan_pct"],
                actor=actor or sh["actor"] or "dispatcher",
                note=f"乙影子转正 voucher={sh['voucher']}",
                source="promoted_shadow",
                voucher=sh["voucher"],
                chrome_at_post=info["chrome_pct"],
            )
        except sqlite3.IntegrityError as exc:
            raise PenetrationConflict(f"鼓号 {sh['drum_no']} 正式渗透唯一约束冲突") from exc
        conn.execute(
            "UPDATE cr_pen_shadow SET status='promoted', promoted_at=?, updated_at=? WHERE id=?",
            (ts, ts, sh["id"]),
        )
        conn.execute(
            "UPDATE neut_wish SET status='promoted', updated_at=? WHERE voucher=?",
            (ts, sh["voucher"]),
        )
        conn.execute(
            "INSERT INTO audit_log(table_name,row_id,action,detail,actor,created_at)"
            " VALUES (?,?,?,?,?,?)",
            ("cr_pen_shadow", sh["id"], "shadow_promote",
             f"drum={sh['drum_no']}|voucher={sh['voucher']}|edge_id={edge_id}",
             actor or "dispatcher", ts),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return _get_shadow(sh["id"]) or {}


def sink_shadow(ref: Any, actor: str = "shift-lead") -> dict[str, Any]:
    """始终未越线的影子沉只读历史新轨（status=sunk），此后任何读集合不得引用。"""
    conn = _immediate()
    try:
        sh = _load_shadow(conn, ref)
        if sh is None:
            raise CrPenError(f"影子渗透条不存在: {ref}", code="SHADOW_NOT_FOUND")
        if sh["status"] != "shadow":
            raise ShadowStateError(f"影子条 {sh['shadow_no']} 状态={sh['status']}，不可沉轨")
        ts = now_iso()
        conn.execute(
            "UPDATE cr_pen_shadow SET status='sunk', sunk_at=?, updated_at=? WHERE id=?",
            (ts, ts, sh["id"]),
        )
        conn.execute(
            "UPDATE neut_wish SET status='sunk', updated_at=? WHERE voucher=?",
            (ts, sh["voucher"]),
        )
        conn.execute(
            "INSERT INTO audit_log(table_name,row_id,action,detail,actor,created_at)"
            " VALUES (?,?,?,?,?,?)",
            ("cr_pen_shadow", sh["id"], "shadow_sink_readonly",
             f"drum={sh['drum_no']}|voucher={sh['voucher']}|转入只读历史轨",
             actor or "shift-lead", ts),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return _get_shadow(ref) or {}


def _get_shadow(ref: Any) -> dict[str, Any] | None:
    with connect() as conn:
        return _load_shadow(conn, ref)


def list_shadows(include_history: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM cr_pen_shadow"
    if not include_history:
        sql += " WHERE status='shadow'"
    sql += " ORDER BY id DESC"
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql).fetchall()]


def list_wishes() -> list[dict[str, Any]]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM neut_wish ORDER BY id DESC").fetchall()]


def colorable_hides() -> list[dict[str, Any]]:
    """染色可配色皮集合的唯一读口径：最新铬指针越线 且 存在正式渗透边（主表同票）。

    影子条、旁路心愿、低铬鼓、孤儿边一律不得进入。
    """
    thr = cr_gate.threshold()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT e.drum_no AS drum_no,
                   d.hide_lot AS hide_lot,
                   d.chrome_pct AS chrome_pct,
                   d.id AS reading_id,
                   e.neut_no AS neut_no,
                   e.edge_no AS edge_no,
                   e.source AS source,
                   e.voucher AS voucher,
                   n.status AS neut_status
              FROM cr_pen_edge e
              JOIN tan_drum d ON d.id = (
                    SELECT id FROM tan_drum WHERE drum_no = e.drum_no ORDER BY id DESC LIMIT 1)
              JOIN neutral_retan n ON n.neut_no = e.neut_no
             WHERE d.chrome_pct >= ?
             ORDER BY e.id
            """,
            (thr,),
        ).fetchall()
    return [dict(r) for r in rows]


def _detect_drift(conn) -> list[dict[str, Any]]:
    drift: list[dict[str, Any]] = []
    edges = [dict(r) for r in conn.execute("SELECT * FROM cr_pen_edge ORDER BY id").fetchall()]
    mains = {r["neut_no"]: dict(r) for r in conn.execute("SELECT * FROM neutral_retan").fetchall()}
    edge_drums = {e["drum_no"] for e in edges}
    for e in edges:
        if e["neut_no"] not in mains:
            drift.append({
                "drum_no": e["drum_no"], "kind": "edge_without_main",
                "detail": f"渗透边 {e['edge_no']} 指向主中和 {e['neut_no']}，主表缺失（孤儿边）",
                "ref_id": e["id"],
            })
        rp = cr_gate.read_point(e["drum_no"])
        if not rp["found"]:
            drift.append({
                "drum_no": e["drum_no"], "kind": "missing_read_point",
                "detail": f"正式边 {e['edge_no']} 的鼓号 {e['drum_no']} 无铬指针读点",
                "ref_id": e["id"],
            })
        elif rp["low"]:
            drift.append({
                "drum_no": e["drum_no"], "kind": "low_cr_formal_edge",
                "detail": f"正式边 {e['edge_no']} 对应最新铬指针 {rp['chrome_pct']}% "
                          f"低于门槛 {rp['threshold']:g}%，不得按达标口径读引用",
                "ref_id": e["id"], "chrome_pct": rp["chrome_pct"],
            })
    for neut_no, m in mains.items():
        if m["drum_no"] not in edge_drums:
            drift.append({
                "drum_no": m["drum_no"], "kind": "main_without_edge",
                "detail": f"中和主表 {neut_no}（鼓 {m['drum_no']}）缺渗透边，跨表双写不齐",
                "ref_id": m["id"], "neut_no": neut_no,
            })
    return drift


def reconcile(repair: bool = False) -> dict[str, Any]:
    """铬指针 ↔ 渗透边 ↔ 中和主表 对账联查。

    常规对账会把“铬已越线的在途乙影子”同事务转正（双写）；
    repair=True 时额外为 main_without_edge 的旧主表行回填渗透边。
    低铬正式边/孤儿边只报告不静默救绿。
    """
    promoted: list[dict[str, Any]] = []
    for sh in list_shadows():  # 仅 status='shadow'
        rp = cr_gate.read_point(sh["drum_no"])
        if rp["found"] and not rp["low"]:
            try:
                done = promote_shadow(sh["id"], actor="reconcile")
                promoted.append({
                    "id": sh["id"], "shadow_no": sh["shadow_no"],
                    "drum_no": sh["drum_no"], "voucher": sh["voucher"],
                    "status": done.get("status", "promoted"),
                })
            except CrPenError as exc:
                promoted.append({"id": sh["id"], "drum_no": sh["drum_no"],
                                 "error": str(exc), "code": exc.code})

    repaired: list[dict[str, Any]] = []
    with connect() as conn:
        drift = _detect_drift(conn)
        if repair:
            for d in list(drift):
                if d["kind"] != "main_without_edge":
                    continue
                m = conn.execute("SELECT * FROM neutral_retan WHERE id=?", (d["ref_id"],)).fetchone()
                if m is None:
                    continue
                rp = cr_gate.read_point(m["drum_no"])
                edge_no = _new_token("EDGE-BF")
                ts = now_iso()
                try:
                    conn.execute(
                        "INSERT INTO cr_pen_edge(edge_no,drum_no,neut_no,source,voucher,"
                        "chrome_at_post,actor,created_at) VALUES (?,?,?,?,?,?,?,?)",
                        (edge_no, m["drum_no"], m["neut_no"], "legacy_backfill", None,
                         rp["chrome_pct"] if rp["found"] else None,
                         m["actor"] or "reconcile", ts),
                    )
                    conn.execute(
                        "INSERT INTO audit_log(table_name,row_id,action,detail,actor,created_at)"
                        " VALUES (?,?,?,?,?,?)",
                        ("cr_pen_edge", conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"],
                         "reconcile_backfill", f"为 {m['neut_no']} 回填渗透边 {edge_no}",
                         "reconcile", ts),
                    )
                    conn.commit()
                    repaired.append({"drum_no": m["drum_no"], "neut_no": m["neut_no"],
                                     "edge_no": edge_no})
                except sqlite3.IntegrityError:
                    conn.rollback()
            drift = _detect_drift(conn)

    with connect() as conn:
        counts = {
            "tan_drum_readings": conn.execute("SELECT COUNT(*) c FROM tan_drum").fetchone()["c"],
            "neutral_main": conn.execute("SELECT COUNT(*) c FROM neutral_retan").fetchone()["c"],
            "pen_edge": conn.execute("SELECT COUNT(*) c FROM cr_pen_edge").fetchone()["c"],
            "wish": conn.execute("SELECT COUNT(*) c FROM neut_wish").fetchone()["c"],
            "shadow_total": conn.execute("SELECT COUNT(*) c FROM cr_pen_shadow").fetchone()["c"],
            "shadow_active": conn.execute(
                "SELECT COUNT(*) c FROM cr_pen_shadow WHERE status='shadow'").fetchone()["c"],
            "shadow_promoted": conn.execute(
                "SELECT COUNT(*) c FROM cr_pen_shadow WHERE status='promoted'").fetchone()["c"],
            "shadow_sunk": conn.execute(
                "SELECT COUNT(*) c FROM cr_pen_shadow WHERE status='sunk'").fetchone()["c"],
            "colorable": len(colorable_hides()),
        }

    return {
        "ok": len(drift) == 0,
        "threshold": cr_gate.threshold(),
        "checked_at": now_iso(),
        "repair": bool(repair),
        "promoted_shadows": promoted,
        "repaired_edges": repaired,
        "drift": drift,
        "counts": counts,
    }
