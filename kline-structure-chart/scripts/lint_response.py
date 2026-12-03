#!/usr/bin/env python3
"""Agent 最终回复文本校验器：检查回复是否遵守 SKILL.md 回复契约与数据真实性铁律。

校验项：
1. quality.status == UNAVAILABLE 时，禁止输出任何价格点位或交易计划。
2. quality.status == PARTIAL 时，必须在回复前部披露数据告警。
3. verdict.risk_veto == true 时，必须在回复开头（前 250 个字符内）出现「风控否决」提示。
4. 严禁把规则分称为「胜率」「上涨概率」「置信度」；除「回测胜率 + 95% 区间」外，不得出现任何概率、胜率、频率数字或「大概率」「胜算」等措辞。
5. 价位词或交易动作（目标、止损、买入、突破、站上……）前后出现的价格数字必须能在 result.json 的 quotable_prices 白名单中找到，严禁捏造价格。
6. 必须包含免责声明（「不构成投资建议」）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from price_text import CONTEXT_PRICE_RE, NON_PRICE_PATTERNS, price_in_whitelist
from session_context import session_evidence_lines

_FORBIDDEN_PROB_PHRASES = (
    re.compile(r"(?:多周期)?(?:规则(?:综合)?(?:评分|分)|过滤分|状态分)[^\n。；]{0,16}(?:胜率|上涨概率|置信度|确定性)"),
    re.compile(r"(?:胜率|上涨概率|置信度|确定性)[^\n。；]{0,12}(?:多周期)?(?:规则(?:综合)?(?:评分|分)|过滤分|状态分)"),
    re.compile(r"(?:主力|真实)?持仓筹码|主力(?:真实)?筹码|获利盘(?:比例|占比)"),
    re.compile(
        r"保形预测|共形分位数|Nadaraya-Watson|Qlib\s*正交因子|Meta-Labeling|Triple-Barrier"
        r"|(?:BULLISH|BEARISH)_(?:ORDER_BLOCK|FVG|BOS)"
        r"|(?:看涨|多头|上涨)目标(?:价|位)?[^\n。；]{0,10}q(?:75|90)"
    ),
)

# 未经校验的概率/确定性措辞：只有回测成交胜率（同一句出现「回测」并带 95% 区间）可以带概率数字
_UNVALIDATED_PROB_PHRASES = (
    re.compile(
        r"大概率|小概率|胜算|稳赚|必涨|必跌|十拿九稳|板上钉钉"
        r"|概率\s*(?:偏[高低]|最高|最低|较[高低]|很[高低])"
        r"|(?:冲高|回落|涨跌|突破|反弹|上涨|下跌)[^\n。；]{0,8}确定性(?:最高|较高|很高)"
    ),
    re.compile(r"(?:上涨|下跌|突破|反弹|上攻|下探|成功|盈利|翻倍|见顶|见底|涨|跌)(?:的)?(?:概率|可能性|几率)"),
    re.compile(
        r"(?:概率|可能性|几率|胜率|成功率|命中率|命中概率|准确率|把握|频率"
        # 占比/比例：只有挂在涨跌、盈亏、命中、到达这类结果事件上时才是频率数字（上涨占比、先到目标的比例）；
        # 实体占比、风险比例、成交量占比等因子与参数用语不含这些事件词，不受影响
        r"|(?:上涨|下跌|上攻|下探|盈利|亏损|获利|胜|成功|命中|触及|达标|到达|先到|收阳|收阴|收涨|收跌)"
        r"[^\d\n。；，,、%]{0,8}?(?:占比|比例))\s*"
        r"(?:约|大约|为|是|达|达到|高达|超|超过|高于|接近|有|在|>=?|:|：|=)?\s*\d+(?:\.\d+)?\s*%"
    ),
    re.compile(r"[一二三四五六七八九]成(?:把握|胜算|概率|机会|以上)?(?=[^\d]|$)"),
)
# 多次测试价区：测试次数只是计数，不得说成支撑压力更强、更可靠、更容易破，也不得给"几重底"配概率
_ZONE_NAME = r"(?:多次测试|\d+\s*次测试|[二三四五六七八九两]次测试|[三四五多]重[底顶]|双[底顶])"
_TOUCH_COUNT_PHRASES = (
    re.compile(r"(?:测试|触及|触碰|回踩|探底|冲高)次数越多"),
    re.compile(r"越测越(?:强|弱|稳|牢|坚固|可靠|容易|难)"),
    re.compile(_ZONE_NAME + r"[^。；\n]{0,8}?(?:更可靠|更坚固|更牢固|更强|更有效|必破|易破|必守|守得住|撑得住)"),
    re.compile(_ZONE_NAME + r"[^。；\n]{0,6}?(?:概率|成功率|胜率|准确率)"),
)
_NEGATION_RE = re.compile(r"不是|不叫|不代表|并非|不得|不能|严禁|禁止|不构成|不等于|不要|不应|不宜|而非|不含|没有")
_TOUCH_NEGATION_RE = re.compile(_NEGATION_RE.pattern + r"|并不|不意味")
# 「双底失守后跌势更强」「三重顶被突破后多头更强」：更强的主语是破位后的走势，不是价区本身
_TOUCH_AFTER_BREAK_RE = re.compile(r"(?:失守|跌破|突破|破位|被破)[^。；\n]{0,4}(?:跌势|涨势|多头|空头|动能|势头|卖压|买盘)")
# 唯一允许的概率类数字：回测成交胜率，同一句必须出现「回测」并给出 95% 区间
_BACKTEST_SENTENCE_RE = re.compile(r"回测")
_CI_RE = re.compile(r"95%\s*(?:置信)?区间|Wilson")
# 回测胜率专用：必须与 backtest.json 的成交样本一致；小样本不得被包装为 70% 目标证据
_BACKTEST_RATE_RE = re.compile(
    r"(?:胜率|成功率|命中率|命中概率|准确率)\s*(?:为|是|约|达|达到|高达|超|超过|高于|接近|在|>=?|:|：|=|攀升至)?\s*(\d+(?:\.\d+)?)\s*%"
    r"|(\d+(?:\.\d+)?)\s*%\s*的(?:胜率|成功率|命中率|命中概率|准确率)"
)
_SAMPLE_HINT_RE = re.compile(r"(?:n\s*=\s*\d+|\d+\s*笔(?:成交|交易)?|\d+\s*个?样本)")
_SMALL_SAMPLE_CLAIM_RE = re.compile(
    r"(?:证明|充分证据|足以说明|可作为)[^。；\n]{0,24}(?:70\s*%|目标)"
    r"|(?<!未)(?<!尚未)(?:达到|超过|高于|实现)\s*70\s*%"
    r"|(?:70\s*%|目标)[^。；\n]{0,8}(?:已达成|已实现)"
)
_SENTENCE_SPLIT_RE = re.compile(r"[。！？!?；;\n]")

# 价格语境（比 CONTEXT_PRICE_RE 更宽）：交易动作或价位词之后 4 个字符内的数字，以及紧跟交易动作的数字
_LINT_PRICE_AFTER_RE = re.compile(
    r"(?:目标位?|失效位?|止损位?|止盈位?|触发位?|破位价|支撑位?|压力位?|阻力位?|现价|收盘价?|POC|VAH|VAL|TP1|TP2|入场区?|观察区|防守位?|减仓位?|买入|卖出|"
    r"建仓|加仓|减仓|挂单|低吸|抄底|回踩|突破|跌破|站上|站稳|站回|收回|上破|下破|看至|看到|上看|下看|关注|观察位?|参考位?|价位"
    r"|(?:止损位?|日?均线|乐观上沿|悲观下沿)(?:建议)?(?:设在|位于|可达))"
    r"[^\d\n。；，,、（）()|]{0,4}?(\d+(?:\.\d+)?)"
)
# 多次测试价区与头肩的价位用语：数字须紧跟在词后（只隔空白或冒号），避免「悲观下沿 q10」「高点 10-15」这类非价格
_LINT_ZONE_PRICE_RE = re.compile(
    r"(?<!乐观)(?<!悲观)(?:颈线|测量位|价区|上沿|下沿|确认价|最高价达到|最低价达到|左肩|右肩|头部|个低点|个高点)"
    r"\s*[为=:：约]?\s*(\d+(?:\.\d+)?)(?![\d-])"
)
_LINT_PRICE_COMPARE_RE = re.compile(
    r"(?:目标位?|失效位?|止损位?|止盈位?|触发位?|破位价|支撑位?|压力位?|阻力位?|现价|收盘价?|POC|VAH|VAL|TP1|TP2|入场区?|观察区|防守位?|减仓位?|价区)"
    r"[^。；\n]{0,36}?"
    r"(?:vs\.?|VS\.?|对比|较上日|上日|前日|昨日|原为|下调至|上调至|移至|降至|升至|~|～|→|->)"
    r"[^\d\n。；]{0,8}?(\d+\.\d+)"
)
_LINT_PRICE_BEFORE_RE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:元|港元|美元|港币)?\s*(?:附近|一线|上方|下方|左右|处|之上|之下|上下)\s*"
    r"(?:买入|卖出|建仓|加仓|减仓|止损|止盈|挂单|入场|抄底|离场|低吸|观察)"
    r"|(?<![\d.])(\d+(?:\.\d+)?)\s*(?:元|港元|美元|港币)?\s*(?:买入|卖出|建仓|加仓|减仓|止损|止盈|挂单|入场|抄底|离场|低吸)"
)
VETO_HEAD_CHARS = 250
# 每个检查点一个固定代码（references/reply-contract.md 列出全表）；hint 是给 Agent 的修改提示
RULE_HINTS: dict[str, str] = {
    "EMPTY_RESPONSE": "回复为空：原样发送精简回复 brief，或发送完整报告。",
    "UNAVAILABLE_PRICE": "数据不可用：删除全部价位、区间与交易计划，只说明数据不可用并附免责声明。",
    "PARTIAL_NOT_TOP": "把【数据说明（PARTIAL）：…】放在回复前 500 个字符内（精简回复已按此排列）。",
    "SESSION_CONTEXT_INVALID": "session-context 文件格式或字段有误，按 references/reply-contract.md 的字段表修正后重试。",
    "SESSION_EVIDENCE_MISSING": "把 session-context 核对出的标准行原样写进回复。",
    "SESSION_EVIDENCE_EXTRA": "删除未经 session-context 核对的持仓、成交或盘中规则行。",
    "SESSION_CONTEXT_REQUIRED": "写已确认持仓、成交或盘中规则前，先用 --session-context 提供依据；没有依据就删除这些行。",
    "ACCOUNT_FIELD_UNVERIFIED": "持仓数量、成本、成交价等字段只能使用经 session-context 核对的标准行。",
    "BENCHMARK_LAG_NOT_TOP": "在回复前 500 个字符内写明数据截至、基准截至、相对强弱截至三个日期与「基准待同日确认」（精简回复的数据段已包含）。",
    "VETO_MISSING": "回复必须写出「风控否决」：原样使用精简回复置顶的【风控否决：…】。",
    "VETO_AFTER_PLAN": "把【风控否决：…】移到「风控计划」之前。",
    "VETO_NOT_TOP": "把【风控否决：…】移到回复前 250 个字符内；补充句放在置顶提示之后。",
    "VETO_BUY_ADVICE": "风控否决时不得给出买入、建仓、加仓等建议，点位只能说成观察位。",
    "SHARES_WITHOUT_SIZING": "报告没有给出建议股数，删除自行换算的买入股数。",
    "FORBIDDEN_TERM": "规则分、状态分不是胜率、概率或置信度，Volume Profile 不是真实持仓筹码：改用报告原文措辞。",
    "TOUCH_COUNT_CLAIM": "测试次数只是计数，删除「支撑更强」「更可靠」「更容易破」之类的推断。",
    "UNVALIDATED_PROBABILITY": "删除概率、把握、大概率之类的说法；唯一可引用的是带样本量与 95% 区间的回测成交胜率。",
    "BACKTEST_RATE_MISMATCH": "回测胜率必须与 backtest.json 一致：按精简回复的回测行原样引用。",
    "BACKTEST_SMALL_SAMPLE_NO_N": "小样本回测胜率要在同一句写出成交笔数。",
    "BACKTEST_SMALL_SAMPLE_CLAIM": "成交笔数少于 30 时，不得说成达标、证明或充分证据。",
    "NEXT_SESSION_LIMIT": "次日价位必须落在 plan.next_session_limits 的可达价域内：超出的删除，或说明次日不可达。",
    "WAVE_LEVEL_AS_TARGET": "浪型测算位不是目标位：目标位只能用 TP1、TP2 或路径目标。",
    "PRICE_NOT_WHITELISTED": "价格只能原样引用 result.json 中的价位。",
    "DISCLAIMER_MISSING": "在回复末尾加上「以上为规则化技术分析，仅供研究参考，不构成投资建议。」",
}
# 片段模式（--text）跳过的整篇检查：置顶位置、免责声明与 session-context 对账只对完整回复有意义
WHOLE_TEXT_RULES: frozenset[str] = frozenset({
    "PARTIAL_NOT_TOP",
    "SESSION_CONTEXT_INVALID",
    "SESSION_EVIDENCE_MISSING",
    "SESSION_EVIDENCE_EXTRA",
    "BENCHMARK_LAG_NOT_TOP",
    "VETO_MISSING",
    "VETO_AFTER_PLAN",
    "VETO_NOT_TOP",
    "DISCLAIMER_MISSING",
})
# 买入/建仓语境下的股数（「每手 100 股」「最小申报 200 股」等制度描述不在此列）
_BUY_SHARES_RE = re.compile(r"(?:买入|买进|建仓|加仓|开仓|仓位|可买|买|低吸|挂单)[^。；\n股手]{0,8}?\d[\d,]*\s*股")
# 子句级匹配：允许价格/介词插在建议与动作之间，覆盖「可于…建仓」「逢低吸纳」等话术。
_VETO_POSITIVE_BUY_RE = re.compile(
    r"(?:建议|可以?|应当|不妨|推荐|宜|考虑|适合|值得|投资者可|逢低)"
    r"[^。；\n]{0,30}?(?:买入|买进|建仓|加仓|做多|抄底|低吸|进场|入场|布局|吸纳|吸筹)"
)
_TARGET_ROLE_PRICE_RE = re.compile(r"(?:目标位|目标价|目标看至|上看目标)\s*[为=:：约至]?\s*(\d+(?:\.\d+)?)")
_NEXT_SESSION_RE = re.compile(r"次日|明日|明天|下一交易日|下个交易日")
_PRICE_RANGE_END = r"\s*[*`]*\s*(?:元\s*)?(?:[~～—–-]|到|至)\s*[*`]*(\d+(?:\.\d+)?)"
_NEXT_SESSION_PRICE_RE = re.compile(
    r"(?:观察价位|目标位?|目标价|触发位?|压力位?|支撑位?|止损位?|入场区|减仓位?|"
    r"冲(?:高)?(?:到|至|向)|突破|跌破|站上|站稳|回踩|摸到?|看至|上看|下看|买入|卖出|加仓)"
    r"\s*[为=:：约至]?\s*[*`]*(\d+(?:\.\d+)?)(?:" + _PRICE_RANGE_END + r")?"
)
_NEXT_SESSION_ZONE_RE = re.compile(
    r"(?<![\d.-])(\d+(?:\.\d+)?)" + _PRICE_RANGE_END + r"\s*[*`]*\s*(?:元|区间|价区|缺口区|压力区|支撑区)"
)
_ACCOUNT_FIELD_RE = re.compile(
    r"(?m)^\s*(?:[-*]\s+)?\**"
    r"(?:持仓数量|持仓单价|持仓成本|卖出成交价|净现金|已实现盈亏)\**\s*[:：]\**\s*[+−-]?\s*\d"
)


def _sentence_around(text: str, start: int, end: int) -> str:
    left = max((m.end() for m in _SENTENCE_SPLIT_RE.finditer(text, 0, start)), default=0)
    right_m = _SENTENCE_SPLIT_RE.search(text, end)
    return text[left : right_m.start() if right_m else len(text)]


def _unvalidated_probability_hits(text: str) -> list[str]:
    hits: list[str] = []
    numeric_pat = _UNVALIDATED_PROB_PHRASES[2]
    for pat in _UNVALIDATED_PROB_PHRASES:
        for m in pat.finditer(text):
            sentence_start = max((sm.end() for sm in _SENTENCE_SPLIT_RE.finditer(text, 0, m.start())), default=0)
            before = text[sentence_start : m.start()]
            if _NEGATION_RE.search(before):
                continue  # 「不是胜率或上涨概率」「不得出现大概率突破」之类的否定说明
            sent = _sentence_around(text, m.start(), m.end())
            # 例外只给"胜率"本身：同句的"回测""95% 区间"不能替频率、占比、概率数字背书
            if (
                pat is numeric_pat
                and m.group(0).startswith("胜率")
                and _BACKTEST_SENTENCE_RE.search(sent)
                and _CI_RE.search(sent)
            ):
                continue
            hits.append(m.group(0))
    return hits


def _price_labels(report: dict[str, Any]) -> list[tuple[float, str]]:
    """白名单中能对应到字段的价位及其名称（路径触发条件是文字，没有单独的价格字段）。"""
    plan = report.get("plan") or {}
    long_plan = plan.get("long") or {}
    scen = report.get("scenarios") or {}
    paths = scen.get("paths") or {}
    vr = report.get("volatility_range") or {}
    struct = report.get("structure") or {}
    levels = struct.get("key_levels") or {}
    out: list[tuple[float, str]] = []

    def put(value: Any, label: str) -> None:
        if value is not None:
            out.append((float(value), label))

    zone = long_plan.get("entry_zone") or [None, None]
    put(zone[0], "入场区下沿")
    put(zone[1], "入场区上沿")
    put(long_plan.get("stop_loss_barrier"), "止损")
    put(long_plan.get("take_profit_1"), "TP1")
    put(long_plan.get("take_profit_2"), "TP2")
    put((paths.get("bull") or {}).get("target_price"), "上攻目标")
    put((paths.get("bear") or {}).get("target_price"), "下探目标")
    rng = (paths.get("neutral") or {}).get("range") or [None, None]
    put(rng[0], "震荡区间下沿")
    put(rng[1], "震荡区间上沿")
    put((scen.get("breakout_level") or {}).get("price"), "突破位")
    put((scen.get("breakdown_level") or {}).get("price"), "跌破位")
    if vr.get("q10"):
        put(vr["q10"][-1], "80% 区间下沿")
    if vr.get("q90"):
        put(vr["q90"][-1], "80% 区间上沿")
    put(struct.get("last_close"), "最新收盘")
    for item in levels.get("resistances") or []:
        put(item.get("price"), "压力位")
    for item in levels.get("supports") or []:
        put(item.get("price"), "支撑位")
    return out


def _price_hint(cand: float, report: dict[str, Any]) -> str:
    whitelist = report.get("quotable_prices") or {}
    decimals = int(whitelist.get("price_decimals") or 2)
    tol = float(whitelist.get("tolerance") or 0.01)
    labels = _price_labels(report)
    nearest = sorted({float(p) for p in whitelist.get("prices") or []}, key=lambda p: abs(p - cand))[:3]

    def describe(p: float) -> str:
        label = next((lab for v, lab in labels if abs(v - p) <= tol), None)
        return f"{p:.{decimals}f}" + (f"（{label}）" if label else "")

    head = f"白名单中最接近的价位：{'、'.join(describe(p) for p in nearest)}。" if nearest else ""
    return head + RULE_HINTS["PRICE_NOT_WHITELISTED"]


def lint_agent_response_detailed(
    response_text: str,
    report: dict[str, Any],
    backtest: dict[str, Any] | None = None,
    prev_reports: list[dict[str, Any]] | None = None,
    session_context: dict[str, Any] | None = None,
    fragment: bool = False,
) -> list[dict[str, str]]:
    """校验 Agent 回复文本，返回带规则代码的违规明细（空列表表示合规）；fragment=True 跳过整篇检查。"""
    found: list[dict[str, str]] = []

    def add(rule: str, message: str, snippet: str = "", sentence: str = "", hint: str | None = None) -> None:
        found.append({
            "rule": rule,
            "message": message,
            "snippet": snippet,
            "sentence": sentence.strip(),
            "hint": RULE_HINTS[rule] if hint is None else hint,
        })

    text = (response_text or "").strip()
    if not text:
        add("EMPTY_RESPONSE", "回复文本为空")
        return found

    quality = report.get("quality") or {}
    q_status = str(quality.get("status") or "OK")
    verdict = report.get("verdict") or {}
    veto = bool(verdict.get("risk_veto"))
    plan = report.get("plan") or {}
    long_plan = plan.get("long") or {}
    scen = report.get("scenarios") or {}
    struct = report.get("structure") or {}

    # 1. UNAVAILABLE 检查
    if q_status == "UNAVAILABLE":
        if any(pat.search(text) for pat in (CONTEXT_PRICE_RE, _LINT_PRICE_AFTER_RE, _LINT_PRICE_COMPARE_RE, _LINT_PRICE_BEFORE_RE)):
            add("UNAVAILABLE_PRICE", "quality.status == UNAVAILABLE 时，严禁在回复中输出任何具体价格点位或交易计划")
        return found

    # 2. PARTIAL 告警置顶检查
    if q_status == "PARTIAL":
        head = text[:500]
        if not any(tok in head for tok in ("PARTIAL", "数据说明", "数据质量", "缺少大盘", "来源待核验", "本地文件")):
            add("PARTIAL_NOT_TOP", "quality.status == PARTIAL 时，必须在回复前部披露数据质量告警")
    market_context = report.get("market_context") or {}
    meta = report.get("meta") or {}
    expected_lines: list[str] = []
    prefixes = ("- 已确认持仓", "- 已确认成交", "- 盘中规则")
    provided = [line.strip() for line in text.splitlines() if line.strip().startswith(prefixes)]
    if session_context is not None:
        try:
            expected_lines = session_evidence_lines(session_context, meta["symbol"])
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            add("SESSION_CONTEXT_INVALID", f"盘中及持仓依据无效：{exc}")
        else:
            missing = [line for line in expected_lines if line not in provided]
            for line in missing:
                add("SESSION_EVIDENCE_MISSING", f"盘中及持仓依据要求原样提供：{line}", snippet=line)
            if not missing and sorted(provided) != sorted(expected_lines):
                add("SESSION_EVIDENCE_EXTRA", "盘中及持仓对账包含多余或未核验的记录")
    elif provided:
        add("SESSION_CONTEXT_REQUIRED", "已确认持仓、成交与盘中规则状态需提供 session-context", snippet=provided[0])
    analysis_text = "\n".join(line for line in text.splitlines() if line.strip() not in expected_lines)
    if (m_acct := _ACCOUNT_FIELD_RE.search(analysis_text)) is not None:
        add("ACCOUNT_FIELD_UNVERIFIED", "持仓及成交字段必须使用经 session-context 核对的标准行", snippet=m_acct.group(0).strip())
    if market_context.get("benchmark_lag_sessions"):
        head = text[:500]
        required = (
            "基准待同日确认",
            f"基准截至 {market_context['benchmark_as_of']}",
            f"数据截至 {meta['as_of']}",
        )
        rs_date = market_context.get("relative_strength_as_of")
        if any(part not in head for part in required) or (rs_date and f"相对强弱截至 {rs_date}" not in head):
            add("BENCHMARK_LAG_NOT_TOP", "基准时效需在回复前部披露标的、基准与相对强弱各自截止日，以及「基准待同日确认」")

    # 3. 风控否决置顶检查
    if veto:
        if "风控否决" not in text and "风控已否决" not in text:
            add("VETO_MISSING", "risk_veto == true 时，回复必须明确写出「风控否决」")
        first_veto = min(
            (pos for pos in (text.find("风控否决"), text.find("风控已否决")) if pos >= 0),
            default=-1,
        )
        first_plan = text.find("风控计划")
        if first_veto >= 0 and first_plan >= 0 and first_veto > first_plan:
            add("VETO_AFTER_PLAN", "risk_veto == true 时，「风控否决」提示必须出现在「风控计划」之前")
        if first_veto > VETO_HEAD_CHARS:
            add("VETO_NOT_TOP", f"risk_veto == true 时，「风控否决」必须置顶（出现在回复前 {VETO_HEAD_CHARS} 个字符内）")
        for m_buy in _VETO_POSITIVE_BUY_RE.finditer(text):
            sent_start = max((sm.end() for sm in _SENTENCE_SPLIT_RE.finditer(text, 0, m_buy.start())), default=0)
            before_buy = text[sent_start : m_buy.start()]
            if not _NEGATION_RE.search(before_buy) and not _NEGATION_RE.search(m_buy.group(0)):
                add("VETO_BUY_ADVICE", f"risk_veto == true 时，严禁给出做多/买入建议: {m_buy.group(0)!r}", m_buy.group(0), _sentence_around(text, m_buy.start(), m_buy.end()))

    # 3b. 报告没有给出建议股数（风控否决、评级非做多或未给账户净值）时，回复不得自行换算买入股数
    sizing = long_plan.get("position_sizing") or {}
    if sizing.get("recommended_shares") is None:
        for m_sh in _BUY_SHARES_RE.finditer(analysis_text):
            sent_sh = _sentence_around(analysis_text, m_sh.start(), m_sh.end())
            # 「每手 100 股」「按 100 股/手假设」「最小申报 200 股」是制度说明，不是建议买入股数。
            if not any(tok in sent_sh for tok in ("假设", "每手", "最小申报", "步长", "交易制度", "股/手")):
                add("SHARES_WITHOUT_SIZING", f"报告未给出建议股数（{sizing.get('reason') or '无账户净值'}），回复不得出现买入股数: {m_sh.group(0)!r}", m_sh.group(0), sent_sh)
                break

    # 4. 禁用术语检查
    for pat in _FORBIDDEN_PROB_PHRASES:
        # 「规则分不是胜率或上涨概率」「不是真实持仓筹码」是合规的否定说明，不算违规
        for hit in pat.finditer(text):
            sent_start = max((sm.end() for sm in _SENTENCE_SPLIT_RE.finditer(text, 0, hit.start())), default=0)
            before_hit = text[sent_start : hit.start()]
            if not _NEGATION_RE.search(hit.group(0)) and not _NEGATION_RE.search(before_hit):
                add("FORBIDDEN_TERM", f"检测到违规表述: {hit.group(0)!r}（禁止将规则分称为胜率/概率/置信度，禁止将成交分布称为真实持仓筹码）", hit.group(0), _sentence_around(text, hit.start(), hit.end()))
                break
    for pat in _TOUCH_COUNT_PHRASES:
        for hit in pat.finditer(text):
            sent_start = max((sm.end() for sm in _SENTENCE_SPLIT_RE.finditer(text, 0, hit.start())), default=0)
            # 否定词可能在命中片段之前，也可能被片段中间的 {0,8} 吞进去（「三重底不代表支撑更强」）
            if _TOUCH_AFTER_BREAK_RE.search(hit.group(0)):
                continue
            if not _TOUCH_NEGATION_RE.search(text[sent_start : hit.end()]):
                add("TOUCH_COUNT_CLAIM", f"检测到违规表述: {hit.group(0)!r}（测试次数只是计数，不得说成支撑压力更强、更可靠或更容易破）", hit.group(0), _sentence_around(text, hit.start(), hit.end()))
                break
    for hit in dict.fromkeys(_unvalidated_probability_hits(text)):
        add("UNVALIDATED_PROBABILITY", f"检测到未经校验的概率/确定性表述: {hit!r}（只允许引用带 95% 区间的回测胜率）", snippet=hit)

    if backtest is not None:
        bt_node = backtest.get("backtest") if isinstance(backtest.get("backtest"), dict) else backtest
        allowed_wr: list[float] = []
        sample_sizes: list[int] = []
        for bk in ("all_long_signals", "long_confirmed", "watch_long_setup"):
            row = bt_node.get(bk) if isinstance(bt_node, dict) else None
            if isinstance(row, dict):
                if row.get("win_rate_pct") is not None:
                    allowed_wr.append(float(row["win_rate_pct"]))
                if row.get("trades") is not None:
                    sample_sizes.append(int(row["trades"]))
        small_sample = bool(sample_sizes) and min(sample_sizes) < 30
        for m_wr in _BACKTEST_RATE_RE.finditer(text):
            raw = m_wr.group(1) or m_wr.group(2)
            val_wr = float(raw)
            if allowed_wr and not any(abs(val_wr - w) <= 0.25 for w in allowed_wr):
                add("BACKTEST_RATE_MISMATCH", f"回复中的回测胜率 {val_wr}% 与 backtest.json ({allowed_wr}) 不一致", m_wr.group(0), _sentence_around(text, m_wr.start(), m_wr.end()))
            if small_sample:
                sent = _sentence_around(text, m_wr.start(), m_wr.end())
                if not _SAMPLE_HINT_RE.search(sent):
                    add("BACKTEST_SMALL_SAMPLE_NO_N", "小样本回测胜率必须同时给出样本量 n（禁止只报百分比，n<30 不构成统计证据）", m_wr.group(0), sent)
                if _SMALL_SAMPLE_CLAIM_RE.search(sent) or _SMALL_SAMPLE_CLAIM_RE.search(text[m_wr.start() : min(len(text), m_wr.end() + 120)]):
                    add("BACKTEST_SMALL_SAMPLE_CLAIM", "小样本回测（n<30）不得被表述为达到/证明 70% 目标或作为充分证据", m_wr.group(0), sent)

    # 5. 价格白名单检查（针对带价格语境的数值）
    whitelist = report.get("quotable_prices") or {}
    wl_prices: list[float] = [float(p) for p in whitelist.get("prices") or []]
    for pr in prev_reports or []:
        if isinstance(pr, dict):
            prev_wl = (pr.get("quotable_prices") or {}).get("prices") or []
            wl_prices.extend(float(p) for p in prev_wl)
    wl_tol = float(whitelist.get("tolerance") or 0.01)
    bench_wl = whitelist.get("benchmark") or {}
    bench_prices: list[float] = [float(p) for p in bench_wl.get("prices") or []]
    bench_tol = float(bench_wl.get("tolerance") or 0.01)
    mc = report.get("market_context") or {}
    idx_sym = str(mc.get("index_symbol") or "")
    # 标的本身是指数时，"指数"一词会指向标的自身，不能当作基准语境
    generic = ("大盘", "基准") if meta.get("asset_type") == "index" else ("大盘", "指数", "基准")
    bench_words = [w for w in (mc.get("index_name"), idx_sym, idx_sym.split(".")[0], *generic) if w]
    # 标的简称与固定术语里的"指数""基准"不指向基准指数，判定语境前先剔除
    bench_noise = [str(meta.get("name") or ""), "相对强弱指数", "指数平滑", "指数移动", "指数加权", "基准情景"]
    wave_only_prices: list[float] = []
    for wc in list(struct.get("wave_counts") or []) + ([struct["abc_scenario"]] if struct.get("abc_scenario") else []):
        for lv in (wc or {}).get("levels") or []:
            if lv.get("price") is not None:
                wave_only_prices.append(float(lv["price"]))
    valid_target_prices: list[float] = []
    for tk in ("take_profit_1", "take_profit_2"):
        if long_plan.get(tk) is not None:
            valid_target_prices.append(float(long_plan[tk]))
    sp_node = plan.get("short") or {}
    for tk in ("take_profit_1", "take_profit_2"):
        if sp_node.get(tk) is not None:
            valid_target_prices.append(float(sp_node[tk]))
    for sc_item in list(scen.get("active") or []) + [(scen.get("paths") or {}).get(k) for k in ("bull", "neutral", "bear")]:
        if isinstance(sc_item, dict) and sc_item.get("target_price") is not None:
            valid_target_prices.append(float(sc_item["target_price"]))
    if isinstance(scen.get("impulse_wave"), dict) and scen["impulse_wave"].get("wave3_1618_target") is not None:
        valid_target_prices.append(float(scen["impulse_wave"]["wave3_1618_target"]))

    cleaned = analysis_text
    for pat in NON_PRICE_PATTERNS:
        cleaned = pat.sub(" ", cleaned)
    if limits := plan.get("next_session_limits"):
        for sentence in _SENTENCE_SPLIT_RE.split(analysis_text):
            if not (_NEXT_SESSION_RE.search(sentence) or limits["day"] in sentence):
                continue
            reviewed = set()
            for pattern in (_NEXT_SESSION_PRICE_RE, _NEXT_SESSION_ZONE_RE):
                for match in pattern.finditer(sentence):
                    prices = tuple(float(p) for p in match.groups() if p)
                    if prices not in reviewed and any(not limits["lower_price"] <= p <= limits["upper_price"] for p in prices):
                        add("NEXT_SESSION_LIMIT", f"次日可达价域 {limits['lower_price']} ~ {limits['upper_price']} 不含：{match.group(0)}", match.group(0), sentence)
                    reviewed.add(prices)
    for m_tp in _TARGET_ROLE_PRICE_RE.finditer(cleaned):
        sent = _sentence_around(cleaned, m_tp.start(), m_tp.end())
        if any(w in sent for w in ("测算", "ABC", "浪")):
            continue
        cand_tp = float(m_tp.group(1))
        if (
            price_in_whitelist(cand_tp, wave_only_prices, wl_tol)
            and not price_in_whitelist(cand_tp, valid_target_prices, wl_tol)
        ):
            add("WAVE_LEVEL_AS_TARGET", f"不得把浪型测算位 {cand_tp} 当作目标位/目标价: {m_tp.group(0)!r}", m_tp.group(0), sent)
    seen_spans: set[tuple[int, int]] = set()
    for pat in (CONTEXT_PRICE_RE, _LINT_PRICE_AFTER_RE, _LINT_ZONE_PRICE_RE, _LINT_PRICE_COMPARE_RE, _LINT_PRICE_BEFORE_RE):
        for m in pat.finditer(cleaned):
            grp_idx = 1 if m.group(1) is not None else 2
            span = m.span(grp_idx)
            if span in seen_spans:
                continue
            seen_spans.add(span)
            cand = float(m.group(grp_idx))
            msg = f"回复中出现了不在 result.json 白名单中的价格: {m.group(0)!r} ({cand})"
            if price_in_whitelist(cand, wl_prices, wl_tol):
                continue
            # 基准指数的价位只在提到大盘的句子里可引用
            sent = _sentence_around(cleaned, m.start(), m.end())
            ctx_sent = sent
            for noise in bench_noise:
                if noise:
                    ctx_sent = ctx_sent.replace(noise, "")
            if bench_prices and price_in_whitelist(cand, bench_prices, bench_tol) and any(w in ctx_sent for w in bench_words):
                continue
            if all(f["message"] != msg for f in found):
                add("PRICE_NOT_WHITELISTED", msg, m.group(0), sent, hint=_price_hint(cand, report))

    # 6. 免责声明检查
    if "不构成投资建议" not in text:
        add("DISCLAIMER_MISSING", "回复缺少免责声明（「不构成投资建议」）")

    if fragment:
        found = [f for f in found if f["rule"] not in WHOLE_TEXT_RULES]
    return found


def lint_agent_response(
    response_text: str,
    report: dict[str, Any],
    backtest: dict[str, Any] | None = None,
    prev_reports: list[dict[str, Any]] | None = None,
    session_context: dict[str, Any] | None = None,
) -> list[str]:
    """校验 Agent 回复文本，返回违规列表（空列表表示合规）。"""
    return [f["message"] for f in lint_agent_response_detailed(response_text, report, backtest, prev_reports, session_context)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint agent response markdown against result.json contract")
    parser.add_argument("--result", required=True, help="Path to *_result.json")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--response", default=None, help="回复文件路径；- 表示从标准输入读取")
    source.add_argument(
        "--text", default=None,
        help="片段模式：只校验补充句的句子级规则（价格白名单、概率与禁用措辞等），跳过置顶、免责声明与对账等整篇检查",
    )
    parser.add_argument("--backtest", default=None, help="Optional path to *_backtest.json")
    parser.add_argument("--prev-result", action="append", default=[], help="Optional previous *_result.json path(s) for cross-day comparison")
    parser.add_argument("--session-context", default=None, help="Optional confirmed position, fill and completed-bar evidence JSON")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="json：输出 {status, symbol, violations[{rule, message, snippet, sentence, hint}]}")
    args = parser.parse_args(argv)

    res_path = Path(args.result)
    if not res_path.exists():
        raise SystemExit(f"[INVALID_ARGUMENT] result file not found: {res_path}")
    if args.text is not None and args.session_context:
        print("[INVALID_ARGUMENT] --text 片段模式不接受 --session-context，请用 --response 校验整篇回复", file=sys.stderr)
        return 2
    if args.text is not None:
        text, label = args.text, "<text>"
    elif args.response == "-":
        text, label = sys.stdin.read(), "<stdin>"
    else:
        resp_path = Path(args.response)
        if not resp_path.exists():
            raise SystemExit(f"[INVALID_ARGUMENT] response file not found: {resp_path}")
        text, label = resp_path.read_text(encoding="utf-8"), str(resp_path)

    report = json.loads(res_path.read_text(encoding="utf-8"))
    bt = json.loads(Path(args.backtest).read_text(encoding="utf-8")) if args.backtest else None
    prev_reports: list[dict[str, Any]] = []
    for p_str in args.prev_result or []:
        p_path = Path(p_str)
        if not p_path.exists():
            raise SystemExit(f"[INVALID_ARGUMENT] prev-result file not found: {p_path}")
        prev_reports.append(json.loads(p_path.read_text(encoding="utf-8")))
    context = json.loads(Path(args.session_context).read_text(encoding="utf-8")) if args.session_context else None
    if args.session_context and not isinstance(context, dict):
        raise SystemExit("[INVALID_ARGUMENT] session-context 必须为 JSON 对象")

    found = lint_agent_response_detailed(
        text, report, backtest=bt, prev_reports=prev_reports, session_context=context, fragment=args.text is not None
    )
    symbol = report["meta"]["symbol"]
    if args.format == "json":
        print(json.dumps({"status": "VIOLATION" if found else "OK", "symbol": symbol, "violations": found}, ensure_ascii=False))
        return 1 if found else 0
    if found:
        raise SystemExit(f"[RESPONSE_CONTRACT_VIOLATION] 回复校验未通过（共 {len(found)} 项）：{'；'.join(f['message'] for f in found)}")
    print(json.dumps({"status": "OK", "symbol": symbol, "response": label}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
