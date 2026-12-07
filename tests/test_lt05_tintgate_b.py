# -*- coding: utf-8 -*-
"""LT05 红源 B · test_lt05_tintgate_b.py

工单口径（乙工程形态 + 染色候补灯）：
  低铬六号开中和时择定乙形态：中和心愿写旁路账册 neut_wish，
  并凭凭证 voucher 物化影子渗透条 cr_pen_shadow；主中和表 neutral_retan
  不改、正式渗透边 cr_pen_edge 不写。
  未越线期间，染色配色灯不得把“影子渗透”刷成可下料绿：
  染色拉不到可配色皮集合，干燥预审不点亮。
  铬针越线并经跨表对账转正后，染色才改读“达标转鼓皮集合”、灯转绿；
  始终未越线的影子沉只读历史新轨，永远不得借正式渗透引用。
"""
from __future__ import annotations

import pytest

from lt05_support import (
    CHROME_LOW,
    CHROME_OK,
    DRUM_LOW_SIX,
    HIDE_LOW_SIX,
    call_api,
    login_headers,
    lt_db,  # noqa: F401
    set_drum_reading,
    table_counts,
)


def _open_b(actor: str = "worker-b", neut_no: str = "NEUT-06B", **over):
    from services import neuts_svc
    payload = {
        "neut_no": neut_no,
        "drum_no": DRUM_LOW_SIX,
        "retan_pct": 4.1,
        "status": "进行中",
        "note": "乙方案中和心愿-影子",
        "form": "B",
    }
    payload.update(over)
    return neuts_svc.post_penetration(payload, actor)


def _seed_dye_queue(dye_no: str = "DYE-06Q", fat_pct: float = 2.2):
    from services import dyes_svc
    return dyes_svc.create_item(
        {"dye_no": dye_no, "drum_no": DRUM_LOW_SIX,
         "fat_pct": fat_pct, "status": "待染", "note": "染色候补"},
        "dye-worker",
    )


def _seed_dry(dry_no: str = "DRY-06Q", moisture: float = 17.0):
    from services import dries_svc
    return dries_svc.create_item(
        {"dry_no": dry_no, "drum_no": DRUM_LOW_SIX,
         "moisture_pct": moisture, "status": "未干", "note": "干燥预审"},
        "dry-worker",
    )


# ---------------------------------------------------------------------------
# 1. 乙形态落旁路账册 + 凭证物化影子条，主中和不动
# ---------------------------------------------------------------------------
def test_01_plan_b_writes_wish_ledger_and_voucher_shadow_main_unchanged(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    before = table_counts()

    res = _open_b()
    assert res["outcome"] == "shadowed"
    wish = res["wish"]
    shadow = res["shadow"]
    assert wish["drum_no"] == DRUM_LOW_SIX
    assert shadow["drum_no"] == DRUM_LOW_SIX
    assert shadow["status"] == "shadow"
    assert shadow["chrome_at_wish"] == CHROME_LOW
    # 凭证：非空、影子条与账册同票、全局唯一
    voucher = shadow["voucher"]
    assert voucher and voucher == wish["voucher"]
    assert voucher.startswith("VCH-")

    after = table_counts()
    assert after["neut_wish"] == before["neut_wish"] + 1
    assert after["cr_pen_shadow"] == before["cr_pen_shadow"] + 1
    # 主中和账与正式渗透边一律不改
    assert after["neutral_retan"] == before["neutral_retan"]
    assert after["cr_pen_edge"] == before["cr_pen_edge"]

    from db import connect
    with connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) AS c FROM neutral_retan WHERE neut_no='NEUT-06B'"
        ).fetchone()["c"] == 0
        assert conn.execute(
            "SELECT COUNT(*) AS c FROM cr_pen_shadow WHERE voucher=?", (voucher,)
        ).fetchone()["c"] == 1


