from __future__ import annotations

import math
from typing import Any


def sma(values: list[float], n: int) -> list[float | None]:
    if n <= 0:
        raise ValueError("sma period must be positive")
    out: list[float | None] = [None] * len(values)
    running = 0.0
    for i, val in enumerate(values):
        running += float(val)
        if i >= n:
            running -= float(values[i - n])
        if i >= n - 1:
            out[i] = running / n
    return out


def ema(values: list[float], n: int) -> list[float | None]:
    if n <= 0:
        raise ValueError("ema period must be positive")
    out: list[float | None] = [None] * len(values)
    if len(values) < n:
        return out
    alpha = 2.0 / (n + 1.0)
    seed = sum(float(v) for v in values[:n]) / n
    out[n - 1] = seed
    prev = seed
    for i in range(n, len(values)):
        prev = alpha * float(values[i]) + (1.0 - alpha) * prev
        out[i] = prev
    return out


def atr_series(bars: list[dict[str, Any]], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(bars)
    if not bars:
        return out
    trs: list[float] = [float(bars[0]["high"]) - float(bars[0]["low"])]
    for i in range(1, len(bars)):
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        pc = float(bars[i - 1]["close"])
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(bars) <= period:
        for i in range(len(bars)):
            out[i] = sum(trs[: i + 1]) / (i + 1)
        return out
    # Wilder / TA-Lib 口径：首根K线没有前收盘，不计入初值；ATR 首值落在下标 period = mean(TR[1..period])
    first = sum(trs[1 : period + 1]) / period
    out[period] = first
    prev = first
    for i in range(period + 1, len(bars)):
        prev = (prev * (period - 1) + trs[i]) / period
        out[i] = prev
    return out


def atr_pct(bars: list[dict[str, Any]], n: int = 20) -> float:
    if len(bars) < 2:
        return 0.015
    window = min(n, len(bars) - 1)
    trs = []
    for prev, cur in zip(bars[-window - 1 : -1], bars[-window:]):
        pc = float(prev["close"])
        if pc <= 0:
            continue
        tr = max(
            float(cur["high"]) - float(cur["low"]),
            abs(float(cur["high"]) - pc),
            abs(float(cur["low"]) - pc),
        )
        trs.append(tr / pc)
    return sum(trs) / len(trs) if trs else 0.015


def rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        diff = float(closes[i]) - float(closes[i - 1])
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = (100.0 if avg_gain > 0 else 50.0) if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, len(closes)):
        diff = float(closes[i]) - float(closes[i - 1])
        gain = max(0.0, diff)
        loss = max(0.0, -diff)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            out[i] = 100.0 if avg_gain > 0 else 50.0
        else:
            rs = avg_gain / avg_loss
            out[i] = 100.0 - (100.0 / (1.0 + rs))
    return out


