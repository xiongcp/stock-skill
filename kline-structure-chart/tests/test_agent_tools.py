"""Agent 工具：名称自动解析、lint 片段模式与 JSON 输出、查询工具、股票池与告警摘要、回测缓存（规格 2026-12-02 第 4.1、5 节）。"""
from __future__ import annotations

import json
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
    assert json.loads(capsys.readouterr().out) == result["scenarios"]["active"][0]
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
    assert json.loads(capsys.readouterr().out) == result["indicators"]["mtf_technicals"]["1D"]
