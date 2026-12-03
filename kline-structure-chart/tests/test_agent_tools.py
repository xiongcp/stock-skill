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
