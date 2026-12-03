"""把 v6 result.json（及可选回测结果）确定性地渲染为中文 Markdown 分析报告 `*_report.md`。

报告按 SKILL.md「回复契约」的顺序组织，agent 可直接据此回答用户：
- 所有数字原样取自 v6 result / backtest，不做任何再计算；价格按品种最小价位位数格式化。
- 数据质量为 UNAVAILABLE 时只输出告警，不输出任何价位与结论。
- 规则分、区间、回测统计都附带口径说明，避免被误读为胜率或方向预测。
"""
from __future__ import annotations

from typing import Any, Callable

from market_rules import price_decimals

MARKET_CN = {"CN": "A股", "HK": "港股", "US": "美股"}
ASSET_CN = {"index": "指数", "equity": "股票", "etf": "ETF"}
ADJUSTMENT_CN = {"raw": "不复权", "split": "仅拆股复权", "total_return": "前复权（含分红送转）"}
DIRECTION_CN = {"BULLISH": "看多", "BEARISH": "看空", "NEUTRAL": "中性"}
BREAK_CN = {"BULLISH_BOS": "多头结构破位", "BEARISH_BOS": "空头结构破位"}
SETTLEMENT_CN = {
    "T+1": "T+1 交易（当日买入、次日才能卖出）",
    "T+0_TRADING_T+2_CLEARING": "可当日回转交易、T+2 交收",
    "T+1_SEC_SETTLEMENT": "可当日回转交易、T+1 交收",
    "INDEX_NON_TRADABLE": "指数本身不可交易",
}
DISCLAIMER = "以上为规则化技术分析，仅供研究参考，不构成投资建议。"
RISK_LEAD_CN = "多个市场的长周期回放显示，做多计划的盈亏大体跟随持有期大盘涨跌；单只股票可能不同，带回测运行时见第 7 节的大盘贡献拆解。计划的作用是把亏损限定在预算内，不代表方向判断。"
STRUCTURE_LEAD_CN = "以下只描述价格结构和条件路径，不预示涨跌方向。"


def _cell(text: Any) -> str:
    """表格单元格转义：竖线会破坏 Markdown 表格。"""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _pct(value: Any, digits: int = 1) -> str:
    return "—" if value is None else f"{float(value) * 100:.{digits}f}%"


def _num(value: Any, digits: int = 2) -> str:
    return "—" if value is None else f"{float(value):.{digits}f}"


def _market_layer_lines(ctx: dict[str, Any], bench_decimals: int, subject: str = "个股") -> list[str]:
    """第 2 节的大盘结构、周期阶段、个股与大盘三段；数字全部取自 result.json 的 market_context。"""

    def bp(value: Any) -> str:
        return "—" if value is None else f"{float(value):.{bench_decimals}f}"

    lines: list[str] = []
    s, cyc, ali = ctx.get("structure"), ctx.get("cycle"), ctx.get("alignment")
    if s:
        ch = s["channel"]
        lines += ["### 大盘结构", "", f"- 大盘日线通道：{_cell(ch.get('status_text') or ch.get('status'))}（指数收盘 {bp(s['last_close'])}）。"]
        primary = next((w for w in s.get("wave_counts") or [] if w.get("role") == "主计数"), None)
        if primary:
            lines.append(
                f"- 大盘主计数：{primary['label']}，{primary['c_progress']['phase']}；"
                f"否定条件：大盘{primary['count_invalidation']['text']}。"
            )
        sup = [bp(x["price"]) for x in (s["key_levels"].get("supports") or [])[:2]]
        res = [bp(x["price"]) for x in (s["key_levels"].get("resistances") or [])[:2]]
        if sup or res:
            lines.append(f"- 大盘最近的支撑位 {' / '.join(sup) or '—'}，大盘最近的压力位 {' / '.join(res) or '—'}。")
        lines.append("")
    if cyc and cyc.get("phase"):
        who = "大盘" if cyc.get("basis") == "BENCHMARK" else "标的自身"
        weeks = f"{cyc['phase_weeks']}{' 周以上' if cyc['phase_weeks_capped'] else ' 周'}"
        month = {"ABOVE": "之上", "BELOW": "之下"}.get(cyc.get("monthly_vs_ma10"))
        lines += [
            "### 周期阶段",
            "",
            f"- {who}周线处于{cyc['phase_cn']}，已持续 {weeks}；{who}周线收盘 {bp(cyc['weekly_close'])}，"
            f"{who} 30 周均线 {bp(cyc['ma30w_price'])}。",
        ]
        if month:
            lines.append(f"- {who}月线在 10 月均线（{bp(cyc['ma10m_price'])}）{month}。")
        lines += ["- 阶段只在一周结束后更新，它描述位置，不预示方向。", ""]
    elif cyc and cyc.get("reason"):
        lines += ["### 周期阶段", "", f"- {cyc['reason']}。", ""]
    if ali:
        trend_cn = {"UP": "走强", "DOWN": "走弱", "FLAT": "走平", None: "样本不足"}
        lines += [f"### {subject}与大盘", ""]
        if ali.get("beta_120") is not None:
            lines.append(f"- 近 {ali['common_day_count']} 个共同交易日：对大盘的回归斜率 {ali['beta_120']:.3f}，相关系数 {ali['corr_120']:.3f}。")
        lines.append(f"- 相对强弱线：近 20 日{trend_cn[ali.get('rs_trend_20')]}，近 60 日{trend_cn[ali.get('rs_trend_60')]}。")
        for key, name in (("low_lead_lag_bars", "低点"), ("high_lead_lag_bars", "高点")):
            v = ali.get(key)
            if v is not None:
                rel = "同一根K线" if v == 0 else (f"早于大盘 {abs(v)} 根K线" if v < 0 else f"晚于大盘 {v} 根K线")
                lines.append(f"- 最近一个已确认{name}：{subject}{rel}。")
        for key in ("low_compare", "high_compare"):
            c = ali.get(key)
            if c:
                tag = "" if c["window_complete"] else "（窗口未满 5 根K线，标签未稳定）"
                lines.append(f"- {c['label_cn']}{tag}：对照的大盘拐点日为 {c['benchmark_days'][0]} 与 {c['benchmark_days'][1]}。")
        lines += ["- 以上只是对已发生走势的描述，不构成交易信号，也不改变风控结论。", ""]
    return lines


