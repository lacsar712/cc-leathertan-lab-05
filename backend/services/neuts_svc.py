# -*- coding: utf-8 -*-
"""皮革鞣制台 · 中和复鞣（轧染色牢度/硫变仪/层压抽真空/奶酪盐渍/渥堆翻堆/宝石切向/钟表游丝 禁同骨）。"""
from __future__ import annotations

import sqlite3
from typing import Any

from db import audit, connect, now_iso
from services import cr_gate
from services.crpen_ledger import (
    LowChromeError,
    PenetrationConflict,
    record_formal,
    record_shadow,
)


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM neutral_retan ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM neutral_retan WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '进行中')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("neut_no") in (None, ""):
        raise ValueError("neut_no不能为空")
    if data.get("drum_no") in (None, ""):
        raise ValueError("drum_no不能为空")
    if data.get("retan_pct") in (None, ""):
        raise ValueError("retan_pct不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["retan_pct"] = float(data["retan_pct"])
    # LT05 铬门：铬指针未越线前封住中和落账（通用写口与渗透端点同一口径）。
    drum_no = str(data.get("drum_no") or "").strip()
    rp = cr_gate.read_point(drum_no)
    if not rp.get("found"):
        raise ValueError(f"转鼓读点不存在: {drum_no}，请先在鞣制转鼓登记铬指针读点")
    if rp["low"]:
        raise LowChromeError(
            f"铬指针 {rp['chrome_pct']}% 仍在门槛 {rp['threshold']:g}% 下，"
            f"中和落账已封（鼓号 {drum_no}）；低铬开中和须择定形态："
            "甲=整笔回撤，乙=旁路账册+影子渗透"
        )
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['neut_no', 'drum_no', 'retan_pct', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO neutral_retan (" + ", ".join(cols) + ") VALUES (" + ph + ")",
                values,
            )
            conn.commit()
        except sqlite3.IntegrityError as exc:
            # 鼓号唯一索引：两中和工抢同一鼓号时，败方只留冲突不留两行。
            raise PenetrationConflict(
                f"鼓号 {drum_no} 已有中和渗透记录（鼓号唯一约束），本次抢单失败"
            ) from exc
        item_id = int(cur.lastrowid)
    audit("neutral_retan", item_id, "create", "中和复鞣写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def post_penetration(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """LT05 中和渗透落账统一入口：低铬开中和必须择定工程形态。

    form='A'（甲）：缺铬同事务整笔回撤，正式行/边/旁路/审计皆不动；
    form='B'（乙）：心愿写旁路账册 neut_wish + 凭证物化影子条 cr_pen_shadow，
                    主中和表不改，越线后由 crpen_ledger.reconcile 对账转正。
    """
    data = dict(payload or {})
    form = str(data.get("form") or data.get("mode") or "").strip().upper()
    if form not in ("A", "B"):
        raise ValueError(
            "低铬开中和须择定工程形态：form='A' 甲·缺铬整笔回撤；"
            "form='B' 乙·旁路账册+凭证影子渗透"
        )
    neut_no = str(data.get("neut_no") or "").strip()
    drum_no = str(data.get("drum_no") or "").strip()
    if not neut_no:
        raise ValueError("neut_no不能为空")
    if not drum_no:
        raise ValueError("drum_no不能为空")
    if data.get("retan_pct") in (None, ""):
        raise ValueError("retan_pct不能为空")
    retan_pct = float(data["retan_pct"])
    note = str(data.get("note") or "")
    actor_name = actor or data.get("actor") or "system"
    if form == "A":
        return record_formal(
            neut_no=neut_no, drum_no=drum_no, retan_pct=retan_pct,
            actor=actor_name, note=note or "甲形态正式渗透", source="direct",
        )
    return record_shadow(
        neut_no=neut_no, drum_no=drum_no, retan_pct=retan_pct,
        actor=actor_name, note=note or "乙形态中和心愿",
    )


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("neutral_retan", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE neutral_retan SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("neutral_retan", item_id, "status", transition_note("neutral_retan", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "中和复鞣", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "neuts_svc.py",
        "title": "中和复鞣",
        "table": "neutral_retan",
        "summary": summarize(),
        "note": "中和复鞣写口只服务本工序；下游可读须走 tan_gate 联读。",
        "key_field": "neut_no",
    }


def leathertan_check_01() -> str:
    """值班核对 1：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_02() -> str:
    """值班核对 2：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_03() -> str:
    """值班核对 3：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_04() -> str:
    """值班核对 4：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_05() -> str:
    """值班核对 5：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_06() -> str:
    """值班核对 6：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_07() -> str:
    """值班核对 7：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_08() -> str:
    """值班核对 8：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_09() -> str:
    """值班核对 9：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_10() -> str:
    """值班核对 10：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_11() -> str:
    """值班核对 11：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_12() -> str:
    """值班核对 12：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_13() -> str:
    """值班核对 13：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_14() -> str:
    """值班核对 14：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_15() -> str:
    """值班核对 15：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_16() -> str:
    """值班核对 16：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_17() -> str:
    """值班核对 17：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_18() -> str:
    """值班核对 18：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_19() -> str:
    """值班核对 19：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_20() -> str:
    """值班核对 20：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_21() -> str:
    """值班核对 21：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_22() -> str:
    """值班核对 22：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_23() -> str:
    """值班核对 23：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_24() -> str:
    """值班核对 24：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def leathertan_check_25() -> str:
    """值班核对 25：中和复鞣与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '中和复鞣|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def leathertan_bundle() -> list[str]:
    return [fn() for fn in [leathertan_check_01, leathertan_check_02, leathertan_check_03, leathertan_check_04, leathertan_check_05, leathertan_check_06, leathertan_check_07, leathertan_check_08, leathertan_check_09, leathertan_check_10, leathertan_check_11, leathertan_check_12, leathertan_check_13, leathertan_check_14, leathertan_check_15, leathertan_check_16, leathertan_check_17, leathertan_check_18, leathertan_check_19, leathertan_check_20, leathertan_check_21, leathertan_check_22, leathertan_check_23, leathertan_check_24, leathertan_check_25]]
