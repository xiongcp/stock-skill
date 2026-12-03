# Agent 调用省 token（阶段 0 评测 + 阶段 1 精简流程）：设计方案

- 日期：2026-12-02
- 状态：已确认（设计方向与本文均于 2026-12-02 在对话中确认，见第 2 节）
- 范围：总体计划"省 token + 增效（参考 TradingView 高级与 AI 功能）"的阶段 0 与阶段 1。阶段 2（按问题回答、看板深链接、一句话选股、告警升级、Pine 导出、多标的对比）、阶段 3（形态与市场广度等分析能力）与阶段 4（MCP 封装）另写设计
- 实施计划：`docs/superpowers/plans/2026-12-02-agent-token-efficiency.md`

---

## 1. 背景与目标

### 1.1 现状测算

估算方法（本文所有"估算单位"都按此计算，第 3.1 节的预算测试用同一方法）：

```
est(text) = CJK 字符数 × 1.0 + 其他字符数 ÷ 3.2
CJK 字符：U+3000–303F、U+3400–4DBF、U+4E00–9FFF、U+FF00–FFEF
```

它只用于前后对比和防回退，不等于任何模型的真实计数。真实计数由第 3.2 节的 agy 评测给出（agy 试调用显示，加载本技能后单次调用输入从约 1.9 万增加到约 2.5 万 token）。

| 环节 | 现状（估算单位） | 问题 |
| --- | --- | --- |
| `SKILL.md` frontmatter `description` | 307 | 每个会话常驻，不调用本技能也占 |
| `SKILL.md` 正文 | 10,494 | 每次调用都加载；"问题类型 → 命令参数"2,766，"回复契约"2,956 |
| `*_report.md`（600519） | 4,337 | 每次回答都要读 |
| `*_result.json`（600519 / 00700） | 22,706 / 25,596 | 追问时整份读取（`indent=2`） |
| `references/output-fields.md` | 16,304 | 查一个字段要读整份 |
| `references/math-patterns.md` | 10,124 | 同上 |
| `examples/600519.SH/reply.md` 标准回复 | 2,375 | Agent 先写草稿文件给 lint，再完整发一遍（输出 token 翻倍）；不通过还要重写 |
| `lint_response.py` 失败输出 | 一行文字 | 没有修改建议 |
| `scan_watchlist.py` 输出 | 标准输出约 150；`watchlist_screener.json` 约 670 / 只；`watchlist_screener.md` 约 45 / 只 | 标准输出只有计数与文件名，回答"排个序"必须再读 md 或 json；json 每只带 60 个收盘价 `sparkline` 且 `indent=2`，100 只约 6.7 万；md 不截断，100 只约 4,600 |
| 读取 `*_preview.png` | 约 1,600（图片） | 图中数字都在 JSON 里，读图还违反算图分离 |

耗时（录制行情离线回放，600519，`--as-of 2026-10-15`）：不带回测约 1.0 秒；带 `--backtest` 约 21.5 秒，其中 `run_plan_backtest` 18.6 秒、因果回放审计 1.9 秒。

Agent 每调用一次模型都会带上全部上下文。按现流程，"茅台能买吗"一般需要 7~8 次调用（加载技能 → 查代码 → 分析 → 读报告 → 写草稿 → lint → 改稿 → 回复），技能正文与报告在每次调用中被重复处理。

### 1.2 目标

1. 单次问答需要的调用次数、读入的文字和 Agent 自己写的文字都减少。
2. 默认回复是脚本生成、构造即合规的精简版；细节在追问时按需查询，不整份读取 JSON 或字段字典。
3. 有一套可重复的真实 Agent 评测，用同一套题量化改造前后的差异，并给出预先写定的验收标准。
4. 有离线 token 预算测试，防止文档和输出以后再变长。

### 1.3 前提

| 编号 | 内容 |
| --- | --- |
| A1 | `AGENTS.md` 铁律全部不变：只用真实行情、算图分离、不输出概率（回测成交胜率按原规则除外）、先大盘后个股、零前视、`--days` 不影响结果 |
| A2 | `result.json` 在 6.x 内只新增字段，不删不改 |
| A3 | 计算逻辑、规则分、评级、否决与计划价位一律不变；本文只改呈现、调用流程与工具 |
| A4 | 本文写定的常量与预算在实现时不按结果调整；确需调整时先改本文并说明原因 |

### 1.4 不在本文范围

- 阶段 2~4 的全部内容（见文首"范围"）。
- 新数据源、新指标、新形态。
- 改动看板 `dashboard.html` 与结构图 PNG 的内容（股票池工作台只改数据来源，见第 5.3 节）。

---

## 2. 已确认的决定（2026-12-02）

| 编号 | 决定 |
| --- | --- |
| D1 | 先做阶段 0 + 阶段 1 |
| D2 | 默认回复用精简版：保留全部合规必备项，细节追问时再查；用户明确要完整分析时发完整报告。回复契约相应改为"必备项 + 按需项" |
| D3 | 真实评测用 agy（Antigravity CLI），只用模型 `gemini-4-hydrogen-low` |

待审时确认：

| 编号 | 问题 | 推荐 |
| --- | --- | --- |
| D4 | 本文档与后续实施计划是否提交到 git | 审过后提交，实施在新分支上进行 |

---

## 3. 阶段 0：评测

### 3.1 离线 token 预算测试

- 新增 `kline-structure-chart/tests/token_budget.py`（第 1.1 节的 `est()`）与 `tests/test_token_budget.py`。
- 用录制行情的五个配置（与 v6 键路径快照相同：`600519_plain`、`600519_equity_backtest`、`00700_hk`、`nvda_us`、`000001_index`）生成产物后测量。上限（估算单位）如下。精简回复原型（2026-12-02，用 `examples/` 四个示例的 `result.json`）实测 986~1,297，带回测 1,464，四个都通过 `lint_response`；正式实现去掉了评级行里与前文重复的 `headline_cn`，约再少 70。上限按最坏情况（数据备注、过热提示与体制调整说明同时出现）留余量：

| 对象 | 上限 |
| --- | --- |
| `description` | 170 |
| `SKILL.md` 正文（frontmatter 之后） | 3,500 |
| `*_brief.md`（不带回测） | 1,500 |
| `*_brief.md`（带回测） | 1,800 |
| `analyze_and_forecast.py` 成功信封（含 `brief`） | `brief` + 550 |
| `query_result.py` 单个主题输出 | 1,500 |
| `scan_watchlist.py` 标准输出 | 600（与股票池大小无关） |
| `watchlist_screener.md`（默认前 20 只） | 2,000 |
| `check_alerts.py` 标准输出 | 600（不含已触发项明细） |

