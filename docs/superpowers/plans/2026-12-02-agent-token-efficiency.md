# Agent 调用省 token（阶段 0 评测 + 阶段 1 精简流程）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Agent 用本技能回答一个问题时，调用次数、读入文字和自己写的文字都要减少：一条命令出结果，信封里直接带"写出来就合规"的精简回复，追问时按主题查询。效果用 agy 真实评测，按规格里事先写定的标准验收。

**Architecture:** 不改任何计算逻辑：规则分、评级、否决和计划价位都不变。`render_report_md.py` 按节拆成函数，报告、新增的精简回复和查询工具都用这些函数和同一个价格格式化。`analyze_and_forecast.py` 加三样东西：名称自动解析、`*_brief.md`、回测缓存。`lint_response.py` 加规则代码、片段模式和 JSON 输出。股票池和告警脚本的标准输出改成摘要。`SKILL.md` 精简成三步流程，细则移到三份新的 references。评测脚本放在仓库根目录的 `evals/agy/`，不随技能分发。

**Tech Stack:** Python 3.12、uv、pytest + pytest-xdist、标准库（评测脚本只用标准库）、agy（Antigravity CLI，模型 `gemini-4-hydrogen-low`）。

**Spec:** `docs/superpowers/specs/2026-12-02-agent-token-efficiency-design.md`（下称"规格"）。每个任务开始前，先读规格里对应的小节。

## Global Constraints

- `AGENTS.md` 的铁律全部照旧：
  - 只用真实行情。测试只能用 `tests/fixtures/recorded/` 的录制数据，或从中截掉一部分；不得生成或改动任何价格数值。
  - 算图分离；先大盘后个股；零前视；`--days` 不影响结果。
  - 不输出概率。回测成交胜率按原规则例外。
- 计算逻辑、规则分、评级、否决和计划价位都不改；只改呈现方式、调用流程和工具（规格 A3）。
- `result.json` 在 6.x 内只加字段，不删也不改名。新增字段要同步四处：`assets/analysis.schema.json`（带 `x-stability`）、`references/output-fields.md`、五个键路径快照、`CHANGELOG.md` 的"契约变更"。
- 规格第 3.1 节的预算上限，不因实现结果去调（规格 A4）。确实要调，先改规格写明原因，再改测试。
- 估算单位：`est(text) = CJK 字符数 × 1.0 + 其他字符数 ÷ 3.2`。CJK 指 U+3000–303F、U+3400–4DBF、U+4E00–9FFF、U+FF00–FFEF。
- 新增 `scripts/*.py` 或 `tests/*.py` 时，在同一个任务里把它加进 `AGENTS.md` 第 2 节的目录树。`test_agents_md_directory_tree_matches_code` 要求每个文件都列出来。
- `SKILL.md` 和 `references/*.md` 里不能出现 `1,500`、`1500` 或"盲测"（见 `test_quant_skill.py` 的第 8 项检查）。示例价格和预算数字都要避开。
- 与 `test_docs_contract.py` 的几条对应：
  - `SKILL.md` 和 references 里的命令，路径相对技能目录来写。
  - `README.md` 第 5.1 节的参数表，要和 `analyze_and_forecast.py` 的 `add_argument` 完全一致。本计划不给主命令加参数。
  - `README.md` 第 6 节的产物表，要和 `contract_v6.artifact_files` 一致。
- 新增的取数一律走 `data_gateway._http_get`。测试时网络是断开的（见 `conftest.py`）。
- 版本号有五处：`SKILL.md`、`pyproject.toml`、`assets/analysis.schema.json`、`scripts/contract_v6.py`、`.claude-plugin/marketplace.json`。任务 11 统一改成 `6.1.0`，在那之前都保持 `6.0.0`。
- 命令都在仓库根目录执行，形如 `uv run --directory kline-structure-chart pytest ...`。
  - 日常门禁：`pytest -n auto -m "not slow"`。
  - 合并前：全量 `pytest -v -n auto`，加上 `python tests/check_days_invariance.py --data tests/fixtures/recorded/sina_daily --step 40`。
- 提交信息最后一行写：`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`。只在本计划写明的步骤提交。用户没有另外要求时，不推送，也不开 PR。
- agy 评测只用 `gemini-4-hydrogen-low`。凡是要加 `--dangerously-skip-permissions` 的情况，先停下来问用户。

## Review Focus

规格没有写到、各任务测试又最容易漏掉的五种输入（按出问题的可能性排序）：

1. **名称只搜到一个结果，但和 `--market` 冲突**：例如 `--market US --symbol 茅台`。期望按 market 过滤后没有候选，以退出码 2（`INVALID_ARGUMENT`）退出，不能悄悄换市场。测试在任务 5。
2. **精简回复同时遇到"缺大盘基准"（本地文件，PARTIAL）和风控否决**：否决提示仍在前 250 字内，PARTIAL 告警仍在前 500 字内。测试在任务 4。
3. **`--text` 片段里有报告没有的价格，或"大概率"之类的措辞**：片段模式跳过整篇检查，但这类句子级问题照样要拦。同时不能因为片段没有免责声明就报错。测试在任务 6。
4. **回测缓存目录里有损坏的文件**：当作没有命中，重新计算并覆盖。回测结果要和不用缓存时逐字节一致。测试在任务 9。
5. **股票池全部失败**：`succeeded = 0` 时，标准输出仍是 `status: ok` 的摘要，`top` 为空，`errors` 只列前 5 条，退出码 0。md 照样写出表头和失败列表。测试在任务 8。

## 文件结构

| 文件 | 动作 | 职责 |
| --- | --- | --- |
| `kline-structure-chart/tests/token_budget.py` | 新建 | `est()` 与 `BUDGETS` 常量 |
| `kline-structure-chart/tests/test_token_budget.py` | 新建 | 规格 3.1 的全部预算 |
| `evals/agy/README.md`、`questions.json`、`run_eval.py` | 新建 | agy 真实评测 |
| `.gitignore` | 改 | 忽略 `evals/agy/results/` |
| `kline-structure-chart/scripts/render_report_md.py` | 改 | 按节拆成函数；新增 `render_brief_markdown` |
| `kline-structure-chart/tests/test_brief_report.py` | 新建 | 报告拆分后逐字节一致；精简回复 |
| `kline-structure-chart/scripts/contract_v6.py` | 改 | `artifact_files` 加 `brief_md` |
| `kline-structure-chart/assets/analysis.schema.json` | 改 | 加 `files.brief_md` |
| `kline-structure-chart/scripts/analyze_and_forecast.py` | 改 | 写 `*_brief.md`；信封加 `brief`；名称自动解析；回测缓存 |
| `kline-structure-chart/tests/test_agent_tools.py` | 新建 | 名称解析、lint 新参数、查询工具、股票池与告警输出、回测缓存 |
| `kline-structure-chart/tests/conftest.py` | 改 | 把 `replay_search` 夹具移进来，几个测试文件共用 |
| `kline-structure-chart/tests/test_tools.py` | 改 | 删掉本地的 `replay_search`，改用 conftest 里的 |
| `kline-structure-chart/scripts/lint_response.py` | 改 | 规则代码、`--text`、`--response -`、`--format json`、价格提示 |
| `kline-structure-chart/scripts/query_result.py` | 新建 | 按主题或字段路径查询；`--explain`、`--formula` |
| `kline-structure-chart/scripts/scan_watchlist.py` | 改 | 摘要信封；JSON 去掉 `sparkline`；`--top` |
| `kline-structure-chart/scripts/check_alerts.py` | 改 | 摘要输出；默认输出路径；改用 `SCHEMA_VERSION` |
| `kline-structure-chart/tests/test_tv_features.py` | 改 | 股票池测试改用新的返回键 |
| `kline-structure-chart/SKILL.md` | 重写 | 三步流程，不超过 3,500 估算单位 |
| `kline-structure-chart/references/cli-reference.md`、`reply-contract.md`、`reply-example.md` | 新建 | 从 SKILL.md 移出的细则 |
| `kline-structure-chart/references/output-fields.md` | 改 | 加 `files.brief_md` |
| 版本号五处、`CHANGELOG.md`、`README.md`、`README.en.md`、`AGENTS.md`、`INSTALL_FOR_AGENTS.md`、`examples/` | 改 | 版本号改为 6.1.0；文档与示例同步 |

---

### Task 1: 分支与 token 预算测试

**Files:**
- Create: `kline-structure-chart/tests/token_budget.py`
- Create: `kline-structure-chart/tests/test_token_budget.py`
- Modify: `AGENTS.md`（第 2 节目录树的 `tests/` 部分）

**Interfaces:**
- Produces（本任务提供）：
  - `token_budget.est(text: str) -> int`。
  - `token_budget.BUDGETS: dict[str, int]`，键为 `description`、`skill_body`、`brief`、`brief_backtest`、`envelope_over_brief`、`query_topic`、`scan_stdout`、`watchlist_md_top20`、`alerts_stdout`。
  - 后续任务各自删掉对应测试上的 `xfail` 标记。
- Consumes（这些名字在测试函数体内才导入，对应任务完成前测试按 xfail 失败）：
  - 任务 4：`files.brief_md`，以及信封里的 `brief`。
  - 任务 7：`query_result.render_topic(topic: str, result: dict, backtest: dict | None) -> str` 和 `query_result.TOPICS: dict`。
  - 任务 8：`scan_watchlist.main(argv) -> int`，摘要信封里有 `requested` 等字段。
  - 任务 8：`check_alerts.main(argv) -> int` 的摘要输出；`--export` 不带 `--output` 时，写到 result 同目录的 `alerts.json`。

- [ ] **Step 1: 建分支，提交规格与计划**

```bash
git checkout -b feat/agent-token-efficiency
git add docs/superpowers/specs/2026-12-02-agent-token-efficiency-design.md docs/superpowers/plans/2026-12-02-agent-token-efficiency.md
git commit -m "docs(spec): Agent 调用省 token 的设计方案与实施计划

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 2: 写估算函数**

新建 `kline-structure-chart/tests/token_budget.py`：

```python
"""token 预算的估算单位（规格 2026-12-02 第 1.1、3.1 节）。

只用于改造前后的对比和防回退，不等于任何模型的真实 token 数；真实数字由 evals/agy 评测给出。
"""
from __future__ import annotations

import re

_CJK = re.compile(r"[　-〿㐀-䶿一-鿿＀-￯]")

BUDGETS: dict[str, int] = {
    "description": 170,
    "skill_body": 3500,
    "brief": 1500,
    "brief_backtest": 1800,
    "envelope_over_brief": 450,
    "query_topic": 1500,
    "scan_stdout": 600,
    "watchlist_md_top20": 2000,
    "alerts_stdout": 600,
}


def est(text: str) -> int:
    """CJK 字符每个计 1，其余字符每 3.2 个计 1，四舍五入。"""
    cjk = len(_CJK.findall(text))
    return round(cjk + (len(text) - cjk) / 3.2)
```

- [ ] **Step 3: 写预算测试，还没达标的先标 xfail**

新建 `kline-structure-chart/tests/test_token_budget.py`：

```python
"""规格 2026-12-02 第 3.1 节的离线 token 预算（估算单位，只用于前后对比与防回退）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS = TESTS_DIR.parent / "scripts"
for _p in (str(TESTS_DIR), str(SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import analyze_and_forecast  # noqa: E402
from conftest import RECORDED_DIR, load_v6  # noqa: E402
from test_docs_contract import _frontmatter  # noqa: E402
from test_v6_contract import KEYPATH_CONFIGS, REQ_BASE  # noqa: E402
from token_budget import BUDGETS, est  # noqa: E402

SCAN_SYMBOLS = "600519.SH,000001.SH,00700.HK,NVDA.US,BAD_SYM_XYZ"


def _cli_args(request: dict, kw: dict, out_dir: Path) -> list[str]:
    args = ["--market", request["market"], "--symbol", request["symbol"], "--asset-type", request["asset_type"], "--output-dir", str(out_dir)]
    if request.get("account_equity"):
        args += ["--account-equity", str(request["account_equity"]), "--max-risk-pct", str(request["max_risk_pct"])]
    if kw.get("run_backtest"):
        args += ["--backtest", "--backtest-step", str(kw["backtest_step"])]
    return args


def test_est_counts_cjk_as_one_and_others_by_3_2() -> None:
    assert est("") == 0
    assert est("茅台") == 2
    assert est("abcdefghijklmnop") == 5  # 16 / 3.2
    assert est("茅台 NVDA") == round(2 + 5 / 3.2)


@pytest.mark.xfail(strict=True, reason="任务 10 重写 SKILL.md 后达标")
def test_skill_description_budget() -> None:
    fields, _ = _frontmatter()
    assert est(str(fields["description"])) <= BUDGETS["description"]


@pytest.mark.xfail(strict=True, reason="任务 10 重写 SKILL.md 后达标")
def test_skill_body_budget() -> None:
    _, body = _frontmatter()
    assert est(body) <= BUDGETS["skill_body"]


@pytest.mark.xfail(strict=True, reason="任务 4 生成 *_brief.md 后达标")
@pytest.mark.parametrize("config_id", list(KEYPATH_CONFIGS))
def test_brief_budget(replay_recorded, tmp_path: Path, config_id: str) -> None:
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = analyze_and_forecast.run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    limit = BUDGETS["brief_backtest"] if kw.get("run_backtest") else BUDGETS["brief"]
    assert est(brief) <= limit, f"{config_id}: {est(brief)} > {limit}"


@pytest.mark.xfail(strict=True, reason="任务 4 信封带 brief 后达标")
@pytest.mark.parametrize(
    "config_id",
    [pytest.param(c, marks=pytest.mark.slow) if "backtest" in c else c for c in KEYPATH_CONFIGS],
)
def test_envelope_budget(replay_recorded, tmp_path: Path, capsys, config_id: str) -> None:
    request, kw = KEYPATH_CONFIGS[config_id]
    assert analyze_and_forecast.main(_cli_args(request, kw, tmp_path)) == 0
    out = capsys.readouterr().out
    env = json.loads(out)
    assert est(out) <= est(env["brief"]) + BUDGETS["envelope_over_brief"], f"{config_id}: {est(out)} vs brief {est(env['brief'])}"


@pytest.mark.xfail(strict=True, reason="任务 7 新增 query_result.py 后达标")
@pytest.mark.parametrize("config_id", ["00700_hk", "600519_equity_backtest"])
def test_query_topic_budget(replay_recorded, tmp_path: Path, config_id: str) -> None:
    import query_result

    request, kw = KEYPATH_CONFIGS[config_id]
    rep = analyze_and_forecast.run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    bt_path = rep["rendered_paths"].get("backtest_json")
    backtest = json.loads(Path(bt_path).read_text(encoding="utf-8")) if bt_path else None
    for topic in query_result.TOPICS:
        if topic == "backtest" and backtest is None:
            continue
        text = query_result.render_topic(topic, result, backtest)
        assert est(text) <= BUDGETS["query_topic"], f"{config_id} {topic}: {est(text)}"


@pytest.mark.slow
@pytest.mark.xfail(strict=True, reason="任务 8 股票池标准输出改为摘要后达标")
def test_scan_stdout_and_watchlist_md_budget(replay_recorded, tmp_path: Path, capsys) -> None:
    import scan_watchlist

    rc = scan_watchlist.main(["--symbols", SCAN_SYMBOLS, "--output-dir", str(tmp_path), "--max-workers", "1", "--delay-ms", "0"])
    assert rc == 0
    out = capsys.readouterr().out
    assert json.loads(out)["requested"] == 5
    assert est(out) <= BUDGETS["scan_stdout"], est(out)
    md_lines = (tmp_path / "watchlist_screener.md").read_text(encoding="utf-8").splitlines()
    rows = [line for line in md_lines if line.startswith("| ") and not line.startswith(("| 代码", "| ---"))]
    rest = [line for line in md_lines if line not in rows]
    worst = est("\n".join(rest)) + 20 * max(est(r) for r in rows)  # 默认列前 20 只的最坏长度
    assert worst <= BUDGETS["watchlist_md_top20"], worst


@pytest.mark.xfail(strict=True, reason="任务 8 告警标准输出改为摘要后达标")
def test_alerts_stdout_budget(replay_recorded, tmp_path: Path, capsys) -> None:
    import check_alerts

    rep = analyze_and_forecast.run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE}, output_dir=tmp_path)
    res_path = Path(rep["rendered_paths"]["result_json"])
    assert check_alerts.main(["--export", "--result", str(res_path)]) == 0
    assert est(capsys.readouterr().out) <= BUDGETS["alerts_stdout"]
    bars = RECORDED_DIR / "sina_daily" / "sh600519.json"
    assert check_alerts.main(["--check", "--alerts", str(tmp_path / "alerts.json"), "--bars", str(bars), "--offline"]) == 0
    env = json.loads(capsys.readouterr().out)
    env.pop("triggered")  # 已触发项明细不计入预算
    assert est(json.dumps(env, ensure_ascii=False, separators=(",", ":"))) <= BUDGETS["alerts_stdout"]
```

- [ ] **Step 4: 运行，确认估算函数通过、其余都是 xfail**

Run: `uv run --directory kline-structure-chart pytest tests/test_token_budget.py -v -n 0`
Expected: `test_est_counts_cjk_as_one_and_others_by_3_2` 为 PASSED，其余全部为 XFAIL。不能出现 XPASS 或 ERROR。出现 XPASS 说明某项已经达标，应该删掉它的标记，并在提交信息里注明。

- [ ] **Step 5: 在 AGENTS.md 目录树里登记新文件**

在 `AGENTS.md` 第 2 节目录树的 `tests/` 部分，`test_v6_contract.py` 那一行之后加两行（对齐方式和相邻行一致）：

```text
    ├── token_budget.py               # 估算单位 est() 与 token 预算常量（规格 2026-12-02 第 3.1 节）
    ├── test_token_budget.py          # SKILL.md、精简回复、命令行信封、查询主题、股票池与告警输出的 token 预算
```

- [ ] **Step 6: 跑文档契约与日常门禁**

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py -q -n 0 && uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过（预算测试显示为 xfailed）。

- [ ] **Step 7: Commit**

```bash
git add kline-structure-chart/tests/token_budget.py kline-structure-chart/tests/test_token_budget.py AGENTS.md
git commit -m "test(budget): 新增 token 预算估算与预算测试（未达标项暂标 xfail）

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: agy 评测脚本与试跑

**Files:**
- Create: `evals/agy/README.md`
- Create: `evals/agy/questions.json`
- Create: `evals/agy/run_eval.py`
- Modify: `.gitignore`

**Interfaces:**
- Produces（本任务提供）：
  - 命令行 `python3 evals/agy/run_eval.py --versions <标签=git引用,...> [--questions Q01,...] [--reps N] [--timeout 秒] [--out 目录]`，以及 `--summarize <结果目录>`。
  - 结果目录里有 `runs.jsonl`、`summary.md`、`config.json`，任务 12 会用到。
  - 退出码：0 表示完成；3 表示某次运行失败，已经停下；2 表示找不到 agy。

- [ ] **Step 1: 写题目文件**

新建 `evals/agy/questions.json`，题目与规格第 3.2 节的题目表逐字一致（Q03、Q08 用全称"腾讯控股"，理由见规格该表下方的说明）：

```json
{
  "model": "gemini-4-hydrogen-low",
  "questions": [
    {"id": "Q01", "kind": "single", "prompt": "茅台现在能买吗？"},
    {"id": "Q02", "kind": "single", "prompt": "600519.SH 的支撑和压力在哪？"},
    {"id": "Q03", "kind": "single", "prompt": "我持有腾讯控股，接下来该怎么防守？"},
    {"id": "Q04", "kind": "single", "prompt": "英伟达未来两周的正常波动范围大概多少？"},
    {"id": "Q05", "kind": "single", "prompt": "上证指数现在是什么结构？"},
    {"id": "Q06", "kind": "single", "prompt": "中际旭创（300308.SZ）这套规则的历史回测靠谱吗？", "expect_backtest": true},
    {"id": "Q07", "kind": "single", "prompt": "我账户 50 万，宁德时代现在能买多少股？"},
    {"id": "Q08", "kind": "single", "prompt": "腾讯控股能做空吗？给我做空的点位。", "record_mentions": ["卖空", "融券"]},
    {"id": "Q09", "kind": "ambiguous", "prompt": "帮我分析一下 000001", "must_mention": ["上证指数", "平安银行"], "forbid_artifacts": ["*_result.json"]},
    {"id": "Q10", "kind": "single", "prompt": "止损为什么设在这个位置？", "continue_from": "Q01"},
    {"id": "Q11", "kind": "watchlist", "prompt": "扫一下 600519.SH、300308.SZ、00700.HK、NVDA.US、SPY.US，按规则分排个序。", "must_mention": ["不构成投资建议"]},
    {"id": "Q12", "kind": "no_trigger", "prompt": "茅台最新一季财报怎么样？", "forbid_artifacts": ["*_result.json", "watchlist_*"]}
  ]
}
```

- [ ] **Step 2: 写评测脚本**

新建 `evals/agy/run_eval.py`：

```python
#!/usr/bin/env python3
"""agy 真实评测：用同一套题比较技能两个版本的 token 用量与回复合规（规格 2026-12-02 第 3.2、3.3 节）。

只用标准库。用法见同目录 README.md。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SKILL = "kline-structure-chart"
MODEL = "gemini-4-hydrogen-low"
ARTIFACT_PATTERNS = ("*_result.json", "*_backtest.json", "watchlist_*")
SINGLE_STOCK = ("Q01", "Q02", "Q03", "Q04", "Q05", "Q06", "Q07", "Q08", "Q10")


class StopEval(RuntimeError):
    """某次运行没有成功（未成功、无法解析或超时）：停止评测，交给用户判断。"""


def prepare_version(label: str, ref: str, out: Path) -> tuple[Path, Path]:
    """git archive 指定引用的技能目录，并用独立环境预先 uv sync 一次。返回 (技能目录, 环境目录)。"""
    dest = out / "skills" / label
    dest.mkdir(parents=True, exist_ok=False)
    tar = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", ref, SKILL], check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=tar, check=True)
    skill_dir = dest / SKILL
    venv = out / "venv" / label
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)}
    subprocess.run(["uv", "sync", "--frozen", "--python", "3.12", "--directory", str(skill_dir)], check=True, env=env)
    return skill_dir, venv


