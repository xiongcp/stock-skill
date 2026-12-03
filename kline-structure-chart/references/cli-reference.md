# 命令行参考

本文件展开 `SKILL.md` 的"标准流程"一节，包括：全部命令行参数、名称解析、产物、命令行信封与退出码、回测缓存、查询与校验工具、股票池扫描与告警。命令都在技能根目录执行。不在该目录时，给 `uv run` 加 `--directory <技能目录>`，并把 `--output-dir` 设为绝对路径。Python 低于 3.12 时，请用户安装 Python 3.12+ 或 uv，不要用 sudo，也不要把依赖装进系统 Python。

## 1. 主命令 `scripts/analyze_and_forecast.py`

基础命令：`uv run python scripts/analyze_and_forecast.py --symbol <名称或代码> --output-dir <目录>`。`--market` 和 `--asset-type` 可省略，由代码或名称推断。下表按用户的问题列出要追加的参数：

| 用户的问题 | 追加参数 | 说明 |
| --- | --- | --- |
| 看结构、形态、支撑压力、触发与失效位 | 无 | 默认即可 |
| 能不能买、风控计划、止损止盈 | 无 | 见精简回复的"风控"段；风控否决时只给观察位 |
| 买多少股、仓位 | `--account-equity <净值>`，可加 `--max-risk-pct 0.005` | 只在用户给出账户净值时传入，默认单笔风险 1%。`--max-risk-pct` 是**比例**：用户说"最多亏 1%"写 `0.01`，取值 (0, 0.05]，写成 `1` 会以 `INVALID_ARGUMENT` 退出 |
| 历史表现、回测、这套规则靠不靠谱 | `--backtest`（慢时加 `--backtest-step 5`） | 生成 `*_backtest.json`；结果有缓存，见第 4 节 |
| 未来几天的波动区间 | `--horizon-bars <N>`（1~60，默认 15） | 只描述幅度，不含方向 |
| 想看更长或更短的图 | `--days <N>`（60~500，默认 120） | 只影响显示，不影响任何计算结果 |
| 复盘某个历史日期 | `--as-of YYYY-MM-DD` | 只用截至该日已收盘的数据 |
| 港股 ETF | 可选 `--asset-type etf` | 常见港交所 ETF/ETP 代码段已自动识别为 ETF（免印花税） |
| 看不复权的原始价 | `--adjustment raw` | 默认个股和 ETF 前复权含分红，指数不复权 |
| 换一个对比基准 | `--benchmark <代码>` | 默认 A 股沪深300、港股恒生指数、美股 SPY |
| 与另一只股票或 ETF 叠加对比 | `--compare <代码>` | 在看板中叠加归一化对比曲线（`+Compare` 视图） |
| 用户提供了本地真实行情文件 | `--input <文件> --offline` | 本地文件没有大盘数据，质量为 `PARTIAL`；此时不做名称解析，`--symbol` 须为完整代码 |
| 上市前 5 日的新股 | `--ipo-no-limit` | 不设涨跌幅 |
| 指定简称或 ST 状态 | `--name <简称>`、`--st` | 简称与 ST 标识默认取自腾讯行情快照，取不到时 `quality.notes` 会写明 |
| 切换涨跌配色 | `--color-scheme cn_red_up` 或 `us_green_up` | 默认 A 股、港股红涨绿跌，美股绿涨红跌 |
| 同时看几个标的 | 每个标的单独运行 | 每个标的单独成段，点位不得混用 |
| 批量扫描自选股 | 见第 7 节 `scripts/scan_watchlist.py` | — |
| 导出或巡检价位告警 | 见第 8 节 `scripts/check_alerts.py` | — |

示例：

```bash
uv run python scripts/analyze_and_forecast.py --symbol 茅台 --account-equity 500000 --output-dir artifacts/cn_stock --backtest
uv run python scripts/analyze_and_forecast.py --market CN --symbol 000001.SH --asset-type index --output-dir artifacts/cn_index
uv run python scripts/analyze_and_forecast.py --market HK --symbol 00700.HK --asset-type equity --output-dir artifacts/hk_stock --backtest
uv run python scripts/analyze_and_forecast.py --market US --symbol NVDA.US --asset-type equity --compare AMD.US --output-dir artifacts/us_stock
```

## 2. 名称与代码

- `--symbol` 是完整代码（带 `.SH` / `.SZ` / `.BJ` / `.HK` / `.US` 后缀，或 `^HSI` 这类指数代码）时，直接分析。
- `--symbol` 是名称、拼音或不带后缀的代码（"茅台"、"小米"、"000001"）时，主命令先用腾讯证券搜索解析。`--offline` 或 `--input` 时不解析。不带后缀的代码要原样传入，不要凭记忆补成 `.SH` / `.SZ` 等后缀，以免绕过多候选流程。解析结果分四种：
  - 唯一结果：继续分析，成功信封带 `resolved`；
  - 多个候选：退出码 2，`error.candidates` 列出候选，请用户选择，不替用户挑；
  - 找不到：退出码 2；
  - 搜索接口不可用：退出码 3。