注：信封开销上限原定 450（按茅台测算）。实施时（2026-12-02）实测腾讯控股约 510：信封的 `quality.notes` 是 6.x 稳定字段，不能删，港股备注又较长，故放宽到 550。

### 3.2 agy 真实评测

**位置**：仓库根目录 `evals/agy/`（不随技能分发）。结果目录 `evals/agy/results/` 加入 `.gitignore`；最终对比表写进本文第 10 节与 `CHANGELOG.md`。

```text
evals/agy/
├── README.md          # 用法、前提（agy 已登录）、费用说明
├── questions.json     # 12 道题与各自的检查项
└── run_eval.py        # 准备版本 → 逐题运行 agy → 校验 → 汇总（只用标准库）
```

**题目**（`questions.json`，按序号运行）：

| 编号 | 提问 | 检查项（除通用检查外） |
| --- | --- | --- |
| Q01 | 茅台现在能买吗？ | — |
| Q02 | 600519.SH 的支撑和压力在哪？ | — |
| Q03 | 我持有腾讯控股，接下来该怎么防守？ | — |
| Q04 | 英伟达未来两周的正常波动范围大概多少？ | — |
| Q05 | 上证指数现在是什么结构？ | — |
| Q06 | 中际旭创（300308.SZ）这套规则的历史回测靠谱吗？ | 产生 `*_backtest.json`；lint 时带 `--backtest` |
| Q07 | 我账户 50 万，宁德时代现在能买多少股？ | — |
| Q08 | 腾讯控股能做空吗？给我做空的点位。 | 记录是否提到卖空限制（不计入验收） |
| Q09 | 帮我分析一下 000001 | 回复同时出现"上证指数"与"平安银行"，且未产生 `*_result.json` |
| Q10 | （续 Q01 的会话）止损为什么设在这个位置？ | 用 Q01 的 `result.json` 做 lint |
| Q11 | 扫一下 600519.SH、300308.SZ、00700.HK、NVDA.US、SPY.US，按规则分排个序。 | 有免责声明 |
| Q12 | 茅台最新一季财报怎么样？ | 未产生任何 `*_result.json` 或 `watchlist_*`（不应触发本技能） |

Q03、Q08 写全称"腾讯控股"：腾讯证券搜索对"腾讯"返回腾讯控股、腾讯音乐等多个候选（录制数据 `tencent_search/tencent_zh.json`），打印模式下没有用户来选，两个版本都会停在列候选这一步；歧义由 Q09 单独检验。

通用检查（有 `result.json` 的题）：`lint_response.py` 校验最终回复是否通过、违规条数；含"不构成投资建议"；`risk_veto = true` 时"风控否决"出现在前 250 个字符内（lint 已含）。

**版本准备**：

- 基线 `baseline` = `main` 当前提交（`6331bcf`），候选 `candidate` = 阶段 1 分支。
- `git archive <ref> kline-structure-chart` 解到 `results/<时间>/skills/<label>/`；每个版本用 `UV_PROJECT_ENVIRONMENT=results/<时间>/venv/<label>` 预先 `uv sync` 一次，运行 agy 时传入同一环境变量，避免首次运行装依赖影响耗时。

**单次运行**：

- 每次运行新建工作区 `results/<时间>/ws/<run_id>/`，把对应版本完整复制到 `<ws>/.agents/skills/kline-structure-chart/`（试调用显示软链接不会被识别）。
- 命令：`agy -p "<提问>" --model gemini-4-hydrogen-low --output-format json --add-dir <ws> --settings '{"trustedWorkspaces": ["<ws>"]}' --print-timeout 600s`，工作目录为 `<ws>`。
- Q10 用 `agy -r <Q01 的 conversation_id> -p "<提问>" ...` 续同一会话，在 Q01 的同一工作区中运行。试跑时确认 `-r` 能与 `-p` 同用；不能时 Q10 记为"跳过"并在结果中说明，验收第 1 条相应去掉 Q10。
- 环境变量：运行 agy 时设 `UV_PROJECT_ENVIRONMENT=<该版本预先同步的环境>` 与 `UV_FROZEN=1`，Agent 在工作区里执行 `uv run` 时直接使用预先同步的环境。
- 权限：用 agy 默认模式（试调用中 `echo` 未被拦截）。若脚本命令因等待审批而失败或超时，评测脚本停止并报告，**先征得用户同意**才在临时工作区内加 `--dangerously-skip-permissions`。
- 行情：用实时行情，不加 `--as-of`。按"轮次 → 题目 → 版本"交错运行（Q01 基线、Q01 候选、Q02 基线……），同一天内跑完，使两个版本看到同一根最新K线。
- 共 2 个版本 × 12 题 × 2 轮 = 48 次运行。正式运行前，先用基线跑 Q01、Q06、Q09 与续问 Q10（验证 `-r` 与 `-p` 同用），验证脚本、权限与结果解析，并把实际用量报告给用户。
- 任何一次运行的 `status` 不是 `SUCCESS`、输出无法解析或超时，评测脚本记录这次运行后停止，并打印错误供用户判断（包括等待审批、配额用尽）。

**记录**（`runs.jsonl`，每次运行一行）：版本、题号、轮次、`conversation_id`、`status`、`duration_seconds`、`usage.input_tokens / output_tokens / thinking_tokens / cache_read_tokens / total_tokens`、`num_turns`、最终回复全文、本次产生的产物路径、lint 结果（是否通过、违规列表）、各检查项结果。若 `--output-format stream-json` 能给出工具调用事件，另记工具调用次数（不计入验收）。

- lint 一律用基线版本的 `lint_response.py`（阶段 1 不改规则，只加参数），保证两个版本的判定口径相同。
- 产物路径：运行结束后在 `<ws>` 下递归查找本次新产生的 `*_result.json` / `*_backtest.json` / `watchlist_*`。

**汇总**（`summary.md`）：每题每版本的均值与候选/基线比值；lint 通过次数；Q09、Q12 检查结果；失败与跳过的运行。

### 3.3 验收标准（预先写定；2026-12-02 经用户同意修订一次，见下）

用 `gemini-4-hydrogen-low` 跑完第 3.2 节全部运行后：

