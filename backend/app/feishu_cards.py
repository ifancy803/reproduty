from __future__ import annotations

from typing import Any

from .config import Settings
from .utils import json_dumps


STATUS_LABELS = {
    "DRAFT": ("待确认", "yellow"),
    "QUEUED": ("排队中", "blue"),
    "PREPARING": ("准备中", "blue"),
    "RUNNING": ("执行中", "blue"),
    "EVALUATING": ("评估中", "blue"),
    "SUCCEEDED": ("已复现", "green"),
    "FAILED": ("未通过", "red"),
    "NEEDS_HUMAN": ("待人工", "orange"),
    "CANCELLED": ("已取消", "grey"),
}

STAGE_FLOW = [
    ("QUEUED", "受理"),
    ("RUNNING", "执行"),
    ("EVALUATING", "评估"),
    ("DONE", "归档"),
]

_STAGE_INDEX = {
    "DRAFT": 0,
    "QUEUED": 0,
    "PREPARING": 1,
    "RUNNING": 1,
    "EVALUATING": 2,
    "SUCCEEDED": 3,
    "FAILED": 3,
    "NEEDS_HUMAN": 3,
    "CANCELLED": 3,
}


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "未检测"
    if isinstance(value, (int, float)):
        return f"{value:.{digits}g}"
    return str(value)


def _label(task: dict[str, Any]) -> tuple[str, str]:
    return STATUS_LABELS.get(task["status"], (task["status"], "blue"))


def _latest_run(task: dict[str, Any]) -> dict[str, Any] | None:
    runs = task.get("runs") or []
    return runs[-1] if runs else None


def _stage_markdown(status: str) -> str:
    current = _STAGE_INDEX.get(status, 0)
    terminal = status in {"SUCCEEDED", "FAILED", "NEEDS_HUMAN", "CANCELLED"}
    parts: list[str] = []
    for index, (_, name) in enumerate(STAGE_FLOW):
        if terminal or index < current:
            parts.append(f"✅ {name}")
        elif index == current:
            parts.append(f"🔄 **{name}**")
        else:
            parts.append(f"⬜ {name}")
    return "  →  ".join(parts)


def _metric_lines(task: dict[str, Any]) -> tuple[list[str], int, int]:
    run = _latest_run(task)
    metrics = (run or {}).get("metrics") or []
    if not metrics:
        expected = task.get("expected_metrics") or {}
        if not expected:
            return ["_未设置预期指标_"], 0, 0
        lines = [f"- `{name}` 论文 {_fmt(value)}（尚无观测值）" for name, value in expected.items()]
        return lines, 0, len(expected)
    lines = []
    passed = 0
    for item in metrics:
        ok = bool(item.get("passed"))
        passed += 1 if ok else 0
        mark = "✅" if ok else "❌"
        lines.append(
            f"- {mark} `{item['name']}`　论文 **{_fmt(item.get('expected_value'))}**　"
            f"复现 **{_fmt(item.get('observed_value'))}**　"
            f"容差 ±{_fmt(item.get('tolerance'))}"
        )
    return lines, passed, len(metrics)


def _diagnosis_block(task: dict[str, Any]) -> str:
    run = _latest_run(task)
    if not run:
        return "尚未执行。"
    diagnosis = run.get("diagnosis") or {}
    summary = str(diagnosis.get("summary") or "无诊断结论").strip()
    category = run.get("failure_category") or diagnosis.get("category") or "NONE"
    confidence = diagnosis.get("confidence")
    mode = diagnosis.get("mode") or "unknown"
    head = f"**{summary}**\n\n失败分类 `{category}`　诊断模式 `{mode}`"
    if confidence is not None:
        try:
            head += f"　置信度 `{float(confidence) * 100:.0f}%`"
        except (TypeError, ValueError):
            pass
    suggestions = [str(s) for s in (diagnosis.get("suggestions") or [])][:3]
    if suggestions:
        head += "\n\n**修复建议**\n" + "\n".join(f"- {item}" for item in suggestions)
    return head


def _evidence_block(task: dict[str, Any], limit: int = 600) -> str:
    run = _latest_run(task)
    if not run:
        return "```text\n（无执行证据）\n```"
    evidence = run.get("evidence") or []
    preferred = None
    for kind in ("RUN_LOG", "SETUP_LOG", "RUNNER_ERROR", "INTERNAL_ERROR"):
        for item in evidence:
            if item.get("kind") == kind:
                preferred = item
                break
        if preferred:
            break
    if not preferred and evidence:
        preferred = evidence[0]
    if not preferred:
        return "```text\n（无执行证据）\n```"
    text = str(preferred.get("content") or "").strip()
    if len(text) > limit:
        text = "…" + text[-limit:]
    return f"**{preferred.get('kind')}（末尾 {limit} 字符）**\n```text\n{text or '（空）'}\n```"


