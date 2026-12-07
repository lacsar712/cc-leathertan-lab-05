# -*- coding: utf-8 -*-
"""LT05 红源 A · test_lt05_lowcr_a.py

工单口径（甲工程形态）：
  转鼓读点铬指针仍在门槛下（夹具：低铬六号 DRUM-06 = 6.0% < 门槛 8.0%），
  中和席不得落正式渗透行；甲方案 = 缺铬同事务整笔回撤，
  渗透主表 neutral_retan 零增，渗透边 cr_pen_edge / 旁路账册 / 影子条 /
  审计边路皆不动；挡板文案必须挂在转鼓读点上；低铬标记由铬指针派生，
  状态洗抬/改注记都不得把它洗掉，只有铬针越线才转绿。

纪律：本文件在实现前单独运行必须见红（ImportError / 断言失败），
不得 skip，不得先改实现。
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
    lt_db,  # noqa: F401  (pytest fixture)
    set_drum_reading,
    table_counts,
)


def _post_a(actor: str = "worker-a", neut_no: str = "NEUT-06A", **over):
    from services import neuts_svc
    payload = {
        "neut_no": neut_no,
        "drum_no": DRUM_LOW_SIX,
        "retan_pct": 3.2,
        "status": "进行中",
        "note": "低铬偷渗透-甲",
        "form": "A",
    }
    payload.update(over)
    return neuts_svc.post_penetration(payload, actor)


# ---------------------------------------------------------------------------
# 0. 复现夹具本身：低铬六号读点挂红
# ---------------------------------------------------------------------------
def test_00_fixture_low_cr_six_read_point_is_red(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    from services import cr_gate
    rp = cr_gate.read_point(DRUM_LOW_SIX)
    assert rp["found"] is True
    assert rp["chrome_pct"] == CHROME_LOW
    assert rp["threshold"] == 8.0
    assert rp["low"] is True
    assert rp["cr_lamp"] == "red"


# ---------------------------------------------------------------------------
# 1. 失败测甲：低铬下渗透行不得增——同事务整笔回撤，所有边路零动
# ---------------------------------------------------------------------------
def test_01_plan_a_low_cr_penetration_rolls_back_whole_transaction(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    before = table_counts()

    from services.crpen_ledger import LowChromeError
    with pytest.raises(LowChromeError) as ei:
        _post_a()
    assert ei.value.code == "LOW_CHROME"
    assert DRUM_LOW_SIX in str(ei.value) or "铬" in str(ei.value)

    after = table_counts()
    # 当班核对一：渗透主表零增
    assert after["neutral_retan"] == before["neutral_retan"], "渗透主表不得新增正式行"
    # 渗透边（跨表双写的另一边）零增
    assert after["cr_pen_edge"] == before["cr_pen_edge"]
    # 甲方案不得触碰乙的旁路账册/影子条
    assert after["neut_wish"] == before["neut_wish"]
    assert after["cr_pen_shadow"] == before["cr_pen_shadow"]
    # 边路审计也不得留下“已落账”痕迹
    assert after["audit_log"] == before["audit_log"]

    from db import connect
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM neutral_retan WHERE neut_no=?", ("NEUT-06A",)
        ).fetchone()["c"]
    assert n == 0, "NEUT-06A 必须随事务整笔回撤"


def test_02_plan_a_http_endpoint_returns_400_low_cr_code_and_writes_nothing(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    before = table_counts()
    st, body = call_api(
        "POST", "/api/neuts/penetrate",
        {"neut_no": "NEUT-06A-H", "drum_no": DRUM_LOW_SIX,
         "retan_pct": 3.2, "form": "A"},
        headers=login_headers(),
    )
    assert st == 400, body
    assert body.get("code") == "LOW_CHROME", body
    assert table_counts()["neutral_retan"] == before["neutral_retan"]


def test_03_generic_neuts_write_is_likewise_sealed_at_low_cr(lt_db):
    """绕过新端点直打通用中和写口，也必须被同一铬门封住（禁旁路落账）。"""
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    from services import neuts_svc
    with pytest.raises(ValueError):
        neuts_svc.create_item(
            {"neut_no": "NEUT-06X", "drum_no": DRUM_LOW_SIX,
             "retan_pct": 3.0, "status": "进行中"},
            "worker-x",
        )
    from db import connect
    with connect() as conn:
        assert conn.execute(
            "SELECT COUNT(*) AS c FROM neutral_retan WHERE neut_no='NEUT-06X'"
        ).fetchone()["c"] == 0


# ---------------------------------------------------------------------------
# 2. 当班核对二：挡板文案挂转鼓读点（大屏/读点接口同码）
# ---------------------------------------------------------------------------
def test_04_baffle_copy_hangs_on_drum_read_point(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW)
    from services import cr_gate
    rp = cr_gate.read_point(DRUM_LOW_SIX)
    assert rp["low"] is True
    assert rp["baffle"] and "门槛" in rp["baffle"]
    assert DRUM_LOW_SIX in rp["baffle"]
    # 统一看板合同：列表/大屏/策略/中和/染色共用
    board = cr_gate.board()
    row = next(d for d in board["drums"] if d["drum_no"] == DRUM_LOW_SIX)
    assert row["cr_lamp"] == "red"
    assert row["baffle"] == rp["baffle"]
    # HTTP 读点面
    st, body = call_api("GET", f"/api/cr-gate/state?drum_no={DRUM_LOW_SIX}",
                        headers=login_headers())
    assert st == 200, body
    assert body["low"] is True and body["cr_lamp"] == "red"
    assert "门槛" in body["baffle"]


# ---------------------------------------------------------------------------
# 3. 当班核对三：低铬标记不洗抬（状态/备注操作洗不掉，只随铬针越线转绿）
# ---------------------------------------------------------------------------
def test_05_low_cr_marker_survives_status_wash_and_follows_pointer(lt_db):
    drum = set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_LOW, status="待开")
    from services import cr_gate, drums_svc
    assert cr_gate.read_point(DRUM_LOW_SIX)["cr_lamp"] == "red"

    # 把鼓状态洗成“进行中/已完成”也不能抬低铬标记
    drums_svc.update_status(drum["id"], "进行中", "worker-a")
    drums_svc.update_status(drum["id"], "已完成", "worker-a")
    rp = cr_gate.read_point(DRUM_LOW_SIX)
    assert rp["low"] is True and rp["cr_lamp"] == "red"
    assert rp["status"] == "已完成"  # 状态确实被洗了，标记却没被抬

    # 追加一条更低的读点（6.0 -> 5.2），标记依旧红
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, 5.2, status="进行中",
                     note="补读仍低")
    assert cr_gate.read_point(DRUM_LOW_SIX)["chrome_pct"] == 5.2
    assert cr_gate.read_point(DRUM_LOW_SIX)["cr_lamp"] == "red"

    # 铬针真正越线（新增达标读点 12.5）后，标记才转绿——标记是派生量不是可洗字段
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_OK, status="进行中")
    rp_ok = cr_gate.read_point(DRUM_LOW_SIX)
    assert rp_ok["low"] is False and rp_ok["cr_lamp"] == "green"


# ---------------------------------------------------------------------------
# 4. 越线后甲方案正常落正式渗透（正向对照，证明门不是“一律拒绝”）
# ---------------------------------------------------------------------------
def test_06_plan_a_after_chrome_crosses_threshold_posts_formal_row(lt_db):
    set_drum_reading(DRUM_LOW_SIX, HIDE_LOW_SIX, CHROME_OK)
    before = table_counts()
    res = _post_a(neut_no="NEUT-06A-OK")
    assert res["outcome"] == "formal"
    after = table_counts()
    assert after["neutral_retan"] == before["neutral_retan"] + 1
    assert after["cr_pen_edge"] == before["cr_pen_edge"] + 1
    edge = res["edge"]
    assert edge["drum_no"] == DRUM_LOW_SIX
    assert edge["chrome_at_post"] == CHROME_OK
    assert edge["source"] == "direct"