def _tested_zone_lines(tz: dict[str, Any] | None, price: Callable[[Any], str]) -> list[str]:
    """第 5 节"多次测试价区"小节：主级别在前，再列平台、头肩与"与上一交易日相比"的变化。数字全部取自 tested_zones。"""
    if not tz:
        return []
    lines = ["**多次测试价区**（触点数只是计数，不代表支撑或压力更强）", ""]
    first_day = {z["zone_id"]: z["touches"][0]["day"] for s in tz["scales"] for z in s["zones"] if "touches" in z}
    names = {z["zone_id"]: z["name_cn"].split("（")[0] for s in tz["scales"] for z in s["zones"] if "name_cn" in z}
    for sc in tz["scales"]:
        label = f"{sc['scale_cn']}（ZigZag {sc['zigzag_threshold_pct']:.2f}%）"
        if sc["skipped_reason"]:
            lines.append(f"- {sc['scale_cn']}：{sc['skipped_reason']}。")
            continue
        if not sc["zones"]:
            lines.append(f"- {label}：近 120 日没有满足条件的价区。")
        for z in sc["zones"]:
            if "same_as_zone_id" in z:
                ref = z["same_as_zone_id"]
                lines.append(f"- {label}：与主级别{names[ref]}（首触点 {first_day[ref]}）相同。")
                continue
            text = z.get("summary_cn") or (
                f"{z['name_cn']}（{z['state_cn']}）：价区 {price(z['zone_low_price'])}~{price(z['zone_high_price'])}，"
                f"失效价 {price(z['break_price'])}。"
            )
            lines.append(f"- {label}：{text}")
            if z.get("intraday_note"):
                lines.append(f"  - {z['intraday_note']}")
        if sc["platform"]:
            lines.append(f"- {label}：{sc['platform']['summary_cn']}")
        for hs in sc["head_shoulders"]:
            lines.append(f"- {label}：{hs['summary_cn']}")
    if tz["prev_bar_day"]:
        scale_cn = {s["scale"]: s["scale_cn"] for s in tz["scales"]}
        if tz["changes"]:
            lines.append(f"- 与上一交易日（{tz['prev_bar_day']}）相比：")
            lines += [f"  - {scale_cn[c['scale']]}：{c['detail_cn']}" for c in tz["changes"]]
        else:
            lines.append("- 与上一交易日相比无变化。")
    return lines + [""]


def _decimals(result: dict[str, Any]) -> int:
    meta = result["meta"]
    last_close = float((result.get("structure") or {}).get("last_close") or 0.0)
    return price_decimals(last_close, meta["market"], meta["asset_type"], meta["as_of"])


def price_formatter(result: dict[str, Any]) -> Callable[[Any], str]:
    """报告、精简回复与查询工具共用的价格格式化：按品种最小价位位数输出，因而都在 quotable_prices 白名单内。"""
    decimals = _decimals(result)

    def price(value: Any) -> str:
        return "—" if value is None else f"{float(value):.{decimals}f}"

    return price


def top_prefixes(result: dict[str, Any]) -> tuple[str, str]:
    """(PARTIAL 前缀, 风控否决前缀)；与第 1 节直出摘要同文，不适用时为空字符串。"""
    quality = result["quality"]
    verdict = result.get("verdict") or {}
    partial_prefix = (
        f"【数据说明（PARTIAL）：{'；'.join(quality.get('warnings') or ['缺少大盘基准或来源待核验'])}】"
        if quality.get("status") == "PARTIAL"
        else ""
    )
    veto_prefix = (
        f"【风控否决：{'；'.join(verdict.get('veto_reasons') or [])}，以下点位仅用于观察，不构成做多建议】"
        if verdict.get("risk_veto")
        else ""
    )
    return partial_prefix, veto_prefix


def bench_dates(ctx: dict[str, Any]) -> tuple[str, str, str]:
    """(基准截止日句, 相对强弱截止日句, 基准待复核标注)。"""
    bench_date = f"基准截至 {ctx['benchmark_as_of']}。" if ctx.get("benchmark_as_of") else ""
    rs_date = f"相对强弱截至 {ctx['relative_strength_as_of']}。" if ctx.get("relative_strength_as_of") else ""
    bench_scope = "（历史参考，待同日复核）" if ctx.get("benchmark_lag_sessions") else ""
    return bench_date, rs_date, bench_scope


def plan_zone_label(result: dict[str, Any]) -> str:
    return "观察区（风控已否决）" if (result.get("verdict") or {}).get("risk_veto") else "入场区"


def disclaimer_lines() -> list[str]:
    return ["---", f"*{DISCLAIMER}*", ""]


def header_lines(result: dict[str, Any]) -> list[str]:
    meta = result["meta"]
    quality = result["quality"]
    market = meta["market"]
    asset_type = meta["asset_type"]
    lines: list[str] = [
        f"# {meta['name']}（{meta['symbol']}）K 线结构分析报告",
        "",
        (
            f"> 数据截至 **{meta['as_of']}**（{MARKET_CN.get(market, market)} · {ASSET_CN.get(asset_type, asset_type)}）"
            f"｜数据源 `{meta['data_source']}`｜复权 {ADJUSTMENT_CN.get(meta.get('adjustment'), meta.get('adjustment'))}"
            f"｜数据质量 **{quality['status']}**"
        ),
        "",
    ]
    if quality.get("warnings"):
        lines += ["**数据告警**", ""] + [f"- {w}" for w in quality["warnings"]] + [""]
    return lines


def unavailable_lines() -> list[str]:
    return [
        "> **数据不可用：本报告不提供任何价位、区间与结论。** 请换用真实行情数据源后重新运行。",
        "",
        *disclaimer_lines(),
    ]


def veto_lines(result: dict[str, Any]) -> list[str]:
    verdict = result.get("verdict") or {}
    if not verdict.get("risk_veto"):
        return []
    return (
        ["> **风控否决**：以下条件触发否决，本报告不构成任何做多建议。", ">"]
        + [f"> - {r}" for r in verdict.get("veto_reasons", [])]
        + [""]
    )


def notes_lines(result: dict[str, Any]) -> list[str]:
    notes = result["quality"].get("notes")
    return ["**数据备注**", ""] + [f"- {n}" for n in notes] + [""] if notes else []


