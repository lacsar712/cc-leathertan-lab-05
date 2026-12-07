# -*- coding: utf-8 -*-
"""LT05 · 铬指针读点门槛域（转鼓读点 / 大屏 / 策略抽屉 / 中和账 / 染色候补灯 同码）。

唯一门槛口径：tan_drum.chrome_pct 的最新一条读点为“铬指针现值”，
CR_MIN_PCT 为越线门槛（>= 门槛才算越线达标）。低铬标记是每次读时
由指针派生的量，不落地为可被状态/备注洗抬的开关。

注意：本模块只提供“读点状态 + 统一看板合同”。落账事务/争用守卫在
services.crpen_ledger，染色读集合在 services.dyes_svc，
三者分服务救红——拧本常量不能替代事务唯一守卫。
"""
from __future__ import annotations

import os
from typing import Any

from db import connect

# 工单钉死：铬门槛 8.0%（夹具 6.0 低铬六号 / 12.5 越线）。
CR_MIN_PCT = float(os.environ.get("LT05_CR_MIN_PCT", "8.0") or "8.0")

LOW_STATE = "low"
OK_STATE = "ok"
RED = "red"
GREEN = "green"
GRAY = "gray"

BAFFLE_LOW_TMPL = (
    "铬指针 {chrome}% 仍在门槛 {threshold}% 下：中和渗透正式落账已封；"
    "甲形态整笔回撤，乙形态仅入旁路账册与影子条，越线对账转正前染色不得下料。"
)
BAFFLE_MISSING_TMPL = (
    "转鼓 {drum} 尚无铬指针读点（门槛 {threshold}%）：先补转鼓读点，再开中和渗透。"
)
BAFFLE_OK_TMPL = "铬指针 {chrome}% 已越门槛 {threshold}%：{pen_text}"


def threshold() -> float:
    return float(CR_MIN_PCT)


def is_low_chrome(chrome_pct: float | None, thr: float | None = None) -> bool:
    if chrome_pct is None:
        return True
    return float(chrome_pct) < float(threshold() if thr is None else thr)


def classify(chrome_pct: float | None, thr: float | None = None) -> dict[str, Any]:
    """纯函数：铬指针值 -> 低铬态/灯色/挡板文案。"""
    t = float(threshold() if thr is None else thr)
    if chrome_pct is None:
        return {
            "chrome_pct": None,
            "threshold": t,
            "low": True,
            "cr_state": LOW_STATE,
            "cr_lamp": RED,
            "baffle": BAFFLE_MISSING_TMPL.format(drum="", threshold=t),
        }
    chrome = float(chrome_pct)
    low = chrome < t
    if low:
        baffle = BAFFLE_LOW_TMPL.format(chrome=f"{chrome:g}", threshold=f"{t:g}")
    else:
        baffle = BAFFLE_OK_TMPL.format(chrome=f"{chrome:g}", threshold=f"{t:g}",
                                       pen_text="可按正式渗透口径向下游放行。")
    return {
        "chrome_pct": chrome,
        "threshold": t,
        "low": low,
        "cr_state": LOW_STATE if low else OK_STATE,
        "cr_lamp": RED if low else GREEN,
        "baffle": baffle,
    }


def latest_drum_row(conn, drum_no: str) -> dict[str, Any] | None:
    """同一鼓号可能有多条读点，取最新一条（id 最大）为读点现值。"""
    r = conn.execute(
        "SELECT * FROM tan_drum WHERE drum_no=? ORDER BY id DESC LIMIT 1",
        (str(drum_no),),
    ).fetchone()
    return dict(r) if r else None


def read_point(drum_no: str) -> dict[str, Any]:
    """转鼓读点详情合同（列表/详情/策略三面共用）。"""
    drum_no = str(drum_no or "").strip()
    with connect() as conn:
        row = latest_drum_row(conn, drum_no)
    if row is None:
        info = classify(None)
        info["baffle"] = BAFFLE_MISSING_TMPL.format(drum=drum_no, threshold=f"{threshold():g}")
        return {
            "drum_no": drum_no,
            "found": False,
            "id": None,
            "hide_lot": "",
            "status": "",
            "actor": "",
            "note": "",
            **info,
        }
    info = classify(row.get("chrome_pct"))
    # 挡板文案必须挂在具体转鼓读点上（当班核对二）：带鼓号锚点。
    info["baffle"] = f"【转鼓读点 {drum_no}】{info['baffle']}"
    return {
        "drum_no": drum_no,
        "found": True,
        "id": row.get("id"),
        "hide_lot": row.get("hide_lot") or "",
        "status": row.get("status") or "",
        "actor": row.get("actor") or "",
        "note": row.get("note") or "",
        "created_at": row.get("created_at") or "",
        "updated_at": row.get("updated_at") or "",
        **info,
    }


