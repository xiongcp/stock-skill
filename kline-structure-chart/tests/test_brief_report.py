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


import data_gateway  # noqa: E402
from analyze_and_forecast import run_pipeline  # noqa: E402
from conftest import RECORDED_DIR, load_v6  # noqa: E402
from lint_response import lint_agent_response  # noqa: E402
from render_report_md import (  # noqa: E402
    DISCLAIMER,
    LIMIT_20_NOTE_CN,
    RISK_LEAD_CN,
    STRUCTURE_LEAD_CN,
    render_brief_markdown,
)
from test_v6_contract import KEYPATH_CONFIGS, REQ_BASE  # noqa: E402
from token_budget import BUDGETS, est  # noqa: E402

REQUIRED_PARTS = (
    "精简版",
    "**数据**：数据截至",
    "**大盘**：",
    "**正常波动范围**：",
    f"**风控**：{RISK_LEAD_CN}",
    f"**结构**：{STRUCTURE_LEAD_CN}",
    "这是确定性规则加权分，不是胜率，也不是上涨概率。",
    "- 当前评级「",
    "**可继续追问**：",
    DISCLAIMER,
)


def _assert_brief_contract(brief: str, result: dict, backtest: dict | None) -> None:
    assert lint_agent_response(brief, result, backtest) == []
    for part in REQUIRED_PARTS:
        assert part in brief, part
    positions = [brief.find(part) for part in REQUIRED_PARTS]
    assert positions == sorted(set(positions)), f"必备项顺序错误：{positions}"
    if result["verdict"]["risk_veto"]:
        assert 0 <= brief.find("【风控否决：") < 250
    if result["quality"]["status"] == "PARTIAL":
        assert "【数据说明（PARTIAL）：" in brief[:500]
    assert ("**回测**：" in brief) == (backtest is not None)


@pytest.mark.parametrize(
    "config_id",
    [pytest.param(c, marks=pytest.mark.slow) if "backtest" in c else c for c in KEYPATH_CONFIGS],
)
def test_brief_from_recorded_configs_is_lint_clean_and_complete(replay_recorded, tmp_path: Path, config_id: str) -> None:
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    assert result["files"]["brief_md"] == f"{result['meta']['symbol']}_brief.md"
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    bt_path = rep["rendered_paths"].get("backtest_json")
    backtest = json.loads(Path(bt_path).read_text(encoding="utf-8")) if bt_path else None
    _assert_brief_contract(brief, result, backtest)
    assert brief == render_brief_markdown(result, backtest)


def test_brief_partial_local_file_keeps_veto_then_partial_on_top(tmp_path: Path) -> None:
    """Review Focus 2：缺基准（PARTIAL）与风控否决同时出现时，否决在前 250 字内，PARTIAL 告警在前 500 字内。"""
    rep = run_pipeline(
        {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE},
        output_dir=tmp_path,
        input_path=RECORDED_DIR / "sina_daily" / "sh600519.json",
        allow_network=False,
    )
    result, _ = load_v6(rep)
    assert result["quality"]["status"] == "PARTIAL" and result["verdict"]["risk_veto"]
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    _assert_brief_contract(brief, result, None)
    assert brief.find("【风控否决：") < brief.find("【数据说明（PARTIAL）：")
    assert "缺少大盘基准行情" in brief


def test_brief_unavailable_has_no_prices() -> None:
    result, _ = _load_example("600519.SH")
    result = {**result, "quality": {**result["quality"], "status": "UNAVAILABLE"}}
    brief = render_brief_markdown(result)
    assert "数据不可用，不提供任何价位、区间与结论。" in brief and DISCLAIMER in brief
    assert lint_agent_response(brief, result) == []
    assert "止损" not in brief and "TP1" not in brief


def test_brief_discloses_benchmark_lag_on_top(replay_recorded, monkeypatch, tmp_path: Path) -> None:
    recorded_fetch = data_gateway.fetch_sina_daily_bars

    def fetch(code: str, datalen: int = 450) -> list[dict]:
        rows = recorded_fetch(code, datalen)
        return rows[:-1] if code == "sh000300" else rows  # 只截掉基准最后一根，制造基准落后一个交易日

    monkeypatch.setattr(data_gateway, "fetch_sina_daily_bars", fetch)
    rep = run_pipeline({"market": "CN", "symbol": "600519.SH", "asset_type": "equity", "as_of": "2026-10-15"}, output_dir=tmp_path)
    result, _ = load_v6(rep)
    assert result["market_context"]["benchmark_lag_sessions"] == 1
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    _assert_brief_contract(brief, result, None)
    head = brief[:500]
    assert all(s in head for s in ("基准待同日确认", "基准截至 2026-10-14", "相对强弱截至 2026-10-14", "数据截至 2026-10-15"))


def test_brief_lists_short_plan_followup_only_when_available() -> None:
    import copy

    result, _ = _load_example("00700.HK")
    assert result["plan"]["short"]["available"] is True
    assert "做空计划" in render_brief_markdown(result).split("**可继续追问**：")[1]
    no_short = copy.deepcopy(result)
    no_short["plan"]["short"]["available"] = False
    brief = render_brief_markdown(no_short)
    assert "做空计划" not in brief
    assert lint_agent_response(brief, no_short) == []


@pytest.mark.parametrize("symbol", EXAMPLES)
def test_brief_on_examples_within_budget(symbol: str) -> None:
    result, backtest = _load_example(symbol)
    for bt in ([None, backtest] if backtest else [None]):
        brief = render_brief_markdown(result, bt)
        _assert_brief_contract(brief, result, bt)
        limit = BUDGETS["brief_backtest"] if bt else BUDGETS["brief"]
        assert est(brief) <= limit, (symbol, est(brief))
        limit_pct = result["plan"]["long"]["market_microstructure"].get("daily_price_limit_pct")
        assert (LIMIT_20_NOTE_CN in brief) == (limit_pct is not None and abs(float(limit_pct) - 0.20) < 1e-9)
