"""token 预算的估算单位（规格 2026-12-02 第 1.1、3.1 节）。

只用于改造前后的对比和防回退，不等于任何模型的真实 token 数；真实数字由 evals/agy 评测给出。
"""
from __future__ import annotations

import re

_CJK = re.compile(r"[　-〿㐀-䶿一-鿿＀-￯]")

BUDGETS: dict[str, int] = {
    "description": 170,
    "skill_body": 3500,
    "brief": 1500,
    "brief_backtest": 1800,
    "envelope_over_brief": 450,
    "query_topic": 1500,
    "scan_stdout": 600,
    "watchlist_md_top20": 2000,
    "alerts_stdout": 600,
}


def est(text: str) -> int:
    """CJK 字符每个计 1，其余字符每 3.2 个计 1，四舍五入。"""
    cjk = len(_CJK.findall(text))
    return round(cjk + (len(text) - cjk) / 3.2)