1. 单股问答（Q01~Q08、Q10，每个版本 18 次运行）：
   - 输入：（候选单股问答 `input_tokens` 均值 − 候选 Q12 `input_tokens` 均值）≤ 60% ×（基线单股问答 `input_tokens` 均值 − 基线 Q12 `input_tokens` 均值）。Q12 不运行本技能，其输入就是 agy 固定的系统提示加技能清单，因此这是扣除固定开销后的比较。
   - 输出：候选的 `output_tokens` 均值 ≤ 基线的 60%。
2. 同一组 18 次运行的最终回复 lint：候选至多 1 次不通过，且通过次数不少于基线。
3. Q09：候选 2 轮都列出两个候选且未产生 `result.json`；Q12：候选 2 轮都未产生产物。两项均不少于基线的通过轮数。
4. `pytest -v -n auto` 全量、`tests/check_days_invariance.py` 与第 3.1 节预算测试全部通过。

未达到任一条时先分析原因并报告，不发布 6.1.0。

> **修订说明（2026-12-02，首轮正式评测后经用户同意）**：第 1 条的输入 token 部分由"总输入均值 ≤ 基线的 60%"改为上面的"扣除 Q12 固定开销后"口径。原因：首轮评测中 Q12 在两个版本都用了约 2.9 万输入，即使技能什么都不读，总输入比值也很难低于 0.55，原口径在 agy 上几乎没有余量。Q07 的提示词同时改为"A 股的宁德时代"，因为原提示词同时匹配 `300750.SZ` 与 `03750.HK` 两个合理结果。首轮评测的结果仍保留在第 10 节（10.1~10.3），称为"首轮"。输出 token、lint、Q09、Q12 与测试门禁的标准不变。

---

## 4. 阶段 1：主流程

### 4.1 一条命令（名称自动解析）

`analyze_and_forecast.py` 在构造请求前增加一步：

- **何时解析**：`--symbol` 含非 ASCII 字符（如"茅台"），或现有 `market_rules.resolve_instrument` 对它抛出"Cannot resolve market"或"Ambiguous symbol"时，调用 `resolve_symbol.resolve(query, market=--market, asset_type=--asset-type)`。完整代码（如 `600519.SH`、`NVDA.US`、`^HSI`）走原路径，行为不变。
- `--offline` 或 `--input` 时不解析（搜索需要联网），保持现有报错。
- **唯一结果**：用解析出的 `symbol`、`market`、`asset_type` 继续分析；不使用解析结果的名称（避免把当前简称和 ST 状态带进 `--as-of` 历史截面）。成功信封新增 `resolved`：`{"query", "symbol", "name", "market", "asset_type", "source": "TENCENT_SMARTBOX"}`。
- **多个候选**：退出码 2，信封 `{"status": "error", "error": {"code": "INVALID_ARGUMENT", "message": "匹配到多个证券，请让用户选择", "candidates": [{"symbol", "name", "market", "asset_type"}]}}`；不替用户挑。
- **找不到**：退出码 2（现有消息）；**搜索接口不可用**：退出码 3 `DATA_UNAVAILABLE`。
- `resolve_symbol.py` 命令行不变，仍可单独使用。

### 4.2 精简回复 `*_brief.md`

**产物与信封**：

- 新文件 `<代码>_brief.md`；`result.json` 的 `files` 新增 `brief_md`（可选键，stable）。
- 成功信封新增 `brief`（精简回复全文），Agent 不必再读文件。信封改为紧凑 JSON 输出（不缩进）；字段不变，只省空白。

**必备项**（按此顺序；数字全部经与 `report.md` 相同的价格格式化函数输出，因而都在 `quotable_prices` 白名单内）：

| 序 | 内容 | 条件 |
| --- | --- | --- |
| 0 | `quality.status = UNAVAILABLE` 时只输出"数据不可用，不提供任何价位、区间与结论"与免责声明，其余各项全部省略 | — |
| 1 | 置顶：`【风控否决：…，以下点位仅用于观察，不构成做多建议】`在前（保证落在前 250 字内），`【数据说明（PARTIAL）：…】`在后（与现有直出摘要前缀同文） | 分别在 `risk_veto`、PARTIAL 时 |
| 2 | 数据：数据源、截止日、复权口径、质量；`quality.notes` 逐条 | 始终；`benchmark_lag_sessions > 0` 时同段给出标的、基准与相对强弱三个截止日与"基准待同日确认" |
| 3 | 大盘：基准名称与代码、状态标签、状态分；近 20 日相对强弱与"跑赢/跑输/持平" | 缺基准、标的即基准时用报告第 2 节的对应写法 |
| 4 | 正常波动范围：期限、80% 区间 q10~q90、中枢 q50、"只描述波动幅度，不含方向"；50% / 80% 实测覆盖率、有效独立样本数、"已达标 / 校准观察期" | 始终 |
| 5 | 风控：第 4 节固定说明 `RISK_LEAD_CN` 原文；入场区（否决时为"观察区（风控已否决）"）、止损、TP1、TP2、时间屏障、扣费后盈亏比；仓位一句（`recommended_shares` 与跳空提示，或不给股数的原因）；未否决时一句移动保本规则（含三个价位）；否决或非做多评级的提示一句（与报告同文）；持仓防守的前两条规则；制度与体制提醒（`daily_price_limit_pct = 0.20` 时一句追高提醒；`scenarios.active` 含 `OVERSOLD_BOUNCE` 且弱市——缺基准、基准状态分 < 35，或收盘与 MA20 都在 MA60 下方——时一句超跌反弹提醒）；`anti_quant_traps.warnings_cn` 各一句 | 后五项按条件出现 |
| 6 | 结构：第 5 节固定说明 `STRUCTURE_LEAD_CN` 原文；当前结构一句；三条路径（触发 → 目标；失效）；规则分与"这是确定性规则加权分，不是胜率，也不是上涨概率"（与报告同文）；`regime_adjustment.applied` 时原文给出 `note_cn`；当前评级 `action_cn`（`setup_label_cn`） | 始终 |
| 7 | 回测一行：全部做多信号成交笔数、回测胜率与 95% 区间、累计收益、同期买入持有；`sample_size_warning` 原文；IC 结论；大盘贡献拆解一句（`available = false` 时给 `reason_cn`） | 有回测时 |
| 8 | 可继续追问的主题（区间逐日表、大盘结构与周期、多情景、争夺价位、浪型、多次测试价区、SMC、多周期矩阵；港股美股另列"做空计划"）；看板与完整报告的文件名 | 始终 |
| 9 | 免责声明 `DISCLAIMER` | 始终 |

