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
