#!/usr/bin/env python3
"""多市场 (A股/港股/美股 · 大盘+个股) K线数学结构、三重屏障风控与15日正常波动范围同源双出入口。

一次运行同时产出：
1. result.json        — v6 稳定契约：通过 assets/analysis.schema.json 全量校验的结论、结构、指标、情景、计划与正常波动范围
2. chart_data.json    — 渲染数据（K线、拐点、背景层、路径点与回放快照），非稳定接口，只供本技能的 PNG/HTML 渲染器读取
3. preview.png        — 供 AI 聊天窗口直接内嵌展示的 1920x1160 高清结构与预测图
4. dashboard.html     — 零外部依赖、支持图层开关、悬停查看 OHLC/均线/RSI/分位、相对强弱切换与时间推演回放的单文件交互终端
5. backtest.json      — (当传入 --backtest 时) 因果回放审计、线上计划逐日回放回测与分位区间覆盖率审计
6. report.md          — 按 SKILL.md 回复契约组织的中文分析报告，数字全部取自 result.json（与 backtest.json）
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import resolve_symbol
from analysis import analyze_bundle
from contract_v6 import SCHEMA_VERSION, artifact_files, build_chart_data, build_result
from contracts import (
    AnalysisRequest,
    ContractViolationError,
    InsufficientHistoryError,
    sanitize_filename,
    validate_chart_data,
    validate_report,
)
from data_gateway import load_bundle, load_compare_series
from evaluation import run_causal_replay_audit, run_plan_backtest
from market_rules import price_decimals, resolve_instrument, round_to_tick
from render_html import render_html
from render_report_md import render_brief_markdown, render_report_markdown
from render_structure_chart import render as render_png_chart
from structure import compute_structure_layer

MAX_RISK_PCT_LIMIT = 0.05  # 单笔风险上限 5%：更大的值几乎都是把百分数当比例传入

EXIT_INTERNAL_ERROR = 1
EXIT_INVALID_ARGUMENT = 2
EXIT_DATA_UNAVAILABLE = 3
EXIT_INSUFFICIENT_HISTORY = 4
_ENVELOPE_VERDICT_KEYS = ("action", "action_cn", "risk_veto", "veto_reasons", "rule_score", "rating_cn", "headline_cn")

BACKTEST_CACHE_VERSION = 1  # 回测载荷结构或回测算法变化时加 1，使旧缓存全部失效
_CACHE_IGNORED_REQUEST_KEYS = ("display_bars", "color_scheme")  # 只影响展示，不影响回测


@functools.lru_cache(maxsize=1)
def _scripts_code_digest() -> str:
    """技能 scripts/*.py 源码字节的 SHA-256（按文件名排序），每个进程只算一次。"""
    h = hashlib.sha256()
    for f in sorted(Path(__file__).resolve().parent.glob("*.py"), key=lambda q: q.name):
        h.update(f.name.encode("utf-8") + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def backtest_cache_key(bundle: dict[str, Any], request: dict[str, Any], backtest_step: int) -> str:
    """回测缓存键：整个行情包 + 除展示参数外的全部请求参数 + 步长 + 版本（规格 2026-12-02 第 5.4 节）。

    run_plan_backtest 读取行情包的 provenance 与 extra_context，因果回放审计还沿用盘中K线，
    只列举部分字段无法保证"键相同则结果相同"，所以对整包取哈希。技能脚本源码摘要也在键里：
    任何脚本改动都会使缓存失效，不会拿旧算法的回测配新代码的 result.json。
    """
    payload = {
        "cache_version": BACKTEST_CACHE_VERSION,
        "schema_version": SCHEMA_VERSION,
        "code_digest": _scripts_code_digest(),
        "bundle": bundle,
        "request": {k: v for k, v in request.items() if k not in _CACHE_IGNORED_REQUEST_KEYS},
        "backtest_step": int(backtest_step),
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _read_backtest_cache(path: Path) -> dict[str, Any] | None:
    """读不到、损坏或结构不对都当作未命中。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("backtest"), dict) and "causal_replay_audit" in data:
        return data
    return None


def _fail(code: str, message: str, exit_code: int, candidates: list[dict[str, Any]] | None = None) -> int:
    # 标准输出给 agent 解析的 JSON；stderr 保留 [CODE] 前缀，兼容按文字前缀判断的旧调用方
    error: dict[str, Any] = {"code": code, "message": message}
    if candidates is not None:
        error["candidates"] = candidates
    print(json.dumps({"status": "error", "error": error}, ensure_ascii=False))
    print(f"[{code}] {message}", file=sys.stderr)
    return exit_code


_RESOLVE_TRIGGERS = ("Cannot resolve market", "Ambiguous symbol")


def _needs_name_resolution(symbol: str, market: str | None, asset_type: str | None) -> bool:
    """名称（非 ASCII）或无法直接识别的代码才走搜索；完整代码保持原路径。"""
    if not symbol.isascii():
        return True
    try:
        resolve_instrument(symbol, market=market, asset_type=asset_type)
    except ValueError as exc:
        return str(exc).startswith(_RESOLVE_TRIGGERS)
    return False


def run_pipeline(
    request: AnalysisRequest,
    output_dir: Path,
    input_path: Path | None = None,
    allow_network: bool = True,
    run_backtest: bool = False,
    backtest_step: int = 1,
    compare_symbol: str | None = None,
    benchmark_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    disp_days = int(request.get("display_bars") or 120)
    horizon_bars = int(request.get("horizon_bars") or 15)
    if not 60 <= disp_days <= 500:
        raise ValueError(f"--days must be between 60 and 500, got {disp_days}")
    if not 1 <= horizon_bars <= 60:
        raise ValueError(f"--horizon-bars must be between 1 and 60, got {horizon_bars}")
    # 资金参数是比例，最常见的误用是把 1% 写成 1（单笔风险变成 100% 净值），超出范围直接拒绝而不是静默截断
    max_risk_pct = request.get("max_risk_pct")
    if max_risk_pct is not None and not (math.isfinite(float(max_risk_pct)) and 0 < float(max_risk_pct) <= MAX_RISK_PCT_LIMIT):
        raise ValueError(
            f"--max-risk-pct 是单笔风险占净值的比例，取值 (0, {MAX_RISK_PCT_LIMIT}]，例如 1% 写 0.01，got {max_risk_pct}"
        )
    account_equity = request.get("account_equity")
    if account_equity is not None and not (math.isfinite(float(account_equity)) and float(account_equity) > 0):
        raise ValueError(f"--account-equity 必须是大于 0 的有限数值，got {account_equity}")
    output_dir.mkdir(parents=True, exist_ok=True)
    load_kwargs: dict[str, Any] = {"input_path": input_path, "allow_network": allow_network}
    if benchmark_cache is not None:
        load_kwargs["benchmark_cache"] = benchmark_cache
    bundle = load_bundle(request, **load_kwargs)
    # 结构层只算一次：同一份结果写入 JSON 并交给 PNG 渲染器（算图分离）；价格文本按价位表精度，与 report.md 一致
    inst = bundle["target"]["instrument"]
    layer = compute_structure_layer(
        bundle["target"]["bars"],
        bundle["target"].get("intraday"),
        int(request.get("display_bars") or 120),
        price_decimals=lambda price, day: price_decimals(price, inst["market"], inst["asset_type"], day),
        horizon_bars=horizon_bars,
        round_price=lambda price, day: round_to_tick(price, inst["market"], inst["asset_type"], day),
    )
    report = analyze_bundle(bundle, request, include_replay=True, structure=layer)

    meta = report["meta"]
    quality = report["quality"]
    safe_sym = sanitize_filename(meta["symbol"])
    files = artifact_files(safe_sym, has_backtest=run_backtest)
    paths = {key: output_dir / name for key, name in files.items()}

    report["rendered_paths"] = {key: str(p.resolve()) for key, p in paths.items()}

    bt_payload: dict[str, Any] | None = None
    cache_path: Path | None = None
    if run_backtest:
        cache_path = output_dir / ".cache" / "backtest" / f"{backtest_cache_key(bundle, request, backtest_step)}.json"
        bt_payload = _read_backtest_cache(cache_path)
        report["backtest_cache"] = "hit" if bt_payload is not None else "miss"
    if run_backtest and bt_payload is None:
        bt_res = run_plan_backtest(
            bundle,
            request,
            horizon_bars=int(request.get("horizon_bars") or 15),
            step=backtest_step,
        )
        causal_audit = run_causal_replay_audit(bundle["target"]["bars"], bundle=bundle)
        bt_payload = {
            "schema_version": SCHEMA_VERSION,
            "symbol": meta["symbol"],
            "market": meta["market"],
            "causal_replay_audit": causal_audit,
            "backtest": bt_res,
        }

    compare_payload: dict[str, Any] | None = None
    if compare_symbol:
        compare_payload = load_compare_series(
            compare_symbol,
            layer["view"],
            market=request.get("market"),
            as_of=request.get("as_of"),
            allow_network=allow_network,
        )

    # 先投影并自检，通过后才写任何产物：自检失败时输出目录里不会混入一半新、一半旧的文件
    result = build_result(report, files)
    chart = build_chart_data(report, backtest=bt_payload, compare=compare_payload)
    try:
        validate_report(result)
        validate_chart_data(chart)
    except ValueError as exc:
        raise ContractViolationError(f"内部错误：输出未通过 v6 契约自检（{exc}）") from exc

    title = (
        f"{meta['name']} ({meta['symbol']}) · 近{request.get('display_bars', 120)}日数学结构与未来{request.get('horizon_bars', 15)}日推演"
    )
    legacy_summary = render_png_chart(
        bundle["target"]["bars"],
        bundle["target"].get("intraday"),
        title,
        paths["preview_png"],
        show=int(request.get("display_bars") or 120),
        data_source=str(meta["data_source"]),
        data_warning="；".join(quality["warnings"]) if quality["status"] != "OK" else None,
        structure=layer,
        color_scheme=meta["color_scheme"],
        quality_status=quality["status"],
        risk_veto=report["debate_and_veto"],
        conformal_forecast=report["future_projection_15d"],
        volume_profile=report.get("volume_profile"),
    )
    report["legacy_summary"] = legacy_summary
    if cache_path is not None and report.get("backtest_cache") == "miss":
        # 自检通过后才写缓存：自检失败时输出目录不留任何文件
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(bt_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if bt_payload is not None:
        paths["backtest_json"].write_text(json.dumps(bt_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    render_html(result, chart, paths["dashboard_html"])
    paths["result_json"].write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["chart_data_json"].write_text(json.dumps(chart, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # 面向回答的中文 Markdown 报告：数字全部取自 result.json，供 agent 直接转述
    paths["report_md"].write_text(render_report_markdown(result, bt_payload), encoding="utf-8")
    # 精简回复：必备项按序输出、构造即合规，Agent 原样发送（规格 2026-12-02 第 4.2 节）
    paths["brief_md"].write_text(render_brief_markdown(result, bt_payload), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-market K-line algebraic analyzer & conformal forecaster")
    parser.add_argument("--market", choices=["CN", "HK", "US"], default=None, help="Market code: CN, HK, US")
    parser.add_argument("--symbol", required=True, help="Instrument symbol, e.g. 000001.SH, 600519.SH, 00700.HK, NVDA.US")
    parser.add_argument("--name", default=None, help="Optional instrument display name (auto-detects ST/*ST when containing ST)")
    parser.add_argument("--asset-type", choices=["index", "equity", "etf"], default=None)
    parser.add_argument("--st", action="store_true", help="Mark CN A-share stock as ST/*ST risk-warning stock")
    parser.add_argument("--ipo-no-limit", action="store_true", help="Mark CN stock as within first 5 IPO trading days without price limit")
    parser.add_argument("--benchmark", default=None, help="Optional benchmark symbol override")
    parser.add_argument("--compare", default=None, help="Optional second symbol to overlay normalized comparison curve")
    parser.add_argument("--days", type=int, default=120, help="Display bars (60~500)")
    parser.add_argument("--horizon-bars", type=int, default=15, help="Future forecast horizon bars (default 15)")
    parser.add_argument("--as-of", default=None, help="Optional cutoff date YYYY-MM-DD")
    parser.add_argument(
        "--adjustment",
        choices=["raw", "split", "total_return"],
        default=None,
        help="Price adjustment (default: total_return for equity/ETF = 前复权含分红, raw for index)",
    )
    parser.add_argument(
        "--color-scheme",
        choices=["auto", "cn_red_up", "us_green_up"],
        default="auto",
        help="Candlestick color scheme (default: auto = cn_red_up for CN/HK, us_green_up for US)",
    )
    parser.add_argument("--account-equity", type=float, default=None, help="Optional account equity for lot-size position sizing")
    parser.add_argument(
        "--max-risk-pct", type=float, default=0.01, help="Max risk fraction per trade, 0 < x <= 0.05 (default 0.01 = 1%%; write 1%% as 0.01)"
    )
    parser.add_argument("--input", default=None, help="Optional local real JSON bundle or bar array file")
    parser.add_argument("--output-dir", required=True, help="Output directory for JSON + PNG + HTML artifacts")
    parser.add_argument("--offline", action="store_true", help="Disable live network requests (requires --input local file)")
    parser.add_argument("--backtest", action="store_true", help="Run plan-replay backtest & causal replay audit")
    parser.add_argument("--backtest-step", type=int, default=1, help="Decision-day step for plan replay backtest (default 1 = every bar)")
    args = parser.parse_args(argv)

    req: AnalysisRequest = {
        "symbol": args.symbol,
        "display_bars": args.days,
        "structure_bars": 120,
        "horizon_bars": args.horizon_bars,
        "account_equity": args.account_equity,
        "max_risk_pct": args.max_risk_pct,
        "color_scheme": args.color_scheme,  # type: ignore[typeddict-item]
        "timeframes": ["1D"],
    }
    if args.name:
        req["name"] = args.name
    if args.st:
        req["is_st"] = True
    if args.ipo_no_limit:
        req["is_ipo_no_limit"] = True
    if args.market:
        req["market"] = args.market  # type: ignore[typeddict-item]
    if args.asset_type:
        req["asset_type"] = args.asset_type  # type: ignore[typeddict-item]
    if args.benchmark:
        req["benchmark_symbol"] = args.benchmark
    if args.adjustment:
        req["adjustment"] = args.adjustment  # type: ignore[typeddict-item]
    if args.as_of:
        req["as_of"] = args.as_of

    try:
        resolved: dict[str, Any] | None = None
        if not (args.offline or args.input) and _needs_name_resolution(args.symbol, args.market, args.asset_type):
            found = resolve_symbol.resolve(args.symbol, market=args.market, asset_type=args.asset_type)
            if found["status"] != "RESOLVED":
                candidates = [{k: c[k] for k in ("symbol", "name", "market", "asset_type")} for c in found["candidates"]]
                return _fail("INVALID_ARGUMENT", "匹配到多个证券，请让用户选择", EXIT_INVALID_ARGUMENT, candidates=candidates)
            # 只用解析出的代码、市场与类型；名称与 ST 状态仍由流水线按 --as-of 截面判定
            req["symbol"] = found["symbol"]
            req["market"] = found["market"]  # type: ignore[typeddict-item]
            req["asset_type"] = found["asset_type"]  # type: ignore[typeddict-item]
            resolved = {k: found[k] for k in ("query", "symbol", "name", "market", "asset_type", "source")}
        run_kwargs: dict[str, Any] = {
            "output_dir": Path(args.output_dir),
            "input_path": Path(args.input) if args.input else None,
            "allow_network": not args.offline,
            "run_backtest": args.backtest,
            "backtest_step": max(1, args.backtest_step),
        }
        if args.compare:
            run_kwargs["compare_symbol"] = args.compare
        report = run_pipeline(req, **run_kwargs)
    except ContractViolationError as exc:
        # 技能自身的 bug，不是用户参数或行情问题；不写任何产物
        return _fail("INTERNAL_ERROR", str(exc), EXIT_INTERNAL_ERROR)
    except InsufficientHistoryError as exc:
        return _fail("INSUFFICIENT_HISTORY", str(exc), EXIT_INSUFFICIENT_HISTORY)
    except RuntimeError as exc:
        # 真实行情取不到：数据源失败、限流、数据损坏
        return _fail("DATA_UNAVAILABLE", str(exc), EXIT_DATA_UNAVAILABLE)
    except ValueError as exc:
        # 参数或输入不合法：代码无法识别、参数越界、本地文件格式错误（契约自检失败已在上面单独报告）
        return _fail("INVALID_ARGUMENT", str(exc), EXIT_INVALID_ARGUMENT)
    result = json.loads(Path(report["rendered_paths"]["result_json"]).read_text(encoding="utf-8"))
    envelope = {
        "status": "ok",
        "schema_version": result["schema_version"],
        "verdict": {k: result["verdict"][k] for k in _ENVELOPE_VERDICT_KEYS},
        "quality": {k: result["quality"][k] for k in ("status", "warnings", "notes")},
        "files": result["files"],
        "brief": Path(report["rendered_paths"]["brief_md"]).read_text(encoding="utf-8"),
    }
    if resolved:
        envelope["resolved"] = resolved
    if "backtest_cache" in report:
        envelope["backtest_cache"] = report["backtest_cache"]
    print(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
