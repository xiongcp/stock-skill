# 回复契约细则

`SKILL.md` 的"回复契约"一节列出必备项与表述铁律，本文件是各部分的写法细则。默认回复是脚本生成的精简回复 `brief`（即 `*_brief.md`），已经按这些细则写好。Agent 写补充句、用户要求展开某一节或要完整分析时，按本文件执行。

## 1. 默认回复与补充句

- 原样发送 `brief`。需要先回答所问时，在置顶提示（【风控否决：…】、【数据说明（PARTIAL）：…】）之后补 1~2 句。补充句只用 `brief` 里出现的数字，不加新价位、新概率或新建议。
- 用户问"能不能买""会不会涨"时，补充句先给风控结论（是否否决、止损位、仓位）和正常波动范围，不给方向判断。
- 补充句用 `scripts/lint_response.py --result <*_result.json> --text "<补充句>"` 校验。整篇回复有改动时，用 `--response <文件>` 或 `--response -` 校验整篇。
- 追问的回复（用 `scripts/query_result.py` 取到的内容）同样先原样写出 `brief` 的置顶提示，结尾写免责声明，整篇用 `--response <文件>` 或 `--response -` 校验。
- 多个标的各自运行、各自成段，保留各段所用行情与时间，点位不得混用；每段用对应的 `result.json` 校验。
- 用户要完整分析时，发送 `*_report.md`，它按下文第 2 节的顺序写好。

## 2. 各节写法（完整报告与追问时）

1. **数据说明**：数据源（`meta.data_source`）、截止日（`meta.as_of`）、复权口径（`meta.adjustment`），以及上一步需要转述的告警或备注。`quality.notes` 提示复权未生效（如北交所）时，告知价格为不复权原始价，除权缺口可能被误识别为形态。
2. **大盘先行**：基准的 `market_context.regime`、`regime_score`，以及个股的 `market_context.relative_strength_vs_index`。
   - 首段并列给出标的 `meta.as_of`、`market_context.benchmark_as_of` 和 `relative_strength_as_of`。若 `benchmark_lag_sessions > 0`，使用报告的“基准待同日确认”提示，基准分仅供历史参考，暂停新增做多确认，待基准当日日线入库后重跑。
   - 报告第 2 节若有大盘结构、周期阶段、个股与大盘三段（`market_context.structure` / `cycle` / `alignment`，实验字段，字段字典见 `references/output-fields.md`），先说大盘周线阶段（`cycle.phase_cn`）与日线通道，再说个股。
   - 引用指数点位的句子必须出现"大盘""指数"或基准名称；`lint_response.py` 只在这样的句子里放行基准价位；标的本身是指数时，引用基准价位须写"大盘"或基准名称，只写"指数"不算。
   - `alignment` 的新低新高对照中 `window_complete = false` 时，必须说明该标签"尚未稳定"，随后几根K线内可能改变。
   - 这些字段只描述，不参与评级、否决与计划价位；不得说成概率、信号或买卖建议（例如"大盘新低、个股未新低"不是买入理由）。
3. **未来 15 日正常波动范围**：
   - `volatility_range` 以最新收盘价为中心（`q50_method = MARTINGALE_LAST_CLOSE`），只描述波动幅度，不包含方向判断，不得把 q75/q25 说成看涨/看跌概率。
   - 必须同时给出 `calibration_audit` 的实测覆盖率与 `effective_independent_samples`。
   - `promotion_status` 为 `RESEARCH_CALIBRATION_WARMUP` 时称"校准观察期"，不得把覆盖率说成区间已验证可靠；有效独立样本低于 `min_effective_independent_samples`（20）时不会晋级（判定见 `references/math-patterns.md` 第 5 节）。