def macd(
    closes: list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> dict[str, list[float | None]]:
    n = len(closes)
    fast_ema = ema(closes, fast)
    slow_ema = ema(closes, slow)
    dif: list[float | None] = [None] * n
    valid_dif: list[float] = []
    valid_indices: list[int] = []
    for i in range(n):
        if fast_ema[i] is not None and slow_ema[i] is not None:
            val = float(fast_ema[i]) - float(slow_ema[i])
            dif[i] = val
            valid_dif.append(val)
            valid_indices.append(i)
    dea: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    if len(valid_dif) >= signal:
        sig_ema = ema(valid_dif, signal)
        for idx_pos, bar_i in enumerate(valid_indices):
            s_val = sig_ema[idx_pos]
            if s_val is not None and dif[bar_i] is not None:
                dea[bar_i] = s_val
                hist[bar_i] = float(dif[bar_i]) - s_val
    return {"macd": dif, "signal": dea, "hist": hist}


def stochastic(
    bars: list[dict[str, Any]],
    k_period: int = 14,
    k_smooth: int = 3,
    d_period: int = 3,
) -> dict[str, list[float | None]]:
    n = len(bars)
    raw_k: list[float] = []
    raw_idx: list[int] = []
    for i in range(n):
        if i < k_period - 1:
            continue
        window = bars[i - k_period + 1 : i + 1]
        hh = max(float(b["high"]) for b in window)
        ll = min(float(b["low"]) for b in window)
        c = float(bars[i]["close"])
        val = 50.0 if hh <= ll else max(0.0, min(100.0, (c - ll) / (hh - ll) * 100.0))
        raw_k.append(val)
        raw_idx.append(i)
    k_out: list[float | None] = [None] * n
    d_out: list[float | None] = [None] * n
    if len(raw_k) >= k_smooth:
        k_sma = sma(raw_k, k_smooth)
        valid_k: list[float] = []
        valid_k_idx: list[int] = []
        for pos, bar_i in enumerate(raw_idx):
            if k_sma[pos] is not None:
                k_out[bar_i] = k_sma[pos]
                valid_k.append(float(k_sma[pos]))
                valid_k_idx.append(bar_i)
        if len(valid_k) >= d_period:
            d_sma = sma(valid_k, d_period)
            for pos, bar_i in enumerate(valid_k_idx):
                if d_sma[pos] is not None:
                    d_out[bar_i] = d_sma[pos]
    return {"k": k_out, "d": d_out}


def bollinger_bands(
    closes: list[float],
    period: int = 20,
    num_std: float = 2.0,
) -> dict[str, list[float | None]]:
    n = len(closes)
    mid = sma(closes, period)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    bbw: list[float | None] = [None] * n
    pct_b: list[float | None] = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        if m is None or m <= 0:
            continue
        window = [float(x) for x in closes[i - period + 1 : i + 1]]
        variance = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(max(0.0, variance))
        u = m + num_std * sd
        l = m - num_std * sd
        upper[i] = u
        lower[i] = l
        bbw[i] = (u - l) / m
        pct_b[i] = 0.5 if u <= l else (float(closes[i]) - l) / (u - l)
    return {"mid": mid, "upper": upper, "lower": lower, "bbw": bbw, "pct_b": pct_b}


def bbw_percentile(bbw_series: list[float | None], window: int = 120) -> list[float | None]:
    n = len(bbw_series)
    out: list[float | None] = [None] * n
    for i in range(n):
        cur = bbw_series[i]
        if cur is None:
            continue
        start = max(0, i - window + 1)
        hist = [float(x) for x in bbw_series[start : i + 1] if x is not None]
        if len(hist) < 10:
            continue
        le_count = sum(1 for x in hist if x <= cur)
        out[i] = round(le_count / len(hist) * 100.0, 2)
    return out


def supertrend(
    bars: list[dict[str, Any]],
    period: int = 14,
    multiplier: float = 3.0,
) -> dict[str, list[Any]]:
    n = len(bars)
    atr_vals = atr_series(bars, period)
    st_line: list[float | None] = [None] * n
    direction: list[int | None] = [None] * n
    final_upper = 0.0
    final_lower = 0.0
    cur_dir = 1
    for i in range(n):
        a = atr_vals[i]
        if a is None:
            continue
        hl2 = (float(bars[i]["high"]) + float(bars[i]["low"])) / 2.0
        basic_upper = hl2 + multiplier * a
        basic_lower = hl2 - multiplier * a
        c = float(bars[i]["close"])
        if i == 0 or st_line[i - 1] is None:
            final_upper = basic_upper
            final_lower = basic_lower
            cur_dir = 1 if c >= hl2 else -1
        else:
            prev_c = float(bars[i - 1]["close"])
            if basic_upper < final_upper or prev_c > final_upper:
                final_upper = basic_upper
            if basic_lower > final_lower or prev_c < final_lower:
                final_lower = basic_lower
            if cur_dir == 1 and c < final_lower:
                cur_dir = -1
            elif cur_dir == -1 and c > final_upper:
                cur_dir = 1
        direction[i] = cur_dir
        st_line[i] = final_lower if cur_dir == 1 else final_upper
    return {"line": st_line, "direction": direction}


def adx(bars: list[dict[str, Any]], period: int = 14) -> dict[str, list[float | None]]:
    n = len(bars)
    adx_out: list[float | None] = [None] * n
    plus_di: list[float | None] = [None] * n
    minus_di: list[float | None] = [None] * n
    if n <= period:
        return {"adx": adx_out, "plus_di": plus_di, "minus_di": minus_di}
    trs: list[float] = [0.0] * n
    pdm: list[float] = [0.0] * n
    mdm: list[float] = [0.0] * n
    for i in range(1, n):
        h, l = float(bars[i]["high"]), float(bars[i]["low"])
        ph, pl, pc = float(bars[i - 1]["high"]), float(bars[i - 1]["low"]), float(bars[i - 1]["close"])
        trs[i] = max(h - l, abs(h - pc), abs(l - pc))
        up_move = h - ph
        down_move = pl - l
        pdm[i] = up_move if (up_move > down_move and up_move > 0) else 0.0
        mdm[i] = down_move if (down_move > up_move and down_move > 0) else 0.0

    sm_tr = sum(trs[1 : period + 1])
    sm_pdm = sum(pdm[1 : period + 1])
    sm_mdm = sum(mdm[1 : period + 1])
    dxs: list[tuple[int, float]] = []
    for i in range(period, n):
        if i > period:
            sm_tr = sm_tr - (sm_tr / period) + trs[i]
            sm_pdm = sm_pdm - (sm_pdm / period) + pdm[i]
            sm_mdm = sm_mdm - (sm_mdm / period) + mdm[i]
        pdi = 0.0 if sm_tr <= 0 else 100.0 * sm_pdm / sm_tr
        mdi = 0.0 if sm_tr <= 0 else 100.0 * sm_mdm / sm_tr
        plus_di[i] = pdi
        minus_di[i] = mdi
        denom = pdi + mdi
        dx = 0.0 if denom <= 0 else 100.0 * abs(pdi - mdi) / denom
        dxs.append((i, dx))
    if len(dxs) >= period:
        first_adx = sum(x[1] for x in dxs[:period]) / period
        adx_out[dxs[period - 1][0]] = first_adx
        prev_adx = first_adx
        for bar_i, dx_val in dxs[period:]:
            prev_adx = (prev_adx * (period - 1) + dx_val) / period
            adx_out[bar_i] = prev_adx
    return {"adx": adx_out, "plus_di": plus_di, "minus_di": minus_di}


def rvol(volumes: list[float], period: int = 20) -> list[float | None]:
    vol_ma = sma(volumes, period)
    out: list[float | None] = [None] * len(volumes)
    for i, (v, m) in enumerate(zip(volumes, vol_ma)):
        if m is not None and m > 0:
            out[i] = round(float(v) / m, 3)
    return out


def vwap_rolling(bars: list[dict[str, Any]], period: int = 20) -> list[float | None]:
    n = len(bars)
    out: list[float | None] = [None] * n
    for i in range(period - 1, n):
        sub = bars[i - period + 1 : i + 1]
        pv = 0.0
        vv = 0.0
        for b in sub:
            tp = (float(b["high"]) + float(b["low"]) + float(b["close"])) / 3.0
            vol = float(b.get("volume") or 0.0)
            pv += tp * vol
            vv += vol
        out[i] = pv / vv if vv > 0 else float(bars[i]["close"])
    return out


def obv(bars: list[dict[str, Any]]) -> list[float]:
    """能量潮 On-Balance Volume（与 TA-Lib OBV 逐点一致：首根取首日成交量）。"""
    n = len(bars)
    if n == 0:
        return []
    out: list[float] = [0.0] * n
    cur = float(bars[0].get("volume") or 0.0)
    out[0] = cur
    for i in range(1, n):
        c = float(bars[i]["close"])
        pc = float(bars[i - 1]["close"])
        v = float(bars[i].get("volume") or 0.0)
        if c > pc:
            cur += v
        elif c < pc:
            cur -= v
        out[i] = cur
    return out


def mfi(bars: list[dict[str, Any]], period: int = 14) -> list[float | None]:
    """资金流量指标 Money Flow Index（与 TA-Lib MFI 逐点一致，首值落在下标 period）。"""
    n = len(bars)
    out: list[float | None] = [None] * n
    if n <= period or period <= 0:
        return out
    tps = [(float(b["high"]) + float(b["low"]) + float(b["close"])) / 3.0 for b in bars]
    pos_mf = [0.0] * n
    neg_mf = [0.0] * n
    for i in range(1, n):
        rmf = tps[i] * float(bars[i].get("volume") or 0.0)
        if tps[i] > tps[i - 1]:
            pos_mf[i] = rmf
        elif tps[i] < tps[i - 1]:
            neg_mf[i] = rmf
    sum_pos = sum(pos_mf[1 : period + 1])
    sum_neg = sum(neg_mf[1 : period + 1])
    for i in range(period, n):
        if i > period:
            sum_pos += pos_mf[i] - pos_mf[i - period]
            sum_neg += neg_mf[i] - neg_mf[i - period]
        total = sum_pos + sum_neg
        out[i] = 0.0 if total < 1e-12 else (100.0 * sum_pos / total)
    return out


def cmf(bars: list[dict[str, Any]], period: int = 20) -> list[float | None]:
    """蔡金资金流 Chaikin Money Flow（[-1, 1]，首值落在下标 period - 1）。"""
    n = len(bars)
    out: list[float | None] = [None] * n
    if n < period or period <= 0:
        return out
    mfv = [0.0] * n
    vols = [0.0] * n
    for i, b in enumerate(bars):
        h, l, c = float(b["high"]), float(b["low"]), float(b["close"])
        v = float(b.get("volume") or 0.0)
        vols[i] = v
        mfm = 0.0 if h <= l else ((c - l) - (h - c)) / (h - l)
        mfv[i] = mfm * v
    s_mfv = sum(mfv[:period])
    s_vol = sum(vols[:period])
    for i in range(period - 1, n):
        if i >= period:
            s_mfv += mfv[i] - mfv[i - period]
            s_vol += vols[i] - vols[i - period]
        out[i] = 0.0 if s_vol <= 0 else (s_mfv / s_vol)
    return out


def kdj(bars: list[dict[str, Any]], n_period: int = 9, m1: int = 3, m2: int = 3) -> dict[str, list[float | None]]:
    """经典 A/港股 KDJ(9, 3, 3)（单边因果递推，K/D 初值 50，J = 3K - 2D）。"""
    n = len(bars)
    k_out: list[float | None] = [None] * n
    d_out: list[float | None] = [None] * n
    j_out: list[float | None] = [None] * n
    if n < n_period or n_period <= 0:
        return {"k": k_out, "d": d_out, "j": j_out}
    k_val = 50.0
    d_val = 50.0
    for i in range(n_period - 1, n):
        win = bars[i - n_period + 1 : i + 1]
        hh = max(float(b["high"]) for b in win)
        ll = min(float(b["low"]) for b in win)
        c = float(bars[i]["close"])
        rsv = 50.0 if hh <= ll else max(0.0, min(100.0, (c - ll) / (hh - ll) * 100.0))
        k_val = ((m1 - 1) * k_val + rsv) / m1
        d_val = ((m2 - 1) * d_val + k_val) / m2
        k_out[i] = k_val
        d_out[i] = d_val
        j_out[i] = 3.0 * k_val - 2.0 * d_val
    return {"k": k_out, "d": d_out, "j": j_out}


def cci(bars: list[dict[str, Any]], period: int = 20) -> list[float | None]:
    """顺势指标 Commodity Channel Index（与 TA-Lib CCI 逐点一致）。"""
    n = len(bars)
    out: list[float | None] = [None] * n
    if n < period or period <= 0:
        return out
    tps = [(float(b["high"]) + float(b["low"]) + float(b["close"])) / 3.0 for b in bars]
    for i in range(period - 1, n):
        win = tps[i - period + 1 : i + 1]
        ma = sum(win) / period
        md = sum(abs(x - ma) for x in win) / period
        out[i] = 0.0 if md <= 1e-12 else (tps[i] - ma) / (0.015 * md)
    return out


def williams_r(bars: list[dict[str, Any]], period: int = 14) -> list[float | None]:
    """威廉指标 Williams %R（与 TA-Lib WILLR 逐点一致，范围 [-100, 0]）。"""
    n = len(bars)
    out: list[float | None] = [None] * n
    if n < period or period <= 0:
        return out
    for i in range(period - 1, n):
        win = bars[i - period + 1 : i + 1]
        hh = max(float(b["high"]) for b in win)
        ll = min(float(b["low"]) for b in win)
        c = float(bars[i]["close"])
        out[i] = 0.0 if hh <= ll else -100.0 * (hh - c) / (hh - ll)
    return out


def keltner_channels(
    bars: list[dict[str, Any]],
    ema_period: int = 20,
    atr_period: int = 14,
    mult: float = 1.5,
) -> dict[str, list[float | None]]:
    """肯特纳通道 Keltner Channels（中轨 EMA20，上下轨 ± mult * ATR14）。"""
    n = len(bars)
    closes = [float(b["close"]) for b in bars]
    mid = ema(closes, ema_period)
    a_vals = atr_series(bars, atr_period)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    for i in range(n):
        if mid[i] is not None and a_vals[i] is not None:
            upper[i] = float(mid[i]) + mult * float(a_vals[i])
            lower[i] = float(mid[i]) - mult * float(a_vals[i])
    return {"upper": upper, "mid": mid, "lower": lower}


def ttm_squeeze(
    bars: list[dict[str, Any]],
    bb_period: int = 20,
    bb_std: float = 2.0,
    kc_period: int = 20,
    kc_atr_period: int = 14,
    kc_mult: float = 1.5,
) -> dict[str, list[Any]]:
    """TTM Squeeze（布林带完全缩入肯特纳通道内部判定真实压缩，线性回归动量判定释放方向，严格单边因果）。"""
    n = len(bars)
    closes = [float(b["close"]) for b in bars]
    bb = bollinger_bands(closes, bb_period, bb_std)
    kc = keltner_channels(bars, kc_period, kc_atr_period, kc_mult)
    sma_bb = bb["mid"]

    on_out: list[bool | None] = [None] * n
    mom_out: list[float | None] = [None] * n
    state_out: list[str | None] = [None] * n
    deltas: list[float | None] = [None] * n

    for i in range(bb_period - 1, n):
        win = bars[i - bb_period + 1 : i + 1]
        hh = max(float(b["high"]) for b in win)
        ll = min(float(b["low"]) for b in win)
        if sma_bb[i] is not None:
            donchian_mid = (hh + ll) / 2.0
            deltas[i] = closes[i] - (donchian_mid + float(sma_bb[i])) / 2.0

    # Precompute OLS regression weights at x = L - 1 for window length L = bb_period
    L = bb_period
    mx = (L - 1) / 2.0
    sxx = sum((x - mx) ** 2 for x in range(L))
    for i in range(n):
        if (
            bb["upper"][i] is not None
            and bb["lower"][i] is not None
            and kc["upper"][i] is not None
            and kc["lower"][i] is not None
        ):
            on_out[i] = bool(float(bb["lower"][i]) > float(kc["lower"][i]) and float(bb["upper"][i]) < float(kc["upper"][i]))
        if i >= 2 * L - 2 and sxx > 0:
            sub = deltas[i - L + 1 : i + 1]
            if all(v is not None for v in sub):
                ys = [float(v) for v in sub]
                my = sum(ys) / L
                slope = sum((x - mx) * (y - my) for x, y in enumerate(ys)) / sxx
                mom_out[i] = my + slope * (L - 1 - mx)
        if on_out[i] is not None:
            prev_on = on_out[i - 1] if i > 0 else False
            if on_out[i]:
                state_out[i] = "SQUEEZE_ON"
            elif prev_on:
                m_val = mom_out[i] if mom_out[i] is not None else 0.0
                state_out[i] = "FIRED_UP" if m_val > 0 else ("FIRED_DOWN" if m_val < 0 else "FIRED_FLAT")
            else:
                state_out[i] = "OFF"
    return {"on": on_out, "momentum": mom_out, "state": state_out}


def ichimoku(
    bars: list[dict[str, Any]],
    tenkan_period: int = 9,
    kijun_period: int = 26,
    senkou_b_period: int = 52,
    displacement: int = 26,
) -> dict[str, list[float | None]]:
    """严格因果一目均衡表 Ichimoku Cloud：
    - span_a[t] / span_b[t] 为 t 时刻当前云带值（取自 t - displacement 时刻的先行计算），绝不使用未来 K 线；
    - span_a_lead[t] / span_b_lead[t] 为 t 时刻向前推演 displacement 根的先行云带值（只供右侧图表展示）。
    """
    n = len(bars)
    tenkan: list[float | None] = [None] * n
    kijun: list[float | None] = [None] * n
    span_a_lead: list[float | None] = [None] * n
    span_b_lead: list[float | None] = [None] * n
    span_a: list[float | None] = [None] * n
    span_b: list[float | None] = [None] * n

    def _mid_hl(end_i: int, length: int) -> float:
        sub = bars[end_i - length + 1 : end_i + 1]
        return (max(float(b["high"]) for b in sub) + min(float(b["low"]) for b in sub)) / 2.0

    for i in range(n):
        if i >= tenkan_period - 1:
            tenkan[i] = _mid_hl(i, tenkan_period)
        if i >= kijun_period - 1:
            kijun[i] = _mid_hl(i, kijun_period)
        if tenkan[i] is not None and kijun[i] is not None:
            span_a_lead[i] = (float(tenkan[i]) + float(kijun[i])) / 2.0
        if i >= senkou_b_period - 1:
            span_b_lead[i] = _mid_hl(i, senkou_b_period)
        if i >= displacement:
            span_a[i] = span_a_lead[i - displacement]
            span_b[i] = span_b_lead[i - displacement]
    return {
        "tenkan": tenkan,
        "kijun": kijun,
        "span_a": span_a,
        "span_b": span_b,
        "span_a_lead": span_a_lead,
        "span_b_lead": span_b_lead,
    }


def anchored_vwap(bars: list[dict[str, Any]], anchor_idx: int) -> list[float | None]:
    """锚定成交量加权均价 Anchored VWAP（自 anchor_idx 起累计，之前为 None，严格因果）。"""
    n = len(bars)
    out: list[float | None] = [None] * n
    if not bars or anchor_idx < 0 or anchor_idx >= n:
        return out
    pv = 0.0
    vv = 0.0
    for i in range(anchor_idx, n):
        b = bars[i]
        tp = (float(b["high"]) + float(b["low"]) + float(b["close"])) / 3.0
        vol = float(b.get("volume") or 0.0)
        pv += tp * vol
        vv += vol
        out[i] = pv / vv if vv > 0 else float(b["close"])
    return out


def compute_auto_avwaps(
    bars: list[dict[str, Any]],
    confirmed_pivots: list[dict[str, Any]],
    price_decimals: int = 2,
) -> dict[str, Any]:
    """自动计算三条结构锚定 VWAP：年初 YTD、最近已确认波段高点、最近已确认波段低点。"""
    if not bars:
        return {"snapshot": {}, "series": {}}
    day_to_idx = {str(b["day"]): i for i, b in enumerate(bars)}
    last_year = str(bars[-1]["day"])[:4]
    ytd_idx = next((i for i, b in enumerate(bars) if str(b["day"])[:4] == last_year), 0)

    highs = [p for p in confirmed_pivots if p.get("confirmed") and p.get("kind") == "H" and str(p.get("day")) in day_to_idx]
    lows = [p for p in confirmed_pivots if p.get("confirmed") and p.get("kind") == "L" and str(p.get("day")) in day_to_idx]

    anchors: dict[str, int | None] = {
        "ytd": ytd_idx,
        "swing_high": day_to_idx[str(highs[-1]["day"])] if highs else None,
        "swing_low": day_to_idx[str(lows[-1]["day"])] if lows else None,
    }
    snap: dict[str, Any] = {}
    ser: dict[str, list[float | None]] = {}
    for key, idx in anchors.items():
        if idx is None:
            snap[key] = None
            ser[key] = [None] * len(bars)
        else:
            vals = anchored_vwap(bars, idx)
            ser[key] = vals
            last_v = vals[-1]
            snap[key] = {
                "anchor_day": str(bars[idx]["day"]),
                "price": round(float(last_v), price_decimals) if last_v is not None else None,
            }
    return {"snapshot": snap, "series": ser}


def compute_pivot_points(bars: list[dict[str, Any]], price_decimals: int = 2) -> dict[str, Any]:
    """按上一完整周与上一完整月（严格排除未完成当周/当月）计算标准与斐波那契枢轴点（Classic & Fibonacci Pivot Points）。"""
    from datetime import datetime

    def _levels_from_hlc(h: float, l: float, c: float, ref_day: str) -> dict[str, Any]:
        p = (h + l + c) / 3.0
        rng = h - l
        return {
            "period_end_day": ref_day,
            "classic": {
                "p": round(p, price_decimals),
                "r1": round(2.0 * p - l, price_decimals),
                "r2": round(p + rng, price_decimals),
                "r3": round(h + 2.0 * (p - l), price_decimals),
                "s1": round(2.0 * p - h, price_decimals),
                "s2": round(p - rng, price_decimals),
                "s3": round(l - 2.0 * (h - p), price_decimals),
            },
            "fibonacci": {
                "p": round(p, price_decimals),
                "r1": round(p + 0.382 * rng, price_decimals),
                "r2": round(p + 0.618 * rng, price_decimals),
                "r3": round(p + 1.000 * rng, price_decimals),
                "s1": round(p - 0.382 * rng, price_decimals),
                "s2": round(p - 0.618 * rng, price_decimals),
                "s3": round(p - 1.000 * rng, price_decimals),
            },
        }

    weekly_buckets: dict[tuple[int, int], list[dict[str, Any]]] = {}
    monthly_buckets: dict[str, list[dict[str, Any]]] = {}
    for b in bars:
        if not b.get("complete", True):
            continue
        ds = str(b["day"])[:10]
        dt = datetime.strptime(ds, "%Y-%m-%d").date()
        iso_y, iso_w, _ = dt.isocalendar()
        weekly_buckets.setdefault((iso_y, iso_w), []).append(b)
        monthly_buckets.setdefault(ds[:7], []).append(b)

    w_keys = sorted(weekly_buckets)
    m_keys = sorted(monthly_buckets)
    weekly_piv = None
    if len(w_keys) >= 2:
        prev_w = weekly_buckets[w_keys[-2]]
        weekly_piv = _levels_from_hlc(
            max(float(x["high"]) for x in prev_w),
            min(float(x["low"]) for x in prev_w),
            float(prev_w[-1]["close"]),
            str(prev_w[-1]["day"]),
        )
    monthly_piv = None
    if len(m_keys) >= 2:
        prev_m = monthly_buckets[m_keys[-2]]
        monthly_piv = _levels_from_hlc(
            max(float(x["high"]) for x in prev_m),
            min(float(x["low"]) for x in prev_m),
            float(prev_m[-1]["close"]),
            str(prev_m[-1]["day"]),
        )
    return {"weekly": weekly_piv, "monthly": monthly_piv}


def _rank_list(vals: list[float]) -> list[float]:
    indexed = sorted(enumerate(vals), key=lambda x: x[1])
    ranks = [0.0] * len(vals)
    i = 0
    n = len(indexed)
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def price_volume_rank_corr(closes: list[float], volumes: list[float], window: int = 20) -> list[float | None]:
    """Qlib 风格量价秩相关系数 Spearman Rank Corr(Close, log(1 + Volume))。"""
    n = len(closes)
    out: list[float | None] = [None] * n
    for i in range(window - 1, n):
        c_win = [float(x) for x in closes[i - window + 1 : i + 1]]
        v_win = [math.log1p(max(0.0, float(x))) for x in volumes[i - window + 1 : i + 1]]
        rc = _rank_list(c_win)
        rv = _rank_list(v_win)
        mc = sum(rc) / window
        mv = sum(rv) / window
        num = sum((a - mc) * (b - mv) for a, b in zip(rc, rv))
        den_c = math.sqrt(sum((a - mc) ** 2 for a in rc))
        den_v = math.sqrt(sum((b - mv) ** 2 for b in rv))
        out[i] = 0.0 if (den_c * den_v == 0) else round(num / (den_c * den_v), 4)
    return out


def compute_qlib_orthogonal_factors(
    bars: list[dict[str, Any]],
    atr_vals: list[float | None],
    vwap20_vals: list[float | None] | None = None,
) -> dict[str, Any]:
    """提取 Qlib Alpha158 风格量价特征与多 K 线 VPA 供需衰竭因子：实体占比、影线偏度、量价秩相关、ATR 归一化动量、历史波动率比值、VWAP 偏离度与缩量回踩/放量派发识别。"""
    if not bars:
        return {}
    closes = [float(b["close"]) for b in bars]
    volumes = [float(b.get("volume") or 0.0) for b in bars]
    last = bars[-1]
    o, h, l, c = float(last["open"]), float(last["high"]), float(last["low"]), float(last["close"])
    rng = max(1e-9, h - l)
    body_ratio = abs(c - o) / rng
    close_in_range = (c - l) / rng
    upper_wick = (h - max(o, c)) / rng
    lower_wick = (min(o, c) - l) / rng
    wick_skew = round(lower_wick - upper_wick, 4)

    pv_corr_series = price_volume_rank_corr(closes, volumes, window=20)
    pv_corr = pv_corr_series[-1] if pv_corr_series[-1] is not None else 0.0

    atr_last = float(atr_vals[-1]) if (atr_vals and atr_vals[-1]) else max(1e-6, h - l)
    prev_c = closes[-2] if len(closes) >= 2 else o
    rv_vals = rvol(volumes, 20)
    rv_last = float(rv_vals[-1]) if (rv_vals and rv_vals[-1] is not None) else 1.0
    effort_vs_result = ((c - prev_c) / max(1e-6, atr_last)) / max(0.25, rv_last)
    mom10 = (c - closes[-11]) / (atr_last * math.sqrt(10)) if len(closes) >= 11 and atr_last > 0 else 0.0

    vwap_last = float(vwap20_vals[-1]) if (vwap20_vals and vwap20_vals[-1] is not None) else c
    vwap_dev_atr = (c - vwap_last) / max(1e-6, atr_last)

    # VPA 多 K 线供需结构：
    # 1) 缩量回踩测试企稳 (vpa_pullback_dryup)：近 10 日高点回落但未破近 10 日低点，近 3 日量能萎缩且最新 K 线具备下影/中上半区收盘承接
    win10 = bars[-min(10, len(bars)) :]
    hi10 = max(float(b["high"]) for b in win10)
    lo10 = min(float(b["low"]) for b in win10)
    recent_rvs = [float(x) for x in rv_vals[-3:] if x is not None]
    vpa_pullback_dryup = bool(
        len(recent_rvs) == 3
        and c <= hi10 - 0.5 * atr_last
        and c > lo10
        and (sum(recent_rvs) / 3.0 <= 0.85 or (recent_rvs[2] <= recent_rvs[1] <= recent_rvs[0] and recent_rvs[2] <= 0.90))
        and (close_in_range >= 0.45 or lower_wick >= 0.35)
    )
    # 2) 高位放量上冲派发 (vpa_upthrust_distribution / UTAD)：近 20 日高位放量上冲但收盘落入日内下半区或留长上影
    win20 = bars[-min(20, len(bars)) :]
    hi20 = max(float(b["high"]) for b in win20)
    lo20 = min(float(b["low"]) for b in win20)
    high_rank20 = 0.5 if hi20 <= lo20 else (h - lo20) / max(1e-9, hi20 - lo20)
    vpa_upthrust_distribution = bool(
        high_rank20 >= 0.85 and rv_last >= 1.60 and (close_in_range <= 0.42 or upper_wick >= 0.45)
    )

    # HV20 / HV60 ratio
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0 and closes[i] > 0]
    hv20 = math.sqrt(sum(r * r for r in rets[-20:]) / max(1, len(rets[-20:]))) * math.sqrt(252) if rets else 0.2
    hv60 = math.sqrt(sum(r * r for r in rets[-60:]) / max(1, len(rets[-60:]))) * math.sqrt(252) if rets else 0.2
    hv_ratio = round(hv20 / hv60, 3) if hv60 > 0 else 1.0

    return {
        "close_in_range": round(close_in_range, 4),
        "body_to_range": round(body_ratio, 4),
        "upper_wick_ratio": round(upper_wick, 4),
        "lower_wick_ratio": round(lower_wick, 4),
        "wick_skewness": wick_skew,
        "effort_vs_result": round(effort_vs_result, 4),
        "corr_close_logvol_20d": pv_corr,
        "atr_norm_momentum_10d": round(mom10, 4),
        "hv20_annualized": round(hv20, 4),
        "hv60_annualized": round(hv60, 4),
        "hv_ratio_20_60": hv_ratio,
        "vwap20_deviation_atr": round(vwap_dev_atr, 4),
        "vpa_pullback_dryup": vpa_pullback_dryup,
        "vpa_upthrust_distribution": vpa_upthrust_distribution,
    }