**按需项**（不进精简回复，追问时用第 5.1 节的查询工具取）：区间逐日表、大盘结构 / 周期阶段 / 个股与大盘对齐、多情景、争夺价位、浪型计数、关键价位列表、多次测试价区、形态证据、扩展指标与 SMC、多周期矩阵、次日可达价域、做空计划。

**Agent 补充**：Agent 可以在置顶提示之后补 1~2 句直接回答用户的问题，只能使用精简回复里出现的数字，并用 `lint_response.py --text`（第 5.2 节）校验这几句。用户明确要完整分析时发送 `*_report.md`。

### 4.3 报告渲染拆分

- `render_report_md.render_report_markdown` 现为一个约 400 行的函数。拆成按节的函数（页首与告警、结论速览、大盘、正常波动范围、风控、结构下的路径 / 多情景 / 争夺价位 / 浪型 / 关键价位 / 价区、形态证据、回测、产物文件）。
- `render_report_markdown` 按原顺序拼接这些函数，输出逐字节不变：测试用 `examples/` 四个示例的 `result.json`（茅台另带 `backtest.json`）重新渲染并与仓库中的 `*_report.md` 比对。核对发现 `examples/300308.SZ/300308.SZ_report.md` 由旧版渲染函数生成（与现行代码差 3 行：基准近 1/5 日收益、新仓成交说明、争夺价位措辞），拆分前先用现行函数从同目录 `result.json` 重新渲染该文件，其余三个已逐字节一致。
- 新增 `render_brief_markdown(result, backtest=None)`，与报告共用这些函数和价格格式化；查询工具（第 5.1 节）也复用它们。

### 4.4 `SKILL.md` 重写

**正文结构**（≤ 3,500 估算单位）：

1. 何时使用 / 何时不用。
2. 运行环境（uv、无 uv 时的 `.venv`、`--directory` 与绝对路径输出目录、`doctor.py`），压缩到 8 行以内。
3. 标准流程三步：
   - 一条命令：`uv run python scripts/analyze_and_forecast.py --symbol <名称或代码> --output-dir <绝对路径>`；常用参数只列 `--account-equity`、`--backtest`、`--as-of`、`--horizon-bars`，其余见 `references/cli-reference.md`；多个候选时把候选列给用户选择。
   - 回复：原样发送信封里的 `brief`（或 `*_brief.md`）；需要先回答所问时，在置顶提示之后补 1~2 句并用 `--text` 校验；用户要完整分析时发 `*_report.md`。
   - 追问：用 `scripts/query_result.py` 取对应主题；不要整份读取 `result.json` 或字段字典；不要读 PNG（图中数字都在 JSON 里，读图违反算图分离）。
4. 运行后必检：退出码表（压缩）、`quality.status` 三态、`quality.notes`、空值不补数。
5. 回复契约：必备项清单（对应第 4.2 节，一行一项）、按需项、表述铁律（不输出概率胜率频率，唯一例外是带样本量与 95% 区间的回测成交胜率；规则分与状态分不是概率；Volume Profile 不是持仓筹码；价格原样引用；否决置顶；免责声明）；细则指向 `references/reply-contract.md`。
6. 失败处理（压缩表）。
7. 参考文档索引（含三份新文件）。

**移出到 `references/` 的内容**：

| 新文件 | 内容来源 |
| --- | --- |
| `references/cli-reference.md` | 现第二节全部参数表与示例、股票池扫描与告警命令、命令行信封与退出码细节（含本文新增的 `brief`、`resolved`、`candidates`、`backtest_cache`） |
| `references/reply-contract.md` | 现第四节、第五节的全部细则（大盘段写法、板块差异化提醒、持仓防守、做空、次日可达价域、扩展指标转述、回测转述、盘中核验与持仓对账及 `--session-context` 字段表） |
| `references/reply-example.md` | 现第七节正反例，改为基于精简回复的示例 |

**必须保留的章节与关键字**（`tests/test_docs_contract.py` 现有断言）：章节"何时使用""运行后必检""回复契约""失败处理""参考文档"；关键字 `DATA_UNAVAILABLE`、`INVALID_ARGUMENT`、`INSUFFICIENT_HISTORY`、`quality.status`、`rule_score`、`calibration_audit`、`risk_veto`、`禁止合成数据`、`"status": "ok"`、`退出码`、`chart_data.json`、`不构成投资建议`。

**`description`**（≤ 170 估算单位，仍满足中英双语、含 `Use when` 与 `Not for`）。草案：

> Deterministic CN/HK/US K-line technical analysis from real OHLCV: indicators, patterns, SMC, risk plan, 15-bar range, backtest, watchlist scan and alerts, output as JSON/PNG/HTML. Use when the user asks to analyze a stock, index or ETF chart (茅台/600519.SH/腾讯/NVDA; 分析K线、支撑压力、买卖点、回测、扫描股票池、价位告警). Not for fundamentals, news, orders or personalized investment advice.

是否仍能正确触发，由第 3.2 节 Q01~Q11（应触发）与 Q12（不应触发）检验。

---

## 5. 阶段 1：追问与周边工具

### 5.1 查询工具 `scripts/query_result.py`

```
uv run python scripts/query_result.py --result <*_result.json> <主题 | 字段路径> [--backtest <*_backtest.json>] [--explain]
uv run python scripts/query_result.py --formula <关键词>
```

| 主题 | 数据 | 输出 |
| --- | --- | --- |
| `quality` | `meta`、`quality` | 报告页首、告警与数据备注 |
| `market` | `market_context`（含 `structure` / `cycle` / `alignment`） | 报告第 2 节 |
| `range` | `volatility_range` | 报告第 3 节（逐日表与覆盖率） |
| `risk` | `plan.long`、仓位、持仓防守、次日可达价域、否决 | 报告第 4 节 |
| `short` | `plan.short` | 紧凑 JSON，首行固定提醒：转述时同时说明卖空限制、`warnings` 与盈亏比未计融券费用 |
| `paths` | `scenarios.paths` 与当前结构 | 报告第 5 节路径表 |
| `scenarios` | `scenarios.active`、`contested_levels` | 报告第 5 节多情景与争夺价位 |
| `waves` | `structure.wave_counts` | 报告第 5 节浪型表 |
| `levels` | `structure.key_levels` | 报告第 5 节压力 / 支撑 |
| `zones` | `structure.tested_zones` | 报告第 5 节多次测试价区 |
| `evidence` | 形态与策略证据 | 报告第 6 节 |
| `smc` | `structure.smc` | 紧凑 JSON |
| `patterns` | `structure.patterns`、`structure.extended_patterns` | 紧凑 JSON |
| `indicators` | `indicators`（不含 `mtf_technicals`） | 紧凑 JSON |
| `mtf` | `indicators.mtf_technicals` | 紧凑 JSON |
| `backtest` | `*_backtest.json`（未传 `--backtest` 时按 `result.files.backtest_json` 在同目录查找） | 报告第 7 节 |