def _header(title: str, subtitle: str, template: str, tag: tuple[str, str]) -> dict[str, Any]:
    label, color = tag
    return {
        "title": {"tag": "plain_text", "content": title},
        "subtitle": {"tag": "plain_text", "content": subtitle},
        "template": template,
        "icon": {"tag": "standard_icon", "token": "ai-common_colorful"},
        "text_tag_list": [
            {"tag": "text_tag", "text": {"tag": "plain_text", "content": label}, "color": color}
        ],
    }


def _tile(value: str, caption: str, color: str = "blue") -> dict[str, Any]:
    return {
        "tag": "column",
        "width": "weighted",
        "weight": 1,
        "background_style": "grey-50",
        "padding": "10px",
        "vertical_spacing": "2px",
        "elements": [
            {
                "tag": "markdown",
                "content": f"## <font color='{color}'>{value}</font>",
                "text_align": "center",
            },
            {
                "tag": "markdown",
                "content": f"<font color='grey'>{caption}</font>",
                "text_align": "center",
                "text_size": "notation",
            },
        ],
    }


def _column_set(tiles: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "tag": "column_set",
        "flex_mode": "none",
        "horizontal_spacing": "8px",
        "margin": "0px",
        "columns": tiles,
    }


def _console_url(settings: Settings, path: str = "/") -> str:
    return f"{settings.public_base_url.rstrip('/')}/{path.lstrip('/')}"


def _console_button(
    settings: Settings,
    *,
    path: str = "/",
    label: str = "打开科研复现工作台",
    button_type: str = "primary",
) -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": label},
        "type": button_type,
        "behaviors": [
            {
                "type": "open_url",
                "default_url": _console_url(settings, path),
            }
        ],
    }


def _url_button(url: str, label: str, button_type: str = "primary") -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": label},
        "type": button_type,
        "behaviors": [{"type": "open_url", "default_url": url}],
    }


def _console_link(
    settings: Settings,
    *,
    path: str = "/",
    label: str = "打开科研复刻控制台",
) -> dict[str, Any]:
    """A prominent in-card link that remains visible before long task details."""
    return {
        "tag": "markdown",
        "content": (
            f"**[{label}]({_console_url(settings, path)})**\n"
            "<font color='grey'>使用飞书账号登录后，可查看实时阶段、日志、指标与报告。</font>"
        ),
    }


def _command_preview(command: Any, limit: int = 120) -> str:
    """Keep cards readable without hiding the complete command from the console."""
    parts = command if isinstance(command, list) else [str(command or "待填写")]
    compact = " ".join(" ".join(str(part).split()) for part in parts).strip()
    if not compact:
        return "待填写"
    if len(compact) <= limit:
        return compact
    return f"{compact[: limit - 20].rstrip()}…（完整命令见控制台）"


def _creator_label(task: dict[str, Any]) -> str:
    name = str(task.get("created_by_name") or "").strip()
    open_id = str(task.get("created_by_open_id") or "").strip()
    if name and open_id:
        return f"{name} (`{open_id}`)"
    return name or (f"`{open_id}`" if open_id else "未记录")


