"""Agent 工具：名称自动解析、lint 片段模式与 JSON 输出、查询工具、股票池与告警摘要、回测缓存（规格 2026-12-02 第 4.1、5 节）。"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import analyze_and_forecast
import resolve_symbol
from conftest import RECORDED_DIR

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"


def _cli(argv: list[str], capsys) -> tuple[int, dict]:
    rc = analyze_and_forecast.main(argv)
    return rc, json.loads(capsys.readouterr().out)


# ---------------------------------------------------------------------------
# 名称自动解析（规格第 4.1 节）
# ---------------------------------------------------------------------------
def test_chinese_name_is_resolved_then_analyzed(replay_recorded, replay_search, tmp_path: Path, capsys) -> None:
    rc, env = _cli(["--symbol", "茅台", "--output-dir", str(tmp_path)], capsys)
    assert rc == 0 and env["status"] == "ok"
    assert env["resolved"] == {
        "query": "茅台", "symbol": "600519.SH", "name": "贵州茅台",
        "market": "CN", "asset_type": "equity", "source": "TENCENT_SMARTBOX",
    }
    assert env["files"]["result_json"] == "600519.SH_result.json"
    assert "贵州茅台" in env["brief"] or "600519.SH" in env["brief"]


def test_ambiguous_code_lists_candidates_and_writes_nothing(replay_search, tmp_path: Path, capsys) -> None:
    rc, env = _cli(["--symbol", "000001", "--output-dir", str(tmp_path / "out")], capsys)
    assert rc == 2
    err = env["error"]
    assert err["code"] == "INVALID_ARGUMENT" and err["message"] == "匹配到多个证券，请让用户选择"
    assert {c["symbol"] for c in err["candidates"]} == {"000001.SH", "000001.SZ"}
    assert all(set(c) == {"symbol", "name", "market", "asset_type"} for c in err["candidates"])
    assert not (tmp_path / "out").exists()


def test_name_not_found_is_invalid_argument(replay_search, tmp_path: Path, capsys) -> None:
    rc, env = _cli(["--symbol", "zzqqxxnotexist", "--output-dir", str(tmp_path)], capsys)
    assert rc == 2 and env["error"]["code"] == "INVALID_ARGUMENT" and "candidates" not in env["error"]


def test_search_unavailable_is_data_unavailable(tmp_path: Path, capsys) -> None:
    # 不挂 replay_search：conftest 统一断网，搜索接口报不可用
    rc, env = _cli(["--symbol", "茅台", "--output-dir", str(tmp_path)], capsys)
    assert rc == 3 and env["error"]["code"] == "DATA_UNAVAILABLE"


def test_full_code_and_offline_input_never_search(replay_recorded, monkeypatch, tmp_path: Path, capsys) -> None:
    def must_not_search(query: str) -> str:
        raise AssertionError(f"不应调用搜索: {query}")

    monkeypatch.setattr(resolve_symbol, "fetch_tencent_search_raw", must_not_search)
    rc, env = _cli(["--symbol", "600519.SH", "--output-dir", str(tmp_path / "a")], capsys)
    assert rc == 0 and "resolved" not in env
    local = RECORDED_DIR / "sina_daily" / "sh600519.json"
    rc, env = _cli(["--symbol", "茅台", "--offline", "--input", str(local), "--output-dir", str(tmp_path / "b")], capsys)
    assert rc == 2 and env["error"]["code"] == "INVALID_ARGUMENT"


def test_name_conflicting_with_market_is_invalid_argument(replay_search, tmp_path: Path, capsys) -> None:
    """Review Focus 1：搜索只有 A 股结果而 --market US，不得悄悄换市场。"""
    rc, env = _cli(["--market", "US", "--symbol", "茅台", "--output-dir", str(tmp_path / "out")], capsys)
    assert rc == 2 and env["error"]["code"] == "INVALID_ARGUMENT" and "candidates" not in env["error"]
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------------------
# lint_response 升级（规格第 5.2 节）
# ---------------------------------------------------------------------------
import io  # noqa: E402

import lint_response  # noqa: E402

LINT_RESULT = EXAMPLES_DIR / "600519.SH" / "600519.SH_result.json"
LINT_REPORT = EXAMPLES_DIR / "600519.SH" / "600519.SH_report.md"
BAD_TEXT = "茅台止损位 1234.56 元，大概率反弹。"


def _lint_json(argv: list[str], capsys) -> tuple[int, dict]:
    rc = lint_response.main(["--result", str(LINT_RESULT), "--format", "json", *argv])
    return rc, json.loads(capsys.readouterr().out)


def test_lint_default_text_output_unchanged(tmp_path: Path, capsys) -> None:
    assert lint_response.main(["--result", str(LINT_RESULT), "--response", str(LINT_REPORT)]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "OK", "symbol": "600519.SH", "response": str(LINT_REPORT)}
    bad = tmp_path / "bad.md"
    bad.write_text(BAD_TEXT, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        lint_response.main(["--result", str(LINT_RESULT), "--response", str(bad)])
    assert str(exc.value.code).startswith("[RESPONSE_CONTRACT_VIOLATION] 回复校验未通过（共 4 项）")


def test_lint_reads_stdin(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(LINT_REPORT.read_text(encoding="utf-8")))
    assert lint_response.main(["--result", str(LINT_RESULT), "--response", "-"]) == 0
    assert json.loads(capsys.readouterr().out)["response"] == "<stdin>"


def test_lint_json_format_gives_rule_codes_and_price_hint(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "bad.md"
    bad.write_text(BAD_TEXT, encoding="utf-8")
    rc, out = _lint_json(["--response", str(bad)], capsys)
    assert rc == 1 and out["status"] == "VIOLATION" and out["symbol"] == "600519.SH"
    assert [v["rule"] for v in out["violations"]] == ["VETO_MISSING", "UNVALIDATED_PROBABILITY", "PRICE_NOT_WHITELISTED", "DISCLAIMER_MISSING"]
    assert all(set(v) == {"rule", "message", "snippet", "sentence", "hint"} for v in out["violations"])
    price = next(v for v in out["violations"] if v["rule"] == "PRICE_NOT_WHITELISTED")
    assert price["snippet"] == "止损位 1234.56" and "1234.56" in price["sentence"]
    assert price["hint"].startswith("白名单中最接近的价位：") and price["hint"].count("、") == 2


def test_lint_text_fragment_mode_keeps_sentence_checks_only(capsys) -> None:
    """Review Focus 3：片段里有白名单外价格与概率措辞照样拦截，但不因缺免责声明、缺否决置顶报错。"""
    rc, out = _lint_json(["--text", BAD_TEXT], capsys)
    assert rc == 1 and {v["rule"] for v in out["violations"]} == {"UNVALIDATED_PROBABILITY", "PRICE_NOT_WHITELISTED"}
    result = json.loads(LINT_RESULT.read_text(encoding="utf-8"))
    stop = f"{result['plan']['long']['stop_loss_barrier']:.2f}"
    assert lint_response.main(["--result", str(LINT_RESULT), "--text", f"跌破止损 {stop} 后计划失效。"]) == 0
    assert json.loads(capsys.readouterr().out)["response"] == "<text>"


def test_lint_text_rejects_session_context(tmp_path: Path, capsys) -> None:
    ctx = tmp_path / "ctx.json"
    ctx.write_text("{}", encoding="utf-8")
    rc = lint_response.main(["--result", str(LINT_RESULT), "--text", "x", "--session-context", str(ctx)])
    assert rc == 2 and capsys.readouterr().err.startswith("[INVALID_ARGUMENT]")


def test_lint_messages_match_detailed_and_every_rule_has_hint() -> None:
    result = json.loads(LINT_RESULT.read_text(encoding="utf-8"))
    detailed = lint_response.lint_agent_response_detailed(BAD_TEXT, result)
    assert lint_response.lint_agent_response(BAD_TEXT, result) == [v["message"] for v in detailed]
    assert len(lint_response.RULE_HINTS) == 24 and lint_response.WHOLE_TEXT_RULES <= set(lint_response.RULE_HINTS)


# ---------------------------------------------------------------------------
# 查询工具（规格第 5.1 节）
# ---------------------------------------------------------------------------
from conftest import load_v6  # noqa: E402
from test_v6_contract import KEYPATH_CONFIGS, REQ_BASE  # noqa: E402


def _pipeline(config_id: str, tmp_path: Path) -> tuple[dict, Path]:
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = analyze_and_forecast.run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    return result, Path(rep["rendered_paths"]["result_json"])


def test_query_topics_render_and_report_sections_pass_lint(replay_recorded, tmp_path: Path) -> None:
    import query_result

    result, _ = _pipeline("00700_hk", tmp_path)
    for topic in query_result.TOPICS:
        if topic == "backtest":
            continue
        text = query_result.render_topic(topic, result)
        assert text.strip(), topic
        if topic in query_result.JSON_TOPICS:
            assert text.startswith("提示："), topic
        else:
            assert lint_response.lint_agent_response_detailed(text, result, fragment=True) == [], topic


def test_query_field_path_index_and_unknown(replay_recorded, tmp_path: Path, capsys) -> None:
    import query_result

    result, res_path = _pipeline("00700_hk", tmp_path)
    assert query_result.field_value(result, "plan.long.stop_loss_barrier") == result["plan"]["long"]["stop_loss_barrier"]
    assert query_result.main(["--result", str(res_path), "scenarios.active[0]"]) == 0
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1]) == result["scenarios"]["active"][0]
    assert query_result.main(["--result", str(res_path), "plan.long.stop_loss_barrier"]) == 0
    first_line, body = capsys.readouterr().out.split("\n", 1)
    assert first_line == query_result.JSON_HINT
    assert json.loads(body) == result["plan"]["long"]["stop_loss_barrier"]
    assert query_result.main(["--result", str(res_path), "plan.nope"]) == 2
    err = json.loads(capsys.readouterr().out)["error"]
    assert err["code"] == "INVALID_ARGUMENT" and "可用主题" in err["message"] and "risk" in err["message"]
    assert query_result.main(["--result", str(res_path), "backtest"]) == 2  # 未带回测
    capsys.readouterr()


def test_query_explain_returns_one_section(capsys) -> None:
    import query_result

    assert query_result.main(["--explain", "plan.long.stop_loss_barrier"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## `plan`") and "## `volatility_range`" not in out
    assert query_result.main(["--explain", "market_context.structure.channel"]) == 0
    assert capsys.readouterr().out.startswith("### `market_context.structure`")
    assert query_result.main(["--explain", "backtest.all_long_signals"]) == 0
    assert capsys.readouterr().out.startswith("## `*_backtest.json`")


def test_query_formula_sections_and_errors(capsys) -> None:
    import query_result

    assert query_result.main(["--formula", "浪型"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## 1.1 结构层轨道、浪型计数与三条推演") and "## 2. " not in out
    assert query_result.main(["--formula", "scripts"]) == 0  # 4 个小节：只列标题
    assert capsys.readouterr().out.startswith("匹配到多个小节")
    assert query_result.main(["--formula", "zzz不存在"]) == 2
    assert "全部标题" in json.loads(capsys.readouterr().out)["error"]["message"]


@pytest.mark.slow
def test_query_backtest_topic_finds_file_beside_result(replay_recorded, tmp_path: Path, capsys) -> None:
    import query_result

    _, res_path = _pipeline("600519_equity_backtest", tmp_path)
    assert query_result.main(["--result", str(res_path), "backtest"]) == 0
    assert capsys.readouterr().out.startswith("## 7. 历史计划回放回测")


def test_query_field_path_digit_leading_key(replay_recorded, tmp_path: Path, capsys) -> None:
    import query_result

    result, res_path = _pipeline("00700_hk", tmp_path)
    assert query_result.main(["--result", str(res_path), "indicators.mtf_technicals.1D"]) == 0
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1]) == result["indicators"]["mtf_technicals"]["1D"]


# ---------------------------------------------------------------------------
# 股票池与告警的摘要输出（规格第 5.3 节）
# ---------------------------------------------------------------------------
SCAN_SYMBOLS = ["600519.SH", "000001.SH", "00700.HK", "NVDA.US", "BAD_SYM_XYZ"]


def _scan(argv: list[str], tmp_path: Path, capsys) -> tuple[str, dict]:
    import scan_watchlist

    assert scan_watchlist.main([*argv, "--output-dir", str(tmp_path), "--max-workers", "1", "--delay-ms", "0"]) == 0
    out = capsys.readouterr().out
    return out, json.loads(out)


@pytest.mark.slow
def test_scan_stdout_is_compact_summary_and_json_drops_sparkline(replay_recorded, tmp_path: Path, capsys) -> None:
    out, env = _scan(["--symbols", ",".join(SCAN_SYMBOLS), "--top", "2"], tmp_path, capsys)
    assert out.count("\n") == 1
    assert {k: env[k] for k in ("status", "requested", "succeeded", "failed")} == {"status": "ok", "requested": 5, "succeeded": 4, "failed": 1}
    assert env["files"] == {"json": "watchlist_screener.json", "md": "watchlist_screener.md", "html": "watchlist_workbench.html"}
    assert len(env["top"]) == 4 and all(set(t) == {"symbol", "name", "rule_score", "risk_veto", "action_cn"} for t in env["top"])
    assert [e["symbol"] for e in env["errors"]] == ["BAD_SYM_XYZ"]
    data = json.loads((tmp_path / "watchlist_screener.json").read_text(encoding="utf-8"))
    assert len(data["items"]) == 4 and all("sparkline" not in it for it in data["items"])
    html = (tmp_path / "watchlist_workbench.html").read_text(encoding="utf-8")
    assert '"sparkline":[' in html  # 工作台仍内嵌走势数据
    md = (tmp_path / "watchlist_screener.md").read_text(encoding="utf-8")
    assert "共 4 只，以下列出前 2 只，完整列表见 watchlist_screener.json。" in md
    rows = [line for line in md.splitlines() if line.startswith("| ") and not line.startswith(("| 代码", "| ---"))]
    assert len(rows) == 2


def test_scan_all_failed_still_prints_ok_summary(tmp_path: Path, capsys) -> None:
    """Review Focus 5：全部失败时仍是 ok 摘要，top 为空，errors 只列前 5 条，md 照样写出表头与失败列表。"""
    bad = ",".join(f"BAD_SYM_{i}" for i in range(7))
    _, env = _scan(["--symbols", bad], tmp_path, capsys)
    assert env["status"] == "ok" and env["succeeded"] == 0 and env["failed"] == 7
    assert env["top"] == [] and len(env["errors"]) == 5
    md = (tmp_path / "watchlist_screener.md").read_text(encoding="utf-8")
    assert "| 代码 |" in md and "## 失败/跳过标的" in md and md.count("- `BAD_SYM_") == 7


def test_alerts_export_and_check_write_files_and_print_summary(replay_recorded, tmp_path: Path, capsys) -> None:
    import check_alerts
    from contract_v6 import SCHEMA_VERSION

    rep = analyze_and_forecast.run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE}, output_dir=tmp_path)
    res_path = Path(rep["rendered_paths"]["result_json"])
    assert check_alerts.main(["--export", "--result", str(res_path)]) == 0
    env = json.loads(capsys.readouterr().out)
    doc = json.loads((tmp_path / "alerts.json").read_text(encoding="utf-8"))
    assert doc["schema_version"] == SCHEMA_VERSION and doc["alerts_count"] == len(doc["alerts"]) > 0
    assert env == {"status": "ok", "alerts_count": doc["alerts_count"], "by_symbol": {"600519.SH": doc["alerts_count"]}, "output": str(tmp_path / "alerts.json")}
    bars = RECORDED_DIR / "sina_daily" / "sh600519.json"
    assert check_alerts.main(["--check", "--alerts", str(tmp_path / "alerts.json"), "--bars", str(bars), "--offline"]) == 0
    env = json.loads(capsys.readouterr().out)
    full = json.loads((tmp_path / "alerts_check.json").read_text(encoding="utf-8"))
    assert env["output"] == str(tmp_path / "alerts_check.json") and "pending" not in env
    assert env["pending_count"] == full["pending_count"] == len(full["pending"])
    assert env["triggered"] == full["triggered"] and env["errors"] == full["errors"]


# ---------------------------------------------------------------------------
# 回测缓存（规格第 5.4 节）
# ---------------------------------------------------------------------------
import copy  # noqa: E402

import data_gateway  # noqa: E402
from conftest import _ORIG_RUN_PIPELINE  # noqa: E402

CACHE_REQ = {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE}


def test_backtest_cache_key_tracks_bundle_params_and_step(replay_recorded) -> None:
    bundle = data_gateway.load_bundle(dict(CACHE_REQ), input_path=None, allow_network=True)
    key = analyze_and_forecast.backtest_cache_key(bundle, CACHE_REQ, 40)
    assert len(key) == 64
    assert key == analyze_and_forecast.backtest_cache_key(copy.deepcopy(bundle), dict(CACHE_REQ), 40)
    # 展示窗口与配色不影响回测
    assert key == analyze_and_forecast.backtest_cache_key(bundle, {**CACHE_REQ, "display_bars": 250, "color_scheme": "us_green_up"}, 40)
    trimmed = copy.deepcopy(bundle)
    trimmed["target"]["bars"] = trimmed["target"]["bars"][:-1]  # 只截掉最后一根真实K线
    assert key != analyze_and_forecast.backtest_cache_key(trimmed, CACHE_REQ, 40)
    assert key != analyze_and_forecast.backtest_cache_key(bundle, {**CACHE_REQ, "max_risk_pct": 0.02}, 40)
    assert key != analyze_and_forecast.backtest_cache_key(bundle, CACHE_REQ, 20)


def test_backtest_cache_key_tracks_script_source_digest(replay_recorded, monkeypatch) -> None:
    bundle = data_gateway.load_bundle(dict(CACHE_REQ), input_path=None, allow_network=True)
    key = analyze_and_forecast.backtest_cache_key(bundle, CACHE_REQ, 40)
    assert len(analyze_and_forecast._scripts_code_digest()) == 64
    monkeypatch.setattr(analyze_and_forecast, "_scripts_code_digest", lambda: "x")
    assert key != analyze_and_forecast.backtest_cache_key(bundle, CACHE_REQ, 40)


@pytest.mark.slow
def test_backtest_cache_hit_miss_corrupt_and_as_of(replay_recorded, tmp_path: Path) -> None:
    """Review Focus 4：缓存文件损坏时当作未命中重算并覆盖，回测结果与不用缓存时逐字节一致。"""
    out = tmp_path / "out"
    cache_dir = out / ".cache" / "backtest"

    def run(req: dict) -> dict:
        return _ORIG_RUN_PIPELINE(dict(req), output_dir=out, run_backtest=True, backtest_step=40)

    first = run(CACHE_REQ)
    bt_file = Path(first["rendered_paths"]["backtest_json"])
    bt_bytes = bt_file.read_bytes()
    report_bytes = Path(first["rendered_paths"]["report_md"]).read_bytes()
    extra_files = ("report_md", "brief_md", "chart_data_json")
    first_bytes = {k: Path(first["rendered_paths"][k]).read_bytes() for k in extra_files}
    assert first["backtest_cache"] == "miss"
    cache_files = list(cache_dir.glob("*.json"))
    assert len(cache_files) == 1

    second = run(CACHE_REQ)
    assert second["backtest_cache"] == "hit"
    assert bt_file.read_bytes() == bt_bytes and Path(second["rendered_paths"]["report_md"]).read_bytes() == report_bytes
    for k in extra_files:
        assert Path(second["rendered_paths"][k]).read_bytes() == first_bytes[k], k

    cache_files[0].write_text("{not json", encoding="utf-8")
    third = run(CACHE_REQ)
    assert third["backtest_cache"] == "miss" and bt_file.read_bytes() == bt_bytes
    for k in extra_files:
        assert Path(third["rendered_paths"][k]).read_bytes() == first_bytes[k], k
    assert json.loads(cache_files[0].read_text(encoding="utf-8"))["backtest"]  # 已重写为有效缓存

    fourth = run({**CACHE_REQ, "as_of": "2026-10-14"})
    assert fourth["backtest_cache"] == "miss" and len(list(cache_dir.glob("*.json"))) == 2


@pytest.mark.slow
def test_cli_envelope_reports_backtest_cache(replay_recorded, monkeypatch, tmp_path: Path, capsys) -> None:
    # conftest 的流水线缓存会复用第一次的报告，这里换回原始 run_pipeline 才能看到真实的命中情况
    monkeypatch.setattr(analyze_and_forecast, "run_pipeline", _ORIG_RUN_PIPELINE)
    argv = ["--market", "CN", "--symbol", "600519.SH", "--asset-type", "equity", "--output-dir", str(tmp_path)]
    rc, env = _cli([*argv, "--backtest", "--backtest-step", "40"], capsys)
    assert rc == 0 and env["backtest_cache"] == "miss"
    rc, env = _cli([*argv, "--backtest", "--backtest-step", "40"], capsys)
    assert rc == 0 and env["backtest_cache"] == "hit"
    rc, env = _cli(argv, capsys)
    assert rc == 0 and "backtest_cache" not in env


def test_reply_contract_lists_every_lint_rule_code() -> None:
    text = (Path(lint_response.__file__).resolve().parent.parent / "references" / "reply-contract.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"^\| `([A-Z_]+)` \|", text, re.M))
    assert listed == set(lint_response.RULE_HINTS)
    skipped = set(re.findall(r"^\| `([A-Z_]+)` \|[^\n]*\| 跳过 \|$", text, re.M))
    assert skipped == set(lint_response.WHOLE_TEXT_RULES)


def test_reply_example_quotes_rendered_example_brief() -> None:
    """reply-example.md 的正例必须是示例茅台的精简回复原文（只多一句补充句），示例重新生成后不得过期。"""
    from render_report_md import render_brief_markdown

    root = Path(lint_response.__file__).resolve().parents[2]
    ex = root / "examples" / "600519.SH"
    result = json.loads((ex / "600519.SH_result.json").read_text(encoding="utf-8"))
    backtest = json.loads((ex / "600519.SH_backtest.json").read_text(encoding="utf-8"))
    text = (root / "kline-structure-chart" / "references" / "reply-example.md").read_text(encoding="utf-8")
    good = text.split("## 合格的回复", 1)[1].split("## 不合格的回复", 1)[0]
    quoted = "\n".join(line[2:] for line in good.splitlines() if line.startswith(">"))
    supplement = "直接回答：风控已否决做多，下面的点位只用于观察；本次没有建议股数。"
    assert supplement in quoted
    assert quoted.replace("\n\n" + supplement, "", 1) == render_brief_markdown(result, backtest).rstrip("\n")