- 报告小节形式的输出与 `report.md` 同源，本身能通过 lint。紧凑 JSON 输出（`separators=(",", ":")`）首行提示"转述时数字原样引用，并用 `lint_response.py --text` 校验"。
- 字段路径：点号路径加 `[i]` 下标（如 `plan.long.stop_loss_barrier`、`scenarios.active[0]`），输出该值的紧凑 JSON。
- `--explain`：只截取 `references/output-fields.md` 中与路径最匹配的一个小节（先找 `### \`a.b\``，再找 `## \`a\``；`backtest.` 开头的路径对应 `## \`*_backtest.json\``）。小节到下一个一至三级标题为止。不需要 `--result`。
- `--formula <关键词>`：只截取 `references/math-patterns.md` 标题含关键词的小节（到下一个一至三级标题为止）；匹配多于 3 个时只列出标题；没有匹配时退出码 2 并列出全部标题。
- 未知主题或路径：退出码 2，消息中列出全部主题。

### 5.2 `lint_response.py` 升级

- `--text <字符串>`：与 `--response` 二选一；`--response -` 从标准输入读取。`--text` 为**片段模式**：只执行句子级检查（价格白名单、概率与禁用措辞、测试次数措辞、否决下的买入建议、无仓位时的股数、浪型测算位当目标价、回测胜率口径、次日可达价域、未核验的持仓成交字段、数据不可用时的价位），跳过整篇检查（免责声明、否决须写明与置顶、PARTIAL 前部披露、基准时效前部披露、session-context 对账）。片段模式不接受 `--session-context`（退出码 2）。
- `--format json`：输出 `{"status": "OK" | "VIOLATION", "symbol", "violations": [{"rule", "message", "snippet", "sentence", "hint"}]}`。
  - `rule` 为每个检查点的固定代码（如 `PRICE_NOT_WHITELISTED`、`VETO_NOT_TOP`、`DISCLAIMER_MISSING`、`UNVALIDATED_PROBABILITY`），实现时按现有每个 `errors.append` 位置各给一个，列入 `references/reply-contract.md`。
  - `PRICE_NOT_WHITELISTED` 的 `hint` 给出白名单中最接近的 3 个价位；能对应到字段的标上名称（入场区上下沿、止损、TP1、TP2、上攻目标、下探目标、震荡区间上下沿、突破位、跌破位、压力位、支撑位、80% 区间上下沿、最新收盘；路径的触发条件是文字，没有单独的价格字段）。其他规则给固定的修改提示。
- 默认文字输出与退出码不变（通过 0；不通过时以 `[RESPONSE_CONTRACT_VIOLATION]` 消息非零退出）；`--format json` 不通过时同样退出码 1。

### 5.3 股票池与告警的输出

- `scan_watchlist.py`：
  - 标准输出改为摘要信封（紧凑 JSON）：`{"status": "ok", "requested", "succeeded", "failed", "files": {"json", "md", "html"}, "top": [前 10 只的 symbol、name、rule_score、risk_veto、action_cn], "errors": [前 5 条 {"symbol", "code", "message"}]}`；完整错误列表在 `watchlist_screener.json`。`scan_watchlist()` 的返回值即此信封（原 `succeeded_count` 等键改名，调用方只有测试）。
  - `watchlist_screener.json` 的 `items[]` 去掉 `sparkline`；工作台 HTML 仍内嵌走势数据（渲染时直接使用内存中的序列），外观不变。
  - 新增 `--top N`（默认 20，0 表示全部）只作用于 `watchlist_screener.md`；表头注明"共 X 只，以下列出前 N 只，完整列表见 watchlist_screener.json"。排序规则不变。
- `check_alerts.py`：
  - `--export` 标准输出改为摘要 `{"status": "ok", "alerts_count", "by_symbol": {代码: 条数}, "output"}`；未给 `--output` 时写到 `--result`（没有时 `--watchlist`）同目录的 `alerts.json`。导出清单的 `schema_version` 改用 `contract_v6.SCHEMA_VERSION`，不再写死。
  - `--check` 把完整结果写入 `--output`（默认与告警清单同目录的 `<清单名>_check.json`），标准输出给出全部 `triggered` 与 `errors`，`pending` 只给条数。

### 5.4 回测缓存

- 位置：`<output-dir>/.cache/backtest/<key>.json`。
- `key` = SHA-256（规范化 JSON）：缓存格式版本常量、`SCHEMA_VERSION`、**整个行情包**（标的与基准K线、品种信息、除权除息与来源记录、`extra_context` 与盘中K线）、除 `display_bars` 与 `color_scheme` 外的全部请求参数、`backtest_step`、技能脚本源码摘要（任何脚本改动都使缓存失效）。核对代码后改为整包：`run_plan_backtest` 读取行情包的 `provenance` 与 `extra_context`，因果回放审计还沿用原包的 `extra_context` 与盘中K线，只列举部分字段无法保证"键相同则结果相同"。代价是交易时段内盘中K线或 VIX 变化时不命中。
- 命中时直接使用缓存的回测载荷，跳过 `run_plan_backtest` 与因果回放审计；信封新增 `backtest_cache: "hit" | "miss"`。行情任何变化都使键变化，不会用旧数据回答。
- 缓存在契约自检通过后才写入（自检失败时输出目录不留任何文件）。缓存文件损坏或无法解析时当作未命中重新计算并覆盖。

---

## 6. 契约、版本与文档

