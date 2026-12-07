# -*- coding: utf-8 -*-
"""皮革鞣制台 · 行业规则册（功能题切口预留；LT05 起 hint 正确插值工序名）。"""
from __future__ import annotations
from typing import Any

CHAIN = '生皮点收 → 浸灰脱毛 → 软化浸酸 → 鞣制转鼓 → 中和复鞣 → 染色加脂 → 干燥定型 → 出厂鞣制签'
FORBID = '轧染色牢度/硫变仪/层压抽真空/奶酪盐渍/渥堆翻堆/宝石切向/钟表游丝'
PRODUCT = 'cc-leathertan-lab'

_TRIAL_STATES = {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}


def _entry(step: int, slug: str, title: str, table: str, row: dict[str, Any] | None,
           default_status: str) -> dict[str, Any]:
    status = str((row or {}).get("status") or default_status)
    return {
        "step": step,
        "slug": slug,
        "title": title,
        "table": table,
        "status": status,
        "default_status": default_status,
        "hint": f"{title}当前态={status}；主链={CHAIN}",
    }


def _blockers(info: dict[str, Any], trial_hint: str) -> list[str]:
    out: list[str] = []
    if info["status"] in _TRIAL_STATES:
        out.append(trial_hint)
    if info["status"] in {"失败"}:
        out.append(f"{info['title']}失败档禁止签发类写口")
    return out


def rule_hides_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """生皮点收入口规则：状态与邻工序对照。"""
    return _entry(1, 'hides', '生皮点收', 'raw_hide', row, '草稿')


def rule_hides_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """生皮点收阻断文案（基线占位，出题时钉死真门闩）。"""
    return _blockers(rule_hides_entry(row), "生皮点收仍为试/草稿档，下游正式写口应拒")


def rule_limes_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """浸灰脱毛入口规则：状态与邻工序对照。"""
    return _entry(2, 'limes', '浸灰脱毛', 'lime_unhair', row, '试灰')


def rule_limes_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """浸灰脱毛阻断文案（基线占位，出题时钉死真门闩）。"""
    return _blockers(rule_limes_entry(row), "浸灰脱毛仍为试/草稿档，下游正式写口应拒")


def rule_pickles_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """软化浸酸入口规则：状态与邻工序对照。"""
    return _entry(3, 'pickles', '软化浸酸', 'pickle_bath', row, '试酸')


def rule_pickles_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """软化浸酸阻断文案（基线占位，出题时钉死真门闩）。"""
    return _blockers(rule_pickles_entry(row), "软化浸酸仍为试/草稿档，下游正式写口应拒")


def rule_drums_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """鞣制转鼓入口规则：状态与邻工序对照。"""
    return _entry(4, 'drums', '鞣制转鼓', 'tan_drum', row, '待开')


def rule_drums_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """鞣制转鼓阻断文案（LT05：低铬门闩由 services.cr_gate 钉死）。"""
    return _blockers(rule_drums_entry(row), "鞣制转鼓仍为试/草稿档，下游正式写口应拒")


def rule_neuts_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """中和复鞣入口规则：状态与邻工序对照。"""
    return _entry(5, 'neuts', '中和复鞣', 'neutral_retan', row, '进行中')


def rule_neuts_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """中和复鞣阻断文案（LT05：铬未越线封中和落账，见 cr_gate/crpen_ledger）。"""
    return _blockers(rule_neuts_entry(row), "中和复鞣仍为试/草稿档，下游正式写口应拒")


def rule_dyes_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """染色加脂入口规则：状态与邻工序对照。"""
    return _entry(6, 'dyes', '染色加脂', 'dye_fatliquor', row, '待染')


def rule_dyes_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """染色加脂阻断文案（LT05：配色灯只读达标正式渗透集合）。"""
    return _blockers(rule_dyes_entry(row), "染色加脂仍为试/草稿档，下游正式写口应拒")


def rule_dries_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """干燥定型入口规则：状态与邻工序对照。"""
    return _entry(7, 'dries', '干燥定型', 'dry_set', row, '未干')


def rule_dries_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """干燥定型阻断文案（LT05：预审灯随铬门/正式渗透）。"""
    return _blockers(rule_dries_entry(row), "干燥定型仍为试/草稿档，下游正式写口应拒")


def rule_certs_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """出厂鞣制签入口规则：状态与邻工序对照。"""
    return _entry(8, 'certs', '出厂鞣制签', 'tan_cert', row, '草稿')


def rule_certs_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """出厂鞣制签阻断文案（基线占位，出题时钉死真门闩）。"""
    return _blockers(rule_certs_entry(row), "出厂鞣制签仍为试/草稿档，下游正式写口应拒")


def all_rule_entries() -> list[dict[str, Any]]:
    return [
        rule_hides_entry(),
        rule_limes_entry(),
        rule_pickles_entry(),
        rule_drums_entry(),
        rule_neuts_entry(),
        rule_dyes_entry(),
        rule_dries_entry(),
        rule_certs_entry(),
    ]


def rules_bundle() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "chain": CHAIN,
        "forbid": FORBID,
        "entries": all_rule_entries(),
    }