- `--market` 和 `--asset-type` 可缩小搜索范围。搜索结果都不在指定市场时，按找不到处理，不会自动换市场。
- 搜索已过滤港股人民币柜台、美股场外粉单、权证牛熊证与场外基金。北交所股票搜不到，请用户提供 `.BJ` 代码。港股 ETF 按名称含"ETF"，或港交所 ETF/ETP 代码段（`02800~02849`、`03000~03199`、`07200~07599`、`09000~09199`、`09800~09849`）自动识别。
- 只想查代码时，可单独运行 `uv run python scripts/resolve_symbol.py 茅台`（同样支持 `--market` 和 `--asset-type`）。

## 3. 产物与命令行信封

产物文件名以标的代码开头：

| 文件 | 内容 |
| --- | --- |
| `*_brief.md` | 精简回复：必备项按回复契约顺序排列，数字与报告同源，可原样发给用户；信封的 `brief` 就是它的全文 |
| `*_report.md` | 完整中文报告，用户要完整分析时发送 |
| `*_result.json` | v6 稳定契约，已通过 `assets/analysis.schema.json` 全量校验；字段字典见 `references/output-fields.md`，追问时用 `scripts/query_result.py` 按需取 |
| `*_chart_data.json` | 渲染数据，只供本技能的图表使用，不是稳定接口，回答时不要引用 |
| `*_preview.png` | 结构推演图，配色随市场；回答时不要读图 |
| `*_dashboard.html` | 零外部依赖的离线交互看板 |
| `*_backtest.json` | 传 `--backtest` 时生成：线上计划逐日回放的成交统计、逐笔交易、资金与回撤曲线、区间样本外覆盖率 |

标准输出是一行紧凑 JSON 信封；stderr 同时打印 `[CODE] message`。本文件列出的命令行参数与信封字段都是稳定接口。

| 退出码 | 标准输出 | 含义 |
| --- | --- | --- |
| 0 | `{"status": "ok", "schema_version", "verdict", "quality", "files", "brief"}`；名称经过解析时另有 `resolved`（`query`、`symbol`、`name`、`market`、`asset_type`、`source`），带 `--backtest` 时另有 `backtest_cache`（`hit` 或 `miss`） | 成功。`verdict` 只含 `action`、`action_cn`、`risk_veto`、`veto_reasons`、`rule_score`、`rating_cn`、`headline_cn`；`quality` 只含 `status`、`warnings`、`notes`；`files` 是相对 `--output-dir` 的文件名 |
| 1 | `{"status": "error", "error": {"code": "INTERNAL_ERROR", "message"}}`（契约自检失败，不写任何产物）；其他未预期异常没有信封，stderr 为 traceback | 技能内部错误，不是参数或行情问题：告诉用户是技能出错，不要改参数重试 |
| 2 | `{"status": "error", "error": {"code": "INVALID_ARGUMENT", "message"}}`；名称有多个候选时 `error` 另有 `candidates`（每项含 `symbol`、`name`、`market`、`asset_type`） | 代码或参数有误（argparse 自身的参数错误也是 2，但不输出 JSON） |
| 3 | 同上，`code = DATA_UNAVAILABLE` | 真实行情或名称搜索取不到 |
| 4 | 同上，`code = INSUFFICIENT_HISTORY` | 已收盘K线不足：上市太短、`--as-of` 太早，或数据源本次只返回了部分历史（可稍后重试） |

数据质量不是 `OK` 时，PNG 和 HTML 都带红色告警横幅与水印。PNG 渲染报 `no CJK font found` 时，按 `scripts/doctor.py` 的提示安装中文字体后重跑。

## 4. 回测缓存

带 `--backtest` 时，回测结果缓存在 `<output-dir>/.cache/backtest/<key>.json`。键由以下内容计算：

- 整个行情包：标的与基准K线、品种信息、除权除息、来源记录、盘中K线与 VIX 等；
- 除 `--days` 与 `--color-scheme` 外的全部请求参数；
- `--backtest-step`；
- 技能脚本源码摘要（任何脚本改动都使缓存失效）；
- 缓存格式版本与 schema 版本。

行情或参数有任何变化都不会命中，交易时段内盘中K线变化时也不命中。缓存文件损坏时自动重算并覆盖。

## 5. 追问：`scripts/query_result.py`

```bash
uv run python scripts/query_result.py --result <*_result.json> <主题或字段路径> [--backtest <*_backtest.json>]
uv run python scripts/query_result.py --explain <字段路径>
uv run python scripts/query_result.py --formula <关键词>
```

| 主题 | 内容 | 形式 |
| --- | --- | --- |
| `quality` | 数据来源、质量、告警与数据备注 | 报告原文 |
| `market` | 大盘状态、相对强弱、大盘结构、周期阶段、个股与大盘对齐 | 报告原文 |
| `range` | 正常波动范围逐日表与样本外覆盖率 | 报告原文 |
| `risk` | 做多风控计划、仓位、移动保本、次日可达价域、持仓防守与做空摘要 | 报告原文 |
| `short` | 破位做空计划 | 紧凑 JSON |
| `paths` | 当前结构与三条路径 | 报告原文 |
| `scenarios` | 多情景、推动浪与争夺价位 | 报告原文 |
| `waves` | 浪型计数 | 报告原文 |
| `levels` | 压力位与支撑位 | 报告原文 |
| `zones` | 多次测试价区 | 报告原文 |
| `evidence` | 形态与策略信号证据 | 报告原文 |
| `smc` / `patterns` / `indicators` / `mtf` | SMC、形态明细、指标数值、1D/1W/1M 多周期矩阵 | 紧凑 JSON |
| `backtest` | 历史计划回放回测（未传 `--backtest` 时按 `files.backtest_json` 在同目录查找） | 报告原文 |

