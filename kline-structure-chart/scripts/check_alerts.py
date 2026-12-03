#!/usr/bin/env python3
"""TradingView 风格条件告警规则导出与巡检工具（纯确定性价位比对，严格只用真实已收盘行情）。

用法：
1. 从单股 result.json 或 watchlist_screener.json 导出告警清单：
   python scripts/check_alerts.py --export --result artifacts/cn/600519.SH_result.json --output artifacts/alerts.json
   python scripts/check_alerts.py --export --watchlist artifacts/wl/watchlist_screener.json --output artifacts/alerts.json
2. 针对最新真实已收盘行情（或本地真实行情文件 --bars + --offline）巡检触发状态：
   python scripts/check_alerts.py --check --alerts artifacts/alerts.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from contract_v6 import SCHEMA_VERSION
from data_gateway import _load_single_series, split_incomplete_last_bar
from market_rules import resolve_instrument


def _make_alert(
    symbol: str,
    market: str,
    kind: str,
    field: str,
    op: str,
    price: float,
    label_cn: str,
    source_as_of: str,
) -> dict[str, Any]:
    return {
        "id": f"{symbol}:{kind}:{source_as_of}",
        "symbol": symbol,
        "market": market,
        "kind": kind,
        "field": field,
        "op": op,
        "price": round(float(price), 4),
        "label_cn": label_cn,
        "source_as_of": source_as_of,
    }


def export_alerts_from_result(result: dict[str, Any]) -> list[dict[str, Any]]:
    """从 v6 result.json 导出关键结构与风控告警规则。"""
    meta = result.get("meta") or {}
    symbol = str(meta.get("symbol") or "")
    market = str(meta.get("market") or "")
    as_of = str(meta.get("as_of") or "")
    if not symbol:
        return []
    out: list[dict[str, Any]] = []
    sc = result.get("scenarios") or {}
    bo = (sc.get("breakout_level") or {}).get("price")
    bd = (sc.get("breakdown_level") or {}).get("price")
    if isinstance(bo, (int, float)):
        out.append(_make_alert(symbol, market, "BREAKOUT_UP", "close", ">=", float(bo), f"收盘上破关键阻力位 {bo}", as_of))
    if isinstance(bd, (int, float)):
        out.append(_make_alert(symbol, market, "BREAKDOWN_DOWN", "close", "<=", float(bd), f"收盘跌破关键支撑位 {bd}", as_of))

    pl = (result.get("plan") or {}).get("long") or {}
    sl = pl.get("stop_loss_barrier")
    tp1 = pl.get("take_profit_1")
    tp2 = pl.get("take_profit_2")
    ratchet = (pl.get("breakeven_ratchet") or {}).get("trigger_price")
    if isinstance(sl, (int, float)):
        out.append(_make_alert(symbol, market, "STOP_LOSS_HIT", "low", "<=", float(sl), f"盘中触及硬止损位 {sl}", as_of))
    if isinstance(tp1, (int, float)):
        out.append(_make_alert(symbol, market, "TAKE_PROFIT_1", "high", ">=", float(tp1), f"盘中触及第一目标位 TP1 {tp1}", as_of))
    if isinstance(tp2, (int, float)):
        out.append(_make_alert(symbol, market, "TAKE_PROFIT_2", "high", ">=", float(tp2), f"盘中触及第二目标位 TP2 {tp2}", as_of))
    if isinstance(ratchet, (int, float)):
        out.append(_make_alert(symbol, market, "RATCHET_TRIGGER", "high", ">=", float(ratchet), f"触及 +0.90R 移动保本触发位 {ratchet}", as_of))

    tz = (result.get("structure") or {}).get("tested_zones") or {}
    for sc_item in tz.get("scales") or []:
        if sc_item.get("scale") != "MAJOR":
            continue
        for z in (sc_item.get("zones") or [])[:2]:
            bp = z.get("break_price")
            if isinstance(bp, (int, float)) and z.get("state") in ("HOLDING", "TESTING", "FALSE_BREAK"):
                op = "<=" if z.get("side") == "SUPPORT" else ">="
                out.append(
                    _make_alert(
                        symbol,
                        market,
                        f"ZONE_BREAK_{z.get('side')}",
                        "close",
                        op,
                        float(bp),
                        f"主级别{z.get('name_cn', '价区')}失效位 {bp}",
                        as_of,
                    )
                )
    return out


def export_alerts_from_watchlist(watchlist: dict[str, Any]) -> list[dict[str, Any]]:
    """从 watchlist_screener.json 批量导出告警规则。"""
    out: list[dict[str, Any]] = []
    for it in watchlist.get("items") or []:
        sym = str(it.get("symbol") or "")
        mk = str(it.get("market") or "")
        as_of = str(it.get("as_of") or "")
        if not sym:
            continue
        for kind, key, field, op, desc in (
            ("BREAKOUT_UP", "breakout_price", "close", ">=", "收盘上破阻力位"),
            ("BREAKDOWN_DOWN", "breakdown_price", "close", "<=", "收盘跌破支撑位"),
            ("STOP_LOSS_HIT", "stop_loss", "low", "<=", "触及止损位"),
            ("TAKE_PROFIT_1", "tp1", "high", ">=", "触及 TP1"),
        ):
            val = it.get(key)
            if isinstance(val, (int, float)):
                out.append(_make_alert(sym, mk, kind, field, op, float(val), f"{desc} {val}", as_of))
    return out


def _eval_rule(bar: dict[str, Any], rule: dict[str, Any]) -> bool:
    field = str(rule["field"])
    val = float(bar[field])
    target = float(rule["price"])
    op = str(rule["op"])
    if op == ">=":
        return val >= target
    if op == ">":
        return val > target
    if op == "<=":
        return val <= target
    if op == "<":
        return val < target
    raise ValueError(f"Unsupported operator: {op!r}")


def check_alerts(
    alerts: list[dict[str, Any]],
    *,
    bars_by_symbol: dict[str, list[dict[str, Any]]] | None = None,
    allow_network: bool = True,
) -> dict[str, Any]:
    """按每个标的最新已收盘 K 线核验告警清单，不编造价格、不混入未收盘 K 线。"""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for a in alerts:
        grouped.setdefault(str(a["symbol"]), []).append(a)

    triggered: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for sym, sym_alerts in grouped.items():
        market = str(sym_alerts[0].get("market") or "")
        try:
            if bars_by_symbol is not None and sym in bars_by_symbol:
                bars = bars_by_symbol[sym]
            else:
                inst = resolve_instrument(sym, market=market or None)
                raw_bars, _src, _errs, _ph = _load_single_series(inst, datalen=90, allow_network=allow_network)
                bars, _intra = split_incomplete_last_bar(raw_bars, inst["market"])
            if not bars:
                raise RuntimeError(f"No completed bars for {sym}")
            latest = bars[-1]
            for rule in sym_alerts:
                hit = _eval_rule(latest, rule)
                rec = {
                    **rule,
                    "checked_day": str(latest["day"]),
                    "observed_value": float(latest[rule["field"]]),
                    "triggered": hit,
                }
                if hit:
                    triggered.append(rec)
                else:
                    pending.append(rec)
        except Exception as exc:  # noqa: BLE001
            errors.append({"symbol": sym, "code": "DATA_UNAVAILABLE", "message": str(exc)})

    return {
        "status": "ok",
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "triggered_count": len(triggered),
        "pending_count": len(pending),
        "error_count": len(errors),
        "triggered": triggered,
        "pending": pending,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TradingView 风格条件告警导出与已收盘行情巡检")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--export", action="store_true", help="从 result.json 或 watchlist_screener.json 导出告警清单")
    mode.add_argument("--check", action="store_true", help="针对最新已收盘行情核验告警清单")
    parser.add_argument("--result", type=Path, default=None, help="单股 *_result.json 路径")
    parser.add_argument("--watchlist", type=Path, default=None, help="watchlist_screener.json 路径")
    parser.add_argument(
        "--output", type=Path, default=None,
        help="--export：告警清单输出路径（默认 --result 或 --watchlist 同目录的 alerts.json）；--check：完整巡检结果输出路径（默认 <清单名>_check.json）",
    )
    parser.add_argument("--alerts", type=Path, default=None, help="待巡检的告警清单 JSON 路径")
    parser.add_argument("--bars", type=Path, default=None, help="可选本地真实行情 JSON 文件（数组或 {symbol: bars}）")
    parser.add_argument("--offline", action="store_true", help="禁用联网（配合 --bars 使用）")
    args = parser.parse_args(argv)

    if args.export:
        alerts: list[dict[str, Any]] = []
        if args.result:
            alerts.extend(export_alerts_from_result(json.loads(args.result.read_text(encoding="utf-8"))))
        if args.watchlist:
            alerts.extend(export_alerts_from_watchlist(json.loads(args.watchlist.read_text(encoding="utf-8"))))
        if not alerts:
            print(json.dumps({"status": "error", "error": {"code": "INVALID_ARGUMENT", "message": "未导出任何告警规则，请提供 --result 或 --watchlist"}}, ensure_ascii=False))
            return 2
        output = args.output or (args.result or args.watchlist).parent / "alerts.json"
        payload = {"schema_version": SCHEMA_VERSION, "alerts_count": len(alerts), "alerts": alerts}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        by_symbol: dict[str, int] = {}
        for alert in alerts:
            by_symbol[str(alert["symbol"])] = by_symbol.get(str(alert["symbol"]), 0) + 1
        summary = {"status": "ok", "alerts_count": len(alerts), "by_symbol": by_symbol, "output": str(output)}
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
        return 0

    if not args.alerts or not args.alerts.exists():
        print(json.dumps({"status": "error", "error": {"code": "INVALID_ARGUMENT", "message": "请提供存在的 --alerts JSON 文件"}}, ensure_ascii=False))
        return 2
    alerts_doc = json.loads(args.alerts.read_text(encoding="utf-8"))
    alerts_list = alerts_doc.get("alerts") if isinstance(alerts_doc, dict) else alerts_doc
    bars_map: dict[str, list[dict[str, Any]]] | None = None
    if args.bars:
        raw_bars = json.loads(args.bars.read_text(encoding="utf-8"))
        if isinstance(raw_bars, dict):
            bars_map = raw_bars
        elif isinstance(raw_bars, list) and alerts_list:
            bars_map = {str(alerts_list[0]["symbol"]): raw_bars}
    res = check_alerts(alerts_list or [], bars_by_symbol=bars_map, allow_network=not args.offline)
    output = args.output or args.alerts.with_name(f"{args.alerts.stem}_check.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k: v for k, v in res.items() if k != "pending"}  # 未触发项只给条数，明细在输出文件
    summary["output"] = str(output)
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