4. **风控**：
   - 原文转述报告第 4 节第一行："多个市场的长周期回放显示，做多计划的盈亏大体跟随持有期大盘涨跌；单只股票可能不同，带回测运行时见第 7 节的大盘贡献拆解。计划的作用是把亏损限定在预算内，不代表方向判断。"
   - `verdict.risk_veto` 为 `true` 时，**置顶**列出 `verdict.veto_reasons`，不得给出做多建议。
   - 否则给出 `plan.long` 的入场区、止损（盘中触及硬止损屏障离场，A 股受 T+1 约束自入场次日起生效）、TP1/TP2、时间屏障与 `breakeven_ratchet` 移动保本规则（盘中触及 `+0.90R` 且收盘 `≥ +0.30R` 后，自次日起止损上移至 `+0.08R` 保本位）。
   - **分板块/制度差异化提醒**：
     - **10% 涨跌幅主板 / 港美股大盘股**：结合 `verdict.rule_score`、相对强弱 `market_context.relative_strength_vs_index` 与通道中轨顺势解读；
     - **20% 涨跌幅科创板（`688` 及 `588/589` ETF）/ 创业板（`300/301` 及创业板/双创 ETF）**：日内波动幅度大，不得在偏离 `EMA20` 超过 `2.0 * ATR14` 或 `RSI14 >= 70` 时追高，强调在 `plan.long.entry_zone` 挂单区间内执行，并按 `breakeven_ratchet` 移动保本止损执行风控；
     - **弱市中的「超跌反弹」（`OVERSOLD_BOUNCE`）**：当大盘偏弱或个股处于 `MA60` 下方空头排列时，单凭 RSI 超卖左侧抄底容易遭遇“超卖再超卖”，必须提醒用户等待日线收阳并站上触发位右侧确认。
   - **仓位**：只转述 `plan.long.position_sizing.recommended_shares`（按入场区上沿到止损的距离含交易成本计算）与 `gap_risk_note`（跳空、跌停时亏损可能超出预算）。风控否决或评级不是做多确认/条件观察时该字段为 `null`，转述 `reason`，**不得**自行用风险预算 ÷ 止损距离换算股数。
   - 用户已持有该标的时，转述报告里的"持仓防守计划"（`plan.holder_defense.rules`）。已有仓位按防守计划检查，新仓单独看准入和入场区，结构突破单独按结构条件确认。开盘区间是回测的成交条件，越区或遇模型判定的涨停无成交时按未成交记录。
   - 写某个交易日的可执行价位时，核对 `plan.next_session_limits` 中同一天的上下限。多日结构目标需要注明期限。除权或制度临时调整以交易所当日参考价为准。
   - 港股、美股报告带"破位做空计划"（`plan.short`）：转述时必须同时说明卖空限制（`constraints`）、`warnings`，以及盈亏比未计融券费用。A 股与指数没有做空计划（`plan.short.available = false`），卖空限制只按制度手册（`references/cn-market.md`、`references/hk-market.md`、`references/us-market.md`）说明，不得给出报告中没有的做空点位。
5. **结构与规则**：
   - 原文转述报告第 5 节第一行："以下只描述价格结构和条件路径，不预示涨跌方向。"
   - `verdict.rule_score` 是 0~100 的确定性规则分，不是胜率或概率。`verdict.rule_detail.regime_adjustment.applied = true`（均值回归体制）时，规则分已按反转规则调整、不等于四组分项之和，必须原文转述 `regime_adjustment.note_cn`，不得把调整后的低分说成"多周期空头"。
   - `scenarios` 按"触发条件 → 目标位 → 失效条件"转述：三条主路径 `scenarios.paths`（上攻 / 震荡 / 下探），以及 `scenarios.active` 中 2~5 个适用情景及其状态（`status_cn`：`已在进行中` / `待触发`）。不为情景附加任何频率、用时或概率；`scenarios.contested_levels`（现价附近正在争夺的价位）不作触发条件。
   - 浪型先说主计数，再说 `structure.wave_counts` 里的备选数法及各自的否定条件；备选数法不代表可能性大小。形态为"形态不明确"时不套用教科书形态。
   - 形态只引用 `structure.patterns` 里的 `name_cn` 和 `formula_verified`。
   - 多次测试价区（`structure.tested_zones`，实验字段，报告第 5 节末尾）：先说主级别，再说次级别；未确认触点必须说"未确认"；失效价引用 `break_price`；测试次数只是描述，不得说成支撑更强、更可靠或更容易破（`lint_response.py` 拦截这类说法）。
   - 扩展看盘指标与高级 SMC（均为只读描述类实验字段，不改变规则分、否决与计划价位；用户追问具体指标、多周期状态或 SMC 时从 `*_result.json` 原样转述）：
     - `indicators.tv_indicators`（KDJ / OBV / MFI / CMF / CCI / Will%R / Keltner / TTM Squeeze / 一目均衡云位置 / 自动锚定 AVWAP / 周月枢轴点 P）：按数值客观描述，如 TTM Squeeze 只说"波动压缩中 / 释放中"，不预测突破方向；
     - `indicators.mtf_technicals`（`1D/1W/1M` 客观技术条件计数）：转述各周期 `label_cn` 与偏多/中性/偏空条件条数，**严禁称为胜率、概率或"强烈买入/卖出建议"**；
     - `structure.smc` 扩展项（`choch`、`liquidity_pools`、`premium_discount`、`pivot_sequence`）与 `structure.extended_patterns`（MACD/OBV/隐藏 RSI 背离、Inside Bar/NR4/NR7 压缩）：均为算法价格结构描述，不得说成机构真实挂单或必然反转。