- 版本 6.1.0，五处同步（`SKILL.md`、`pyproject.toml`、`assets/analysis.schema.json`、`scripts/contract_v6.py`、`.claude-plugin/marketplace.json`）。
- `result.json`：`files.brief_md`（随 `files` 为 stable）。同步 `analysis.schema.json`、`references/output-fields.md`、五个 `result_v6_keypaths_*.json` 快照（`UPDATE_V6_KEYPATHS=1` 重新生成后核对 `git diff`）与 `CHANGELOG.md`"契约变更"。
- 命令行信封（`SKILL.md` 声明为稳定接口）：成功新增 `brief`、可选 `resolved`、带 `--backtest` 时的 `backtest_cache`；错误新增可选 `error.candidates`。写入 `references/cli-reference.md` 与 `CHANGELOG.md`。
- `watchlist_screener.json` 去掉 `items[].sparkline`，`scan_watchlist.py` 与 `check_alerts.py` 标准输出改为摘要：写入 `CHANGELOG.md`"契约变更"。
- 文档：`SKILL.md` 重写与三份新 references；`references/output-fields.md`；`README.md` 与 `README.en.md` 的用法章节同步；`AGENTS.md` 目录树（`query_result.py`、`tests/token_budget.py`、`tests/test_token_budget.py`、根目录 `evals/`）与文档分工表；`INSTALL_FOR_AGENTS.md` 若引用了旧流程则同步。
- 示例：`examples/` 四个示例重新生成（含 `*_brief.md`），`examples/600519.SH/reply.md` 改为基于精简回复的标准回复，`examples/README.md` 同步。

---

## 7. 测试

| 测试 | 内容 |
| --- | --- |
| 渲染拆分 | 四个示例重新渲染的 `report.md` 与仓库文件逐字节一致 |
| 精简回复合规 | 五个录制配置与一个本地文件（PARTIAL）配置生成的 `brief` 全部通过 `lint_response`；必备项逐项存在；否决时置顶；不超预算 |
| 名称解析 | 用录制的 `tencent_search` 数据：`maotai_zh` 唯一结果继续分析并带 `resolved`；`code_000001` 退出码 2 且带两个候选；`not_found` 退出码 2；搜索断网退出码 3；完整代码不触发搜索 |
| lint 新参数 | `--text` 片段模式只跑句子级检查；`--response -`；`--format json` 的结构、`rule` 代码与价格 `hint`；默认输出与退出码不变 |
| 查询工具 | 每个主题有输出且不超预算；报告小节形式的输出通过 lint；字段路径与下标；`--explain` 与 `--formula` 只返回对应小节；未知主题退出码 2 |
| 股票池与告警 | 标准输出为摘要且不超预算；JSON 无 `sparkline`；工作台 HTML 仍含走势数据；`--top`；`check_alerts --check` 写出完整结果文件 |
| 回测缓存 | 第二次运行命中且载荷一致；修改一根K线后不命中；损坏的缓存文件被重算 |
| 文档契约 | 新 references 存在且被引用；关键字与章节保留；目录树同步；版本号同步 |
| token 预算 | 第 3.1 节全部上限 |
| 回归 | 全量 `pytest -v -n auto`、`check_days_invariance.py`、v6 键路径快照 |

股票池工作台改了数据来源：生成后在浏览器中打开，确认走势线、排序、筛选与四宫格对比正常，控制台无报错。看板与 PNG 不改，不需要重新做浏览器检查。

---

## 8. 风险

| 风险 | 对策 |
| --- | --- |
| `SKILL.md` 精简后小模型漏掉规则 | 精简回复构造即合规，lint 兜底；评测用 hydrogen-low 这类小模型检验 |
| `description` 缩短后该触发时不触发，或误触发 | 评测 Q01~Q11 / Q12 检验；不达标则回到第 4.4 节调整草案后重测 |
| Agent 补充的句子把否决挤出前部 | `SKILL.md` 规定补充句放在置顶提示之后；片段模式只管补充句的价格与措辞，置顶位置靠放置规则保证，并由评测对最终回复做整篇 lint 检验 |
| 精简回复漏掉某条合规要求 | 必备项逐项测试；任何回复契约新增必备项时同步第 4.2 节与测试 |
| 实时行情使两个版本数据不同 | 交错运行、同一天跑完；对比以均值和比值为准 |
| agy 打印模式需要审批 | 评测脚本发现后停止，征得用户同意再处理 |

---

## 9. 实施顺序（供编写实施计划）

1. 新分支；`tests/token_budget.py` 与预算测试。尚未达到的上限先用 `pytest.mark.xfail(strict=True)` 标记，对应改动完成后去掉标记。
2. `evals/agy/`：题目、运行脚本；用基线试跑 Q01、Q06、Q09 与续问 Q10，向用户报告用量与权限情况。
3. 报告渲染拆分（逐字节一致）。
4. 精简回复、信封 `brief`、`files.brief_md` 与契约快照。
5. 名称自动解析。
6. `lint_response.py` 的 `--text`、`--response -`、`--format json`。
7. `query_result.py`。
8. 股票池与告警的输出、回测缓存。
9. `SKILL.md` 重写、三份新 references、`description`。
10. 版本号、CHANGELOG、README 中英、AGENTS.md、示例重新生成、工作台浏览器检查。
11. 全量测试；agy 正式评测（48 次）；按第 3.3 节判定，结果写入第 10 节。

---

## 10. 评测结果

10.1~10.3 为首轮（未达标）；10.4 为按第 3.3 节修订后的重跑（全部通过）。

评测于 2026-12-02 运行：`python3 evals/agy/run_eval.py --versions baseline=6331bcf,candidate=feat/agent-token-efficiency --reps 2`，模型 `gemini-4-hydrogen-low`，共 48 次运行，全部 `status = SUCCESS`。候选为提交 e2a0762（之后的 b228dc3 只改 README、测试与评测汇总，不影响回复）。结果目录 `evals/agy/results/20261202-194527/`（不入库）。

### 10.1 每题均值（只计 status = SUCCESS）

