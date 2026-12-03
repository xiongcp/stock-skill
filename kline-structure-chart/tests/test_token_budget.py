"""规格 2026-12-02 第 3.1 节的离线 token 预算（估算单位，只用于前后对比与防回退）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS = TESTS_DIR.parent / "scripts"
for _p in (str(TESTS_DIR), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import analyze_and_forecast  # noqa: E402
from conftest import RECORDED_DIR, load_v6  # noqa: E402
from test_docs_contract import _frontmatter  # noqa: E402
from test_v6_contract import KEYPATH_CONFIGS, REQ_BASE  # noqa: E402
from token_budget import BUDGETS, est  # noqa: E402

SCAN_SYMBOLS = "600519.SH,000001.SH,00700.HK,NVDA.US,BAD_SYM_XYZ"


def _cli_args(request: dict, kw: dict, out_dir: Path) -> list[str]:
    args = ["--market", request["market"], "--symbol", request["symbol"], "--asset-type", request["asset_type"], "--output-dir", str(out_dir)]
    if request.get("account_equity"):
        args += ["--account-equity", str(request["account_equity"]), "--max-risk-pct", str(request["max_risk_pct"])]
    if kw.get("run_backtest"):
        args += ["--backtest", "--backtest-step", str(kw["backtest_step"])]
    return args


def test_est_counts_cjk_as_one_and_others_by_3_2() -> None:
    assert est("") == 0
    assert est("茅台") == 2
    assert est("abcdefghijklmnop") == 5  # 16 / 3.2
    assert est("茅台 NVDA") == round(2 + 5 / 3.2)


@pytest.mark.xfail(strict=True, reason="任务 10 重写 SKILL.md 后达标")
def test_skill_description_budget() -> None:
    fields, _ = _frontmatter()
    assert est(str(fields["description"])) <= BUDGETS["description"]


@pytest.mark.xfail(strict=True, reason="任务 10 重写 SKILL.md 后达标")
def test_skill_body_budget() -> None:
    _, body = _frontmatter()
    assert est(body) <= BUDGETS["skill_body"]


@pytest.mark.parametrize("config_id", list(KEYPATH_CONFIGS))
def test_brief_budget(replay_recorded, tmp_path: Path, config_id: str) -> None:
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = analyze_and_forecast.run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    limit = BUDGETS["brief_backtest"] if kw.get("run_backtest") else BUDGETS["brief"]
    assert est(brief) <= limit, f"{config_id}: {est(brief)} > {limit}"


@pytest.mark.parametrize(
    "config_id",
    [
        pytest.param(c, marks=pytest.mark.slow)
        if "backtest" in c
        else pytest.param(c, marks=pytest.mark.xfail(strict=True, reason="00700_hk 信封非 brief 部分约 510 > 450：quality.notes 约 248（与 brief 重复），待控制器裁决"))
        if c == "00700_hk"
        else c
        for c in KEYPATH_CONFIGS
    ],
)
def test_envelope_budget(replay_recorded, tmp_path: Path, capsys, config_id: str) -> None:
    request, kw = KEYPATH_CONFIGS[config_id]
    assert analyze_and_forecast.main(_cli_args(request, kw, tmp_path)) == 0
    out = capsys.readouterr().out
    env = json.loads(out)
    assert est(out) <= est(env["brief"]) + BUDGETS["envelope_over_brief"], f"{config_id}: {est(out)} vs brief {est(env['brief'])}"


@pytest.mark.xfail(strict=True, reason="任务 7 新增 query_result.py 后达标")
@pytest.mark.parametrize("config_id", ["00700_hk", "600519_equity_backtest"])
def test_query_topic_budget(replay_recorded, tmp_path: Path, config_id: str) -> None:
    import query_result

    request, kw = KEYPATH_CONFIGS[config_id]
    rep = analyze_and_forecast.run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    bt_path = rep["rendered_paths"].get("backtest_json")
    backtest = json.loads(Path(bt_path).read_text(encoding="utf-8")) if bt_path else None
    for topic in query_result.TOPICS:
        if topic == "backtest" and backtest is None:
            continue
        text = query_result.render_topic(topic, result, backtest)
        assert est(text) <= BUDGETS["query_topic"], f"{config_id} {topic}: {est(text)}"


@pytest.mark.slow
@pytest.mark.xfail(strict=True, reason="任务 8 股票池标准输出改为摘要后达标")
def test_scan_stdout_and_watchlist_md_budget(replay_recorded, tmp_path: Path, capsys) -> None:
    import scan_watchlist

    rc = scan_watchlist.main(["--symbols", SCAN_SYMBOLS, "--output-dir", str(tmp_path), "--max-workers", "1", "--delay-ms", "0"])
    assert rc == 0
    out = capsys.readouterr().out
    assert json.loads(out)["requested"] == 5
    assert est(out) <= BUDGETS["scan_stdout"], est(out)
    md_lines = (tmp_path / "watchlist_screener.md").read_text(encoding="utf-8").splitlines()
    rows = [line for line in md_lines if line.startswith("| ") and not line.startswith(("| 代码", "| ---"))]
    rest = [line for line in md_lines if line not in rows]
    worst = est("\n".join(rest)) + 20 * max(est(r) for r in rows)  # 默认列前 20 只的最坏长度
    assert worst <= BUDGETS["watchlist_md_top20"], worst


@pytest.mark.xfail(strict=True, reason="任务 8 告警标准输出改为摘要后达标")
def test_alerts_stdout_budget(replay_recorded, tmp_path: Path, capsys) -> None:
    import check_alerts

    rep = analyze_and_forecast.run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE}, output_dir=tmp_path)
    res_path = Path(rep["rendered_paths"]["result_json"])
    assert check_alerts.main(["--export", "--result", str(res_path)]) == 0
    assert est(capsys.readouterr().out) <= BUDGETS["alerts_stdout"]
    bars = RECORDED_DIR / "sina_daily" / "sh600519.json"
    assert check_alerts.main(["--check", "--alerts", str(tmp_path / "alerts.json"), "--bars", str(bars), "--offline"]) == 0
    env = json.loads(capsys.readouterr().out)
    env.pop("triggered")  # 已触发项明细不计入预算
    assert est(json.dumps(env, ensure_ascii=False, separators=(",", ":"))) <= BUDGETS["alerts_stdout"]