6. **回测**（有 `*_backtest.json` 时）：成交笔数、胜率（带 95% 区间）、累计收益与同期买入持有对比；有 `sample_size_warning` 时原文转述。规则分 IC 的结论（`rule_score_ic.verdict`）原文转述，`informative = false` 时说明规则分在该标的上只作描述。
   有 `backtest.market_attribution` 且 `available = true` 时，转述报告第 7 节"大盘贡献拆解"一行（单笔平均净收益、同期基准平均收益、相对基准的超额及区间、两组的笔数与平均净收益），并说明这是相对同期基准、不是相对随机选股；不得把"持有期大盘上涨"一组的平均收益说成大盘好时的预期收益。`available = false` 时转述 `reason_cn`。
7. **文件**：给出 `result.json` 与 `dashboard.html` 的路径（取自 `files`）；客户端能显示图片时再内嵌 `preview.png`，否则只给路径。
8. **免责声明**：结尾注明"以上为规则化技术分析，仅供研究参考，不构成投资建议"。

## 3. 对外表述与概率规则

- `verdict.rule_score`、`market_context.regime_score` 等都是确定性规则打分，**不是**胜率、概率或置信度；Volume Profile 是成交分布近似，不是真实持仓筹码。
- **不输出任何概率、胜率或频率数字。** 唯一例外是 `*_backtest.json` 的回测成交胜率：必须同时给出样本量 n 与 95% 区间，并说明它是这套规则在该标的上已发生成交的统计，不是未来上涨概率。`lint_response.py` 只在同一句同时出现"回测"与"95% 区间"（或"95% 置信区间"）时放行"胜率"这一个数字；命中率、频率、占比等即使同句带区间也会被拦截。
- 不得出现"大概率突破""胜算七成"等等价说法；15 个交易日的方向本身接近随机，推演路径只写"触发条件 → 目标位 → 失效条件"，不承诺涨跌。
- 报告中可明确引用的证据是价格、价量条件和记录时点。板块同向变化用“同一时段出现”描述。获利盘兑现、撤单或锁筹等参与者行为，须注明独立证据和时间，否则仅作为待验证解释。

## 4. 盘中核验与持仓对账

使用有时间戳的用户确认或券商回报。持仓记录与静态脚本或旧会话冲突时，以有明确时间的最新确认记录为准，并披露冲突。成交价、净现金或已实现盈亏没有直接证据时填写未知，持仓成本的变动原因需要券商或用户确认。报告里的技术量和账户成本各有来源。

对盘中条件保留已发布的版本。开板、盘中触碰、完整 K 线收盘和随后反抽分别记录。附上行情来源、时区、周期和窗口，量能比较采用同一单位和同一时段。更新条件时为新版本分配新 ID，保留原版本以及它的发布时间。用户实报成交单独列示。

在最终回复校验时加 `--session-context session.json`。文件由发出该段回复的任务传入，不随公开报告分发。其 `symbol` 必须与结果一致，`as_of`、`confirmed_at`、`published_at` 和 `ends_at` 使用带时区偏移的 ISO 8601。

