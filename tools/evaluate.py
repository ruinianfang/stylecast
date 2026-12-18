"""Compare all transfer levels against the same strict reference for each direction."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stylecast as sw  # noqa: E402
from examples.run import CASES, voice_examples  # noqa: E402

LEVELS = (0, 20, 55, 80, 100)


def evaluate(work, case, ref, draft, reverse):
    profile = sw.learn(ref)
    evaluator = sw.plan(profile, draft, strength=100)
    scores, hits = [], []
    for n in LEVELS:
        path = work / f"candidate-{case}-{int(reverse)}-{n}{draft.suffix}"
        result = sw.apply(
            sw.plan(profile, draft, strength=n),
            draft,
            path,
            references=ref,
            require_references=True,
        )
        if not result["passed"] or not result["invariant_equal"]:
            raise RuntimeError(f"Automatic transfer failed at {case} {n}")
        tested = sw.check(
            evaluator,
            path,
            target=draft,
            references=ref,
            require_invariant=True,
            require_references=True,
        )
        if not tested["passed"] or tested["guard"]["overlap"] != "clear":
            raise RuntimeError(f"Output guard failed at {case} {n}")
        if n == 0 and path.read_bytes() != draft.read_bytes():
            raise RuntimeError(f"Off mode changed {case}")
        scores.append(tested["style"]["score"])
        hits.append(tested["style"]["met"])
    return {
        "case": case,
        "direction": "reverse" if reverse else "forward",
        "scores": scores,
        "exact_hits": hits,
        "rules": len(evaluator["rules"]),
        "nondecreasing": scores == sorted(scores),
        "improved": scores[-1] > scores[0],
    }


def measure():
    rows = []
    folder = ROOT / "out"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        for name, rel in CASES.items():
            draft = ROOT / "examples" / rel
            ref = draft.with_name(draft.name.replace("draft", "reference", 1))
            rows.append(evaluate(Path(temp), name, ref, draft, False))
            rows.append(evaluate(Path(temp), name, draft, ref, True))
    voices = [
        {
            "level": level,
            "file": path.name,
            "assigned_hits": assigned["style"]["met"],
            "assigned_count": assigned["style"]["total"],
            "strict_hits": strict["style"]["met"],
            "strict_count": strict["style"]["total"],
            "strict_score": strict["style"]["score"],
        }
        for level, path, assigned, strict in voice_examples()
    ]
    return {
        "version": sw.__version__,
        "levels": list(LEVELS),
        "cases": rows,
        "agent_examples": voices,
    }


def render(report):
    rows = report["cases"]
    n = len(rows)
    checks = len(LEVELS) * n
    example = next(r for r in rows if r["case"] == "ui" and r["direction"] == "forward")
    lines = [
        "# 同一参照下的强度测试",
        "",
        '用 `python tools/evaluate.py` 复现。需要 `pip install ".[all]"`。用 `--check` 核对当前结果是否与此表一致。',
        "",
        f"取 {n // 2} 对随仓库提供的材料。每对先按示例方向迁移，再交换参考和目标。每个方向都从未改写的目标开始，独立运行五个强度。",
        f"验收始终使用该方向的 **100 档计划**。例如，网页的 20 档和 80 档用相同的 {example['rules']} 条规则比较。这样可以单独观察向参考靠近的程度。",
        "",
        f"本次 {checks} 个输出都通过了对应的内容保持检查和连续文本复用检查。{n} 个 0 档输出都与原稿逐字节相同。",
        f"在 {n} 组强度序列中，{sum(r['nondecreasing'] for r in rows)} 组分数没有随强度升高而下降，{sum(r['improved'] for r in rows)} 组的 100 档高于 0 档。",
        "",
        "| 样本 | 方向 | 0 | 20 | 55 | 80 | 100 | 100 档精确命中 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        direction = "正向" if row["direction"] == "forward" else "反向"
        numbers = " | ".join(f"{x:.2f}" for x in row["scores"])
        lines.append(
            f"| {row['case']} | {direction} | {numbers} | {row['exact_hits'][-1]} / {row['rules']} |"
        )
    lines.extend(
        [
            "",
            "## 单独比较四份写作改稿",
            "",
            "四份改稿来自同一篇换书通知。每份都核对了活动时间、地点、携书上限、登记、等量交换和未换出图书的去向。运行脚本会重新检查必需词、禁用词和原文重合。对应档位的规则命中数反映本次目标，右侧两列用相同的严格计划比较。",
            "",
            "| 改稿 | 本档命中 | 严格计划命中 | 严格计划得分 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for v in report["agent_examples"]:
        lines.append(
            f"| [{v['level']} 档](../examples/writing/{v['file']}) | "
            f"{v['assigned_hits']} / {v['assigned_count']} | "
            f"{v['strict_hits']} / {v['strict_count']} | {v['strict_score']:.2f} |"
        )
    lines.extend(
        [
            "",
            "严格档的第三段仍比参考更长，需要交代登记和换书规则。这里优先保留信息。改稿是随仓库提供的固定示例，重跑脚本只做复评，无法用四篇成稿估计新任务的成功率。",
            "",
            "## 怎么看这些结果",
            "",
            f"- 这些是 {n // 2} 对合成示例的回归测试。交换方向和改变强度没有增加独立样本。分数由同一套特征计算，未包含人工相似度盲评。",
            "- 0 档仍可有得分。两份文档原来就可能有相同的层级、标题数或字体。达到 100 分只表示测量到的规则完全匹配。",
            "- 网页原稿有单独的页眉，参考页没有。严格档会保留这部分内容，报告会将区域顺序列为待复核项。",
            "- 代码引号、列表符号等特征会跳变，达到启用点后可能出现平台。自动写作只重新分段，无法凭空形成同样的语气。四份 Agent 改稿未计入前面的自动迁移表。",
            "- 分数的计算方式和内容检查范围见 [实现原理](design.md)。机器可读结果见 [evaluation.json](evaluation.json)。",
        ]
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    check = cli.parse_args().check
    report = measure()
    for name, content in (
        ("evaluation.json", json.dumps(report, indent=2) + "\n"),
        ("evaluation.md", render(report)),
    ):
        path = ROOT / "docs" / name
        if check:
            if path.read_text("utf-8") != content:
                raise SystemExit(f"Update {name} by running python tools/evaluate.py")
        else:
            path.write_bytes(content.encode("utf-8"))
    print(f"Checked {len(report['cases']) * len(LEVELS)} transfers")
