from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import Settings
from .service import get_paper_spec


METRIC_PATTERN = r"(?im)^\s*{name}\s*[:=]\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*$"


def _json_metric(output: str, name: str) -> float | None:
    pattern = re.compile(
        rf'"{re.escape(name)}"\s*:\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)',
        re.IGNORECASE,
    )
    matches = pattern.findall(output)
    if not matches:
        return None
    try:
        return float(matches[-1])
    except ValueError:
        return None


def extract_metrics(
    output: str,
    expected_metrics: dict[str, float],
    tolerances: dict[str, float],
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    for name, expected in expected_metrics.items():
        match = re.search(METRIC_PATTERN.format(name=re.escape(name)), output)
        observed = float(match.group(1)) if match else _json_metric(output, name)
        tolerance = float(tolerances.get(name, 0.0))
        passed = observed is not None and abs(observed - expected) <= tolerance
        observations.append(
            {
                "name": name,
                "observed_value": observed,
                "expected_value": expected,
                "tolerance": tolerance,
                "passed": passed,
            }
        )
    return observations


def render_report(task: dict[str, Any], paper_payload: dict[str, Any] | None = None) -> str:
    latest = task["runs"][-1] if task.get("runs") else None
    lines = [
        f"# 复现报告：{task['title']}",
        "",
        f"- 任务 ID：`{task['id']}`",
        f"- 发起人：{task.get('created_by_name') or '未记录'}"
        f"（`{task.get('created_by_open_id') or '未记录'}`）",
        f"- 当前状态：**{task['status']}**",
        f"- 飞书验收文档：{task.get('acceptance_doc_url') or '尚未生成'}",
        f"- 仓库：{task['repo_url']}",
        f"- Commit：`{task.get('commit_sha') or '未指定'}`",
        f"- 论文：{task.get('paper_url') or '未指定'}",
        "",
        "## 复现结论",
        "",
    ]
    if not latest:
        lines.append("尚未开始执行。")
    else:
        diagnosis = latest.get("diagnosis") or {}
        lines.extend(
            [
                diagnosis.get("summary", latest.get("failure_category") or "无诊断结论"),
                "",
                "## 执行信息",
                "",
                f"- 尝试次数：{latest['attempt']}",
                f"- 退出码：{latest.get('exit_code')}",
                f"- 耗时：{latest.get('duration_seconds')} 秒",
                f"- 失败分类：{latest.get('failure_category') or '无'}",
                f"- 诊断模式：{diagnosis.get('mode', 'unknown')}",
                f"- 置信度：{diagnosis.get('confidence', 'unknown')}",
                "",
                "## 指标对比",
                "",
                "| 指标 | 论文值 | 复现值 | 容差 | 结果 |",
                "|---|---:|---:|---:|---|",
            ]
        )
        if latest.get("metrics"):
            for metric in latest["metrics"]:
                observed = (
                    "未检测到"
                    if metric["observed_value"] is None
                    else f"{metric['observed_value']:.6g}"
                )
                lines.append(
                    f"| {metric['name']} | {metric['expected_value']:.6g} | "
                    f"{observed} | {metric['tolerance']:.6g} | "
                    f"{'通过' if metric['passed'] else '未通过'} |"
                )
        else:
            lines.append("| - | - | - | - | 无指标 |")
        if paper_payload:
            spec = paper_payload.get("spec") or {}
            requirements = spec.get("requirements") or []
            counts = {"verified": 0, "mismatch": 0, "unclear": 0, "unverified": 0}
            for requirement in requirements:
                status = requirement.get("status", "unverified")
                counts[status] = counts.get(status, 0) + 1
            lines.extend(
                [
                    "",
                    "## 论文-代码一致性",
                    "",
                    f"- 已核验：{counts['verified']} 项",
                    f"- 不一致：{counts['mismatch']} 项",
                    f"- 待确认：{counts['unclear']} 项",
                ]
            )
        lines.extend(["", "## 失败归因与证据", ""])
        if diagnosis.get("suggestions"):
            for suggestion in diagnosis["suggestions"]:
                lines.append(f"- {suggestion}")
        else:
            lines.append("- 无额外修复建议。")
        evidence = latest.get("evidence", [])
        if evidence:
            lines.extend(["", "### 证据片段", ""])
            for item in evidence[:8]:
                content = item["content"].strip()
                lines.extend(
                    [
                        f"#### {item['kind']} {item.get('locator') or ''}".strip(),
                        "",
                        "```text",
                        content[:3000],
                        "```",
                        "",
                    ]
                )
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "本报告由科研复刻Agent生成。自动诊断只基于本次执行证据，"
            "不能替代作者确认或完整科研评审。",
        ]
    )
    return "\n".join(lines)


def write_report(settings: Settings, task: dict[str, Any]) -> Path:
    path = settings.report_dir / f"{task['id']}.md"
    paper_payload = get_paper_spec(settings, task["id"])
    path.write_text(render_report(task, paper_payload), encoding="utf-8")
    return path