| 输入 | 字段 |
| --- | --- |
| `positions[]` | `confirmed_at`、`shares`、可空 `unit_cost`。同一时刻记录冲突时校验报错 |
| `fill` | 要引用的一笔确认成交，含 `confirmed_at`、`side`（买入或卖出）和 `shares`。可空的 `price`、`net_cash`、`realized_pnl` 只填有直接确认的值 |
| `rules[]` | `id`、`published_at`、`trigger` 和可选 `confirm`。每个条件含 `ends_at`、`field`（low、high 或 close）、`op`（<、<=、>、>=）、`price`。若规则已有同口径量能阈值，可带 `min_volume` |
| `bars[]` | 每个被规则引用的时间窗对应一根证据 K 线，含 `ends_at`、`complete`、规则所需价量字段。只接受在回复截点已完成的 K 线 |

回复中的“已确认持仓”“已确认成交”“盘中规则”使用校验器返回的标准行。若条件只触及尚未结束的 K 线，或仍在等待后续确认，留在对应的等待状态。

## 5. 校验规则代码

`lint_response.py --format json` 的每条违规都带下表中的一个代码。"片段模式"一列表示 `--text` 是否检查这一项。

| 代码 | 检查内容 | 片段模式 |
| --- | --- | --- |
| `EMPTY_RESPONSE` | 回复为空 | 检查 |
| `UNAVAILABLE_PRICE` | 数据不可用时出现价位或交易计划 | 检查 |
| `PARTIAL_NOT_TOP` | PARTIAL 告警不在前 500 个字符内 | 跳过 |
| `SESSION_CONTEXT_INVALID` | session-context 文件无效 | 跳过 |
| `SESSION_EVIDENCE_MISSING` | 缺少 session-context 核对出的标准行 | 跳过 |
| `SESSION_EVIDENCE_EXTRA` | 有未经核对的持仓、成交或盘中规则行 | 跳过 |
| `SESSION_CONTEXT_REQUIRED` | 写了已确认持仓、成交或盘中规则，却没有 session-context | 检查 |
| `ACCOUNT_FIELD_UNVERIFIED` | 持仓数量、成本、成交价等字段未经核对 | 检查 |
| `BENCHMARK_LAG_NOT_TOP` | 基准落后时，前 500 个字符内缺三个截止日或"基准待同日确认" | 跳过 |
| `VETO_MISSING` | 风控否决时没有写出"风控否决" | 跳过 |
| `VETO_AFTER_PLAN` | "风控否决"出现在"风控计划"之后 | 跳过 |
| `VETO_NOT_TOP` | "风控否决"不在前 250 个字符内 | 跳过 |
| `VETO_BUY_ADVICE` | 风控否决时给出买入或做多建议 | 检查 |
| `SHARES_WITHOUT_SIZING` | 报告没给股数时，自行换算买入股数 | 检查 |
| `FORBIDDEN_TERM` | 把规则分称为胜率、概率或置信度，或把成交分布称为持仓筹码 | 检查 |
| `TOUCH_COUNT_CLAIM` | 把测试次数说成支撑压力更强、更可靠或更容易破 | 检查 |
| `UNVALIDATED_PROBABILITY` | 未经校验的概率或确定性表述 | 检查 |
| `BACKTEST_RATE_MISMATCH` | 回测胜率与 `backtest.json` 不一致 | 检查 |
| `BACKTEST_SMALL_SAMPLE_NO_N` | 小样本回测胜率没有同句给出样本量 | 检查 |
| `BACKTEST_SMALL_SAMPLE_CLAIM` | 小样本回测被说成达标或充分证据 | 检查 |
| `NEXT_SESSION_LIMIT` | 次日价位超出可达价域 | 检查 |
| `WAVE_LEVEL_AS_TARGET` | 把浪型测算位当作目标价 | 检查 |
| `PRICE_NOT_WHITELISTED` | 价格不在 `quotable_prices` 白名单内（`hint` 给出最接近的 3 个价位及其名称） | 检查 |
| `DISCLAIMER_MISSING` | 缺少免责声明 | 跳过 |