def result_card(settings: Settings, task: dict[str, Any]) -> dict[str, Any]:
    """任务完成后的详细复现报告卡片（飞书端唯一交付面）。"""
    label, color = _label(task)
    run = _latest_run(task)
    metric_lines, passed, total = _metric_lines(task)
    duration = run.get("duration_seconds") if run else None
    exit_code = run.get("exit_code") if run else None
    attempts = len(task.get("runs") or [])
    commit = (task.get("commit_sha") or "未指定")[:12]

    elements: list[dict[str, Any]] = [
        _column_set(
            [
                _tile(label, "复现结论", color if color != "grey" else "grey"),
                _tile(f"{passed}/{total}" if total else "—", "指标通过", "green" if total and passed == total else "orange"),
                _tile(f"{_fmt(duration, 3)}s" if duration is not None else "—", "执行耗时"),
            ]
        ),
        {
            "tag": "markdown",
            "content": _stage_markdown(task["status"]),
            "text_size": "notation",
        },
        _console_link(
            settings,
            path=f"/tasks/{task['id']}",
            label="打开任务控制台",
        ),
        *(
            [
                _url_button(
                    str(task["acceptance_doc_url"]),
                    "查看飞书验收文档",
                )
            ]
            if task.get("acceptance_doc_url")
            else []
        ),
        {
            "tag": "div",
            "fields": [
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**发起人**\n{_creator_label(task)}",
                    },
                },
                {
                    "is_short": True,
                    "text": {"tag": "lark_md", "content": f"**仓库**\n{task['repo_url']}"},
                },
                {
                    "is_short": True,
                    "text": {"tag": "lark_md", "content": f"**Commit**\n`{commit}`"},
                },
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**退出码 / 尝试**\n`{exit_code}` / {attempts}",
                    },
                },
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**运行命令**\n`{_command_preview(task.get('run_command'))}`",
                    },
                },
                {
                    "is_short": False,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**论文**\n{task.get('paper_url') or '未指定'}",
                    },
                },
            ],
        },
        *(
            [
                {
                    "tag": "markdown",
                    "content": (
                        f"**飞书验收文档**：[打开云文档]({task['acceptance_doc_url']})"
                    ),
                }
            ]
            if task.get("acceptance_doc_url")
            else [
                {
                    "tag": "markdown",
                    "content": (
                        "**飞书验收文档**："
                        + (
                            "生成失败，可在控制台重试。"
                            if task.get("acceptance_doc_status") == "FAILED"
                            else "正在生成，可稍后在控制台查看。"
                        )
                    ),
                    "text_size": "notation",
                }
            ]
        ),
        {"tag": "markdown", "content": "**指标对比**"},
        {"tag": "markdown", "content": "\n".join(metric_lines)},
        {"tag": "markdown", "content": "**自动归因**"},
        {"tag": "markdown", "content": _diagnosis_block(task)},
        {"tag": "markdown", "content": "**执行证据**"},
        {"tag": "markdown", "content": _evidence_block(task)},
        _console_button(
            settings,
            path=f"/tasks/{task['id']}",
            label="查看任务详情与完整日志",
        ),
        {
            "tag": "markdown",
            "content": (
                f"<font color='grey'>任务 {task['id']} · 报告由科研复刻Agent自动生成，"
                "仅基于本次执行证据，不替代作者确认或完整科研评审。</font>"
            ),
            "text_size": "notation",
        },
    ]

    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "fill",
            "summary": {"content": f"复现报告：{task['title']}（{label}）"},
        },
        "header": _header(
            "科研复现报告",
            f"{task['id']} · {task['title']}",
            "green" if task["status"] == "SUCCEEDED" else ("red" if task["status"] == "FAILED" else "orange"),
            (label, color),
        ),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 20px 12px",
            "vertical_spacing": "8px",
            "elements": elements,
        },
    }


def progress_card(settings: Settings, task: dict[str, Any], elapsed: float | None) -> dict[str, Any]:
    """执行中的实时进度卡片。"""
    label, color = _label(task)
    metric_lines, passed, total = _metric_lines(task)
    tiles = [
        _tile(label, "当前阶段", color if color != "grey" else "blue"),
        _tile(f"{elapsed:.0f}s" if elapsed is not None else "—", "已用时"),
        _tile(f"{passed}/{total}" if total else "—", "指标就绪", "blue"),
    ]
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {"content": f"复现进度：{task['title']}（{label}）"},
        },
        "header": _header("复现进行中", f"{task['id']} · {task['title']}", "blue", (label, color)),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 16px 12px",
            "vertical_spacing": "6px",
            "elements": [
                _column_set(tiles),
                {"tag": "markdown", "content": _stage_markdown(task["status"]), "text_size": "notation"},
                _console_link(
                    settings,
                    path=f"/tasks/{task['id']}",
                    label="打开任务控制台",
                ),
                {
                    "tag": "markdown",
                    "content": f"**当前动作**\n{task.get('status_detail') or '执行中'}",
                },
                _console_button(
                    settings,
                    path=f"/tasks/{task['id']}",
                    label="在控制台查看实时任务",
                    button_type="default",
                ),
            ],
        },
    }