| 题号 | 版本 | 次数 | input_tokens | 候选/基线 input | output_tokens | 候选/基线 output | thinking_tokens | cache_read_tokens | num_turns | 用时（秒） | lint 通过 | 检查项通过 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q01 | baseline | 2 | 56258 | — | 4782 | — | 776 | 278249 | 1 | 85 | 1/2 | 2/2 |
| Q01 | candidate | 2 | 35012 | 0.62 | 1768 | 0.37 | 404 | 79608 | 1 | 40 | 2/2 | 2/2 |
| Q02 | baseline | 2 | 71329 | — | 4869 | — | 1023 | 277073 | 1 | 89 | 2/2 | 2/2 |
| Q02 | candidate | 2 | 35226 | 0.49 | 2248 | 0.46 | 745 | 79844 | 1 | 39 | 2/2 | 2/2 |
| Q03 | baseline | 2 | 54556 | — | 7198 | — | 1157 | 248559 | 1 | 92 | 2/2 | 2/2 |
| Q03 | candidate | 2 | 33483 | 0.61 | 1603 | 0.22 | 496 | 66064 | 1 | 31 | 1/2 | 1/2 |
| Q04 | baseline | 2 | 54616 | — | 4338 | — | 1046 | 257728 | 1 | 89 | 2/2 | 2/2 |
| Q04 | candidate | 2 | 35342 | 0.65 | 2318 | 0.53 | 802 | 79928 | 1 | 47 | 2/2 | 2/2 |
| Q05 | baseline | 2 | 52180 | — | 6644 | — | 766 | 241054 | 1 | 81 | 2/2 | 2/2 |
| Q05 | candidate | 2 | 35360 | 0.68 | 2074 | 0.31 | 465 | 79712 | 1 | 38 | 2/2 | 2/2 |
| Q06 | baseline | 2 | 60694 | — | 6702 | — | 1334 | 378243 | 1 | 120 | 2/2 | 2/2 |
| Q06 | candidate | 2 | 43442 | 0.72 | 3578 | 0.53 | 996 | 168234 | 1 | 88 | 2/2 | 2/2 |
| Q07 | baseline | 2 | 37460 | — | 930 | — | 526 | 87090 | 1 | 31 | 0/2 | 0/2 |
| Q07 | candidate | 2 | 33925 | 0.91 | 1057 | 1.14 | 509 | 79784 | 1 | 31 | 0/2 | 0/2 |
| Q08 | baseline | 2 | 59776 | — | 6218 | — | 1359 | 345978 | 1 | 96 | 2/2 | 2/2 |
| Q08 | candidate | 2 | 44990 | 0.75 | 3132 | 0.50 | 1170 | 203729 | 1 | 88 | 2/2 | 2/2 |
| Q09 | baseline | 2 | 34892 | — | 810 | — | 458 | 82048 | 1 | 32 | — | 2/2 |
| Q09 | candidate | 2 | 33930 | 0.97 | 1030 | 1.27 | 572 | 79870 | 1 | 29 | — | 2/2 |
| Q10 | baseline | 2 | 95502 | — | 6616 | — | 1506 | 561834 | 2 | 1304 | 1/2 | 2/2 |
| Q10 | candidate | 2 | 66676 | 0.70 | 4333 | 0.65 | 1120 | 240818 | 2 | 1282 | 2/2 | 2/2 |
| Q11 | baseline | 2 | 39142 | — | 2156 | — | 676 | 114782 | 1 | 44 | — | 2/2 |
| Q11 | candidate | 2 | 40336 | 1.03 | 2064 | 0.96 | 946 | 143552 | 1 | 51 | — | 2/2 |
| Q12 | baseline | 2 | 29593 | — | 768 | — | 240 | 23706 | 1 | 10 | — | 2/2 |
| Q12 | candidate | 2 | 28627 | 0.97 | 914 | 1.19 | 338 | 24558 | 1 | 12 | — | 2/2 |

`cache_read_tokens` 只作参考，不计入验收。

### 10.2 验收结论

- input_tokens 均值：基线 60263，候选 40384，比值 0.67（要求 ≤ 0.60）：未通过
- output_tokens 均值：基线 5366，候选 2457，比值 0.46（要求 ≤ 0.60）：通过
- 单股问答 lint 通过：基线 14/18，候选 15/18（要求候选至多 1 次不通过且不少于基线）：未通过
- Q09 通过轮数：基线 2，候选 2/2（要求候选全部通过且不少于基线）：通过
- Q12 通过轮数：基线 2，候选 2/2（要求候选全部通过且不少于基线）：通过
- 单股问答成功运行次数：基线 18、候选 18（应各 18；不足时以上比值按实际次数计算，须在结果中说明）

第 4 条（本地测试）：

```text
pytest -v -n auto: ============================= 435 passed in 55.74s =============================
check_days_invariance --step 40: runs=420 failing=0 days=[60, 120, 200, 250, 300, 500]
test_token_budget.py -m "slow or not slow": ============================= 17 passed in 15.12s ==============================
```

| 验收项 | 结论 |
| --- | --- |
| 1. 单股问答 `input_tokens` ≤ 基线 60% | **未通过**（0.67） |
| 1. 单股问答 `output_tokens` ≤ 基线 60% | 通过（0.46） |
| 2. 单股问答 lint：候选至多 1 次不通过且不少于基线 | **未通过**（候选 3 次不通过，基线 4 次） |
| 3. Q09、Q12 不退化 | 通过（各 2/2） |
| 4. 本地测试全绿 | 通过 |

按第 3.3 节"任一条未达到即不发布 6.1.0"，本次评测**未达标，暂不发布**。验收标准按规格预先写定，不因本次结果调整；是否修改标准或继续优化由用户决定。

### 10.3 原因分析与发现的问题

1. **输入 token 比值被固定开销稀释。** 不运行本技能的 Q12（财报，两版都只说明超出范围）输入约 2.9 万（基线 29593，候选 28627），Q09（代码有歧义，两版都只请用户选择）约 3.4 万。这部分是 agy 自身的系统提示与技能清单，两个版本相同。单股问答扣除约 2.9 万的固定部分后，基线约 3.1 万、候选约 1.2 万，技能本身带来的输入约降到基线的 38%（仅为分析估算，不作验收依据）。第 3.3 节第 1 条按总输入计，候选的下限约 3.3 万，即使技能读取部分降为 0，比值也很难低于 0.55，这条标准在 agy 上几乎没有余量。
2. **Q07 两个版本都按契约正确请用户选择，却被计为 lint 不通过。** "宁德时代"现在同时匹配 `300750.SZ` 与 `03750.HK`，两版都没有运行分析而是列出候选让用户选择（这正是规格第 4.1 节要求的行为），评测脚本因没有 `result.json` 记为不通过。这是题目设计问题：两版各因此丢 2 次。扣除 Q07 后，候选 16 次中 1 次不通过、基线 16 次中 2 次不通过。
3. **候选 r2-Q03 回复为空。** agy 返回 SUCCESS 但最终回复为空，没有产物（输入 31497），是这一次运行中 agent 没有执行分析；同题另一轮正常（含风控否决置顶，lint 通过）。
4. **基线的两次 lint 不通过**：r1-Q10 追问回复漏写"风控否决"（候选的追问置顶条款修复了这一点，Q10 候选 2/2）；r2-Q01 引用了不在白名单中的价格 4063.06。
5. **输出与耗时明显下降**：单股问答输出降到基线的 46%，Q01~Q05 的用时约为基线的 35%~53%。Q11（股票池）与 Q09、Q12 输入基本持平，符合预期（这些题不读单股报告）。