def summary_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    quality = result["quality"]
    verdict = result.get("verdict") or {}
    bench = result.get("market_context") or {}
    plan = ((result.get("plan") or {}).get("long")) or {}
    vr = result.get("volatility_range") or {}
    last_close = float((result.get("structure") or {}).get("last_close") or 0.0)
    partial_prefix, veto_prefix = top_prefixes(result)
    zone_label = plan_zone_label(result)
    mr_adj = (verdict.get("rule_detail") or {}).get("regime_adjustment") or {}
    mr_note = f"{mr_adj['note_cn']}。" if mr_adj.get("applied") else ""
    bench_date, rs_date, bench_scope = bench_dates(bench)
    flash_digest = (
        f"{partial_prefix}{veto_prefix}数据截至 {meta['as_of']}（数据源 {meta['data_source']}，{ADJUSTMENT_CN.get(meta.get('adjustment'), meta.get('adjustment'))}，质量 {quality['status']}）。"
        f"{bench_date}{rs_date}"
        f"基准 {bench['index_name']}（{bench['index_symbol']}）{bench_scope}处于{bench['regime_label_cn']}（状态分 {bench['regime_score']:.1f}/100）。"
        f"最新收盘 {price(last_close)}，"
        f"未来 {vr['horizon_bars']} 日 80% 正常波动范围为 {price(vr['q10'][-1])} ~ {price(vr['q90'][-1])}（中枢 q50 = {price(vr['q50'][-1])}，只描述波动幅度，不含方向预测）；"
        f"三重屏障计划{zone_label} {price(plan['entry_zone'][0])} ~ {price(plan['entry_zone'][1])}、止损 {price(plan['stop_loss_barrier'])}、"
        f"TP1 {price(plan['take_profit_1'])}（扣费后净盈亏比 {plan['risk_reward_ratio']:.2f}）。"
        f"本标的规则分 {verdict['rule_score']:.1f}/100（{verdict['rating_cn']}，确定性规则加权分，不是胜率或上涨概率），{mr_note}"
        f"当前评级为「{verdict['action_cn']}」（{verdict['setup_label_cn']}）。"
    )
    return [
        "## 1. 结论速览",
        "",
        f"- 直出摘要（供 Agent / Flash 模型首段原样引用）：{flash_digest}",
        f"- 最新收盘：{price(last_close)}；计划类型：{verdict['setup_label_cn']}。",
        f"- 结论：{verdict['headline_cn']}",
        f"- 规则分：**{verdict['rule_score']:.1f} / 100**（{verdict['rating_cn']}）。这是确定性规则加权分，不是胜率，也不是上涨概率。",
        "",
    ]


def market_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    asset_type = meta["asset_type"]
    bench = result.get("market_context") or {}
    bench_date, rs_date, bench_scope = bench_dates(bench)
    lines: list[str] = []
    lines += ["## 2. 大盘环境（先大盘、后个股）", ""]
    if bench.get("benchmark_missing"):
        lines += [
            "- **缺少大盘基准行情**：无法评估大盘状态与相对强弱，风控已据此否决做多确认。",
            f"- 以下仅为标的自身状态，不代表大盘：{bench['regime_label_cn']}，状态分 {bench['regime_score']:.1f} / 100。",
            "",
        ]
    elif bench["index_symbol"].upper() == meta["symbol"].upper():
        lines += [
            f"- 标的本身即市场基准：{bench['regime_label_cn']}，状态分 {bench['regime_score']:.1f} / 100；不计算相对强弱。",
            "",
        ]
    else:
        rs = float(bench["relative_strength_vs_index"])
        rs_text = "跑赢基准" if rs > 1 else ("跑输基准" if rs < 1 else "与基准持平")
        if bench_date:
            lines += [f"- {bench_date}{rs_date}{bench_scope}", ""]
        lines += [
            "| 基准 | 市场状态 | 状态分 | 近 20 日相对强弱 |",
            "| --- | --- | --- | --- |",
            f"| {_cell(bench['index_name'])}（{bench['index_symbol']}） | {bench['regime_label_cn']} "
            f"| {bench['regime_score']:.1f} / 100 | {rs:.4f}（{rs_text}） |",
            "",
            "- 状态分低于 35 时风控会自动否决做多。",
            "",
        ]
        if bench.get("bench_ret1") is not None and bench.get("bench_ret5") is not None:
            lines += [f"- 基准收盘近 1 日 {bench['bench_ret1']:+.2%}，近 5 日 {bench['bench_ret5']:+.2%}。", ""]
    bench_dec = int(((result.get("quotable_prices") or {}).get("benchmark") or {}).get("price_decimals") or _decimals(result))
    lines += _market_layer_lines(bench, bench_dec, "个股" if asset_type == "equity" else "标的")
    return lines