def compute_all_indicators(bars: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [float(b["close"]) for b in bars]
    volumes = [float(b.get("volume") or 0.0) for b in bars]

    sma_map = {n: sma(closes, n) for n in (20, 60, 120, 250)}
    ema_map = {n: ema(closes, n) for n in (20, 50, 60, 120, 200, 250)}
    atr14 = atr_series(bars, 14)
    rsi14 = rsi(closes, 14)
    macd_res = macd(closes, 12, 26, 9)
    stoch_res = stochastic(bars, 14, 3, 3)
    bb_res = bollinger_bands(closes, 20, 2.0)
    bbw_pct = bbw_percentile(bb_res["bbw"], 120)
    st_res = supertrend(bars, 14, 3.0)
    adx_res = adx(bars, 14)
    rvol20 = rvol(volumes, 20)
    vwap20 = vwap_rolling(bars, 20)
    obv_vals = obv(bars)
    mfi14 = mfi(bars, 14)
    cmf20 = cmf(bars, 20)
    kdj_res = kdj(bars, 9, 3, 3)
    cci20 = cci(bars, 20)
    willr14 = williams_r(bars, 14)
    kc_res = keltner_channels(bars, 20, 14, 1.5)
    sqz_res = ttm_squeeze(bars, 20, 2.0, 20, 14, 1.5)
    ichi_res = ichimoku(bars, 9, 26, 52, 26)
    qlib_factors = compute_qlib_orthogonal_factors(bars, atr14, vwap20)

    def _last(arr: list[Any], digits: int = 2) -> float | None:
        if not arr or arr[-1] is None:
            return None
        return round(float(arr[-1]), digits)

    # 快照直接参与风控与策略判断（(收盘-EMA20)/ATR、收盘与布林带/均线比较），价格类字段按价格量级保留小数：
    # d = max(2, ceil(4 - log10(价格)))，舍入误差 ≤ 0.5×10^-d，相对 ATR（下限 0.5% 价格）约 1% 以内。
    # 价格 ≥ 100 时仍为 2 位；1 元左右的 ETF 为 4 位，避免 EMA20 被舍入 0.005 而使偏离度误差达到 0.3 个 ATR。
    last_close = closes[-1] if closes else 0.0
    px = max(2, math.ceil(4 - math.log10(last_close))) if last_close > 0 else 2
    rvol_last = _last(rvol20, 2)
    piv_pts = compute_pivot_points(bars, price_decimals=px)

    sa_last = ichi_res["span_a"][-1] if ichi_res["span_a"] else None
    sb_last = ichi_res["span_b"][-1] if ichi_res["span_b"] else None
    if sa_last is not None and sb_last is not None:
        cloud_hi, cloud_lo = max(float(sa_last), float(sb_last)), min(float(sa_last), float(sb_last))
        cloud_pos = "ABOVE_CLOUD" if last_close > cloud_hi else ("BELOW_CLOUD" if last_close < cloud_lo else "IN_CLOUD")
    else:
        cloud_pos = None

    return {
        "series": {
            "sma": sma_map,
            "ema": ema_map,
            "atr14": atr14,
            "rsi14": rsi14,
            "macd": macd_res,
            "stoch": stoch_res,
            "bollinger": bb_res,
            "bbw_percentile": bbw_pct,
            "supertrend": st_res,
            "adx": adx_res,
            "rvol20": rvol20,
            "vwap20": vwap20,
            "obv": obv_vals,
            "mfi14": mfi14,
            "cmf20": cmf20,
            "kdj": kdj_res,
            "cci20": cci20,
            "willr14": willr14,
            "keltner": kc_res,
            "ttm_squeeze": sqz_res,
            "ichimoku": ichi_res,
        },
        "snapshot": {
            "trend": {
                "sma20": _last(sma_map[20], px),
                "sma60": _last(sma_map[60], px),
                "sma120": _last(sma_map[120], px),
                "sma250": _last(sma_map[250], px),
                "ema20": _last(ema_map[20], px),
                "ema50": _last(ema_map[50], px),
                "ema60": _last(ema_map[60], px),
                "ema200": _last(ema_map[200], px),
                "vwap20": _last(vwap20, px),
                "supertrend_line": _last(st_res["line"], px),
                "supertrend_dir": int(st_res["direction"][-1]) if st_res["direction"] and st_res["direction"][-1] is not None else 0,
                "adx14": _last(adx_res["adx"]),
                "plus_di14": _last(adx_res["plus_di"]),
                "minus_di14": _last(adx_res["minus_di"]),
            },
            "momentum": {
                "rsi14": _last(rsi14),
                # 前一根 RSI14：普通指标，供读取方判断 RSI 是否拐头（rsi14 > rsi14_prev）
                "rsi14_prev": round(float(rsi14[-2]), 2) if len(rsi14) >= 2 and rsi14[-2] is not None else None,
                "macd_dif": _last(macd_res["macd"], px + 1),
                "macd_dea": _last(macd_res["signal"], px + 1),
                "macd_hist": _last(macd_res["hist"], px + 1),
                "stoch_k": _last(stoch_res["k"]),
                "stoch_d": _last(stoch_res["d"]),
                # 成交量为 0（如停牌复牌前的零成交）时 RVOL 就是 0，不能被 `or` 当成缺失改写成 1.0
                "rvol20": 1.0 if rvol_last is None else rvol_last,
            },
            "volatility": {
                "atr14": _last(atr14, px + 1),
                "atr20_pct": round(atr_pct(bars, 20) * 100.0, 2),
                "bb_upper": _last(bb_res["upper"], px),
                "bb_mid": _last(bb_res["mid"], px),
                "bb_lower": _last(bb_res["lower"], px),
                "bbw": _last(bb_res["bbw"], 4),
                "bbw_percentile_120": _last(bbw_pct),
            },
            "qlib_factors": qlib_factors,
            "tv_indicators": {
                "obv": _last(obv_vals, 2),
                "mfi14": _last(mfi14, 2),
                "cmf20": _last(cmf20, 4),
                "kdj_k": _last(kdj_res["k"], 2),
                "kdj_d": _last(kdj_res["d"], 2),
                "kdj_j": _last(kdj_res["j"], 2),
                "cci20": _last(cci20, 2),
                "willr14": _last(willr14, 2),
                "kc_upper": _last(kc_res["upper"], px),
                "kc_mid": _last(kc_res["mid"], px),
                "kc_lower": _last(kc_res["lower"], px),
                "ttm_squeeze_on": sqz_res["on"][-1] if sqz_res["on"] else None,
                "ttm_squeeze_state": sqz_res["state"][-1] if sqz_res["state"] else None,
                "ttm_squeeze_momentum": _last(sqz_res["momentum"], px + 2),
                "ichimoku_tenkan": _last(ichi_res["tenkan"], px),
                "ichimoku_kijun": _last(ichi_res["kijun"], px),
                "ichimoku_span_a": _last(ichi_res["span_a"], px),
                "ichimoku_span_b": _last(ichi_res["span_b"], px),
                "ichimoku_cloud_position": cloud_pos,
                "pivot_points": piv_pts,
            },
        },
    }
