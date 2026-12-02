"""TradingView 复刻功能回归测试（全部离线使用录制真实行情，不访问网络）：
1. 扩展指标（OBV / MFI / CMF / KDJ / CCI / Will%R / Keltner / TTM Squeeze / Ichimoku / Auto-AVWAP / Pivot Points）因果不变性；
2. 高级 SMC（CHoCH / EQH-EQL / Premium-Discount / HH-HL-LH-LL）与扩展背离/压缩形态（MACD/OBV/Hidden RSI/Inside Bar/NR4/NR7）；
3. 多周期客观指标矩阵（1D/1W/1M）跨 --days 窗口不变性与无概率话术校验；
4. 模块化 TradingView 离线交互看板（体积预算、零 CDN、JS 语法校验、Strategy Tester 与 +Compare 叠加）；
5. 多市场 Watchlist 批量扫描器（基准缓存、单标的故障隔离、四宫格工作台）与条件告警巡检引擎。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import load_recorded, load_v6

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def test_tv_indicators_causality_and_bounds() -> None:
    import indicators as ind

    bars = load_recorded("sina_daily/sh600519.json")
    cut = 300
    sub = bars[:cut]
    shocked = [dict(b) for b in sub] + [
        {**b, "open": b["open"] * 5, "high": b["high"] * 5.5, "low": b["low"] * 4.5, "close": b["close"] * 5, "volume": b["volume"] * 10}
        for b in bars[cut : cut + 25]
    ]

    r_sub = ind.compute_all_indicators(sub)
    r_ext = ind.compute_all_indicators(shocked)
    for key in ("obv", "mfi14", "cmf20", "cci20", "willr14"):
        assert r_sub["series"][key][-1] == pytest.approx(r_ext["series"][key][cut - 1], rel=1e-9)
    for k in ("k", "d", "j"):
        assert r_sub["series"]["kdj"][k][-1] == pytest.approx(r_ext["series"]["kdj"][k][cut - 1], rel=1e-9)
    for k in ("upper", "mid", "lower"):
        assert r_sub["series"]["keltner"][k][-1] == pytest.approx(r_ext["series"]["keltner"][k][cut - 1], rel=1e-9)
    assert r_sub["series"]["ttm_squeeze"]["on"][-1] == r_ext["series"]["ttm_squeeze"]["on"][cut - 1]
    assert r_sub["series"]["ttm_squeeze"]["state"][-1] == r_ext["series"]["ttm_squeeze"]["state"][cut - 1]
    for k in ("tenkan", "kijun", "span_a", "span_b"):
        assert r_sub["series"]["ichimoku"][k][-1] == pytest.approx(r_ext["series"]["ichimoku"][k][cut - 1], rel=1e-9)

    tv = r_sub["snapshot"]["tv_indicators"]
    assert 0.0 <= tv["mfi14"] <= 100.0
    assert -1.0 <= tv["cmf20"] <= 1.0
    assert -100.0 <= tv["willr14"] <= 0.0
    assert tv["ichimoku_cloud_position"] in ("ABOVE_CLOUD", "IN_CLOUD", "BELOW_CLOUD")
    assert tv["pivot_points"]["weekly"] is not None
    assert tv["pivot_points"]["monthly"] is not None
    assert tv["pivot_points"]["monthly"]["classic"]["r1"] > tv["pivot_points"]["monthly"]["classic"]["s1"]


def test_advanced_smc_and_extended_divergences_on_recorded_data() -> None:
    import indicators as ind
    import patterns as pat

    bars = load_recorded("yahoo_daily/NVDA.json")[-200:]
    all_ind = ind.compute_all_indicators(bars)
    pivs = pat.causal_swing_pivots(bars, reversal_thr=0.05)
    base_smc = pat.detect_smc_structures(bars, pivs, all_ind["series"]["atr14"])
    enriched = pat.enhance_smc_structures(bars, pivs, all_ind["series"]["atr14"], base_smc)

    # 原有核心字段逐项不变
    assert enriched["fvgs"] == base_smc["fvgs"]
    assert enriched["order_blocks"] == base_smc["order_blocks"]
    assert enriched["structure_breaks"] == base_smc["structure_breaks"]
    assert isinstance(enriched["choch"], list)
    assert isinstance(enriched["liquidity_pools"], list)
    assert enriched["premium_discount"] is not None
    assert enriched["premium_discount"]["current_zone"] in ("PREMIUM", "EQUILIBRIUM", "DISCOUNT")
    assert len(enriched["pivot_labels"]) > 0
    assert all(p["label"] in ("H", "L", "HH", "LH", "EQH", "HL", "LL", "EQL") for p in enriched["pivot_labels"])

    ext_div = pat.detect_extended_divergences(
        bars, pivs, all_ind["series"]["rsi14"], all_ind["series"]["macd"]["hist"], all_ind["series"]["obv"], all_ind["series"]["atr14"]
    )
    comp = pat.detect_compression_bars(bars, all_ind["series"]["atr14"], lookback=30)
    assert isinstance(ext_div, list)
    assert isinstance(comp, list)
    assert all(p["category"] == "compression" for p in comp)


def test_mtf_technicals_days_invariance_and_no_probability_wording(replay_recorded, tmp_path: Path) -> None:
    from analyze_and_forecast import run_pipeline

    r60 = run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", "display_bars": 60, "horizon_bars": 15}, tmp_path / "d60")
    r240 = run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", "display_bars": 240, "horizon_bars": 15}, tmp_path / "d240")
    res60, ch60 = load_v6(r60)
    res240, ch240 = load_v6(r240)

    # 跨 --days 窗口不变性
    assert res60["indicators"]["tv_indicators"] == res240["indicators"]["tv_indicators"]
    assert res60["indicators"]["mtf_technicals"] == res240["indicators"]["mtf_technicals"]
    assert res60["structure"]["smc"] == res240["structure"]["smc"]
    assert res60["structure"]["extended_patterns"] == res240["structure"]["extended_patterns"]

    # 1D/1W/1M 离线序列完整导出到 chart_data.json
    assert len(ch240["bars"]) == 240
    assert len(ch240["weekly_bars"]) > 20
    assert len(ch240["monthly_bars"]) >= 10
    assert "ema20" in ch240["bars"][-1] and "macd_dif" in ch240["bars"][-1] and "kdj_k" in ch240["bars"][-1] and "ichi_a" in ch240["bars"][-1]
    mtf_txt = json.dumps(res60["indicators"]["mtf_technicals"], ensure_ascii=False)
    for forbidden in ("强烈买入", "强烈卖出", "胜率", "概率"):
        assert forbidden not in mtf_txt


def test_tv_dashboard_controls_strategy_tester_compare_and_cf_budget(replay_recorded, tmp_path: Path) -> None:
    from analyze_and_forecast import run_pipeline

    rep = run_pipeline(
        {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", "display_bars": 120, "horizon_bars": 15},
        output_dir=tmp_path,
        run_backtest=True,
        backtest_step=15,
        compare_symbol="000300.SH",
    )
    html_path = Path(rep["rendered_paths"]["dashboard_html"])
    html_text = html_path.read_text(encoding="utf-8")
    _, chart = load_v6(rep)

    # Cloudflare Worker 单文件预算（含全部内联 JS/CSS + 1D/1W/1M 序列 + 回测明细仍远小于 1MB）
    assert html_path.stat().st_size < 700 * 1024, f"dashboard HTML too large: {html_path.stat().st_size}"
    assert "https://cdn" not in html_text
    assert chart["compare"] is not None and len(chart["compare"]["series"]) > 20
    assert chart["backtest_viz"] is not None and isinstance(chart["backtest_viz"]["equity_curve"], list)

    # 核心 TradingView UI 控件与工具栏齐全
    for token in (
        'data-tf="1W"', 'data-tf="1M"', 'data-scale="log"', 'data-scale="pct"',
        'data-cstyle="hollow"', 'data-cstyle="heikin"',
        'data-tool="measure"', 'data-tool="trendline"', 'data-tool="fib"',
        'data-tool="avwap_click"', 'data-tool="frvp"', 'data-tool="long_pos"', 'data-tool="short_pos"',
        'data-layer="vpvr"', 'data-layer="ichimoku"', 'data-layer="supertrend"', 'data-layer="avwap"',
        'data-sub="kdj"', 'data-sub="obv"', 'data-sub="sqz"',
        'id="barReplayPlayBtn"', 'id="equityCanvas"', 'id="tradesTableBody"',
    ):
        assert token in html_text, f"Dashboard missing expected TradingView control: {token}"

    # Node.js 语法校验：确保内联 JS 零语法错误
    node = shutil.which("node")
    if node:
        scripts = re.findall(r"<script>(.*?)</script>", html_text, re.S)
        assert scripts
        js_file = tmp_path / "check_syntax.js"
        js_file.write_text(scripts[-1], encoding="utf-8")
        subprocess.run([node, "--check", str(js_file)], check=True, capture_output=True, text=True, timeout=15)


def test_watchlist_scanner_and_alerts_end_to_end(replay_recorded, tmp_path: Path) -> None:
    from check_alerts import check_alerts, export_alerts_from_result, export_alerts_from_watchlist
    from scan_watchlist import scan_watchlist

    wl_dir = tmp_path / "wl"
    summary = scan_watchlist(
        ["600519.SH", "000001.SH", "00700.HK", "NVDA.US", "BAD_SYM_XYZ"],
        wl_dir,
        render_charts=False,
        max_workers=2,
        delay_ms=0,
    )
    assert summary["status"] == "ok"
    assert summary["succeeded_count"] == 4
    assert summary["failed_count"] == 1
    wl_json = json.loads((wl_dir / "watchlist_screener.json").read_text(encoding="utf-8"))
    assert len(wl_json["items"]) == 4
    assert wl_json["errors"][0]["symbol"] == "BAD_SYM_XYZ"
    wb_html = (wl_dir / "watchlist_workbench.html").read_text(encoding="utf-8")
    assert "2×2 四宫格同屏对比" in wb_html and "https://cdn" not in wb_html
    assert (wl_dir / "watchlist_workbench.html").stat().st_size < 300 * 1024

    # Node.js 检查工作台 JS 语法
    node = shutil.which("node")
    if node:
        scripts = re.findall(r"<script>(.*?)</script>", wb_html, re.S)
        js_file = tmp_path / "wl_syntax.js"
        js_file.write_text(scripts[-1], encoding="utf-8")
        subprocess.run([node, "--check", str(js_file)], check=True, capture_output=True, text=True, timeout=15)

    # 告警导出与离线巡检
    alerts = export_alerts_from_watchlist(wl_json)
    assert len(alerts) >= 8
    bars_600519 = load_recorded("sina_daily/sh600519.json")
    chk = check_alerts(
        [a for a in alerts if a["symbol"] == "600519.SH"],
        bars_by_symbol={"600519.SH": bars_600519},
        allow_network=False,
    )
    assert chk["status"] == "ok"
    assert chk["error_count"] == 0
    assert chk["triggered_count"] + chk["pending_count"] == len([a for a in alerts if a["symbol"] == "600519.SH"])

    # 单股 result.json 告警导出同样工作
    from analyze_and_forecast import run_pipeline

    rep = run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", "display_bars": 120, "horizon_bars": 15}, tmp_path / "single")
    res, _ = load_v6(rep)
    single_alerts = export_alerts_from_result(res)
    assert any(a["kind"] == "BREAKOUT_UP" for a in single_alerts)
    assert any(a["kind"] == "STOP_LOSS_HIT" for a in single_alerts)