def ack_card(settings: Settings, task: dict[str, Any]) -> dict[str, Any]:
    """任务受理卡片：告诉用户已开始，并提供控制台入口。"""
    label, color = _label(task)
    metrics = task.get("expected_metrics") or {}
    metric_text = "\n".join(f"- `{name}` = {_fmt(value)}" for name, value in metrics.items()) or "- 无"
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {"content": f"复现已受理：{task['title']}"},
        },
        "header": _header("复现任务已受理", f"{task['id']} · {task['title']}", "turquoise", (label, color)),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 16px 12px",
            "vertical_spacing": "6px",
            "elements": [
                _console_link(
                    settings,
                    path=f"/tasks/{task['id']}",
                    label="任务已受理，打开任务控制台",
                ),
                {
                    "tag": "markdown",
                    "content": (
                        "任务已进入执行队列，进度与报告都会在本会话推送；"
                        "也可以打开控制台查看完整轨迹和日志。"
                    ),
                },
                {
                    "tag": "div",
                    "fields": [
                        {"is_short": True, "text": {"tag": "lark_md", "content": f"**场景**\n`{task.get('fixture_key') or task['repo_url']}`"}},
                        {"is_short": True, "text": {"tag": "lark_md", "content": f"**执行上限**\n{task['timeout_seconds']}s"}},
                        {"is_short": False, "text": {"tag": "lark_md", "content": f"**预期指标**\n{metric_text}"}},
                    ],
                },
                _console_button(
                    settings,
                    path=f"/tasks/{task['id']}",
                    label="打开任务控制台",
                ),
            ],
        },
    }


def tasks_card(settings: Settings, tasks: list[dict[str, Any]]) -> dict[str, Any]:
    if not tasks:
        content = "还没有复现记录。发送 `/cv` 或 `/demo success` 可以立刻跑一条。"
    else:
        lines = []
        for task in tasks[:8]:
            label, _ = _label(task)
            task_url = _console_url(settings, f"/tasks/{task['id']}")
            doc_suffix = (
                f" · [验收文档]({task['acceptance_doc_url']})"
                if task.get("acceptance_doc_url")
                else ""
            )
            lines.append(
                f"- **{label}** · [{task['title']}]({task_url})\n"
                f"  [`{task['id']}`]({task_url}) · 发起人：{_creator_label(task)}"
                f"{doc_suffix}"
            )
        content = "\n".join(lines)
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {"content": "最近复现记录"},
        },
        "header": _header("最近复现记录", "发送 /report 可获取最新一条的完整报告", "blue", ("台账", "blue")),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 16px 12px",
            "vertical_spacing": "6px",
            "elements": [
                _console_link(settings, path="/tasks", label="打开任务控制台"),
                {"tag": "markdown", "content": content},
                _console_button(settings, path="/tasks", label="打开任务记录"),
            ],
        },
    }


def guide_card(settings: Settings) -> dict[str, Any]:
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {"content": "科研复刻Agent使用引导"},
        },
        "header": _header(
            "科研复刻Agent",
            "在本会话里完成提交、跟踪与验收",
            "blue",
            ("使用引导", "blue"),
        ),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 20px 12px",
            "vertical_spacing": "8px",
            "elements": [
                _console_link(settings, path="/", label="打开科研复刻控制台"),
                {
                    "tag": "markdown",
                    "content": (
                        "**怎么用**\n"
                        "直接在这个会话里发指令，任务的受理、进度和报告都会推回这里。\n\n"
                        "也可以直接说：`复现 https://github.com/…，accuracy 0.93，"
                        "命令 {python} train.py`。机器人会先生成草案，回复“确认”后执行。\n\n"
                        "`/cv`　跑一个轻量 CV 复现（约数秒）\n"
                        "`/demo success`　成功复现样例\n"
                        "`/demo metric-mismatch`　指标未达标样例\n"
                        "`/demo dependency-failure`　依赖缺失归因样例\n"
                        "`/demo timeout`　超时转人工样例\n"
                        "`/demo time-series-forecasting`　多指标时序预测\n\n"
                        "`/status`　查看最近复现记录\n"
                        "`/report`　重发最新一条的完整报告\n"
                        "`/help`　再次打开本引导"
                    ),
                },
                {
                    "tag": "markdown",
                    "content": (
                        "<font color='grey'>课题组成员使用飞书登录后均可打开工作台；"
                        "成员默认只查看自己的任务，管理员可查看当前会话全部任务。</font>"
                    ),
                    "text_size": "notation",
                },
                _console_button(settings, path="/", label="打开科研复现工作台"),
            ],
        },
    }


