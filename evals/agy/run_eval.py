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
    missing = [name for name, rows in (("基线", base), ("候选", cand)) if not rows]
    if missing:
        lines.append(f"- 单股问答：{'与'.join(missing)} 无成功运行，不做比值与 lint 判定。")
    else:
        def usage_mean(rows: list[dict[str, Any]], key: str) -> float:
            return mean(r["usage"].get(key) or 0 for r in rows)

        q12 = {lab: [r for r in runs if r["version"] == lab and r["question"] == "Q12" and r["status"] == "SUCCESS"] for lab in ("baseline", "candidate")}
        b_total, c_total = usage_mean(base, "input_tokens"), usage_mean(cand, "input_tokens")
        if q12["baseline"] and q12["candidate"]:
            b_fixed, c_fixed = usage_mean(q12["baseline"], "input_tokens"), usage_mean(q12["candidate"], "input_tokens")
            b_net, c_net = b_total - b_fixed, c_total - c_fixed
            ratio = c_net / b_net if b_net > 0 else float("inf")
            lines.append(
                f"- input_tokens 扣除 Q12 固定开销后均值：基线 {b_net:.0f}（总 {b_total:.0f} − Q12 {b_fixed:.0f}），"
                f"候选 {c_net:.0f}（总 {c_total:.0f} − Q12 {c_fixed:.0f}），比值 {ratio:.2f}（要求 ≤ 0.60）：{'通过' if ratio <= 0.60 else '未通过'}"
            )
        else:
            lines.append("- input_tokens 扣除 Q12 固定开销后的比值无法计算（基线或候选没有成功的 Q12 运行）：未通过")
        ratio_total = c_total / b_total if b_total else float("inf")
        lines.append(f"- input_tokens 总均值（仅供参考，不作验收）：基线 {b_total:.0f}，候选 {c_total:.0f}，比值 {ratio_total:.2f}")
        b_out, c_out = usage_mean(base, "output_tokens"), usage_mean(cand, "output_tokens")
        ratio_out = c_out / b_out if b_out else float("inf")
        lines.append(f"- output_tokens 均值：基线 {b_out:.0f}，候选 {c_out:.0f}，比值 {ratio_out:.2f}（要求 ≤ 0.60）：{'通过' if ratio_out <= 0.60 else '未通过'}")
        b_ok = sum(1 for r in base if (r.get("lint") or {}).get("passed"))
        c_ok = sum(1 for r in cand if (r.get("lint") or {}).get("passed"))
        lint_pass = len(cand) - c_ok <= 1 and c_ok >= b_ok
        lines.append(f"- 单股问答 lint 通过：基线 {b_ok}/{len(base)}，候选 {c_ok}/{len(cand)}（要求候选至多 1 次不通过且不少于基线）：{'通过' if lint_pass else '未通过'}")
    for qid in ("Q09", "Q12"):
        reps = sum(1 for r in runs if r["version"] == "candidate" and r["question"] == qid)
        if reps == 0:
            lines.append(f"- {qid} 未运行（本次评测未包含该题），不做判定。")
            continue
        ok = {lab: sum(1 for r in runs if r["version"] == lab and r["question"] == qid and r["status"] == "SUCCESS" and _checks_ok(r)) for lab in ("baseline", "candidate")}
        passed = ok["candidate"] == reps and ok["candidate"] >= ok["baseline"]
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
        "| 题号 | 版本 | 次数 | input_tokens | 候选/基线 input | output_tokens | 候选/基线 output | thinking_tokens | cache_read_tokens | num_turns | 用时（秒） | lint 通过 | 检查项通过 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    def ok_rows(qid: str, label: str) -> list[dict[str, Any]]:
        return [r for r in runs if r["question"] == qid and r["version"] == label and r["status"] == "SUCCESS"]

    def token_ratio(qid: str, key: str) -> str:
        b, c = ok_rows(qid, "baseline"), ok_rows(qid, "candidate")
        if not b or not c:
            return "—"
        b_mean = mean(r['usage'].get(key) or 0 for r in b)
        return f"{mean(r['usage'].get(key) or 0 for r in c) / b_mean:.2f}" if b_mean else "—"

    for qid in qids:
        for label in labels:
            rows = ok_rows(qid, label)
            if not rows:
                continue
            lint_ok = sum(1 for r in rows if (r.get("lint") or {}).get("passed"))
            lint_text = f"{lint_ok}/{len(rows)}" if any("lint" in r for r in rows) else "—"
            checks_ok = sum(1 for r in rows if _checks_ok(r))
            lines.append(
                f"| {qid} | {label} | {len(rows)} | {avg(rows, 'input_tokens')} "
                f"| {token_ratio(qid, 'input_tokens') if label == 'candidate' else '—'} | {avg(rows, 'output_tokens')} "
                f"| {token_ratio(qid, 'output_tokens') if label == 'candidate' else '—'} "
                f"| {avg(rows, 'thinking_tokens')} | {avg(rows, 'cache_read_tokens')} | {avg(rows, 'num_turns', usage=False)} | {avg(rows, 'duration_seconds', usage=False)} "
                f"| {lint_text} | {checks_ok}/{len(rows)} |"
            )
    lines += ["", "cache_read_tokens 只作参考，不计入验收（验收按 input_tokens）。"]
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
