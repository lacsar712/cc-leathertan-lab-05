# -*- coding: utf-8 -*-
"""LT05 红测共享夹具：每个用例独立 sqlite 数据目录，隔离 db.DB_PATH。

三个红测源（lowcr_a / tintgate_b / crpenrace）共用本层，
保证“先夹具低铬六号偷渗透复现挂红”可重复、无外部服务依赖。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import db  # noqa: E402

# 工单钉死的门槛与夹具口径
CR_THRESHOLD = 8.0
DRUM_LOW_SIX = "DRUM-06"   # 低铬六号
HIDE_LOW_SIX = "HIDE-06"
CHROME_LOW = 6.0           # 门槛下（< 8.0）
CHROME_OK = 12.5           # 越线（>= 8.0）

LT05_TABLES = [
    "raw_hide",
    "lime_unhair",
    "pickle_bath",
    "tan_drum",
    "neutral_retan",
    "dye_fatliquor",
    "dry_set",
    "tan_cert",
    "users",
    "audit_log",
    "neut_wish",
    "cr_pen_shadow",
    "cr_pen_edge",
]


@pytest.fixture
def lt_db(tmp_path, monkeypatch):
    """把 db 模块的库路径重定向到临时目录并建表。"""
    data_dir = tmp_path / "lt_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("LEATHERTAN_DATA", str(data_dir))
    db.DATA = data_dir
    db.DB_PATH = data_dir / "leathertan.sqlite3"
    db.ensure_db()
    return data_dir


def set_drum_reading(drum_no: str, hide_lot: str, chrome_pct: float,
                     status: str = "进行中", actor: str = "lt05-fixture",
                     note: str = "lt05 转鼓读点夹具") -> dict:
    """通过正式转鼓写口追加一条铬指针读点（同鼓号多条，最新一条为读点现值）。"""
    from services import drums_svc
    return drums_svc.create_item(
        {
            "drum_no": drum_no,
            "hide_lot": hide_lot,
            "chrome_pct": chrome_pct,
            "status": status,
            "note": note,
        },
        actor,
    )


def table_counts() -> dict[str, int]:
    out: dict[str, int] = {}
    with db.connect() as conn:
        for table in LT05_TABLES:
            try:
                out[table] = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
            except Exception:
                out[table] = -1  # 新表尚未建（红态/未实现）
    return out


def login_headers(username: str = "dispatcher", password: str = "leathertan") -> dict[str, str]:
    """走 auth 内存会话拿 token，供 http_core.handle 直调（无需起 litestar）。"""
    from auth import ensure_users, login
    ensure_users()
    token = login(username, password)
    assert token, "登录夹具失败"
    return {"X-Leathertan-Token": token}


def call_api(method: str, path: str, body: dict | None = None,
             headers: dict | None = None, cookies: dict | None = None):
    """直调框架无关处理器，返回 (status, payload)；JSON 响应解析为 dict/list。"""
    from http_core import handle
    st, raw, ct, _set_c, _del_c, _redir = handle(
        method, path, body or {}, cookies or {}, headers or {},
    )
    payload = None
    if raw:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = raw.decode("utf-8", errors="replace")
    return st, payload