def draft_card(settings: Settings, draft: dict[str, Any]) -> dict[str, Any]:
    ready = draft.get("status") == "READY"
    metrics = draft.get("expected_metrics") or {}
    tolerances = draft.get("metric_tolerances") or {}
    metric_lines = "\n".join(
        f"- `{name}` = **{_fmt(value)}**　容差 ±{_fmt(tolerances.get(name))}"
        for name, value in metrics.items()
    ) or "- 待补充"
    command = _command_preview(draft.get("run_command")) or "待补充"
    evidence = draft.get("evidence") or {}
    user_fields = set(evidence.get("user_fields") or [])
    field_labels = {
        "repo_url": "仓库地址",
        "paper_url": "论文地址",
        "expected_metrics": "预期指标",
        "metric_tolerances": "指标容差",
        "run_command": "运行命令",
        "timeout_seconds": "执行超时",
        "commit_sha": "Commit",
    }
    user_text = "、".join(field_labels.get(item, item) for item in sorted(user_fields)) or "暂未识别"
    assumptions = draft.get("assumptions") or []
    warnings = draft.get("warnings") or []
    missing = draft.get("missing_fields") or []
    missing_labels = {
        "repo_url": "公开仓库 HTTPS 地址",
        "expected_metrics": "至少一个可核验指标，例如 accuracy 0.93",
        "run_command": "受控启动命令，例如 {python} train.py",
        "validation": "需要修正的任务参数或安全校验问题",
    }
    missing_text = "\n".join(
        f"- {missing_labels.get(item, item)}" for item in missing
    )
    detail = (
        f"**仓库**\n{draft.get('repo_url') or '待补充'}\n\n"
        f"**论文**\n{draft.get('paper_url') or '未指定'}\n\n"
        f"**运行命令**\n`{command}`\n\n"
        f"**预期指标**\n{metric_lines}\n\n"
        f"**执行上限**\n{draft.get('timeout_seconds') or 900} 秒"
    )
    elements: list[dict[str, Any]] = [
        _console_link(settings, path="/", label="打开科研复刻控制台"),
        {
            "tag": "markdown",
            "content": detail,
        },
        {
            "tag": "markdown",
            "content": f"**用户指定**\n{user_text}",
            "text_size": "notation",
        },
    ]
    if assumptions:
        elements.append(
            {
                "tag": "markdown",
                "content": "**自动推断**\n" + "\n".join(f"- {item}" for item in assumptions[:5]),
                "text_size": "notation",
            }
        )
    if warnings:
        elements.append(
            {
                "tag": "markdown",
                "content": "**风险提示**\n" + "\n".join(f"- {item}" for item in warnings[:5]),
            }
        )
    if missing_text:
        elements.append(
            {
                "tag": "markdown",
                "content": (
                    f"**还需补充**\n{missing_text}\n\n"
                    "直接用自然语言回复即可，例如："
                    "`指标 accuracy 0.93，命令 {python} train.py`"
                ),
            }
        )
    else:
        elements.append(
            {
                "tag": "markdown",
                "content": "**回复“确认”开始执行**；回复补充内容可修改草案，回复“取消”仅取消本草案。",
            }
        )
    elements.append(
        {
            "tag": "markdown",
            "content": (
                f"<font color='grey'>草案 {draft['id']} · "
                f"规划方式 {evidence.get('planner_mode') or 'rules'} · "
                "确认前不会下载依赖或运行仓库代码</font>"
            ),
            "text_size": "notation",
        }
    )
    elements.append(
        _console_button(
            settings,
            path="/",
            label="打开工作台查看任务与控制台",
        )
    )
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {
                "content": f"任务草案：{draft.get('title') or '待补充'}（{'可确认' if ready else '需补充'}）"
            },
        },
        "header": _header(
            "复现任务草案",
            f"{draft['id']} · {draft.get('title') or '待补充'}",
            "turquoise" if ready else "orange",
            ("可确认" if ready else "需补充", "green" if ready else "orange"),
        ),
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 18px 12px",
            "vertical_spacing": "7px",
            "elements": elements,
        },
    }


def task_card(settings: Settings, task: dict[str, Any]) -> dict[str, Any]:
    return result_card(settings, task)


def task_card_json(settings: Settings, task: dict[str, Any]) -> str:
    return json_dumps(result_card(settings, task))


def progress_card_json(settings: Settings, task: dict[str, Any], elapsed: float | None) -> str:
    return json_dumps(progress_card(settings, task, elapsed))


def ack_card_json(settings: Settings, task: dict[str, Any]) -> str:
    return json_dumps(ack_card(settings, task))


def tasks_card_json(settings: Settings, tasks: list[dict[str, Any]]) -> str:
    return json_dumps(tasks_card(settings, tasks))


def guide_card_json(settings: Settings) -> str:
    return json_dumps(guide_card(settings))


def draft_card_json(settings: Settings, draft: dict[str, Any]) -> str:
    return json_dumps(draft_card(settings, draft))
