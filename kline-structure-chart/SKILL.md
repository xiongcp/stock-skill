---
name: kline-structure-chart
description: "Deterministic CN/HK/US K-line technical analysis from real OHLCV: indicators, patterns, SMC, risk plan, 15-bar range, backtest, watchlist scan and alerts, output as JSON/PNG/HTML. Use when the user asks to analyze a stock, index or ETF chart (茅台/600519.SH/腾讯/NVDA; 分析K线、支撑压力、买卖点、回测、扫描股票池、价位告警). Not for fundamentals, news, orders or personalized investment advice."
license: Apache-2.0
compatibility: "Requires Python 3.12+ with Pillow (uv recommended but optional: without uv, create .venv from requirements.txt and run .venv/bin/python), plus network access to Sina / Yahoo / Tencent market-data endpoints. Without live data the scripts exit with [DATA_UNAVAILABLE] instead of fabricating prices."
metadata:
  author: "承鹏 (chengpeng), Qoder Quant Engine"
  version: "6.1.0"
---

# K 线数学结构分析（A股 / 港股 / 美股）

脚本从真实 OHLCV 行情计算指标、形态、风控点位与正常波动范围，同一份结果输出为 JSON、PNG、离线 HTML 和中文回复。回答只引用脚本输出：不心算、不看图猜数、不用图像模型画 K 线。

## 何时使用 / 何时不用

- **使用**：分析指数、个股或 ETF 的 K 线结构、支撑压力、触发与失效位、风控计划、回测或未来区间；批量扫描股票池；导出或巡检价位告警。
- **不使用**：基本面、财报、新闻、资金流向；替用户下单；个性化投资建议。脚本不计算的内容在回答中标注"未复核"。

## 运行环境

- 工作目录为本 `SKILL.md` 所在目录。不在该目录时，给 `uv run` 加 `--directory <本目录>`，并把 `--output-dir` 设为绝对路径。
- 有 `uv` 时用 `uv run python ...`。没有 `uv` 时用 `.venv/bin/python`（Windows 为 `.venv\Scripts\python`）；没有 `.venv` 时先执行 `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`（需 Python ≥ 3.12，不用 sudo）。
- 环境有问题先运行 `scripts/doctor.py`。
- 一律禁止合成数据：取不到真实行情时，脚本以 `DATA_UNAVAILABLE` 退出，不估算、不补数。

## 标准流程（三步）

1. **一条命令**：

   ```bash
   uv run python scripts/analyze_and_forecast.py --symbol <名称或代码> --output-dir <绝对路径>
   ```

   - `--symbol` 可以是名称（"茅台"）或完整代码（`600519.SH`、`00700.HK`、`NVDA.US`）。名称会自动解析；名称或不带后缀的代码原样传给 `--symbol`，不要凭记忆补后缀；有多个候选时以退出码 2 结束，信封的 `error.candidates` 列出候选。把候选原样列给用户选择，不替用户挑。
   - 常用参数：`--account-equity <净值>`（用户给出净值时才传，用于计算股数）、`--backtest`（问历史表现时）、`--as-of YYYY-MM-DD`（复盘历史日期）、`--horizon-bars <N>`（区间期限，默认 15）。其余参数以及股票池扫描、告警命令见 `references/cli-reference.md`。
2. **回复**：成功时，标准输出是一行 JSON 信封 `{"status": "ok", ..., "brief": "..."}`。把 `brief`（与 `*_brief.md` 相同）原样发给用户。它已按回复契约排好必备项，数字与报告同源，能直接通过校验。
   - 需要先回答用户所问时，在置顶提示（风控否决、数据说明）之后补 1~2 句。补充句只用 `brief` 里的数字，并运行 `uv run python scripts/lint_response.py --result <*_result.json> --text "<补充句>"` 校验。
   - 用户要完整分析时，发送 `*_report.md`。
3. **追问**：运行 `uv run python scripts/query_result.py --result <*_result.json> <主题>` 取对应部分。
   - 追问的回复同样先原样写出 `brief` 的置顶提示（【风控否决：…】、【数据说明（PARTIAL）：…】），结尾写免责声明；整篇用 `--response` 校验。
   - 主题有 quality、market、range、risk、short、paths、scenarios、waves、levels、zones、evidence、smc、patterns、indicators、mtf、backtest；也可以写字段路径，如 `plan.long.stop_loss_barrier`。
   - 查字段含义用 `--explain <字段路径>`，查公式用 `--formula <关键词>`。
   - 不要整份读取 `*_result.json` 或字段字典。不要读 PNG：图中数字都在 JSON 里，读图违反算图分离。`*_chart_data.json` 不是稳定接口，不要引用。

## 运行后必检

