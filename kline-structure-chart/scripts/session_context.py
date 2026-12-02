"""从调用方提供的已确认账户记录和已完成分钟线生成可核验的回复行。"""
from __future__ import annotations

import operator
from datetime import datetime
from decimal import Decimal
from typing import Any


_COMPARISONS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("时点必须包含时区偏移")
    return parsed


def _amount(value: Any) -> Decimal:
    amount = Decimal(str(value))
    if not amount.is_finite():
        raise ValueError("账户与分钟线数值必须有限")
    return amount


def _quantity(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("股数必须是非负整数")
    return value


def _money(value: Any, unit: str) -> str:
    if value is None:
        return "未知"
    return f" {format(_amount(value).normalize(), 'f')} {unit}"


def _condition_met(condition: dict[str, Any], bar: dict[str, Any] | None) -> bool | None:
    field = condition["field"]
    if field not in ("low", "high", "close"):
        raise ValueError("触发字段必须为 low、high 或 close")
    compare = _COMPARISONS[condition["op"]]
    level = _amount(condition["price"])
    min_volume = condition.get("min_volume")
    if bar is None or bar.get(field) is None or (min_volume is not None and bar.get("volume") is None):
        return None
    return compare(_amount(bar[field]), level) and (min_volume is None or _amount(bar["volume"]) >= _amount(min_volume))


def session_evidence_lines(context: dict[str, Any], symbol: str) -> list[str]:
    if context["symbol"] != symbol:
        raise ValueError("依据标的必须与 result.json 一致")
    as_of = _timestamp(context["as_of"])
    unit = {"HK": "港元", "US": "美元"}.get(symbol.rsplit(".", 1)[-1], "元")
    positions: dict[datetime, set[tuple[int, Decimal | None]]] = {}
    for record in context.get("positions", []):
        at = _timestamp(record["confirmed_at"])
        if at <= as_of:
            raw_cost = record.get("unit_cost")
            positions.setdefault(at, set()).add((_quantity(record["shares"]), _amount(raw_cost) if raw_cost is not None else None))

    lines: list[str] = []
    if positions:
        at = max(positions)
        if len(positions[at]) != 1:
            raise ValueError(f"{at.isoformat()} 的持仓记录存在冲突")
        (shares, cost), = positions[at]
        lines.append(f"- 已确认持仓（{at.isoformat()}）{shares} 股，单位成本{_money(cost, unit)}。")
    if fill := context.get("fill"):
        at = _timestamp(fill["confirmed_at"])
        if at <= as_of:
            if fill["side"] not in ("买入", "卖出") or not _quantity(fill["shares"]):
                raise ValueError("成交方向或股数无效")
            lines.append(
                f"- 已确认成交（{at.isoformat()}）{fill['side']} {fill['shares']} 股，"
                f"成交价{_money(fill.get('price'), unit)}，净现金{_money(fill.get('net_cash'), unit)}，"
                f"已实现盈亏{_money(fill.get('realized_pnl'), unit)}。"
            )

    bars = {}
    for bar in context.get("bars", []):
        at = _timestamp(bar["ends_at"])
        if at <= as_of and bar.get("complete") is True:
            if at in bars:
                raise ValueError(f"分钟线结束时刻 {at.isoformat()} 重复")
            bars[at] = bar
    seen_ids = set()
    for rule in context.get("rules", []):
        published = _timestamp(rule["published_at"])
        if published > as_of:
            continue
        rule_id = rule["id"]
        if not isinstance(rule_id, str) or not rule_id or any(c.isspace() for c in rule_id) or rule_id in seen_ids:
            raise ValueError("盘中规则必须有不重复的版本 ID")
        seen_ids.add(rule_id)
        trigger = rule["trigger"]
        trigger_end = _timestamp(trigger["ends_at"])
        if trigger_end <= published:
            raise ValueError("触发 K 线必须在规则发布后结束")
        matched = _condition_met(trigger, bars.get(trigger_end))
        status = "等待触发K线" if matched is None else ("已触发" if matched else "未触发")
        if confirm := rule.get("confirm"):
            confirm_end = _timestamp(confirm["ends_at"])
            if confirm_end <= trigger_end:
                raise ValueError("确认 K 线必须在触发 K 线之后结束")
            if matched:
                confirmed = _condition_met(confirm, bars.get(confirm_end))
                status = "等待确认" if confirmed is None else ("已触发" if confirmed else "未触发")
        lines.append(f"- 盘中规则 {rule_id} {status}。")
    return lines