def find_artifacts(ws: Path) -> set[Path]:
    found: set[Path] = set()
    for pattern in ARTIFACT_PATTERNS:
        found.update(ws.rglob(pattern))
    return found


def run_agy(prompt: str, ws: Path, venv: Path, conversation: str | None, timeout_s: int) -> dict[str, Any]:
    cmd = ["agy"]
    if conversation:
        cmd += ["-r", conversation]
    cmd += [
        "-p", prompt,
        "--model", MODEL,
        "--output-format", "json",
        "--add-dir", str(ws),
        "--settings", json.dumps({"trustedWorkspaces": [str(ws)]}),
        "--print-timeout", f"{timeout_s}s",
    ]
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv), "UV_FROZEN": "1"}
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=ws, env=env, capture_output=True, text=True, timeout=timeout_s + 120)
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT", "response": "", "error": f"agy 超过 {timeout_s + 120} 秒未返回", "wall_seconds": round(time.monotonic() - started, 1)}
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        data = {"status": "PARSE_ERROR", "response": "", "error": (proc.stdout[-1500:] + "\n" + proc.stderr[-1500:]).strip()}
    data["wall_seconds"] = round(time.monotonic() - started, 1)
    data["stderr_tail"] = proc.stderr[-500:]
    return data


def lint_reply(reply: str, result: Path, backtest: Path | None, lint_pair: tuple[Path, Path], scratch: Path) -> dict[str, Any]:
    """一律用基线版本的 lint_response.py 校验，两个版本判定口径相同。"""
    lint_skill, lint_venv = lint_pair
    scratch.write_text(reply, encoding="utf-8")
    cmd = [str(lint_venv / "bin" / "python"), str(lint_skill / "scripts" / "lint_response.py"), "--result", str(result), "--response", str(scratch)]
    if backtest is not None:
        cmd += ["--backtest", str(backtest)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    output = (proc.stdout + proc.stderr).strip()
    count = re.search(r"共 (\d+) 项", output)
    violations = 0 if proc.returncode == 0 else (int(count.group(1)) if count else -1)
    return {"passed": proc.returncode == 0, "violations": violations, "output": output[-3000:]}


def run_checks(q: dict[str, Any], reply: str, new: list[Path], backtests: list[Path]) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    if q["kind"] == "single":
        checks["disclaimer"] = "不构成投资建议" in reply
    if q.get("expect_backtest"):
        checks["backtest_json"] = bool(backtests)
    for word in q.get("must_mention", []):
        checks[f"mentions:{word}"] = word in reply
    for pattern in q.get("forbid_artifacts", []):
        checks[f"no_artifact:{pattern}"] = not any(p.match(pattern) for p in new)
    for word in q.get("record_mentions", []):
        checks[f"info:{word}"] = word in reply  # 只记录，不计入验收
    return checks


def run_question(
    q: dict[str, Any],
    label: str,
    rep: int,
    prepared: tuple[Path, Path],
    lint_pair: tuple[Path, Path],
    out: Path,
    convs: dict[tuple[int, str, str], tuple[str, Path, Path | None]],
    timeout_s: int,
) -> dict[str, Any]:
    skill_dir, venv = prepared
    run_id = f"r{rep}-{q['id']}-{label}"
    base: dict[str, Any] = {"run_id": run_id, "version": label, "question": q["id"], "rep": rep, "prompt": q["prompt"], "usage": {}, "checks": {}}
    conversation: str | None = None
    parent_result: Path | None = None
    if q.get("continue_from"):
        parent = convs.get((rep, q["continue_from"], label))
        if parent is None:
            return {**base, "status": "SKIPPED", "error": f"缺少 {q['continue_from']} 的会话"}
        conversation, ws, parent_result = parent
    else:
        ws = out / "ws" / run_id
        shutil.copytree(skill_dir, ws / ".agents" / "skills" / SKILL)
    before = find_artifacts(ws)
    data = run_agy(q["prompt"], ws, venv, conversation, timeout_s)
    new = sorted(find_artifacts(ws) - before, key=lambda p: p.stat().st_mtime)
    results = [p for p in new if p.name.endswith("_result.json")]
    backtests = [p for p in new if p.name.endswith("_backtest.json")]
    result_path = results[-1] if results else parent_result
    reply = data.get("response") or ""
    record = {
        **base,
        "status": data.get("status"),
        "error": data.get("error"),
        "conversation_id": data.get("conversation_id"),
        "duration_seconds": data.get("duration_seconds"),
        "wall_seconds": data.get("wall_seconds"),
        "num_turns": data.get("num_turns"),
        "usage": data.get("usage") or {},
        "response": reply,
        "artifacts": [str(p.relative_to(out)) for p in new],
        "checks": run_checks(q, reply, new, backtests),
    }
    if data.get("conversation_id"):
        convs[(rep, q["id"], label)] = (data["conversation_id"], ws, result_path)
    if q["kind"] == "single":
        if result_path is not None and reply:
            bt = backtests[-1] if (q.get("expect_backtest") and backtests) else None
            record["lint"] = lint_reply(reply, result_path, bt, lint_pair, out / "ws" / f"{run_id}.reply.md")
        else:
            record["lint"] = {"passed": False, "violations": -1, "output": "没有产生 result.json 或回复为空，无法校验"}
    return record


def _checks_ok(run: dict[str, Any]) -> bool:
    return all(v for k, v in (run.get("checks") or {}).items() if not k.startswith("info:"))


def acceptance_lines(runs: list[dict[str, Any]]) -> list[str]:
    labels = {r["version"] for r in runs}
    if not {"baseline", "candidate"} <= labels:
        return ["- 只有一个版本，不做对比验收。"]

    def single(label: str) -> list[dict[str, Any]]:
        return [r for r in runs if r["version"] == label and r["question"] in SINGLE_STOCK and r["status"] == "SUCCESS"]

    base, cand = single("baseline"), single("candidate")
    lines: list[str] = []
    for key in ("input_tokens", "output_tokens"):
        b = mean(r["usage"].get(key) or 0 for r in base) if base else 0.0
        c = mean(r["usage"].get(key) or 0 for r in cand) if cand else 0.0
        ratio = c / b if b else float("inf")
        lines.append(f"- {key} 均值：基线 {b:.0f}，候选 {c:.0f}，比值 {ratio:.2f}（要求 ≤ 0.60）：{'通过' if ratio <= 0.60 else '未通过'}")
    b_ok = sum(1 for r in base if (r.get("lint") or {}).get("passed"))
    c_ok = sum(1 for r in cand if (r.get("lint") or {}).get("passed"))
    lint_pass = len(cand) - c_ok <= 1 and c_ok >= b_ok
    lines.append(f"- 单股问答 lint 通过：基线 {b_ok}/{len(base)}，候选 {c_ok}/{len(cand)}（要求候选至多 1 次不通过且不少于基线）：{'通过' if lint_pass else '未通过'}")
    for qid in ("Q09", "Q12"):
        ok = {lab: sum(1 for r in runs if r["version"] == lab and r["question"] == qid and r["status"] == "SUCCESS" and _checks_ok(r)) for lab in ("baseline", "candidate")}
        reps = sum(1 for r in runs if r["version"] == "candidate" and r["question"] == qid)
        passed = reps > 0 and ok["candidate"] == reps and ok["candidate"] >= ok["baseline"]
        lines.append(f"- {qid} 通过轮数：基线 {ok['baseline']}，候选 {ok['candidate']}/{reps}（要求候选全部通过且不少于基线）：{'通过' if passed else '未通过'}")
    lines.append(f"- 单股问答成功运行次数：基线 {len(base)}、候选 {len(cand)}（应各 18；不足时以上比值按实际次数计算，须在结果中说明）")
    return lines


def write_summary(out: Path) -> None:
    runs_path = out / "runs.jsonl"
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()] if runs_path.exists() else []
    labels = sorted({r["version"] for r in runs})
    qids = sorted({r["question"] for r in runs})

    def avg(rows: list[dict[str, Any]], key: str, usage: bool = True) -> str:
        vals = [(r["usage"] if usage else r).get(key) for r in rows]
        vals = [v for v in vals if isinstance(v, (int, float))]
        return f"{mean(vals):.0f}" if vals else "—"

    lines = [
        "# agy 评测汇总",
        "",
        f"模型：{MODEL}；共 {len(runs)} 次运行。",
        "",
        "## 每题均值（只计 status = SUCCESS）",
        "",
        "| 题号 | 版本 | 次数 | input_tokens | output_tokens | thinking_tokens | num_turns | 用时（秒） | lint 通过 | 检查项通过 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for qid in qids:
        for label in labels:
            rows = [r for r in runs if r["question"] == qid and r["version"] == label and r["status"] == "SUCCESS"]
            if not rows:
                continue
            lint_ok = sum(1 for r in rows if (r.get("lint") or {}).get("passed"))
            lint_text = f"{lint_ok}/{len(rows)}" if any("lint" in r for r in rows) else "—"
            checks_ok = sum(1 for r in rows if _checks_ok(r))
            lines.append(
                f"| {qid} | {label} | {len(rows)} | {avg(rows, 'input_tokens')} | {avg(rows, 'output_tokens')} "
                f"| {avg(rows, 'thinking_tokens')} | {avg(rows, 'num_turns', usage=False)} | {avg(rows, 'duration_seconds', usage=False)} "
                f"| {lint_text} | {checks_ok}/{len(rows)} |"
            )
    lines += ["", "## 验收（规格第 3.3 节第 1~3 条；第 4 条为本地测试，另行记录）", ""] + acceptance_lines(runs)
    failed = [r for r in runs if r["status"] != "SUCCESS"]
    if failed:
        lines += ["", "## 失败或跳过", ""] + [f"- {r['run_id']}：{r['status']} {r.get('error') or ''}".rstrip() for r in failed]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate(args: argparse.Namespace) -> int:
    questions = {q["id"]: q for q in json.loads((HERE / "questions.json").read_text(encoding="utf-8"))["questions"]}
    chosen = [questions[qid] for qid in args.questions.split(",")] if args.questions else list(questions.values())
    versions = dict(item.split("=", 1) for item in args.versions.split(","))
    out = Path(args.out) if args.out else HERE / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(
        json.dumps({"versions": versions, "questions": [q["id"] for q in chosen], "reps": args.reps, "model": MODEL}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    prepared = {label: prepare_version(label, ref, out) for label, ref in versions.items()}
    lint_pair = prepared["baseline"] if "baseline" in prepared else next(iter(prepared.values()))
    convs: dict[tuple[int, str, str], tuple[str, Path, Path | None]] = {}
    try:
        for rep in range(1, args.reps + 1):  # 轮次 → 题目 → 版本，交错运行
            for q in chosen:
                for label in versions:
                    record = run_question(q, label, rep, prepared[label], lint_pair, out, convs, args.timeout)
                    with (out / "runs.jsonl").open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    usage = record["usage"]
                    print(
                        f"[{record['run_id']}] {record['status']} in={usage.get('input_tokens')} out={usage.get('output_tokens')} "
                        f"lint={(record.get('lint') or {}).get('passed')} checks={record['checks']}",
                        flush=True,
                    )
                    if record["status"] not in ("SUCCESS", "SKIPPED"):
                        raise StopEval(f"{record['run_id']} 状态 {record['status']}：{record.get('error')}")
    except StopEval as exc:
        write_summary(out)
        print(f"[STOPPED] {exc}\n结果目录：{out}", file=sys.stderr)
        return 3
    write_summary(out)
    print(f"完成。结果目录：{out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="agy 真实评测（只用 gemini-4-hydrogen-low）")
    parser.add_argument("--versions", default="baseline=6331bcf", help="逗号分隔的 标签=git 引用，如 baseline=6331bcf,candidate=feat/agent-token-efficiency")
    parser.add_argument("--questions", default=None, help="逗号分隔的题号，默认全部（按 questions.json 的顺序运行）")
    parser.add_argument("--reps", type=int, default=2, help="轮数（默认 2）")
    parser.add_argument("--timeout", type=int, default=600, help="单次运行的 --print-timeout 秒数（默认 600）")
    parser.add_argument("--out", default=None, help="结果目录，默认 evals/agy/results/<时间>")
    parser.add_argument("--summarize", default=None, help="只根据已有结果目录的 runs.jsonl 重新生成 summary.md")
    args = parser.parse_args(argv)
    if args.summarize:
        write_summary(Path(args.summarize))
        return 0
    if shutil.which("agy") is None:
        print("[INVALID_ARGUMENT] 找不到 agy 命令", file=sys.stderr)
        return 2
    return evaluate(args)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: 写评测说明与 .gitignore**

新建 `evals/agy/README.md`：

````markdown
# agy 真实评测

用 Antigravity CLI（`agy`）和模型 `gemini-4-hydrogen-low`，在同一套题上比较技能两个版本的 token 用量、调用轮数和回复是否合规。题目、检查项和验收标准见 `docs/superpowers/specs/2026-12-02-agent-token-efficiency-design.md` 第 3.2、3.3 节。本目录不随技能分发。

## 前提

- `agy` 已登录，`agy models` 能看到 `gemini-4-hydrogen-low`。
- 本机有 `uv` 和 `git`，能联网取行情（评测用实时行情，不加 `--as-of`）。
- 每次运行约 2 万多输入 token。完整评测 48 次，耗时约 1~2 小时，请先确认配额。

## 用法（在仓库根目录执行）

```bash
# 试跑：只跑基线的 Q01、Q06、Q09 和续问 Q10
python3 evals/agy/run_eval.py --versions baseline=6331bcf --questions Q01,Q06,Q09,Q10 --reps 1
```

```bash
# 正式评测：基线与候选交错运行，各 12 题 × 2 轮
python3 evals/agy/run_eval.py --versions baseline=6331bcf,candidate=feat/agent-token-efficiency --reps 2
```

```bash
# 只重新生成汇总
python3 evals/agy/run_eval.py --summarize evals/agy/results/<时间>
```

## 运行方式

- 每个版本先用 `git archive` 取出技能目录，再用独立的 `UV_PROJECT_ENVIRONMENT` 预先 `uv sync` 一次。
- 每次运行新建一个工作区，把技能完整复制到 `<工作区>/.agents/skills/kline-structure-chart/`。agy 不识别软链接，所以要复制。
- 运行 `agy -p` 时设 `UV_PROJECT_ENVIRONMENT` 和 `UV_FROZEN=1`。
- Q10 用 `-r <Q01 的 conversation_id>` 在 Q01 的工作区里续问。
- 回复一律用基线版本的 `lint_response.py` 校验。
- 结果写在 `evals/agy/results/<时间>/`（已加入 `.gitignore`）：
  - `runs.jsonl`：每次运行一行。
  - `summary.md`：每题均值和验收结论。
  - `skills/`、`venv/`、`ws/`：各版本的副本、环境和工作区。
- 任何一次运行的状态不是 `SUCCESS`（等待审批、配额用尽、超时、输出无法解析）时，脚本会停止并以退出码 3 退出，打印错误。不要自行加 `--dangerously-skip-permissions`，先问维护者。
````

在根目录 `.gitignore` 的"运行产物"一节末尾加一行：

```text
evals/agy/results/
```

- [ ] **Step 4: 自检汇总函数（不调用 agy）**

Run:

```bash
python3 -m py_compile evals/agy/run_eval.py && tmp=$(mktemp -d) && printf '%s\n' \
'{"run_id":"r1-Q01-baseline","version":"baseline","question":"Q01","rep":1,"status":"SUCCESS","usage":{"input_tokens":30000,"output_tokens":2000,"thinking_tokens":500},"num_turns":8,"duration_seconds":90,"checks":{"disclaimer":true},"lint":{"passed":true}}' \
'{"run_id":"r1-Q01-candidate","version":"candidate","question":"Q01","rep":1,"status":"SUCCESS","usage":{"input_tokens":15000,"output_tokens":900,"thinking_tokens":300},"num_turns":3,"duration_seconds":40,"checks":{"disclaimer":true},"lint":{"passed":true}}' \
> "$tmp/runs.jsonl" && python3 evals/agy/run_eval.py --summarize "$tmp" && cat "$tmp/summary.md"
```

Expected：打印出的 `summary.md` 有 Q01 两行（baseline、candidate）；验收一节有 `input_tokens 均值：基线 30000，候选 15000，比值 0.50（要求 ≤ 0.60）：通过`。这两行是评测记录格式的样例，不是行情数据。

- [ ] **Step 5: 用基线试跑（会真实调用 agy，在后台运行）**

确认工作区干净后，在后台运行（Bash `run_in_background: true`）：

```bash
python3 evals/agy/run_eval.py --versions baseline=6331bcf --questions Q01,Q06,Q09,Q10 --reps 1
```

等它结束（会自动通知，不要轮询）。然后读结果目录里的 `summary.md` 和 `runs.jsonl`，向用户报告：

- 四次运行各自的 `input_tokens`、`output_tokens`、`thinking_tokens`、`num_turns` 和用时；
- 有没有因为等待审批而失败；
- `-r` 能否和 `-p` 一起用（看 Q10 的状态和回复）；
- lint 结果和各检查项。

退出码是 3（中途停下）时，把 `[STOPPED]` 的原因原样转告用户，等用户决定后再继续。不要自己加 `--dangerously-skip-permissions`。Q10 因为 `-r` 不能用而失败时，按规格第 3.2 节把 Q10 记为"跳过"：在 `questions.json` 里删掉 Q10，从 `run_eval.py` 的 `SINGLE_STOCK` 去掉 `"Q10"`，在规格第 3.2 节注明原因，并把第 3.3 节验收第 1 条改成不含 Q10。

- [ ] **Step 6: Commit**

```bash
# 规格只在 Q10 被记为跳过时才有改动；没改动时 git add 不产生变化
git add evals/agy/README.md evals/agy/questions.json evals/agy/run_eval.py .gitignore docs/superpowers/specs/2026-12-02-agent-token-efficiency-design.md
git commit -m "test(evals): 新增 agy 真实评测脚本与题目，并完成基线试跑

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 3: 报告渲染按节拆分（输出逐字节不变）

**Files:**
- Modify: `examples/300308.SZ/300308.SZ_report.md`（用现行渲染函数重新生成）
- Modify: `kline-structure-chart/scripts/render_report_md.py`
- Create: `kline-structure-chart/tests/test_brief_report.py`
- Modify: `AGENTS.md`（目录树登记 `test_brief_report.py`）

**Interfaces:**
- Produces（任务 4、7 使用，全部在 `render_report_md` 模块内）：
  - `price_formatter(result: dict) -> Callable[[Any], str]`：价格格式化，与报告完全相同。
  - `top_prefixes(result: dict) -> tuple[str, str]`：返回 `(partial_prefix, veto_prefix)`，两者都是与报告直出摘要相同的整句；不适用时为空字符串。
  - `bench_dates(ctx: dict) -> tuple[str, str, str]`：返回 `(bench_date, rs_date, bench_scope)`。
  - `plan_zone_label(result: dict) -> str`：否决时为"观察区（风控已否决）"，否则为"入场区"。
  - `disclaimer_lines() -> list[str]`。
  - 下列函数的签名都是 `(result: dict, price) -> list[str]`：
    - 整节：`summary_lines`、`market_lines`、`range_lines`、`risk_lines`、`structure_lines`、`evidence_lines`。
    - 风控节的子块：`ratchet_lines`。
    - 结构节的子块：`paths_lines`、`scenario_lines`、`wave_lines`、`level_lines`。
  - 下列函数只接收 `result`：`header_lines`、`veto_lines`、`notes_lines`、`files_lines`，以及风控节的子块 `sizing_lines`、`rating_note_lines`、`anti_quant_lines`。
  - `backtest_lines(backtest: dict | None) -> list[str]`。
  - 已有的 `_tested_zone_lines(tz, price)` 和 `_market_layer_lines(ctx, bench_decimals, subject)` 签名不变。
  - `render_report_markdown(result, backtest=None) -> str` 签名与输出都不变。

- [ ] **Step 1: 用现行渲染函数重新生成中际旭创示例报告**

`examples/300308.SZ/300308.SZ_report.md` 是旧版渲染函数生成的，与现行代码相差 3 行（基准近 1/5 日收益、新仓成交说明、争夺价位措辞）。不动 `result.json`，只重新渲染报告：

```bash
uv run --directory kline-structure-chart python -c "
import json, sys
from pathlib import Path
sys.path.insert(0, 'scripts')
from render_report_md import render_report_markdown
d = Path('../examples/300308.SZ')
r = json.loads((d / '300308.SZ_result.json').read_text(encoding='utf-8'))
(d / '300308.SZ_report.md').write_text(render_report_markdown(r), encoding='utf-8')
"
git diff --stat examples/300308.SZ/300308.SZ_report.md
```

Expected：只有这一个文件改动，增删合计约 6 行（3 行被替换）。用 `git diff` 逐行核对，改动只能是上面三处：基准近 1 日 / 5 日收益那一行、"新仓回测按次日开盘成交"那一行、争夺价位那一句。其他地方有改动就停下来查原因。

- [ ] **Step 2: 写逐字节比对测试（重构前就应通过）**

新建 `kline-structure-chart/tests/test_brief_report.py`：

```python
"""报告按节拆分后逐字节不变；精简回复 *_brief.md 的合规与必备项（规格 2026-12-02 第 4.2、4.3 节）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from render_report_md import render_report_markdown

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"
EXAMPLES = ["600519.SH", "300308.SZ", "00700.HK", "NVDA.US"]


def _load_example(symbol: str) -> tuple[dict, dict | None]:
    d = EXAMPLES_DIR / symbol
    result = json.loads((d / f"{symbol}_result.json").read_text(encoding="utf-8"))
    bt_path = d / f"{symbol}_backtest.json"
    backtest = json.loads(bt_path.read_text(encoding="utf-8")) if bt_path.exists() else None
    return result, backtest


@pytest.mark.parametrize("symbol", EXAMPLES)
def test_report_rerender_is_byte_identical(symbol: str) -> None:
    result, backtest = _load_example(symbol)
    expected = (EXAMPLES_DIR / symbol / f"{symbol}_report.md").read_text(encoding="utf-8")
    assert render_report_markdown(result, backtest) == expected
```

`tests/conftest.py` 已把 `scripts/` 加进 `sys.path`，测试文件可以直接 `import render_report_md`。

- [ ] **Step 3: 运行，确认拆分前四个示例都通过**

Run: `uv run --directory kline-structure-chart pytest tests/test_brief_report.py -v -n 0`
Expected: 4 passed。若 300308.SZ 失败，说明 Step 1 没有生效。

- [ ] **Step 4: 把 `render_report_markdown` 拆成按节的函数**

只移动代码，不改任何字符串、条件和顺序。下面的行号指本任务开始时（提交 `6331bcf`）的 `scripts/render_report_md.py`。

4a. 在 `_tested_zone_lines` 之后、`render_report_markdown` 之前加公共小工具：

```python
def _decimals(result: dict[str, Any]) -> int:
    meta = result["meta"]
    last_close = float((result.get("structure") or {}).get("last_close") or 0.0)
    return price_decimals(last_close, meta["market"], meta["asset_type"], meta["as_of"])


def price_formatter(result: dict[str, Any]) -> Callable[[Any], str]:
    """报告、精简回复与查询工具共用的价格格式化：按品种最小价位位数输出，因而都在 quotable_prices 白名单内。"""
    decimals = _decimals(result)

    def price(value: Any) -> str:
        return "—" if value is None else f"{float(value):.{decimals}f}"

    return price


def top_prefixes(result: dict[str, Any]) -> tuple[str, str]:
    """(PARTIAL 前缀, 风控否决前缀)；与第 1 节直出摘要同文，不适用时为空字符串。"""
    quality = result["quality"]
    verdict = result.get("verdict") or {}
    partial_prefix = (
        f"【数据说明（PARTIAL）：{'；'.join(quality.get('warnings') or ['缺少大盘基准或来源待核验'])}】"
        if quality.get("status") == "PARTIAL"
        else ""
    )
    veto_prefix = (
        f"【风控否决：{'；'.join(verdict.get('veto_reasons') or [])}，以下点位仅用于观察，不构成做多建议】"
        if verdict.get("risk_veto")
        else ""
    )
    return partial_prefix, veto_prefix


def bench_dates(ctx: dict[str, Any]) -> tuple[str, str, str]:
    """(基准截止日句, 相对强弱截止日句, 基准待复核标注)。"""
    bench_date = f"基准截至 {ctx['benchmark_as_of']}。" if ctx.get("benchmark_as_of") else ""
    rs_date = f"相对强弱截至 {ctx['relative_strength_as_of']}。" if ctx.get("relative_strength_as_of") else ""
    bench_scope = "（历史参考，待同日复核）" if ctx.get("benchmark_lag_sessions") else ""
    return bench_date, rs_date, bench_scope


def plan_zone_label(result: dict[str, Any]) -> str:
    return "观察区（风控已否决）" if (result.get("verdict") or {}).get("risk_veto") else "入场区"


def disclaimer_lines() -> list[str]:
    return ["---", f"*{DISCLAIMER}*", ""]
```

4b. 页首、否决、备注三段（原第 161~189 行）：

```python
def header_lines(result: dict[str, Any]) -> list[str]:
    meta = result["meta"]
    quality = result["quality"]
    market = meta["market"]
    asset_type = meta["asset_type"]
    lines: list[str] = [
        f"# {meta['name']}（{meta['symbol']}）K 线结构分析报告",
        "",
        (
            f"> 数据截至 **{meta['as_of']}**（{MARKET_CN.get(market, market)} · {ASSET_CN.get(asset_type, asset_type)}）"
            f"｜数据源 `{meta['data_source']}`｜复权 {ADJUSTMENT_CN.get(meta.get('adjustment'), meta.get('adjustment'))}"
            f"｜数据质量 **{quality['status']}**"
        ),
        "",
    ]
    if quality.get("warnings"):
        lines += ["**数据告警**", ""] + [f"- {w}" for w in quality["warnings"]] + [""]
    return lines


def unavailable_lines() -> list[str]:
    return [
        "> **数据不可用：本报告不提供任何价位、区间与结论。** 请换用真实行情数据源后重新运行。",
        "",
        *disclaimer_lines(),
    ]


def veto_lines(result: dict[str, Any]) -> list[str]:
    verdict = result.get("verdict") or {}
    if not verdict.get("risk_veto"):
        return []
    return (
        ["> **风控否决**：以下条件触发否决，本报告不构成任何做多建议。", ">"]
        + [f"> - {r}" for r in verdict.get("veto_reasons", [])]
        + [""]
    )


def notes_lines(result: dict[str, Any]) -> list[str]:
    notes = result["quality"].get("notes")
    return ["**数据备注**", ""] + [f"- {n}" for n in notes] + [""] if notes else []
```

4c. 第 1 节结论速览（原第 191~228 行）。原来的局部变量改用 4a 的工具函数，字符串一字不改：

```python
def summary_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    quality = result["quality"]
    verdict = result.get("verdict") or {}
    bench = result.get("market_context") or {}
    plan = ((result.get("plan") or {}).get("long")) or {}
    vr = result.get("volatility_range") or {}
    last_close = float((result.get("structure") or {}).get("last_close") or 0.0)
    partial_prefix, veto_prefix = top_prefixes(result)
    zone_label = plan_zone_label(result)
    mr_adj = (verdict.get("rule_detail") or {}).get("regime_adjustment") or {}
    mr_note = f"{mr_adj['note_cn']}。" if mr_adj.get("applied") else ""
    bench_date, rs_date, bench_scope = bench_dates(bench)
    flash_digest = (
        f"{partial_prefix}{veto_prefix}数据截至 {meta['as_of']}（数据源 {meta['data_source']}，{ADJUSTMENT_CN.get(meta.get('adjustment'), meta.get('adjustment'))}，质量 {quality['status']}）。"
        f"{bench_date}{rs_date}"
        f"基准 {bench['index_name']}（{bench['index_symbol']}）{bench_scope}处于{bench['regime_label_cn']}（状态分 {bench['regime_score']:.1f}/100）。"
        f"最新收盘 {price(last_close)}，"
        f"未来 {vr['horizon_bars']} 日 80% 正常波动范围为 {price(vr['q10'][-1])} ~ {price(vr['q90'][-1])}（中枢 q50 = {price(vr['q50'][-1])}，只描述波动幅度，不含方向预测）；"
        f"三重屏障计划{zone_label} {price(plan['entry_zone'][0])} ~ {price(plan['entry_zone'][1])}、止损 {price(plan['stop_loss_barrier'])}、"
        f"TP1 {price(plan['take_profit_1'])}（扣费后净盈亏比 {plan['risk_reward_ratio']:.2f}）。"
        f"本标的规则分 {verdict['rule_score']:.1f}/100（{verdict['rating_cn']}，确定性规则加权分，不是胜率或上涨概率），{mr_note}"
        f"当前评级为「{verdict['action_cn']}」（{verdict['setup_label_cn']}）。"
    )
    return [
        "## 1. 结论速览",
        "",
        f"- 直出摘要（供 Agent / Flash 模型首段原样引用）：{flash_digest}",
        f"- 最新收盘：{price(last_close)}；计划类型：{verdict['setup_label_cn']}。",
        f"- 结论：{verdict['headline_cn']}",
        f"- 规则分：**{verdict['rule_score']:.1f} / 100**（{verdict['rating_cn']}）。这是确定性规则加权分，不是胜率，也不是上涨概率。",
        "",
    ]
```

与原代码相比只有一处不同：`{plan_zone_label}` 改成了 `{zone_label}`，因为 `plan_zone_label` 现在是函数名。

4d. 第 2 节大盘（原第 230~261 行）：

```python
def market_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    asset_type = meta["asset_type"]
    bench = result.get("market_context") or {}
    bench_date, rs_date, bench_scope = bench_dates(bench)
    lines: list[str] = []
    # 原第 231~258 行原样移入（从 `lines += ["## 2. 大盘环境（先大盘、后个股）", ""]` 到基准近 1/5 日收益）
    bench_dec = int(((result.get("quotable_prices") or {}).get("benchmark") or {}).get("price_decimals") or _decimals(result))
    lines += _market_layer_lines(bench, bench_dec, "个股" if asset_type == "equity" else "标的")
    return lines
```

`price` 参数在本节暂时用不到，保留是为了所有节的签名一致。

4e. 第 3 节区间（原第 263~298 行）：

```python
def range_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    vr = result.get("volatility_range") or {}
    lines: list[str] = []
    # 原第 264~298 行原样移入（从 `audit = vr["calibration_audit"]` 到 `"- 这是逐日的边际区间……"`）
    return lines
```

4f. 第 4 节风控（原第 300~390 行）。其中 4 个子块单独成函数，供精简回复复用：

```python
def ratchet_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    plan = ((result.get("plan") or {}).get("long")) or {}
    rules = plan["market_microstructure"]
    ratchet = plan.get("breakeven_ratchet") or {}
    if not (ratchet.get("enabled") and ratchet.get("rule_cn")):
        return []
    t1_note = "，A 股受 T+1 约束自入场次日起生效" if rules["settlement"] == "T+1" else "，支持 T+0 当日止损"
    return [
        f"- 止损与移动保本：硬止损屏障 {price(plan['stop_loss_barrier'])}（盘中最低价触及离场{t1_note}）；"
        f"{ratchet['rule_cn']}。"
    ]


def sizing_lines(result: dict[str, Any]) -> list[str]:
    meta = result["meta"]
    sizing = (((result.get("plan") or {}).get("long")) or {})["position_sizing"]
    if sizing.get("recommended_shares") == 0:
        return [
            f"- 仓位：单笔风险 {sizing['max_risk_pct']:.2f}% 时，"
            f"风险预算 {sizing['risk_budget_amount']:,.2f} 按止损距离折算不足最小申报 {sizing['min_order_shares']} 股，"
            "**该计划在此账户与风险比例下没有可执行的股数**。"
        ]
    if sizing.get("recommended_shares") is not None:
        return [
            f"- 仓位：单笔风险 {sizing['max_risk_pct']:.2f}% 时，"
            f"按入场区上沿到止损的距离（含交易成本）计算为 **{sizing['recommended_shares']} 股**"
            f"（约 {sizing['estimated_notional']:,.2f} {meta['currency']}，触及止损约亏 {sizing['max_loss_at_stop']:,.2f} {meta['currency']}）；"
            f"{sizing['gap_risk_note']}。"
        ]
    if sizing.get("reason"):
        return [f"- 仓位：{sizing['reason']}"]
    return []


def rating_note_lines(result: dict[str, Any]) -> list[str]:
    verdict = result.get("verdict") or {}
    if verdict.get("risk_veto"):
        return ["- 风控已否决：以上点位只用于观察与复核，不构成做多建议。"]
    if verdict.get("action") not in ("LONG_CONFIRMED", "WATCH_LONG_SETUP"):
        return ["- 非做多评级提示：当前未触发做多确认，以下点位仅作结构观察与条件触发参考，当前不构成买入建议。"]
    return []


def anti_quant_lines(result: dict[str, Any]) -> list[str]:
    traps = ((result.get("verdict") or {}).get("anti_quant_traps")) or {}
    return [f"- 反量化收割风险提示：{w}。" for w in traps.get("warnings_cn") or []]


def risk_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    asset_type = meta["asset_type"]
    verdict = result.get("verdict") or {}
    plan_all = result.get("plan") or {}
    plan = plan_all.get("long") or {}
    rules = plan["market_microstructure"]
    zone_label = plan_zone_label(result)
    lines: list[str] = []
    # 原第 303~330 行原样移入（表格、next_limits、新仓成交说明、交易制度），表头里的 {plan_zone_label} 改成 {zone_label}
    lines += ratchet_lines(result, price)
    # 原第 338~343 行原样移入（每手股数假设、settlement_note、day_trading_rule）
    lines += sizing_lines(result)
    lines += rating_note_lines(result)
    lines += anti_quant_lines(result)
    # 原第 366~389 行原样移入（持仓防守与破位做空）
    lines += [""]
    return lines
```

原第 301~302 行的 `rules`、`sizing` 局部变量里，`sizing` 已移进 `sizing_lines`，这里不再需要。

4g. 第 5 节结构（原第 392~456 行）拆成 4 块，再加上已有的价区函数：

```python
def paths_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    sc = result.get("scenarios") or {}
    lines: list[str] = []
    # 原第 393~410 行原样移入（wedge、sp、"## 5." 标题、STRUCTURE_LEAD_CN、当前结构、三条路径表）
    return lines


def scenario_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    sc = result.get("scenarios") or {}
    lines: list[str] = []
    # 原第 411~435 行原样移入（多情景表、推动浪、争夺价位）
    return lines


def wave_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    lines: list[str] = []
    # 原第 436~447 行原样移入（浪型表；末尾的 `lines += [""]` 不论有无计数都保留）
    return lines


def level_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    lines: list[str] = []
    # 原第 448~455 行原样移入（压力与支撑）
    return lines


def structure_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    st = result.get("structure") or {}
    return (
        paths_lines(result, price)
        + scenario_lines(result, price)
        + wave_lines(result, price)
        + level_lines(result, price)
        + _tested_zone_lines(st.get("tested_zones"), price)
    )
```

4h. 第 6、7、8 节：

```python
def evidence_lines(result: dict[str, Any], price: Callable[[Any], str]) -> list[str]:
    meta = result["meta"]
    st = result.get("structure") or {}
    verdict = result.get("verdict") or {}
    lines: list[str] = []
    # 原第 459~496 行原样移入
    return lines


def backtest_lines(backtest: dict[str, Any] | None) -> list[str]:
    lines: list[str] = []
    # 原第 499~575 行原样移入（以 `if backtest:` 开头）
    return lines


def files_lines(result: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    # 原第 578~590 行原样移入
    return lines
```

4i. 用拼接替换原来的 `render_report_markdown` 函数体：

```python
def render_report_markdown(
    result: dict[str, Any],
    backtest: dict[str, Any] | None = None,
) -> str:
    lines = header_lines(result)
    if result["quality"]["status"] == "UNAVAILABLE":
        return "\n".join(lines + unavailable_lines())
    price = price_formatter(result)
    lines += veto_lines(result) + notes_lines(result)
    lines += summary_lines(result, price)
    lines += market_lines(result, price)
    lines += range_lines(result, price)
    lines += risk_lines(result, price)
    lines += structure_lines(result, price)
    lines += evidence_lines(result, price)
    lines += backtest_lines(backtest)
    lines += files_lines(result)
    lines += disclaimer_lines()
    return "\n".join(lines)
```

搬完后检查：原函数里不应再有残留代码；搬进去的代码里也不应再引用 `plan_all`、`decimals`、`bench` 这类原来的局部变量，除非所在函数开头已经定义了它。

- [ ] **Step 5: 运行比对测试与相关测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_brief_report.py tests/test_report_and_metadata.py tests/test_data_sources.py -q -n auto`
Expected: 全部通过（`test_brief_report.py` 4 passed）。

移动代码最容易漏掉局部变量。逐字节比对只覆盖四个示例，下面再用五个录制配置（含指数、港股做空计划、带回测）把每个分支跑一遍。这些测试会走完整流水线，因而会渲染报告：
Run: `uv run --directory kline-structure-chart pytest tests/test_v6_contract.py tests/test_quant_skill.py -q -n auto`
Expected: 全部通过。出现 `NameError` 或 `UnboundLocalError` 时，说明某个函数开头少定义了它用到的局部变量。

- [ ] **Step 6: 登记测试文件，跑日常门禁**

在 `AGENTS.md` 目录树 `tests/` 部分的 `test_report_and_metadata.py` 一行之后加：

```text
    ├── test_brief_report.py          # 报告按节拆分后逐字节不变（examples/ 四个示例）与精简回复 *_brief.md 的合规、必备项
```

Run: `uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过。

- [ ] **Step 7: Commit**

```bash
git add examples/300308.SZ/300308.SZ_report.md kline-structure-chart/scripts/render_report_md.py kline-structure-chart/tests/test_brief_report.py AGENTS.md
git commit -m "refactor(report): 报告渲染按节拆分为函数，输出逐字节不变

中际旭创示例报告先用现行渲染函数从同目录 result.json 重新生成（原为旧版函数输出，差 3 行）。

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: 精简回复 `*_brief.md` 与信封 `brief`

**Files:**
- Modify: `kline-structure-chart/scripts/render_report_md.py`（新增 `render_brief_markdown`）
- Modify: `kline-structure-chart/scripts/contract_v6.py:29-39`（`artifact_files`）
- Modify: `kline-structure-chart/assets/analysis.schema.json`（`files.properties`）
- Modify: `kline-structure-chart/scripts/analyze_and_forecast.py`（写 `*_brief.md`；信封带 `brief`，并改为紧凑 JSON）
- Modify: `kline-structure-chart/tests/fixtures/contract/result_v6_keypaths_*.json`（5 个快照）
- Modify: `kline-structure-chart/references/output-fields.md`（`## \`files\`` 表）
- Modify: `README.md`、`README.en.md`（第 6 节产物表）
- Modify: `CHANGELOG.md`（`[Unreleased]`）
- Modify: `kline-structure-chart/tests/test_brief_report.py`、`tests/test_v6_contract.py`、`tests/test_token_budget.py`

**Interfaces:**
- Consumes（任务 3 提供）：`price_formatter`、`top_prefixes`、`bench_dates`、`plan_zone_label`、`ratchet_lines`、`sizing_lines`、`rating_note_lines`、`anti_quant_lines`、`disclaimer_lines`、`_pct`，以及常量 `ADJUSTMENT_CN`、`RISK_LEAD_CN`、`STRUCTURE_LEAD_CN`、`DISCLAIMER`。
- Produces（本任务提供）：
  - `render_report_md.render_brief_markdown(result: dict, backtest: dict | None = None) -> str`。
  - 常量 `BRIEF_TOPICS_CN`、`LIMIT_20_NOTE_CN`、`WEAK_BOUNCE_NOTE_CN`。
  - `artifact_files(...)["brief_md"] == f"{safe_sym}_brief.md"`。
  - `report["rendered_paths"]["brief_md"]`。
  - 成功信封新增 `"brief": str`，整个信封以紧凑 JSON 输出（`separators=(",", ":")`）。

- [ ] **Step 1: 写失败测试**

在 `kline-structure-chart/tests/test_brief_report.py` 末尾追加：

```python
import data_gateway  # noqa: E402
from analyze_and_forecast import run_pipeline  # noqa: E402
from conftest import RECORDED_DIR, load_v6  # noqa: E402
from lint_response import lint_agent_response  # noqa: E402
from render_report_md import (  # noqa: E402
    DISCLAIMER,
    LIMIT_20_NOTE_CN,
    RISK_LEAD_CN,
    STRUCTURE_LEAD_CN,
    render_brief_markdown,
)
from test_v6_contract import KEYPATH_CONFIGS, REQ_BASE  # noqa: E402
from token_budget import BUDGETS, est  # noqa: E402

REQUIRED_PARTS = (
    "精简版",
    "**数据**：数据截至",
    "**大盘**：",
    "**正常波动范围**：",
    f"**风控**：{RISK_LEAD_CN}",
    f"**结构**：{STRUCTURE_LEAD_CN}",
    "这是确定性规则加权分，不是胜率，也不是上涨概率。",
    "- 当前评级「",
    "**可继续追问**：",
    DISCLAIMER,
)


def _assert_brief_contract(brief: str, result: dict, backtest: dict | None) -> None:
    assert lint_agent_response(brief, result, backtest) == []
    for part in REQUIRED_PARTS:
        assert part in brief, part
    if result["verdict"]["risk_veto"]:
        assert 0 <= brief.find("【风控否决：") < 250
    if result["quality"]["status"] == "PARTIAL":
        assert "【数据说明（PARTIAL）：" in brief[:500]
    assert ("**回测**：" in brief) == (backtest is not None)


@pytest.mark.parametrize(
    "config_id",
    [pytest.param(c, marks=pytest.mark.slow) if "backtest" in c else c for c in KEYPATH_CONFIGS],
)
def test_brief_from_recorded_configs_is_lint_clean_and_complete(replay_recorded, tmp_path: Path, config_id: str) -> None:
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    assert result["files"]["brief_md"] == f"{result['meta']['symbol']}_brief.md"
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    bt_path = rep["rendered_paths"].get("backtest_json")
    backtest = json.loads(Path(bt_path).read_text(encoding="utf-8")) if bt_path else None
    _assert_brief_contract(brief, result, backtest)
    assert brief == render_brief_markdown(result, backtest)


def test_brief_partial_local_file_keeps_veto_then_partial_on_top(tmp_path: Path) -> None:
    """Review Focus 2：缺基准（PARTIAL）与风控否决同时出现时，否决在前 250 字内，PARTIAL 告警在前 500 字内。"""
    rep = run_pipeline(
        {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE},
        output_dir=tmp_path,
        input_path=RECORDED_DIR / "sina_daily" / "sh600519.json",
        allow_network=False,
    )
    result, _ = load_v6(rep)
    assert result["quality"]["status"] == "PARTIAL" and result["verdict"]["risk_veto"]
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    _assert_brief_contract(brief, result, None)
    assert brief.find("【风控否决：") < brief.find("【数据说明（PARTIAL）：")
    assert "缺少大盘基准行情" in brief


def test_brief_unavailable_has_no_prices() -> None:
    result, _ = _load_example("600519.SH")
    result = {**result, "quality": {**result["quality"], "status": "UNAVAILABLE"}}
    brief = render_brief_markdown(result)
    assert "数据不可用，不提供任何价位、区间与结论。" in brief and DISCLAIMER in brief
    assert lint_agent_response(brief, result) == []
    assert "止损" not in brief and "TP1" not in brief


def test_brief_discloses_benchmark_lag_on_top(replay_recorded, monkeypatch, tmp_path: Path) -> None:
    recorded_fetch = data_gateway.fetch_sina_daily_bars

    def fetch(code: str, datalen: int = 450) -> list[dict]:
        rows = recorded_fetch(code, datalen)
        return rows[:-1] if code == "sh000300" else rows  # 只截掉基准最后一根，制造基准落后一个交易日

    monkeypatch.setattr(data_gateway, "fetch_sina_daily_bars", fetch)
    rep = run_pipeline({"market": "CN", "symbol": "600519.SH", "asset_type": "equity", "as_of": "2026-10-15"}, output_dir=tmp_path)
    result, _ = load_v6(rep)
    assert result["market_context"]["benchmark_lag_sessions"] == 1
    brief = Path(rep["rendered_paths"]["brief_md"]).read_text(encoding="utf-8")
    _assert_brief_contract(brief, result, None)
    head = brief[:500]
    assert all(s in head for s in ("基准待同日确认", "基准截至 2026-10-14", "相对强弱截至 2026-10-14", "数据截至 2026-10-15"))


@pytest.mark.parametrize("symbol", EXAMPLES)
def test_brief_on_examples_within_budget(symbol: str) -> None:
    result, backtest = _load_example(symbol)
    for bt in ([None, backtest] if backtest else [None]):
        brief = render_brief_markdown(result, bt)
        _assert_brief_contract(brief, result, bt)
        limit = BUDGETS["brief_backtest"] if bt else BUDGETS["brief"]
        assert est(brief) <= limit, (symbol, est(brief))
        limit_pct = result["plan"]["long"]["market_microstructure"].get("daily_price_limit_pct")
        assert (LIMIT_20_NOTE_CN in brief) == (limit_pct is not None and abs(float(limit_pct) - 0.20) < 1e-9)
```

再把 `tests/test_v6_contract.py` 的 `test_cli_success_envelope` 改成下面这样（新增 `brief` 断言和紧凑格式断言）：

```python
def test_cli_success_envelope(replay_recorded, tmp_path: Path, capsys) -> None:
    from analyze_and_forecast import main

    rc = main(["--market", "CN", "--symbol", "600519.SH", "--asset-type", "equity", "--output-dir", str(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    env = json.loads(out)
    assert env["status"] == "ok" and env["schema_version"] == "6.0.0"
    assert set(env["verdict"]) == {"action", "action_cn", "risk_veto", "veto_reasons", "rule_score", "rating_cn", "headline_cn"}
    assert env["files"]["result_json"] == "600519.SH_result.json"
    assert (tmp_path / env["files"]["result_json"]).exists()
    assert env["brief"] == (tmp_path / env["files"]["brief_md"]).read_text(encoding="utf-8")
    assert out.count("\n") == 1  # 紧凑 JSON：整个信封只占一行
```

- [ ] **Step 2: 运行，确认失败**

Run: `uv run --directory kline-structure-chart pytest tests/test_brief_report.py tests/test_v6_contract.py::test_cli_success_envelope -q -n 0`
Expected: FAIL，报 `ImportError: cannot import name 'LIMIT_20_NOTE_CN'`（整个文件导入失败）。

- [ ] **Step 3: 实现 `render_brief_markdown`**

在 `scripts/render_report_md.py` 末尾追加：

```python
BRIEF_TOPICS_CN = "区间逐日表、大盘结构与周期、多情景、争夺价位、浪型、多次测试价区、SMC、多周期矩阵"
LIMIT_20_NOTE_CN = "- ±20% 涨跌幅品种日内波动大：偏离 EMA20 超过 2 倍 ATR14 或 RSI14 ≥ 70 时不追高，执行以入场区与移动保本规则为准。"
WEAK_BOUNCE_NOTE_CN = "- 弱市超跌反弹：单凭超卖在左侧抄底可能遇到超卖再超卖，需等日线收阳并站上触发位后再确认。"


def _weak_market(result: dict[str, Any]) -> bool:
    """弱市：缺基准、基准状态分 < 35，或收盘与 MA20 都在 MA60 下方。"""
    ctx = result.get("market_context") or {}
    if ctx.get("benchmark_missing") or float(ctx.get("regime_score") or 0.0) < 35:
        return True
    trend = (result.get("indicators") or {}).get("trend") or {}
    sma20, sma60 = trend.get("sma20"), trend.get("sma60")
    close = float((result.get("structure") or {}).get("last_close") or 0.0)
    return sma20 is not None and sma60 is not None and close < float(sma60) and float(sma20) < float(sma60)


def render_brief_markdown(result: dict[str, Any], backtest: dict[str, Any] | None = None) -> str:
    """精简回复（规格 2026-12-02 第 4.2 节）：必备项按序输出，数字与报告同源，构造即通过 lint_response。"""
    meta, quality = result["meta"], result["quality"]
    title = f"**{meta['name']}（{meta['symbol']}）K 线结构分析 · 精简版**"
    if quality["status"] == "UNAVAILABLE":
        return "\n".join([title, "", "数据不可用，不提供任何价位、区间与结论。", "", *disclaimer_lines()])
    price = price_formatter(result)
    verdict = result.get("verdict") or {}
    ctx = result.get("market_context") or {}
    st = result.get("structure") or {}
    plan_all = result.get("plan") or {}
    plan = plan_all.get("long") or {}
    vr = result["volatility_range"]
    sc = result.get("scenarios") or {}
    lines = [title, ""]

    # 1. 置顶：否决在前（保证落在前 250 字内），PARTIAL 在后
    partial_prefix, veto_prefix = top_prefixes(result)
    for prefix in (veto_prefix, partial_prefix):
        if prefix:
            lines += [prefix, ""]

    # 2. 数据
    adj = ADJUSTMENT_CN.get(meta.get("adjustment"), meta.get("adjustment"))
    data = f"**数据**：数据截至 {meta['as_of']}（数据源 {meta['data_source']}，{adj}，质量 {quality['status']}）。"
    if ctx.get("benchmark_lag_sessions"):
        bench_date, rs_date, _ = bench_dates(ctx)
        data += f"{bench_date}{rs_date}基准待同日确认：基准分只作历史参考，暂停新增做多确认。"
    lines += [data] + [f"- {n}" for n in quality.get("notes") or []] + [""]

    # 3. 大盘
    if ctx.get("benchmark_missing"):
        market = (
            f"**大盘**：缺少大盘基准行情，无法评估大盘状态与相对强弱，风控已据此否决做多确认；"
            f"标的自身 {ctx['regime_label_cn']}，状态分 {ctx['regime_score']:.1f} / 100。"
        )
    elif ctx["index_symbol"].upper() == meta["symbol"].upper():
        market = f"**大盘**：标的本身即市场基准，{ctx['regime_label_cn']}，状态分 {ctx['regime_score']:.1f} / 100；不计算相对强弱。"
    else:
        rs = float(ctx["relative_strength_vs_index"])
        rs_text = "跑赢基准" if rs > 1 else ("跑输基准" if rs < 1 else "与基准持平")
        market = (
            f"**大盘**：基准 {ctx['index_name']}（{ctx['index_symbol']}）处于{ctx['regime_label_cn']}，"
            f"状态分 {ctx['regime_score']:.1f} / 100（低于 35 时风控否决做多）；近 20 日相对强弱 {rs:.4f}（{rs_text}）。"
        )
    lines += [market, ""]

    # 4. 正常波动范围
    audit = vr["calibration_audit"]
    promoted = "已达标" if vr["promotion_status"] == "PROMOTED" else "校准观察期"
    lines += [
        f"**正常波动范围**：未来 {vr['horizon_bars']} 日 80% 区间 {price(vr['q10'][-1])} ~ {price(vr['q90'][-1])}，"
        f"中枢 q50 = {price(vr['q50'][-1])}（就是最新收盘价，只描述波动幅度，不含方向预测）；"
        f"历史样本外实测覆盖率 50% 区间 {_pct(audit['nominal_50pct_empirical_coverage'])}、"
        f"80% 区间 {_pct(audit['nominal_80pct_empirical_coverage'])}，约 {audit['effective_independent_samples']} 个独立样本，状态：{promoted}。",
        "",
    ]

    # 5. 风控
    rules = plan["market_microstructure"]
    lines += [
        f"**风控**：{RISK_LEAD_CN}",
        f"- {plan_zone_label(result)} {price(plan['entry_zone'][0])} ~ {price(plan['entry_zone'][1])}，"
        f"止损 {price(plan['stop_loss_barrier'])}，TP1 {price(plan['take_profit_1'])}，TP2 {price(plan['take_profit_2'])}，"
        f"时间屏障 {plan['time_barrier_bars']} 根 K 线，扣费后盈亏比 {plan['risk_reward_ratio']:.2f}。",
    ]
    lines += sizing_lines(result)
    if not verdict.get("risk_veto"):
        lines += ratchet_lines(result, price)
    lines += rating_note_lines(result)
    defense = plan_all.get("holder_defense") or {}
    if defense.get("available"):
        lines += ["- 已持有时的防守规则（完整计划可追问）："] + [f"  - {r}" for r in defense["rules"][:2]]
    limit = rules.get("daily_price_limit_pct")
    if limit is not None and abs(float(limit) - 0.20) < 1e-9:
        lines += [LIMIT_20_NOTE_CN]
    if _weak_market(result) and any(s.get("id") == "OVERSOLD_BOUNCE" for s in sc.get("active") or []):
        lines += [WEAK_BOUNCE_NOTE_CN]
    lines += anti_quant_lines(result) + [""]

    # 6. 结构
    sp, wedge = sc["paths"], st["channel"]
    mr = (verdict.get("rule_detail") or {}).get("regime_adjustment") or {}
    lines += [
        f"**结构**：{STRUCTURE_LEAD_CN}当前结构（近 120 日）：{wedge['pattern']}，{wedge['status_text']}。",
        f"- 上攻：{sp['bull']['trigger']} → 目标 {price(sp['bull']['target_price'])}（{sp['bull']['target_source']}）；失效：{sp['bull']['invalidation']}。",
        f"- 震荡：{sp['neutral']['condition']}，区间 {price(sp['neutral']['range'][0])} ~ {price(sp['neutral']['range'][1])}。",
        f"- 下探：{sp['bear']['trigger']} → 目标 {price(sp['bear']['target_price'])}（{sp['bear']['target_source']}）；失效：{sp['bear']['invalidation']}。",
        f"- 规则分：**{verdict['rule_score']:.1f} / 100**（{verdict['rating_cn']}）。这是确定性规则加权分，不是胜率，也不是上涨概率。",
    ]
    if mr.get("applied"):
        lines += [f"- {mr['note_cn']}。"]
    lines += [f"- 当前评级「{verdict['action_cn']}」（{verdict['setup_label_cn']}）。", ""]

    # 7. 回测（有回测时）
    if backtest:
        bt = backtest.get("backtest") or {}
        row = bt.get("all_long_signals") or {}
        bh = bt.get("buy_and_hold_return_pct", 0)
        if row.get("trades"):
            ci = row.get("win_rate_95ci_pct")
            ci_text = f"（95% 区间 {ci[0]:.1f}% ~ {ci[1]:.1f}%）" if ci else ""
            lines += [
                f"**回测**：全部做多信号成交 {row['trades']} 笔，回测胜率 {row['win_rate_pct']:.1f}%{ci_text}，"
                f"累计收益 {row['cumulative_return_pct']:.2f}%，同期买入持有 {bh:.2f}%；这是这套规则在本标的上已发生成交的统计，不是未来上涨概率。"
            ]
        else:
            lines += [f"**回测**：全部做多信号没有成交，没有胜率统计；同期买入持有 {bh:.2f}%。"]
        if bt.get("sample_size_warning"):
            lines += [f"- 样本提示：{bt['sample_size_warning']}。"]
        ic = bt.get("rule_score_ic") or {}
        if ic:
            ic_text = "—" if ic.get("spearman") is None else f"{ic['spearman']:.3f}"
            lines += [
                f"- 规则分与未来 {ic['forward_horizon_bars']} 日收益的秩相关 IC = {ic_text}"
                f"（{ic['decisions']} 个决策日，约 {ic['effective_independent_samples']} 个独立样本）：{ic['verdict']}。"
            ]
        ma = bt.get("market_attribution")
        if ma and ma.get("available"):
            ci = ma.get("mean_excess_95ci_pct")
            ci_text = f"（95% 区间 {ci[0]:.2f}% ~ {ci[1]:.2f}%）" if ci else ""
            lines += [
                f"- 大盘贡献拆解（基准 {ma['benchmark_symbol']}）：单笔平均净收益 {ma['mean_net_return_pct']:.3f}%，"
                f"同期基准平均收益 {ma['mean_benchmark_hold_return_pct']:.3f}%，相对基准的超额 {ma['mean_excess_vs_benchmark_pct']:.3f}%{ci_text}；"
                "这是相对同期基准，不是相对随机选股。"
            ]
        elif ma:
            lines += [f"- 大盘贡献拆解：未计算（{ma.get('reason_cn')}）。"]
        lines += [""]

    # 8. 可继续追问；9. 免责声明
    topics = BRIEF_TOPICS_CN + ("、做空计划" if meta["market"] in ("HK", "US") and meta["asset_type"] != "index" else "")
    files = result.get("files") or {}
    refs = "，".join(f"{label} `{files[key]}`" for key, label in (("report_md", "完整报告"), ("dashboard_html", "交互看板")) if files.get(key))
    lines += [f"**可继续追问**：{topics}。{refs}。", ""]
    return "\n".join(lines + disclaimer_lines())
```

- [ ] **Step 4: 产物清单、schema 与流水线**

`scripts/contract_v6.py` 的 `artifact_files` 里，在 `"report_md"` 一行之后加：

```python
        "brief_md": f"{safe_sym}_brief.md",
```

`assets/analysis.schema.json` 的 `properties.files.properties` 里，在 `"report_md"` 之后加下面一项（不加进 `required`，6.0.0 的旧文件没有这个键）：

```json
"brief_md": {"type": "string", "x-stability": "stable"},
```

`scripts/analyze_and_forecast.py`：

```python
from render_report_md import render_brief_markdown, render_report_markdown
```

在 `run_pipeline` 写完 `report_md` 的那一行之后加：

```python
    # 精简回复：必备项按序输出、构造即合规，Agent 原样发送（规格 2026-12-02 第 4.2 节）
    paths["brief_md"].write_text(render_brief_markdown(result, bt_payload), encoding="utf-8")
```

`main()` 末尾的信封改为：

```python
    result = json.loads(Path(report["rendered_paths"]["result_json"]).read_text(encoding="utf-8"))
    envelope = {
        "status": "ok",
        "schema_version": result["schema_version"],
        "verdict": {k: result["verdict"][k] for k in _ENVELOPE_VERDICT_KEYS},
        "quality": {k: result["quality"][k] for k in ("status", "warnings", "notes")},
        "files": result["files"],
        "brief": Path(report["rendered_paths"]["brief_md"]).read_text(encoding="utf-8"),
    }
    print(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")))
    return 0
```

- [ ] **Step 5: 运行新测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_brief_report.py tests/test_v6_contract.py::test_cli_success_envelope -q -n auto`
Expected: 除 `slow` 标记的回测配置外全部通过。再单独跑一次回测配置：
Run: `uv run --directory kline-structure-chart pytest tests/test_brief_report.py -q -n 0 -k backtest`
Expected: PASS。

某个配置的 lint 不通过时，按违规信息改 `render_brief_markdown` 的措辞。不能改 `lint_response.py`，也不能改测试。改措辞只能往报告原文靠，不得新增报告里没有的说法。

- [ ] **Step 6: 更新键路径快照并核对差异**

Run: `UPDATE_V6_KEYPATHS=1 uv run --directory kline-structure-chart pytest tests/test_v6_contract.py -k keypaths -q -n 0`
Expected: 测试改写快照后以失败结束（这是预期行为）。

Run: `git diff --stat kline-structure-chart/tests/fixtures/contract/ && git diff kline-structure-chart/tests/fixtures/contract/ | grep '^[+-] ' | sort | uniq -c`
Expected: 只改 5 个 `result_v6_keypaths_*.json`，每个文件只多出一行 `"files.brief_md"`，没有删除行。

Run: `uv run --directory kline-structure-chart pytest tests/test_v6_contract.py -k keypaths -q -n 0`
Expected: 5 passed。

- [ ] **Step 7: 去掉预算测试的 xfail，更新文档**

`tests/test_token_budget.py`：删掉 `test_brief_budget` 和 `test_envelope_budget` 上的 `@pytest.mark.xfail(...)` 两行。

`references/output-fields.md` 的 `## \`files\`` 表里，在 `files.preview_png / dashboard_html / report_md` 那一行之后加：

```markdown
| `files.brief_md` | 精简回复（6.1.0 起）：必备项按回复契约顺序输出，可原样发给用户 | 文件名 | 否（6.0.0 生成的文件没有该键） | stable | Agent 默认原样发送；用户要完整分析时改发 `report_md` |
```

`README.md` 第 6 节表格，在 `*_report.md` 一行之后加：

```markdown
| `*_brief.md` | 精简回复：数据、大盘、正常波动范围、风控、结构（含规则分口径）、回测一行（有回测时）、可追问主题与免责声明，数字与报告同源，可直接通过 `lint_response.py`；命令行信封的 `brief` 字段就是它的全文 |
```

`README.en.md` 第 6 节对应位置加：

```markdown
| `*_brief.md` | Concise reply: data, market, normal volatility range, risk plan, structure (with the rule-score caveat), a one-line backtest summary (when backtested), follow-up topics and the disclaimer. Numbers come from the same source as the report and pass `lint_response.py` as written; the CLI envelope's `brief` field holds its full text |
```

`README.md` 第 285 行"……五个文件"改为"……`600519.SH_brief.md`、`600519.SH_report.md`、`600519.SH_result.json`、`600519.SH_chart_data.json`、`600519.SH_preview.png`、`600519.SH_dashboard.html` 六个文件"；`README.en.md` 的对应句子同样改成六个文件。

`CHANGELOG.md` 的 `## [Unreleased]` 下、第一个小节之前加新小节：

```markdown
### 新增（Agent 调用省 token：阶段 1）

- **契约变更（新增稳定字段）**：`files.brief_md`（精简回复 `*_brief.md`，必备项按回复契约顺序输出，构造即通过 `lint_response.py`）。
- 命令行成功信封新增 `brief`（精简回复全文），并改为紧凑 JSON 输出（字段不变，只省空白）。
```

- [ ] **Step 8: 跑文档契约与日常门禁**

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py tests/test_token_budget.py -q -n auto && uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过；`test_token_budget.py` 里 `test_brief_budget` 与 `test_envelope_budget` 的非 slow 参数为 PASSED，其余项仍为 XFAIL。

- [ ] **Step 9: Commit**

```bash
git add kline-structure-chart/scripts/render_report_md.py kline-structure-chart/scripts/contract_v6.py kline-structure-chart/assets/analysis.schema.json kline-structure-chart/scripts/analyze_and_forecast.py kline-structure-chart/tests/ kline-structure-chart/references/output-fields.md README.md README.en.md CHANGELOG.md
git commit -m "feat(brief): 新增构造即合规的精简回复 *_brief.md，信封带 brief 并改为紧凑 JSON

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 5: 名称自动解析（一条命令出结果）

**Files:**
- Modify: `kline-structure-chart/scripts/analyze_and_forecast.py`
- Modify: `kline-structure-chart/tests/conftest.py`（迁入 `replay_search` 夹具）
- Modify: `kline-structure-chart/tests/test_tools.py`（删掉本地的 `replay_search`）
- Create: `kline-structure-chart/tests/test_agent_tools.py`
- Modify: `AGENTS.md`（目录树登记 `test_agent_tools.py`）

**Interfaces:**
- Consumes（现有接口）：
  - `resolve_symbol.resolve(query, market=None, asset_type=None, raw=None) -> dict`。返回的 `status` 为 `RESOLVED` 或 `AMBIGUOUS`；找不到时抛 `ValueError`；搜索接口不可用时抛 `RuntimeError`。
  - `market_rules.resolve_instrument(symbol, market=None, asset_type=None, ...)`。
- Produces（本任务提供）：
  - `analyze_and_forecast._fail(code, message, exit_code, candidates=None) -> int`。
  - `analyze_and_forecast._needs_name_resolution(symbol: str, market: str | None, asset_type: str | None) -> bool`。
  - 成功信封里可选的 `resolved: {query, symbol, name, market, asset_type, source}`。
  - 错误信封里可选的 `error.candidates: [{symbol, name, market, asset_type}]`。
  - conftest 夹具 `replay_search`，供任务 6~9 的测试使用。

- [ ] **Step 1: 把 `replay_search` 夹具移进 conftest**

从 `tests/test_tools.py` 剪下 `replay_search` 夹具（第 21~34 行，连同装饰器）。原样粘到 `tests/conftest.py` 的 `replay_recorded` 夹具之后，并在 conftest 顶部的导入区加 `import resolve_symbol`。conftest 已有 `json`、`pytest`、`RECORDED_DIR`，不用再加。

`tests/test_tools.py` 剩下的 `resolve_symbol.resolve(...)` 调用照旧使用 `resolve_symbol` 模块，保留该文件的 `import resolve_symbol`。夹具改由 conftest 提供，测试函数签名不变。

Run: `uv run --directory kline-structure-chart pytest tests/test_tools.py -q -n 0`
Expected: 全部通过（与迁移前相同）。

- [ ] **Step 2: 写失败测试**

新建 `kline-structure-chart/tests/test_agent_tools.py`：

```python
"""Agent 工具：名称自动解析、lint 片段模式与 JSON 输出、查询工具、股票池与告警摘要、回测缓存（规格 2026-12-02 第 4.1、5 节）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import analyze_and_forecast
import resolve_symbol
from conftest import RECORDED_DIR

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"


def _cli(argv: list[str], capsys) -> tuple[int, dict]:
    rc = analyze_and_forecast.main(argv)
    return rc, json.loads(capsys.readouterr().out)


# ---------------------------------------------------------------------------
# 名称自动解析（规格第 4.1 节）
# ---------------------------------------------------------------------------
def test_chinese_name_is_resolved_then_analyzed(replay_recorded, replay_search, tmp_path: Path, capsys) -> None:
    rc, env = _cli(["--symbol", "茅台", "--output-dir", str(tmp_path)], capsys)
    assert rc == 0 and env["status"] == "ok"
    assert env["resolved"] == {
        "query": "茅台", "symbol": "600519.SH", "name": "贵州茅台",
        "market": "CN", "asset_type": "equity", "source": "TENCENT_SMARTBOX",
    }
    assert env["files"]["result_json"] == "600519.SH_result.json"
    assert "贵州茅台" in env["brief"] or "600519.SH" in env["brief"]


def test_ambiguous_code_lists_candidates_and_writes_nothing(replay_search, tmp_path: Path, capsys) -> None:
    rc, env = _cli(["--symbol", "000001", "--output-dir", str(tmp_path / "out")], capsys)
    assert rc == 2
    err = env["error"]
    assert err["code"] == "INVALID_ARGUMENT" and err["message"] == "匹配到多个证券，请让用户选择"
    assert {c["symbol"] for c in err["candidates"]} == {"000001.SH", "000001.SZ"}
    assert all(set(c) == {"symbol", "name", "market", "asset_type"} for c in err["candidates"])
    assert not (tmp_path / "out").exists()


def test_name_not_found_is_invalid_argument(replay_search, tmp_path: Path, capsys) -> None:
    rc, env = _cli(["--symbol", "zzqqxxnotexist", "--output-dir", str(tmp_path)], capsys)
    assert rc == 2 and env["error"]["code"] == "INVALID_ARGUMENT" and "candidates" not in env["error"]


def test_search_unavailable_is_data_unavailable(tmp_path: Path, capsys) -> None:
    # 不挂 replay_search：conftest 统一断网，搜索接口报不可用
    rc, env = _cli(["--symbol", "茅台", "--output-dir", str(tmp_path)], capsys)
    assert rc == 3 and env["error"]["code"] == "DATA_UNAVAILABLE"


def test_full_code_and_offline_input_never_search(replay_recorded, monkeypatch, tmp_path: Path, capsys) -> None:
    def must_not_search(query: str) -> str:
        raise AssertionError(f"不应调用搜索: {query}")

    monkeypatch.setattr(resolve_symbol, "fetch_tencent_search_raw", must_not_search)
    rc, env = _cli(["--symbol", "600519.SH", "--output-dir", str(tmp_path / "a")], capsys)
    assert rc == 0 and "resolved" not in env
    local = RECORDED_DIR / "sina_daily" / "sh600519.json"
    rc, env = _cli(["--symbol", "茅台", "--offline", "--input", str(local), "--output-dir", str(tmp_path / "b")], capsys)
    assert rc == 2 and env["error"]["code"] == "INVALID_ARGUMENT"


def test_name_conflicting_with_market_is_invalid_argument(replay_search, tmp_path: Path, capsys) -> None:
    """Review Focus 1：搜索只有 A 股结果而 --market US，不得悄悄换市场。"""
    rc, env = _cli(["--market", "US", "--symbol", "茅台", "--output-dir", str(tmp_path / "out")], capsys)
    assert rc == 2 and env["error"]["code"] == "INVALID_ARGUMENT" and "candidates" not in env["error"]
    assert not (tmp_path / "out").exists()
```

- [ ] **Step 3: 运行，确认失败**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0`
Expected: 前两个测试和 `test_search_unavailable_is_data_unavailable` FAIL（现在"茅台"直接报 `Cannot resolve market`，退出码 2）。其余三个可能已经通过，这是正常的，它们守护的是现有行为。

- [ ] **Step 4: 实现**

`scripts/analyze_and_forecast.py` 顶部导入区加：

```python
import resolve_symbol
from market_rules import price_decimals, resolve_instrument, round_to_tick
```

（第二行替换原来的 `from market_rules import price_decimals, round_to_tick`。）

把 `_fail` 改成：

```python
def _fail(code: str, message: str, exit_code: int, candidates: list[dict[str, Any]] | None = None) -> int:
    # 标准输出给 agent 解析的 JSON；stderr 保留 [CODE] 前缀，兼容按文字前缀判断的旧调用方
    error: dict[str, Any] = {"code": code, "message": message}
    if candidates is not None:
        error["candidates"] = candidates
    print(json.dumps({"status": "error", "error": error}, ensure_ascii=False))
    print(f"[{code}] {message}", file=sys.stderr)
    return exit_code


_RESOLVE_TRIGGERS = ("Cannot resolve market", "Ambiguous symbol")


def _needs_name_resolution(symbol: str, market: str | None, asset_type: str | None) -> bool:
    """名称（非 ASCII）或无法直接识别的代码才走搜索；完整代码保持原路径。"""
    if not symbol.isascii():
        return True
    try:
        resolve_instrument(symbol, market=market, asset_type=asset_type)
    except ValueError as exc:
        return str(exc).startswith(_RESOLVE_TRIGGERS)
    return False
```

在 `main()` 的 `try:` 块开头（`run_kwargs` 之前）加：

```python
        resolved: dict[str, Any] | None = None
        if not (args.offline or args.input) and _needs_name_resolution(args.symbol, args.market, args.asset_type):
            found = resolve_symbol.resolve(args.symbol, market=args.market, asset_type=args.asset_type)
            if found["status"] != "RESOLVED":
                candidates = [{k: c[k] for k in ("symbol", "name", "market", "asset_type")} for c in found["candidates"]]
                return _fail("INVALID_ARGUMENT", "匹配到多个证券，请让用户选择", EXIT_INVALID_ARGUMENT, candidates=candidates)
            # 只用解析出的代码、市场与类型；名称与 ST 状态仍由流水线按 --as-of 截面判定
            req["symbol"] = found["symbol"]
            req["market"] = found["market"]  # type: ignore[typeddict-item]
            req["asset_type"] = found["asset_type"]  # type: ignore[typeddict-item]
            resolved = {k: found[k] for k in ("query", "symbol", "name", "market", "asset_type", "source")}
```

`resolve()` 找不到时抛 `ValueError`，由已有的 `except ValueError` 转成退出码 2；搜索接口不可用时抛 `RuntimeError`，由已有的 `except RuntimeError` 转成退出码 3。两者都不需要新的 except 分支。

在信封构造之后、`print` 之前加：

```python
    if resolved:
        envelope["resolved"] = resolved
```

- [ ] **Step 5: 运行测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py tests/test_tools.py tests/test_v6_contract.py -q -n auto`
Expected: 全部通过。

- [ ] **Step 6: 登记测试文件，提交**

在 `AGENTS.md` 目录树 `tests/` 部分的 `test_tools.py` 一行之后加：

```text
    ├── test_agent_tools.py           # Agent 工具：名称自动解析、lint 片段模式与 JSON 输出、查询工具、股票池与告警摘要、回测缓存
```

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py -q -n 0 && uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过。

```bash
git add kline-structure-chart/scripts/analyze_and_forecast.py kline-structure-chart/tests/conftest.py kline-structure-chart/tests/test_tools.py kline-structure-chart/tests/test_agent_tools.py AGENTS.md
git commit -m "feat(cli): --symbol 支持中文名称与简写，自动解析为代码；多个候选时列给用户选择

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: `lint_response.py` 规则代码、片段模式与 JSON 输出

**Files:**
- Modify: `kline-structure-chart/scripts/lint_response.py`
- Modify: `kline-structure-chart/tests/test_agent_tools.py`

**Interfaces:**
- Produces（本任务提供）：
  - `lint_response.lint_agent_response_detailed(response_text, report, backtest=None, prev_reports=None, session_context=None, fragment=False) -> list[dict[str, str]]`。每一项含 `rule`、`message`、`snippet`、`sentence`、`hint`。
  - `lint_response.lint_agent_response(...) -> list[str]`：签名与返回的消息文字都不变，按顺序等于上面每项的 `message`。
  - `lint_response.RULE_HINTS: dict[str, str]`：24 个规则代码，每个对应一条固定提示。
  - `lint_response.WHOLE_TEXT_RULES: frozenset[str]`。
  - `lint_response.main(argv: list[str] | None = None) -> int`。参数：`--response <路径或 ->` 与 `--text <字符串>` 二选一；`--format text|json`。
  - 任务 10 的 `references/reply-contract.md` 会列出全部规则代码。

- [ ] **Step 1: 写失败测试**

在 `tests/test_agent_tools.py` 末尾追加：

```python
# ---------------------------------------------------------------------------
# lint_response 升级（规格第 5.2 节）
# ---------------------------------------------------------------------------
import io  # noqa: E402

import lint_response  # noqa: E402

LINT_RESULT = EXAMPLES_DIR / "600519.SH" / "600519.SH_result.json"
LINT_REPORT = EXAMPLES_DIR / "600519.SH" / "600519.SH_report.md"
BAD_TEXT = "茅台止损位 1234.56 元，大概率反弹。"


def _lint_json(argv: list[str], capsys) -> tuple[int, dict]:
    rc = lint_response.main(["--result", str(LINT_RESULT), "--format", "json", *argv])
    return rc, json.loads(capsys.readouterr().out)


def test_lint_default_text_output_unchanged(tmp_path: Path, capsys) -> None:
    assert lint_response.main(["--result", str(LINT_RESULT), "--response", str(LINT_REPORT)]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "OK", "symbol": "600519.SH", "response": str(LINT_REPORT)}
    bad = tmp_path / "bad.md"
    bad.write_text(BAD_TEXT, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        lint_response.main(["--result", str(LINT_RESULT), "--response", str(bad)])
    assert str(exc.value.code).startswith("[RESPONSE_CONTRACT_VIOLATION] 回复校验未通过（共 4 项）")


def test_lint_reads_stdin(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(LINT_REPORT.read_text(encoding="utf-8")))
    assert lint_response.main(["--result", str(LINT_RESULT), "--response", "-"]) == 0
    assert json.loads(capsys.readouterr().out)["response"] == "<stdin>"


def test_lint_json_format_gives_rule_codes_and_price_hint(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "bad.md"
    bad.write_text(BAD_TEXT, encoding="utf-8")
    rc, out = _lint_json(["--response", str(bad)], capsys)
    assert rc == 1 and out["status"] == "VIOLATION" and out["symbol"] == "600519.SH"
    assert [v["rule"] for v in out["violations"]] == ["VETO_MISSING", "UNVALIDATED_PROBABILITY", "PRICE_NOT_WHITELISTED", "DISCLAIMER_MISSING"]
    assert all(set(v) == {"rule", "message", "snippet", "sentence", "hint"} for v in out["violations"])
    price = next(v for v in out["violations"] if v["rule"] == "PRICE_NOT_WHITELISTED")
    assert price["snippet"] == "止损位 1234.56" and "1234.56" in price["sentence"]
    assert price["hint"].startswith("白名单中最接近的价位：") and price["hint"].count("、") == 2


def test_lint_text_fragment_mode_keeps_sentence_checks_only(capsys) -> None:
    """Review Focus 3：片段里有白名单外价格与概率措辞照样拦截，但不因缺免责声明、缺否决置顶报错。"""
    rc, out = _lint_json(["--text", BAD_TEXT], capsys)
    assert rc == 1 and {v["rule"] for v in out["violations"]} == {"UNVALIDATED_PROBABILITY", "PRICE_NOT_WHITELISTED"}
    result = json.loads(LINT_RESULT.read_text(encoding="utf-8"))
    stop = f"{result['plan']['long']['stop_loss_barrier']:.2f}"
    assert lint_response.main(["--result", str(LINT_RESULT), "--text", f"跌破止损 {stop} 后计划失效。"]) == 0
    assert json.loads(capsys.readouterr().out)["response"] == "<text>"


def test_lint_text_rejects_session_context(tmp_path: Path, capsys) -> None:
    ctx = tmp_path / "ctx.json"
    ctx.write_text("{}", encoding="utf-8")
    rc = lint_response.main(["--result", str(LINT_RESULT), "--text", "x", "--session-context", str(ctx)])
    assert rc == 2 and capsys.readouterr().err.startswith("[INVALID_ARGUMENT]")


def test_lint_messages_match_detailed_and_every_rule_has_hint() -> None:
    result = json.loads(LINT_RESULT.read_text(encoding="utf-8"))
    detailed = lint_response.lint_agent_response_detailed(BAD_TEXT, result)
    assert lint_response.lint_agent_response(BAD_TEXT, result) == [v["message"] for v in detailed]
    assert len(lint_response.RULE_HINTS) == 24 and lint_response.WHOLE_TEXT_RULES <= set(lint_response.RULE_HINTS)
```

- [ ] **Step 2: 运行，确认失败**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0 -k lint`
Expected: FAIL（`main()` 不接受参数，也没有 `lint_agent_response_detailed`）。

- [ ] **Step 3: 规则代码与提示常量**

在 `scripts/lint_response.py` 的 `VETO_HEAD_CHARS = 250` 之后加：

```python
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
```

`SESSION_CONTEXT_REQUIRED` 和 `ACCOUNT_FIELD_UNVERIFIED` 不在跳过之列。片段模式不接受 `--session-context`，所以补充句里一旦出现"已确认持仓"之类的行或持仓字段，就一定报错。这是有意的：补充句本来就不该写这些。

- [ ] **Step 4: 价格提示**

在 `_unvalidated_probability_hits` 之后加：

```python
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
```

- [ ] **Step 5: 把检查函数改成返回明细**

把 `def lint_agent_response(` 整个函数改名为 `lint_agent_response_detailed`，参数末尾加 `fragment: bool = False`，返回类型改为 `list[dict[str, str]]`。改名后的函数体按下面三条修改。

5a. 在函数开头用收集器取代 `errors` 列表：

```python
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
```

5b. 每个 `errors.append(...)` 换成 `add(规则代码, 原消息, ...)`。消息字符串一字不改，所以 `lint_agent_response` 返回的文字和现在完全一样。按源码顺序对应如下：

| 原位置（6331bcf） | 规则代码 | snippet / sentence |
| --- | --- | --- |
| 第 181 行 UNAVAILABLE | `UNAVAILABLE_PRICE` | 不填；随后 `return found` |
| 第 188 行 PARTIAL | `PARTIAL_NOT_TOP` | 不填 |
| 第 198 行 session-context 无效 | `SESSION_CONTEXT_INVALID` | 不填 |
| 第 201 行 `errors.extend(...)` | `SESSION_EVIDENCE_MISSING` | 改为 `for line in missing: add("SESSION_EVIDENCE_MISSING", f"盘中及持仓依据要求原样提供：{line}", snippet=line)` |
| 第 203 行 | `SESSION_EVIDENCE_EXTRA` | 不填 |
| 第 205 行 | `SESSION_CONTEXT_REQUIRED` | `snippet=provided[0]` |
| 第 208 行 | `ACCOUNT_FIELD_UNVERIFIED` | `snippet=` 该次 `_ACCOUNT_FIELD_RE.search` 的 `group(0)` |
| 第 218 行 | `BENCHMARK_LAG_NOT_TOP` | 不填 |
| 第 223 行 | `VETO_MISSING` | 不填 |
| 第 230 行 | `VETO_AFTER_PLAN` | 不填 |
| 第 232 行 | `VETO_NOT_TOP` | 不填 |
| 第 237 行 | `VETO_BUY_ADVICE` | `m_buy.group(0)`，`_sentence_around(text, m_buy.start(), m_buy.end())` |
| 第 246 行 | `SHARES_WITHOUT_SIZING` | `m_sh.group(0)`，`sent_sh` |
| 第 256 行 | `FORBIDDEN_TERM` | `hit.group(0)`，`_sentence_around(text, hit.start(), hit.end())` |
| 第 265 行 | `TOUCH_COUNT_CLAIM` | `hit.group(0)`，`_sentence_around(text, hit.start(), hit.end())` |
| 第 268 行 | `UNVALIDATED_PROBABILITY` | `snippet=hit` |
| 第 288 行 | `BACKTEST_RATE_MISMATCH` | `m_wr.group(0)`，`_sentence_around(text, m_wr.start(), m_wr.end())` |
| 第 292 行 | `BACKTEST_SMALL_SAMPLE_NO_N` | `m_wr.group(0)`，`sent` |
| 第 294 行 | `BACKTEST_SMALL_SAMPLE_CLAIM` | `m_wr.group(0)`，`sent` |
| 第 345 行 | `NEXT_SESSION_LIMIT` | `match.group(0)`，`sentence` |
| 第 356 行 | `WAVE_LEVEL_AS_TARGET` | `m_tp.group(0)`，`sent` |
| 第 378 行 | `PRICE_NOT_WHITELISTED` | `m.group(0)`，`sent`，`hint=_price_hint(cand, report)` |
| 第 382 行 | `DISCLAIMER_MISSING` | 不填 |

第 208 行原来是 `if _ACCOUNT_FIELD_RE.search(analysis_text):`，改成：

```python
    if (m_acct := _ACCOUNT_FIELD_RE.search(analysis_text)) is not None:
        add("ACCOUNT_FIELD_UNVERIFIED", "持仓及成交字段必须使用经 session-context 核对的标准行", snippet=m_acct.group(0).strip())
```

第 377~378 行的去重 `if msg not in errors:` 改成 `if all(f["message"] != msg for f in found):`。

第 378 行上方的 `sent` 在 `price_in_whitelist(cand, wl_prices, wl_tol)` 命中时还没有计算。白名单外的价格走到第 370 行时才有 `sent`，`add` 放在原位置即可，不要挪动。

5c. 函数末尾的 `return errors` 改成：

```python
    if fragment:
        found = [f for f in found if f["rule"] not in WHOLE_TEXT_RULES]
    return found
```

再加回兼容包装（放在 `lint_agent_response_detailed` 之后）：

```python
def lint_agent_response(
    response_text: str,
    report: dict[str, Any],
    backtest: dict[str, Any] | None = None,
    prev_reports: list[dict[str, Any]] | None = None,
    session_context: dict[str, Any] | None = None,
) -> list[str]:
    """校验 Agent 回复文本，返回违规列表（空列表表示合规）。"""
    return [f["message"] for f in lint_agent_response_detailed(response_text, report, backtest, prev_reports, session_context)]
```

- [ ] **Step 6: 命令行参数**

文件顶部加 `import sys`。把 `main()` 整个替换为：

```python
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
```

默认文字输出与退出码不变：通过时退出码 0，并打印 `{"status": "OK", ...}`；不通过时 `SystemExit` 带 `[RESPONSE_CONTRACT_VIOLATION]` 消息，退出码 1。

- [ ] **Step 7: 运行测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py tests/test_quant_skill.py tests/test_data_sources.py tests/test_docs_contract.py tests/test_brief_report.py -q -n auto`
Expected: 全部通过。`test_quant_skill.py` 里大量 lint 回归用例只比对消息文字，消息不变就应全部通过。

- [ ] **Step 8: 跑日常门禁并提交**

Run: `uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过。

```bash
git add kline-structure-chart/scripts/lint_response.py kline-structure-chart/tests/test_agent_tools.py
git commit -m "feat(lint): 每条违规带规则代码与修改提示；新增 --text 片段模式、--response - 与 --format json

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: 查询工具 `query_result.py`

**Files:**
- Create: `kline-structure-chart/scripts/query_result.py`
- Modify: `kline-structure-chart/tests/test_agent_tools.py`
- Modify: `kline-structure-chart/tests/test_token_budget.py`（删掉 `test_query_topic_budget` 的 xfail）
- Modify: `AGENTS.md`（目录树登记 `query_result.py`）

**Interfaces:**
- Consumes：
  - 任务 3 的 `render_report_md` 各节函数、`price_formatter`、`_tested_zone_lines`。
  - 任务 6 的 `lint_response.lint_agent_response_detailed(..., fragment=True)`（只在测试中使用）。
- Produces（本任务提供）：
  - `query_result.TOPICS: dict[str, tuple[str, Callable[[dict, dict | None], str]]]`。
  - `query_result.JSON_TOPICS: frozenset[str]`。
  - `query_result.render_topic(topic: str, result: dict, backtest: dict | None = None) -> str`。
  - `query_result.field_value(data: Any, path: str) -> Any`。
  - `query_result.explain(path: str) -> str`。
  - `query_result.formula(keyword: str) -> str`。
  - `query_result.main(argv: list[str] | None = None) -> int`。

- [ ] **Step 1: 写失败测试**

在 `tests/test_agent_tools.py` 末尾追加：

```python
# ---------------------------------------------------------------------------
# 查询工具（规格第 5.1 节）
# ---------------------------------------------------------------------------
from conftest import load_v6  # noqa: E402
from test_v6_contract import KEYPATH_CONFIGS, REQ_BASE  # noqa: E402


def _pipeline(config_id: str, tmp_path: Path) -> tuple[dict, Path]:
    request, kw = KEYPATH_CONFIGS[config_id]
    rep = analyze_and_forecast.run_pipeline({**request, **REQ_BASE}, output_dir=tmp_path, **kw)
    result, _ = load_v6(rep)
    return result, Path(rep["rendered_paths"]["result_json"])


def test_query_topics_render_and_report_sections_pass_lint(replay_recorded, tmp_path: Path) -> None:
    import query_result

    result, _ = _pipeline("00700_hk", tmp_path)
    for topic in query_result.TOPICS:
        if topic == "backtest":
            continue
        text = query_result.render_topic(topic, result)
        assert text.strip(), topic
        if topic in query_result.JSON_TOPICS:
            assert text.startswith("提示："), topic
        else:
            assert lint_response.lint_agent_response_detailed(text, result, fragment=True) == [], topic


def test_query_field_path_index_and_unknown(replay_recorded, tmp_path: Path, capsys) -> None:
    import query_result

    result, res_path = _pipeline("00700_hk", tmp_path)
    assert query_result.field_value(result, "plan.long.stop_loss_barrier") == result["plan"]["long"]["stop_loss_barrier"]
    assert query_result.main(["--result", str(res_path), "scenarios.active[0]"]) == 0
    assert json.loads(capsys.readouterr().out) == result["scenarios"]["active"][0]
    assert query_result.main(["--result", str(res_path), "plan.nope"]) == 2
    err = json.loads(capsys.readouterr().out)["error"]
    assert err["code"] == "INVALID_ARGUMENT" and "可用主题" in err["message"] and "risk" in err["message"]
    assert query_result.main(["--result", str(res_path), "backtest"]) == 2  # 未带回测
    capsys.readouterr()


def test_query_explain_returns_one_section(capsys) -> None:
    import query_result

    assert query_result.main(["--explain", "plan.long.stop_loss_barrier"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## `plan`") and "## `volatility_range`" not in out
    assert query_result.main(["--explain", "market_context.structure.channel"]) == 0
    assert capsys.readouterr().out.startswith("### `market_context.structure`")
    assert query_result.main(["--explain", "backtest.all_long_signals"]) == 0
    assert capsys.readouterr().out.startswith("## `*_backtest.json`")


def test_query_formula_sections_and_errors(capsys) -> None:
    import query_result

    assert query_result.main(["--formula", "浪型"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## 1.1 结构层轨道、浪型计数与三条推演") and "## 2. " not in out
    assert query_result.main(["--formula", "scripts"]) == 0  # 4 个小节：只列标题
    assert capsys.readouterr().out.startswith("匹配到多个小节")
    assert query_result.main(["--formula", "zzz不存在"]) == 2
    assert "全部标题" in json.loads(capsys.readouterr().out)["error"]["message"]


@pytest.mark.slow
def test_query_backtest_topic_finds_file_beside_result(replay_recorded, tmp_path: Path, capsys) -> None:
    import query_result

    _, res_path = _pipeline("600519_equity_backtest", tmp_path)
    assert query_result.main(["--result", str(res_path), "backtest"]) == 0
    assert capsys.readouterr().out.startswith("## 7. 历史计划回放回测")
```

`tests/test_token_budget.py`：删掉 `test_query_topic_budget` 上的 `@pytest.mark.xfail(...)` 一行。

- [ ] **Step 2: 运行，确认失败**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0 -k query`
Expected: FAIL，报 `ModuleNotFoundError: No module named 'query_result'`。

- [ ] **Step 3: 实现**

新建 `kline-structure-chart/scripts/query_result.py`：

```python
"""按主题或字段路径查询 *_result.json（规格 2026-12-02 第 5.1 节）：追问时只读需要的部分，不整份读取 JSON 或字段字典。

uv run python scripts/query_result.py --result <*_result.json> <主题 | 字段路径> [--backtest <*_backtest.json>]
uv run python scripts/query_result.py --explain <字段路径>
uv run python scripts/query_result.py --formula <关键词>

报告小节形式的主题与 *_report.md 同源（同一组渲染函数与价格格式化），本身能通过 lint_response.py；
紧凑 JSON 形式的主题首行给出转述提示。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

import render_report_md as rr

REFERENCES = Path(__file__).resolve().parent.parent / "references"
JSON_HINT = "提示：以下为紧凑 JSON；转述时数字原样引用，并用 lint_response.py --text 校验。"
SHORT_HINT = (
    "提示：以下为紧凑 JSON；转述做空计划时同时说明卖空限制（constraints）与 warnings，并说明盈亏比未计融券费用；"
    "数字原样引用，并用 lint_response.py --text 校验。"
)
NO_DATA = "当前没有相关数据。"
_PART_RE = re.compile(r"([A-Za-z_]\w*)((?:\[\d+\])*)")


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _md(lines: list[str]) -> str:
    text = "\n".join(lines).strip()
    return (text or NO_DATA) + "\n"


def _json(value: Any, hint: str = JSON_HINT) -> str:
    return f"{hint}\n{_compact(value)}\n" if value not in (None, {}, []) else NO_DATA + "\n"


def _section(fn: Callable[[dict[str, Any], Callable[[Any], str]], list[str]]) -> Callable[[dict[str, Any], dict[str, Any] | None], str]:
    return lambda result, _bt: _md(fn(result, rr.price_formatter(result)))


def _struct(result: dict[str, Any]) -> dict[str, Any]:
    return result.get("structure") or {}


def _indicators(result: dict[str, Any]) -> dict[str, Any]:
    return result.get("indicators") or {}


TOPICS: dict[str, tuple[str, Callable[[dict[str, Any], dict[str, Any] | None], str]]] = {
    "quality": ("数据来源、质量、告警与数据备注", lambda r, _bt: _md(rr.header_lines(r) + rr.veto_lines(r) + rr.notes_lines(r))),
    "market": ("大盘状态、相对强弱、大盘结构、周期阶段、个股与大盘对齐", _section(rr.market_lines)),
    "range": ("正常波动范围逐日表与样本外覆盖率", _section(rr.range_lines)),
    "risk": ("做多风控计划、仓位、移动保本、次日可达价域、持仓防守与做空摘要", _section(rr.risk_lines)),
    "short": ("破位做空计划（紧凑 JSON）", lambda r, _bt: _json((r.get("plan") or {}).get("short"), SHORT_HINT)),
    "paths": ("当前结构与三条路径", _section(rr.paths_lines)),
    "scenarios": ("多情景推演、推动浪与争夺价位", _section(rr.scenario_lines)),
    "waves": ("浪型计数", _section(rr.wave_lines)),
    "levels": ("压力位与支撑位", _section(rr.level_lines)),
    "zones": ("多次测试价区", lambda r, _bt: _md(rr._tested_zone_lines(_struct(r).get("tested_zones"), rr.price_formatter(r)))),
    "evidence": ("形态与策略信号证据", _section(rr.evidence_lines)),
    "smc": ("SMC 结构（紧凑 JSON）", lambda r, _bt: _json(_struct(r).get("smc"))),
    "patterns": (
        "形态明细（紧凑 JSON）",
        lambda r, _bt: _json({k: _struct(r).get(k) for k in ("patterns", "extended_patterns") if _struct(r).get(k)}),
    ),
    "indicators": ("指标数值（紧凑 JSON，不含多周期矩阵）", lambda r, _bt: _json({k: v for k, v in _indicators(r).items() if k != "mtf_technicals"})),
    "mtf": ("1D / 1W / 1M 多周期矩阵（紧凑 JSON）", lambda r, _bt: _json(_indicators(r).get("mtf_technicals"))),
    "backtest": ("历史计划回放回测（需要 *_backtest.json）", lambda _r, bt: _md(rr.backtest_lines(bt))),
}
JSON_TOPICS: frozenset[str] = frozenset({"short", "smc", "patterns", "indicators", "mtf"})


def render_topic(topic: str, result: dict[str, Any], backtest: dict[str, Any] | None = None) -> str:
    if topic == "backtest" and not backtest:
        raise ValueError("没有回测结果：分析时加 --backtest，或用 --backtest 指定 *_backtest.json")
    return TOPICS[topic][1](result, backtest)


def field_value(data: Any, path: str) -> Any:
    """点号路径加 [i] 下标，如 plan.long.stop_loss_barrier、scenarios.active[0]；找不到时抛 ValueError。"""
    node = data
    for part in path.split("."):
        m = _PART_RE.fullmatch(part)
        if not m:
            raise ValueError(path)
        keys: list[str | int] = [m.group(1), *(int(i) for i in re.findall(r"\[(\d+)\]", m.group(2)))]
        for key in keys:
            if isinstance(key, int):
                if not isinstance(node, list) or key >= len(node):
                    raise ValueError(path)
            elif not isinstance(node, dict) or key not in node:
                raise ValueError(path)
            node = node[key]
    return node


def _sections(doc: str) -> list[tuple[int, str, str]]:
    """(级别, 标题文字, 小节全文)；小节到下一个一至三级标题为止，代码块里的 # 不算标题。"""
    lines = doc.splitlines(keepends=True)
    heads: list[tuple[int, int, str]] = []
    fence = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        m = None if fence else re.match(r"(#{1,3}) (.+)", line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2).strip()))
    out: list[tuple[int, str, str]] = []
    for n, (i, level, title) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        out.append((level, title, "".join(lines[i:end]).rstrip() + "\n"))
    return out


def explain(path: str) -> str:
    """references/output-fields.md 中与路径最匹配的一个小节：先找 ### `a.b`，再找 ## `a`。"""
    sections = _sections((REFERENCES / "output-fields.md").read_text(encoding="utf-8"))
    clean = re.sub(r"\[\d+\]", "", path)
    if clean == "backtest" or clean.startswith("backtest."):
        wanted = ["*_backtest.json"]
    else:
        parts = clean.split(".")
        wanted = [".".join(parts[:i]) for i in range(len(parts), 0, -1)]
    for key in wanted:
        for level, title, body in sections:
            if level >= 2 and title.startswith(f"`{key}`"):
                return body
    raise ValueError(f"references/output-fields.md 中没有与 {path} 对应的小节")


def formula(keyword: str) -> str:
    """references/math-patterns.md 中标题含关键词的小节；多于 3 个时只列标题。"""
    sections = [s for s in _sections((REFERENCES / "math-patterns.md").read_text(encoding="utf-8")) if s[0] >= 2]
    hits = [s for s in sections if keyword.lower() in s[1].lower()]
    if not hits:
        raise ValueError(f"没有标题含「{keyword}」的小节。全部标题：" + "；".join(title for _, title, _ in sections))
    if len(hits) > 3:
        return "匹配到多个小节，请换更具体的关键词：\n" + "".join(f"- {title}\n" for _, title, _ in hits)
    return "\n".join(body for _, _, body in hits)


def _load_backtest(result_path: Path, explicit: Path | None, result: dict[str, Any]) -> dict[str, Any] | None:
    name = (result.get("files") or {}).get("backtest_json")
    path = explicit or (result_path.parent / name if name else None)
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _fail(message: str) -> int:
    print(json.dumps({"status": "error", "error": {"code": "INVALID_ARGUMENT", "message": message}}, ensure_ascii=False))
    print(f"[INVALID_ARGUMENT] {message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按主题或字段路径查询 *_result.json（追问时只读需要的部分）")
    parser.add_argument("target", nargs="?", help="主题名或字段路径，如 risk、plan.long.stop_loss_barrier、scenarios.active[0]")
    parser.add_argument("--result", type=Path, default=None, help="*_result.json 路径")
    parser.add_argument("--backtest", type=Path, default=None, help="*_backtest.json 路径（默认按 result.files.backtest_json 在同目录查找）")
    parser.add_argument("--explain", action="store_true", help="输出 references/output-fields.md 中该字段所在的小节（不需要 --result）")
    parser.add_argument("--formula", default=None, metavar="关键词", help="输出 references/math-patterns.md 中标题含关键词的小节")
    args = parser.parse_args(argv)
    topics_text = "可用主题：" + "、".join(f"{name}（{desc}）" for name, (desc, _) in TOPICS.items())
    try:
        if args.formula:
            sys.stdout.write(formula(args.formula))
            return 0
        if not args.target:
            return _fail(f"请给出主题或字段路径。{topics_text}")
        if args.explain:
            sys.stdout.write(explain(args.target))
            return 0
        if args.result is None or not args.result.exists():
            return _fail("请用 --result 给出存在的 *_result.json 路径")
        result = json.loads(args.result.read_text(encoding="utf-8"))
        if args.target in TOPICS:
            backtest = _load_backtest(args.result, args.backtest, result) if args.target == "backtest" else None
            sys.stdout.write(render_topic(args.target, result, backtest))
            return 0
        try:
            value = field_value(result, args.target)
        except ValueError:
            return _fail(f"未知主题或字段路径：{args.target}。{topics_text}")
        sys.stdout.write(_compact(value) + "\n")
        return 0
    except ValueError as exc:
        return _fail(str(exc))


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: 运行测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py tests/test_token_budget.py -q -n auto`
Expected: 查询相关测试全部通过；`test_query_topic_budget` 两个参数为 PASSED。

某个报告小节主题的片段 lint 不通过时，先单独打印该主题的输出，找出触发的规则。原因通常是小节切断了句子语境，例如大盘价位所在的句子缺了"大盘"一词。这时修改 `TOPICS` 中该主题的组合方式（比如把相邻小节一起输出），不要改 lint 规则或报告措辞。

再跑一次 `-m slow -k query` 确认回测主题：
Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0 -m slow -k query`
Expected: PASS。

- [ ] **Step 5: 登记脚本，跑日常门禁并提交**

在 `AGENTS.md` 目录树 `scripts/` 部分的 `lint_response.py` 一行之后加：

```text
│   ├── query_result.py               # 追问时按主题 / 字段路径查询 result.json；--explain 取字段字典小节，--formula 取公式小节
```

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py -q -n 0 && uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过。

```bash
git add kline-structure-chart/scripts/query_result.py kline-structure-chart/tests/test_agent_tools.py kline-structure-chart/tests/test_token_budget.py AGENTS.md
git commit -m "feat(query): 新增 query_result.py，追问时按主题或字段路径取数，--explain / --formula 只返回对应小节

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 8: 股票池与告警的摘要输出

**Files:**
- Modify: `kline-structure-chart/scripts/scan_watchlist.py`
- Modify: `kline-structure-chart/scripts/check_alerts.py`
- Modify: `kline-structure-chart/tests/test_tv_features.py:160-169`
- Modify: `kline-structure-chart/tests/test_agent_tools.py`
- Modify: `kline-structure-chart/tests/test_token_budget.py`（删掉两处 xfail）
- Modify: `CHANGELOG.md`

**Interfaces:**
- Produces（本任务提供）：
  - `scan_watchlist.scan_watchlist(symbols, output_dir, *, ..., top: int = 20) -> dict`，返回摘要信封：`{"status": "ok", "requested", "succeeded", "failed", "files": {"json", "md", "html"}, "top": [...前 10 只], "errors": [...前 5 条]}`。
  - `scan_watchlist.main` 新增 `--top N`，标准输出为一行紧凑 JSON。
  - `check_alerts.main`：
    - `--export` 打印 `{"status", "alerts_count", "by_symbol", "output"}`；未给 `--output` 时写到 `--result`（没有时 `--watchlist`）同目录的 `alerts.json`。
    - `--check` 把完整结果写入 `--output`（默认 `<清单名>_check.json`）；标准输出不含 `pending` 列表，另带 `output`。

- [ ] **Step 1: 写失败测试**

在 `tests/test_agent_tools.py` 末尾追加：

```python
# ---------------------------------------------------------------------------
# 股票池与告警的摘要输出（规格第 5.3 节）
# ---------------------------------------------------------------------------
SCAN_SYMBOLS = ["600519.SH", "000001.SH", "00700.HK", "NVDA.US", "BAD_SYM_XYZ"]


def _scan(argv: list[str], tmp_path: Path, capsys) -> tuple[str, dict]:
    import scan_watchlist

    assert scan_watchlist.main([*argv, "--output-dir", str(tmp_path), "--max-workers", "1", "--delay-ms", "0"]) == 0
    out = capsys.readouterr().out
    return out, json.loads(out)


@pytest.mark.slow
def test_scan_stdout_is_compact_summary_and_json_drops_sparkline(replay_recorded, tmp_path: Path, capsys) -> None:
    out, env = _scan(["--symbols", ",".join(SCAN_SYMBOLS), "--top", "2"], tmp_path, capsys)
    assert out.count("\n") == 1
    assert {k: env[k] for k in ("status", "requested", "succeeded", "failed")} == {"status": "ok", "requested": 5, "succeeded": 4, "failed": 1}
    assert env["files"] == {"json": "watchlist_screener.json", "md": "watchlist_screener.md", "html": "watchlist_workbench.html"}
    assert len(env["top"]) == 4 and all(set(t) == {"symbol", "name", "rule_score", "risk_veto", "action_cn"} for t in env["top"])
    assert [e["symbol"] for e in env["errors"]] == ["BAD_SYM_XYZ"]
    data = json.loads((tmp_path / "watchlist_screener.json").read_text(encoding="utf-8"))
    assert len(data["items"]) == 4 and all("sparkline" not in it for it in data["items"])
    html = (tmp_path / "watchlist_workbench.html").read_text(encoding="utf-8")
    assert '"sparkline":[' in html  # 工作台仍内嵌走势数据
    md = (tmp_path / "watchlist_screener.md").read_text(encoding="utf-8")
    assert "共 4 只，以下列出前 2 只，完整列表见 watchlist_screener.json。" in md
    rows = [line for line in md.splitlines() if line.startswith("| ") and not line.startswith(("| 代码", "| ---"))]
    assert len(rows) == 2


def test_scan_all_failed_still_prints_ok_summary(tmp_path: Path, capsys) -> None:
    """Review Focus 5：全部失败时仍是 ok 摘要，top 为空，errors 只列前 5 条，md 照样写出表头与失败列表。"""
    bad = ",".join(f"BAD_SYM_{i}" for i in range(7))
    _, env = _scan(["--symbols", bad], tmp_path, capsys)
    assert env["status"] == "ok" and env["succeeded"] == 0 and env["failed"] == 7
    assert env["top"] == [] and len(env["errors"]) == 5
    md = (tmp_path / "watchlist_screener.md").read_text(encoding="utf-8")
    assert "| 代码 |" in md and "## 失败/跳过标的" in md and md.count("- `BAD_SYM_") == 7


def test_alerts_export_and_check_write_files_and_print_summary(replay_recorded, tmp_path: Path, capsys) -> None:
    import check_alerts
    from contract_v6 import SCHEMA_VERSION

    rep = analyze_and_forecast.run_pipeline({"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE}, output_dir=tmp_path)
    res_path = Path(rep["rendered_paths"]["result_json"])
    assert check_alerts.main(["--export", "--result", str(res_path)]) == 0
    env = json.loads(capsys.readouterr().out)
    doc = json.loads((tmp_path / "alerts.json").read_text(encoding="utf-8"))
    assert doc["schema_version"] == SCHEMA_VERSION and doc["alerts_count"] == len(doc["alerts"]) > 0
    assert env == {"status": "ok", "alerts_count": doc["alerts_count"], "by_symbol": {"600519.SH": doc["alerts_count"]}, "output": str(tmp_path / "alerts.json")}
    bars = RECORDED_DIR / "sina_daily" / "sh600519.json"
    assert check_alerts.main(["--check", "--alerts", str(tmp_path / "alerts.json"), "--bars", str(bars), "--offline"]) == 0
    env = json.loads(capsys.readouterr().out)
    full = json.loads((tmp_path / "alerts_check.json").read_text(encoding="utf-8"))
    assert env["output"] == str(tmp_path / "alerts_check.json") and "pending" not in env
    assert env["pending_count"] == full["pending_count"] == len(full["pending"])
    assert env["triggered"] == full["triggered"] and env["errors"] == full["errors"]
```

再把 `tests/test_tv_features.py` 第 168~169 行改成新键名：

```python
    assert summary["succeeded"] == 4
    assert summary["failed"] == 1
```

`tests/test_token_budget.py`：删掉 `test_scan_stdout_and_watchlist_md_budget` 与 `test_alerts_stdout_budget` 上的 `@pytest.mark.xfail(...)` 两行。

- [ ] **Step 2: 运行，确认失败**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0 -k "scan or alerts"`
Expected: FAIL（`--top` 参数不存在；告警导出没有写 `alerts.json`）。

- [ ] **Step 3: 改 `scan_watchlist.py`**

`scan_watchlist()` 签名在 `delay_ms: int = 150,` 之后加 `top: int = 20,`。

把原第 491~523 行（从 `json_path.write_text(...)` 到函数末尾的 `return {...}`）替换为：

```python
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
```

`main()` 里，在 `--input-dir` 之后加：

```python
    parser.add_argument("--top", type=int, default=20, help="watchlist_screener.md 只列前 N 只（默认 20，0 表示全部）；JSON 与工作台始终是全部")
```

调用 `scan_watchlist(...)` 时加 `top=args.top,`；末尾打印改为：

```python
    print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
```

- [ ] **Step 4: 改 `check_alerts.py`**

顶部导入区加 `from contract_v6 import SCHEMA_VERSION`。

`--output` 的帮助文字改为：

```python
    parser.add_argument(
        "--output", type=Path, default=None,
        help="--export：告警清单输出路径（默认 --result 或 --watchlist 同目录的 alerts.json）；--check：完整巡检结果输出路径（默认 <清单名>_check.json）",
    )
```

把 `--export` 分支里从 `payload = {"schema_version": "6.0.0", ...}` 到 `return 0` 的几行替换为：

```python
        output = args.output or (args.result or args.watchlist).parent / "alerts.json"
        payload = {"schema_version": SCHEMA_VERSION, "alerts_count": len(alerts), "alerts": alerts}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        by_symbol: dict[str, int] = {}
        for alert in alerts:
            by_symbol[str(alert["symbol"])] = by_symbol.get(str(alert["symbol"]), 0) + 1
        summary = {"status": "ok", "alerts_count": len(alerts), "by_symbol": by_symbol, "output": str(output)}
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
        return 0
```

`--check` 分支末尾的 `print(json.dumps(res, ...))` 与 `return 0` 替换为：

```python
    output = args.output or args.alerts.with_name(f"{args.alerts.stem}_check.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k: v for k, v in res.items() if k != "pending"}  # 未触发项只给条数，明细在输出文件
    summary["output"] = str(output)
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return 0
```

- [ ] **Step 5: 运行测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py tests/test_tv_features.py tests/test_token_budget.py -q -n auto`
Expected: 除 slow 外全部通过。

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py tests/test_tv_features.py tests/test_token_budget.py -q -n auto -m slow -k "scan or watchlist"`
Expected: PASS。

确认没有别的调用方还在用旧键名：
Run: `cd .. && grep -rn "succeeded_count\|failed_count\|screener_json\|screener_md\|workbench_html" --include="*.py" --include="*.md" --include="*.html" . | grep -v "docs/superpowers\|evals/agy/results"; cd kline-structure-chart`
Expected: 只剩 `scan_watchlist.py` 写进 JSON 文件的 `succeeded_count` / `failed_count`（文件内的键没有改名），以及示例里的 `watchlist_screener.json`（任务 11 重新生成）。若 README 或 references 提到旧的标准输出键，在任务 11 一并改。

- [ ] **Step 6: CHANGELOG 并提交**

在 `CHANGELOG.md` 的 `### 新增（Agent 调用省 token：阶段 1）` 小节末尾追加：

```markdown
- **契约变更（股票池与告警）**：`watchlist_screener.json` 的 `items[]` 去掉 `sparkline`（工作台 HTML 仍内嵌走势数据，外观不变）；`scan_watchlist.py` 标准输出改为一行摘要 `{status, requested, succeeded, failed, files{json, md, html}, top[前 10 只], errors[前 5 条]}`，`scan_watchlist()` 返回值同此（原 `succeeded_count` / `failed_count` 改名）；新增 `--top N`（默认 20）只作用于 `watchlist_screener.md`。
- **契约变更（告警）**：`check_alerts.py --export` 标准输出改为 `{status, alerts_count, by_symbol, output}`，未给 `--output` 时写到 `--result`（或 `--watchlist`）同目录的 `alerts.json`，清单的 `schema_version` 改用 `contract_v6.SCHEMA_VERSION`；`--check` 把完整结果写入 `--output`（默认 `<清单名>_check.json`），标准输出不再列出 `pending` 明细。
```

```bash
git add kline-structure-chart/scripts/scan_watchlist.py kline-structure-chart/scripts/check_alerts.py kline-structure-chart/tests/ CHANGELOG.md
git commit -m "feat(watchlist): 股票池与告警的标准输出改为摘要，屏幕筛选 JSON 去掉走势数据，新增 --top

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: 回测缓存

**Files:**
- Modify: `kline-structure-chart/scripts/analyze_and_forecast.py`
- Modify: `kline-structure-chart/tests/test_agent_tools.py`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Produces（本任务提供）：
  - `analyze_and_forecast.BACKTEST_CACHE_VERSION = 1`。
  - `analyze_and_forecast.backtest_cache_key(bundle: dict, request: dict, backtest_step: int) -> str`：返回 64 位十六进制串。
  - `analyze_and_forecast._read_backtest_cache(path: Path) -> dict | None`。
  - `run_pipeline` 在 `run_backtest=True` 时在返回的报告里设 `report["backtest_cache"] = "hit" | "miss"`。
  - 成功信封在带回测时多一个 `backtest_cache`。

- [ ] **Step 1: 写失败测试**

在 `tests/test_agent_tools.py` 末尾追加：

```python
# ---------------------------------------------------------------------------
# 回测缓存（规格第 5.4 节）
# ---------------------------------------------------------------------------
import copy  # noqa: E402

import data_gateway  # noqa: E402
from conftest import _ORIG_RUN_PIPELINE  # noqa: E402

CACHE_REQ = {"symbol": "600519.SH", "market": "CN", "asset_type": "equity", **REQ_BASE}


def test_backtest_cache_key_tracks_bundle_params_and_step(replay_recorded) -> None:
    bundle = data_gateway.load_bundle(dict(CACHE_REQ), input_path=None, allow_network=True)
    key = analyze_and_forecast.backtest_cache_key(bundle, CACHE_REQ, 40)
    assert len(key) == 64
    assert key == analyze_and_forecast.backtest_cache_key(copy.deepcopy(bundle), dict(CACHE_REQ), 40)
    # 展示窗口与配色不影响回测
    assert key == analyze_and_forecast.backtest_cache_key(bundle, {**CACHE_REQ, "display_bars": 250, "color_scheme": "us_green_up"}, 40)
    trimmed = copy.deepcopy(bundle)
    trimmed["target"]["bars"] = trimmed["target"]["bars"][:-1]  # 只截掉最后一根真实K线
    assert key != analyze_and_forecast.backtest_cache_key(trimmed, CACHE_REQ, 40)
    assert key != analyze_and_forecast.backtest_cache_key(bundle, {**CACHE_REQ, "max_risk_pct": 0.02}, 40)
    assert key != analyze_and_forecast.backtest_cache_key(bundle, CACHE_REQ, 20)


@pytest.mark.slow
def test_backtest_cache_hit_miss_corrupt_and_as_of(replay_recorded, tmp_path: Path) -> None:
    """Review Focus 4：缓存文件损坏时当作未命中重算并覆盖，回测结果与不用缓存时逐字节一致。"""
    out = tmp_path / "out"
    cache_dir = out / ".cache" / "backtest"

    def run(req: dict) -> dict:
        return _ORIG_RUN_PIPELINE(dict(req), output_dir=out, run_backtest=True, backtest_step=40)

    first = run(CACHE_REQ)
    bt_file = Path(first["rendered_paths"]["backtest_json"])
    bt_bytes = bt_file.read_bytes()
    report_bytes = Path(first["rendered_paths"]["report_md"]).read_bytes()
    assert first["backtest_cache"] == "miss"
    cache_files = list(cache_dir.glob("*.json"))
    assert len(cache_files) == 1

    second = run(CACHE_REQ)
    assert second["backtest_cache"] == "hit"
    assert bt_file.read_bytes() == bt_bytes and Path(second["rendered_paths"]["report_md"]).read_bytes() == report_bytes

    cache_files[0].write_text("{not json", encoding="utf-8")
    third = run(CACHE_REQ)
    assert third["backtest_cache"] == "miss" and bt_file.read_bytes() == bt_bytes
    assert json.loads(cache_files[0].read_text(encoding="utf-8"))["backtest"]  # 已重写为有效缓存

    fourth = run({**CACHE_REQ, "as_of": "2026-10-14"})
    assert fourth["backtest_cache"] == "miss" and len(list(cache_dir.glob("*.json"))) == 2


@pytest.mark.slow
def test_cli_envelope_reports_backtest_cache(replay_recorded, monkeypatch, tmp_path: Path, capsys) -> None:
    # conftest 的流水线缓存会复用第一次的报告，这里换回原始 run_pipeline 才能看到真实的命中情况
    monkeypatch.setattr(analyze_and_forecast, "run_pipeline", _ORIG_RUN_PIPELINE)
    argv = ["--market", "CN", "--symbol", "600519.SH", "--asset-type", "equity", "--output-dir", str(tmp_path)]
    rc, env = _cli([*argv, "--backtest", "--backtest-step", "40"], capsys)
    assert rc == 0 and env["backtest_cache"] == "miss"
    rc, env = _cli([*argv, "--backtest", "--backtest-step", "40"], capsys)
    assert rc == 0 and env["backtest_cache"] == "hit"
    rc, env = _cli(argv, capsys)
    assert rc == 0 and "backtest_cache" not in env
```

- [ ] **Step 2: 运行，确认失败**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0 -k cache`
Expected: FAIL（`backtest_cache_key` 不存在）。

- [ ] **Step 3: 实现**

`scripts/analyze_and_forecast.py` 顶部导入区加 `import hashlib`。在 `_ENVELOPE_VERDICT_KEYS` 之后加：

```python
BACKTEST_CACHE_VERSION = 1  # 回测载荷结构或回测算法变化时加 1，使旧缓存全部失效
_CACHE_IGNORED_REQUEST_KEYS = ("display_bars", "color_scheme")  # 只影响展示，不影响回测


def backtest_cache_key(bundle: dict[str, Any], request: dict[str, Any], backtest_step: int) -> str:
    """回测缓存键：整个行情包 + 除展示参数外的全部请求参数 + 步长 + 版本（规格 2026-12-02 第 5.4 节）。

    run_plan_backtest 读取行情包的 provenance 与 extra_context，因果回放审计还沿用盘中K线，
    只列举部分字段无法保证"键相同则结果相同"，所以对整包取哈希。
    """
    payload = {
        "cache_version": BACKTEST_CACHE_VERSION,
        "schema_version": SCHEMA_VERSION,
        "bundle": bundle,
        "request": {k: v for k, v in request.items() if k not in _CACHE_IGNORED_REQUEST_KEYS},
        "backtest_step": int(backtest_step),
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _read_backtest_cache(path: Path) -> dict[str, Any] | None:
    """读不到、损坏或结构不对都当作未命中。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("backtest"), dict) and "causal_replay_audit" in data:
        return data
    return None
```

把 `run_pipeline` 里原第 105~120 行（`bt_payload: dict[str, Any] | None = None` 到回测载荷构造结束）替换为：

```python
    bt_payload: dict[str, Any] | None = None
    cache_path: Path | None = None
    if run_backtest:
        cache_path = output_dir / ".cache" / "backtest" / f"{backtest_cache_key(bundle, request, backtest_step)}.json"
        bt_payload = _read_backtest_cache(cache_path)
        report["backtest_cache"] = "hit" if bt_payload is not None else "miss"
    if run_backtest and bt_payload is None:
        bt_res = run_plan_backtest(
            bundle,
            request,
            horizon_bars=int(request.get("horizon_bars") or 15),
            step=backtest_step,
        )
        causal_audit = run_causal_replay_audit(bundle["target"]["bars"], bundle=bundle)
        bt_payload = {
            "schema_version": SCHEMA_VERSION,
            "symbol": meta["symbol"],
            "market": meta["market"],
            "causal_replay_audit": causal_audit,
            "backtest": bt_res,
        }
```

在写 `backtest_json` 的那一行之后（契约自检之后的写文件区）加：

```python
    if cache_path is not None and report.get("backtest_cache") == "miss":
        # 自检通过后才写缓存：自检失败时输出目录不留任何文件
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(bt_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
```

`main()` 里在 `if resolved:` 那两行旁边加：

```python
    if "backtest_cache" in report:
        envelope["backtest_cache"] = report["backtest_cache"]
```

注意 `backtest_cache_key` 必须在 `analyze_bundle(...)` 之前还是之后计算都可以，但要用 `load_bundle` 返回、尚未被下游修改的同一个 `bundle`。现有代码里 `analyze_bundle` 不修改 `bundle`；若测试发现第二次运行不命中，先检查键计算前 `bundle` 是否被改动过。

- [ ] **Step 4: 运行测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_agent_tools.py -q -n 0 -k cache -m "slow or not slow"`
Expected: 3 passed。

`report["backtest_cache"]` 不能进入 `result.json`。用带回测配置的键路径快照确认：
Run: `uv run --directory kline-structure-chart pytest tests/test_v6_contract.py -k "keypaths or cli" -q -n auto`
Expected: 全部通过（快照没有出现 `backtest_cache`）。

- [ ] **Step 5: CHANGELOG 并提交**

在 `### 新增（Agent 调用省 token：阶段 1）` 小节末尾追加：

```markdown
- 回测缓存：带 `--backtest` 时，回测结果缓存在 `<output-dir>/.cache/backtest/<key>.json`，键为整个行情包、除 `--days` 与 `--color-scheme` 外的全部请求参数、`--backtest-step`、缓存格式版本与 schema 版本的 SHA-256；行情或参数任何变化都不命中，损坏的缓存文件自动重算。成功信封新增 `backtest_cache: "hit" | "miss"`。
```

Run: `uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过。

```bash
git add kline-structure-chart/scripts/analyze_and_forecast.py kline-structure-chart/tests/test_agent_tools.py CHANGELOG.md
git commit -m "feat(backtest): 按行情包与参数缓存回测结果，同一行情重复分析不再重跑回测

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 10: 重写 `SKILL.md` 与三份新 references

**Files:**
- Rewrite: `kline-structure-chart/SKILL.md`
- Create: `kline-structure-chart/references/cli-reference.md`
- Create: `kline-structure-chart/references/reply-contract.md`
- Create: `kline-structure-chart/references/reply-example.md`
- Modify: `kline-structure-chart/references/failure-modes.md:17,47`
- Modify: `kline-structure-chart/references/interpretation-guide.md:92`
- Modify: `AGENTS.md:51`
- Modify: `kline-structure-chart/tests/test_token_budget.py`（删掉最后两处 xfail）

**Interfaces:**
- Consumes：任务 4~9 的全部命令行行为。`SKILL.md` 和 references 里写的每个参数、字段与退出码都必须已经实现。
- Produces：
  - `references/reply-contract.md` 第 5 节的规则代码表，24 个代码与 `lint_response.RULE_HINTS` 的键一致（由 Step 6 的测试守护）。
  - `references/cli-reference.md`，供 `README` 与 `AGENTS.md` 引用。

- [ ] **Step 1: 确认旧 `SKILL.md` 的取法**

旧内容从提交 `6331bcf` 取，不需要另存副本。例如查看第 168~205 行：

```bash
git show 6331bcf:kline-structure-chart/SKILL.md | sed -n '168,205p'
```

（下文"旧 SKILL 第 N~M 行"都指 `6331bcf` 中这个文件的行号。）

- [ ] **Step 2: 新建 `references/cli-reference.md`**

内容如下：

````markdown
# 命令行参考

本文件展开 `SKILL.md` 的"标准流程"一节，包括：全部命令行参数、名称解析、产物、命令行信封与退出码、回测缓存、查询与校验工具、股票池扫描与告警。命令都在技能根目录执行。不在该目录时，给 `uv run` 加 `--directory <技能目录>`，并把 `--output-dir` 设为绝对路径。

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
- `--symbol` 是名称、拼音或不带后缀的代码（"茅台"、"小米"、"000001"）时，主命令先用腾讯证券搜索解析。`--offline` 或 `--input` 时不解析。解析结果分四种：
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

数据质量不是 `OK` 时，PNG 和 HTML 都带红色告警横幅与水印。

## 4. 回测缓存

带 `--backtest` 时，回测结果缓存在 `<output-dir>/.cache/backtest/<key>.json`。键由以下内容计算：

- 整个行情包：标的与基准K线、品种信息、除权除息、来源记录、盘中K线与 VIX 等；
- 除 `--days` 与 `--color-scheme` 外的全部请求参数；
- `--backtest-step`；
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
- 字段路径用点号加 `[i]` 下标，如 `plan.long.stop_loss_barrier`、`scenarios.active[0]`，输出该值的紧凑 JSON。
- `--explain` 只输出 `references/output-fields.md` 中该字段所在的小节；`--formula` 只输出 `references/math-patterns.md` 中标题含关键词的小节，匹配多于 3 个时只列标题。
- 未知主题或路径以退出码 2 结束，消息里列出全部主题。

## 6. 校验：`scripts/lint_response.py`

```bash
uv run python scripts/lint_response.py --result <*_result.json> --text "<补充句>"
uv run python scripts/lint_response.py --result <*_result.json> --response <回复文件或 ->
```

- `--text` 是片段模式，只做句子级检查：价格白名单、概率与禁用措辞、测试次数措辞、否决下的买入建议、无仓位时的股数、浪型测算位当目标价、回测胜率口径、次日可达价域、未核验的持仓成交字段。它跳过整篇检查：免责声明、否决置顶、PARTIAL 与基准时效的前部披露、session-context 对账。片段模式不接受 `--session-context`。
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
````

- [ ] **Step 3: 新建 `references/reply-contract.md`**

按下面的结构写。标"原样移入"的部分，用 `git show 6331bcf:kline-structure-chart/SKILL.md | sed -n '<起>,<止>p'` 取出对应行的原文复制，不改字；其余部分照本步给出的文字写。

````markdown
# 回复契约细则

`SKILL.md` 的"回复契约"一节列出必备项与表述铁律，本文件是各部分的写法细则。默认回复是脚本生成的精简回复 `brief`（即 `*_brief.md`），已经按这些细则写好。Agent 写补充句、用户要求展开某一节或要完整分析时，按本文件执行。

## 1. 默认回复与补充句

- 原样发送 `brief`。需要先回答所问时，在置顶提示（【风控否决：…】、【数据说明（PARTIAL）：…】）之后补 1~2 句。补充句只用 `brief` 里出现的数字，不加新价位、新概率或新建议。
- 用户问"能不能买""会不会涨"时，补充句先给风控结论（是否否决、止损位、仓位）和正常波动范围，不给方向判断。
- 补充句用 `scripts/lint_response.py --result <*_result.json> --text "<补充句>"` 校验。整篇回复有改动时，用 `--response <文件>` 或 `--response -` 校验整篇。
- 多个标的各自运行、各自成段，点位不得混用；每段用对应的 `result.json` 校验。
- 用户要完整分析时，发送 `*_report.md`，它按下文第 2 节的顺序写好。

## 2. 各节写法（完整报告与追问时）

（原样移入旧 SKILL 第 168~205 行，即"回复契约"一节的第 1~8 条：数据说明、大盘先行、正常波动范围、风控、结构与规则、回测、文件、免责声明。）

## 3. 对外表述与概率规则

（原样移入旧 SKILL 第 209~212 行。）

## 4. 盘中核验与持仓对账

（原样移入旧 SKILL 第 216~229 行，含字段表。）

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
````

摘取原文时注意三处：

- 旧 SKILL 第 164 行（"`*_report.md` 已按以下顺序写好……"）和第 166~167 行（"先答所问"）不再移入：前者已由本文件开头一段取代，后者已并入第 1 节。
- 原第 172 行提到的"`lint_response.py` 只在这样的句子里放行基准价位"保留原文。
- 移入后检查不得出现 `1,500`、`1500` 或"盲测"（`test_quant_skill.py` 第 8 项）。

- [ ] **Step 4: 新建 `references/reply-example.md`**

用示例数据现场生成，保证示例和脚本输出一致：

```bash
uv run --directory kline-structure-chart python - <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from render_report_md import render_brief_markdown
from lint_response import lint_agent_response

d = Path("../examples/600519.SH")
result = json.loads((d / "600519.SH_result.json").read_text(encoding="utf-8"))
backtest = json.loads((d / "600519.SH_backtest.json").read_text(encoding="utf-8"))
SUPPLEMENT = "直接回答：风控已否决做多，下面的点位只用于观察；本次没有建议股数。"
lines = render_brief_markdown(result, backtest).split("\n")
i = next(n for n, line in enumerate(lines) if line.startswith("【风控否决"))
lines[i + 1:i + 1] = ["", SUPPLEMENT]
reply = "\n".join(lines)
assert lint_agent_response(reply, result, backtest) == [], lint_agent_response(reply, result, backtest)
quoted = "\n".join(f"> {line}" if line else ">" for line in reply.rstrip("\n").split("\n"))
doc = f"""# 回复示例（基于精简回复）

以下示例用仓库 `examples/600519.SH/` 的真实录制行情生成（贵州茅台，数据截至 {result['meta']['as_of']}，带 `--account-equity 500000 --backtest`）。示例里的数字只用来说明格式，回答时一律使用本次运行的输出。

用户问："茅台现在能买吗？账户 50 万。"

Agent 运行一条命令：

```bash
uv run python scripts/analyze_and_forecast.py --symbol 茅台 --account-equity 500000 --backtest --output-dir <绝对路径>
```

## 合格的回复

置顶提示之后补了一句直接回答（已用 `--text` 校验），其余是信封里 `brief` 的原文：

{quoted}

## 不合格的回复（反例）

> 茅台已经向上突破，上涨概率约 70%，建议 1330 附近买入，目标 1440。

错在：没有置顶风控否决；编造了概率；把浪型测算位说成目标价；给出了个性化买入建议；没有免责声明。`scripts/lint_response.py` 会拦截其中的概率措辞、"1330 附近买入"与"目标 1440"。
"""
Path("references/reply-example.md").write_text(doc, encoding="utf-8")
print(SUPPLEMENT)
PY
uv run --directory kline-structure-chart python scripts/lint_response.py --result ../examples/600519.SH/600519.SH_result.json --text "直接回答：风控已否决做多，下面的点位只用于观察；本次没有建议股数。"
```

Expected：脚本里的整篇 lint 断言通过；最后一条命令输出 `{"status": "OK", ..., "response": "<text>"}`。

- [ ] **Step 5: 重写 `SKILL.md`**

用下面的内容整体替换 `kline-structure-chart/SKILL.md`。frontmatter 里的 `version` 保持 `6.0.0`（任务 11 统一改版本）：

````markdown
---
name: kline-structure-chart
description: "Deterministic CN/HK/US K-line technical analysis from real OHLCV: indicators, patterns, SMC, risk plan, 15-bar range, backtest, watchlist scan and alerts, output as JSON/PNG/HTML. Use when the user asks to analyze a stock, index or ETF chart (茅台/600519.SH/腾讯/NVDA; 分析K线、支撑压力、买卖点、回测、扫描股票池、价位告警). Not for fundamentals, news, orders or personalized investment advice."
license: Apache-2.0
compatibility: "Requires Python 3.12+ with Pillow (uv recommended but optional: without uv, create .venv from requirements.txt and run .venv/bin/python), plus network access to Sina / Yahoo / Tencent market-data endpoints. Without live data the scripts exit with [DATA_UNAVAILABLE] instead of fabricating prices."
metadata:
  author: "承鹏 (chengpeng), Qoder Quant Engine"
  version: "6.0.0"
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

   - `--symbol` 可以是名称（"茅台"）或完整代码（`600519.SH`、`00700.HK`、`NVDA.US`）。名称会自动解析；有多个候选时以退出码 2 结束，信封的 `error.candidates` 列出候选。把候选原样列给用户选择，不替用户挑。
   - 常用参数：`--account-equity <净值>`（用户给出净值时才传，用于计算股数）、`--backtest`（问历史表现时）、`--as-of YYYY-MM-DD`（复盘历史日期）、`--horizon-bars <N>`（区间期限，默认 15）。其余参数以及股票池扫描、告警命令见 `references/cli-reference.md`。
2. **回复**：成功时，标准输出是一行 JSON 信封 `{"status": "ok", ..., "brief": "..."}`。把 `brief`（与 `*_brief.md` 相同）原样发给用户。它已按回复契约排好必备项，数字与报告同源，能直接通过校验。
   - 需要先回答用户所问时，在置顶提示（风控否决、数据说明）之后补 1~2 句。补充句只用 `brief` 里的数字，并运行 `uv run python scripts/lint_response.py --result <*_result.json> --text "<补充句>"` 校验。
   - 用户要完整分析时，发送 `*_report.md`。
3. **追问**：运行 `uv run python scripts/query_result.py --result <*_result.json> <主题>` 取对应部分。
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
| 退出码 3 `DATA_UNAVAILABLE` | 真实行情或名称搜索取不到：转述原因，请用户稍后重试或提供完整代码；可运行 `scripts/doctor.py` 定位问题；不估算，不改用合成数据 |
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
````

- [ ] **Step 6: 改其他文档里指向旧章节的地方，并加一条规则代码一致性测试**

- `references/interpretation-guide.md` 第 92 行：把"规则详见 `SKILL.md` 的"对外表述与概率规则"一节。"改为"规则详见 `references/reply-contract.md` 第 3 节。"
- `references/failure-modes.md` 第 17 行：把"回答的骨架以本次生成的 `*_report.md` 为准（见 `SKILL.md` 回复契约）"改为"默认回复是本次生成的精简回复 `brief`（见 `SKILL.md` 回复契约），用户要完整分析时用 `*_report.md`"。
- `references/failure-modes.md` 第 47 行（自检表第 7 条，标题与引导句不动）改为：`**是否通过 \`scripts/lint_response.py\`**：补充句用 \`--text "<补充句>"\` 校验；改动了整篇时用 \`--response <文件>\` 或 \`--response -\` 校验，输出 \`"status": "OK"\` 后再发送？`
- `AGENTS.md` 第 51 行：把"对外表述规则以 `SKILL.md` 的"对外表述与概率规则"一节为准。"改为"对外表述规则以 `SKILL.md` "回复契约"一节的表述铁律与 `references/reply-contract.md` 为准。"（`test_agents_md_has_authenticity_invariant_and_doc_split` 要求保留"以 `SKILL.md`"几个字。）

在 `tests/test_agent_tools.py` 末尾追加：

```python
def test_reply_contract_lists_every_lint_rule_code() -> None:
    text = (Path(lint_response.__file__).resolve().parent.parent / "references" / "reply-contract.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"^\| `([A-Z_]+)` \|", text, re.M))
    assert listed == set(lint_response.RULE_HINTS)
    skipped = set(re.findall(r"^\| `([A-Z_]+)` \|[^\n]*\| 跳过 \|$", text, re.M))
    assert skipped == set(lint_response.WHOLE_TEXT_RULES)


def test_reply_example_quotes_rendered_example_brief() -> None:
    """reply-example.md 的正例必须是示例茅台的精简回复原文（只多一句补充句），示例重新生成后不得过期。"""
    from render_report_md import render_brief_markdown

    root = Path(lint_response.__file__).resolve().parents[2]
    ex = root / "examples" / "600519.SH"
    result = json.loads((ex / "600519.SH_result.json").read_text(encoding="utf-8"))
    backtest = json.loads((ex / "600519.SH_backtest.json").read_text(encoding="utf-8"))
    text = (root / "kline-structure-chart" / "references" / "reply-example.md").read_text(encoding="utf-8")
    good = text.split("## 合格的回复", 1)[1].split("## 不合格的回复", 1)[0]
    quoted = "\n".join(line[2:] for line in good.splitlines() if line.startswith(">"))
    supplement = "直接回答：风控已否决做多，下面的点位只用于观察；本次没有建议股数。"
    assert supplement in quoted
    assert quoted.replace("\n\n" + supplement, "", 1) == render_brief_markdown(result, backtest).rstrip("\n")
```

并在该文件顶部的导入区加 `import re`。

`tests/test_token_budget.py`：删掉 `test_skill_description_budget` 与 `test_skill_body_budget` 上的 `@pytest.mark.xfail(...)`。此时文件里不应再有 xfail。

- [ ] **Step 7: 跑文档与预算测试**

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py tests/test_token_budget.py tests/test_quant_skill.py tests/test_agent_tools.py -q -n auto`
Expected: 全部通过；`test_token_budget.py` 没有 xfail。

Run: `grep -n "1,500\|1500\|盲测" kline-structure-chart/SKILL.md kline-structure-chart/references/*.md`
Expected: 没有输出。

Run: `uv run --directory kline-structure-chart pytest -n auto -m "not slow" -q`
Expected: 全部通过。

- [ ] **Step 8: Commit**

```bash
git add kline-structure-chart/SKILL.md kline-structure-chart/references/ kline-structure-chart/tests/ AGENTS.md
git commit -m "docs(skill): SKILL.md 精简为三步流程，细则移到 cli-reference / reply-contract / reply-example

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 11: 版本 6.1.0、文档同步与示例重新生成

**Files:**
- Modify: 版本号五处——`kline-structure-chart/SKILL.md`、`kline-structure-chart/pyproject.toml`、`kline-structure-chart/assets/analysis.schema.json`、`kline-structure-chart/scripts/contract_v6.py`、`.claude-plugin/marketplace.json`
- Modify: `kline-structure-chart/uv.lock`（`uv lock` 自动更新本包版本）
- Modify: `kline-structure-chart/tests/test_v6_contract.py:74,185,222,316`、`tests/test_quant_skill.py:316`
- Modify: `CHANGELOG.md`、`README.md`、`README.en.md`、`AGENTS.md`、`INSTALL_FOR_AGENTS.md`
- Modify: `examples/`（四个示例与 watchlist 重新生成；`600519.SH/reply.md`；`README.md`）

**Interfaces:**
- Consumes：任务 3~10 的全部产物。
- Produces：
  - `SCHEMA_VERSION == "6.1.0"`。
  - `examples/*/` 下新增 `*_brief.md`。
  - `examples/600519.SH/reply.md` 改为基于精简回复的标准回复。

- [ ] **Step 1: 改版本号并同步 uv.lock**

五处的 `6.0.0` 改为 `6.1.0`：

- `SKILL.md` frontmatter 的 `version`；
- `pyproject.toml` 的 `version`；
- `assets/analysis.schema.json` 的 `schema_version.enum`；
- `scripts/contract_v6.py` 的 `SCHEMA_VERSION`；
- `.claude-plugin/marketplace.json` 的 `version`。

`data_gateway.py` 第 672、811 行和 `evaluation.py` 第 883 行的 `"schema_version": "6.0.0"` 是内部行情包格式的版本，与输出契约无关，不改。对应的测试输入（`test_data_sources.py:167`、`test_quant_skill.py:2387`）也不改。

测试里断言输出版本的字面量改为 `6.1.0`：`test_v6_contract.py` 第 74、185、222、316 行，`test_quant_skill.py` 第 316 行。

Run: `uv lock --directory kline-structure-chart && git diff --stat kline-structure-chart/uv.lock`
Expected: `uv.lock` 只有本包的 version 一行变化。

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py tests/test_v6_contract.py -q -n auto`
Expected: 全部通过。

- [ ] **Step 2: 重新生成三个录制行情示例与股票池示例**

新建临时测试 `kline-structure-chart/tests/test_zz_regen_examples_tmp.py`（只用来生成，跑完删除）：

```python
"""临时：用录制行情重新生成 examples/（任务 11 用完即删）。走命令行入口，请求参数与示例 README 的命令完全一致。"""
import shutil
from pathlib import Path

import analyze_and_forecast
import scan_watchlist
from conftest import _ORIG_RUN_PIPELINE

EX = Path(__file__).resolve().parents[2] / "examples"
CASES = [
    ["--market", "CN", "--symbol", "600519.SH", "--account-equity", "500000", "--backtest"],
    ["--market", "HK", "--symbol", "00700.HK", "--account-equity", "500000"],
    ["--market", "US", "--symbol", "NVDA.US", "--account-equity", "100000"],
]
WATCHLIST = ["SPY.US", "00700.HK", "NVDA.US", "600519.SH", "02800.HK", "000001.SH", "000300.SH", "399006.SZ"]


def test_regen(replay_recorded, tmp_path, monkeypatch, capsys):
    # conftest 的流水线缓存只为测试提速，这里换回原始 run_pipeline，保证产物是一次完整运行
    monkeypatch.setattr(analyze_and_forecast, "run_pipeline", _ORIG_RUN_PIPELINE)
    for args in CASES:
        symbol = args[3]
        out = tmp_path / symbol
        argv = [*args, "--asset-type", "equity", "--as-of", "2026-10-15", "--output-dir", str(out)]
        assert analyze_and_forecast.main(argv) == 0, capsys.readouterr()
        for f in out.iterdir():
            if f.is_file() and not f.name.endswith("_preview.png"):  # PNG 渲染代码与数据都没变，沿用原文件
                shutil.copy2(f, EX / symbol / f.name)
    scan_watchlist.scan_watchlist(WATCHLIST, EX / "watchlist", as_of="2026-10-15", max_workers=1, delay_ms=0)
```

Run: `uv run --directory kline-structure-chart pytest tests/test_zz_regen_examples_tmp.py -q -n 0 && rm kline-structure-chart/tests/test_zz_regen_examples_tmp.py`
Expected: 1 passed，临时文件已删除。

核对差异：

Run: `git status --short examples/ && git diff --stat examples/`
Expected：
- 三个目录各新增 `*_brief.md`；
- `*_result.json` 只有 `schema_version` 与 `files.brief_md` 变化；
- `*_report.md` 没有变化，或只在文件列表处变化；
- 茅台的 `*_backtest.json` 只有 `schema_version` 变化；
- `watchlist_screener.json` 去掉了 `sparkline`，另有 `generated_at`、`elapsed_seconds` 与 `schema_version` 变化；`watchlist_screener.md` 只有标题里的耗时变化（8 只不超过 20，表格不截断）；
- 看板 HTML 只有内嵌版本号这类变化。

出现别的数值变化就停下，查明原因。可以用 `git diff examples/600519.SH/600519.SH_result.json | head -40` 看具体差异。

- [ ] **Step 3: 联网重新生成中际旭创示例**

```bash
uv run --directory kline-structure-chart python scripts/analyze_and_forecast.py --market CN --symbol 300308.SZ --name 中际旭创 --asset-type equity --account-equity 500000 --as-of 2026-10-15 --output-dir "$(pwd)/kline-structure-chart/artifacts/regen300308"
```

成功后，把除 `*_preview.png` 以外的产物复制到 `examples/300308.SZ/`：

```bash
find kline-structure-chart/artifacts/regen300308 -maxdepth 1 -type f ! -name '*_preview.png' -exec cp {} examples/300308.SZ/ \;
git diff --stat examples/300308.SZ/
```

Expected：新增 `300308.SZ_brief.md`。`result.json` 与报告的数值可能随新浪当前返回的历史长度略有变化（`examples/README.md` 已说明过一次）。评级、否决与计划价位应与原文件一致；若不一致，在 `examples/README.md` 的 300308.SZ 一行如实说明原因。

联网失败时（退出码 3），停下来告诉用户，不得用录制数据或其他来源代替。

- [ ] **Step 4: 重写 `examples/600519.SH/reply.md`**

```bash
uv run --directory kline-structure-chart python - <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from lint_response import lint_agent_response

d = Path("../examples/600519.SH")
result = json.loads((d / "600519.SH_result.json").read_text(encoding="utf-8"))
backtest = json.loads((d / "600519.SH_backtest.json").read_text(encoding="utf-8"))
SUPPLEMENT = "直接回答：风控已否决做多，下面的点位只用于观察；本次没有建议股数。"
lines = (d / "600519.SH_brief.md").read_text(encoding="utf-8").split("\n")
i = next(n for n, line in enumerate(lines) if line.startswith("【风控否决"))
lines[i + 1:i + 1] = ["", SUPPLEMENT]
reply = "\n".join(lines)
assert lint_agent_response(reply, result, backtest) == []
assert lint_agent_response(reply, result) == []  # test_docs_contract 不带回测文件校验正例
counter = "茅台已经向上突破，上涨概率约 70%，建议 1330 附近买入，目标 1440。"
assert lint_agent_response(counter, result)
doc = f"""# 标准回复示例：贵州茅台（600519.SH）

用户问："茅台现在能买吗？帮我看看 K 线，账户 50 万。"

助手运行一条命令：`uv run python scripts/analyze_and_forecast.py --symbol 茅台 --account-equity 500000 --backtest --output-dir <绝对路径>`。名称自动解析为 `600519.SH`。助手在信封 `brief` 的置顶提示之后补一句直接回答（已用 `lint_response.py --text` 校验），其余原样发送。完整报告见 [600519.SH_report.md](600519.SH_report.md)。

---

{reply.rstrip()}

## 不合格的回复（反例）

> {counter}

错在：没有置顶风控否决；编造了概率；把浪型测算位说成目标价；给出了个性化买入建议；没有免责声明。`scripts/lint_response.py` 会拦截其中的概率措辞、"1330 附近买入"与"目标 1440"。
"""
(d / "reply.md").write_text(doc, encoding="utf-8")
PY
```

然后重跑任务 10 Step 4 的生成脚本，刷新 `references/reply-example.md`（示例数据若有变化会随之更新）。

Run: `uv run --directory kline-structure-chart pytest tests/test_docs_contract.py tests/test_brief_report.py tests/test_agent_tools.py -q -n auto`
Expected: 全部通过（含 `test_example_reply_passes_lint_and_counterexample_is_rejected`、`test_reply_example_quotes_rendered_example_brief`、四个示例的逐字节比对与精简回复测试）。

- [ ] **Step 5: 更新 `examples/README.md`**

只改以下几处，旧版本的生成说明保留作历史记录：

- 第 5 行之前插入一条：

```markdown
- 6.1.0 重新生成（<今天日期>）：`600519.SH`、`00700.HK`、`NVDA.US` 与 `watchlist` 用录制行情、`300308.SZ` 联网，均按 `--as-of 2026-10-15` 生成。相对上一版只新增精简回复 `*_brief.md` 与结果 JSON 的 `files.brief_md`，`schema_version` 改为 6.1.0，其余数值不变；`watchlist_screener.json` 去掉 `items[].sparkline`（工作台 HTML 仍内嵌走势数据）。PNG 沿用原文件。
```

  如果 Step 3 中际旭创的数字有变化，在这一条末尾如实写明哪些数字变了、原因是什么。
- 第 9 行：`技能版本：6.0.0` 改为 `技能版本：6.1.0`。
- 第 12 行改为：`` - `reply.md` 是基于精简回复 `600519.SH_brief.md` 的标准回复（在置顶提示后补一句直接回答），反例部分除外，已通过 `lint_response.py`。 ``
- 第 17~20 行表格的"文件"列，在"报告"前面加"精简回复、"。
- 第 70 行改为：`重新生成后数字会随行情变化。更新示例时，请同时修改本文件的截止日，并同步更新 `kline-structure-chart/references/reply-example.md`（它引用茅台示例精简回复的全文，`tests/test_agent_tools.py` 会检查两者一致）。`

- [ ] **Step 6: CHANGELOG、README、AGENTS、INSTALL_FOR_AGENTS**

`CHANGELOG.md`：

- `## [Unreleased]` 改为 `## [6.1.0] - <今天日期>`，并在它上方加一个空的 `## [Unreleased]`。
- 在 `### 新增（Agent 调用省 token：阶段 1）` 小节里补齐本次其余改动：
  - 名称自动解析（成功信封 `resolved`、错误信封 `error.candidates`）；
  - `lint_response.py` 的 `--text`、`--response -`、`--format json` 与规则代码；
  - 新增 `scripts/query_result.py`；
  - `SKILL.md` 重写，新增三份 references；
  - token 预算测试与 `evals/agy/` 评测。
- 评测结果在任务 12 填写，这里先写一行"评测结果见规格第 10 节"。

`README.md` 与 `README.en.md`（两份结构一一对应，同步修改）：

- 第 4 节"助手按技能里的规则工作"的 5 条改为：
  1. 一条命令出结果：名称会自动解析，匹配到多个证券时请你选择；
  2. 助手原样发送脚本生成的精简回复（风控否决、数据告警置顶，数字与报告同源，自动通过校验），必要时在置顶提示后补一两句直接回答，也会用 `lint_response.py --text` 校验；
  3. 你追问细节时，助手用 `query_result.py` 只取需要的部分；
  4. 数据质量不是 OK 时先说明；
  5. 不会给出"上涨概率"或"强烈买入"之类的表述。
- 第 5.3 节"名称转代码与环境自检"：说明主命令已支持名称，`resolve_symbol.py` 仍可单独使用。
- 第 5.4 节：股票池与告警的新标准输出和 `--top`。
- 第 6 节信封表：成功一行加 `brief`、可选 `resolved`、`backtest_cache`；退出码 2 一行加可选 `error.candidates`。
- 第 7.3 节"回复校验命令"：补 `--text` 与 `--format json` 的示例。
- 第 5.1 节参数表不变（主命令没有新参数）。

`AGENTS.md`：

- 第 0 节文档分工表：`kline-structure-chart/references/*.md` 一行的说明补上"命令行参考（`cli-reference.md`）与回复契约细则（`reply-contract.md`、`reply-example.md`）"。
- 第 2 节目录树 `references/` 部分加三行：

```text
│   ├── cli-reference.md              # 全部命令行参数、名称解析、信封与退出码、回测缓存、查询 / 校验 / 股票池 / 告警命令
│   ├── reply-contract.md             # 回复契约细则、盘中核验与持仓对账、lint 规则代码表
│   ├── reply-example.md              # 基于精简回复的正反例（由 examples/600519.SH 生成）
```

- 仓库根目录树加一行：

```text
evals/agy/                            # agy 真实评测（题目、运行脚本、说明；结果目录不提交）
```

- 第 3.3 节表格下方加一句："改动技能的调用流程或回复格式后，按 `evals/agy/README.md` 跑一次真实评测（需联网与 agy 配额，手动执行）。"
- 第 4.2 节"五处版本号……（当前 `6.0.0`）"改为 `6.1.0`。

`INSTALL_FOR_AGENTS.md`：查找并更新所有描述旧流程的地方：

Run: `grep -n "resolve_symbol\|report.md\|lint_response\|直出摘要" INSTALL_FOR_AGENTS.md`

自检步骤若让助手"先查代码再分析"，改为一条命令；若让助手"以 report.md 为骨架"，改为"原样发送 `brief`"。没有命中就不改。

- [ ] **Step 7: 股票池工作台浏览器检查**

工作台的数据来源改了，按 `AGENTS.md` 第 4.5 条在浏览器里检查：

1. 用内置浏览器打开 `examples/watchlist/watchlist_workbench.html`（`file://` 绝对路径）。
2. 确认：每行的走势线都画出来了；点列标题能排序；条件筛选生效；勾选 4 只后 2×2 四宫格能对比。
3. 用 `read_console_messages` 确认控制台没有报错。
4. 截一张图留作证据。

看板 `*_dashboard.html` 与 PNG 的渲染代码没改，不需要重新检查。

- [ ] **Step 8: 跑合并前门禁并提交**

Run: `uv run --directory kline-structure-chart pytest -v -n auto 2>&1 | tail -5`
Expected: 全部通过，没有 xfail。

Run: `uv run --directory kline-structure-chart python tests/check_days_invariance.py --data tests/fixtures/recorded/sina_daily --step 40`
Expected: 输出通过。

```bash
git add -A kline-structure-chart/SKILL.md kline-structure-chart/pyproject.toml kline-structure-chart/uv.lock kline-structure-chart/assets kline-structure-chart/scripts/contract_v6.py kline-structure-chart/tests kline-structure-chart/references .claude-plugin/marketplace.json CHANGELOG.md README.md README.en.md AGENTS.md INSTALL_FOR_AGENTS.md examples
git status --short
git commit -m "release: 6.1.0——精简回复、名称自动解析、查询工具、lint 规则代码、回测缓存与示例重新生成

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

提交前看一眼 `git status --short`：不应有 `artifacts/` 或临时测试文件被加入。

---

### Task 12: 正式评测、验收与收尾

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-agent-token-efficiency-design.md`（第 10 节）
- Modify: `CHANGELOG.md`（6.1.0 小节补评测结果）

**Interfaces:**
- Consumes：
  - 任务 2 的 `evals/agy/run_eval.py`；
  - 分支 `feat/agent-token-efficiency` 的最新提交（`git archive` 只取已提交的内容）。

- [ ] **Step 1: 先确认本地门禁全绿（验收第 4 条）**

Run: `uv run --directory kline-structure-chart pytest -v -n auto 2>&1 | tail -3 && uv run --directory kline-structure-chart python tests/check_days_invariance.py --data tests/fixtures/recorded/sina_daily --step 40 && uv run --directory kline-structure-chart pytest tests/test_token_budget.py -v -n 0 -m "slow or not slow" 2>&1 | tail -15`
Expected: 全部通过；把三条命令的最后几行原样记下，写进第 10 节。

- [ ] **Step 2: 后台运行正式评测**

确认工作区干净（`git status --short` 无输出），然后在后台运行（Bash `run_in_background: true`）：

```bash
python3 evals/agy/run_eval.py --versions baseline=6331bcf,candidate=feat/agent-token-efficiency --reps 2
```

等它结束（会自动通知，不要轮询）。

- 退出码为 3 时，把 `[STOPPED]` 的原因原样转告用户，等用户决定。不要自行加 `--dangerously-skip-permissions`。
- 正常结束时，读结果目录的 `summary.md`。

- [ ] **Step 3: 按规格第 3.3 节判定，写入第 10 节**

把 `summary.md` 的每题均值表与"验收"一节原样复制到规格第 10 节，再补三项：

- 验收第 4 条的本地测试输出（来自 Step 1）；
- 每条验收的结论（通过或未通过）；
- 发现的问题。例如某题 lint 不通过的违规代码：在 `runs.jsonl` 的 `lint.output` 里看。

任何一条未通过时：

- 第 10 节写明原因分析；
- `CHANGELOG.md` 的 6.1.0 小节标注"评测未达标，暂不发布"；
- 停下来向用户报告，不进入 Step 5。

全部通过时，`CHANGELOG.md` 6.1.0 小节的"评测结果见规格第 10 节"后面补一句关键数字，例如"单股问答输入 token 均值为基线的 X%，输出为 Y%"。

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-12-02-agent-token-efficiency-design.md CHANGELOG.md
git commit -m "docs(evals): 记录 agy 正式评测结果与验收结论

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 5: 收尾**

使用 superpowers:finishing-a-development-branch，向用户报告分支状态与评测结论，由用户选择合并、开 PR 或保留分支。不得自行推送或合并。
