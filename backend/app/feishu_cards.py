from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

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


def _app_url(settings: Settings, path: str = "") -> str:
    suffix = "/" + path.lstrip("/") if path else ""
    url = f"{settings.public_base_url}{suffix}"
    if settings.access_token:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}{urlencode({'token': settings.access_token})}"
    return url


def task_card(settings: Settings, task: dict[str, Any]) -> dict[str, Any]:
    label, tag_color = STATUS_LABELS.get(task["status"], (task["status"], "blue"))
    metrics = " · ".join(
        f"{name}={value}" for name, value in task.get("expected_metrics", {}).items()
    ) or "未设置"
    command = " ".join(task.get("run_command", [])) or "待填写"
    task_url = _app_url(settings, f"/tasks/{task['id']}")
    next_step = (
        "请在 Web 工作台检查执行计划，确认后 LangGraph 才会启动复现。"
        if task["status"] == "DRAFT"
        else "任务已进入复现流程，无需再打开工作台确认。"
    )
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {"content": f"科研复现任务：{task['title']}"},
        },
        "header": {
            "title": {"tag": "plain_text", "content": "科研复现任务"},
            "subtitle": {"tag": "plain_text", "content": f"{task['id']} · {task['title']}"},
            "template": tag_color if tag_color != "grey" else "default",
            "icon": {"tag": "standard_icon", "token": "ai-common_colorful"},
            "text_tag_list": [
                {
                    "tag": "text_tag",
                    "text": {"tag": "plain_text", "content": label},
                    "color": tag_color,
                }
            ],
        },
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 20px 12px",
            "vertical_spacing": "8px",
            "elements": [
                {
                    "tag": "column_set",
                    "flex_mode": "none",
                    "horizontal_spacing": "8px",
                    "margin": "0px",
                    "columns": [
                        {
                            "tag": "column",
                            "width": "weighted",
                            "weight": 1,
                            "background_style": "grey-50",
                            "padding": "12px",
                            "vertical_spacing": "2px",
                            "elements": [
                                {
                                    "tag": "markdown",
                                    "content": f"## <font color='{tag_color}'>{label}</font>",
                                    "text_align": "center",
                                },
                                {
                                    "tag": "markdown",
                                    "content": "<font color='grey'>当前状态</font>",
                                    "text_align": "center",
                                    "text_size": "notation",
                                },
                            ],
                        },
                        {
                            "tag": "column",
                            "width": "weighted",
                            "weight": 1,
                            "background_style": "grey-50",
                            "padding": "12px",
                            "vertical_spacing": "2px",
                            "elements": [
                                {
                                    "tag": "markdown",
                                    "content": f"## <font color='blue'>{task['timeout_seconds']}s</font>",
                                    "text_align": "center",
                                },
                                {
                                    "tag": "markdown",
                                    "content": "<font color='grey'>执行上限</font>",
                                    "text_align": "center",
                                    "text_size": "notation",
                                },
                            ],
                        },
                    ],
                },
                {
                    "tag": "div",
                    "fields": [
                        {
                            "is_short": False,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**仓库**\n{task['repo_url']}",
                            },
                        },
                        {
                            "is_short": False,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**预期指标**\n{metrics}",
                            },
                        },
                        {
                            "is_short": False,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**运行命令**\n`{command}`",
                            },
                        },
                    ],
                },
                {
                    "tag": "markdown",
                    "content": (
                        "**下一步**\n"
                        f"{next_step}"
                    ),
                    "margin": "0px",
                },
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "打开复现工作台"},
                    "type": "primary_filled",
                    "width": "fill",
                    "behaviors": [{"type": "open_url", "default_url": task_url}],
                },
            ],
        },
    }


def task_card_json(settings: Settings, task: dict[str, Any]) -> str:
    return json_dumps(task_card(settings, task))


def guide_card(settings: Settings) -> dict[str, Any]:
    dashboard_url = _app_url(settings)
    return {
        "schema": "2.0",
        "config": {
            "update_multi": True,
            "width_mode": "default",
            "summary": {"content": "科研复现值班号使用引导"},
        },
        "header": {
            "title": {"tag": "plain_text", "content": "科研复现值班号"},
            "subtitle": {"tag": "plain_text", "content": "从代码到证据，一条链路完成复现"},
            "template": "blue",
            "icon": {"tag": "standard_icon", "token": "ai-common_colorful"},
            "text_tag_list": [
                {
                    "tag": "text_tag",
                    "text": {"tag": "plain_text", "content": "使用引导"},
                    "color": "blue",
                }
            ],
        },
        "body": {
            "direction": "vertical",
            "padding": "12px 12px 20px 12px",
            "vertical_spacing": "8px",
            "elements": [
                {
                    "tag": "column_set",
                    "flex_mode": "none",
                    "horizontal_spacing": "8px",
                    "columns": [
                        {
                            "tag": "column",
                            "width": "weighted",
                            "weight": 1,
                            "background_style": "blue-50",
                            "padding": "12px",
                            "elements": [
                                {
                                    "tag": "markdown",
                                    "content": "## <font color='blue'>6</font>",
                                    "text_align": "center",
                                },
                                {
                                    "tag": "markdown",
                                    "content": "<font color='grey'>演示场景</font>",
                                    "text_align": "center",
                                    "text_size": "notation",
                                },
                            ],
                        },
                        {
                            "tag": "column",
                            "width": "weighted",
                            "weight": 1,
                            "background_style": "blue-50",
                            "padding": "12px",
                            "elements": [
                                {
                                    "tag": "markdown",
                                    "content": "## <font color='blue'>本地</font>",
                                    "text_align": "center",
                                },
                                {
                                    "tag": "markdown",
                                    "content": "<font color='grey'>证据存储</font>",
                                    "text_align": "center",
                                    "text_size": "notation",
                                },
                            ],
                        },
                    ],
                },
                {
                    "tag": "markdown",
                    "content": (
                        "**你可以这样开始**\n"
                        "打开工作台可以配置任意公开论文仓库、训练或分析任务。"
                        "发送 `/cv` 可体验轻量 CV 深度学习，"
                        "发送 `/demo time-series-forecasting` 可体验多指标时序预测。\n\n"
                        "**快捷命令**\n"
                        "`/help` · `/cv` · `/demo success` · "
                        "`/demo time-series-forecasting`"
                    ),
                },
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "打开复现工作台"},
                    "type": "primary_filled",
                    "width": "fill",
                    "behaviors": [{"type": "open_url", "default_url": dashboard_url}],
                },
            ],
        },
    }


def guide_card_json(settings: Settings) -> str:
    return json_dumps(guide_card(settings))