- 报告原文形式的输出可以直接转述。紧凑 JSON 的首行是转述提示：数字原样引用，并用 `--text` 校验。
- 字段路径用点号加 `[i]` 下标，如 `plan.long.stop_loss_barrier`、`scenarios.active[0]`，输出该值的紧凑 JSON，首行同样带转述提示。
- `--explain` 只输出 `references/output-fields.md` 中该字段所在的小节；`--formula` 只输出 `references/math-patterns.md` 中标题含关键词的小节，匹配多于 3 个时只列标题。
- 未知主题或路径以退出码 2 结束，消息里列出全部主题。

## 6. 校验：`scripts/lint_response.py`

```bash
uv run python scripts/lint_response.py --result <*_result.json> --text "<补充句>"
uv run python scripts/lint_response.py --result <*_result.json> --response <回复文件或 ->
```

- `--text` 是片段模式，只做句子级检查：空回复、数据不可用时的价位、价格白名单、概率与禁用措辞、测试次数措辞、否决下的买入建议、无仓位时的股数、浪型测算位当目标价、回测胜率口径、次日可达价域、未核验的持仓成交字段、声称已确认持仓或盘中规则却没有 session-context。它跳过整篇检查：免责声明、否决置顶、PARTIAL 与基准时效的前部披露、session-context 对账。片段模式不接受 `--session-context`。
- `--response -` 从标准输入读取整篇回复。
- 加 `--backtest <*_backtest.json>` 时，同时核对回测胜率；`--prev-result` 用于跨日对比；`--session-context` 用于盘中核验与持仓对账（见 `references/reply-contract.md` 第 4 节）。
- 默认输出：通过时打印 `{"status": "OK", ...}`，退出码 0；不通过时以 `[RESPONSE_CONTRACT_VIOLATION]` 消息结束，退出码 1。
- `--format json`：输出 `{"status": "OK" 或 "VIOLATION", "symbol", "violations": [{"rule", "message", "snippet", "sentence", "hint"}]}`，不通过时退出码 1。`rule` 的全部代码见 `references/reply-contract.md` 第 5 节；`PRICE_NOT_WHITELISTED` 的 `hint` 给出白名单中最接近的 3 个价位及其名称。

## 7. 股票池扫描：`scripts/scan_watchlist.py`

```bash
uv run python scripts/scan_watchlist.py --symbols 600519.SH,300308.SZ,00700.HK,NVDA.US --output-dir artifacts/watchlist
```

- 100 只以上的股票池写进文本文件（每行一个代码，支持 `#` 注释），用 `--symbols-file` 传入。并发与节流用 `--max-workers`（1~8，默认 4）和 `--delay-ms`（默认 150）。需要每只标的的完整看板与 PNG 时加 `--render-charts`。
- 标准输出是一行摘要：`{"status": "ok", "requested", "succeeded", "failed", "files": {"json", "md", "html"}, "top": [前 10 只的 symbol、name、rule_score、risk_veto、action_cn], "errors": [前 5 条]}`。
- `watchlist_screener.md` 默认列前 20 只（`--top N` 可改，0 表示全部），按是否风控否决与规则分排序。完整列表与全部错误在 `watchlist_screener.json`。`watchlist_workbench.html` 是离线工作台。
- 单只标的取数失败或历史不足时记入 `errors`，不中断整批扫描。回答时如实列出失败标的与原因，不补数。
- 汇总时只转述 md 或 JSON 中的客观数值，标注风控否决项，并附免责声明。不得把规则分或 TTM Squeeze 状态说成上涨概率。

## 8. 价位告警：`scripts/check_alerts.py`

```bash
uv run python scripts/check_alerts.py --export --result artifacts/cn_stock/600519.SH_result.json
uv run python scripts/check_alerts.py --check --alerts artifacts/cn_stock/alerts.json
```

- `--export`：从单股 `result.json`，或从股票池 `--watchlist watchlist_screener.json`，导出突破、跌破、止损、TP1、TP2、+0.90R 保本与主级别价区失效等告警清单。未给 `--output` 时，写到来源文件同目录的 `alerts.json`。标准输出为 `{"status", "alerts_count", "by_symbol", "output"}`。
- `--check`：按最新已收盘真实行情核验，自动剥离盘中未收盘K线。完整结果写入 `--output`，默认 `<清单名>_check.json`。标准输出给出全部 `triggered` 与 `errors`，`pending` 只给条数。
- 回复时按 `symbol`、`label_cn`、`observed_value` 与 `checked_day` 如实转述，不得宣称盘中未收盘价格已确认触发。