1. **退出码**：0 为成功。非 0 时不输出任何价位，按"失败处理"一节处理。
2. **`quality.status`**：`UNAVAILABLE` 时不给任何价位与结论；`PARTIAL` 时首段逐条说明 `quality.warnings`（`brief` 已置顶）；`OK` 时正常解读。
3. **`quality.notes`**：逐条转述（`brief` 的数据段已列出）。
4. **空值**：JSON 中的 `null`（如未取得 VIX）不得自行补数。

## 回复契约

默认回复是精简版 `brief`，必备项按下列顺序排列，任何一项都不得删改：

1. 置顶：`risk_veto = true` 时，【风控否决：…】在前（前 250 字内）；`PARTIAL` 时，【数据说明（PARTIAL）：…】在后。
2. 数据：数据源、截止日、复权、质量与备注；基准落后时给出三个截止日与"基准待同日确认"。
3. 大盘：基准、状态、状态分、相对强弱（先大盘、后个股）。
4. 正常波动范围：80% 区间与中枢（只描述幅度，不含方向），以及 `calibration_audit` 的实测覆盖率与有效独立样本数。
5. 风控：固定说明；入场区（否决时为观察区）、止损、TP1/TP2、时间屏障、盈亏比；仓位、移动保本、持仓防守前两条；制度与弱市提醒；反量化提示。
6. 结构：固定说明、当前结构、三条路径（触发 → 目标；失效）；`rule_score` 与"不是胜率，也不是上涨概率"；评级。
7. 回测（带 `--backtest` 时）：成交笔数、带 95% 区间的回测胜率、累计收益、买入持有、样本提示、IC、大盘贡献拆解。
8. 可追问的主题，以及报告和看板的文件名。
9. 免责声明："以上为规则化技术分析，仅供研究参考，不构成投资建议。"

按需项（用户追问时用查询工具取）：区间逐日表、大盘结构与周期、多情景、争夺价位、浪型、关键价位、多次测试价区、形态证据、扩展指标与 SMC、多周期矩阵、次日可达价域、做空计划（港股、美股）。

表述铁律：

- 不输出任何概率、胜率或频率数字。唯一例外是 `*_backtest.json` 的回测成交胜率：须在同一句给出样本量与 95% 区间，并说明它不是未来上涨概率。
- `rule_score` 和状态分是确定性规则分，不是胜率、概率或置信度。Volume Profile 是成交分布近似，不是真实持仓筹码。价区的测试次数只是计数。
- 价格原样引用：不四舍五入，不补充报告没有的价位，不把浪型测算位说成目标价。
- 风控否决时不给做多或买入建议；报告没有给出股数时，不自行换算股数。
- 港股、美股的做空计划，须同时说明卖空限制、`warnings` 和未计融券费用。

各节写法、板块提醒、持仓防守、做空、回测转述、盘中核验与 `--session-context`、违规规则代码表等细则，见 `references/reply-contract.md`；正反例见 `references/reply-example.md`。

## 失败处理

| 情况 | 处理 |
| --- | --- |
| 退出码 3 `DATA_UNAVAILABLE` | 真实行情或名称搜索取不到：转述原因，请用户稍后重试或提供完整代码；可运行 `scripts/doctor.py` 定位问题；不估算，不改用合成数据；基准取不到时不换基准、不跳过大盘直接分析个股 |
| 退出码 2 `INVALID_ARGUMENT` | 有 `error.candidates` 时，把候选列给用户选择；没有时说明代码或参数有误，请用户补充交易所后缀（如 `000001.SH` 是上证指数，`000001.SZ` 是平安银行）或改正参数 |
| 退出码 4 `INSUFFICIENT_HISTORY` | 已收盘K线不足：上市太短、`--as-of` 太早，或数据源只返回了部分历史（可稍后重试） |
| 退出码 1 `INTERNAL_ERROR` 或 traceback | 技能自身出错：如实告诉用户，不改参数重试 |
| 校验输出 `[RESPONSE_CONTRACT_VIOLATION]` | 按提示修改补充句；加 `--format json` 可看到每条违规的规则代码与修改提示 |
| 用户要求下单、预测确定涨跌或给出个性化仓位 | 说明本技能只做规则化技术分析，不替用户交易，也不承诺方向 |

## 参考文档（按需读取）

- `references/cli-reference.md`：全部命令行参数、股票池扫描与告警命令、命令行信封与退出码。
- `references/reply-contract.md`：回复契约细则、盘中核验与持仓对账、lint 规则代码表。
- `references/reply-example.md`：基于精简回复的正例与反例。
- `references/output-fields.md`：`result.json` 与 `backtest.json` 的字段字典（用 `query_result.py --explain` 按需取）。
- `references/math-patterns.md`：指标、形态与区间公式（用 `query_result.py --formula` 按需取）。
- `references/interpretation-guide.md`：解读要点与常见误读。
- `references/scenario-playbook.md`：8 类标准情景库。
- `references/failure-modes.md`：撰写回复时的常见错误。
- `references/cn-market.md`、`references/hk-market.md`、`references/us-market.md`：三个市场的交易制度。
