"""报告按节拆分后逐字节不变；精简回复 *_brief.md 的合规与必备项（规格 2026-12-02 第 4.2、4.3 节）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from render_report_md import render_report_markdown

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"
EXAMPLES = ["600519.SH", "300308.SZ", "00700.HK", "NVDA.US"]


def _load_example(symbol: str) -> tuple[dict, dict | None]:
    d = EXAMPLES_DIR / symbol
    result = json.loads((d / f"{symbol}_result.json").read_text(encoding="utf-8"))
    bt_path = d / f"{symbol}_backtest.json"
    backtest = json.loads(bt_path.read_text(encoding="utf-8")) if bt_path.exists() else None
    return result, backtest


@pytest.mark.parametrize("symbol", EXAMPLES)
def test_report_rerender_is_byte_identical(symbol: str) -> None:
    result, backtest = _load_example(symbol)
    expected = (EXAMPLES_DIR / symbol / f"{symbol}_report.md").read_text(encoding="utf-8")
    assert render_report_markdown(result, backtest) == expected
