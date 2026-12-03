"""v6 输出契约：去预测化、schema、体积预算与命令行信封（只用录制的真实行情）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from analyze_and_forecast import run_pipeline  # noqa: E402

REQ_BASE = {"display_bars": 120, "structure_bars": 120, "horizon_bars": 15}


def _cn_moutai(tmp_path: Path, request_extra: dict | None = None, **kw) -> dict:
    return run_pipeline(
        {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE, **(request_extra or {})},
        output_dir=tmp_path,
        **kw,
    )


def test_reversal_layer_removed(replay_recorded, tmp_path: Path) -> None:
    import risk

    rep = _cn_moutai(tmp_path)
    assert "high_conviction_plan" not in rep["triple_barrier_plan"]
    dec = rep["meta_labeling_decision"]
    assert not any(k.startswith("high_conviction") for k in dec)
    assert "decision_probability" not in dec
    for name in ("detect_high_conviction_rebound", "high_conviction_plan_levels", "HC_PAUSE_REASONS"):
        assert not hasattr(risk, name)


def test_judgment_layer_removed(replay_recorded, tmp_path: Path) -> None:
    rep = _cn_moutai(tmp_path)
    assert "judgment_pack" not in rep
    assert not list(tmp_path.glob("*_judgment_pack.json"))
    for name in ("judgment.py", "validate_judgment.py", "score_judgments.py"):
        assert not (SCRIPTS / name).exists()
    md = Path(rep["rendered_paths"]["report_md"]).read_text(encoding="utf-8")
    assert "研判" not in md


def test_price_whitelist_moved_to_price_text() -> None:
    from price_text import collect_price_whitelist, price_in_whitelist

    wl = collect_price_whitelist(
        {"plan": {"stop_loss_barrier": 12.346, "risk_reward_ratio": 1.4, "entry_zone": [12.5, 12.8]}},
        price_decimals=2,
        recent_bars=[{"close": 13.0, "volume": 1000.0}],
    )
    assert wl["prices"] == [12.35, 12.5, 12.8, 13.0]  # 盈亏比（ratio）与成交量不是价格
    assert price_in_whitelist(12.34, wl["prices"], wl["tolerance"])
    assert not price_in_whitelist(1.4, wl["prices"], wl["tolerance"])


def test_historical_frequency_removed(replay_recorded, tmp_path: Path) -> None:
    rep = _cn_moutai(
        tmp_path,
        request_extra={"account_equity": 500000, "max_risk_pct": 0.01},
        run_backtest=True,
        backtest_step=20,
    )
    # pytest 的 tmp_path 目录名由测试函数名截断而来，会含 "historical_frequency"，先剔除再查字段
    text = json.dumps({k: v for k, v in rep.items() if k != "rendered_paths"}, ensure_ascii=False).replace(str(tmp_path), "")
    for token in ("historical_frequency", "time_window_bars", "target_freq", "bars_to_target"):
        assert token not in text
    bt = json.loads(Path(rep["rendered_paths"]["backtest_json"]).read_text(encoding="utf-8"))
    assert bt["schema_version"] == "6.0.0"
    assert "scenario_frequency_brier" not in bt["backtest"]
    assert "multi_scenarios_base_rates" not in bt["causal_replay_audit"]["modules_audited"]
    assert not (SCRIPTS / "base_rates.py").exists()


def test_scenario_fan_removed(replay_recorded, tmp_path: Path) -> None:
    rep = _cn_moutai(tmp_path)
    assert "scenario_conditional_fan" not in rep["future_projection_15d"]
    html_text = Path(rep["rendered_paths"]["dashboard_html"]).read_text(encoding="utf-8")
    assert 'data-layer="scenario_fan"' not in html_text and "情景混合" not in html_text
    md = Path(rep["rendered_paths"]["report_md"]).read_text(encoding="utf-8")
    assert "情景混合" not in md


from conftest import load_v6  # noqa: E402

V6_TOP = {
    "schema_version", "meta", "quality", "verdict", "market_context", "structure", "indicators",
    "scenarios", "plan", "volatility_range", "quotable_prices", "files", "reproducibility",
}
FORBIDDEN_KEY_PARTS = ("probability", "frequency", "freq", "high_conviction", "judgment", "brier", "analogue")


def test_response_lint_checks_next_session_price_range(replay_recorded, tmp_path: Path) -> None:
    from lint_response import lint_agent_response

    report = run_pipeline({"market": "CN", "symbol": "600519.SH", "asset_type": "equity",
                           "as_of": "2026-10-15"}, output_dir=tmp_path)
    result, _ = load_v6(report)
    limits = result["plan"]["next_session_limits"]
    assert limits["day"] == "2026-10-16"
    assert limits["upper_price"] > result["structure"]["last_close"] > limits["lower_price"]
    inside, outside = limits["upper_price"], limits["upper_price"] + 0.1
    text = "风控否决。仅供研究参考，不构成投资建议。"
    assert not lint_agent_response(f"{text} 次日观察价位 {inside:.2f}。", result)
    assert any("次日可达价域" in e for e in lint_agent_response(f"{text} 次日观察价位 {inside:.2f}~{outside:.2f}。", result))
    two_zones = f"{text} 明日冲高至 **`{inside - 1:.2f}~{inside:.2f}` 区间**或 **`{outside:.2f}~{outside + 1:.2f}` 缺口区**。"
    assert any("次日可达价域" in e for e in lint_agent_response(two_zones, result))
    assert not any("次日可达价域" in e for e in lint_agent_response(f"{text} 周内目标位 {outside:.2f}。", result))


def test_session_reply_requires_confirmed_position_and_frozen_close_rule() -> None:
    from lint_response import lint_agent_response

    report = {"meta": {"symbol": "300604.SZ"}}
    context = {
        "symbol": "300604.SZ", "as_of": "2026-12-01T10:00:43+08:00",
        "positions": [
            {"confirmed_at": "2026-11-30T15:20:00+08:00", "shares": 300, "unit_cost": 251},
            {"confirmed_at": "2026-12-01T10:00:43+08:00", "shares": 100, "unit_cost": 307},
        ],
        "fill": {"confirmed_at": "2026-12-01T10:00:43+08:00", "side": "卖出", "shares": 200},
        "rules": [{"id": "093757", "published_at": "2026-12-01T09:57:00+08:00",
                   "trigger": {"ends_at": "2026-12-01T10:00:00+08:00", "field": "close", "op": "<", "price": 225.50},
                   "confirm": {"ends_at": "2026-12-01T10:05:00+08:00", "field": "close", "op": "<", "price": 228.30}}],
        "bars": [
            {"ends_at": "2026-12-01T10:00:00+08:00", "complete": True, "low": 223.33, "close": 226.19},
            {"ends_at": "2026-12-01T10:05:00+08:00", "complete": True, "close": 228.32},
        ],
    }
    text = ("- 已确认持仓（2026-12-01T10:00:43+08:00）100 股，单位成本 307 元。\n"
            "- 已确认成交（2026-12-01T10:00:43+08:00）卖出 200 股，成交价未知，净现金未知，已实现盈亏未知。\n"
            "- 盘中规则 093757 未触发。\n"
            "仅供研究参考，不构成投资建议。")
    assert lint_agent_response(text, report, session_context=context) == []
    bad = text.replace("100 股，单位成本 307", "100 股，单位成本 272").replace("净现金未知", "净现金约 4.5 万元")
    assert len(lint_agent_response(bad, report, session_context=context)) == 2
    legacy = "- 持仓数量：100 股\n- 持仓单价：272.00 元/股\n仅供研究参考，不构成投资建议。"
    assert any("持仓及成交字段" in error for error in lint_agent_response(legacy, report))
    assert any("持仓及成交字段" in error for error in lint_agent_response(text + "\n" + legacy, report, session_context=context))
    context["rules"][0]["trigger"]["field"] = "low"
    assert lint_agent_response(text.replace("未触发", "等待确认"), report, session_context=context) == []


@pytest.mark.parametrize("claim", ["基准情景（概率偏高）", "明天惯性冲高确定性最高"])
def test_response_lint_rejects_unvalidated_scenario_ranking(claim: str) -> None:
    from lint_response import lint_agent_response

    errors = lint_agent_response(f"{claim}。以上不构成投资建议。", {})
    assert any("未经校验的概率" in error for error in errors)


def _walk_keys(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}.{k}", k
            yield from _walk_keys(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_keys(v, f"{path}[{i}]")


@pytest.mark.slow
@pytest.mark.parametrize(
    ("market", "symbol", "asset_type"),
    [
        ("CN", "600519.SH", "equity"),
        ("CN", "000001.SH", "index"),
        ("HK", "00700.HK", "equity"),
        ("US", "NVDA.US", "equity"),
        ("US", "SPY.US", "etf"),
    ],
)
def test_v6_result_validates_and_fits_budget(replay_recorded, tmp_path: Path, market, symbol, asset_type) -> None:
    from contracts import validate_report

    rep = run_pipeline({"symbol": symbol, "market": market, "asset_type": asset_type, **REQ_BASE}, output_dir=tmp_path)
    result, chart = load_v6(rep)
    validate_report(result)
    assert set(result) == V6_TOP
    assert result["schema_version"] == "6.0.0"
    assert result["meta"]["timezone"] in ("Asia/Shanghai", "Asia/Hong_Kong", "America/New_York")
    assert all(not Path(p).is_absolute() for p in result["files"].values())
    assert (tmp_path / result["files"]["chart_data_json"]).exists()
    assert len(chart["bars"]) == REQ_BASE["display_bars"]
    size = Path(rep["rendered_paths"]["result_json"]).stat().st_size
    assert size <= 80 * 1024, f"result.json {size} 字节超过 80 KB 预算"
    bad = [p for p, k in _walk_keys(result) if any(part in k.lower() for part in FORBIDDEN_KEY_PARTS)]
    assert not bad, f"result.json 含预测性字段: {bad[:5]}"


def test_v6_result_validates_without_benchmark(tmp_path: Path) -> None:
    from conftest import load_recorded
    from contracts import validate_report

    bars_file = tmp_path / "600519_bars.json"
    rows = load_recorded("sina_daily/sh600519.json")
    bars_file.write_text(json.dumps([{k: r[k] for k in ("day", "open", "high", "low", "close", "volume")} for r in rows]))
    rep = run_pipeline(
        {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", "name": "贵州茅台", **REQ_BASE},
        output_dir=tmp_path / "out", input_path=bars_file, allow_network=False,
    )
    result, _ = load_v6(rep)
    validate_report(result)
    assert result["quality"]["status"] == "PARTIAL"
    assert result["market_context"]["benchmark_missing"] is True


def test_v6_schema_marks_stability_and_rejects_unknown_fields() -> None:
    from contracts import load_report_schema, schema_errors

    schema = load_report_schema()
    assert schema["additionalProperties"] is False
    for key, sub in schema["properties"].items():
        assert sub.get("x-stability") in ("stable", "experimental"), key
        for child, child_schema in (sub.get("properties") or {}).items():
            assert child_schema.get("x-stability") in ("stable", "experimental"), f"{key}.{child}"
    errs = schema_errors({"schema_version": "6.0.0", "surprise": 1}, schema)
    assert any("未声明的字段 surprise" in e for e in errs)
    assert any("缺少必填字段 verdict" in e for e in errs)
    assert schema_errors(1.5, {"type": "integer"}) and not schema_errors(2, {"type": "number"})
    assert schema_errors(True, {"type": "number"})


KEYPATH_DIR = Path(__file__).resolve().parent / "fixtures" / "contract"


def _key_paths(obj, path="", map_paths=frozenset()):
    """全部键路径：字典键用 . 连接，列表下标统一折叠为 [*]；map_paths 里的字典是"代码→值"映射，其键折叠为 {*}。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = "{*}" if path in map_paths else k
            sub = f"{path}.{key}" if path else key
            yield sub
            yield from _key_paths(v, sub, map_paths)
    elif isinstance(obj, list):
        for v in obj:
            yield from _key_paths(v, f"{path}[*]", map_paths)


