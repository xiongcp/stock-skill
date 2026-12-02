from __future__ import annotations

import html
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_DASHBOARD_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets" / "dashboard"


@lru_cache(maxsize=4)
def _load_asset(filename: str) -> str:
    return (_DASHBOARD_ASSETS_DIR / filename).read_text(encoding="utf-8")


def _safe_json_for_script(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _render_quality_banner(quality: dict[str, Any]) -> str:
    """服务端渲染数据质量横幅（全部字串经 html.escape），非 OK 状态为红色告警，盘中提示为灰色备注。"""
    status = str(quality.get("status") or "UNKNOWN")
    warnings = [str(w) for w in quality.get("warnings") or []]
    notes = [str(n) for n in quality.get("notes") or []]
    parts: list[str] = []
    if status != "OK" or warnings:
        items = "".join(f"<li>{html.escape(w)}</li>" for w in warnings)
        parts.append(
            f'<div class="quality-banner quality-alert" role="alert" data-quality-status="{html.escape(status)}">'
            f"<strong>数据质量：{html.escape(status)}</strong>（数据源：{html.escape(str(quality.get('data_source')))}"
            f"；基准：{html.escape(str(quality.get('benchmark_source')))}）<ul>{items}</ul></div>"
        )
    if notes:
        items = "".join(f"<li>{html.escape(n)}</li>" for n in notes)
        parts.append(f'<div class="quality-banner quality-note"><ul>{items}</ul></div>')
    return "\n".join(parts)


def render_html(result: dict[str, Any], chart: dict[str, Any], output_path: Path) -> Path:
    """把 v6 result.json 与 chart_data.json 渲染为零外部依赖、断网双击即开的 TradingView 风格离线交互终端。"""
    meta = result["meta"]
    horizon_n = int((result.get("volatility_range") or {}).get("horizon_bars") or 15)
    title_str = html.escape(f"{meta['name']} ({meta['symbol']}) · K线数学结构与{horizon_n}日正常波动范围终端")
    q_status = str((result.get("quality") or {}).get("status") or "OK")
    if q_status == "UNAVAILABLE":
        payload: dict[str, Any] = {
            "result": {k: result.get(k) or {} for k in ("meta", "quality", "reproducibility")},
            "chart": {"bars": [], "pivots": [], "replay_snapshots": []},
        }
    else:
        payload = {"result": result, "chart": chart}
    safe_json = _safe_json_for_script(payload)
    quality_banner = _render_quality_banner(result.get("quality") or {})
    css_text = _load_asset("style.css")
    js_text = _load_asset("app.js")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect x='3' y='7' width='4' height='9' rx='1' fill='%23f24444'/%3E%3Crect x='10' y='10' width='4' height='7' rx='1' fill='%2310bc84'/%3E%3Crect x='17' y='5' width='4' height='8' rx='1' fill='%2338bdf8'/%3E%3C/svg%3E" type="image/svg+xml" />
<title>{title_str}</title>
<style>
{css_text}
</style>
</head>
<body>
{quality_banner}

<div class="header-banner" id="headerBanner">
  <div>
    <div class="header-title" id="headerTitle"></div>
    <div class="header-sub" id="headerSub"></div>
  </div>
  <div id="headerBadges"></div>
  <div class="verdict-line" id="headerVerdict"></div>
</div>

<div class="tv-topbar">
  <div class="tv-group">
    <div class="tv-seg" role="group" aria-label="周期切换">
      <button type="button" data-tf="1D" class="active">日线 1D</button>
      <button type="button" data-tf="1W">周线 1W</button>
      <button type="button" data-tf="1M">月线 1M</button>
    </div>
    <div class="tv-seg" role="group" aria-label="K线样式">
      <button type="button" data-cstyle="solid" class="active" title="实心蜡烛">实心</button>
      <button type="button" data-cstyle="hollow" title="空心阳线">空心</button>
      <button type="button" data-cstyle="heikin" title="Heikin-Ashi 平均K线(仅视觉平滑)">HA</button>
    </div>
    <div class="tv-seg" role="group" aria-label="坐标刻度">
      <button type="button" data-scale="linear" class="active" title="线性价格轴">线性</button>
      <button type="button" data-scale="log" title="对数坐标 (Alt+L)">Log</button>
      <button type="button" data-scale="pct" title="百分比涨跌幅坐标">%</button>
    </div>
  </div>

  <div class="tv-group">
    <div class="tv-dropdown" id="indicatorDropdown">
      <button class="btn" id="indicatorMenuBtn" type="button">指标与图层 ▾</button>
      <div class="tv-dropdown-menu" id="layerControls">
        <div class="tv-menu-section">核心结构与风控图层</div>
        <div class="layer-grid">
          <label class="layer-pill"><input type="checkbox" data-layer="conformal" checked /> 未来{horizon_n}日正常波动范围</label>
          <label class="layer-pill"><input type="checkbox" data-layer="quantiles" /> 分位数路径(q75/50/25)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="scenarios" checked /> 多情景路径</label>
          <label class="layer-pill"><input type="checkbox" data-layer="barriers" checked /> Triple-Barrier 框</label>
          <label class="layer-pill"><input type="checkbox" data-layer="structure" checked /> 核平滑与轨道</label>
          <label class="layer-pill"><input type="checkbox" data-layer="zones" checked /> 多次测试价区</label>
          <label class="layer-pill"><input type="checkbox" data-layer="poc" checked /> 成交分布直方图 POC</label>
          <label class="layer-pill"><input type="checkbox" data-layer="vpvr" /> 动态可见区间 VPVR</label>
          <label class="layer-pill"><input type="checkbox" data-layer="smc" checked /> SMC(OB/FVG/CHoCH/EQ)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="events" checked /> 分红拆股/拐点/形态标</label>
        </div>
        <div class="tv-menu-section">TradingView 主图叠加指标</div>
        <div class="layer-grid">
          <label class="layer-pill"><input type="checkbox" data-layer="ma" checked /> SMA 均线簇(20/60/120/250)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="ema" /> EMA 丝带(20/50/200)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="bb" /> 布林带 BB(20,2)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="kc" /> 肯特纳 KC + Squeeze点</label>
          <label class="layer-pill"><input type="checkbox" data-layer="supertrend" /> Supertrend(14,3)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="avwap" /> VWAP + 自动锚定AVWAP</label>
          <label class="layer-pill"><input type="checkbox" data-layer="ichimoku" /> 一目均衡表(严格因果)</label>
          <label class="layer-pill"><input type="checkbox" data-layer="pivots_pp" /> 月/周 Classic 枢轴点</label>
          <label class="layer-pill"><input type="checkbox" data-layer="bt_trades" /> 回测买卖点叠加</label>
        </div>
      </div>
    </div>
    <button class="btn" id="subchartModeBtn" type="button">副图(2): VOL+MACD</button>
    <button class="btn" id="viewModeBtn" type="button">视图: 标的主图</button>
    <button class="btn" id="zoneScaleBtn" type="button">价区: 主级别</button>
  </div>

  <div class="tv-group">
    <button class="btn" id="resetViewBtn" type="button" title="重置缩放 (Alt+R / 双击画布)">归位</button>
    <button class="btn" id="themeBtn" type="button">主题: 深色</button>
    <button class="btn" id="sidebarBtn" type="button">侧栏</button>
    <button class="btn" id="fullscreenBtn" type="button">全屏</button>
    <button class="btn" id="exportPngBtn" type="button">导出 PNG</button>
  </div>
</div>

<div class="workspace" id="workspaceRoot">
  <div class="chart-shell">
    <div class="draw-rail" aria-label="看盘画图工具栏">
      <button class="draw-btn active" data-tool="cursor" type="button" title="十字光标 / 拖拽平移 (Esc)">✛</button>
      <button class="draw-btn" data-tool="measure" type="button" title="标尺测量：涨跌幅/ATR/成交量 (Shift+拖拽)">📏</button>
      <div class="draw-sep"></div>
      <button class="draw-btn" data-tool="trendline" type="button" title="趋势线">╱</button>
      <button class="draw-btn" data-tool="hline" type="button" title="水平支撑/阻力线">―</button>
      <button class="draw-btn" data-tool="rect" type="button" title="价格供需矩形区">▭</button>
      <button class="draw-btn" data-tool="fib" type="button" title="交互式斐波那契回撤">Φ</button>
      <div class="draw-sep"></div>
      <button class="draw-btn" data-tool="avwap_click" type="button" title="点击式锚定 VWAP">W</button>
      <button class="draw-btn" data-tool="frvp" type="button" title="固定区间成交分布 FRVP">▤</button>
      <div class="draw-sep"></div>
      <button class="draw-btn" data-tool="long_pos" type="button" title="多头仓位工具（拖拽同步试算器）">⬆</button>
      <button class="draw-btn" data-tool="short_pos" type="button" title="空头仓位工具（拖拽同步试算器）">⬇</button>
      <div class="draw-sep"></div>
      <button class="draw-btn" id="magnetBtn" type="button" title="磁吸模式（自动吸附 OHLC）">🧲</button>
      <button class="draw-btn" id="undoDrawBtn" type="button" title="撤销上一笔标注">↶</button>
      <button class="draw-btn" id="clearDrawBtn" type="button" title="清空全部标注">🗑</button>
    </div>

    <div class="chart-main">
      <div class="hover-bar" id="hoverInspector">滚轮缩放 / 拖拽平移 / 双击归位 / Shift+拖拽标尺 / 聚焦画布按 ←/→ 查看 K 线与指标数值。</div>
      <div class="canvas-wrap">
        <div class="tv-legend" id="tvLegend"></div>
        <div class="draw-hint" id="drawHint"></div>
        <canvas id="klineCanvas" width="1440" height="860" tabindex="0" role="img" aria-label="K线数学结构与正常波动范围交互主图"></canvas>
      </div>

      <div class="subchart-pills" aria-label="多副图堆叠选择">
        <span style="color:var(--muted);font-weight:600;">多副图(最多3个):</span>
        <button class="sub-pill active" data-sub="vol" type="button">成交量</button>
        <button class="sub-pill active" data-sub="macd" type="button">MACD</button>
        <button class="sub-pill" data-sub="rsi" type="button">RSI(14)</button>
        <button class="sub-pill" data-sub="kdj" type="button">KDJ</button>
        <button class="sub-pill" data-sub="adx" type="button">ADX/DI</button>
        <button class="sub-pill" data-sub="obv" type="button">OBV</button>
        <button class="sub-pill" data-sub="cmf" type="button">CMF</button>
        <button class="sub-pill" data-sub="mfi" type="button">MFI</button>
        <button class="sub-pill" data-sub="sqz" type="button">Squeeze</button>
      </div>

      <div class="replay-box">
        <strong>时间推演回放 (Time-Travel Replay):</strong>
        <input type="range" id="replaySlider" min="0" max="0" value="0" aria-label="历史截面时间回放滑块" />
        <button class="btn" id="barReplayToggleBtn" type="button" title="开启/退出逐根K线复盘训练">逐根复盘</button>
        <button class="btn" id="barReplayPlayBtn" type="button">▶ 播放</button>
        <button class="btn" id="barReplayStepBtn" type="button">+1 根</button>
        <button class="btn" id="barReplaySpeedBtn" type="button">1x</button>
        <span id="replayLabel">最新截面</span>
      </div>
    </div>
  </div>

  <div class="side-col">
    <div class="side-card">
      <h3><span>1. 大盘温度计与市场状态 (Market Regime)</span></h3>
      <div class="kv-grid" id="regimeGrid"></div>
    </div>
    <div class="side-card" data-live-only-card="1">
      <h3><span>2. Triple-Barrier 风控与交易计划</span><span class="live-scope-tag">最新截面</span></h3>
      <div class="kv-grid" id="barrierGrid"></div>
    </div>
    <div class="side-card" id="rrCalcCard">
      <h3><span>6. If-Then 交互式净盈亏比与摩擦试算器</span></h3>
      <div class="kv-grid" style="margin-bottom:7px;">
        <label class="kv-item"><span>入场价 (Entry)</span><input id="rrEntryInput" class="kv-input" type="number" step="0.01" /></label>
        <label class="kv-item"><span>止损价 (Stop)</span><input id="rrStopInput" class="kv-input" type="number" step="0.01" /></label>
        <label class="kv-item"><span>目标价 (Target)</span><input id="rrTargetInput" class="kv-input" type="number" step="0.01" /></label>
        <label class="kv-item"><span>股数 (Shares)</span><input id="rrSharesInput" class="kv-input" type="number" step="100" /></label>
      </div>
      <div class="kv-grid" id="rrResultGrid"></div>
    </div>
    <div class="side-card" data-live-only-card="1">
      <h3><span>3. 多情景推演</span><span class="live-scope-tag">最新截面</span></h3>
      <ul class="evidence-list" id="scenarioList"></ul>
    </div>
  </div>
</div>

<div class="tv-bottom-deck">
  <div class="tv-tabs">
    <button class="tv-tab active" data-tab="tabMtf" type="button">多周期指标矩阵 (1D/1W/1M) &amp; 看盘扩展指标</button>
    <button class="tv-tab" data-tab="tabStrategy" type="button">策略回测可视化 (Strategy Tester)</button>
  </div>
  <div class="tv-tab-body active" id="tabMtf">
    <div class="mtf-grid" id="mtfMatrixGrid"></div>
    <div class="kv-grid" id="tvIndicatorsGrid" style="grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));"></div>
  </div>
  <div class="tv-tab-body" id="tabStrategy">
    <div id="stEmptyMsg" style="font-size:12px;color:var(--muted);">本次运行未开启 <code>--backtest</code>；加上 <code>--backtest</code> 重新运行即可在此查看净值曲线、水下回撤与可点击复盘的交易明细。</div>
    <div id="stContent" style="display:none;">
      <div class="kv-grid" id="stKpiGrid" style="grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));margin-bottom:10px;"></div>
      <div class="st-grid">
        <canvas id="equityCanvas" width="760" height="220"></canvas>
        <div class="trades-table-wrap">
          <table class="trades-table">
            <thead><tr><th>入场日</th><th>出场日</th><th>入场价</th><th>出场价</th><th>结局</th><th>净收益</th></tr></thead>
            <tbody id="tradesTableBody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</div>

<div class="lower-deck">
  <div class="side-card" data-live-only-card="1">
    <h3><span>4. 多空双向证伪 &amp; 独立风控否决权</span><span class="live-scope-tag">最新截面</span></h3>
    <ul class="evidence-list" id="debateList"></ul>
  </div>
  <div class="side-card" data-live-only-card="1" style="grid-column: span 2;">
    <h3><span>5. 确定性规则形态与 SMC 公式证据</span><span class="live-scope-tag">最新截面</span></h3>
    <ul class="evidence-list" id="patternList"></ul>
  </div>
</div>

<div class="footer-note" id="footerNote"></div>

<script id="report-data" type="application/json">{safe_json}</script>
<script>
{js_text}
</script>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_doc, encoding="utf-8")
    return output_path


