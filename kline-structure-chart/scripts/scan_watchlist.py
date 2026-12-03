#!/usr/bin/env python3
"""多标的 Watchlist 批量扫描器、条件筛选器 (Screener) 与离线多图工作台（支持 100+ 股票池）。

特点：
1. 同市场大盘基准与 VIX 缓存共享：扫描 100 只同市场标的时，基准指数只拉取一次，大幅降低请求数并防限流；
2. 并发限流 + 单标的故障隔离：单个标的取数失败或历史不足记入 errors，不中断整批扫描；
3. 零外部依赖单文件 HTML 工作台（watchlist_workbench.html）：内置实时多条件筛选、列排序、火花线走势与 2×2 四宫格归一化对比，体积远低于 Cloudflare Worker 1MB 上限；
4. 严格遵守数据真实性、去预测化与算图分离铁律：不输出概率或胜率，所有数字 100% 出自确定性脚本。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

from analysis import analyze_bundle
from analyze_and_forecast import run_pipeline
from contract_v6 import SCHEMA_VERSION, artifact_files, build_result
from contracts import AnalysisRequest, InsufficientHistoryError, sanitize_filename
from data_gateway import load_bundle
from market_rules import price_decimals, round_to_tick
from render_html import _safe_json_for_script
from structure import compute_structure_layer


def parse_symbols(symbols_arg: str | None, symbols_file: Path | None) -> list[str]:
    raw: list[str] = []
    if symbols_arg:
        raw.extend(tok.strip() for tok in symbols_arg.replace(";", ",").split(","))
    if symbols_file:
        for line in symbols_file.read_text(encoding="utf-8").splitlines():
            clean = line.split("#", 1)[0].strip()
            if clean:
                raw.extend(tok.strip() for tok in clean.replace(";", ",").split(","))
    seen: set[str] = set()
    out: list[str] = []
    for sym in raw:
        if sym and sym.upper() not in seen:
            seen.add(sym.upper())
            out.append(sym.upper())
    return out


def _extract_screener_row(result: dict[str, Any], sparkline: list[float], chart_href: str | None = None) -> dict[str, Any]:
    meta = result["meta"]
    v = result["verdict"]
    mc = result["market_context"]
    st = result["structure"]
    ind = result["indicators"]
    tv = ind.get("tv_indicators") or {}
    mtf_t = ind.get("mtf_technicals") or {}
    sc = result["scenarios"]
    pl = (result["plan"] or {}).get("long") or {}
    return {
        "symbol": meta["symbol"],
        "name": meta["name"],
        "market": meta["market"],
        "asset_type": meta["asset_type"],
        "as_of": meta["as_of"],
        "close": st["last_close"],
        "price_decimals": meta.get("price_decimals", 2),
        "quality_status": result["quality"]["status"],
        "rule_score": v["rule_score"],
        "rating_cn": v["rating_cn"],
        "action": v["action"],
        "action_cn": v["action_cn"],
        "risk_veto": bool(v["risk_veto"]),
        "veto_codes": list(v.get("veto_codes") or []),
        "regime": (st.get("regime") or {}).get("regime"),
        "regime_label_cn": (st.get("regime") or {}).get("label_cn"),
        "rs_vs_index": mc.get("relative_strength_vs_index"),
        "rsi14": (ind.get("momentum") or {}).get("rsi14"),
        "rvol20": (ind.get("momentum") or {}).get("rvol20"),
        "kdj_j": tv.get("kdj_j"),
        "cmf20": tv.get("cmf20"),
        "ttm_squeeze_state": tv.get("ttm_squeeze_state"),
        "ichimoku_cloud_position": tv.get("ichimoku_cloud_position"),
        "mtf_1d_label": (mtf_t.get("1D") or {}).get("label_cn") if isinstance(mtf_t.get("1D"), dict) else None,
        "mtf_1w_label": (mtf_t.get("1W") or {}).get("label_cn") if isinstance(mtf_t.get("1W"), dict) else None,
        "active_scenarios": [s["name"] for s in (sc.get("active") or []) if s.get("status") == "ACTIVE"][:3],
        "choch": [c["type"] for c in ((st.get("smc") or {}).get("choch") or [])],
        "breakout_price": (sc.get("breakout_level") or {}).get("price"),
        "breakdown_price": (sc.get("breakdown_level") or {}).get("price"),
        "stop_loss": pl.get("stop_loss_barrier"),
        "tp1": pl.get("take_profit_1"),
        "rr_ratio": pl.get("risk_reward_ratio"),
        "sparkline": sparkline,
        "chart_href": chart_href,
    }


def render_watchlist_workbench_html(payload: dict[str, Any], output_path: Path) -> Path:
    safe_json = _safe_json_for_script(payload)
    title_str = html.escape(f"Watchlist 多标的看盘与筛选工作台 ({len(payload.get('items') or [])} 只标的)")
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{title_str}</title>
<style>
:root {{ --bg:#0b0f17; --panel:#111827; --card:#161f30; --border:#263248; --text:#eef2f8; --muted:#94a3b8; --accent:#38bdf8; --up:#f24444; --dn:#10bc84; --warn:#facc15; }}
* {{ box-sizing:border-box; margin:0; padding:0; }}
body {{ background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; padding:14px; max-width:1760px; margin:0 auto; font-size:13px; }}
.top {{ background:var(--panel); border:1px solid var(--border); border-left:4px solid var(--accent); border-radius:8px; padding:12px 16px; margin-bottom:12px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; }}
.filters {{ background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:10px 12px; margin-bottom:12px; display:flex; flex-wrap:wrap; gap:8px; align-items:center; }}
.filters input, .filters select {{ background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:6px; padding:5px 9px; font-size:12px; }}
.filters label {{ display:inline-flex; align-items:center; gap:5px; font-size:12px; cursor:pointer; }}
.layout {{ display:grid; grid-template-columns:minmax(0, 1.85fr) minmax(340px, 1fr); gap:12px; align-items:start; }}
@media(max-width:1180px){{ .layout {{ grid-template-columns:1fr; }} }}
.panel {{ background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:10px; overflow:hidden; }}
.tbl-wrap {{ max-height:680px; overflow:auto; }}
table {{ width:100%; border-collapse:collapse; font-size:12px; }}
th, td {{ padding:6px 8px; border-bottom:1px solid var(--border); text-align:left; white-space:nowrap; }}
th {{ background:var(--card); position:sticky; top:0; cursor:pointer; color:var(--muted); user-select:none; z-index:5; }}
th:hover {{ color:var(--accent); }}
tbody tr:hover {{ background:rgba(56,189,248,0.10); }}
.pill {{ display:inline-block; padding:2px 6px; border-radius:999px; font-size:11px; font-weight:600; }}
.pill-veto {{ background:rgba(242,68,68,0.18); color:#f87171; border:1px solid rgba(242,68,68,0.4); }}
.pill-ok {{ background:rgba(16,188,132,0.18); color:#34d399; border:1px solid rgba(16,188,132,0.4); }}
.pill-sqz {{ background:rgba(250,204,21,0.18); color:#facc15; border:1px solid rgba(250,204,21,0.4); }}
.quad-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:8px; }}
.quad-card {{ background:var(--card); border:1px solid var(--border); border-radius:6px; padding:8px; }}
canvas.mini {{ width:100%; height:130px; display:block; background:#0e1420; border-radius:4px; margin-top:5px; }}
a {{ color:var(--accent); text-decoration:none; }}
a:hover {{ text-decoration:underline; }}
.muted {{ color:var(--muted); font-size:11px; }}
</style>
</head>
<body>
<div class="top">
  <div>
    <h1 style="font-size:18px;">TradingView 风格 Watchlist 批量扫描与多图对比工作台</h1>
    <div class="muted" id="metaLine"></div>
  </div>
  <div class="muted">纯规则化结构扫描，不输出上涨概率，仅供研究参考，不构成投资建议</div>
</div>

<div class="filters">
  <input id="qInput" type="search" placeholder="搜索代码或名称…" />
  <select id="marketSel"><option value="ALL">全部市场</option><option value="CN">A股 CN</option><option value="HK">港股 HK</option><option value="US">美股 US</option></select>
  <select id="regimeSel"><option value="ALL">全部市场状态</option><option value="TRENDING_BULL">多头趋势</option><option value="SQUEEZE_CONSOLIDATION">Squeeze 压缩</option><option value="MEAN_REVERTING_RANGE">区间震荡</option><option value="TRENDING_BEAR">空头趋势</option><option value="HIGH_VOLATILITY_CHAOS">高波失序</option></select>
  <select id="sqzSel"><option value="ALL">TTM Squeeze 全部</option><option value="SQUEEZE_ON">挤压中(ON)</option><option value="FIRED_UP">向上释放</option><option value="FIRED_DOWN">向下释放</option></select>
  <label><input type="checkbox" id="noVetoCb" /> 仅看未触发风控否决</label>
  <span class="muted" id="countSpan" style="margin-left:auto;"></span>
</div>

<div class="layout">
  <div class="panel">
    <div class="tbl-wrap">
      <table>
        <thead>
          <tr>
            <th>对比</th>
            <th data-sort="symbol">代码/名称</th>
            <th data-sort="close">收盘</th>
            <th data-sort="rule_score">规则分 ▾</th>
            <th data-sort="rs_vs_index">相对强弱 RS</th>
            <th>风控/动作</th>
            <th>状态 / Squeeze</th>
            <th data-sort="rsi14">RSI14</th>
            <th>多周期(1D/1W)</th>
            <th>突破 / 止损 / TP1</th>
            <th>60日走势</th>
          </tr>
        </thead>
        <tbody id="rowsBody"></tbody>
      </table>
    </div>
  </div>
  <div class="panel">
    <h2 style="font-size:14px;color:var(--accent);margin-bottom:4px;">2×2 四宫格同屏对比（最多勾选 4 只）</h2>
    <div class="muted" id="quadHint">在左侧列表勾选最多 4 只标的，即可同屏对比近期走势与关键触发/止损价位。</div>
    <div class="quad-grid" id="quadGrid"></div>
    <div id="errBox" style="margin-top:10px;"></div>
  </div>
</div>

<script id="wl-data" type="application/json">{safe_json}</script>
<script>
(function() {{
  const DATA = JSON.parse(document.getElementById('wl-data').textContent);
  const items = DATA.items || [];
  const errors = DATA.errors || [];
  let sortKey = 'rule_score', sortAsc = false;
  const pinned = items.slice(0, 4).map(function(x) {{ return x.symbol; }});

  document.getElementById('metaLine').textContent =
    '扫描完成: 成功 ' + items.length + ' 只 / 失败 ' + errors.length + ' 只 | 耗时 ' + (DATA.elapsed_seconds || 0) + 's | 生成时间 ' + (DATA.generated_at || '');

  function fmtP(v, d) {{ return (v === null || v === undefined) ? '--' : Number(v).toFixed(typeof d === 'number' ? d : 2); }}

  function drawSpark(canvas, arr, col) {{
    const cx = canvas.getContext('2d');
    const W = canvas.width, H = canvas.height;
    cx.clearRect(0, 0, W, H);
    if (!arr || arr.length < 2) return;
    const lo = Math.min.apply(null, arr), hi = Math.max.apply(null, arr), span = Math.max(1e-6, hi - lo);
    cx.strokeStyle = col; cx.lineWidth = 1.6; cx.beginPath();
    arr.forEach(function(v, i) {{
      const x = (i / (arr.length - 1)) * (W - 4) + 2;
      const y = H - 3 - ((v - lo) / span) * (H - 6);
      if (i === 0) cx.moveTo(x, y); else cx.lineTo(x, y);
    }});
    cx.stroke();
  }}

  function renderQuads() {{
    const grid = document.getElementById('quadGrid');
    grid.textContent = '';
    pinned.forEach(function(sym) {{
      const it = items.find(function(x) {{ return x.symbol === sym; }});
      if (!it) return;
      const card = document.createElement('div');
      card.className = 'quad-card';
      const head = document.createElement('div');
      head.style.display = 'flex'; head.style.justifyContent = 'space-between';
      const title = document.createElement('strong');
      title.textContent = it.name + ' (' + it.symbol + ')';
      const sc = document.createElement('span');
      sc.style.color = 'var(--accent)'; sc.textContent = it.rule_score + '分 · RS ' + (it.rs_vs_index ?? '--');
      head.appendChild(title); head.appendChild(sc);
      const sub = document.createElement('div');
      sub.className = 'muted';
      sub.textContent = '收 ' + fmtP(it.close, it.price_decimals) + ' | 突破 ' + fmtP(it.breakout_price, it.price_decimals) + ' | 止损 ' + fmtP(it.stop_loss, it.price_decimals) + ' | TP1 ' + fmtP(it.tp1, it.price_decimals);
      const cv = document.createElement('canvas');
      cv.className = 'mini'; cv.width = 280; cv.height = 130;
      card.appendChild(head); card.appendChild(sub); card.appendChild(cv);
      grid.appendChild(card);
      const arr = it.sparkline || [];
      const cx = cv.getContext('2d');
      cx.fillStyle = '#0e1420'; cx.fillRect(0, 0, cv.width, cv.height);
      if (arr.length >= 2) {{
        const vals = arr.slice();
        [it.breakout_price, it.stop_loss, it.tp1].forEach(function(v) {{ if (typeof v === 'number') vals.push(v); }});
        const lo = Math.min.apply(null, vals) * 0.99, hi = Math.max.apply(null, vals) * 1.01, sp = Math.max(1e-6, hi - lo);
        const yOf = function(v) {{ return 122 - ((v - lo) / sp) * 112; }};
        [[it.breakout_price, '#facc15'], [it.stop_loss, '#f24444'], [it.tp1, '#10bc84']].forEach(function(lv) {{
          if (typeof lv[0] !== 'number') return;
          cx.strokeStyle = lv[1]; cx.setLineDash([4, 4]); cx.beginPath(); cx.moveTo(4, yOf(lv[0])); cx.lineTo(276, yOf(lv[0])); cx.stroke(); cx.setLineDash([]);
        }});
        cx.strokeStyle = '#38bdf8'; cx.lineWidth = 1.8; cx.beginPath();
        arr.forEach(function(v, i) {{ const x = 4 + (i / (arr.length - 1)) * 272, y = yOf(v); if (i === 0) cx.moveTo(x, y); else cx.lineTo(x, y); }});
        cx.stroke();
      }}
    }});
  }}

  function renderTable() {{
    const q = (document.getElementById('qInput').value || '').trim().toLowerCase();
    const mk = document.getElementById('marketSel').value;
    const rg = document.getElementById('regimeSel').value;
    const sq = document.getElementById('sqzSel').value;
    const noVeto = document.getElementById('noVetoCb').checked;
    const filtered = items.filter(function(it) {{
      if (q && (it.symbol + ' ' + it.name).toLowerCase().indexOf(q) < 0) return false;
      if (mk !== 'ALL' && it.market !== mk) return false;
      if (rg !== 'ALL' && it.regime !== rg) return false;
      if (sq !== 'ALL' && it.ttm_squeeze_state !== sq) return false;
      if (noVeto && it.risk_veto) return false;
      return true;
    }});
    filtered.sort(function(a, b) {{
      const va = a[sortKey], vb = b[sortKey];
      if (typeof va === 'number' && typeof vb === 'number') return sortAsc ? va - vb : vb - va;
      return sortAsc ? String(va || '').localeCompare(String(vb || '')) : String(vb || '').localeCompare(String(va || ''));
    }});
    document.getElementById('countSpan').textContent = '显示 ' + filtered.length + ' / ' + items.length + ' 只';
    const tbody = document.getElementById('rowsBody');
    tbody.textContent = '';
    filtered.forEach(function(it) {{
      const tr = document.createElement('tr');
      // Compare checkbox
      const tdCb = document.createElement('td');
      const cb = document.createElement('input');
      cb.type = 'checkbox'; cb.checked = pinned.indexOf(it.symbol) >= 0;
      cb.addEventListener('change', function() {{
        const i = pinned.indexOf(it.symbol);
        if (cb.checked && i < 0) {{ if (pinned.length >= 4) pinned.shift(); pinned.push(it.symbol); }}
        else if (!cb.checked && i >= 0) {{ pinned.splice(i, 1); }}
        renderQuads(); renderTable();
      }});
      tdCb.appendChild(cb); tr.appendChild(tdCb);
      // Symbol & Name
      const tdSym = document.createElement('td');
      if (it.chart_href) {{
        const a = document.createElement('a'); a.href = it.chart_href; a.target = '_blank'; a.textContent = it.symbol + ' ' + it.name;
        tdSym.appendChild(a);
      }} else {{ tdSym.textContent = it.symbol + ' ' + it.name; }}
      tr.appendChild(tdSym);
      // Close, Rule Score, RS
      [fmtP(it.close, it.price_decimals), it.rule_score, it.rs_vs_index ?? '--'].forEach(function(val) {{
        const td = document.createElement('td'); td.textContent = String(val); tr.appendChild(td);
      }});
      // Risk / Action
      const tdRisk = document.createElement('td');
      const sp = document.createElement('span');
      sp.className = 'pill ' + (it.risk_veto ? 'pill-veto' : 'pill-ok');
      sp.textContent = it.risk_veto ? ('否决(' + (it.veto_codes || []).slice(0, 1).join(',') + ')') : (it.action_cn || it.action);
      tdRisk.appendChild(sp); tr.appendChild(tdRisk);
      // Regime / Squeeze
      const tdReg = document.createElement('td');
      tdReg.textContent = (it.regime_label_cn || '--') + ' ';
      if (it.ttm_squeeze_state && it.ttm_squeeze_state !== 'OFF') {{
        const sqp = document.createElement('span'); sqp.className = 'pill pill-sqz'; sqp.textContent = it.ttm_squeeze_state;
        tdReg.appendChild(sqp);
      }}
      tr.appendChild(tdReg);
      // RSI, MTF, Key Levels
      const tdRsi = document.createElement('td'); tdRsi.textContent = String(it.rsi14 ?? '--'); tr.appendChild(tdRsi);
      const tdMtf = document.createElement('td'); tdMtf.textContent = (it.mtf_1d_label || '--') + ' / ' + (it.mtf_1w_label || '--'); tr.appendChild(tdMtf);
      const tdLvl = document.createElement('td');
      tdLvl.textContent = fmtP(it.breakout_price, it.price_decimals) + ' / ' + fmtP(it.stop_loss, it.price_decimals) + ' / ' + fmtP(it.tp1, it.price_decimals);
      tr.appendChild(tdLvl);
      // Sparkline
      const tdSp = document.createElement('td');
      const spCv = document.createElement('canvas'); spCv.width = 86; spCv.height = 24;
      tdSp.appendChild(spCv); tr.appendChild(tdSp);
      const arr = it.sparkline || [];
      drawSpark(spCv, arr, arr.length >= 2 && arr[arr.length - 1] >= arr[0] ? '#f24444' : '#10bc84');
      tbody.appendChild(tr);
    }});
  }}

  ['qInput', 'marketSel', 'regimeSel', 'sqzSel', 'noVetoCb'].forEach(function(id) {{
    document.getElementById(id).addEventListener('input', renderTable);
    document.getElementById(id).addEventListener('change', renderTable);
  }});
  document.querySelectorAll('th[data-sort]').forEach(function(th) {{
    th.addEventListener('click', function() {{
      const k = th.getAttribute('data-sort');
      if (sortKey === k) sortAsc = !sortAsc; else {{ sortKey = k; sortAsc = false; }}
      renderTable();
    }});
  }});
  if (errors.length) {{
    const eb = document.getElementById('errBox');
    const h = document.createElement('div'); h.style.color = '#f87171'; h.style.fontWeight = '700'; h.textContent = '跳过/失败标的 (' + errors.length + '):';
    eb.appendChild(h);
    errors.slice(0, 12).forEach(function(e) {{
      const d = document.createElement('div'); d.className = 'muted'; d.textContent = e.symbol + ': [' + e.code + '] ' + e.message;
      eb.appendChild(d);
    }});
  }}
  renderQuads();
  renderTable();
}})();
</script>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(doc, encoding="utf-8")
    return output_path


def scan_watchlist(
    symbols: list[str],
    output_dir: Path,
    *,
    as_of: str | None = None,
    days: int = 120,
    horizon_bars: int = 15,
    allow_network: bool = True,
    input_dir: Path | None = None,
    render_charts: bool = False,
    max_workers: int = 4,
    delay_ms: int = 150,
    top: int = 20,
) -> dict[str, Any]:
    """批量扫描 100+ 股票池，共享大盘基准缓存并输出 Screener JSON、Markdown 与交互式工作台 HTML。"""
    t0 = time.monotonic()
    output_dir.mkdir(parents=True, exist_ok=True)
    bench_cache: dict[str, Any] = {}
    cache_lock = threading.Lock()
    rate_lock = threading.Lock()
    last_req_ts = [0.0]

    def _pace() -> None:
        if not allow_network or delay_ms <= 0:
            return
        with rate_lock:
            now_t = time.monotonic()
            wait = (delay_ms / 1000.0) - (now_t - last_req_ts[0])
            if wait > 0:
                time.sleep(wait)
            last_req_ts[0] = time.monotonic()

    def _run_one(sym: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        _pace()
        req: AnalysisRequest = {
            "symbol": sym,
            "display_bars": days,
            "structure_bars": 120,
            "horizon_bars": horizon_bars,
            "color_scheme": "auto",
            "timeframes": ["1D"],
        }
        if as_of:
            req["as_of"] = as_of
        local_file: Path | None = None
        if input_dir is not None:
            cand = input_dir / f"{sanitize_filename(sym)}.json"
            if cand.exists():
                local_file = cand
        try:
            # 线程安全共享基准缓存：复制视图传入，新拉取的键回写共享池
            with cache_lock:
                local_cache = dict(bench_cache)
            if render_charts:
                sym_dir = output_dir / "symbols" / sanitize_filename(sym)
                rep = run_pipeline(
                    req,
                    output_dir=sym_dir,
                    input_path=local_file,
                    allow_network=allow_network,
                    benchmark_cache=local_cache,
                )
                with cache_lock:
                    bench_cache.update(local_cache)
                result = json.loads(Path(rep["rendered_paths"]["result_json"]).read_text(encoding="utf-8"))
                bars = rep["series_export"]["bars"]
                href = f"symbols/{sanitize_filename(sym)}/{result['files']['dashboard_html']}"
            else:
                bundle = load_bundle(req, input_path=local_file, allow_network=allow_network, benchmark_cache=local_cache)
                with cache_lock:
                    bench_cache.update(local_cache)
                inst = bundle["target"]["instrument"]
                layer = compute_structure_layer(
                    bundle["target"]["bars"],
                    bundle["target"].get("intraday"),
                    days,
                    price_decimals=lambda price, day: price_decimals(price, inst["market"], inst["asset_type"], day),
                    horizon_bars=horizon_bars,
                    round_price=lambda price, day: round_to_tick(price, inst["market"], inst["asset_type"], day),
                )
                rep = analyze_bundle(bundle, req, include_replay=False, structure=layer)
                files = artifact_files(sanitize_filename(rep["meta"]["symbol"]), has_backtest=False)
                result = build_result(rep, files)
                bars = rep["series_export"]["bars"]
                href = None
            spark = [float(b["close"]) for b in bars[-60:]]
            return _extract_screener_row(result, spark, chart_href=href), None
        except InsufficientHistoryError as exc:
            return None, {"symbol": sym, "code": "INSUFFICIENT_HISTORY", "message": str(exc)}
        except RuntimeError as exc:
            return None, {"symbol": sym, "code": "DATA_UNAVAILABLE", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001
            return None, {"symbol": sym, "code": "INVALID_ARGUMENT", "message": str(exc)}

    workers = max(1, min(8, int(max_workers)))
    items: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    if workers == 1 or len(symbols) <= 1:
        for sym in symbols:
            row, err = _run_one(sym)
            if row is not None:
                items.append(row)
            if err is not None:
                errors.append(err)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for row, err in ex.map(_run_one, symbols):
                if row is not None:
                    items.append(row)
                if err is not None:
                    errors.append(err)

    items.sort(key=lambda r: (not r["risk_veto"], float(r["rule_score"] or 0.0)), reverse=True)
    elapsed = round(time.monotonic() - t0, 2)
    from datetime import datetime, timezone

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": elapsed,
        "requested_count": len(symbols),
        "succeeded_count": len(items),
        "failed_count": len(errors),
        "items": items,
        "errors": errors,
    }
    json_path = output_dir / "watchlist_screener.json"
    md_path = output_dir / "watchlist_screener.md"
    html_path = output_dir / "watchlist_workbench.html"
    # 屏幕筛选 JSON 不带 60 根收盘价的走势数据（工作台渲染时直接使用内存中的序列，外观不变）
    json_payload = {**payload, "items": [{k: v for k, v in it.items() if k != "sparkline"} for it in items]}
    json_path.write_text(json.dumps(json_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    render_watchlist_workbench_html(payload, html_path)

    shown = items if top <= 0 else items[:top]
    md_lines = [
        f"# Watchlist 批量结构扫描汇总（成功 {len(items)} / 请求 {len(symbols)}，耗时 {elapsed}s）",
        "",
        "> 纯规则化技术结构扫描，不输出上涨概率，仅供研究参考，不构成投资建议。",
        "",
    ]
    if len(shown) < len(items):
        md_lines += [f"共 {len(items)} 只，以下列出前 {len(shown)} 只，完整列表见 watchlist_screener.json。", ""]
    md_lines += [
        "| 代码 | 名称 | 截止日 | 收盘 | 规则分 | RS | 状态 | Squeeze | 风控/动作 | 突破位 | 止损位 | TP1 |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- | ---: | ---: | ---: |",
    ]
    for it in shown:
        veto_str = "风控否决" if it["risk_veto"] else (it["action_cn"] or it["action"])
        md_lines.append(
            f"| {it['symbol']} | {it['name']} | {it['as_of']} | {it['close']} | {it['rule_score']} | {it['rs_vs_index']} "
            f"| {it['regime_label_cn']} | {it['ttm_squeeze_state'] or '--'} | {veto_str} "
            f"| {it['breakout_price']} | {it['stop_loss']} | {it['tp1']} |"
        )
    if errors:
        md_lines += ["", "## 失败/跳过标的", ""] + [f"- `{e['symbol']}`: `[{e['code']}]` {e['message']}" for e in errors]
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 标准输出摘要与股票池大小无关：前 10 只与前 5 条错误，完整内容在 JSON / md
    return {
        "status": "ok",
        "requested": len(symbols),
        "succeeded": len(items),
        "failed": len(errors),
        "files": {"json": json_path.name, "md": md_path.name, "html": html_path.name},
        "top": [{k: it[k] for k in ("symbol", "name", "rule_score", "risk_veto", "action_cn")} for it in items[:10]],
        "errors": [{"symbol": e["symbol"], "code": e["code"], "message": str(e["message"])[:120]} for e in errors[:5]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="多市场 Watchlist 批量扫描与 TradingView 风格工作台生成器（支持 100+ 股票池）")
    parser.add_argument("--symbols", default=None, help="逗号分隔标的代码，如 600519.SH,300308.SZ,00700.HK,NVDA.US")
    parser.add_argument("--symbols-file", type=Path, default=None, help="每行一个代码的自选股文本文件（支持 # 注释）")
    parser.add_argument("--output-dir", type=Path, required=True, help="输出目录")
    parser.add_argument("--as-of", default=None, help="历史截止日 YYYY-MM-DD")
    parser.add_argument("--days", type=int, default=120, help="展示根数 (60~500)")
    parser.add_argument("--horizon-bars", type=int, default=15, help="未来区间期限 (1~60)")
    parser.add_argument("--max-workers", type=int, default=4, help="并发线程数 (1~8，默认 4)")
    parser.add_argument("--delay-ms", type=int, default=150, help="相邻请求节流间隔毫秒数（默认 150ms）")
    parser.add_argument("--render-charts", action="store_true", help="同时为每只标的生成完整单股 dashboard.html 与 PNG")
    parser.add_argument("--offline", action="store_true", help="禁用联网（配合 --input-dir 本地行情目录）")
    parser.add_argument("--input-dir", type=Path, default=None, help="离线本地行情目录（文件名为 <symbol>.json）")
    parser.add_argument("--top", type=int, default=20, help="watchlist_screener.md 只列前 N 只（默认 20，0 表示全部）；JSON 与工作台始终是全部")
    args = parser.parse_args(argv)

    symbols = parse_symbols(args.symbols, args.symbols_file)
    if not symbols:
        print(json.dumps({"status": "error", "error": {"code": "INVALID_ARGUMENT", "message": "请通过 --symbols 或 --symbols-file 提供至少一个标的代码"}}, ensure_ascii=False))
        return 2
    res = scan_watchlist(
        symbols,
        args.output_dir,
        as_of=args.as_of,
        days=args.days,
        horizon_bars=args.horizon_bars,
        allow_network=not args.offline,
        input_dir=args.input_dir,
        render_charts=args.render_charts,
        max_workers=args.max_workers,
        delay_ms=args.delay_ms,
        top=args.top,
    )
    print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