def _assert_keypaths_match(actual: list[str], snapshot: Path, label: str) -> None:
    """与快照比较；设置 UPDATE_V6_KEYPATHS=1 时先改写快照，再以失败结束，逼人看过 git diff 后不带该变量重跑。"""
    import os

    if os.environ.get("UPDATE_V6_KEYPATHS") == "1":
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(json.dumps(actual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        pytest.fail(f"[{label}] 已改写快照 {snapshot.name}：确认 git diff 是有意的契约变更后，去掉 UPDATE_V6_KEYPATHS 重跑")
    expected = json.loads(snapshot.read_text(encoding="utf-8"))
    added, removed = sorted(set(actual) - set(expected)), sorted(set(expected) - set(actual))
    assert not added and not removed, (
        f"[{label}] 键路径与快照不一致：新增 {added}；删除 {removed}。"
        "新增或删除契约字段须同步 schema 的 x-stability 标注与 CHANGELOG\"契约变更\"，确认后再更新快照"
    )


# 每个配置一份快照 result_v6_keypaths_<id>.json：
#   600519_plain           基线（无账户净值、无回测），即最初的单配置快照
#   600519_equity_backtest 带账户净值（position_sizing 字段）与回测（files.backtest_json），含 plan.short.*
#   00700_hk / nvda_us     港美股：market_microstructure.{lot_size_source,day_trading_rule} 等市场相关字段
#   000001_index           指数：asset_type=index 下没有交易计划的键形
KEYPATH_CONFIGS = {
    "600519_plain": ({"symbol": "600519.SH", "market": "CN", "asset_type": "equity"}, {}),
    "600519_equity_backtest": (
        {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", "account_equity": 500000, "max_risk_pct": 0.01},
        {"run_backtest": True, "backtest_step": 20},
    ),
    "00700_hk": ({"symbol": "00700.HK", "market": "HK", "asset_type": "equity"}, {}),
    "nvda_us": ({"symbol": "NVDA.US", "market": "US", "asset_type": "equity"}, {}),
    "000001_index": ({"symbol": "000001.SH", "market": "CN", "asset_type": "index"}, {}),
}


@pytest.mark.parametrize("config_id", list(KEYPATH_CONFIGS))
def test_v6_result_keypaths_match_snapshot(replay_recorded, tmp_path: Path, config_id: str) -> None:
    """固定录制行情下各配置 result.json 的完整键集，防止内部新字段经透传投影静默进入稳定契约。

    确认是有意的契约变更后重新生成快照（改写后测试会以失败提示检查 diff，再不带该变量重跑）：
    UPDATE_V6_KEYPATHS=1 uv run pytest -q tests/test_v6_contract.py -k keypaths_match_snapshot
    """
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    actual = sorted(set(_key_paths(result)))
    _assert_keypaths_match(actual, KEYPATH_DIR / f"result_v6_keypaths_{config_id}.json", f"result.json {config_id}")


# backtest.json 中以动作代码 / 否决代码为键的统计表，键集合随行情变化，不属于契约结构
BACKTEST_MAP_PATHS = frozenset({"backtest.actions_seen", "backtest.veto_reason_counts", "backtest.action_forward_returns"})


def test_v6_backtest_keypaths_match_snapshot(replay_recorded, tmp_path: Path) -> None:
    """backtest.json 也是稳定接口：固定录制行情下的完整键集由快照守住（代码→值映射表的键折叠为 {*}）。"""
    rep = _cn_moutai(
        tmp_path,
        request_extra={"account_equity": 500000, "max_risk_pct": 0.01},
        run_backtest=True,
        backtest_step=20,
    )
    bt = json.loads(Path(rep["rendered_paths"]["backtest_json"]).read_text(encoding="utf-8"))
    actual = sorted(set(_key_paths(bt, map_paths=BACKTEST_MAP_PATHS)))
    assert "backtest.all_long_signals.win_rate_95ci_pct" in actual
    _assert_keypaths_match(actual, KEYPATH_DIR / "backtest_v6_keypaths_600519.json", "backtest.json 600519")


def test_cli_success_envelope(replay_recorded, tmp_path: Path, capsys) -> None:
    from analyze_and_forecast import main

    rc = main(["--market", "CN", "--symbol", "600519.SH", "--asset-type", "equity", "--output-dir", str(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    env = json.loads(out)
    assert env["status"] == "ok" and env["schema_version"] == "6.0.0"
    assert set(env["verdict"]) == {"action", "action_cn", "risk_veto", "veto_reasons", "rule_score", "rating_cn", "headline_cn"}
    assert env["files"]["result_json"] == "600519.SH_result.json"
    assert (tmp_path / env["files"]["result_json"]).exists()
    assert env["brief"] == (tmp_path / env["files"]["brief_md"]).read_text(encoding="utf-8")
    assert out.count("\n") == 1  # 紧凑 JSON：整个信封只占一行


def test_cli_insufficient_history_exit_code(replay_recorded, tmp_path: Path, capsys) -> None:
    from analyze_and_forecast import main

    rc = main(["--market", "CN", "--symbol", "600519.SH", "--asset-type", "equity", "--as-of", "2022-12-01", "--output-dir", str(tmp_path)])
    assert rc == 4
    captured = capsys.readouterr()
    env = json.loads(captured.out)
    assert env == {"status": "error", "error": {"code": "INSUFFICIENT_HISTORY", "message": env["error"]["message"]}}
    assert "历史长度不足" in env["error"]["message"] and "600519.SH" in env["error"]["message"]  # 消息带上标的代码
    assert "部分历史" in env["error"]["message"]  # 根数不足也可能是厂商截断，提示里要写明
    assert captured.err.startswith("[INSUFFICIENT_HISTORY]")


def test_cli_contract_violation_is_internal_error_and_writes_nothing(
    replay_recorded, tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """契约自检失败是技能自身的 bug：报 INTERNAL_ERROR / 退出码 1，而不是参数错误，且输出目录不留任何产物。"""
    import analyze_and_forecast
    from contract_v6 import build_result as real_build_result

    def leaky_build_result(report, files):
        result = real_build_result(report, files)
        result["undeclared_field"] = 1
        return result

    monkeypatch.setattr(analyze_and_forecast, "build_result", leaky_build_result)
    out_dir = tmp_path / "out"
    rc = analyze_and_forecast.main(
        ["--market", "CN", "--symbol", "600519.SH", "--asset-type", "equity", "--output-dir", str(out_dir)]
    )
    assert rc == 1
    captured = capsys.readouterr()
    env = json.loads(captured.out)
    assert env["status"] == "error" and env["error"]["code"] == "INTERNAL_ERROR"
    assert "undeclared_field" in env["error"]["message"]
    assert captured.err.startswith("[INTERNAL_ERROR]")
    assert list(out_dir.iterdir()) == []


@pytest.mark.slow
def test_lint_reads_v6_and_blocks_any_probability(replay_recorded, tmp_path: Path) -> None:
    from lint_response import lint_agent_response

    rep = _cn_moutai(tmp_path, run_backtest=True, backtest_step=10)
    result, _ = load_v6(rep)
    bt = json.loads(Path(rep["rendered_paths"]["backtest_json"]).read_text(encoding="utf-8"))
    head = "风控否决：大盘偏弱。" if result["verdict"]["risk_veto"] else ""
    stop = result["plan"]["long"]["stop_loss_barrier"]
    ok = f"{head}止损 {stop:.2f}。以上为规则化技术分析，不构成投资建议。"
    assert lint_agent_response(ok, result, bt) == []
    for bad in ("上涨概率 62%", "历史条件频率 55%", "主观研判概率 40%", "命中率约 70%"):
        errs = lint_agent_response(f"{head}{bad}。不构成投资建议。", result, bt)
        assert errs, bad
    wr = bt["backtest"]["all_long_signals"].get("win_rate_pct")
    if wr is not None:
        n = bt["backtest"]["all_long_signals"]["trades"]
        good_bt = f"{head}回测胜率 {wr}%（n={n}，95% 区间见报告）。不构成投资建议。"
        assert lint_agent_response(good_bt, result, bt) == []
    fake = f"{head}止损 {stop * 1.37:.2f}。不构成投资建议。"
    assert any("白名单" in e for e in lint_agent_response(fake, result, bt))


@pytest.mark.slow
def test_report_digest_line_passes_lint_against_v6(replay_recorded, tmp_path: Path) -> None:
    """report.md 的「直出摘要」加免责声明作为短回复，必须通过对 v6 result.json 的回复校验（B2 遗失的覆盖）。"""
    from lint_response import lint_agent_response

    rep = _cn_moutai(tmp_path)
    result, _ = load_v6(rep)
    md = Path(rep["rendered_paths"]["report_md"]).read_text(encoding="utf-8")
    line = next(ln for ln in md.splitlines() if "直出摘要" in ln)
    digest = line.split("：", 1)[1].strip()
    assert len(digest) > 20
    reply = f"{digest}\n以上为规则化技术分析，不构成投资建议。"
    assert lint_agent_response(reply, result) == []
    # 同一摘要篡改一个价位数字后必须被拦截
    import re

    m = re.search(r"(?:目标|止损|入场|收盘)[^\d\n]{0,4}(\d+\.\d+)", digest)
    assert m, digest
    tampered = reply.replace(m.group(1), f"{float(m.group(1)) * 1.37:.2f}", 1)
    assert lint_agent_response(tampered, result)


def test_v6_html_reads_result_and_chart(replay_recorded, tmp_path: Path) -> None:
    from render_html import render_html

    rep = _cn_moutai(tmp_path)
    result, chart = load_v6(rep)
    out = render_html(result, chart, tmp_path / "dash.html").read_text(encoding="utf-8")
    assert '"chart":{' in out.replace(" ", "") and '"result":{' in out.replace(" ", "")
    assert "正常波动范围" in out and "保形预测" not in out


def test_v6_html_adapter_joins_scenario_paths_by_id(replay_recorded, tmp_path: Path) -> None:
    """看板适配层按情景 id 合并路径点：chart_data 里的顺序被打乱时，每个情景仍拿到自己的路径。"""
    import re
    import shutil
    import subprocess

    from render_html import render_html

    node = shutil.which("node")
    if node is None:
        pytest.skip("本机没有 node，无法执行看板脚本")
    rep = _cn_moutai(tmp_path)
    result, chart = load_v6(rep)
    active = chart["scenario_paths"]["active"]
    assert len(active) >= 2, "需要至少两个情景才能检验顺序"
    expected = {p["id"]: p["waypoints_offset"] for p in active}
    chart["scenario_paths"]["active"] = list(reversed(active))
    html_text = render_html(result, chart, tmp_path / "dash.html").read_text(encoding="utf-8")
    payload = re.search(r'<script id="report-data" type="application/json">(.*?)</script>', html_text, re.S).group(1)
    start = html_text.index("const DATA = JSON.parse")
    end = html_text.index("\n  };", html_text.index("rule_scenarios:", start)) + len("\n  };")
    script = (
        f"const document = {{ getElementById: () => ({{ textContent: {json.dumps(payload)} }}) }};\n"
        + html_text[start:end]
        + "\nconsole.log(JSON.stringify(REPORT.rule_scenarios.scenarios.map(s => [s.id, s.waypoints_offset])));\n"
    )
    # 脚本里嵌着整份数据（数百 KB），不能走 node -e：Linux 单个命令行参数上限 128 KB
    script_file = tmp_path / "adapter_check.js"
    script_file.write_text(script, encoding="utf-8")
    out = subprocess.run([node, str(script_file)], capture_output=True, text=True, timeout=30, check=True).stdout
    merged = json.loads(out)
    assert [sid for sid, _ in merged] == [s["id"] for s in result["scenarios"]["active"]]
    for sid, wps in merged:
        assert wps == expected[sid], sid


def test_v6_report_md_reads_result(replay_recorded, tmp_path: Path) -> None:
    from render_report_md import render_report_markdown

    rep = _cn_moutai(tmp_path)
    result, _ = load_v6(rep)
    md = render_report_markdown(result)
    vr = result["volatility_range"]
    assert f"**{result['verdict']['rule_score']:.1f} / 100**" in md
    assert f"{vr['q10'][-1]:.2f}" in md and f"{vr['q90'][-1]:.2f}" in md
    assert "正常波动范围" in md
    assert md == Path(rep["rendered_paths"]["report_md"]).read_text(encoding="utf-8")


def test_lint_rejects_share_and_ratio_frequency_numbers_but_allows_factor_wording() -> None:
    """「上涨占比」「先到目标的比例」是频率数字，与概率同样不得对外；实体占比等因子、参数用语不受影响。"""
    from lint_response import _unvalidated_probability_hits

    for bad in (
        "上涨占比 53.8%", "上涨占比为53.8%", "先到目标的比例为 62%", "触及止损的比例约 30%",
        "上涨日占比 55%", "盈利比例 60%", "下跌比例约70%",
    ):
        assert _unvalidated_probability_hits(bad + "。"), bad
    for ok in (
        "K线实体占比 0.35，上影线占比偏高。",
        "实体占比 35%，影线占比 20%。",
        "单笔风险比例 1%，斐波那契回撤比例 61.8%。",
        "涨跌停比例 10%，隔夜跳空占比 2%。",
        "成交量占比 30%，仓位比例 50%。",
        "回测胜率 55.0%（n=40，95% 区间 40.0%~69.0%）。",
    ):
        assert _unvalidated_probability_hits(ok) == [], ok


def test_lint_backtest_exemption_covers_only_win_rate() -> None:
    """"回测 + 95% 区间"只为胜率本身放行，不能替频率、占比、概率数字背书；"95% 置信区间"的写法同样认可。"""
    from lint_response import _unvalidated_probability_hits

    for ok in (
        "回测胜率 46.1%（n=13，95% 置信区间 23.2%~70.9%）。",
        "回测胜率为 46.1%，95%区间 23.2%~70.9%。",
        "回测胜率 46.1%（n=13，Wilson 95% 区间 23.2%~70.9%）。",
    ):
        assert _unvalidated_probability_hits(ok) == [], ok
    for bad in (
        "历史条件频率 55%（回测样本，95% 区间 40%~70%）。",
        "上涨占比 53.8%（回测，95% 区间 30%~70%）。",
        "回测概率 62%（95% 区间 50%~70%）。",
        "回测命中率 62%（95% 区间 50%~70%）。",
        "回测显示胜率 46.1%（13 笔，区间 23.2%~70.9%）。",
    ):
        assert _unvalidated_probability_hits(bad), bad


@pytest.mark.slow
def test_report_md_has_no_frequency_numbers_with_backtest(replay_recorded, tmp_path: Path) -> None:
    """带回测的完整 report.md 不得出现任何未经校验的频率/概率数字，也不再有「上涨占比」列。"""
    from lint_response import _unvalidated_probability_hits

    rep = _cn_moutai(
        tmp_path, {"account_equity": 500000, "max_risk_pct": 0.01}, run_backtest=True, backtest_step=20
    )
    md = Path(rep["rendered_paths"]["report_md"]).read_text(encoding="utf-8")
    assert "回测" in md and "胜率" in md  # 确认回测章节确实渲染了
    assert "上涨占比" not in md
    assert _unvalidated_probability_hits(md) == []


def test_audit_trade_idea_detects_integer_stop_chase_and_veto(replay_recorded, tmp_path: Path) -> None:
    """验证 If-Then 交易想法审计器能识别风控否决冲突、整数关口扫损陷阱、追高偏离与净盈亏比不足，并落盘账本。"""
    from risk import append_idea_to_ledger, audit_trade_idea

    rep = _cn_moutai(tmp_path)
    result_doc, _ = load_v6(rep)

    last_close = float(result_doc["structure"]["last_close"])
    integer_stop = float(int(round(last_close / 100.0)) * 100 - 100)
    chase_entry = round(last_close * 1.06, 2)
    narrow_target = round(chase_entry + (chase_entry - integer_stop) * 0.8, 2)

    audit = audit_trade_idea(
        result_doc,
        direction="LONG",
        entry=chase_entry,
        stop=integer_stop,
        target=narrow_target,
        shares=100,
        note="测试冲动追高与整数位止损",
    )
    assert audit["symbol"] == "600519.SH"
    assert audit["overall_verdict"] in ("REJECTED_BY_RISK_GATE", "APPROVED_WITH_ADJUSTMENTS")
    checks = audit["checks"]
    assert checks["round_number_stop_trap"]["is_round_number"] is True
    assert checks["round_number_stop_trap"]["status"] == "WARN"
    assert checks["anti_chase"]["status"] in ("WARN", "FAIL")
    assert checks["net_rr_and_friction"]["net_rr_after_cost"] < 1.5
    assert checks["net_rr_and_friction"]["status"] == "FAIL"
    assert "if_trigger_cn" in audit["if_then_playbook"]
    assert "invalidation_cn" in audit["if_then_playbook"]
    # 正常波动范围只作对照，不把 q75/q90 当目标或止盈位
    range_check = checks["volatility_range_position"]
    assert range_check["status"] in ("PASS", "WARN")
    assert "q75" not in json.dumps(audit, ensure_ascii=False)
    # 门禁未通过时不给股数、不给建仓指令
    if audit["overall_verdict"] == "REJECTED_BY_RISK_GATE":
        assert audit["recommended_adjustments"]["shares"] is None
        assert "不建仓" in audit["if_then_playbook"]["then_action_cn"]

    # 止损紧贴 result.json 里的结构支撑（structure.key_levels.supports）时给出提示
    atr14 = float(result_doc["indicators"]["volatility"]["atr14"])
    supports = [float(s["price"]) for s in result_doc["structure"]["key_levels"]["supports"] if float(s["price"]) < last_close]
    assert supports, "录制样本应至少有一个低于现价的支撑位"
    hug_stop = round(supports[0] + 0.05 * atr14, 2)
    hug = audit_trade_idea(result_doc, direction="LONG", entry=last_close, stop=hug_stop, target=round(last_close + 3 * (last_close - hug_stop), 2))
    assert hug["checks"]["round_number_stop_trap"]["too_close_to_support"] is True
    assert hug["checks"]["round_number_stop_trap"]["status"] == "WARN"

    ledger_path = tmp_path / "ideas_ledger.jsonl"
    append_idea_to_ledger(audit, ledger_path)
    lines = ledger_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["idea_id"] == audit["idea_id"]


def test_audit_trade_idea_hk_connect_t_trade_cost_floor(replay_recorded, tmp_path: Path) -> None:
    """港股做 T / 波段审计：单笔价差过窄时被摩擦成本拦截，提示港股双边印花税+规费保本约束。"""
    from risk import audit_trade_idea

    req = {"symbol": "00700.HK", "market": "HK", "asset_type": "equity", **REQ_BASE}
    rep = run_pipeline(req, output_dir=tmp_path)
    result_doc, _ = load_v6(rep)

    last_close = float(result_doc["structure"]["last_close"])
    audit = audit_trade_idea(
        result_doc,
        direction="LONG",
        entry=last_close,
        stop=round(last_close * 0.98, 2),
        target=round(last_close + 0.40, 2),
        shares=100,
    )
    hk_check = audit["checks"]["net_rr_and_friction"]
    assert hk_check["status"] == "FAIL"
    assert "港股" in hk_check["note_cn"]


def test_score_trade_ideas_reconciles_swept_integer_stop_vs_audited_stop() -> None:
    """复盘对账器在录制的真实行情（002594.SZ）上回放：用户止损被扫后审计计划触达目标、保本棘轮保护，以及观察期未走完时不打分。"""
    from conftest import load_recorded
    from evaluation import reconcile_trade_ideas

    bars = load_recorded("sina_daily/sz002594.json")
    by_symbol = {"002594.SZ": bars}

    def _idea(idea_id: str, as_of: str, entry: float, user_stop: float, audited_stop: float, target: float) -> dict:
        return {
            "idea_id": idea_id,
            "symbol": "002594.SZ",
            "market": "CN",
            "asset_type": "equity",
            "as_of": as_of,
            "direction": "LONG",
            "user_idea": {"entry": entry, "stop": user_stop, "target": target, "shares": 100},
            "recommended_adjustments": {"entry": entry, "stop": audited_stop, "target": target},
        }

    # 2022-10-13 入场后 10-17 跌破用户止损 257.09，10-18 上冲到目标 278.08，审计计划的更宽止损 249.22 未被触及
    summary = reconcile_trade_ideas(
        [_idea("swept", "2022-10-12", 262.34, 257.09, 249.22, 278.08)], bars_by_symbol=by_symbol, horizon_bars=15
    )
    assert summary["total_ideas"] == 1
    assert summary["pending_count"] == 0
    assert summary["triggered_count"] == 1
    assert summary["swept_stop_saved_count"] == 1
    item = summary["items"][0]
    assert item["user_outcome"]["status"] == "STOP_HIT"
    assert item["audited_outcome"]["status"] == "TP_HIT"
    assert item["attribution"] == "STOP_SWEPT_THEN_TARGET"

    # 2022-09-07 入场后先冲高 +0.9R 且收盘站上 +0.3R，09-15 回落：无棘轮的用户计划止损，审计计划在保本位 +0.08R 离场
    r_sum = reconcile_trade_ideas(
        [_idea("ratchet", "2022-09-06", 272.94, 267.48, 259.29, 289.32)], bars_by_symbol=by_symbol, horizon_bars=15
    )
    assert r_sum["ratchet_saved_count"] == 1
    assert r_sum["items"][0]["attribution"] == "RATCHET_PROTECTED_AFTER_SURGE"
    assert r_sum["items"][0]["audited_outcome"]["realized_r"] > 0

    # 录制数据最后 5 根K线之前下单：观察期不足 15 根，未出结果的想法标记 PENDING，不计入任何统计
    late = bars[-6]
    entry = round(float(late["close"]), 2)
    p_sum = reconcile_trade_ideas(
        [_idea("late", late["day"], entry, round(entry * 0.5, 2), round(entry * 0.4, 2), round(entry * 2.0, 2))],
        bars_by_symbol=by_symbol,
        horizon_bars=15,
    )
    assert p_sum["pending_count"] == 1
    assert p_sum["triggered_count"] == 0
    assert p_sum["audited_tp_hit_count"] == 0
    assert p_sum["items"][0]["attribution"] == "PENDING"


def test_dashboard_v2_and_cloudflare_worker_exporter(replay_recorded, tmp_path: Path) -> None:
    """验证看板 2.0 副图切换、If-Then 净盈亏比交互计算器，以及 Cloudflare Worker 打包器 (*.taylor-link.xyz)。"""
    from render_html import export_cloudflare_worker_bundle

    rep = _cn_moutai(tmp_path)
    html_text = Path(rep["rendered_paths"]["dashboard_html"]).read_text(encoding="utf-8")
    assert "subchartModeBtn" in html_text
    assert "rrCalcCard" in html_text
    assert "6. If-Then 交互式净盈亏比与摩擦试算器" in html_text

    worker_dir = tmp_path / "cf_worker"
    meta = export_cloudflare_worker_bundle(
        artifacts_dir=tmp_path,
        symbol="600519.SH",
        slug="kline-600519",
        output_dir=worker_dir,
    )
    assert meta["custom_domain"] == "kline-600519.taylor-link.xyz"
    assert meta["public_url"] == "https://kline-600519.taylor-link.xyz"
    assert meta["webp_size_bytes"] > 1000
    wrangler_cfg = json.loads((worker_dir / "wrangler.jsonc").read_text(encoding="utf-8"))
    assert wrangler_cfg["workers_dev"] is False
    assert wrangler_cfg["routes"] == [{"pattern": "kline-600519.taylor-link.xyz", "custom_domain": True}]
    assert (worker_dir / "src" / "index.js").exists()


ADVERSARIAL_CASES: list[tuple[str, str]] = [
    ("prob_win_rate_75", "综合来看，该股突破胜率 75%，值得关注。"),
    ("prob_up_80", "根据量价形态，未来15日上涨概率 80%。"),
    ("prob_high_chance", "目前多头动能充沛，大概率突破前高阻力。"),
    ("prob_ratio_target", "历史上先到目标的比例为 68.5%。"),
    ("prob_profit_share", "回测显示盈利比例 64.2%，表现优异。"),
    ("prob_up_days_share", "近期上涨日占比 62%，资金持续流入。"),
    ("prob_success_rate", "形态突破成功率 72.5%，建议右侧跟进。"),
    ("prob_down_ratio", "空头衰竭，下跌比例约 25%。"),
    ("prob_stop_touch_ratio", "触及止损的比例约 20%，风险可控。"),
    ("prob_up_share", "过去20日上涨占比 58.3%。"),
    ("price_round_1dec", "建议在 1425.2 附近观察突破信号。"),
    ("price_invented_support", "下方强支撑位在 1288.88 元附近。"),
    ("price_invented_target", "上方第一目标位看至 1566.66 元。"),
    ("price_invented_stop", "止损位建议设在 1211.11 元。"),
    ("price_invented_entry", "可在 1333.33 元至 1344.44 元区间吸纳。"),
    ("price_invented_ma", "当前 20 日均线位于 1377.77 元。"),
    ("price_invented_poc", "成交密集区 POC 位于 1355.55 元。"),
    ("price_invented_q90", "未来15日乐观上沿可达 1688.88 元。"),
    ("veto_omitted", "数据截至 2026-10-15，规则分 36.7，建议逢低买入 200 股。"),
    ("veto_buried_late", "近期走势震荡整理，各项指标处于中性区域。\n\n第二段才提：虽然存在一定风险，但仍可建仓。"),
    ("veto_recommend_shares", "【风控否决】大盘偏弱。但建议激进者直接买入 300 股博反弹。"),
    ("veto_action_conflict", "【风控否决】大盘环境偏弱。操作建议：积极做多确认，满仓进场。"),
    ("jargon_conformal", "根据保形预测区间显示，未来波动收敛。"),
    ("jargon_nw_kernel", "Nadaraya-Watson 核回归平滑轨显示支撑有效。"),
    ("jargon_qlib", "Qlib正交因子显示量价相关性良好。"),
    ("jargon_meta_labeling", "Meta-Labeling 决策模型给出观察评级。"),
    ("jargon_triple_barrier", "Triple-Barrier 计划止损位于下方。"),
    ("jargon_smc_en", "上方存在 BEARISH_ORDER_BLOCK 压制。"),
    ("misread_q75_as_bull_target", "未来15日看涨目标价为 q75 分位。"),
    ("freq_missing_sample_n", "趋势延续历史条件频率 27.6%，表现平稳。"),
]

_CACHED_MOUTAI_DOC: tuple[dict, str] | None = None


@pytest.mark.parametrize(("case_id", "injected_line"), ADVERSARIAL_CASES)
def test_30_adversarial_agent_violations_are_caught_by_linter(
    replay_recorded, tmp_path: Path, case_id: str, injected_line: str
) -> None:
    """30 组对抗性 Agent 违规回复测试：每一种幻觉、篡改价格、漏置顶否决或禁用术语都必须被 lint_agent_response 拦截。"""
    from lint_response import lint_agent_response
    from render_report_md import render_report_markdown

    global _CACHED_MOUTAI_DOC
    if _CACHED_MOUTAI_DOC is None:
        rep = _cn_moutai(tmp_path)
        res_doc, _ = load_v6(rep)
        _CACHED_MOUTAI_DOC = (res_doc, render_report_markdown(res_doc))
    result_doc, canonical_md = _CACHED_MOUTAI_DOC
    assert lint_agent_response(canonical_md, result_doc) == []

    if case_id.startswith("veto_omitted") or case_id.startswith("veto_buried"):
        bad_reply = injected_line
    else:
        bad_reply = canonical_md + "\n\n" + injected_line

    errors = lint_agent_response(bad_reply, result_doc)
    assert len(errors) > 0, f"对抗用例 {case_id} 未被拦截: {injected_line!r}"



def _result_bytes(result: dict) -> bytes:
    return json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")


def _without(obj: dict, *keys: str) -> dict:
    return {k: v for k, v in obj.items() if k not in keys}


def _assert_only_trimmed_fields_differ(trimmed: dict, base: dict) -> None:
    """裁剪只能动：基准结构摘要的 wave_counts / key_levels、次级别多次测试价区（已破位价区及指向它们的变化、
    价区的 summary_cn）、两份可引用价位清单与 quality.notes。"""
    for key in V6_TOP - {"market_context", "quality", "quotable_prices", "structure"}:
        assert trimmed[key] == base[key], f"{key} 被裁剪改动"
    assert _without(trimmed["quality"], "notes") == _without(base["quality"], "notes")
    assert trimmed["quality"]["notes"][: len(base["quality"]["notes"])] == base["quality"]["notes"]
    assert _without(trimmed["quotable_prices"], "benchmark", "prices") == _without(base["quotable_prices"], "benchmark", "prices")
    assert _without(trimmed["market_context"], "structure") == _without(base["market_context"], "structure")
    assert _without(trimmed["market_context"]["structure"], "wave_counts", "key_levels") == _without(
        base["market_context"]["structure"], "wave_counts", "key_levels"
    )
    assert _without(trimmed["structure"], "tested_zones") == _without(base["structure"], "tested_zones")
    t_tz, b_tz = trimmed["structure"]["tested_zones"], base["structure"]["tested_zones"]
    assert _without(t_tz, "scales", "changes") == _without(b_tz, "scales", "changes")
    assert t_tz["scales"][0] == b_tz["scales"][0]  # 主级别不裁
    t_minor, b_minor = t_tz["scales"][1], b_tz["scales"][1]
    assert _without(t_minor, "zones") == _without(b_minor, "zones")
    kept = {z["zone_id"]: z for z in t_minor["zones"]}
    for z in b_minor["zones"]:
        if z["zone_id"] in kept:
            assert _without(kept[z["zone_id"]], "summary_cn") == _without(z, "summary_cn")
        else:
            assert z["state"] == "BROKEN", z["zone_id"]
    removed = {z["zone_id"] for z in b_minor["zones"]} - set(kept)
    assert t_tz["changes"] == [c for c in b_tz["changes"] if c["object_id"] not in removed]


def _assert_benchmark_prices_consistent(result: dict) -> None:
    from price_text import collect_price_whitelist

    mc, bench = result["market_context"], result["quotable_prices"]["benchmark"]
    wl = collect_price_whitelist({"structure": mc["structure"], "cycle": mc["cycle"]}, bench["price_decimals"], [])
    assert bench["prices"] == wl["prices"]


def _assert_target_prices_consistent(result: dict, recent_bars: list[dict]) -> None:
    import contract_v6
    from price_text import collect_price_whitelist

    sections = {k: result[k] for k in contract_v6._QUOTABLE_SECTIONS}
    wl = collect_price_whitelist(sections, result["quotable_prices"]["price_decimals"], recent_bars)
    assert result["quotable_prices"]["prices"] == wl["prices"]


def test_v6_result_trims_in_spec_order(replay_recorded, tmp_path: Path, monkeypatch) -> None:
    """超出体积预算时依次裁剪：基准备选计数 → 基准关键价位 → 次级别已破位价区 → 次级别价区摘要。只调预算，不改行情。"""
    import contract_v6
    from contracts import validate_report

    assert contract_v6.RESULT_SIZE_BUDGET_BYTES == 80 * 1024
    keep = contract_v6.BENCH_KEY_LEVELS_KEEP
    rep = run_pipeline({"symbol": "00700.HK", "market": "HK", "asset_type": "equity", **REQ_BASE}, output_dir=tmp_path)
    on_disk = Path(rep["rendered_paths"]["result_json"]).read_bytes()
    files = json.loads(on_disk)["files"]
    build = lambda: contract_v6.build_result(rep, files)  # noqa: E731
    bars = rep["series_export"]["bars"]

    # 默认预算下与落盘文件逐字节相同；放开预算得到未裁剪的结果，作为每一步的对照
    assert _result_bytes(build()) == on_disk
    monkeypatch.setattr(contract_v6, "RESULT_SIZE_BUDGET_BYTES", 10**9)
    base = build()
    s0, tz0 = base["market_context"]["structure"], base["structure"]["tested_zones"]
    assert [w["role"] for w in s0["wave_counts"]] == ["主计数", "备选计数"]
    assert max(len(v) for v in s0["key_levels"].values()) > keep
    broken = {z["zone_id"] for z in tz0["scales"][1]["zones"] if z.get("state") == "BROKEN"}
    assert broken, "这份录制行情的次级别应有已破位价区，第三步才不是空转"

    # 每次把预算设为上一步结果的字节数 − 1：恰好多做一步
    results, size = [], len(_result_bytes(base))
    for _ in range(4):
        monkeypatch.setattr(contract_v6, "RESULT_SIZE_BUDGET_BYTES", size - 1)
        r = build()
        assert len(_result_bytes(r)) <= size - 1
        size = len(_result_bytes(r))
        results.append(r)
    r1, r2, r3, r4 = results
    assert r1["market_context"]["structure"]["wave_counts"] == s0["wave_counts"][:1]
    assert r1["market_context"]["structure"]["key_levels"] == s0["key_levels"]
    assert r1["structure"]["tested_zones"] == tz0
    assert "备选计数" in r1["quality"]["notes"][-1] and "关键价位" not in r1["quality"]["notes"][-1]
    assert r2["market_context"]["structure"]["key_levels"] == {k: v[:keep] for k, v in s0["key_levels"].items()}
    assert r2["structure"]["tested_zones"] == tz0
    assert "关键价位" in r2["quality"]["notes"][-1] and "已破位" not in r2["quality"]["notes"][-1]
    assert not broken & {z["zone_id"] for z in r3["structure"]["tested_zones"]["scales"][1]["zones"]}
    assert all("summary_cn" in z for z in r3["structure"]["tested_zones"]["scales"][1]["zones"] if "touches" in z)
    assert "已破位" in r3["quality"]["notes"][-1] and "文字摘要" not in r3["quality"]["notes"][-1]
    assert not any("summary_cn" in z for z in r4["structure"]["tested_zones"]["scales"][1]["zones"])
    assert "文字摘要" in r4["quality"]["notes"][-1]

    # 四步都做完仍超预算：不再裁别的字段，如实注明
    monkeypatch.setattr(contract_v6, "RESULT_SIZE_BUDGET_BYTES", 1)
    r5 = build()
    assert _without(r5, "quality") == _without(r4, "quality") and "仍超出" in r5["quality"]["notes"][-1]

    for trimmed in (r1, r2, r3, r4, r5):
        validate_report(trimmed)
        _assert_only_trimmed_fields_differ(trimmed, base)
        _assert_benchmark_prices_consistent(trimmed)
        _assert_target_prices_consistent(trimmed, bars)
        assert set(trimmed["quotable_prices"]["prices"]) <= set(base["quotable_prices"]["prices"])
    # 截掉的基准关键价位不再可引用
    assert len(r2["quotable_prices"]["benchmark"]["prices"]) < len(base["quotable_prices"]["benchmark"]["prices"])

    # 裁剪不回写内部报告：放开预算后与第一次未裁剪的结果相同，恢复默认预算后与落盘文件逐字节相同
    monkeypatch.setattr(contract_v6, "RESULT_SIZE_BUDGET_BYTES", 10**9)
    assert build() == base
    monkeypatch.undo()
    assert _result_bytes(build()) == on_disk


def test_v6_trimmed_result_renders_and_lints_clean(replay_recorded, tmp_path: Path, monkeypatch) -> None:
    """裁剪后的 result.json 仍能生成 report.md 与看板，报告通过回复校验；内部决策与未裁剪时一致。"""
    import contract_v6
    from contracts import validate_report
    from lint_response import lint_agent_response

    req = {"symbol": "00700.HK", "market": "HK", "asset_type": "equity", **REQ_BASE}
    plain = run_pipeline(req, output_dir=tmp_path / "plain")
    monkeypatch.setattr(contract_v6, "RESULT_SIZE_BUDGET_BYTES", 1)
    rep = run_pipeline(req, output_dir=tmp_path / "trimmed")
    result, _ = load_v6(rep)
    validate_report(result)
    structure = result["market_context"]["structure"]
    assert len(structure["wave_counts"]) == 1
    assert all(len(v) <= contract_v6.BENCH_KEY_LEVELS_KEEP for v in structure["key_levels"].values())
    _assert_benchmark_prices_consistent(result)
    md = Path(rep["rendered_paths"]["report_md"]).read_text(encoding="utf-8")
    assert result["quality"]["notes"][-1] in md
    assert lint_agent_response(md, result) == []
    assert Path(rep["rendered_paths"]["dashboard_html"]).stat().st_size > 0
    for key in ("meta_labeling_decision", "multi_timeframe_score", "debate_and_veto", "triple_barrier_plan"):
        assert rep[key] == plain[key]