def export_cloudflare_worker_bundle(
    *,
    artifacts_dir: Path,
    symbol: str,
    slug: str,
    output_dir: Path,
    custom_domain_root: str = "taylor-link.xyz",
) -> dict[str, Any]:
    """将指定标的的分析产物打包为 Cloudflare Worker 部署目录（强制绑定 *.taylor-link.xyz + WebP 压缩）。"""
    import base64
    from PIL import Image

    clean_slug = slug.strip().lower().replace("_", "-")
    if not clean_slug or "." in clean_slug:
        raise ValueError(f"slug 必须为合法子域名前缀（如 kline-600519），收到: {slug!r}")
    domain = f"{clean_slug}.{custom_domain_root}"

    html_path = artifacts_dir / f"{symbol}_dashboard.html"
    png_path = artifacts_dir / f"{symbol}_preview.png"
    json_path = artifacts_dir / f"{symbol}_result.json"
    for p in (html_path, png_path, json_path):
        if not p.exists():
            raise FileNotFoundError(f"缺少产物文件: {p}")

    output_dir.mkdir(parents=True, exist_ok=True)
    src_dir = output_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)

    webp_path = output_dir / "preview.webp"
    with Image.open(png_path) as im:
        im.save(webp_path, format="WEBP", quality=88, method=4)

    html_text = html_path.read_text(encoding="utf-8")
    json_text = json_path.read_text(encoding="utf-8")
    webp_b64 = base64.b64encode(webp_path.read_bytes()).decode("ascii")

    wrangler_cfg = {
        "$schema": "node_modules/wrangler/config-schema.json",
        "name": clean_slug,
        "main": "src/index.js",
        "compatibility_date": "2026-10-01",
        "workers_dev": False,
        "routes": [{"pattern": domain, "custom_domain": True}],
    }
    wrangler_path = output_dir / "wrangler.jsonc"
    wrangler_path.write_text(json.dumps(wrangler_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    worker_js = (
        f"const DASHBOARD_HTML = {json.dumps(html_text, ensure_ascii=False)};\n"
        f"const RESULT_JSON = {json.dumps(json_text, ensure_ascii=False)};\n"
        f"const PREVIEW_WEBP_B64 = {json.dumps(webp_b64)};\n"
        "function decodeBase64(b64) {\n"
        "  const bin = atob(b64);\n"
        "  const bytes = new Uint8Array(bin.length);\n"
        "  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);\n"
        "  return bytes.buffer;\n"
        "}\n"
        "export default {\n"
        "  async fetch(request) {\n"
        "    const url = new URL(request.url);\n"
        "    if (url.pathname === '/result.json') {\n"
        "      return new Response(RESULT_JSON, { headers: { 'content-type': 'application/json; charset=utf-8' } });\n"
        "    }\n"
        "    if (url.pathname === '/preview.webp') {\n"
        "      return new Response(decodeBase64(PREVIEW_WEBP_B64), { headers: { 'content-type': 'image/webp' } });\n"
        "    }\n"
        "    return new Response(DASHBOARD_HTML, { headers: { 'content-type': 'text/html; charset=utf-8' } });\n"
        "  },\n"
        "};\n"
    )
    worker_index = src_dir / "index.js"
    worker_index.write_text(worker_js, encoding="utf-8")

    return {
        "slug": clean_slug,
        "custom_domain": domain,
        "public_url": f"https://{domain}",
        "wrangler_config": str(wrangler_path),
        "worker_entry": str(worker_index),
        "webp_path": str(webp_path),
        "webp_size_bytes": webp_path.stat().st_size,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="导出 Cloudflare Worker 看板部署包（绑定 *.taylor-link.xyz + WebP）")
    parser.add_argument("--artifacts-dir", type=Path, required=True, help="analyze_and_forecast 输出目录")
    parser.add_argument("--symbol", required=True, help="标的代码（如 600519.SH）")
    parser.add_argument("--slug", required=True, help="子域名前缀（如 kline-600519）")
    parser.add_argument("--output-dir", type=Path, required=True, help="生成的 Worker 工程目录")
    args = parser.parse_args(argv)
    meta = export_cloudflare_worker_bundle(
        artifacts_dir=args.artifacts_dir,
        symbol=args.symbol,
        slug=args.slug,
        output_dir=args.output_dir,
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