def _drum_numbers(conn) -> list[str]:
    """所有与铬/渗透/染色/干燥相关的鼓号并集（保序去重）。"""
    nums: list[str] = []
    seen: set[str] = set()
    for sql in (
        "SELECT DISTINCT drum_no AS d FROM tan_drum",
        "SELECT DISTINCT drum_no AS d FROM neutral_retan",
        "SELECT DISTINCT drum_no AS d FROM cr_pen_edge",
        "SELECT DISTINCT drum_no AS d FROM cr_pen_shadow",
        "SELECT DISTINCT drum_no AS d FROM neut_wish",
        "SELECT DISTINCT drum_no AS d FROM dye_fatliquor",
        "SELECT DISTINCT drum_no AS d FROM dry_set",
    ):
        try:
            rows = conn.execute(sql).fetchall()
        except Exception:
            continue
        for r in rows:
            d = str(r["d"] or "").strip()
            if d and d not in seen:
                seen.add(d)
                nums.append(d)
    return nums


def board() -> dict[str, Any]:
    """统一低铬看板合同：转鼓大屏 / 复鞣策略抽屉 / 中和渗透账 / 染色候补灯 / 干燥预审 同读此结构。"""
    from services import crpen_ledger  # 局部导入避免循环

    thr = threshold()
    drums_out: list[dict[str, Any]] = []
    red_count = 0
    green_count = 0
    with connect() as conn:
        for drum_no in _drum_numbers(conn):
            rp = read_point(drum_no)  # 独立短连接读最新指针（SQLite 读已提交即可）
            with connect() as c2:
                edge = c2.execute(
                    "SELECT e.*, n.neut_no AS main_neut_no, n.status AS main_status "
                    "FROM cr_pen_edge e LEFT JOIN neutral_retan n ON n.neut_no=e.neut_no "
                    "WHERE e.drum_no=? ORDER BY e.id DESC LIMIT 1",
                    (drum_no,),
                ).fetchone()
                shadow = c2.execute(
                    "SELECT * FROM cr_pen_shadow WHERE drum_no=? AND status='shadow' "
                    "ORDER BY id DESC LIMIT 1",
                    (drum_no,),
                ).fetchone()
            formal = dict(edge) if edge else None
            shadow_d = dict(shadow) if shadow else None

            # 配色灯/干燥预审：铬指针达标 且 存在正式渗透边（影子不算正式引用）
            formal_ok = formal is not None and not rp["low"]
            if rp["low"]:
                if shadow_d is not None:
                    tint_lamp, reason = RED, "铬指针未越门槛：影子渗透在途，未转正前不得刷绿下料"
                elif formal is not None:
                    tint_lamp, reason = RED, "铬指针回落门槛下：既有正式渗透也不得按达标口径下料"
                elif not rp["found"]:
                    tint_lamp, reason = RED, "转鼓读点缺失且无正式渗透：拉不到可配色皮集合"
                else:
                    tint_lamp, reason = RED, "铬指针低于门槛且无正式渗透：染色拉不到可配色皮集合"
            elif formal is None:
                tint_lamp, reason = RED, "铬已越线但无正式渗透（乙影子需对账转正）"
            else:
                tint_lamp, reason = GREEN, "铬指针越线且正式渗透已落账：可入配色集合下料"

            dry_lit = tint_lamp == GREEN
            dry_reason = reason if dry_lit else "干燥预审不点亮：" + reason

            if rp["cr_lamp"] == RED:
                red_count += 1
            else:
                green_count += 1

            drums_out.append({
                **rp,
                "threshold": thr,
                "formal_pen": formal,
                "shadow": shadow_d,
                "tint_lamp": tint_lamp,
                "tint_reason": reason,
                "dry_lit": dry_lit,
                "dry_reason": dry_reason,
            })

    return {
        "title": "LT05 低铬联防看板",
        "threshold": thr,
        "low_rule": f"chrome_pct < {thr:g}% 为低铬；>= {thr:g}% 为越线",
        "drums": drums_out,
        "summary": {"total": len(drums_out), "low_red": red_count, "chrome_green": green_count},
        "forms": [
            {"code": "A", "name": "甲·缺铬整笔回撤",
             "desc": "低铬下正式渗透同事务回撤，主表/边/旁路/审计皆不动，接口返回 LOW_CHROME。"},
            {"code": "B", "name": "乙·旁路账册+影子渗透",
             "desc": "心愿入 neut_wish，凭 voucher 物化 cr_pen_shadow；主中和不改，越线对账转正后染色改读。"},
        ],
    }
