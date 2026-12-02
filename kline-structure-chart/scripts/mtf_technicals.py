"""多周期客观指标汇总矩阵与周/月线图表序列导出（纯描述，零前视，不参与评分与风控）。

1. 将已收盘日线严格按 ISO 周与自然月聚合成 1W / 1M 序列（不含未来数据）；
2. 对 1D / 1W / 1M 分别计算 TradingView 风格的「均线组 + 震荡指标组」客观条件计数汇总，
   严守去预测化铁律：只输出客观条件计数，不输出胜率、概率或“强烈买入/卖出”指令；
3. 为交互式看板导出 1D / 1W / 1M 的全指标叠加与副图序列（写入 chart_data.json，不占用 result.json 80KB 预算）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from indicators import compute_all_indicators
from structure import HISTORY_BARS


def aggregate_period_bars(daily_bars: list[dict[str, Any]], period: str) -> list[dict[str, Any]]:
    """把已收盘日线聚合成周线 ('1W') 或月线 ('1M')。最后一个未完结周期保留供图表展示并标记 partial_period=True。"""
    if not daily_bars or period not in ("1W", "1M"):
        return []
    buckets: dict[Any, list[dict[str, Any]]] = {}
    order: list[Any] = []
    for b in daily_bars:
        if not b.get("complete", True):
            continue
        ds = str(b["day"])[:10]
        if period == "1W":
            dt = datetime.strptime(ds, "%Y-%m-%d").date()
            iso_y, iso_w, _ = dt.isocalendar()
            key: Any = (iso_y, iso_w)
        else:
            key = ds[:7]
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(b)
    out: list[dict[str, Any]] = []
    for idx, key in enumerate(order):
        grp = buckets[key]
        is_last = idx == len(order) - 1
        if period == "1W":
            last_dt = datetime.strptime(str(grp[-1]["day"])[:10], "%Y-%m-%d").date()
            partial = is_last and last_dt.weekday() < 4
        else:
            # 最后一个月无法确认月底已结束，除非日期 >= 28 且跨月（此处按最后一个桶标记 partial）
            partial = is_last
        out.append(
            {
                "day": str(grp[-1]["day"]),
                "open": float(grp[0]["open"]),
                "high": max(float(x["high"]) for x in grp),
                "low": min(float(x["low"]) for x in grp),
                "close": float(grp[-1]["close"]),
                "volume": sum(float(x.get("volume") or 0.0) for x in grp),
                "complete": not partial,
                "partial_period": partial,
            }
        )
    return out


def _tally_label(bull: int, neutral: int, bear: int) -> str:
    total = bull + neutral + bear
    if total == 0:
        return "样本不足"
    diff = bull - bear
    if diff >= max(2, int(total * 0.25)):
        return "偏多条件占优"
    if diff <= -max(2, int(total * 0.25)):
        return "偏空条件占优"
    return "多空条件均衡"


def summarize_timeframe_technicals(bars: list[dict[str, Any]], timeframe: str, price_decimals: int = 2) -> dict[str, Any]:
    """对单周期已收盘序列计算「均线组 + 震荡指标组」客观条件计数汇总。"""
    if len(bars) < 20:
        return {
            "timeframe": timeframe,
            "available": False,
            "bars_count": len(bars),
            "as_of": str(bars[-1]["day"]) if bars else None,
            "reason": f"{timeframe} 有效 K 线 {len(bars)} 根（少于 20 根）",
        }
    ind = compute_all_indicators(bars)
    snap = ind["snapshot"]
    tr = snap["trend"]
    mo = snap["momentum"]
    tv = snap["tv_indicators"]
    last_c = float(bars[-1]["close"])

    ma_bull = ma_neu = ma_bear = 0
    for ma_key in ("sma20", "ema20", "ema50", "sma60", "sma120", "ema200", "vwap20"):
        val = tr.get(ma_key)
        if val is None or val <= 0:
            continue
        rel = (last_c - float(val)) / float(val)
        if rel > 0.002:
            ma_bull += 1
        elif rel < -0.002:
            ma_bear += 1
        else:
            ma_neu += 1
    st_dir = int(tr.get("supertrend_dir") or 0)
    if st_dir > 0:
        ma_bull += 1
    elif st_dir < 0:
        ma_bear += 1
    cpos = tv.get("ichimoku_cloud_position")
    if cpos == "ABOVE_CLOUD":
        ma_bull += 1
    elif cpos == "BELOW_CLOUD":
        ma_bear += 1
    elif cpos == "IN_CLOUD":
        ma_neu += 1

    osc_bull = osc_neu = osc_bear = 0
    rsi14 = mo.get("rsi14")
    if rsi14 is not None:
        if rsi14 > 55.0:
            osc_bull += 1
        elif rsi14 < 45.0:
            osc_bear += 1
        else:
            osc_neu += 1
    m_hist = mo.get("macd_hist")
    if m_hist is not None:
        if m_hist > 0:
            osc_bull += 1
        elif m_hist < 0:
            osc_bear += 1
        else:
            osc_neu += 1
    sk, sd = mo.get("stoch_k"), mo.get("stoch_d")
    if sk is not None and sd is not None:
        if sk > sd and sk < 85.0:
            osc_bull += 1
        elif sk < sd and sk > 15.0:
            osc_bear += 1
        else:
            osc_neu += 1
    kk, kd = tv.get("kdj_k"), tv.get("kdj_d")
    if kk is not None and kd is not None:
        if kk > kd:
            osc_bull += 1
        elif kk < kd:
            osc_bear += 1
        else:
            osc_neu += 1
    adx14, pdi, mdi = tr.get("adx14"), tr.get("plus_di14"), tr.get("minus_di14")
    if adx14 is not None and pdi is not None and mdi is not None:
        if adx14 >= 20.0 and pdi > mdi:
            osc_bull += 1
        elif adx14 >= 20.0 and mdi > pdi:
            osc_bear += 1
        else:
            osc_neu += 1
    cci20 = tv.get("cci20")
    if cci20 is not None:
        if cci20 > 100.0:
            osc_bull += 1
        elif cci20 < -100.0:
            osc_bear += 1
        else:
            osc_neu += 1
    mfi14 = tv.get("mfi14")
    if mfi14 is not None:
        if mfi14 > 55.0:
            osc_bull += 1
        elif mfi14 < 45.0:
            osc_bear += 1
        else:
            osc_neu += 1
    cmf20 = tv.get("cmf20")
    if cmf20 is not None:
        if cmf20 > 0.05:
            osc_bull += 1
        elif cmf20 < -0.05:
            osc_bear += 1
        else:
            osc_neu += 1
    sqz_state = tv.get("ttm_squeeze_state")
    if sqz_state == "FIRED_UP":
        osc_bull += 1
    elif sqz_state == "FIRED_DOWN":
        osc_bear += 1
    elif sqz_state is not None:
        osc_neu += 1

    tot_bull = ma_bull + osc_bull
    tot_neu = ma_neu + osc_neu
    tot_bear = ma_bear + osc_bear

    return {
        "timeframe": timeframe,
        "available": True,
        "bars_count": len(bars),
        "as_of": str(bars[-1]["day"]),
        "close": round(last_c, price_decimals),
        "ma": {"bull": ma_bull, "neutral": ma_neu, "bear": ma_bear, "label_cn": _tally_label(ma_bull, ma_neu, ma_bear)},
        "oscillators": {
            "bull": osc_bull,
            "neutral": osc_neu,
            "bear": osc_bear,
            "label_cn": _tally_label(osc_bull, osc_neu, osc_bear),
        },
        "overall": {
            "bull": tot_bull,
            "neutral": tot_neu,
            "bear": tot_bear,
            "label_cn": _tally_label(tot_bull, tot_neu, tot_bear),
        },
        "snapshot": {
            "rsi14": rsi14,
            "macd_hist": m_hist,
            "adx14": adx14,
            "supertrend_dir": st_dir,
            "kdj_k": kk,
            "kdj_d": kd,
            "kdj_j": tv.get("kdj_j"),
            "cmf20": cmf20,
            "mfi14": mfi14,
            "ttm_squeeze_state": sqz_state,
            "ichimoku_cloud_position": cpos,
        },
    }


def compute_mtf_technicals_matrix(daily_bars: list[dict[str, Any]], price_decimals: int = 2) -> dict[str, Any]:
    """基于固定长度 HISTORY_BARS 的已收盘日线，计算 1D / 1W / 1M 多周期客观指标矩阵（跨 --days 窗口不变）。"""
    hist = daily_bars[-HISTORY_BARS:]
    w_bars = [w for w in aggregate_period_bars(hist, "1W") if w.get("complete", True)]
    m_bars = [m for m in aggregate_period_bars(hist, "1M") if m.get("complete", True)]
    return {
        "basis_bars": len(hist),
        "note": "多周期客观指标条件计数汇总（1D/1W/1M，周月线仅消费已完成周期），仅供结构对照，不代表上涨概率或买卖建议。",
        "timeframes": {
            "1D": summarize_timeframe_technicals(hist, "1D", price_decimals),
            "1W": summarize_timeframe_technicals(w_bars, "1W", price_decimals),
            "1M": summarize_timeframe_technicals(m_bars, "1M", price_decimals),
        },
    }


def export_enriched_bars(
    bars: list[dict[str, Any]],
    view_len: int | None = None,
    price_decimals: int = 2,
    ind_full: dict[str, Any] | None = None,
    kernel_smooth: list[float] | None = None,
    avwap_series: dict[str, list[float | None]] | None = None,
) -> list[dict[str, Any]]:
    """导出供交互看板使用的单周期全指标 K 线序列（零外部依赖渲染数据，写入 chart_data.json）。"""
    if not bars:
        return []
    ind = ind_full if ind_full is not None else compute_all_indicators(bars)
    ser = ind["series"]
    n = len(bars)
    k = n if view_len is None else min(n, max(1, view_len))
    off = n - k

    def _r(arr: list[Any], idx: int, d: int) -> float | None:
        if idx < 0 or idx >= len(arr) or arr[idx] is None:
            return None
        return round(float(arr[idx]), d)

    out: list[dict[str, Any]] = []
    for i in range(k):
        fi = off + i
        b = bars[fi]
        row: dict[str, Any] = {
            "idx": i,
            "day": str(b["day"]),
            "open": round(float(b["open"]), price_decimals),
            "high": round(float(b["high"]), price_decimals),
            "low": round(float(b["low"]), price_decimals),
            "close": round(float(b["close"]), price_decimals),
            "volume": round(float(b.get("volume") or 0.0), 2),
            "complete": bool(b.get("complete", True)),
            # 均线簇
            "ma20": _r(ser["sma"][20], fi, price_decimals),
            "ma60": _r(ser["sma"][60], fi, price_decimals),
            "ma120": _r(ser["sma"][120], fi, price_decimals),
            "ma250": _r(ser["sma"][250], fi, price_decimals),
            "ema20": _r(ser["ema"][20], fi, price_decimals),
            "ema50": _r(ser["ema"][50], fi, price_decimals),
            "ema200": _r(ser["ema"][200], fi, price_decimals),
            # 通道 / 趋势 / 云带 / VWAP
            "bb_u": _r(ser["bollinger"]["upper"], fi, price_decimals),
            "bb_m": _r(ser["bollinger"]["mid"], fi, price_decimals),
            "bb_l": _r(ser["bollinger"]["lower"], fi, price_decimals),
            "kc_u": _r(ser["keltner"]["upper"], fi, price_decimals),
            "kc_l": _r(ser["keltner"]["lower"], fi, price_decimals),
            "st_line": _r(ser["supertrend"]["line"], fi, price_decimals),
            "st_dir": int(ser["supertrend"]["direction"][fi]) if ser["supertrend"]["direction"][fi] is not None else None,
            "vwap20": _r(ser["vwap20"], fi, price_decimals),
            "ichi_t": _r(ser["ichimoku"]["tenkan"], fi, price_decimals),
            "ichi_k": _r(ser["ichimoku"]["kijun"], fi, price_decimals),
            "ichi_a": _r(ser["ichimoku"]["span_a"], fi, price_decimals),
            "ichi_b": _r(ser["ichimoku"]["span_b"], fi, price_decimals),
            # 副图震荡与量价
            "rsi14": _r(ser["rsi14"], fi, 2),
            "macd_dif": _r(ser["macd"]["macd"], fi, price_decimals + 1),
            "macd_dea": _r(ser["macd"]["signal"], fi, price_decimals + 1),
            "macd_hist": _r(ser["macd"]["hist"], fi, price_decimals + 1),
            "rvol20": _r(ser["rvol20"], fi, 2),
            "atr14": _r(ser["atr14"], fi, price_decimals + 1),
            "kdj_k": _r(ser["kdj"]["k"], fi, 2),
            "kdj_d": _r(ser["kdj"]["d"], fi, 2),
            "kdj_j": _r(ser["kdj"]["j"], fi, 2),
            "adx14": _r(ser["adx"]["adx"], fi, 2),
            "pdi14": _r(ser["adx"]["plus_di"], fi, 2),
            "mdi14": _r(ser["adx"]["minus_di"], fi, 2),
            "obv": _r(ser["obv"], fi, 0),
            "cmf20": _r(ser["cmf20"], fi, 4),
            "mfi14": _r(ser["mfi14"], fi, 2),
            "cci20": _r(ser["cci20"], fi, 2),
            "willr14": _r(ser["willr14"], fi, 2),
            "sqz_on": ser["ttm_squeeze"]["on"][fi],
            "sqz_mom": _r(ser["ttm_squeeze"]["momentum"], fi, price_decimals + 2),
        }
        if kernel_smooth is not None and i < len(kernel_smooth):
            row["kernel_smooth"] = round(float(kernel_smooth[i]), price_decimals)
        if avwap_series:
            for ak in ("ytd", "swing_high", "swing_low"):
                if ak in avwap_series:
                    row[f"avwap_{ak}"] = _r(avwap_series[ak], fi, price_decimals)
        out.append(row)
    return out
