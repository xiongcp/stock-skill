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