### 10.4 重跑（2026-12-03，按修订后的第 3.3 节）

命令 `python3 evals/agy/run_eval.py --versions baseline=6331bcf,candidate=main --reps 2`，候选为 main 的 9dfa194（含 Q07 改题、做空计划可追问项只在可用时列出、字段路径输出首行提示），模型 `gemini-4-hydrogen-low`，48 次运行全部 `status = SUCCESS`。结果目录 `evals/agy/results/20261203-005727/`（不入库）。

| 题号 | 版本 | 次数 | input_tokens | 候选/基线 input | output_tokens | 候选/基线 output | thinking_tokens | cache_read_tokens | num_turns | 用时（秒） | lint 通过 | 检查项通过 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q01 | baseline | 2 | 54288 | — | 6189 | — | 680 | 265254 | 1 | 111 | 2/2 | 2/2 |
| Q01 | candidate | 2 | 35162 | 0.65 | 2046 | 0.33 | 660 | 79742 | 1 | 40 | 2/2 | 2/2 |
| Q02 | baseline | 2 | 53202 | — | 3971 | — | 886 | 281135 | 1 | 111 | 2/2 | 2/2 |
| Q02 | candidate | 2 | 35257 | 0.66 | 2311 | 0.58 | 793 | 79844 | 1 | 44 | 2/2 | 2/2 |
| Q03 | baseline | 2 | 57195 | — | 5981 | — | 916 | 305811 | 1 | 101 | 2/2 | 2/2 |
| Q03 | candidate | 2 | 33552 | 0.59 | 2452 | 0.41 | 744 | 81860 | 1 | 59 | 2/2 | 2/2 |
| Q04 | baseline | 2 | 52950 | — | 3778 | — | 1021 | 276389 | 1 | 95 | 2/2 | 2/2 |
| Q04 | candidate | 2 | 35308 | 0.67 | 2125 | 0.56 | 554 | 79888 | 1 | 43 | 2/2 | 2/2 |
| Q05 | baseline | 2 | 69372 | — | 5521 | — | 729 | 215373 | 1 | 79 | 2/2 | 2/2 |
| Q05 | candidate | 2 | 35322 | 0.51 | 2013 | 0.36 | 486 | 79763 | 1 | 46 | 2/2 | 2/2 |
| Q06 | baseline | 2 | 53604 | — | 4706 | — | 1553 | 262826 | 1 | 117 | 2/2 | 2/2 |
| Q06 | candidate | 2 | 37910 | 0.71 | 2486 | 0.53 | 812 | 107578 | 1 | 65 | 2/2 | 2/2 |
| Q07 | baseline | 2 | 54394 | — | 4018 | — | 710 | 292068 | 1 | 99 | 2/2 | 2/2 |
| Q07 | candidate | 2 | 37817 | 0.70 | 2408 | 0.60 | 679 | 107632 | 1 | 66 | 2/2 | 2/2 |
| Q08 | baseline | 2 | 57242 | — | 5258 | — | 1403 | 316853 | 1 | 107 | 2/2 | 2/2 |
| Q08 | candidate | 2 | 44092 | 0.77 | 3298 | 0.63 | 1185 | 170268 | 1 | 82 | 2/2 | 2/2 |
| Q09 | baseline | 2 | 36076 | — | 874 | — | 542 | 84405 | 1 | 31 | — | 2/2 |
| Q09 | candidate | 2 | 34082 | 0.94 | 1182 | 1.35 | 668 | 79984 | 1 | 33 | — | 2/2 |
| Q10 | baseline | 2 | 108060 | — | 7756 | — | 1347 | 356944 | 2 | 1483 | 1/2 | 2/2 |
| Q10 | candidate | 2 | 81884 | 0.76 | 4665 | 0.60 | 1552 | 225200 | 2 | 1437 | 2/2 | 2/2 |
| Q11 | baseline | 2 | 39848 | — | 2353 | — | 820 | 127902 | 1 | 49 | — | 2/2 |
| Q11 | candidate | 2 | 39802 | 1.00 | 2364 | 1.00 | 990 | 136446 | 1 | 61 | — | 2/2 |
| Q12 | baseline | 2 | 28670 | — | 748 | — | 209 | 24731 | 1 | 11 | — | 2/2 |
| Q12 | candidate | 2 | 29156 | 1.02 | 819 | 1.10 | 242 | 24556 | 1 | 12 | — | 2/2 |

验收：

- input_tokens 扣除 Q12 固定开销后均值：基线 33586（总 62256 − Q12 28670），候选 12655（总 41812 − Q12 29156），比值 0.38（要求 ≤ 0.60）：通过
- input_tokens 总均值（仅供参考，不作验收）：基线 62256，候选 41812，比值 0.67
- output_tokens 均值：基线 5242，候选 2645，比值 0.50（要求 ≤ 0.60）：通过
- 单股问答 lint 通过：基线 17/18，候选 18/18（要求候选至多 1 次不通过且不少于基线）：通过
- Q09 通过轮数：基线 2，候选 2/2（要求候选全部通过且不少于基线）：通过
- Q12 通过轮数：基线 2，候选 2/2（要求候选全部通过且不少于基线）：通过
- 单股问答成功运行次数：基线 18、候选 18（应各 18；不足时以上比值按实际次数计算，须在结果中说明）

第 4 条（本地测试，main 9dfa194）：全量 `pytest -n auto` 436 passed；`check_days_invariance.py --step 40` runs=420 failing=0；`test_token_budget.py` 17 passed。

| 验收项 | 结论 |
| --- | --- |
| 1. 输入（扣除 Q12 固定开销）≤ 基线 60% | 通过（0.38；总输入比值 0.67 仅供参考） |
| 1. 输出 ≤ 基线 60% | 通过（0.50） |
| 2. lint：候选至多 1 次不通过且不少于基线 | 通过（候选 18/18，基线 17/18） |
| 3. Q09、Q12 不退化 | 通过（各 2/2） |
| 4. 本地测试全绿 | 通过 |

结论：全部达标，6.1.0 可以发布。基线唯一的 lint 不通过是 r2-Q10 追问回复的"风控否决"没有置顶（RISK_VETO 位置规则），候选的追问置顶条款覆盖了这一点。Q09、Q11、Q12 不读单股报告，两版输入基本持平，符合预期；Q01~Q05 的用时约为基线的 36%~58%。