def test_02_penetrate_endpoint_requires_explicit_engineering_form(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    st, body = call_api(
        "POST", "/api/neuts/penetrate",
        {"neut_no": "NEUT-06N", "drum_no": DRUM_LOW_SIX, "retan_pct": 3.0},
        headers=login_headers(),
    )
    assert st == 400, body
    assert "形态" in body["error"]


# ---------------------------------------------------------------------------
# 2. 失败测乙核心：未越线影子不得把染色配色灯刷绿
# ---------------------------------------------------------------------------
def test_03_tint_lamp_stays_red_for_un_crossed_shadow(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    _open_b()
    dye = _seed_dye_queue()
    _seed_dry()

    from services import dyes_svc, cr_gate
    queue = dyes_svc.tint_queue()
    item = next(q for q in queue["queue"] if q["dye_no"] == dye["dye_no"])
    assert item["lamp"] == "red", item
    assert item["ready"] is False
    assert item["reason"] and ("铬" in item["reason"] or "影子" in item["reason"])

    # 染色拉不到可配色皮集合
    colors = dyes_svc.colorable_hides()
    assert colors == [] or all(c["drum_no"] != DRUM_LOW_SIX for c in colors)

    # 统一看板上该鼓的配色灯同样红（三表面同码）
    board = cr_gate.board()
    row = next(d for d in board["drums"] if d["drum_no"] == DRUM_LOW_SIX)
    assert row["tint_lamp"] == "red"
    assert row["formal_pen"] is None
    assert row["shadow"] is not None

    # HTTP 染色候补队列面
    st, body = call_api("GET", "/api/dyes/tint-queue", headers=login_headers())
    assert st == 200, body
    http_item = next(q for q in body["queue"] if q["dye_no"] == "DYE-06Q")
    assert http_item["lamp"] == "red" and http_item["ready"] is False
    st2, colors_body = call_api("GET", "/api/dyes/colorable", headers=login_headers())
    assert st2 == 200
    assert all(c["drum_no"] != DRUM_LOW_SIX for c in colors_body["items"])

    # 干燥预审不点亮
    from services import dries_svc
    pre = dries_svc.dry_precheck()
    dry_item = next(x for x in pre["items"] if x["dry_no"] == "DRY-06Q")
    assert dry_item["lit"] is False and dry_item["lamp"] == "red"
    st3, dry_body = call_api("GET", "/api/dries/dry-precheck", headers=login_headers())
    assert st3 == 200
    assert next(x for x in dry_body["items"] if x["dry_no"] == "DRY-06Q")["lit"] is False


def test_04_shadow_cannot_promote_while_chrome_still_low(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    shadow = _open_b()["shadow"]
    from services.crpen_ledger import LowChromeError, promote_shadow
    with pytest.raises(LowChromeError):
        promote_shadow(shadow["id"], actor="worker-b")
    from db import connect
    with connect() as conn:
        assert conn.execute(
            "SELECT status FROM cr_pen_shadow WHERE id=?", (shadow["id"],)
        ).fetchone()["status"] == "shadow"


# ---------------------------------------------------------------------------
# 3. 越线后：对账转正影子 -> 染色改读达标转鼓皮集合 -> 灯绿 / 干燥点亮
# ---------------------------------------------------------------------------
def test_05_after_cross_reconcile_promotes_shadow_and_tint_goes_green(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    shadow = _open_b()["shadow"]
    dye = _seed_dye_queue()
    _seed_dry()

    # 铬指针越线（追加达标读点）
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_OK, status="进行中")

    # 跨表双写对账：把越线鼓的在途影子转正（主中和 + 正式边同事务双写）
    from services import crpen_ledger, dyes_svc, dries_svc
    report = crpen_ledger.reconcile()
    promoted = [s for s in report.get("promoted_shadows", []) if s["drum_no"] == DRUM_LOW_SIX]
    assert promoted, report
    assert crpen_ledger is not None  # module alive

    from db import connect
    with connect() as conn:
        sh = conn.execute("SELECT status, voucher FROM cr_pen_shadow WHERE id=?",
                          (shadow["id"],)).fetchone()
        assert sh["status"] == "promoted"
        main = conn.execute("SELECT * FROM neutral_retan WHERE neut_no='NEUT-06B'").fetchone()
        edge = conn.execute("SELECT * FROM cr_pen_edge WHERE drum_no=?", (DRUM_LOW_SIX,)).fetchone()
        assert main is not None and edge is not None
        assert edge["voucher"] == sh["voucher"]
        assert edge["source"] == "promoted_shadow"
        assert edge["chrome_at_post"] == CHROME_OK

    # 染色改读达标转鼓皮集合
    colors = dyes_svc.colorable_hides()
    hit = next(c for c in colors if c["drum_no"] == DRUM_LOW_SIX)
    assert hit["hide_lot"] == HIDE_LOW_SIX
    assert hit["neut_no"] == "NEUT-06B"
    queue = dyes_svc.tint_queue()
    item = next(q for q in queue["queue"] if q["dye_no"] == dye["dye_no"])
    assert item["lamp"] == "green" and item["ready"] is True, item

    pre = dries_svc.dry_precheck()
    dry_item = next(x for x in pre["items"] if x["dry_no"] == "DRY-06Q")
    assert dry_item["lit"] is True and dry_item["lamp"] == "green"

    # HTTP 同码
    st, body = call_api("GET", "/api/dyes/tint-queue", headers=login_headers())
    assert st == 200
    assert next(q for q in body["queue"] if q["dye_no"] == "DYE-06Q")["lamp"] == "green"


# ---------------------------------------------------------------------------
# 4. 始终未越线：影子沉只读历史新轨，任何读面都不得引用
# ---------------------------------------------------------------------------
def test_06_never_crossed_shadow_sinks_to_readonly_history(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    shadow = _open_b()["shadow"]
    _seed_dye_queue()

    from services import crpen_ledger, dyes_svc
    sunk = crpen_ledger.sink_shadow(shadow["id"], actor="shift-lead")
    assert sunk["status"] == "sunk"

    active = crpen_ledger.list_shadows()
    assert all(s["id"] != shadow["id"] for s in active)
    history = crpen_ledger.list_shadows(include_history=True)
    assert any(s["id"] == shadow["id"] and s["status"] == "sunk" for s in history)

    # 沉轨后不得再转正
    with pytest.raises(ValueError):
        crpen_ledger.promote_shadow(shadow["id"], actor="shift-lead")

    # 染色依旧拉不到、灯依旧红
    assert all(c["drum_no"] != DRUM_LOW_SIX for c in dyes_svc.colorable_hides())
    q = dyes_svc.tint_queue()
    assert next(x for x in q["queue"] if x["dye_no"] == "DYE-06Q")["lamp"] == "red"

    st, body = call_api("GET", "/api/neuts/shadows?include_history=1", headers=login_headers())
    assert st == 200
    assert any(s["id"] == shadow["id"] and s["status"] == "sunk" for s in body["shadows"])


# ---------------------------------------------------------------------------
# 5. 禁止低铬皮借正式渗透读引用：即使存在伪造/漂移的正式边，读集合仍按铬指针分叉
# ---------------------------------------------------------------------------
def test_07_low_cr_drum_cannot_borrow_formal_penetration_reference(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    # 绕过门闩直接塞一条“正式行+渗透边”（模拟脏数据/半修）
    from db import connect, now_iso
    ts = now_iso()
    with connect() as conn:
        conn.execute(
            "INSERT INTO neutral_retan(neut_no,drum_no,retan_pct,status,note,actor,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("NEUT-FAKE", DRUM_LOW_SIX, 9.9, "正式", "伪造正式渗透", "cheat", ts, ts),
        )
        conn.execute(
            "INSERT INTO cr_pen_edge(edge_no,drum_no,neut_no,source,voucher,chrome_at_post,actor,created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("EDGE-FAKE-06", DRUM_LOW_SIX, "NEUT-FAKE", "direct", None, CHROME_LOW, "cheat", ts),
        )
        conn.commit()

    from services import dyes_svc, cr_gate, crpen_ledger
    assert all(c["drum_no"] != DRUM_LOW_SIX for c in dyes_svc.colorable_hides())
    board = cr_gate.board()
    row = next(d for d in board["drums"] if d["drum_no"] == DRUM_LOW_SIX)
    assert row["tint_lamp"] == "red"
    # 对账必须把“低铬指针下的正式边”报为越界漂移，而不是默默救绿
    report = crpen_ledger.reconcile()
    assert any(d["drum_no"] == DRUM_LOW_SIX and d["kind"] == "low_cr_formal_edge"
               for d in report["drift"])