def range_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    vr = result.get("volatility_range") or {}
    lines: list[str] = []
    audit = vr["calibration_audit"]
    horizon = int(vr["horizon_bars"])
    steps = sorted({h for h in (1, 5, 10, horizon) if 1 <= h <= horizon})
    lines += [
        f"## 3. 未来 {horizon} 个交易日正常波动范围（只描述波动幅度，不含方向判断）",
        "",
        "| 日期 | 第几日 | 80% 下沿 q10 | 50% 下沿 q25 | 中枢 q50 | 50% 上沿 q75 | 80% 上沿 q90 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for h in steps:
        i = h - 1
        lines += [
            f"| {vr['horizon_dates'][i]} | {h} | {price(vr['q10'][i])} | {price(vr['q25'][i])} | {price(vr['q50'][i])} "
            f"| {price(vr['q75'][i])} | {price(vr['q90'][i])} |"
        ]
    promoted = "已达标" if vr["promotion_status"] == "PROMOTED" else "校准观察期"
    lines += [
        "",
        "- 中枢 q50 就是最新收盘价（不加任何漂移），区间宽度来自历史波动的分期限校准。",
        (
            f"- 历史样本外实测覆盖率：50% 区间 {_pct(audit['nominal_50pct_empirical_coverage'])}，"
            f"80% 区间 {_pct(audit['nominal_80pct_empirical_coverage'])}（评估样本 {audit['evaluation_samples']} 个，"
            f"相邻样本结果期重叠，约等于 {audit['effective_independent_samples']} 个独立样本；状态：{promoted}）。"
        ),
        (
            f"- 「已达标」要求约 {audit['min_effective_independent_samples']} 个以上独立样本，且两档覆盖率与名义值相差都不超过 10 个百分点；"
            "否则为「校准观察期」，覆盖率仅供参考。"
        ),
    ]
    if audit.get("uncalibrated_overlays"):
        lines += [f"- 未经历史校准的放大项：{'；'.join(audit['uncalibrated_overlays'])}。"]
    cal = vr.get("calendar_coverage") or {}
    if cal and not cal.get("covered", True):
        lines += [f"- {len(cal['estimated_dates'])} 个未来日期超出休市表覆盖范围（至 {cal['coverage_end']}），按工作日估算。"]
    lines += ["- 这是逐日的边际区间，不代表整条价格路径的联合概率。", ""]
    return lines


def ratchet_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    plan = ((result.get("plan") or {}).get("long")) or {}
    rules = plan["market_microstructure"]
    ratchet = plan.get("breakeven_ratchet") or {}
    if not (ratchet.get("enabled") and ratchet.get("rule_cn")):
        return []
    t1_note = "，A 股受 T+1 约束自入场次日起生效" if rules["settlement"] == "T+1" else "，支持 T+0 当日止损"
    return [
        f"- 止损与移动保本：硬止损屏障 {price(plan['stop_loss_barrier'])}（盘中最低价触及离场{t1_note}）；"
        f"{ratchet['rule_cn']}。"
    ]


def sizing_lines(result: dict[str, Any]) -> list[str]:
    meta = result["meta"]
    sizing = (((result.get("plan") or {}).get("long")) or {})["position_sizing"]
    if sizing.get("recommended_shares") == 0:
        return [
            f"- 仓位：单笔风险 {sizing['max_risk_pct']:.2f}% 时，"
            f"风险预算 {sizing['risk_budget_amount']:,.2f} 按止损距离折算不足最小申报 {sizing['min_order_shares']} 股，"
            "**该计划在此账户与风险比例下没有可执行的股数**。"
        ]
    if sizing.get("recommended_shares") is not None:
        return [
            f"- 仓位：单笔风险 {sizing['max_risk_pct']:.2f}% 时，"
            f"按入场区上沿到止损的距离（含交易成本）计算为 **{sizing['recommended_shares']} 股**"
            f"（约 {sizing['estimated_notional']:,.2f} {meta['currency']}，触及止损约亏 {sizing['max_loss_at_stop']:,.2f} {meta['currency']}）；"
            f"{sizing['gap_risk_note']}。"
        ]
    if sizing.get("reason"):
        return [f"- 仓位：{sizing['reason']}"]
    return []


def rating_note_lines(result: dict[str, Any]) -> list[str]:
    verdict = result.get("verdict") or {}
    if verdict.get("risk_veto"):
        return ["- 风控已否决：以上点位只用于观察与复核，不构成做多建议。"]
    if verdict.get("action") not in ("LONG_CONFIRMED", "WATCH_LONG_SETUP"):
        return ["- 非做多评级提示：当前未触发做多确认，以下点位仅作结构观察与条件触发参考，当前不构成买入建议。"]
    return []


def anti_quant_lines(result: dict[str, Any]) -> list[str]:
    traps = ((result.get("verdict") or {}).get("anti_quant_traps")) or {}
    return [f"- 反量化收割风险提示：{w}。" for w in traps.get("warnings_cn") or []]


def risk_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    asset_type = meta["asset_type"]
    verdict = result.get("verdict") or {}
    plan_all = result.get("plan") or {}
    plan = plan_all.get("long") or {}
    rules = plan["market_microstructure"]
    zone_label = plan_zone_label(result)
    lines: list[str] = []
    lines += [
        "## 4. 风控计划（三重屏障）",
        "",
        RISK_LEAD_CN,
        "",
        f"| 计划类型 | {zone_label} | 止损 | TP1 | TP2 | 时间屏障 | 扣费后盈亏比 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        f"| {verdict['setup_label_cn']} | {price(plan['entry_zone'][0])} ~ {price(plan['entry_zone'][1])} "
        f"| {price(plan['stop_loss_barrier'])} | {price(plan['take_profit_1'])} | {price(plan['take_profit_2'])} "
        f"| {plan['time_barrier_bars']} 根 K 线 | {plan['risk_reward_ratio']:.2f} |",
        "",
    ]
    next_limits = plan_all.get("next_session_limits")
    if next_limits:
        lines.append(
            f"- {next_limits['day']} 可达价域参考为 {price(next_limits['lower_price'])} ~ {price(next_limits['upper_price'])}。"
            "交易所另有除权参考价或制度调整时，以当日公布值为准。"
        )
    if asset_type != "index":
        lines.append("- 新仓回测按次日开盘成交。开盘超出计划区间或开在适用的涨停价时，按未成交处理。")
    limit = rules.get("daily_price_limit_pct")
    rule_bits = [
        SETTLEMENT_CN.get(rules["settlement"], f"交收 {rules['settlement']}"),
        f"涨跌幅限制 {'无' if limit is None else f'±{limit * 100:.0f}%'}",
        f"每手 {rules['lot_size']} 股（最小申报 {rules.get('min_order_shares', rules['lot_size'])} 股，步长 {rules.get('lot_step', rules['lot_size'])} 股）",
        f"印花税 买 {rules.get('stamp_duty_buy_bps', 0.0):g} / 卖 {rules['stamp_duty_sell_bps']:g} bps",
    ]
    lines += [f"- 交易制度：{'；'.join(rule_bits)}。"]
    lines += ratchet_lines(result, price)
    if rules.get("lot_size_source") == "ASSUMED_DEFAULT":
        lines += ["- 港股每手股数为假设值（100 股），下单前请向券商核对。"]
    if rules.get("settlement_note"):
        lines += [f"- 注意：{rules['settlement_note']}。"]
    if rules.get("day_trading_rule"):
        lines += [f"- 日内交易：{rules['day_trading_rule']}。"]
    lines += sizing_lines(result)
    lines += rating_note_lines(result)
    lines += anti_quant_lines(result)
    defense = plan_all.get("holder_defense") or {}
    if defense.get("available"):
        lines += ["", "**持仓防守计划**（已持有该标的时参考）", ""] + [f"- {r}" for r in defense["rules"]]
        lines += [f"- 下方参考位：{price(defense['downside_reference']['price'])}（{_cell(defense['downside_reference']['source'])}）。"]
        if defense.get("note"):
            lines += [f"- {defense['note']}。"]
    short = plan_all.get("short") or {}
    if short.get("available"):
        lines += [
            "",
            "**破位做空计划**（需融券，仅港股/美股）",
            "",
            "| 触发 | 入场区 | 止损 | TP1 | TP2 | 时间屏障 | 扣费后盈亏比（未计融券费） |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            f"| {_cell(short['trigger'])} | {price(short['entry_zone'][0])} ~ {price(short['entry_zone'][1])} "
            f"| {price(short['stop_loss_barrier'])} | {price(short['take_profit_1'])} | {price(short['take_profit_2'])} "
            f"| {short['time_barrier_bars']} 根 K 线 | {short['risk_reward_ratio']:.2f} |",
            "",
            f"- 失效：{short['invalidation']}。",
            f"- 交易限制：{short['constraints']}。",
        ]
        lines += [f"- 注意：{w}。" for w in short.get("warnings") or []]
    elif short.get("reason") and asset_type != "index":
        lines += ["", f"- 做空：{short['reason']}。"]
    lines += [""]
    return lines


def paths_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    sc = result.get("scenarios") or {}
    lines: list[str] = []
    wedge = st["channel"]
    sp = sc["paths"]
    lines += [
        "## 5. 结构与条件推演（触发 → 目标 → 失效）",
        "",
        STRUCTURE_LEAD_CN,
        "",
        f"- 当前结构（近 120 日）：{wedge['pattern']}，{wedge['status_text']}。",
        "",
        "| 路径 | 触发条件 | 目标位（来源） | 失效条件 |",
        "| --- | --- | --- | --- |",
        f"| 上攻 | {_cell(sp['bull']['trigger'])} | {price(sp['bull']['target_price'])}（{_cell(sp['bull']['target_source'])}） "
        f"| {_cell(sp['bull']['invalidation'])} |",
        f"| 震荡 | {_cell(sp['neutral']['condition'])} | 区间 {price(sp['neutral']['range'][0])} ~ {price(sp['neutral']['range'][1])} | — |",
        f"| 下探 | {_cell(sp['bear']['trigger'])} | {price(sp['bear']['target_price'])}（{_cell(sp['bear']['target_source'])}） "
        f"| {_cell(sp['bear']['invalidation'])} |",
        "",
    ]
    return lines


def scenario_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    sc = result.get("scenarios") or {}
    lines: list[str] = []
    multi_scenarios = sc.get("active") or []
    if multi_scenarios:
        lines += [
            "**多情景推演**",
            "",
            "| 情景 | 状态 | 触发条件 | 目标位（来源） | 失效条件 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for item in multi_scenarios:
            lines += [
                f"| {_cell(item['name'])} | {_cell(item.get('status_cn', item.get('status')))} "
                f"| {_cell(item['trigger'])} | {price(item['target_price'])}（{_cell(item['target_source'])}） "
                f"| {_cell(item['invalidation'])} |"
            ]
        lines += [""]
    imp = sc.get("impulse_wave")
    if imp:
        lines += [f"- 推动浪识别：{imp['label']}（{imp['invalidation_text']}；1.618×浪1 测算位 {price(imp['wave3_1618_target'])}）。"]
    contested = sc.get("contested_levels") or []
    if contested:
        items = "；".join(f"{price(c['price'])}（{'/'.join(c['sources'])}）" for c in contested)
        lines += [
            f"- 现价 {sc['min_trigger_distance_atr']} 个 ATR 以内正在争夺的价位：{items}。这些价位只描述结构争夺。"
            "已有仓位的减仓与止损条件见第 4 节持仓防守计划。"
        ]
    return lines


def wave_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    lines: list[str] = []
    counts = [wc for wc in (st.get("wave_counts") or []) if wc.get("role") == "主计数"] or (st.get("wave_counts") or [])[:1]
    if counts:
        lines += ["", "| 浪型计数 | A 浪 | B 浪终点 | C 浪进度 | 1.0 倍测算位 | 否定条件 |", "| --- | --- | --- | --- | --- | --- |"]
        for wc in counts:
            lvl_1 = next((lv for lv in wc["levels"] if lv["ratio"] == 1.0), None)
            lines += [
                f"| {wc['role']}：{wc['label']} | {wc['a_start']['day']} {price(wc['a_start']['price'])} → "
                f"{wc['a_end']['day']} {price(wc['a_end']['price'])}（{wc['a_range_atr']:.1f} 个 ATR） "
                f"| {wc['b_end']['day']} {price(wc['b_end']['price'])} | {_cell(wc['c_progress']['phase'])} "
                f"| {price(lvl_1['price']) if lvl_1 else '—'}（{lvl_1['state'] if lvl_1 else '—'}） | {_cell(wc['count_invalidation']['text'])} |"
            ]
    lines += [""]
    return lines


def level_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    lines: list[str] = []
    ladder = st.get("key_levels") or {}
    res = [f"{price(x['price'])}（{'/'.join(x['sources'])}）" for x in (ladder.get("resistances") or [])[:3]]
    sup = [f"{price(x['price'])}（{'/'.join(x['sources'])}）" for x in (ladder.get("supports") or [])[:3]]
    lines += [
        f"- 上方压力（由近到远）：{'；'.join(res) if res else '无'}",
        f"- 下方支撑（由近到远）：{'；'.join(sup) if sup else '无'}",
        "",
    ]
    return lines


def structure_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    return (
        paths_lines(result, price)
        + scenario_lines(result, price)
        + wave_lines(result, price)
        + level_lines(result, price)
        + _tested_zone_lines(st.get("tested_zones"), price)
    )


def evidence_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    st = result.get("structure") or {}
    verdict = result.get("verdict") or {}
    lines: list[str] = []
    lines += ["## 6. 形态与信号证据（公式可复核）", ""]
    struct_bars = int((meta.get("request") or {}).get("structure_bars") or 120)
    patterns = [
        p
        for p in (st.get("patterns") or [])
        if not p.get("invalidated")
        and not (p.get("category") == "candlestick" and isinstance(p.get("bar_idx"), int) and int(p["bar_idx"]) < struct_bars - 3)
    ]
    formula_lines: list[str] = []
    for p in patterns[:6]:
        lines += [
            f"- {p['name_cn']}（{DIRECTION_CN.get(p['direction'], p['direction'])}，{p.get('confirmed_at') or p.get('observed_at')}）"
        ]
        formula_lines.append(f"- {p['name_cn']}：`{p['formula_verified']}`")
    if st.get("tested_zones") and any(p.get("category") != "candlestick" and ("双底" in p["name_cn"] or "双顶" in p["name_cn"]) for p in patterns[:6]):
        lines += ["- 波段双底 / 双顶只比较最近两个已确认低点（高点）；同一区域的全部触点见第 5 节多次测试价区。"]
    for s in verdict.get("strategy_signals") or []:
        if s.get("direction") != "NEUTRAL":
            lines += [f"- 策略 {s['name_cn']} → {s['state']}"]
            formula_lines.append(f"- 策略 {s['name_cn']}：`{s['formula_verified']}`")
    breaks = (st.get("smc") or {}).get("structure_breaks") or []
    if breaks:
        last_break = breaks[-1]
        b_label = BREAK_CN.get(str(last_break.get("type")), str(last_break.get("type")))
        lines += [f"- 最近一次结构破位：{b_label}（{last_break['day']}，破位价 {price(last_break['broken_level'])}）"]
    if formula_lines:
        lines += [
            "",
            "<details>",
            "<summary>展开底层量化公式验证明细</summary>",
            "",
            *formula_lines,
            "",
            "</details>",
        ]
    if not patterns and not breaks and not any(s.get("direction") != "NEUTRAL" for s in verdict.get("strategy_signals") or []):
        lines += ["- 当前窗口未触发蜡烛形态、背离或策略信号。"]
    lines += [""]
    return lines


def backtest_lines(backtest: dict[str, Any] | None) -> list[str]:
    lines: list[str] = []
    if backtest:
        bt = backtest.get("backtest") or {}
        audit_bt = backtest.get("causal_replay_audit") or {}
        window = bt.get("decision_window") or {}
        lines += [
            "## 7. 历史计划回放回测",
            "",
            f"- 回放区间 {window.get('start_day')} ~ {window.get('end_day')}，共 {window.get('decisions')} 个决策日；"
            f"规则：{bt.get('entry_rule')}。",
            "",
            "| 口径 | 成交笔数 | 胜率（95% 区间） | 累计收益 | 最大回撤 | 盈亏比 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for label, key in (("全部做多信号", "all_long_signals"), ("确认做多", "long_confirmed"), ("观察做多", "watch_long_setup")):
            row = bt.get(key) or {}
            if not row.get("trades"):
                lines += [f"| {label} | 0 | — | — | — | — |"]
                continue
            ci = row.get("win_rate_95ci_pct")
            ci_text = f"{row['win_rate_pct']:.1f}%" + (f"（{ci[0]:.1f}% ~ {ci[1]:.1f}%）" if ci else "")
            lines += [
                f"| {label} | {row['trades']} | {ci_text} | {row['cumulative_return_pct']:.2f}% "
                f"| {row['max_drawdown_pct']:.2f}% | {row['profit_factor']:.2f} |"
            ]
        lines += [
            "",
            "- 口径说明：「确认做多」与「观察做多」各自按独立持仓锁统计；「全部做多信号」按单一合并组合持仓锁统计（持仓期间不重复开仓），因此笔数不等于两分项直接相加。",
            f"- 同期买入持有收益：{bt.get('buy_and_hold_return_pct', 0):.2f}%。",
        ]
        ma = bt.get("market_attribution")
        if ma and ma.get("available"):
            ci = ma.get("mean_excess_95ci_pct")
            ci_text = f"（95% 区间 {ci[0]:.2f}% ~ {ci[1]:.2f}%）" if ci else ""

            def _grp(g: dict[str, Any]) -> str:
                mean = g.get("mean_net_return_pct")
                return f"{g['trades']} 笔" + ("" if mean is None else f"、单笔平均净收益 {mean:.3f}%")

            lines += [
                f"- 大盘贡献拆解（全部做多信号 {ma['trades']} 笔，基准 {ma['benchmark_symbol']}）：单笔平均净收益 {ma['mean_net_return_pct']:.3f}%，"
                f"同期基准平均收益 {ma['mean_benchmark_hold_return_pct']:.3f}%，相对基准的超额 {ma['mean_excess_vs_benchmark_pct']:.3f}%{ci_text}；"
                f"持有期大盘上涨的 {_grp(ma['benchmark_up'])}，大盘不涨的 {_grp(ma['benchmark_down_or_flat'])}。"
                "这是相对同期基准，不是相对随机选股；持有期大盘涨跌是事后变量，只用于拆解，不能用来择时。"
            ]
        elif ma:
            lines += [f"- 大盘贡献拆解：未计算（{ma.get('reason_cn')}）。"]
        if bt.get("sample_size_warning"):
            lines += [f"- 样本提示：{bt['sample_size_warning']}。"]
        ic = bt.get("rule_score_ic") or {}
        if ic:
            ic_text = "—" if ic.get("spearman") is None else f"{ic['spearman']:.3f}"
            lines += [
                f"- 规则分与未来 {ic['forward_horizon_bars']} 日收益的秩相关 IC = {ic_text}"
                f"（{ic['decisions']} 个决策日，约 {ic['effective_independent_samples']} 个独立样本）：{ic['verdict']}。"
            ]
        # action_forward_returns / rule_score_buckets 含「上涨占比」频率数字，属于维护者诊断字段，不进入面向用户的报告
        veto_counts = bt.get("veto_reason_counts") or {}
        if veto_counts:
            veto_cn = {
                "BENCHMARK_MISSING": "缺少大盘基准",
                "BENCHMARK_STALE": "基准待同日确认",
                "BENCHMARK_WEAK": "大盘偏弱",
                "EXTREME_REGIME_OR_TAIL_RISK": "市场状态极弱或尾部风险过高",
                "INSUFFICIENT_EDGE_SCORE": "多周期规则分偏低",
                "RR_INSUFFICIENT": "盈亏比不足",
                "BELOW_LOWER_RAIL": "收盘在下轨下方",
                "BREAKOUT_LOW_VOLUME": "突破缺量",
                "DELISTING_RISK": "退市整理期或已终止上市",
                "STALE_OR_DELISTED": "行情长期断更（疑似退市或长期停牌）",
            }
            lines += ["- 风控否决原因统计：" + "；".join(f"{veto_cn.get(k, k)} {v} 次" for k, v in veto_counts.items()) + "。"]
        if audit_bt:
            lines += [
                f"- 无前视审计：{'通过' if audit_bt.get('passed') else '未通过'}"
                f"（检查 {audit_bt.get('checked_cutoffs')} 个截面，差异 {audit_bt.get('mismatches_count')} 处）。"
            ]
        lines += [""]
    return lines


def files_lines(result: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    paths = result.get("files") or {}
    file_labels = (
        ("report_md", "本报告"),
        ("result_json", "完整计算结果 JSON"),
        ("chart_data_json", "渲染数据 JSON（非稳定接口）"),
        ("dashboard_html", "离线交互看板 HTML"),
        ("preview_png", "结构推演图 PNG"),
        ("backtest_json", "回测明细 JSON"),
    )
    listed = [(label, paths[key]) for key, label in file_labels if paths.get(key)]
    if listed:
        sec_hdr = "## 8. 产物文件"
        lines += [sec_hdr, ""] + [f"- {label}：`{path}`" for label, path in listed] + [""]
    return lines


def render_report_markdown(
    result: dict[str, Any],
    backtest: dict[str, Any] | None = None,
) -> str:
    lines = header_lines(result)
    if result["quality"]["status"] == "UNAVAILABLE":
        return "\n".join(lines + unavailable_lines())
    price = price_formatter(result)
    lines += veto_lines(result) + notes_lines(result)
    lines += summary_lines(result, price)
    lines += market_lines(result, price)
    lines += range_lines(result, price)
    lines += risk_lines(result, price)
    lines += structure_lines(result, price)
    lines += evidence_lines(result, price)
    lines += backtest_lines(backtest)
    lines += files_lines(result)
    lines += disclaimer_lines()
    return "\n".join(lines)


BRIEF_TOPICS_CN = "区间逐日表、大盘结构与周期、多情景、争夺价位、浪型、多次测试价区、SMC、多周期矩阵"
LIMIT_20_NOTE_CN = "- ±20% 涨跌幅品种日内波动大：偏离 EMA20 超过 2 倍 ATR14 或 RSI14 ≥ 70 时不追高，执行以入场区与移动保本规则为准。"
WEAK_BOUNCE_NOTE_CN = "- 弱市超跌反弹：单凭超卖在左侧抄底可能遇到超卖再超卖，需等日线收阳并站上触发位后再确认。"


def _weak_market(result: dict[str, Any]) -> bool:
    """弱市：缺基准、基准状态分 < 35，或收盘与 MA20 都在 MA60 下方。"""
    ctx = result.get("market_context") or {}
    if ctx.get("benchmark_missing") or float(ctx.get("regime_score") or 0.0) < 35:
        return True
    trend = (result.get("indicators") or {}).get("trend") or {}
    sma20, sma60 = trend.get("sma20"), trend.get("sma60")
    close = float((result.get("structure") or {}).get("last_close") or 0.0)
    return sma20 is not None and sma60 is not None and close < float(sma60) and float(sma20) < float(sma60)


def render_brief_markdown(result: dict[str, Any], backtest: dict[str, Any] | None = None) -> str:
    """精简回复（规格 2026-12-02 第 4.2 节）：必备项按序输出，数字与报告同源，构造即通过 lint_response。"""
    meta, quality = result["meta"], result["quality"]
    title = f"**{meta['name']}（{meta['symbol']}）K 线结构分析 · 精简版**"
    if quality["status"] == "UNAVAILABLE":
        return "\n".join([title, "", "数据不可用，不提供任何价位、区间与结论。", "", *disclaimer_lines()])
    price = price_formatter(result)
    verdict = result.get("verdict") or {}
    ctx = result.get("market_context") or {}
    st = result.get("structure") or {}
    plan_all = result.get("plan") or {}
    plan = plan_all.get("long") or {}
    vr = result["volatility_range"]
    sc = result.get("scenarios") or {}
    lines = [title, ""]

    # 1. 置顶：否决在前（保证落在前 250 字内），PARTIAL 在后
    partial_prefix, veto_prefix = top_prefixes(result)
    for prefix in (veto_prefix, partial_prefix):
        if prefix:
            lines += [prefix, ""]

    # 2. 数据
    adj = ADJUSTMENT_CN.get(meta.get("adjustment"), meta.get("adjustment"))
    data = f"**数据**：数据截至 {meta['as_of']}（数据源 {meta['data_source']}，{adj}，质量 {quality['status']}）。"
    if ctx.get("benchmark_lag_sessions"):
        bench_date, rs_date, _ = bench_dates(ctx)
        data += f"{bench_date}{rs_date}基准待同日确认：基准分只作历史参考，暂停新增做多确认。"
    lines += [data] + [f"- {n}" for n in quality.get("notes") or []] + [""]

    # 3. 大盘
    if ctx.get("benchmark_missing"):
        market = (
            f"**大盘**：缺少大盘基准行情，无法评估大盘状态与相对强弱，风控已据此否决做多确认；"
            f"标的自身 {ctx['regime_label_cn']}，状态分 {ctx['regime_score']:.1f} / 100。"
        )
    elif ctx["index_symbol"].upper() == meta["symbol"].upper():
        market = f"**大盘**：标的本身即市场基准，{ctx['regime_label_cn']}，状态分 {ctx['regime_score']:.1f} / 100；不计算相对强弱。"
    else:
        rs = float(ctx["relative_strength_vs_index"])
        rs_text = "跑赢基准" if rs > 1 else ("跑输基准" if rs < 1 else "与基准持平")
        market = (
            f"**大盘**：基准 {ctx['index_name']}（{ctx['index_symbol']}）处于{ctx['regime_label_cn']}，"
            f"状态分 {ctx['regime_score']:.1f} / 100（低于 35 时风控否决做多）；近 20 日相对强弱 {rs:.4f}（{rs_text}）。"
        )
    lines += [market, ""]

    # 4. 正常波动范围
    audit = vr["calibration_audit"]
    promoted = "已达标" if vr["promotion_status"] == "PROMOTED" else "校准观察期"
    lines += [
        f"**正常波动范围**：未来 {vr['horizon_bars']} 日 80% 区间 {price(vr['q10'][-1])} ~ {price(vr['q90'][-1])}，"
        f"中枢 q50 = {price(vr['q50'][-1])}（就是最新收盘价，只描述波动幅度，不含方向预测）；"
        f"历史样本外实测覆盖率 50% 区间 {_pct(audit['nominal_50pct_empirical_coverage'])}、"
        f"80% 区间 {_pct(audit['nominal_80pct_empirical_coverage'])}，约 {audit['effective_independent_samples']} 个独立样本，状态：{promoted}。",
        "",
    ]

    # 5. 风控
    rules = plan["market_microstructure"]
    lines += [
        f"**风控**：{RISK_LEAD_CN}",
        f"- {plan_zone_label(result)} {price(plan['entry_zone'][0])} ~ {price(plan['entry_zone'][1])}，"
        f"止损 {price(plan['stop_loss_barrier'])}，TP1 {price(plan['take_profit_1'])}，TP2 {price(plan['take_profit_2'])}，"
        f"时间屏障 {plan['time_barrier_bars']} 根 K 线，扣费后盈亏比 {plan['risk_reward_ratio']:.2f}。",
    ]
    lines += sizing_lines(result)
    if not verdict.get("risk_veto"):
        lines += ratchet_lines(result, price)
    lines += rating_note_lines(result)
    defense = plan_all.get("holder_defense") or {}
    if defense.get("available"):
        lines += ["- 已持有时的防守规则（完整计划可追问）："] + [f"  - {r}" for r in defense["rules"][:2]]
    limit = rules.get("daily_price_limit_pct")
    if limit is not None and abs(float(limit) - 0.20) < 1e-9:
        lines += [LIMIT_20_NOTE_CN]
    if _weak_market(result) and any(s.get("id") == "OVERSOLD_BOUNCE" for s in sc.get("active") or []):
        lines += [WEAK_BOUNCE_NOTE_CN]
    lines += anti_quant_lines(result) + [""]

    # 6. 结构
    sp, wedge = sc["paths"], st["channel"]
    mr = (verdict.get("rule_detail") or {}).get("regime_adjustment") or {}
    lines += [
        f"**结构**：{STRUCTURE_LEAD_CN}当前结构（近 120 日）：{wedge['pattern']}，{wedge['status_text']}。",
        f"- 上攻：{sp['bull']['trigger']} → 目标 {price(sp['bull']['target_price'])}（{sp['bull']['target_source']}）；失效：{sp['bull']['invalidation']}。",
        f"- 震荡：{sp['neutral']['condition']}，区间 {price(sp['neutral']['range'][0])} ~ {price(sp['neutral']['range'][1])}。",
        f"- 下探：{sp['bear']['trigger']} → 目标 {price(sp['bear']['target_price'])}（{sp['bear']['target_source']}）；失效：{sp['bear']['invalidation']}。",
        f"- 规则分：**{verdict['rule_score']:.1f} / 100**（{verdict['rating_cn']}）。这是确定性规则加权分，不是胜率，也不是上涨概率。",
    ]
    if mr.get("applied"):
        lines += [f"- {mr['note_cn']}。"]
    lines += [f"- 当前评级「{verdict['action_cn']}」（{verdict['setup_label_cn']}）。", ""]

    # 7. 回测（有回测时）
    if backtest:
        bt = backtest.get("backtest") or {}
        row = bt.get("all_long_signals") or {}
        bh = bt.get("buy_and_hold_return_pct", 0)
        if row.get("trades"):
            ci = row.get("win_rate_95ci_pct")
            ci_text = f"（95% 区间 {ci[0]:.1f}% ~ {ci[1]:.1f}%）" if ci else ""
            lines += [
                f"**回测**：全部做多信号成交 {row['trades']} 笔，回测胜率 {row['win_rate_pct']:.1f}%{ci_text}，"
                f"累计收益 {row['cumulative_return_pct']:.2f}%，同期买入持有 {bh:.2f}%；这是这套规则在本标的上已发生成交的统计，不是未来上涨概率。"
            ]
        else:
            lines += [f"**回测**：全部做多信号没有成交，没有胜率统计；同期买入持有 {bh:.2f}%。"]
        if bt.get("sample_size_warning"):
            lines += [f"- 样本提示：{bt['sample_size_warning']}。"]
        ic = bt.get("rule_score_ic") or {}
        if ic:
            ic_text = "—" if ic.get("spearman") is None else f"{ic['spearman']:.3f}"
            lines += [
                f"- 规则分与未来 {ic['forward_horizon_bars']} 日收益的秩相关 IC = {ic_text}"
                f"（{ic['decisions']} 个决策日，约 {ic['effective_independent_samples']} 个独立样本）：{ic['verdict']}。"
            ]
        ma = bt.get("market_attribution")
        if ma and ma.get("available"):
            ci = ma.get("mean_excess_95ci_pct")
            ci_text = f"（95% 区间 {ci[0]:.2f}% ~ {ci[1]:.2f}%）" if ci else ""
            lines += [
                f"- 大盘贡献拆解（基准 {ma['benchmark_symbol']}）：单笔平均净收益 {ma['mean_net_return_pct']:.3f}%，"
                f"同期基准平均收益 {ma['mean_benchmark_hold_return_pct']:.3f}%，相对基准的超额 {ma['mean_excess_vs_benchmark_pct']:.3f}%{ci_text}；"
                "这是相对同期基准，不是相对随机选股。"
            ]
        elif ma:
            lines += [f"- 大盘贡献拆解：未计算（{ma.get('reason_cn')}）。"]
        lines += [""]

    # 8. 可继续追问；9. 免责声明
    topics = BRIEF_TOPICS_CN + ("、做空计划" if meta["market"] in ("HK", "US") and meta["asset_type"] != "index" else "")
    files = result.get("files") or {}
    refs = "，".join(f"{label} `{files[key]}`" for key, label in (("report_md", "完整报告"), ("dashboard_html", "交互看板")) if files.get(key))
    lines += [f"**可继续追问**：{topics}。{refs}。", ""]
    return "\n".join(lines + disclaimer_lines())
