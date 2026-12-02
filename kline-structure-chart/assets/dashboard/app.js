(function() {
  const DATA = JSON.parse(document.getElementById('report-data').textContent);
  const RES = DATA.result || {};
  const CH = DATA.chart || {};
  const V = RES.verdict || {};
  const ST = RES.structure || {};
  const VR = RES.volatility_range || {};
  const SC = RES.scenarios || {};
  const SCP = (CH.scenario_paths || {}).active || [];
  const SCP_BY_ID = {};
  SCP.forEach(function(p) { if (p && p.id) SCP_BY_ID[p.id] = p; });
  const REPORT = {
    meta: RES.meta,
    quality: RES.quality,
    reproducibility: RES.reproducibility || {},
    market_benchmark: Object.assign({}, RES.market_context, { rs_series: CH.rs_series || [] }),
    mathematical_indicators: Object.assign({}, RES.indicators, { structure_levels: { wedge_structure: ST.channel, fib_levels: ST.fib_levels, recent_gaps: ST.recent_gaps } }),
    triple_barrier_plan: (RES.plan || {}).long,
    multi_timeframe_score: { rule_score: V.rule_score },
    meta_labeling_decision: { action_cn: V.action_cn, setup_label_cn: V.setup_label_cn, anti_quant_traps: V.anti_quant_traps },
    future_projection_15d: Object.assign({}, VR, { base_median_q50: VR.q50, optimistic_q75: VR.q75 }),
    debate_and_veto: { risk_officer_veto: V.risk_veto, veto_reasons: V.veto_reasons || [], final_verdict_cn: V.headline_cn, bull_case: V.bull_case || [], bear_case: V.bear_case || [] },
    series_export: { bars: CH.bars || [], weekly_bars: CH.weekly_bars || [], monthly_bars: CH.monthly_bars || [], corporate_events: CH.corporate_events || [], pivots: CH.pivots || [], background: CH.background, intraday: CH.intraday, data_note: CH.data_note },
    replay_snapshots: CH.replay_snapshots || [],
    market_regime: ST.regime || {},
    volume_profile: Object.assign({}, ST.volume_profile, { bins: CH.volume_profile_bins || [] }),
    smc_structures: Object.assign({}, ST.smc, { pivot_labels: CH.smc_pivot_labels || [] }),
    algebraic_patterns_detected: ST.patterns || [],
    extended_patterns: CH.extended_patterns_full || ST.extended_patterns || [],
    tested_zones: ST.tested_zones || null,
    strategy_signals: V.strategy_signals || [],
    rule_scenarios: { scenarios: (SC.active || []).map(function(s) { return Object.assign({}, s, SCP_BY_ID[s.id] || {}); }) }
  };

  const meta = REPORT.meta || {};
  const canvas = document.getElementById('klineCanvas');
  const ctx = canvas.getContext('2d');
  if ((REPORT.quality || {}).status === 'UNAVAILABLE') {
    document.getElementById('headerTitle').textContent = (meta.name || '') + ' (' + (meta.symbol || '') + ') · 数据不可用 (UNAVAILABLE)';
    document.getElementById('headerSub').textContent = '数据源: ' + (meta.data_source || '') + ' | 依据数据真实性铁律，合成或不可用行情已屏蔽全部价格点位与交易计划';
    document.getElementById('headerVerdict').textContent = '【数据不可用】检测到合成数据或不可信来源，禁止输出任何价格点位、形态结论或交易计划。';
    ctx.fillStyle = '#0b0f17';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.save();
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate(-0.25);
    ctx.fillStyle = 'rgba(239, 68, 68, 0.35)';
    ctx.font = 'bold 48px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('数据质量 UNAVAILABLE · 非真实行情禁止用于交易判断', 0, 0);
    ctx.restore();
    return;
  }

  const bench = REPORT.market_benchmark || {};
  const ind = REPORT.mathematical_indicators || {};
  const tb = REPORT.triple_barrier_plan || {};
  const mtf = REPORT.multi_timeframe_score || {};
  const dec = REPORT.meta_labeling_decision || {};
  const fp = REPORT.future_projection_15d || {};
  const debate = REPORT.debate_and_veto || {};
  const series = REPORT.series_export || {};
  const dailyBars = series.bars || [];
  const weeklyBars = series.weekly_bars || [];
  const monthlyBars = series.monthly_bars || [];
  const corpEvents = series.corporate_events || [];
  const compareData = CH.compare || null;
  const pivotPointsFull = CH.pivot_points || null;
  const mtfTechFull = CH.mtf_technicals_full || null;
  const btViz = CH.backtest_viz || null;
  const replays = REPORT.replay_snapshots || [];
  const activeScenarios = (REPORT.rule_scenarios && REPORT.rule_scenarios.scenarios) ? REPORT.rule_scenarios.scenarios : [];

  const isCnColor = meta.color_scheme === 'cn_red_up';
  const UP_COL = isCnColor ? '#f24444' : '#10bc84';
  const DN_COL = isCnColor ? '#10bc84' : '#f24444';
  const pDec = typeof meta.price_decimals === 'number' ? meta.price_decimals : 2;
  function fmtPrice(p) { return (p === null || p === undefined || !isFinite(Number(p))) ? '--' : Number(p).toFixed(pDec); }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function addKv(container, label, value) {
    const div = document.createElement('div');
    div.className = 'kv-item';
    const sp = document.createElement('span');
    sp.textContent = label;
    const st = document.createElement('strong');
    st.textContent = String(value);
    div.appendChild(sp);
    div.appendChild(st);
    container.appendChild(div);
  }
  function isLightTheme() { return document.documentElement.getAttribute('data-theme') === 'light'; }
  function themeColors() {
    if (isLightTheme()) {
      return { bg: '#ffffff', futBg: '#f8fafc', grid: '#e2e8f0', text: '#0f172a', muted: '#64748b', cross: 'rgba(15,23,42,0.35)', badgeBg: '#1e293b', badgeTxt: '#ffffff' };
    }
    return { bg: '#0e1420', futBg: '#131b2e', grid: '#1e293b', text: '#eef2f8', muted: '#94a3b8', cross: 'rgba(255,255,255,0.38)', badgeBg: '#38bdf8', badgeTxt: '#0b0f17' };
  }

  // ---------------- Header & Sidebar Population ----------------
  document.getElementById('headerTitle').textContent = meta.name + ' (' + meta.symbol + ') · ' + meta.market + ' · ' + meta.timeframe;
  document.getElementById('headerSub').textContent =
    '数据截止: ' + meta.as_of + ' | 复权口径: ' + meta.adjustment + ' | 数据源: ' + meta.data_source + ' | 报告哈希: ' + (REPORT.reproducibility.report_hash || '');
  const badgeWrap = document.getElementById('headerBadges');
  const b1 = document.createElement('span');
  b1.className = 'badge';
  b1.textContent = '大盘基准: ' + (bench.index_name || '') + ' (' + (bench.regime_label_cn || '') + ' ' + bench.regime_score + '分)';
  const b2 = document.createElement('span');
  b2.className = 'badge';
  const isMeanRevScore = !!(V.rule_detail && V.rule_detail.regime_adjustment && V.rule_detail.regime_adjustment.applied);
  const liveScoreLabel = isMeanRevScore ? '均值回归规则分: ' : '综合规则分: ';
  b2.textContent = liveScoreLabel + mtf.rule_score + '/100 (' + (dec.action_cn || '') + ')';
  badgeWrap.appendChild(b1);
  badgeWrap.appendChild(b2);
  if (ind.tv_indicators && ind.tv_indicators.ttm_squeeze_state && ind.tv_indicators.ttm_squeeze_state !== 'OFF') {
    const b3 = document.createElement('span');
    b3.className = 'badge badge-warn';
    b3.textContent = 'TTM Squeeze: ' + ind.tv_indicators.ttm_squeeze_state;
    badgeWrap.appendChild(b3);
  }
  const vetoPrefix = debate.risk_officer_veto
    ? ('【风控否决：' + (debate.veto_reasons || []).join('；') + ' · 以下点位仅用于观察，不构成做多建议】 ')
    : '';
  const liveVerdictText = vetoPrefix + (debate.final_verdict_cn || '');
  document.getElementById('headerVerdict').textContent = liveVerdictText;

  const regGrid = document.getElementById('regimeGrid');
  const REGIME_LABELS = {
    'TRENDING_BULL': '多头趋势扩张',
    'TRENDING_BEAR': '空头趋势承压',
    'SQUEEZE_CONSOLIDATION': '窄幅波动率压缩(Squeeze蓄势)',
    'MEAN_REVERTING_RANGE': '宽幅区间震荡',
    'HIGH_VOLATILITY_CHAOS': '高波失序/极端波动'
  };
  function renderRegimeGrid(snap) {
    regGrid.textContent = '';
    const regLabel = snap ? (REGIME_LABELS[snap.regime] || snap.regime) : REPORT.market_regime.label_cn;
    const rsVal = (snap && snap.benchmark_relative_strength !== undefined && snap.benchmark_relative_strength !== null) ? snap.benchmark_relative_strength : bench.relative_strength_vs_index;
    const snapLastBar = (snap && snap.bars_window && snap.bars_window.length) ? snap.bars_window[snap.bars_window.length - 1] : null;
    if (snap) {
      const rvolSnap = snapLastBar && isNum(snapLastBar.rvol20) ? (snapLastBar.rvol20 + 'x') : '--';
      const rsiSnap = snapLastBar && isNum(snapLastBar.rsi14) ? snapLastBar.rsi14 : '--';
      const endReal = (snap.realized_closes && snap.realized_closes.length) ? fmtPrice(snap.realized_closes[snap.realized_closes.length - 1]) : '待到期';
      const hitSnap = (snap.terminal_within_80pct_band === null || snap.terminal_within_80pct_band === undefined) ? '待到期' : (snap.terminal_within_80pct_band ? '落在80%区间内' : '超出80%区间');
      addKv(regGrid, '历史截面 Regime (' + snap.as_of + ')', regLabel);
      addKv(regGrid, '当时大盘相对强弱 (RS)', rsVal);
      addKv(regGrid, '当时 RSI(14) / RVOL(20)', rsiSnap + ' / ' + rvolSnap);
      addKv(regGrid, '当时规则分 / 评级', (snap.rule_score !== undefined ? snap.rule_score : '--') + ' / ' + (snap.rating || '--'));
      addKv(regGrid, '截面收盘 / 15日后收盘', fmtPrice(snap.base_close) + ' → ' + endReal);
      addKv(regGrid, '15日到期区间检验', hitSnap);
      return;
    }
    addKv(regGrid, '当前标的 Regime', regLabel || '--');
    addKv(regGrid, '大盘相对强弱 (RS)', rsVal !== undefined ? rsVal : '--');
    if (bench.cycle && bench.cycle.phase) {
      addKv(regGrid, (bench.cycle.basis === 'SELF' ? '周线阶段（标的自身）' : '大盘周线阶段'),
        bench.cycle.phase_cn + ' · ' + bench.cycle.phase_weeks + (bench.cycle.phase_weeks_capped ? '+' : '') + '周');
    }
    if (bench.structure && bench.structure.channel) {
      addKv(regGrid, '大盘日线通道', bench.structure.channel.status_short || bench.structure.channel.status || '--');
    }
    if (bench.alignment && bench.alignment.low_compare) {
      addKv(regGrid, '大盘低点对照', bench.alignment.low_compare.label_cn + (bench.alignment.low_compare.window_complete ? '' : '（未稳定）'));
    }
    addKv(regGrid, 'ADX(14) / RVOL(20)', ((ind.trend || {}).adx14 || '--') + ' / ' + ((ind.momentum || {}).rvol20 || '--') + 'x');
    addKv(regGrid, 'POC / VAH / VAL (近似)', fmtPrice(REPORT.volume_profile.poc_price) + ' / ' + fmtPrice(REPORT.volume_profile.vah_price) + ' / ' + fmtPrice(REPORT.volume_profile.val_price));
    const cov80 = fp.calibration_audit ? fp.calibration_audit.nominal_80pct_empirical_coverage : null;
    addKv(regGrid, '正常波动范围80%实测覆盖', (isNum(cov80) ? (cov80 * 100).toFixed(1) + '%' : '--') + ' (n=' + ((fp.calibration_audit || {}).evaluation_samples || 0) + ')');
  }
  renderRegimeGrid(null);

  const barGrid = document.getElementById('barrierGrid');
  const SETTLEMENT_CN = {
    'T+1': 'T+1 交易（次日可卖）',
    'T+0_TRADING_T+2_CLEARING': 'T+0 回转 / T+2 交收',
    'T+1_SEC_SETTLEMENT': 'T+0 回转 / T+1 交收',
    'INDEX_NON_TRADABLE': '指数不可直接交易'
  };
  const settleRaw = (tb.market_microstructure || {}).settlement || '';
  addKv(barGrid, '计划类型', dec.setup_label_cn || '--');
  addKv(barGrid, debate.risk_officer_veto ? '观察区（风控已否决）' : '建议入场区', tb.entry_zone ? (fmtPrice(tb.entry_zone[0]) + ' ~ ' + fmtPrice(tb.entry_zone[1])) : '--');
  addKv(barGrid, '下屏障 (硬止损 SL)', fmtPrice(tb.stop_loss_barrier));
  addKv(barGrid, '上屏障 (TP1 / TP2)', fmtPrice(tb.take_profit_1) + ' / ' + fmtPrice(tb.take_profit_2));
  addKv(barGrid, '时间屏障 / 净盈亏比', (tb.time_barrier_bars || '--') + ' bars / ' + (tb.risk_reward_ratio || '--') + ' R');
  const sizing = tb.position_sizing || {};
  const sharesLabel = isNum(sizing.recommended_shares) ? sizing.recommended_shares + '股' : (sizing.risk_budget_amount ? '不给出（见报告风控）' : '需账户净值');
  addKv(barGrid, '制度 / 建议股数', (SETTLEMENT_CN[settleRaw] || settleRaw) + ' / ' + sharesLabel);

  const scenList = document.getElementById('scenarioList');
  activeScenarios.forEach(function(sc) {
    const li = document.createElement('li');
    const head = document.createElement('strong');
    head.textContent = '[' + (sc.status_cn || sc.status) + '] ' + sc.name + ' → 目标 ' + fmtPrice(sc.target_price);
    const detail = document.createElement('span');
    detail.className = 'formula-code';
    detail.textContent = '触发: ' + sc.trigger + ' | 失效: ' + sc.invalidation;
    li.appendChild(head);
    li.appendChild(detail);
    scenList.appendChild(li);
  });

  const debList = document.getElementById('debateList');
  (debate.bull_case || []).forEach(function(item) { const li = document.createElement('li'); li.textContent = '[看多依据] ' + item; debList.appendChild(li); });
  (debate.bear_case || []).forEach(function(item) { const li = document.createElement('li'); li.textContent = '[空头证伪/风险] ' + item; debList.appendChild(li); });
  ((dec.anti_quant_traps && dec.anti_quant_traps.warnings_cn) || []).forEach(function(w) { const li = document.createElement('li'); li.textContent = '[反量化防收割提示] ' + w; debList.appendChild(li); });

  const patList = document.getElementById('patternList');
  const allPats = (REPORT.algebraic_patterns_detected || []).concat(REPORT.extended_patterns || []);
  if (allPats.length === 0) {
    const li = document.createElement('li');
    li.textContent = '当前窗口未触发极端蜡烛/背离形态；核心结构: ' + (((ind.structure_levels || {}).wedge_structure || {}).pattern || '--');
    patList.appendChild(li);
  } else {
    allPats.forEach(function(p) {
      const li = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = '[' + p.direction + '] ' + p.name_cn + ' (' + (p.confirmed_at || p.observed_at || '') + ')';
      li.appendChild(title);
      if (p.formula_verified) {
        const code = document.createElement('span');
        code.className = 'formula-code';
        code.textContent = p.formula_verified;
        li.appendChild(code);
      }
      patList.appendChild(li);
    });
  }
  ((REPORT.smc_structures || {}).choch || []).forEach(function(c) {
    const li = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = '[SMC ' + c.type + '] ' + c.day + ' 突破 ' + fmtPrice(c.broken_level);
    li.appendChild(title);
    patList.appendChild(li);
  });
  (REPORT.strategy_signals || []).forEach(function(s) {
    if (s.direction !== 'NEUTRAL') {
      const li = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = '[策略激活] ' + s.name_cn + ' -> ' + s.state;
      const code = document.createElement('span');
      code.className = 'formula-code';
      code.textContent = s.formula_verified;
      li.appendChild(title);
      li.appendChild(code);
      patList.appendChild(li);
    }
  });

  // ---------------- Bottom Tabs: MTF Technicals & Strategy Tester ----------------
  function renderMtfAndTvPanel() {
    const mtfGrid = document.getElementById('mtfMatrixGrid');
    const tvGrid = document.getElementById('tvIndicatorsGrid');
    if (mtfGrid) {
      mtfGrid.textContent = '';
      const tfs = (mtfTechFull && mtfTechFull.timeframes) ? mtfTechFull.timeframes : (ind.mtf_technicals || {});
      ['1D', '1W', '1M'].forEach(function(tf) {
        const box = document.createElement('div');
        box.className = 'mtf-box';
        const d = tfs[tf];
        const h = document.createElement('div');
        h.style.fontWeight = '700';
        const ov = d && (d.overall || d);
        if (!d || d.available === false || !ov || ov.bull === undefined) {
          h.textContent = tf + ' · 样本不足';
          box.appendChild(h);
        } else {
          h.textContent = tf + ' 客观条件汇总：' + ov.label_cn + '（多 ' + ov.bull + ' / 中 ' + ov.neutral + ' / 空 ' + ov.bear + '）';
          box.appendChild(h);
          const tot = Math.max(1, ov.bull + ov.neutral + ov.bear);
          const bar = document.createElement('div');
          bar.className = 'mtf-bar';
          [['mtf-bar-bull', ov.bull], ['mtf-bar-neu', ov.neutral], ['mtf-bar-bear', ov.bear]].forEach(function(seg) {
            const s = document.createElement('div');
            s.className = seg[0];
            s.style.width = (seg[1] / tot * 100).toFixed(1) + '%';
            bar.appendChild(s);
          });
          box.appendChild(bar);
          if (d.ma && d.oscillators) {
            const sub = document.createElement('div');
            sub.style.color = 'var(--muted)';
            sub.style.fontSize = '11px';
            sub.textContent = '均线组: ' + d.ma.label_cn + ' (' + d.ma.bull + '/' + d.ma.neutral + '/' + d.ma.bear + ') | 震荡组: ' + d.oscillators.label_cn + ' (' + d.oscillators.bull + '/' + d.oscillators.neutral + '/' + d.oscillators.bear + ')';
            box.appendChild(sub);
          }
        }
        mtfGrid.appendChild(box);
      });
    }
    if (tvGrid) {
      tvGrid.textContent = '';
      const tv = ind.tv_indicators || {};
      addKv(tvGrid, 'KDJ(9,3,3) K / D / J', (tv.kdj_k ?? '--') + ' / ' + (tv.kdj_d ?? '--') + ' / ' + (tv.kdj_j ?? '--'));
      addKv(tvGrid, 'MFI(14) / CMF(20)', (tv.mfi14 ?? '--') + ' / ' + (tv.cmf20 ?? '--'));
      addKv(tvGrid, 'CCI(20) / Will%R(14)', (tv.cci20 ?? '--') + ' / ' + (tv.willr14 ?? '--'));
      addKv(tvGrid, 'TTM Squeeze 状态 / 动量', (tv.ttm_squeeze_state || '--') + ' / ' + (tv.ttm_squeeze_momentum ?? '--'));
      addKv(tvGrid, '一目均衡云位置', tv.ichimoku_cloud_position || '--');
      addKv(tvGrid, 'AVWAP (YTD / 波段高 / 低)', fmtPrice(tv.avwap_ytd) + ' / ' + fmtPrice(tv.avwap_swing_high) + ' / ' + fmtPrice(tv.avwap_swing_low));
      addKv(tvGrid, '周/月 Classic 枢轴 P', fmtPrice(tv.pivot_weekly_p) + ' / ' + fmtPrice(tv.pivot_monthly_p));
      const pd = (REPORT.smc_structures || {}).premium_discount;
      addKv(tvGrid, 'SMC 溢折价区 / 中轴', pd ? (pd.current_zone + ' (' + pd.position_pct + '%) · EQ ' + fmtPrice(pd.equilibrium)) : '--');
      addKv(tvGrid, 'SMC 拐点结构序列', (REPORT.smc_structures || {}).pivot_sequence || '--');
      addKv(tvGrid, 'OBV 能量潮', tv.obv !== null && tv.obv !== undefined ? Number(tv.obv).toLocaleString() : '--');
    }
  }
  renderMtfAndTvPanel();

  function renderStrategyTester() {
    const stEmpty = document.getElementById('stEmptyMsg');
    const stBody = document.getElementById('stContent');
    if (!btViz || !stBody) return;
    if (stEmpty) stEmpty.style.display = 'none';
    stBody.style.display = 'block';
    const kpi = document.getElementById('stKpiGrid');
    kpi.textContent = '';
    const stats = btViz.all_long_signals || {};
    const ci = stats.win_rate_ci95_pct ? (' [' + stats.win_rate_ci95_pct[0] + '%~' + stats.win_rate_ci95_pct[1] + '%]') : '';
    addKv(kpi, '总成交笔数 / 胜率 (Wilson 95%)', (stats.trades || 0) + ' 笔 / ' + (stats.win_rate_pct ?? '--') + '%' + ci);
    addKv(kpi, '策略累计收益 / 同期买入持有', (stats.cumulative_return_pct ?? '--') + '% / ' + (btViz.buy_and_hold_return_pct ?? '--') + '%');
    addKv(kpi, '最大回撤 / 年化夏普', (stats.max_drawdown_pct ?? '--') + '% / ' + (stats.sharpe ?? '--'));
    const ma = btViz.market_attribution || {};
    addKv(kpi, '相对同期基准超额均值', ma.available ? ((ma.mean_excess_return_pct ?? '--') + '% (n=' + ma.trades + ')') : (ma.reason_cn || '--'));

    // Draw Equity Curve & Underwater Drawdown
    const ec = document.getElementById('equityCanvas');
    const ectx = ec.getContext('2d');
    const curve = btViz.equity_curve || [];
    const W = ec.width, H = ec.height;
    const tc = themeColors();
    ectx.clearRect(0, 0, W, H);
    ectx.fillStyle = tc.bg;
    ectx.fillRect(0, 0, W, H);
    if (curve.length >= 2) {
      const padL = 52, padR = 16, padT = 22, eqB = 148, ddT = 162, ddB = H - 14;
      const plotW = W - padL - padR;
      const eqVals = [];
      curve.forEach(function(pt) { eqVals.push(pt.equity, pt.bh_equity); });
      const eMin = Math.min.apply(null, eqVals) * 0.98;
      const eMax = Math.max.apply(null, eqVals) * 1.02;
      const ddMin = Math.min(-2, Math.min.apply(null, curve.map(function(p) { return p.drawdown_pct || 0; })));
      function xAt(i) { return padL + (i / Math.max(1, curve.length - 1)) * plotW; }
      function yEq(v) { return eqB - ((v - eMin) / Math.max(1e-4, eMax - eMin)) * (eqB - padT); }
      function yDd(v) { return ddT + (Math.abs(v) / Math.max(1, Math.abs(ddMin))) * (ddB - ddT); }
      // 100 baseline
      ectx.strokeStyle = tc.grid;
      ectx.setLineDash([4, 4]);
      ectx.beginPath(); ectx.moveTo(padL, yEq(100)); ectx.lineTo(W - padR, yEq(100)); ectx.stroke();
      ectx.setLineDash([]);
      // Buy & Hold
      ectx.strokeStyle = '#94a3b8'; ectx.lineWidth = 1.5; ectx.beginPath();
      curve.forEach(function(pt, i) { const x = xAt(i), y = yEq(pt.bh_equity); if (i === 0) ectx.moveTo(x, y); else ectx.lineTo(x, y); });
      ectx.stroke();
      // Strategy Equity
      ectx.strokeStyle = '#38bdf8'; ectx.lineWidth = 2.2; ectx.beginPath();
      curve.forEach(function(pt, i) { const x = xAt(i), y = yEq(pt.equity); if (i === 0) ectx.moveTo(x, y); else ectx.lineTo(x, y); });
      ectx.stroke();
      // Underwater Drawdown
      ectx.fillStyle = 'rgba(242, 68, 68, 0.25)';
      ectx.beginPath(); ectx.moveTo(padL, ddT);
      curve.forEach(function(pt, i) { ectx.lineTo(xAt(i), yDd(pt.drawdown_pct || 0)); });
      ectx.lineTo(xAt(curve.length - 1), ddT); ectx.closePath(); ectx.fill();
      ectx.fillStyle = tc.text; ectx.font = 'bold 11px sans-serif';
      ectx.fillText('策略净值 (蓝) vs 买入持有 (灰) · 起点=100', padL + 4, 14);
      ectx.fillStyle = tc.muted; ectx.font = '10px monospace';
      ectx.fillText(eMax.toFixed(1), 6, padT + 8);
      ectx.fillText(eMin.toFixed(1), 6, eqB);
      ectx.fillText('回撤 ' + ddMin.toFixed(1) + '%', 6, ddB);
    }
    // Clickable Trades Table
    const tbody = document.getElementById('tradesTableBody');
    tbody.textContent = '';
    (btViz.all_trades || []).slice().reverse().forEach(function(tr) {
      const row = document.createElement('tr');
      [tr.entry_day, tr.exit_day, fmtPrice(tr.entry_price), fmtPrice(tr.exit_price), tr.outcome, (tr.net_return_pct >= 0 ? '+' : '') + tr.net_return_pct + '%'].forEach(function(cell, ci) {
        const td = document.createElement('td');
        td.textContent = String(cell);
        if (ci === 5) td.style.color = tr.net_return_pct >= 0 ? UP_COL : DN_COL;
        row.appendChild(td);
      });
      row.addEventListener('click', function() { focusChartOnDay(tr.entry_day); });
      tbody.appendChild(row);
    });
  }

  document.querySelectorAll('.tv-tab').forEach(function(tabBtn) {
    tabBtn.addEventListener('click', function() {
      const target = tabBtn.getAttribute('data-tab');
      document.querySelectorAll('.tv-tab').forEach(function(b) { b.classList.toggle('active', b === tabBtn); });
      document.querySelectorAll('.tv-tab-body').forEach(function(p) { p.classList.toggle('active', p.id === target); });
      if (target === 'tabStrategy') renderStrategyTester();
    });
  });

  // ---------------- Interactive State ----------------
  const layers = {
    conformal: true,
    quantiles: false,
    scenarios: true,
    barriers: true,
    structure: true,
    poc: true,
    smc: true,
    zones: true,
    ma: true,
    ema: false,
    bb: false,
    kc: false,
    supertrend: false,
    avwap: false,
    ichimoku: false,
    pivots_pp: false,
    events: true,
    vpvr: false,
    bt_trades: !!(btViz && btViz.all_trades && btViz.all_trades.length)
  };
  let timeframe = '1D';         // '1D' | '1W' | '1M'
  let candleStyle = 'solid';    // 'solid' | 'hollow' | 'heikin'
  let scaleMode = 'linear';     // 'linear' | 'log' | 'pct'
  let viewMode = 'main';        // 'main' | 'rs' | 'compare'
  let zoneScale = 'MAJOR';
  let activeSubcharts = ['vol', 'macd']; // Up to 3 stacked subcharts!
  let activeReplayIdx = replays.length;  // replays.length === live view
  // Step-by-step Bar Replay
  let stepReplayActive = false;
  let stepReplayEnd = dailyBars.length;
  let stepReplayTimer = null;
  let stepReplaySpeed = 600;
  // Viewport (zoom & pan)
  let viewStart = 0;
  let viewCount = Math.min(dailyBars.length, 90);
  let yScaleMult = 1.0;
  let yPanFrac = 0.0;
  function resetViewport() {
    const src = currentSourceBars();
    const total = src.length;
    viewCount = Math.max(20, Math.min(total, timeframe === '1D' ? Math.min(total, 120) : total));
    viewStart = Math.max(0, total - viewCount);
    yScaleMult = 1.0;
    yPanFrac = 0.0;
  }

  // ---------------- Drawing Tools & LocalStorage Persistence ----------------
  const DRAW_KEY = 'ksc_drawings_v1_' + (meta.symbol || 'unknown');
  let activeTool = 'cursor'; // cursor | measure | trendline | hline | rect | fib | avwap_click | frvp | long_pos | short_pos
  let magnetOn = false;
  let drawings = [];
  try {
    const saved = localStorage.getItem(DRAW_KEY);
    if (saved) drawings = JSON.parse(saved) || [];
  } catch (e) { drawings = []; }
  function saveDrawings() {
    try { localStorage.setItem(DRAW_KEY, JSON.stringify(drawings)); } catch (e) {}
  }
  let draftDraw = null;     // {tool, p1:{idx,price}, p2:{idx,price}}
  let dragState = null;     // pan | yscale | pos_handle
  let measureBox = null;    // temporary ruler callout

  function currentSourceBars() {
    if (activeReplayIdx < replays.length) {
      const snap = replays[activeReplayIdx];
      if (snap && snap.bars_window && snap.bars_window.length >= 20) return snap.bars_window;
      return dailyBars.filter(function(b) { return b.day <= snap.as_of; });
    }
    let src = timeframe === '1W' && weeklyBars.length ? weeklyBars : (timeframe === '1M' && monthlyBars.length ? monthlyBars : dailyBars);
    if (stepReplayActive && timeframe === '1D') src = src.slice(0, Math.max(20, Math.min(src.length, stepReplayEnd)));
    return src;
  }

  function toHeikinAshi(barsIn) {
    const out = [];
    let prevO = null, prevC = null;
    barsIn.forEach(function(b) {
      const haC = (b.open + b.high + b.low + b.close) / 4.0;
      const haO = prevO === null ? ((b.open + b.close) / 2.0) : ((prevO + prevC) / 2.0);
      const haH = Math.max(b.high, haO, haC);
      const haL = Math.min(b.low, haO, haC);
      out.push(Object.assign({}, b, { open: haO, high: haH, low: haL, close: haC }));
      prevO = haO; prevC = haC;
    });
    return out;
  }

  function computeRangeVolumeProfile(barsSlice, numBins) {
    if (!barsSlice || barsSlice.length < 2) return null;
    let pMin = Infinity, pMax = -Infinity;
    barsSlice.forEach(function(b) { if (b.low < pMin) pMin = b.low; if (b.high > pMax) pMax = b.high; });
    if (!(pMax > pMin)) return null;
    const step = (pMax - pMin) / numBins;
    const vols = new Array(numBins).fill(0);
    barsSlice.forEach(function(b) {
      const v = Math.max(1, b.volume || 1);
      const s = Math.max(0, Math.min(numBins - 1, Math.floor((b.low - pMin) / step)));
      const e = Math.max(0, Math.min(numBins - 1, Math.floor((b.high - pMin) / step)));
      const span = e - s + 1;
      for (let k = s; k <= e; k++) vols[k] += v / span;
    });
    let pocIdx = 0;
    for (let k = 1; k < numBins; k++) if (vols[k] > vols[pocIdx]) pocIdx = k;
    const totalV = vols.reduce(function(a, b) { return a + b; }, 0);
    let acc = vols[pocIdx], loI = pocIdx, hiI = pocIdx;
    while (acc < 0.70 * totalV && (loI > 0 || hiI < numBins - 1)) {
      const vd = loI > 0 ? vols[loI - 1] : -1;
      const vu = hiI < numBins - 1 ? vols[hiI + 1] : -1;
      if (vu >= vd && hiI < numBins - 1) { hiI++; acc += vols[hiI]; }
      else if (loI > 0) { loI--; acc += vols[loI]; }
      else break;
    }
    const maxV = Math.max(1e-9, vols[pocIdx]);
    const bins = [];
    for (let k = 0; k < numBins; k++) {
      bins.push({
        price_low: pMin + k * step,
        price_high: pMin + (k + 1) * step,
        rel_volume: vols[k] / maxV,
        is_poc: k === pocIdx,
        in_value_area: k >= loI && k <= hiI
      });
    }
    return { poc_price: pMin + (pocIdx + 0.5) * step, vah_price: pMin + (hiI + 1) * step, val_price: pMin + loI * step, bins: bins };
  }

  function computeAnchoredVwapSeries(allBars, startIdx) {
    const out = new Array(allBars.length).fill(null);
    let pv = 0, vv = 0;
    for (let i = Math.max(0, startIdx); i < allBars.length; i++) {
      const b = allBars[i];
      const tp = (b.high + b.low + b.close) / 3.0;
      const v = b.volume || 0;
      pv += tp * v; vv += v;
      out[i] = vv > 0 ? (pv / vv) : b.close;
    }
    return out;
  }

  function focusChartOnDay(dayStr) {
    if (!dayStr) return;
    timeframe = '1D';
    activeReplayIdx = replays.length;
    stepReplayActive = false;
    updateTimeframeButtons();
    const idx = dailyBars.findIndex(function(b) { return b.day >= dayStr; });
    if (idx >= 0) {
      viewCount = Math.min(dailyBars.length, 65);
      viewStart = Math.max(0, Math.min(dailyBars.length - viewCount, idx - Math.floor(viewCount * 0.4)));
      layers.bt_trades = true;
      drawChart();
      canvas.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  // ---------------- If-Then Net R:R Calculator (Bidirectional Sync with Position Tool) ----------------
  const rrEntryEl = document.getElementById('rrEntryInput');
  const rrStopEl = document.getElementById('rrStopInput');
  const rrTargetEl = document.getElementById('rrTargetInput');
  const rrSharesEl = document.getElementById('rrSharesInput');
  const rrGridEl = document.getElementById('rrResultGrid');
  const rrMm = tb.market_microstructure || {};
  const rrVetoed = !!(debate && debate.risk_officer_veto);
  if (!rrVetoed) {
    if (tb.entry_zone && tb.entry_zone.length === 2 && isNum(tb.entry_zone[1])) rrEntryEl.value = Number(tb.entry_zone[1]).toFixed(pDec);
    if (isNum(tb.stop_loss_barrier)) rrStopEl.value = Number(tb.stop_loss_barrier).toFixed(pDec);
    if (isNum(tb.take_profit_1)) rrTargetEl.value = Number(tb.take_profit_1).toFixed(pDec);
    const sizingRec = tb.position_sizing && tb.position_sizing.recommended_shares;
    if (isNum(sizingRec) && sizingRec > 0) rrSharesEl.value = sizingRec;
    else if (isNum(rrMm.lot_size)) rrSharesEl.value = rrMm.lot_size;
  }

  function updateRrCalculator(fromCanvas) {
    rrGridEl.textContent = '';
    if (rrVetoed) addKv(rrGridEl, '风控状态', '风控否决：不预填计划价位，以下只作自行试算');
    const feeKeys = ['commission_bps', 'stamp_duty_buy_bps', 'stamp_duty_sell_bps', 'min_commission_per_leg', 'regulatory_levies_buy_bps', 'regulatory_levies_sell_bps'];
    if (!feeKeys.every(function(k) { return isNum(rrMm[k]); })) {
      addKv(rrGridEl, '试算', 'result.json 缺少费率参数，无法试算');
      return;
    }
    const e = parseFloat(rrEntryEl.value), s = parseFloat(rrStopEl.value), t = parseFloat(rrTargetEl.value);
    const sh = parseInt(rrSharesEl.value, 10) || (isNum(rrMm.lot_size) ? rrMm.lot_size : 100);
    if (!(e > 0 && s > 0 && t > 0 && sh > 0) || e === s) {
      addKv(rrGridEl, '试算', '请输入入场、止损、目标与股数，或在左侧选多/空仓位工具画框');
      return;
    }
    if ((s - e) * (t - e) >= 0) {
      addKv(rrGridEl, '试算错误', '点位方向矛盾：做多需「止损 < 入场 < 目标」，做空需「目标 < 入场 < 止损」');
      return;
    }
    const notionalEntry = e * sh, notionalTarget = t * sh, notionalStop = s * sh;
    const buyFee = Math.max(rrMm.min_commission_per_leg, notionalEntry * (rrMm.commission_bps / 10000.0)) + notionalEntry * ((rrMm.stamp_duty_buy_bps + rrMm.regulatory_levies_buy_bps) / 10000.0);
    const sellFeeTarget = Math.max(rrMm.min_commission_per_leg, notionalTarget * (rrMm.commission_bps / 10000.0)) + notionalTarget * ((rrMm.stamp_duty_sell_bps + rrMm.regulatory_levies_sell_bps) / 10000.0);
    const sellFeeStop = Math.max(rrMm.min_commission_per_leg, notionalStop * (rrMm.commission_bps / 10000.0)) + notionalStop * ((rrMm.stamp_duty_sell_bps + rrMm.regulatory_levies_sell_bps) / 10000.0);
    const totalCostTarget = buyFee + sellFeeTarget;
    const totalCostStop = buyFee + sellFeeStop;
    const feePerShareTarget = totalCostTarget / sh, feePerShareStop = totalCostStop / sh;
    const grossRisk = Math.abs(e - s), grossReward = Math.abs(t - e);
    const netReward = Math.max(0, grossReward - feePerShareTarget);
    const netRr = netReward / (grossRisk + feePerShareStop);
    addKv(rrGridEl, '往返总摩擦 (含规费/最低佣金)', totalCostTarget.toFixed(2) + ' ' + (meta.currency || '') + ' (' + ((totalCostTarget / notionalEntry) * 100).toFixed(2) + '%)');
    addKv(rrGridEl, '保本价 (Breakeven)', (s < e ? e + feePerShareTarget : e - feePerShareTarget).toFixed(pDec));
    addKv(rrGridEl, '毛盈亏比 / 扣费净盈亏比', (grossReward / grossRisk).toFixed(2) + 'R / ' + netRr.toFixed(2) + 'R');
    addKv(rrGridEl, '止损含费最大亏 / 达目标净盈', '-' + ((grossRisk * sh) + totalCostStop).toFixed(2) + ' / +' + Math.max(0, (grossReward * sh) - totalCostTarget).toFixed(2));
    if (!fromCanvas) {
      for (let i = drawings.length - 1; i >= 0; i--) {
        if (drawings[i].tool === 'long_pos' || drawings[i].tool === 'short_pos') {
          drawings[i].entry = e; drawings[i].stop = s; drawings[i].target = t;
          saveDrawings();
          drawChart();
          break;
        }
      }
    }
  }
  [rrEntryEl, rrStopEl, rrTargetEl, rrSharesEl].forEach(function(el) {
    el.addEventListener('input', function() { updateRrCalculator(false); });
  });
  updateRrCalculator(true);

  // ---------------- Controls Wiring ----------------
  const indDrop = document.getElementById('indicatorDropdown');
  document.getElementById('indicatorMenuBtn').addEventListener('click', function(ev) {
    ev.stopPropagation();
    indDrop.classList.toggle('open');
  });
  document.addEventListener('click', function(ev) {
    if (!indDrop.contains(ev.target)) indDrop.classList.remove('open');
  });

  document.querySelectorAll('#layerControls input[type=checkbox]').forEach(function(cb) {
    const lk = cb.getAttribute('data-layer');
    if (lk in layers) cb.checked = !!layers[lk];
    cb.addEventListener('change', function() {
      layers[lk] = cb.checked;
      drawChart();
    });
  });

  function updateTimeframeButtons() {
    document.querySelectorAll('[data-tf]').forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-tf') === timeframe); });
  }
  document.querySelectorAll('[data-tf]').forEach(function(b) {
    b.addEventListener('click', function() {
      const tf = b.getAttribute('data-tf');
      if (tf === '1W' && !weeklyBars.length) return;
      if (tf === '1M' && !monthlyBars.length) return;
      timeframe = tf;
      updateTimeframeButtons();
      resetViewport();
      drawChart();
    });
  });
  document.querySelectorAll('[data-cstyle]').forEach(function(b) {
    b.addEventListener('click', function() {
      candleStyle = b.getAttribute('data-cstyle');
      document.querySelectorAll('[data-cstyle]').forEach(function(x) { x.classList.toggle('active', x === b); });
      drawChart();
    });
  });
  document.querySelectorAll('[data-scale]').forEach(function(b) {
    b.addEventListener('click', function() {
      scaleMode = b.getAttribute('data-scale');
      document.querySelectorAll('[data-scale]').forEach(function(x) { x.classList.toggle('active', x === b); });
      drawChart();
    });
  });

  // Subchart multi-pane toggles + preset cycler (preserves subchartModeBtn contract)
  const SUB_PRESETS = [['vol'], ['vol', 'macd'], ['vol', 'rsi', 'macd'], ['vol', 'kdj', 'obv'], ['vol', 'adx', 'sqz']];
  let subPresetIdx = 1;
  function syncSubPills() {
    document.querySelectorAll('.sub-pill').forEach(function(p) {
      p.classList.toggle('active', activeSubcharts.indexOf(p.getAttribute('data-sub')) >= 0);
    });
    const btn = document.getElementById('subchartModeBtn');
    btn.textContent = '副图(' + activeSubcharts.length + '): ' + (activeSubcharts.join('+').toUpperCase() || '无');
  }
  document.getElementById('subchartModeBtn').addEventListener('click', function() {
    subPresetIdx = (subPresetIdx + 1) % SUB_PRESETS.length;
    activeSubcharts = SUB_PRESETS[subPresetIdx].slice();
    syncSubPills();
    drawChart();
  });
  document.querySelectorAll('.sub-pill').forEach(function(p) {
    p.addEventListener('click', function() {
      const s = p.getAttribute('data-sub');
      const idx = activeSubcharts.indexOf(s);
      if (idx >= 0) { activeSubcharts.splice(idx, 1); }
      else {
        if (activeSubcharts.length >= 3) activeSubcharts.shift();
        activeSubcharts.push(s);
      }
      syncSubPills();
      drawChart();
    });
  });
  syncSubPills();

  const viewModes = compareData && compareData.series && compareData.series.length ? ['main', 'rs', 'compare'] : ['main', 'rs'];
  const VIEW_LABELS = { main: '视图: 标的主图', rs: '视图: 相对强弱(RS)', compare: '视图: 叠加对比(' + (compareData ? compareData.symbol : '') + ')' };
  document.getElementById('viewModeBtn').addEventListener('click', function(ev) {
    viewMode = viewModes[(viewModes.indexOf(viewMode) + 1) % viewModes.length];
    ev.target.textContent = VIEW_LABELS[viewMode];
    drawChart();
  });
  document.getElementById('zoneScaleBtn').addEventListener('click', function(ev) {
    zoneScale = zoneScale === 'MAJOR' ? 'MINOR' : 'MAJOR';
    ev.target.textContent = zoneScale === 'MAJOR' ? '价区: 主级别' : '价区: 次级别';
    drawChart();
  });
  document.getElementById('themeBtn').addEventListener('click', function(ev) {
    const next = isLightTheme() ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', next);
    ev.target.textContent = next === 'light' ? '主题: 浅色' : '主题: 深色';
    drawChart();
    if (document.getElementById('tabStrategy').classList.contains('active')) renderStrategyTester();
  });
  document.getElementById('sidebarBtn').addEventListener('click', function() {
    document.getElementById('workspaceRoot').classList.toggle('sidebar-collapsed');
    drawChart();
  });
  document.getElementById('fullscreenBtn').addEventListener('click', function() {
    document.body.classList.toggle('fullscreen-mode');
    drawChart();
  });
  document.getElementById('resetViewBtn').addEventListener('click', function() { resetViewport(); drawChart(); });
  document.getElementById('exportPngBtn').addEventListener('click', function() {
    const link = document.createElement('a');
    link.download = (meta.symbol || 'chart').replace(/[^A-Za-z0-9_-]/g, '_') + '_tv_dashboard.png';
    link.href = canvas.toDataURL('image/png');
    link.click();
  });

  // Drawing Toolbar Buttons
  const drawHint = document.getElementById('drawHint');
  const TOOL_HINTS = {
    measure: '标尺模式：在画布上按下并拖拽两点测量涨跌幅、价差、ATR 倍数与成交量（或任意模式按住 Shift 拖拽）',
    trendline: '趋势线：点击起点并拖拽至终点',
    hline: '水平射线：点击画布任意价位放置水平支撑/阻力线',
    rect: '价格区间矩形：按下并拖拽绘制供需区间',
    fib: '斐波那契回撤：拖拽高低点生成 0.236~0.786 回撤阶梯',
    avwap_click: '锚定 VWAP：点击任意一根 K 线绘制自该日开始的 AVWAP',
    frvp: '固定区间成交分布(FRVP)：拖拽两个日期区间计算局部 POC/VAH/VAL',
    long_pos: '多头仓位工具：点击放置多头盈亏框，之后可上下拖动 Entry/SL/TP 三条柄线联动右侧试算器',
    short_pos: '空头仓位工具：点击放置空头盈亏框，之后可上下拖动 Entry/SL/TP 三条柄线联动右侧试算器'
  };
  function setActiveTool(t) {
    activeTool = t;
    draftDraw = null;
    if (t !== 'measure') measureBox = null;
    document.querySelectorAll('.draw-btn[data-tool]').forEach(function(b) {
      b.classList.toggle('active', b.getAttribute('data-tool') === t);
    });
    if (TOOL_HINTS[t]) { drawHint.textContent = TOOL_HINTS[t]; drawHint.style.display = 'block'; }
    else drawHint.style.display = 'none';
    drawChart();
  }
  document.querySelectorAll('.draw-btn[data-tool]').forEach(function(b) {
    b.addEventListener('click', function() { setActiveTool(b.getAttribute('data-tool')); });
  });
  document.getElementById('magnetBtn').addEventListener('click', function(ev) {
    magnetOn = !magnetOn;
    ev.currentTarget.classList.toggle('active', magnetOn);
  });
  document.getElementById('undoDrawBtn').addEventListener('click', function() {
    drawings.pop();
    saveDrawings();
    drawChart();
  });
  document.getElementById('clearDrawBtn').addEventListener('click', function() {
    drawings = [];
    measureBox = null;
    saveDrawings();
    drawChart();
  });

  // Replay Slider (Historical Zero-Lookahead Snapshots) + Step-by-Step Bar Replay
  const slider = document.getElementById('replaySlider');
  const replayLabel = document.getElementById('replayLabel');
  slider.max = String(replays.length);
  slider.value = String(replays.length);
  slider.addEventListener('input', function() {
    activeReplayIdx = parseInt(slider.value, 10);
    stepReplayActive = false;
    stopStepTimer();
    const isLive = activeReplayIdx === replays.length;
    document.querySelectorAll('#layerControls input[type=checkbox]').forEach(function(cb) {
      const lk = cb.getAttribute('data-layer');
      const liveOnly = (lk === 'scenarios' || lk === 'barriers' || lk === 'poc' || lk === 'smc' || lk === 'zones');
      if (liveOnly) {
        cb.disabled = !isLive;
        cb.parentElement.style.opacity = isLive ? '1' : '0.45';
      }
    });
    document.querySelectorAll('.live-scope-tag').forEach(function(tag) {
      tag.style.display = isLive ? 'none' : 'inline-block';
      tag.textContent = '最新截面 ' + meta.as_of;
    });
    if (isLive) {
      replayLabel.textContent = '最新截面 (' + meta.as_of + ')';
      b1.textContent = '大盘基准: ' + (bench.index_name || '') + ' (' + (bench.regime_label_cn || '') + ' ' + bench.regime_score + '分)';
      b2.textContent = liveScoreLabel + mtf.rule_score + '/100 (' + (dec.action_cn || '') + ')';
      document.getElementById('headerVerdict').textContent = liveVerdictText;
      renderRegimeGrid(null);
    } else {
      const snap = replays[activeReplayIdx];
      const hitTxt = (snap.terminal_within_80pct_band === null || snap.terminal_within_80pct_band === undefined) ? '待到期' : (snap.terminal_within_80pct_band ? '是' : '否');
      replayLabel.textContent = '历史回放: ' + snap.as_of + ' · 当时规则分 ' + snap.rule_score + '/100 (15日落入80%区间: ' + hitTxt + ')';
      b1.textContent = '大盘基准(' + snap.as_of + '): ' + (bench.index_name || '') + ' (' + (snap.benchmark_regime_score !== undefined ? snap.benchmark_regime_score : bench.regime_score) + '分)';
      b2.textContent = '当时规则分(' + snap.as_of + '): ' + snap.rule_score + '/100 (' + (snap.rating || '') + ')';
      document.getElementById('headerVerdict').textContent =
        '【历史截面回放：' + snap.as_of + ' · 当时收盘 ' + fmtPrice(snap.base_close) + ' · 当时规则分 ' + snap.rule_score + '/100 (' + (snap.rating || '') + ')】 主图与15日波动区间已切回该历史日；标有「最新截面」的卡片固定展示 ' + meta.as_of + ' 数据。';
      renderRegimeGrid(snap);
    }
    resetViewport();
    drawChart();
  });

  function stopStepTimer() {
    if (stepReplayTimer) { clearInterval(stepReplayTimer); stepReplayTimer = null; }
    const pb = document.getElementById('barReplayPlayBtn');
    if (pb) pb.textContent = '▶ 播放';
  }
  document.getElementById('barReplayToggleBtn').addEventListener('click', function(ev) {
    stepReplayActive = !stepReplayActive;
    stopStepTimer();
    if (stepReplayActive) {
      timeframe = '1D'; updateTimeframeButtons();
      activeReplayIdx = replays.length; slider.value = String(replays.length);
      stepReplayEnd = Math.max(25, Math.floor(dailyBars.length * 0.65));
      ev.target.classList.add('active');
      replayLabel.textContent = '逐根复盘: 截至 ' + dailyBars[stepReplayEnd - 1].day + ' (' + stepReplayEnd + '/' + dailyBars.length + ')';
    } else {
      ev.target.classList.remove('active');
      replayLabel.textContent = '最新截面 (' + meta.as_of + ')';
    }
    resetViewport();
    drawChart();
  });
  document.getElementById('barReplayStepBtn').addEventListener('click', function() {
    if (!stepReplayActive) { document.getElementById('barReplayToggleBtn').click(); return; }
    if (stepReplayEnd < dailyBars.length) {
      stepReplayEnd++;
      replayLabel.textContent = '逐根复盘: 截至 ' + dailyBars[stepReplayEnd - 1].day + ' (' + stepReplayEnd + '/' + dailyBars.length + ')';
      viewStart = Math.max(0, stepReplayEnd - viewCount);
      drawChart();
    } else stopStepTimer();
  });
  document.getElementById('barReplayPlayBtn').addEventListener('click', function(ev) {
    if (!stepReplayActive) document.getElementById('barReplayToggleBtn').click();
    if (stepReplayTimer) { stopStepTimer(); return; }
    ev.target.textContent = '⏸ 暂停';
    stepReplayTimer = setInterval(function() {
      if (stepReplayEnd < dailyBars.length) {
        stepReplayEnd++;
        replayLabel.textContent = '逐根复盘: 截至 ' + dailyBars[stepReplayEnd - 1].day + ' (' + stepReplayEnd + '/' + dailyBars.length + ')';
        viewStart = Math.max(0, stepReplayEnd - viewCount);
        drawChart();
      } else stopStepTimer();
    }, stepReplaySpeed);
  });
  document.getElementById('barReplaySpeedBtn').addEventListener('click', function(ev) {
    const speeds = [600, 300, 140];
    const labels = ['1x', '2x', '4x'];
    const ni = (speeds.indexOf(stepReplaySpeed) + 1) % speeds.length;
    stepReplaySpeed = speeds[ni];
    ev.target.textContent = labels[ni];
    if (stepReplayTimer) { stopStepTimer(); document.getElementById('barReplayPlayBtn').click(); }
  });

  // ---------------- Core Chart Drawing Engine ----------------
  let chartGeom = null;
  resetViewport();

  function drawChart(hoverX, hoverY) {
    const numSub = activeSubcharts.length;
    const W = 1440;
    const mainH = 510;
    const subH = 112;
    const subGap = 14;
    const H = 34 + mainH + 26 + (numSub > 0 ? numSub * (subH + subGap) + 12 : 16);
    if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; }
    const tc = themeColors();
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = tc.bg;
    ctx.fillRect(0, 0, W, H);

    const padL = 64, padR = 164, padT = 30, mainB = padT + mainH;
    const plotW = W - padL - padR;

    if (viewMode === 'rs' && bench.rs_series && bench.rs_series.length > 5) {
      drawLineComparison(W, H, padL, padR, padT, mainB, bench.rs_series, [
        ['target_norm', '#38bdf8', meta.name + ' (起点=100)'],
        ['benchmark_norm', '#94a3b8', (bench.index_name || '基准') + ' (起点=100)'],
        ['rs_line', '#facc15', '相对强弱 RS Line']
      ], '标的 vs 大盘基准 归一化相对强弱对比 (起点=100)');
      return;
    }
    if (viewMode === 'compare' && compareData && compareData.series && compareData.series.length > 5) {
      const cMap = {};
      compareData.series.forEach(function(r) { cMap[r.day] = r.norm; });
      const aligned = [];
      let baseT = null;
      dailyBars.forEach(function(b) {
        if (cMap[b.day] !== undefined) {
          if (baseT === null) baseT = b.close;
          aligned.push({ day: b.day, t_norm: Number((b.close / baseT * 100).toFixed(2)), c_norm: cMap[b.day] });
        }
      });
      drawLineComparison(W, H, padL, padR, padT, mainB, aligned, [
        ['t_norm', '#38bdf8', meta.name + ' (' + meta.symbol + ')'],
        ['c_norm', '#f97316', compareData.name + ' (' + compareData.symbol + ')']
      ], '叠加对比 (+Compare · 归一化起点=100)');
      return;
    }

    const fullSrc = currentSourceBars();
    if (!fullSrc.length) return;
    const totalSrc = fullSrc.length;
    viewCount = Math.max(15, Math.min(totalSrc, Math.round(viewCount)));
    viewStart = Math.max(0, Math.min(totalSrc - viewCount, Math.round(viewStart)));
    const visRaw = fullSrc.slice(viewStart, viewStart + viewCount);
    const visBars = candleStyle === 'heikin' ? toHeikinAshi(visRaw) : visRaw;
    const isLiveDaily = (timeframe === '1D' && activeReplayIdx === replays.length && !stepReplayActive);
    const showFuture = (timeframe === '1D' && !stepReplayActive && (viewStart + viewCount >= totalSrc));

    let activeFp = fp;
    let realizedCloses = [];
    if (activeReplayIdx < replays.length) {
      const snap = replays[activeReplayIdx];
      activeFp = { horizon_dates: snap.horizon_dates, q10: snap.q10, q25: snap.q25, base_median_q50: snap.q50, optimistic_q75: snap.q75, q90: snap.q90 };
      realizedCloses = snap.realized_closes || [];
    }
    const hBars = showFuture && activeFp && activeFp.horizon_dates ? activeFp.horizon_dates.length : 0;
    const histW = showFuture ? plotW * 0.74 : plotW;
    const futW = showFuture ? plotW * 0.26 : 0;
    const nVis = visBars.length;
    const stepH = histW / Math.max(1, nVis);
    const stepF = hBars > 0 ? futW / Math.max(1, hBars + 1) : 0;
    function xOfVis(i) { return padL + (i + 0.5) * stepH; }
    function xOfGlobal(gIdx) { return padL + (gIdx - viewStart + 0.5) * stepH; }
    function xOfFut(stepIdx) { return padL + histW + (stepIdx + 1) * stepF; }

    // Price transform for Linear / Log / Pct scales
    const basePctRef = visRaw[0] ? Math.max(1e-6, visRaw[0].close) : 1.0;
    function pTransform(p) {
      if (scaleMode === 'log') return Math.log(Math.max(1e-6, p));
      if (scaleMode === 'pct') return (p / basePctRef - 1.0) * 100.0;
      return p;
    }
    function pInverse(t) {
      if (scaleMode === 'log') return Math.exp(t);
      if (scaleMode === 'pct') return basePctRef * (1.0 + t / 100.0);
      return t;
    }
    function fmtAxis(p) {
      if (scaleMode === 'pct') {
        const pct = (p / basePctRef - 1.0) * 100.0;
        return (pct >= 0 ? '+' : '') + pct.toFixed(1) + '%';
      }
      return fmtPrice(p);
    }

    const prices = [];
    visBars.forEach(function(b) {
      prices.push(b.high, b.low);
      if (layers.ma) [b.ma20, b.ma60, b.ma120, b.ma250].forEach(function(m) { if (isNum(m)) prices.push(m); });
      if (layers.ema) [b.ema20, b.ema50, b.ema200].forEach(function(m) { if (isNum(m)) prices.push(m); });
      if (layers.bb) [b.bb_u, b.bb_l].forEach(function(m) { if (isNum(m)) prices.push(m); });
      if (layers.kc) [b.kc_u, b.kc_l].forEach(function(m) { if (isNum(m)) prices.push(m); });
    });
    if (showFuture && layers.conformal && activeFp && activeFp.q10 && activeFp.q90) {
      activeFp.q10.forEach(function(p) { if (isNum(p)) prices.push(p); });
      activeFp.q90.forEach(function(p) { if (isNum(p)) prices.push(p); });
    }
    realizedCloses.forEach(function(p) { if (isNum(p)) prices.push(p); });

    const tVals = prices.map(pTransform);
    let tMin = Math.min.apply(null, tVals), tMax = Math.max.apply(null, tVals);
    let tSpan = Math.max(1e-5, tMax - tMin);
    const tMid = (tMin + tMax) / 2.0 + yPanFrac * tSpan;
    const halfSpan = (tSpan * 0.58) / Math.max(0.25, Math.min(4.0, yScaleMult));
    tMin = tMid - halfSpan;
    tMax = tMid + halfSpan;
    const pMin = pInverse(tMin), pMax = pInverse(tMax);

    function yOfPrice(p) { return mainB - ((pTransform(p) - tMin) / Math.max(1e-9, tMax - tMin)) * (mainB - padT); }
    function priceOfY(y) { return pInverse(tMin + ((mainB - y) / Math.max(1, mainB - padT)) * (tMax - tMin)); }
    function edgeMark(p) { return p > pMax ? '▲ ' : (p < pMin ? '▼ ' : ''); }
    function clipMain() { ctx.save(); ctx.beginPath(); ctx.rect(padL, padT, plotW, mainB - padT); ctx.clip(); }
    function clipHist() { ctx.save(); ctx.beginPath(); ctx.rect(padL, padT, histW, mainB - padT); ctx.clip(); }

    const rightLabels = [];
    function addRightLabel(text, price, color) {
      if (!isNum(price)) return;
      rightLabels.push({ text: edgeMark(price) + text + ' ' + fmtPrice(price), color: color, y: yOfPrice(price) });
    }
    function spreadLabels(list, minGap, top, bottom) {
      list.sort(function(a, b) { return a.y - b.y; });
      for (let i = 0; i < list.length; i++) {
        list[i].y = Math.max(top, list[i].y);
        if (i > 0) list[i].y = Math.max(list[i].y, list[i - 1].y + minGap);
      }
      for (let i = list.length - 1; i >= 0; i--) {
        list[i].y = Math.min(list[i].y, i === list.length - 1 ? bottom : list[i + 1].y - minGap);
      }
    }

    chartGeom = {
      W: W, H: H, padL: padL, padR: padR, padT: padT, mainB: mainB, plotW: plotW, histW: histW, futW: futW,
      nVis: nVis, hBars: hBars, stepH: stepH, stepF: stepF, viewStart: viewStart, fullSrc: fullSrc,
      visRaw: visRaw, visBars: visBars, activeFp: activeFp, showFuture: showFuture,
      xOfVis: xOfVis, xOfGlobal: xOfGlobal, xOfFut: xOfFut, yOfPrice: yOfPrice, priceOfY: priceOfY
    };

    // Plot background & horizontal grid
    ctx.fillStyle = tc.bg;
    ctx.fillRect(padL, padT, histW, mainB - padT);
    if (showFuture) {
      ctx.fillStyle = tc.futBg;
      ctx.fillRect(padL + histW, padT, futW, mainB - padT);
    }
    ctx.strokeStyle = tc.grid;
    ctx.lineWidth = 1;
    for (let g = 0; g <= 6; g++) {
      const gt = tMin + (tMax - tMin) * (g / 6);
      const gp = pInverse(gt);
      const gy = mainB - (g / 6) * (mainB - padT);
      ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(W - padR, gy); ctx.stroke();
      ctx.fillStyle = tc.muted;
      ctx.font = '11px monospace';
      ctx.fillText(fmtAxis(gp), 6, gy + 4);
    }

    // Future divider & +5/+10/+15 future time-node grid
    const divX = padL + histW;
    const futureTickOffsets = hBars > 0 ? [Math.max(1, Math.round(hBars / 3)), Math.max(2, Math.round(hBars * 2 / 3)), hBars] : [];
    if (showFuture) {
      ctx.strokeStyle = '#38bdf8';
      ctx.setLineDash([5, 5]);
      ctx.beginPath(); ctx.moveTo(divX, padT); ctx.lineTo(divX, mainB); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = '#38bdf8';
      ctx.font = 'bold 11px sans-serif';
      ctx.fillText('未来 ' + hBars + ' 日正常波动范围与条件路径', divX + 8, padT + 16);
      futureTickOffsets.forEach(function(fOff) {
        const fx = xOfFut(Math.min(hBars - 1, Math.max(0, fOff - 1)));
        ctx.save(); ctx.strokeStyle = 'rgba(148,163,184,0.22)'; ctx.setLineDash([4, 5]);
        ctx.beginPath(); ctx.moveTo(fx, padT + 22); ctx.lineTo(fx, mainB); ctx.stroke(); ctx.restore();
      });
    }

    // Helper: day -> visible bar index
    const dayToVis = {};
    visRaw.forEach(function(b, i) { dayToVis[b.day] = i; });
    function xStartForDay(dayStr) {
      if (!dayStr) return padL;
      for (let i = 0; i < visRaw.length; i++) if (visRaw[i].day >= dayStr) return xOfVis(i);
      return padL;
    }

    // ---- Overlay: Volume Profile Histogram (Static 120-bar OR Live Visible Range VPVR) ----
    if ((layers.poc || layers.vpvr) && (isLiveDaily || layers.vpvr)) {
      const vp = layers.vpvr ? computeRangeVolumeProfile(visRaw, 24) : REPORT.volume_profile;
      if (vp && vp.bins && vp.bins.length) {
        clipHist();
        const maxBarW = Math.min(130, histW * 0.22);
        vp.bins.forEach(function(bin) {
          const y1 = yOfPrice(bin.price_high), y2 = yOfPrice(bin.price_low);
          const bh = Math.max(2, Math.abs(y2 - y1) - 1);
          const bw = Math.max(2, (bin.rel_volume || 0) * maxBarW);
          ctx.fillStyle = bin.is_poc ? 'rgba(250, 204, 21, 0.58)' : (bin.in_value_area ? 'rgba(56, 189, 248, 0.24)' : 'rgba(148, 163, 184, 0.14)');
          ctx.fillRect(padL + histW - bw, Math.min(y1, y2), bw, bh);
        });
        const yPoc = yOfPrice(vp.poc_price);
        ctx.strokeStyle = 'rgba(250, 204, 21, 0.78)';
        ctx.lineWidth = 1.3;
        ctx.setLineDash([6, 4]);
        ctx.beginPath(); ctx.moveTo(padL, yPoc); ctx.lineTo(W - padR, yPoc); ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
        addRightLabel(layers.vpvr ? 'VPVR POC' : 'POC', vp.poc_price, '#facc15');
      }
    }

    // ---- Overlay: Ichimoku Cloud ----
    if (layers.ichimoku) {
      clipHist();
      for (let i = 1; i < nVis; i++) {
        const a0 = visRaw[i - 1].ichi_a, b0 = visRaw[i - 1].ichi_b, a1 = visRaw[i].ichi_a, b1 = visRaw[i].ichi_b;
        if (!isNum(a0) || !isNum(b0) || !isNum(a1) || !isNum(b1)) continue;
        ctx.fillStyle = (a1 >= b1) ? 'rgba(16, 188, 132, 0.12)' : 'rgba(242, 68, 68, 0.12)';
        ctx.beginPath();
        ctx.moveTo(xOfVis(i - 1), yOfPrice(a0)); ctx.lineTo(xOfVis(i), yOfPrice(a1));
        ctx.lineTo(xOfVis(i), yOfPrice(b1)); ctx.lineTo(xOfVis(i - 1), yOfPrice(b0));
        ctx.closePath(); ctx.fill();
      }
      drawSeriesLine(visRaw, 'ichi_t', '#38bdf8', 1.2);
      drawSeriesLine(visRaw, 'ichi_k', '#f97316', 1.3);
      ctx.restore();
    }

    // ---- Overlay: Bollinger Bands & Keltner Channels ----
    if (layers.bb) {
      clipHist();
      ctx.fillStyle = 'rgba(56, 189, 248, 0.08)';
      ctx.beginPath();
      let started = false;
      for (let i = 0; i < nVis; i++) if (isNum(visRaw[i].bb_u)) { const x = xOfVis(i), y = yOfPrice(visRaw[i].bb_u); if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y); }
      for (let i = nVis - 1; i >= 0; i--) if (isNum(visRaw[i].bb_l)) ctx.lineTo(xOfVis(i), yOfPrice(visRaw[i].bb_l));
      if (started) { ctx.closePath(); ctx.fill(); }
      drawSeriesLine(visRaw, 'bb_u', 'rgba(56, 189, 248, 0.75)', 1.1);
      drawSeriesLine(visRaw, 'bb_m', 'rgba(148, 163, 184, 0.65)', 1.0, [4, 4]);
      drawSeriesLine(visRaw, 'bb_l', 'rgba(56, 189, 248, 0.75)', 1.1);
      ctx.restore();
    }
    if (layers.kc) {
      clipHist();
      drawSeriesLine(visRaw, 'kc_u', '#a78bfa', 1.1, [5, 4]);
      drawSeriesLine(visRaw, 'kc_l', '#a78bfa', 1.1, [5, 4]);
      // TTM Squeeze dots at bottom edge of main plot
      visRaw.forEach(function(b, i) {
        if (b.sqz_on === null || b.sqz_on === undefined) return;
        ctx.fillStyle = b.sqz_on ? '#ef4444' : '#10bc84';
        ctx.beginPath(); ctx.arc(xOfVis(i), mainB - 6, 2.5, 0, Math.PI * 2); ctx.fill();
      });
      ctx.restore();
    }

    // ---- Overlay: SMC (OB, FVG, CHoCH, EQH/EQL, Premium/Discount) ----
    if (layers.smc && REPORT.smc_structures && isLiveDaily) {
      clipHist();
      const bullObFill = isCnColor ? 'rgba(242, 68, 68, 0.14)' : 'rgba(16, 188, 132, 0.14)';
      const bearObFill = isCnColor ? 'rgba(16, 188, 132, 0.14)' : 'rgba(242, 68, 68, 0.14)';
      (REPORT.smc_structures.order_blocks || []).forEach(function(ob) {
        const y1 = yOfPrice(ob.zone[1]), y2 = yOfPrice(ob.zone[0]), x0 = xStartForDay(ob.day);
        ctx.fillStyle = ob.kind.indexOf('BULL') >= 0 ? bullObFill : bearObFill;
        ctx.fillRect(x0, Math.min(y1, y2), divX - x0, Math.max(4, Math.abs(y2 - y1)));
      });
      (REPORT.smc_structures.fvgs || []).forEach(function(fvg) {
        const y1 = yOfPrice(fvg.zone[1]), y2 = yOfPrice(fvg.zone[0]), x0 = xStartForDay(fvg.day);
        ctx.fillStyle = 'rgba(56, 189, 248, 0.12)';
        ctx.fillRect(x0, Math.min(y1, y2), divX - x0, Math.max(3, Math.abs(y2 - y1)));
      });
      // BOS & CHoCH horizontal dashed lines
      ((REPORT.smc_structures.structure_breaks || []).concat(REPORT.smc_structures.choch || [])).forEach(function(brk) {
        const isChoch = String(brk.type || '').indexOf('CHOCH') >= 0;
        const isBull = String(brk.type || '').indexOf('BULL') >= 0;
        const y = yOfPrice(brk.broken_level);
        const x0 = xStartForDay(brk.pivot_day);
        const x1 = xStartForDay(brk.day);
        ctx.strokeStyle = isChoch ? '#f59e0b' : (isBull ? UP_COL : DN_COL);
        ctx.lineWidth = isChoch ? 1.6 : 1.1;
        ctx.setLineDash(isChoch ? [3, 3] : [6, 4]);
        ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(Math.max(x1, x0 + 25), y); ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = ctx.strokeStyle;
        ctx.font = 'bold 10px sans-serif';
        ctx.fillText(isChoch ? 'CHoCH' : 'BOS', Math.min(divX - 42, (x0 + x1) / 2), y - 3);
      });
      // EQH / EQL liquidity pools
      (REPORT.smc_structures.liquidity_pools || []).forEach(function(pl) {
        const y = yOfPrice((pl.zone[0] + pl.zone[1]) / 2);
        ctx.strokeStyle = '#e879f9'; ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(divX, y); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = '#e879f9'; ctx.font = 'bold 10px monospace';
        ctx.fillText(pl.kind + (pl.swept ? '(已扫)' : ''), padL + 6, y - 3);
      });
      // Premium / Discount equilibrium line
      const pd = REPORT.smc_structures.premium_discount;
      if (pd && isNum(pd.equilibrium)) {
        const ye = yOfPrice(pd.equilibrium);
        ctx.strokeStyle = 'rgba(148,163,184,0.45)'; ctx.setLineDash([8, 6]);
        ctx.beginPath(); ctx.moveTo(padL, ye); ctx.lineTo(divX, ye); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = tc.muted; ctx.font = '10px monospace';
        ctx.fillText('EQ 50% ' + fmtPrice(pd.equilibrium), padL + 6, ye - 3);
      }
      ctx.restore();
    }

    // ---- Overlay: Tested Zones (Major / Minor) ----
    const TZ = REPORT.tested_zones;
    if (layers.zones && TZ && isLiveDaily) {
      const sc = (TZ.scales || []).find(function(s) { return s.scale === zoneScale; });
      clipHist();
      ((sc && sc.zones) || []).forEach(function(z) {
        if (!z.touches) return;
        const col = z.side === 'SUPPORT' ? UP_COL : DN_COL;
        const x0 = xStartForDay(z.touches[0].day);
        const yHi = yOfPrice(z.zone_high_price), yLo = yOfPrice(z.zone_low_price);
        ctx.globalAlpha = 0.16; ctx.fillStyle = col;
        ctx.fillRect(x0, Math.min(yHi, yLo), divX - x0, Math.max(3, Math.abs(yLo - yHi)));
        ctx.globalAlpha = 1;
        ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.setLineDash([5, 4]);
        [z.neckline_price, z.break_price].forEach(function(p) {
          if (!isNum(p)) return;
          const y = yOfPrice(p); ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(divX, y); ctx.stroke();
        });
        ctx.setLineDash([]);
        const offset = z.touch_count - z.touches.length;
        ctx.font = 'bold 10px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        z.touches.forEach(function(t, ti) {
          if (dayToVis[t.day] === undefined) return;
          const x = xOfVis(dayToVis[t.day]), y = yOfPrice(t.price);
          ctx.beginPath(); ctx.arc(x, y, 7, 0, Math.PI * 2);
          ctx.fillStyle = t.confirmed ? col : tc.bg; ctx.fill();
          ctx.lineWidth = 1.5; ctx.strokeStyle = col; ctx.stroke();
          ctx.fillStyle = t.confirmed ? tc.bg : col;
          ctx.fillText(String(ti === 0 ? 1 : ti + 1 + offset), x, y);
        });
        ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
        ctx.font = '11px sans-serif'; ctx.fillStyle = col;
        ctx.fillText(z.name_cn.split('（')[0] + ' · ' + z.state_cn, x0 + 4, Math.min(yHi, yLo) - 4);
      });
      ctx.restore();
    }

    // ---- Overlay: Pivot Points (Weekly / Monthly Classic) ----
    if (layers.pivots_pp && pivotPointsFull && isLiveDaily) {
      clipHist();
      const pp = (pivotPointsFull.monthly && pivotPointsFull.monthly.classic) || (pivotPointsFull.weekly && pivotPointsFull.weekly.classic);
      if (pp) {
        [['r2', '#f87171', 'M-R2'], ['r1', '#fb923c', 'M-R1'], ['p', '#facc15', 'M-P'], ['s1', '#38bdf8', 'M-S1'], ['s2', '#34d399', 'M-S2']].forEach(function(cfg) {
          const val = pp[cfg[0]];
          if (!isNum(val)) return;
          const y = yOfPrice(val);
          ctx.strokeStyle = cfg[1]; ctx.lineWidth = 1; ctx.setLineDash([4, 6]);
          ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(divX, y); ctx.stroke(); ctx.setLineDash([]);
          ctx.fillStyle = cfg[1]; ctx.font = '10px monospace';
          ctx.fillText(cfg[2] + ' ' + fmtPrice(val), padL + 8, y - 3);
        });
      }
      ctx.restore();
    }

    // ---- Candlesticks (Solid / Hollow / Heikin-Ashi) ----
    const barHalf = Math.max(1.2, Math.min(9, stepH * 0.36));
    clipHist();
    visBars.forEach(function(b, i) {
      const x = xOfVis(i);
      const yo = yOfPrice(b.open), yc = yOfPrice(b.close), yh = yOfPrice(b.high), yl = yOfPrice(b.low);
      const isUp = b.close >= b.open;
      const col = isUp ? UP_COL : DN_COL;
      ctx.strokeStyle = col; ctx.lineWidth = 1.25;
      ctx.beginPath(); ctx.moveTo(x, yh); ctx.lineTo(x, yl); ctx.stroke();
      const topY = Math.min(yo, yc), bodyH = Math.max(1.8, Math.abs(yc - yo));
      if (candleStyle === 'hollow' && isUp) {
        ctx.fillStyle = tc.bg;
        ctx.fillRect(x - barHalf, topY, barHalf * 2, bodyH);
        ctx.strokeRect(x - barHalf, topY, barHalf * 2, bodyH);
      } else {
        ctx.fillStyle = col;
        ctx.fillRect(x - barHalf, topY, barHalf * 2, bodyH);
      }
    });

    function drawSeriesLine(arr, key, col, lw, dash) {
      ctx.save();
      ctx.strokeStyle = col; ctx.lineWidth = lw || 1.4;
      if (dash) ctx.setLineDash(dash);
      ctx.beginPath();
      let started = false;
      arr.forEach(function(b, i) {
        const v = b[key];
        if (isNum(v)) {
          const x = xOfVis(i), y = yOfPrice(v);
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
      });
      ctx.stroke();
      ctx.restore();
    }

    // ---- MA / EMA / Supertrend / AVWAP ----
    if (layers.ma) {
      [['ma20', '#facc15'], ['ma60', '#c084fc'], ['ma120', '#94a3b8'], ['ma250', '#e879f9']].forEach(function(c) { drawSeriesLine(visRaw, c[0], c[1], 1.4); });
    }
    if (layers.ema) {
      [['ema20', '#22d3ee'], ['ema50', '#fb923c'], ['ema200', '#f43f5e']].forEach(function(c) { drawSeriesLine(visRaw, c[0], c[1], 1.4, [3, 2]); });
    }
    if (layers.supertrend) {
      for (let i = 1; i < nVis; i++) {
        const p0 = visRaw[i - 1].st_line, p1 = visRaw[i].st_line, d1 = visRaw[i].st_dir;
        if (!isNum(p0) || !isNum(p1)) continue;
        ctx.strokeStyle = d1 > 0 ? UP_COL : DN_COL;
        ctx.lineWidth = 2.0;
        ctx.beginPath(); ctx.moveTo(xOfVis(i - 1), yOfPrice(p0)); ctx.lineTo(xOfVis(i), yOfPrice(p1)); ctx.stroke();
      }
    }
    if (layers.avwap) {
      drawSeriesLine(visRaw, 'vwap20', '#fbbf24', 1.3, [2, 2]);
      drawSeriesLine(visRaw, 'avwap_ytd', '#38bdf8', 1.8);
      drawSeriesLine(visRaw, 'avwap_swing_high', '#f472b6', 1.5, [5, 3]);
      drawSeriesLine(visRaw, 'avwap_swing_low', '#34d399', 1.5, [5, 3]);
    }

    // ---- Structure: Kernel Smooth & Wedge Rails ----
    if (layers.structure) {
      drawSeriesLine(visRaw, 'kernel_smooth', 'rgba(56, 189, 248, 0.72)', 1.4);
      const w = (ind.structure_levels || {}).wedge_structure;
      if (w && w.upper && w.lower && isLiveDaily) {
        const structBars = (REPORT.quality && REPORT.quality.structure_bars) ? REPORT.quality.structure_bars : 120;
        const winOff = totalSrc - structBars;
        function drawRail(rail, todayPrice, color) {
          const gStart = rail.start.idx + winOff;
          const gEnd = totalSrc - 1;
          ctx.strokeStyle = color; ctx.lineWidth = 2.0;
          ctx.beginPath();
          ctx.moveTo(xOfGlobal(gStart), yOfPrice(rail.start.price));
          ctx.lineTo(xOfGlobal(gEnd), yOfPrice(todayPrice));
          ctx.stroke();
        }
        drawRail(w.upper, w.upper_today, '#ff9f43');
        drawRail(w.lower, w.lower_today, '#38bdf8');
      }
    }

    // ---- Events: Corporate Dividends/Splits, HH/HL/LH/LL, Candle Markers, Gaps ----
    if (layers.events && isLiveDaily) {
      // Recent Gaps
      ((ind.structure_levels || {}).recent_gaps || []).forEach(function(g) {
        if (!g.zone || g.zone.length < 2) return;
        const x0 = xStartForDay(g.day), y1 = yOfPrice(g.zone[1]), y2 = yOfPrice(g.zone[0]);
        ctx.fillStyle = 'rgba(250, 204, 21, 0.11)';
        ctx.fillRect(x0, Math.min(y1, y2), divX - x0, Math.max(2, Math.abs(y2 - y1)));
      });
      // Pivot HH/HL/LH/LL labels
      ((REPORT.smc_structures || {}).pivot_labels || []).forEach(function(pl) {
        if (dayToVis[pl.day] === undefined) return;
        const x = xOfVis(dayToVis[pl.day]), y = yOfPrice(pl.price);
        const isH = pl.kind === 'H';
        ctx.fillStyle = (pl.label === 'HH' || pl.label === 'HL') ? UP_COL : ((pl.label === 'LL' || pl.label === 'LH') ? DN_COL : '#e879f9');
        ctx.font = 'bold 10px monospace';
        ctx.textAlign = 'center';
        ctx.fillText(pl.label, x, isH ? y - 7 : y + 13);
      });
      ctx.textAlign = 'left';
      // Candlestick & Divergence Markers
      allPats.forEach(function(p) {
        const d = p.observed_at;
        if (!d || dayToVis[d] === undefined) return;
        const bi = dayToVis[d], b = visRaw[bi], x = xOfVis(bi);
        const isBull = p.direction === 'BULLISH', isBear = p.direction === 'BEARISH';
        ctx.fillStyle = isBull ? UP_COL : (isBear ? DN_COL : '#facc15');
        ctx.font = 'bold 11px sans-serif'; ctx.textAlign = 'center';
        ctx.fillText(isBull ? '▲' : (isBear ? '▼' : '◆'), x, isBull ? yOfPrice(b.low) + 14 : yOfPrice(b.high) - 6);
      });
      ctx.textAlign = 'left';
      // Corporate events D / S on bottom of main chart
      corpEvents.forEach(function(ev) {
        if (dayToVis[ev.day] === undefined) return;
        const x = xOfVis(dayToVis[ev.day]), y = mainB - 14;
        ctx.beginPath(); ctx.arc(x, y, 8, 0, Math.PI * 2);
        ctx.fillStyle = ev.kind === 'SPLIT' ? '#a855f7' : '#0284c7'; ctx.fill();
        ctx.fillStyle = '#ffffff'; ctx.font = 'bold 10px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText(ev.kind === 'SPLIT' ? 'S' : 'D', x, y);
      });
      ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
    }

    // ---- Backtest Trade Markers Overlay ----
    if (layers.bt_trades && btViz && btViz.all_trades && isLiveDaily) {
      btViz.all_trades.forEach(function(tr) {
        const ei = dayToVis[tr.entry_day], xi = dayToVis[tr.exit_day];
        if (ei !== undefined && isNum(tr.entry_price)) {
          const x = xOfVis(ei), y = yOfPrice(tr.entry_price);
          ctx.fillStyle = '#38bdf8';
          ctx.beginPath(); ctx.moveTo(x, y + 6); ctx.lineTo(x - 5, y + 15); ctx.lineTo(x + 5, y + 15); ctx.closePath(); ctx.fill();
        }
        if (xi !== undefined && isNum(tr.exit_price)) {
          const x = xOfVis(xi), y = yOfPrice(tr.exit_price);
          ctx.fillStyle = tr.net_return_pct >= 0 ? '#10bc84' : '#f24444';
          ctx.beginPath(); ctx.moveTo(x, y - 6); ctx.lineTo(x - 5, y - 15); ctx.lineTo(x + 5, y - 15); ctx.closePath(); ctx.fill();
        }
        if (ei !== undefined && xi !== undefined && isNum(tr.entry_price) && isNum(tr.exit_price)) {
          ctx.strokeStyle = tr.net_return_pct >= 0 ? 'rgba(16,188,132,0.55)' : 'rgba(242,68,68,0.55)';
          ctx.lineWidth = 1.4; ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(xOfVis(ei), yOfPrice(tr.entry_price)); ctx.lineTo(xOfVis(xi), yOfPrice(tr.exit_price)); ctx.stroke();
          ctx.setLineDash([]);
        }
      });
    }

    // ---- User Drawings (Trendline, HLine, Rect, Fib, Click-AVWAP, FRVP, Draggable Position Box) ----
    function renderDrawingItem(d, isDraft) {
      ctx.save();
      if (d.tool === 'hline') {
        const y = yOfPrice(d.price);
        ctx.strokeStyle = '#38bdf8'; ctx.lineWidth = 1.5; ctx.setLineDash([6, 3]);
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke(); ctx.setLineDash([]);
        addRightLabel('线', d.price, '#38bdf8');
      } else if (d.tool === 'trendline' && d.p1 && d.p2) {
        const x1 = xOfGlobal(d.p1.idx), y1 = yOfPrice(d.p1.price), x2 = xOfGlobal(d.p2.idx), y2 = yOfPrice(d.p2.price);
        ctx.strokeStyle = '#facc15'; ctx.lineWidth = 1.8;
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        ctx.fillStyle = '#facc15'; ctx.beginPath(); ctx.arc(x1, y1, 3.5, 0, Math.PI * 2); ctx.arc(x2, y2, 3.5, 0, Math.PI * 2); ctx.fill();
      } else if (d.tool === 'rect' && d.p1 && d.p2) {
        const x1 = xOfGlobal(d.p1.idx), y1 = yOfPrice(d.p1.price), x2 = xOfGlobal(d.p2.idx), y2 = yOfPrice(d.p2.price);
        ctx.fillStyle = 'rgba(56, 189, 248, 0.14)'; ctx.strokeStyle = '#38bdf8'; ctx.lineWidth = 1.2;
        ctx.fillRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
        ctx.strokeRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
      } else if (d.tool === 'fib' && d.p1 && d.p2) {
        const x1 = Math.min(xOfGlobal(d.p1.idx), xOfGlobal(d.p2.idx)), x2 = Math.max(xOfGlobal(d.p1.idx), xOfGlobal(d.p2.idx));
        const hi = Math.max(d.p1.price, d.p2.price), lo = Math.min(d.p1.price, d.p2.price), span = hi - lo;
        [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0].forEach(function(r) {
          const p = hi - r * span, y = yOfPrice(p);
          ctx.strokeStyle = r === 0.618 || r === 0.5 ? '#facc15' : 'rgba(148,163,184,0.65)';
          ctx.lineWidth = r === 0.618 ? 1.5 : 1;
          ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(Math.max(x2, x1 + 90), y); ctx.stroke();
          ctx.fillStyle = ctx.strokeStyle; ctx.font = '10px monospace';
          ctx.fillText((r * 100).toFixed(1) + '% ' + fmtPrice(p), x1 + 4, y - 3);
        });
      } else if (d.tool === 'avwap_click' && d.idx !== undefined) {
        const ser = computeAnchoredVwapSeries(fullSrc, d.idx);
        ctx.strokeStyle = '#f97316'; ctx.lineWidth = 1.8;
        ctx.beginPath();
        let st = false;
        for (let i = 0; i < nVis; i++) {
          const v = ser[viewStart + i];
          if (isNum(v)) { const x = xOfVis(i), y = yOfPrice(v); if (!st) { ctx.moveTo(x, y); st = true; } else ctx.lineTo(x, y); }
        }
        ctx.stroke();
        const lv = ser[fullSrc.length - 1];
        if (isNum(lv)) addRightLabel('AVWAP', lv, '#f97316');
      } else if (d.tool === 'frvp' && d.p1 && d.p2) {
        const i0 = Math.max(0, Math.min(d.p1.idx, d.p2.idx));
        const i1 = Math.min(fullSrc.length - 1, Math.max(d.p1.idx, d.p2.idx));
        const sub = fullSrc.slice(i0, i1 + 1);
        const vp = computeRangeVolumeProfile(sub, 20);
        const x0 = xOfGlobal(i0), x1 = xOfGlobal(i1);
        ctx.strokeStyle = 'rgba(250, 204, 21, 0.55)'; ctx.setLineDash([4, 4]);
        ctx.strokeRect(x0, padT + 4, Math.max(12, x1 - x0), mainB - padT - 8);
        ctx.setLineDash([]);
        if (vp) {
          const maxW = Math.min(110, Math.max(24, (x1 - x0) * 0.45));
          vp.bins.forEach(function(bin) {
            const y1 = yOfPrice(bin.price_high), y2 = yOfPrice(bin.price_low);
            ctx.fillStyle = bin.is_poc ? 'rgba(250, 204, 21, 0.72)' : (bin.in_value_area ? 'rgba(249, 115, 22, 0.30)' : 'rgba(148, 163, 184, 0.16)');
            ctx.fillRect(x0, Math.min(y1, y2), Math.max(2, bin.rel_volume * maxW), Math.max(2, Math.abs(y2 - y1) - 1));
          });
          ctx.fillStyle = '#facc15'; ctx.font = 'bold 10px monospace';
          ctx.fillText('FRVP POC ' + fmtPrice(vp.poc_price), x0 + 4, yOfPrice(vp.poc_price) - 3);
        }
      } else if ((d.tool === 'long_pos' || d.tool === 'short_pos') && isNum(d.entry) && isNum(d.stop) && isNum(d.target)) {
        const x0 = xOfGlobal(d.idx), x1 = x0 + Math.max(90, stepH * 14);
        const ye = yOfPrice(d.entry), ys = yOfPrice(d.stop), yt = yOfPrice(d.target);
        // Profit zone (green) & Risk zone (red)
        ctx.fillStyle = 'rgba(16, 188, 132, 0.18)'; ctx.strokeStyle = '#10bc84'; ctx.lineWidth = 1.4;
        ctx.fillRect(x0, Math.min(ye, yt), x1 - x0, Math.abs(yt - ye));
        ctx.strokeRect(x0, Math.min(ye, yt), x1 - x0, Math.abs(yt - ye));
        ctx.fillStyle = 'rgba(242, 68, 68, 0.18)'; ctx.strokeStyle = '#f24444';
        ctx.fillRect(x0, Math.min(ye, ys), x1 - x0, Math.abs(ys - ye));
        ctx.strokeRect(x0, Math.min(ye, ys), x1 - x0, Math.abs(ys - ye));
        // Draggable handle dots
        [[ye, '#38bdf8', '入场 ' + fmtPrice(d.entry)], [yt, '#10bc84', '目标 ' + fmtPrice(d.target)], [ys, '#f24444', '止损 ' + fmtPrice(d.stop)]].forEach(function(h) {
          ctx.fillStyle = h[1]; ctx.beginPath(); ctx.arc(x0 + (x1 - x0) / 2, h[0], 5, 0, Math.PI * 2); ctx.fill();
          ctx.font = 'bold 10px monospace'; ctx.fillText(h[2], x0 + 5, h[0] - 4);
        });
        const rr = Math.abs(d.target - d.entry) / Math.max(1e-6, Math.abs(d.entry - d.stop));
        ctx.fillStyle = '#ffffff'; ctx.font = 'bold 11px monospace';
        ctx.fillText((d.tool === 'long_pos' ? 'LONG' : 'SHORT') + ' R:R ' + rr.toFixed(2), x0 + 5, ye + 13);
      }
      ctx.restore();
    }
    drawings.forEach(function(d) { renderDrawingItem(d, false); });
    if (draftDraw) renderDrawingItem(draftDraw, true);
    ctx.restore(); // end clipHist

    // ---- Measure Tool Callout ----
    if (measureBox && measureBox.p1 && measureBox.p2) {
      const p1 = measureBox.p1, p2 = measureBox.p2;
      const x1 = xOfGlobal(p1.idx), y1 = yOfPrice(p1.price), x2 = xOfGlobal(p2.idx), y2 = yOfPrice(p2.price);
      const dp = p2.price - p1.price, pct = (dp / Math.max(1e-6, p1.price)) * 100.0;
      const i0 = Math.max(0, Math.min(p1.idx, p2.idx)), i1 = Math.min(fullSrc.length - 1, Math.max(p1.idx, p2.idx));
      const nSpan = Math.abs(p2.idx - p1.idx);
      let sumVol = 0;
      for (let k = i0; k <= i1; k++) sumVol += (fullSrc[k].volume || 0);
      const atrRef = (fullSrc[i1] && isNum(fullSrc[i1].atr14)) ? fullSrc[i1].atr14 : ((ind.volatility || {}).atr14 || 1);
      const boxCol = dp >= 0 ? 'rgba(56, 189, 248, 0.18)' : 'rgba(242, 68, 68, 0.18)';
      const brdCol = dp >= 0 ? '#38bdf8' : '#f24444';
      ctx.fillStyle = boxCol; ctx.strokeStyle = brdCol; ctx.lineWidth = 1.4;
      ctx.fillRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
      ctx.strokeRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
      const txt1 = (dp >= 0 ? '+' : '') + fmtPrice(dp) + ' (' + (pct >= 0 ? '+' : '') + pct.toFixed(2) + '%) · ' + (Math.abs(dp) / Math.max(1e-6, atrRef)).toFixed(2) + ' ATR';
      const txt2 = nSpan + ' 根K线 · 区间量 ' + (sumVol >= 1e8 ? (sumVol / 1e8).toFixed(2) + '亿' : (sumVol >= 1e4 ? (sumVol / 1e4).toFixed(1) + '万' : sumVol.toFixed(0)));
      const bx = Math.min(W - padR - 230, Math.max(padL + 6, (x1 + x2) / 2 - 110));
      const by = Math.max(padT + 8, Math.min(y1, y2) - 42);
      ctx.fillStyle = brdCol; ctx.fillRect(bx, by, 224, 36);
      ctx.fillStyle = '#0b0f17'; ctx.font = 'bold 11px monospace';
      ctx.fillText(txt1, bx + 6, by + 14);
      ctx.fillText(txt2, bx + 6, by + 29);
    }

    // ---- Future Panel: Triple-Barrier, Conformal Band, Quantiles, Multi-Scenario, Realized Path ----
    const lastBar = visRaw[nVis - 1];
    const startX = xOfVis(nVis - 1), startY = yOfPrice(lastBar.close);
    if (showFuture && hBars > 0) {
      if (layers.barriers && isLiveDaily && tb.entry_zone) {
        clipMain();
        const yEntry = yOfPrice((tb.entry_zone[0] + tb.entry_zone[1]) / 2);
        const yTp2 = yOfPrice(tb.take_profit_2), ySl = yOfPrice(tb.stop_loss_barrier);
        ctx.fillStyle = 'rgba(16, 188, 132, 0.13)'; ctx.strokeStyle = '#10bc84';
        ctx.fillRect(divX, Math.min(yTp2, yEntry), futW, Math.abs(yEntry - yTp2));
        ctx.strokeRect(divX, Math.min(yTp2, yEntry), futW, Math.abs(yEntry - yTp2));
        ctx.fillStyle = 'rgba(242, 68, 68, 0.13)'; ctx.strokeStyle = '#f24444';
        ctx.fillRect(divX, Math.min(yEntry, ySl), futW, Math.abs(ySl - yEntry));
        ctx.strokeRect(divX, Math.min(yEntry, ySl), futW, Math.abs(ySl - yEntry));
        ctx.restore();
        addRightLabel('TP2', tb.take_profit_2, '#10bc84');
        addRightLabel('TP1', tb.take_profit_1, '#10bc84');
        addRightLabel('SL ', tb.stop_loss_barrier, '#f24444');
      }
      if (layers.conformal && activeFp.q90 && activeFp.q10) {
        ctx.fillStyle = 'rgba(56, 189, 248, 0.14)';
        ctx.beginPath(); ctx.moveTo(startX, startY);
        for (let i = 0; i < hBars; i++) ctx.lineTo(xOfFut(i), yOfPrice(activeFp.q90[i]));
        for (let i = hBars - 1; i >= 0; i--) ctx.lineTo(xOfFut(i), yOfPrice(activeFp.q10[i]));
        ctx.closePath(); ctx.fill();
        ctx.fillStyle = 'rgba(56, 189, 248, 0.25)';
        ctx.beginPath(); ctx.moveTo(startX, startY);
        for (let i = 0; i < hBars; i++) ctx.lineTo(xOfFut(i), yOfPrice(activeFp.optimistic_q75[i]));
        for (let i = hBars - 1; i >= 0; i--) ctx.lineTo(xOfFut(i), yOfPrice(activeFp.q25[i]));
        ctx.closePath(); ctx.fill();
      }
      if (layers.quantiles) {
        [[activeFp.optimistic_q75, UP_COL, '上侧q75'], [activeFp.base_median_q50, '#facc15', '基准q50'], [activeFp.q25, DN_COL, '下侧q25']].forEach(function(cfg) {
          ctx.strokeStyle = cfg[1]; ctx.lineWidth = 2.0; ctx.beginPath(); ctx.moveTo(startX, startY);
          cfg[0].forEach(function(p, i) { ctx.lineTo(xOfFut(i), yOfPrice(p)); });
          ctx.stroke();
          addRightLabel(cfg[2], cfg[0][cfg[0].length - 1], cfg[1]);
        });
      }
      if (layers.scenarios && activeScenarios.length > 0 && isLiveDaily) {
        const scLabels = [];
        clipMain();
        activeScenarios.forEach(function(sc) {
          const pending = sc.status !== 'ACTIVE';
          const rgb = sc.direction === 'BULLISH' ? (isCnColor ? '248,113,113' : '52,211,153') : (sc.direction === 'BEARISH' ? (isCnColor ? '52,211,153' : '248,113,113') : '250,204,21');
          ctx.save(); ctx.strokeStyle = 'rgba(' + rgb + ',0.85)'; ctx.lineWidth = 2.0;
          if (pending) ctx.setLineDash([6, 4]);
          ctx.beginPath();
          const wps = sc.waypoints_offset || [];
          const wpCoords = [];
          wps.forEach(function(wp, wi) {
            const x = wp[0] <= 0 ? startX : xOfFut(Math.min(hBars - 1, Math.max(0, Math.round(wp[0]) - 1)));
            const y = yOfPrice(wp[1]);
            wpCoords.push([x, y, Math.round(wp[0]), wp[1]]);
            if (wi === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          });
          ctx.stroke(); ctx.setLineDash([]);
          wpCoords.slice(1).forEach(function(pt, idx) {
            ctx.fillStyle = tc.bg; ctx.beginPath(); ctx.arc(pt[0], pt[1], 3.2, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
            if (idx === 0) {
              const wpTimeTag = '+' + pt[2] + '日 ' + fmtPrice(pt[3]);
              scLabels.push({ text: wpTimeTag, color: 'rgba(' + rgb + ',0.92)', x: Math.max(divX + 8, Math.min(W - padR - 90, pt[0] - 26)), y: pt[1] - 7 });
            }
          });
          if (wps.length > 0) {
            const lw = wps[wps.length - 1];
            const ex = xOfFut(Math.min(hBars - 1, Math.max(0, Math.round(lw[0]) - 1)));
            scLabels.push({ text: edgeMark(lw[1]) + sc.name + ' ' + fmtPrice(lw[1]), color: 'rgba(' + rgb + ',0.95)', x: Math.max(divX + 8, ex - 120), y: yOfPrice(lw[1]) - 5 });
          }
          ctx.restore();
        });
        ctx.restore();
        spreadLabels(scLabels, 14, padT + 28, mainB - 6);
        ctx.font = 'bold 10px sans-serif';
        scLabels.forEach(function(l) { ctx.fillStyle = l.color; ctx.fillText(l.text, l.x, l.y); });
      }
      if (realizedCloses.length > 0) {
        ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 2.4; ctx.beginPath(); ctx.moveTo(startX, startY);
        realizedCloses.forEach(function(rc, i) { ctx.lineTo(xOfFut(i), yOfPrice(rc)); });
        ctx.stroke();
        addRightLabel('真实收盘', realizedCloses[realizedCloses.length - 1], '#ffffff');
      }
    }

    // Current Close Tag + Right Labels
    addRightLabel('现价', lastBar.close, '#38bdf8');
    spreadLabels(rightLabels, 14, padT + 10, mainB - 6);
    ctx.font = 'bold 11px monospace';
    rightLabels.forEach(function(l) { ctx.fillStyle = l.color; ctx.fillText(l.text, W - padR + 6, l.y + 4); });

    // X-Axis Date Ticks
    ctx.font = '11px monospace';
    const histStep = Math.max(6, Math.floor(nVis / 8));
    for (let i = 0; i < nVis; i += histStep) {
      const tx = xOfVis(i);
      ctx.strokeStyle = tc.grid; ctx.beginPath(); ctx.moveTo(tx, mainB); ctx.lineTo(tx, mainB + 5); ctx.stroke();
      ctx.fillStyle = tc.muted; ctx.fillText(i === 0 ? visRaw[i].day : visRaw[i].day.slice(5), tx - 18, mainB + 16);
    }

    // ---- Stacked Subcharts (Up to 3 Panes) ----
    let subTop = mainB + 26;
    activeSubcharts.forEach(function(mode) {
      const subB = subTop + subH;
      drawSubchartPane(mode, padL, subTop, histW, subB, visRaw, barHalf, xOfVis, tc);
      subTop = subB + subGap;
    });

    drawQualityWatermark(W, H);

    // ---- Crosshair + Y-axis Price Badge + X-axis Date Badge ----
    if (hoverX !== undefined && hoverY !== undefined && hoverX >= padL && hoverX <= W - padR) {
      ctx.save();
      ctx.strokeStyle = tc.cross; ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(hoverX, padT); ctx.lineTo(hoverX, H - 14);
      if (hoverY >= padT && hoverY <= mainB) { ctx.moveTo(padL, hoverY); ctx.lineTo(W - padR, hoverY); }
      ctx.stroke(); ctx.setLineDash([]);
      // Right Y-Axis Price Badge
      if (hoverY >= padT && hoverY <= mainB) {
        const hp = priceOfY(hoverY);
        ctx.fillStyle = tc.badgeBg; ctx.fillRect(W - padR + 2, hoverY - 9, 86, 18);
        ctx.fillStyle = tc.badgeTxt; ctx.font = 'bold 11px monospace';
        ctx.fillText(fmtAxis(hp), W - padR + 6, hoverY + 4);
      }
      // Bottom X-Axis Date Badge
      let dBadge = '';
      if (hoverX <= padL + histW) {
        const bi = Math.max(0, Math.min(nVis - 1, Math.floor((hoverX - padL) / stepH)));
        dBadge = visRaw[bi].day;
      } else if (showFuture && hBars > 0) {
        const fi = Math.max(0, Math.min(hBars - 1, Math.floor((hoverX - padL - histW) / stepF)));
        dBadge = activeFp.horizon_dates[fi] || ('+' + (fi + 1) + '日');
      }
      if (dBadge) {
        ctx.fillStyle = tc.badgeBg; ctx.fillRect(hoverX - 38, mainB + 2, 76, 18);
        ctx.fillStyle = tc.badgeTxt; ctx.font = 'bold 10px monospace';
        ctx.fillText(dBadge, hoverX - 34, mainB + 14);
      }
      ctx.restore();
    }
    updateLegendBar(hoverX !== undefined && hoverX >= padL && hoverX <= padL + histW ? Math.max(0, Math.min(nVis - 1, Math.floor((hoverX - padL) / stepH))) : (nVis - 1), visRaw);
  }

  function updateLegendBar(idx, visRaw) {
    const leg = document.getElementById('tvLegend');
    if (!leg || !visRaw || !visRaw[idx]) return;
    const b = visRaw[idx];
    const prev = idx > 0 ? visRaw[idx - 1] : null;
    const chg = prev && prev.close > 0 ? ((b.close / prev.close - 1) * 100) : 0;
    const amp = prev && prev.close > 0 ? ((b.high - b.low) / prev.close * 100) : 0;
    const parts = [
      timeframe + ' ' + b.day + (candleStyle === 'heikin' ? ' [HA仅视觉]' : ''),
      'O:' + fmtPrice(b.open) + ' H:' + fmtPrice(b.high) + ' L:' + fmtPrice(b.low) + ' C:' + fmtPrice(b.close),
      '涨跌:' + (chg >= 0 ? '+' : '') + chg.toFixed(2) + '% 振幅:' + amp.toFixed(2) + '%'
    ];
    if (layers.ma && isNum(b.ma20)) parts.push('MA20:' + fmtPrice(b.ma20));
    if (layers.ema && isNum(b.ema20)) parts.push('EMA20:' + fmtPrice(b.ema20));
    if (layers.supertrend && isNum(b.st_line)) parts.push('ST:' + fmtPrice(b.st_line));
    if (layers.avwap && isNum(b.avwap_ytd)) parts.push('AVWAP(YTD):' + fmtPrice(b.avwap_ytd));
    leg.textContent = parts.join('  |  ');
  }

  function drawSubchartPane(mode, padL, topY, histW, botY, visRaw, barHalf, xOfVis, tc) {
    ctx.fillStyle = tc.bg;
    ctx.fillRect(padL, topY, histW, botY - topY);
    ctx.strokeStyle = tc.grid;
    ctx.strokeRect(padL, topY, histW, botY - topY);
    const h = botY - topY;
    const last = visRaw[visRaw.length - 1] || {};

    function lineSub(key, yFn, col, lw) {
      ctx.strokeStyle = col; ctx.lineWidth = lw || 1.4; ctx.beginPath();
      let st = false;
      visRaw.forEach(function(b, i) { if (isNum(b[key])) { const x = xOfVis(i), y = yFn(b[key]); if (!st) { ctx.moveTo(x, y); st = true; } else ctx.lineTo(x, y); } });
      ctx.stroke();
    }

    if (mode === 'vol') {
      const maxV = Math.max(1, Math.max.apply(null, visRaw.map(function(b) { return b.volume || 0; })));
      visRaw.forEach(function(b, i) {
        const vh = ((b.volume || 0) / maxV) * (h - 18);
        ctx.fillStyle = b.close >= b.open ? UP_COL : DN_COL;
        ctx.fillRect(xOfVis(i) - barHalf, botY - vh, barHalf * 2, vh);
      });
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('成交量 Volume & RVOL20 (' + (last.rvol20 ?? '--') + 'x)', padL + 6, topY + 13);
    } else if (mode === 'macd') {
      const vals = [];
      visRaw.forEach(function(b) { [b.macd_dif, b.macd_dea, b.macd_hist].forEach(function(v) { if (isNum(v)) vals.push(Math.abs(v)); }); });
      const maxA = Math.max(1e-5, Math.max.apply(null, vals.length ? vals : [1]));
      const midY = topY + h / 2 + 4;
      const yM = function(v) { return midY - (v / maxA) * (h / 2 - 14); };
      ctx.strokeStyle = tc.grid; ctx.beginPath(); ctx.moveTo(padL, midY); ctx.lineTo(padL + histW, midY); ctx.stroke();
      visRaw.forEach(function(b, i) {
        if (!isNum(b.macd_hist)) return;
        const x = xOfVis(i), y = yM(b.macd_hist);
        ctx.fillStyle = b.macd_hist >= 0 ? UP_COL : DN_COL;
        ctx.fillRect(x - barHalf, Math.min(midY, y), barHalf * 2, Math.max(1, Math.abs(y - midY)));
      });
      lineSub('macd_dif', yM, '#38bdf8', 1.4);
      lineSub('macd_dea', yM, '#facc15', 1.3);
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('MACD(12,26,9) DIF:' + (last.macd_dif ?? '--') + ' DEA:' + (last.macd_dea ?? '--') + ' Hist:' + (last.macd_hist ?? '--'), padL + 6, topY + 13);
    } else if (mode === 'rsi' || mode === 'mfi') {
      const key = mode === 'rsi' ? 'rsi14' : 'mfi14';
      const hi = mode === 'rsi' ? 70 : 80, lo = mode === 'rsi' ? 30 : 20;
      const yR = function(v) { return botY - (Math.max(0, Math.min(100, v)) / 100) * (h - 16) - 4; };
      ctx.fillStyle = 'rgba(56, 189, 248, 0.06)'; ctx.fillRect(padL, yR(hi), histW, yR(lo) - yR(hi));
      [lo, 50, hi].forEach(function(lv) { ctx.strokeStyle = lv === 50 ? tc.grid : 'rgba(250,204,21,0.38)'; ctx.beginPath(); ctx.moveTo(padL, yR(lv)); ctx.lineTo(padL + histW, yR(lv)); ctx.stroke(); });
      lineSub(key, yR, mode === 'rsi' ? '#38bdf8' : '#c084fc', 1.6);
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText((mode === 'rsi' ? 'RSI(14)' : 'MFI(14) 资金流') + ' (' + (last[key] ?? '--') + ')', padL + 6, topY + 13);
    } else if (mode === 'kdj') {
      const vals = [];
      visRaw.forEach(function(b) { [b.kdj_k, b.kdj_d, b.kdj_j].forEach(function(v) { if (isNum(v)) vals.push(v); }); });
      const lo = Math.min(0, vals.length ? Math.min.apply(null, vals) : 0);
      const hi = Math.max(100, vals.length ? Math.max.apply(null, vals) : 100);
      const yK = function(v) { return botY - ((v - lo) / Math.max(1, hi - lo)) * (h - 18) - 4; };
      [20, 80].forEach(function(lv) { ctx.strokeStyle = 'rgba(250,204,21,0.32)'; ctx.beginPath(); ctx.moveTo(padL, yK(lv)); ctx.lineTo(padL + histW, yK(lv)); ctx.stroke(); });
      lineSub('kdj_k', yK, '#38bdf8', 1.3);
      lineSub('kdj_d', yK, '#facc15', 1.3);
      lineSub('kdj_j', yK, '#e879f9', 1.3);
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('KDJ(9,3,3) K:' + (last.kdj_k ?? '--') + ' D:' + (last.kdj_d ?? '--') + ' J:' + (last.kdj_j ?? '--'), padL + 6, topY + 13);
    } else if (mode === 'adx') {
      const yA = function(v) { return botY - (Math.max(0, Math.min(80, v)) / 80) * (h - 18) - 4; };
      ctx.strokeStyle = 'rgba(250,204,21,0.35)'; ctx.beginPath(); ctx.moveTo(padL, yA(25)); ctx.lineTo(padL + histW, yA(25)); ctx.stroke();
      lineSub('adx14', yA, '#facc15', 1.7);
      lineSub('pdi14', yA, UP_COL, 1.2);
      lineSub('mdi14', yA, DN_COL, 1.2);
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('ADX(14):' + (last.adx14 ?? '--') + ' +DI:' + (last.pdi14 ?? '--') + ' -DI:' + (last.mdi14 ?? '--'), padL + 6, topY + 13);
    } else if (mode === 'obv') {
      const vals = visRaw.map(function(b) { return b.obv; }).filter(isNum);
      const lo = vals.length ? Math.min.apply(null, vals) : 0, hi = vals.length ? Math.max.apply(null, vals) : 1;
      const yO = function(v) { return botY - ((v - lo) / Math.max(1e-6, hi - lo)) * (h - 20) - 4; };
      lineSub('obv', yO, '#38bdf8', 1.6);
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('OBV 能量潮 (' + (isNum(last.obv) ? Number(last.obv).toLocaleString() : '--') + ')', padL + 6, topY + 13);
    } else if (mode === 'cmf') {
      const midY = topY + h / 2 + 4;
      const yC = function(v) { return midY - Math.max(-0.5, Math.min(0.5, v)) / 0.5 * (h / 2 - 14); };
      ctx.strokeStyle = tc.grid; ctx.beginPath(); ctx.moveTo(padL, midY); ctx.lineTo(padL + histW, midY); ctx.stroke();
      visRaw.forEach(function(b, i) {
        if (!isNum(b.cmf20)) return;
        const x = xOfVis(i), y = yC(b.cmf20);
        ctx.fillStyle = b.cmf20 >= 0 ? 'rgba(16,188,132,0.55)' : 'rgba(242,68,68,0.55)';
        ctx.fillRect(x - barHalf, Math.min(midY, y), barHalf * 2, Math.max(1, Math.abs(y - midY)));
      });
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('CMF(20) 蔡金资金流 (' + (last.cmf20 ?? '--') + ')', padL + 6, topY + 13);
    } else if (mode === 'sqz') {
      const vals = visRaw.map(function(b) { return b.sqz_mom; }).filter(isNum).map(Math.abs);
      const maxA = Math.max(1e-5, vals.length ? Math.max.apply(null, vals) : 1);
      const midY = topY + h / 2 + 4;
      const yS = function(v) { return midY - (v / maxA) * (h / 2 - 14); };
      visRaw.forEach(function(b, i) {
        if (isNum(b.sqz_mom)) {
          const x = xOfVis(i), y = yS(b.sqz_mom);
          ctx.fillStyle = b.sqz_mom >= 0 ? UP_COL : DN_COL;
          ctx.fillRect(x - barHalf, Math.min(midY, y), barHalf * 2, Math.max(1, Math.abs(y - midY)));
        }
        if (b.sqz_on !== null && b.sqz_on !== undefined) {
          ctx.fillStyle = b.sqz_on ? '#ef4444' : '#10bc84';
          ctx.beginPath(); ctx.arc(xOfVis(i), midY, 2.5, 0, Math.PI * 2); ctx.fill();
        }
      });
      ctx.fillStyle = tc.muted; ctx.font = '11px sans-serif';
      ctx.fillText('TTM Squeeze 动量 (红点=挤压 绿点=释放) (' + (last.sqz_mom ?? '--') + ')', padL + 6, topY + 13);
    }
  }

  function drawLineComparison(W, H, padL, padR, padT, mainB, rows, configs, titleTxt) {
    const tc = themeColors();
    let rs = rows;
    if (activeReplayIdx < replays.length && replays[activeReplayIdx] && replays[activeReplayIdx].as_of) {
      const cutRs = rs.filter(function(r) { return r.day <= replays[activeReplayIdx].as_of; });
      if (cutRs.length > 2) rs = cutRs;
    }
    const plotW = W - padL - padR;
    const vals = [];
    rs.forEach(function(r) { configs.forEach(function(c) { if (isNum(r[c[0]])) vals.push(r[c[0]]); }); });
    const vMin = Math.min.apply(null, vals) * 0.98, vMax = Math.max.apply(null, vals) * 1.02;
    function xOf(i) { return padL + (i / Math.max(1, rs.length - 1)) * plotW; }
    function yOf(v) { return mainB - ((v - vMin) / Math.max(1e-4, vMax - vMin)) * (mainB - padT); }
    ctx.fillStyle = tc.bg; ctx.fillRect(padL, padT, plotW, mainB - padT);
    configs.forEach(function(cfg, ci) {
      ctx.strokeStyle = cfg[1]; ctx.lineWidth = 2.2; ctx.beginPath();
      rs.forEach(function(r, i) { const x = xOf(i), y = yOf(r[cfg[0]]); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
      ctx.stroke();
      ctx.fillStyle = cfg[1]; ctx.font = 'bold 12px sans-serif';
      ctx.fillText(cfg[2] + ': ' + rs[rs.length - 1][cfg[0]], padL + 16, padT + 48 + ci * 18);
    });
    ctx.fillStyle = tc.text; ctx.font = 'bold 14px sans-serif';
    ctx.fillText(titleTxt, padL + 16, padT + 26);
    drawQualityWatermark(W, H);
  }

  function drawQualityWatermark(W, H) {
    const q = REPORT.quality || {};
    if (q.status === 'OK') return;
    ctx.save(); ctx.translate(W / 2, H / 2); ctx.rotate(-0.25);
    ctx.fillStyle = 'rgba(239, 68, 68, 0.28)'; ctx.font = 'bold 46px sans-serif'; ctx.textAlign = 'center';
    ctx.fillText(q.status === 'UNAVAILABLE' ? '数据质量 UNAVAILABLE · 非真实行情禁止用于交易判断' : ('数据质量 ' + q.status + ' · 缺少大盘基准或来源待核验'), 0, 0);
    ctx.restore();
  }

  // ---------------- Pointer, Zoom, Pan, Magnet, Position Handle Drag ----------------
  function canvasCoords(ev) {
    const rect = canvas.getBoundingClientRect();
    return { x: (ev.clientX - rect.left) * (canvas.width / rect.width), y: (ev.clientY - rect.top) * (canvas.height / rect.height) };
  }
  function snapPoint(x, y) {
    const g = chartGeom;
    const visI = Math.max(0, Math.min(g.nVis - 1, Math.floor((x - g.padL) / g.stepH)));
    const gIdx = g.viewStart + visI;
    let price = g.priceOfY(y);
    if (magnetOn && g.visRaw[visI]) {
      const b = g.visRaw[visI];
      const cands = [b.open, b.high, b.low, b.close];
      price = cands.reduce(function(best, c) { return Math.abs(c - price) < Math.abs(best - price) ? c : best; }, cands[0]);
    }
    return { idx: gIdx, price: Number(price.toFixed(pDec)) };
  }

  canvas.addEventListener('wheel', function(ev) {
    if (!chartGeom || viewMode !== 'main') return;
    ev.preventDefault();
    const pt = canvasCoords(ev);
    const total = chartGeom.fullSrc.length;
    const anchorFrac = Math.max(0, Math.min(1, (pt.x - chartGeom.padL) / Math.max(1, chartGeom.histW)));
    const anchorGlobal = viewStart + anchorFrac * viewCount;
    const factor = ev.deltaY > 0 ? 1.15 : 0.87;
    const nextCount = Math.max(20, Math.min(total, Math.round(viewCount * factor)));
    viewCount = nextCount;
    viewStart = Math.max(0, Math.min(total - viewCount, Math.round(anchorGlobal - anchorFrac * viewCount)));
    drawChart(pt.x, pt.y);
  }, { passive: false });

  canvas.addEventListener('dblclick', function() { resetViewport(); drawChart(); });

  canvas.addEventListener('mousedown', function(ev) {
    if (!chartGeom || viewMode !== 'main') return;
    const pt = canvasCoords(ev);
    const g = chartGeom;
    // Right Y-axis vertical zoom drag
    if (pt.x > g.W - g.padR && pt.y >= g.padT && pt.y <= g.mainB) {
      dragState = { kind: 'yscale', startY: pt.y, origMult: yScaleMult };
      return;
    }
    if (pt.x < g.padL || pt.x > g.padL + g.histW || pt.y < g.padT || pt.y > g.mainB) return;

    // Shift+Drag -> instant Measure tool!
    if (ev.shiftKey || activeTool === 'measure') {
      const sp = snapPoint(pt.x, pt.y);
      measureBox = { p1: sp, p2: sp };
      dragState = { kind: 'measure' };
      drawChart(pt.x, pt.y);
      return;
    }
    // Check dragging existing Long/Short Position Tool handle
    if (activeTool === 'cursor') {
      for (let i = drawings.length - 1; i >= 0; i--) {
        const d = drawings[i];
        if (d.tool === 'long_pos' || d.tool === 'short_pos') {
          const x0 = g.xOfGlobal(d.idx), x1 = x0 + Math.max(90, g.stepH * 14);
          if (pt.x >= x0 - 8 && pt.x <= x1 + 8) {
            const handles = [['entry', d.entry], ['stop', d.stop], ['target', d.target]];
            for (let hi = 0; hi < handles.length; hi++) {
              if (Math.abs(pt.y - g.yOfPrice(handles[hi][1])) <= 10) {
                dragState = { kind: 'pos_handle', drawIdx: i, field: handles[hi][0] };
                return;
              }
            }
          }
        }
      }
      dragState = { kind: 'pan', startX: pt.x, origStart: viewStart };
      return;
    }
    const sp = snapPoint(pt.x, pt.y);
    if (activeTool === 'hline') {
      drawings.push({ tool: 'hline', price: sp.price });
      saveDrawings(); setActiveTool('cursor'); return;
    }
    if (activeTool === 'avwap_click') {
      drawings.push({ tool: 'avwap_click', idx: sp.idx });
      saveDrawings(); setActiveTool('cursor'); return;
    }
    if (activeTool === 'long_pos' || activeTool === 'short_pos') {
      const atr = (ind.volatility && ind.volatility.atr14) || sp.price * 0.02;
      const isL = activeTool === 'long_pos';
      const item = {
        tool: activeTool,
        idx: sp.idx,
        entry: sp.price,
        stop: Number((isL ? sp.price - 1.5 * atr : sp.price + 1.5 * atr).toFixed(pDec)),
        target: Number((isL ? sp.price + 3.0 * atr : sp.price - 3.0 * atr).toFixed(pDec))
      };
      drawings.push(item);
      saveDrawings();
      rrEntryEl.value = item.entry.toFixed(pDec);
      rrStopEl.value = item.stop.toFixed(pDec);
      rrTargetEl.value = item.target.toFixed(pDec);
      updateRrCalculator(true);
      setActiveTool('cursor');
      return;
    }
    draftDraw = { tool: activeTool, p1: sp, p2: sp };
    dragState = { kind: 'draw' };
    drawChart(pt.x, pt.y);
  });

  canvas.addEventListener('mousemove', function(ev) {
    if (!chartGeom || viewMode !== 'main') return;
    const pt = canvasCoords(ev);
    const g = chartGeom;
    if (dragState) {
      if (dragState.kind === 'pan') {
        const dxBars = Math.round((dragState.startX - pt.x) / Math.max(1, g.stepH));
        viewStart = Math.max(0, Math.min(g.fullSrc.length - viewCount, dragState.origStart + dxBars));
      } else if (dragState.kind === 'yscale') {
        yScaleMult = Math.max(0.3, Math.min(3.5, dragState.origMult * Math.exp((dragState.startY - pt.y) / 180)));
      } else if (dragState.kind === 'measure' && measureBox) {
        measureBox.p2 = snapPoint(pt.x, pt.y);
      } else if (dragState.kind === 'draw' && draftDraw) {
        draftDraw.p2 = snapPoint(pt.x, pt.y);
      } else if (dragState.kind === 'pos_handle') {
        const d = drawings[dragState.drawIdx];
        d[dragState.field] = Number(g.priceOfY(pt.y).toFixed(pDec));
        rrEntryEl.value = Number(d.entry).toFixed(pDec);
        rrStopEl.value = Number(d.stop).toFixed(pDec);
        rrTargetEl.value = Number(d.target).toFixed(pDec);
        updateRrCalculator(true);
      }
      drawChart(pt.x, pt.y);
      return;
    }
    const insp = document.getElementById('hoverInspector');
    if (pt.x >= g.padL && pt.x <= g.padL + g.histW) {
      const idx = Math.max(0, Math.min(g.nVis - 1, Math.floor((pt.x - g.padL) / g.stepH)));
      const b = g.visRaw[idx];
      insp.textContent =
        '[' + timeframe + ' ' + b.day + '] O:' + fmtPrice(b.open) + ' H:' + fmtPrice(b.high) + ' L:' + fmtPrice(b.low) + ' C:' + fmtPrice(b.close) +
        ' | MA20:' + fmtPrice(b.ma20) + ' | RSI14:' + (b.rsi14 ?? '--') + ' | KDJ:' + (b.kdj_k ?? '--') + '/' + (b.kdj_d ?? '--') + '/' + (b.kdj_j ?? '--') +
        ' | RVOL:' + (b.rvol20 ?? '--') + 'x | CMF:' + (b.cmf20 ?? '--');
    } else if (g.showFuture && pt.x > g.padL + g.histW && pt.x <= g.W - g.padR) {
      const fi = Math.max(0, Math.min(g.hBars - 1, Math.floor((pt.x - g.padL - g.histW) / g.stepF)));
      const fd = g.activeFp.horizon_dates[fi];
      insp.textContent =
        '[未来正常波动范围 Step +' + (fi + 1) + ' (' + fd + ')] q10:' + fmtPrice(g.activeFp.q10[fi]) +
        ' | 下沿q25:' + fmtPrice(g.activeFp.q25[fi]) + ' | 中枢q50:' + fmtPrice(g.activeFp.base_median_q50[fi]) +
        ' | 上沿q75:' + fmtPrice(g.activeFp.optimistic_q75[fi]) + ' | q90:' + fmtPrice(g.activeFp.q90[fi]);
    }
    drawChart(pt.x, pt.y);
  });

  window.addEventListener('mouseup', function() {
    if (!dragState) return;
    if (dragState.kind === 'draw' && draftDraw) {
      drawings.push(draftDraw);
      draftDraw = null;
      saveDrawings();
      setActiveTool('cursor');
    } else if (dragState.kind === 'pos_handle') {
      saveDrawings();
    }
    dragState = null;
  });

  // Keyboard Shortcuts (TradingView Muscle Memory)
  let kbIdx = -1;
  document.addEventListener('keydown', function(ev) {
    if (ev.target && (ev.target.tagName === 'INPUT' || ev.target.tagName === 'TEXTAREA')) return;
    if (ev.altKey && (ev.key === 'r' || ev.key === 'R')) { ev.preventDefault(); resetViewport(); drawChart(); return; }
    if (ev.altKey && (ev.key === 'l' || ev.key === 'L')) {
      ev.preventDefault();
      scaleMode = scaleMode === 'log' ? 'linear' : 'log';
      document.querySelectorAll('[data-scale]').forEach(function(x) { x.classList.toggle('active', x.getAttribute('data-scale') === scaleMode); });
      drawChart(); return;
    }
    if (ev.key === 'Escape') { setActiveTool('cursor'); measureBox = null; drawChart(); return; }
    if (ev.key === '+' || ev.key === '=') { viewCount = Math.max(20, Math.round(viewCount * 0.82)); viewStart = Math.max(0, chartGeom.fullSrc.length - viewCount); drawChart(); return; }
    if (ev.key === '-') { viewCount = Math.min(chartGeom.fullSrc.length, Math.round(viewCount * 1.22)); viewStart = Math.max(0, chartGeom.fullSrc.length - viewCount); drawChart(); return; }
  });
  canvas.addEventListener('keydown', function(ev) {
    if (!chartGeom || viewMode !== 'main') return;
    if (ev.key === 'ArrowRight') { ev.preventDefault(); kbIdx = kbIdx < 0 ? chartGeom.nVis - 1 : Math.min(chartGeom.nVis - 1, kbIdx + 1); }
    else if (ev.key === 'ArrowLeft') { ev.preventDefault(); kbIdx = kbIdx < 0 ? chartGeom.nVis - 1 : Math.max(0, kbIdx - 1); }
    else return;
    drawChart(chartGeom.xOfVis(kbIdx), 240);
  });

  document.getElementById('footerNote').textContent =
    '算图分离保证：本页面所有指标、形态、SMC、三重屏障与未来正常波动范围均由确定性数学公式预先计算并写入 JSON，交互画线与试算仅在浏览器本地执行。仅供量化投研验证，不构成投资建议。';

  drawChart();
})();
