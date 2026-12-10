from app.feishu import message_key
from app.feishu_cards import (
    ack_card,
    draft_card,
    guide_card,
    progress_card,
    tasks_card,
    task_card,
)
from app.worker import notification_key


def test_task_card_is_card_2_without_token_or_workspace_link(test_settings):
    card = task_card(
        test_settings,
        {
            "id": "rt_demo",
            "title": "验证卡片",
            "status": "DRAFT",
            "repo_url": "fixture://success",
            "expected_metrics": {"accuracy": 0.93},
            "run_command": ["{python}", "main.py"],
            "timeout_seconds": 10,
            "created_by_open_id": "ou_member",
            "created_by_name": "测试成员",
            "acceptance_doc_status": "CREATED",
            "acceptance_doc_url": "https://example.feishu.cn/docx/docx_demo",
        },
    )
    assert card["schema"] == "2.0"
    assert card["header"]["template"] == "orange"
    serialized = str(card)
    assert "open_url" in serialized
    assert "https://reproduty.example/tasks/rt_demo" in serialized
    assert "https://example.feishu.cn/docx/docx_demo" in serialized
    assert "测试成员" in serialized
    assert "token=" not in serialized


def test_guide_card_contains_demo_instructions(test_settings):
    card = guide_card(test_settings)
    content = "\n".join(
        element.get("content", "")
        for element in card["body"]["elements"]
        if element.get("tag") == "markdown"
    )
    assert "/demo success" in content
    assert "/demo time-series-forecasting" in content
    assert card["header"]["title"]["content"] == "科研复刻Agent"
    assert "https://reproduty.example/" in str(card)
    assert "open_url" in str(card)


def test_ack_and_task_list_cards_link_to_console(test_settings):
    task = {
        "id": "rt_demo",
        "title": "验证入口",
        "status": "QUEUED",
        "repo_url": "https://github.com/example/repository",
        "expected_metrics": {"accuracy": 0.9},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 60,
        "fixture_key": None,
    }
    ack = ack_card(test_settings, task)
    listing = tasks_card(test_settings, [task])
    assert "https://reproduty.example/tasks/rt_demo" in str(ack)
    assert "https://reproduty.example/tasks" in str(listing)


def test_console_entry_is_above_verbose_task_details(test_settings):
    task = {
        "id": "rt_long",
        "title": "长命令任务",
        "status": "RUNNING",
        "repo_url": "https://github.com/example/repository",
        "expected_metrics": {"accuracy": 0.9},
        "run_command": ["{python}", "-c", "A" * 2000],
        "timeout_seconds": 60,
        "fixture_key": None,
    }

    progress = progress_card(test_settings, task, 3)
    final = task_card(test_settings, task)
    for card in (progress, final):
        elements = card["body"]["elements"]
        console_index = next(
            index
            for index, element in enumerate(elements)
            if element.get("tag") == "markdown"
            and "打开任务控制台" in str(element)
        )
        assert console_index <= 2
        assert "https://reproduty.example/tasks/rt_long" in str(elements[console_index])
        assert "A" * 2000 not in str(card)
    assert "完整命令见控制台" in str(final)


def test_all_interactive_cards_have_visible_console_link(test_settings):
    task = {
        "id": "rt_demo",
        "title": "验证入口",
        "status": "QUEUED",
        "repo_url": "https://github.com/example/repository",
        "expected_metrics": {"accuracy": 0.9},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 60,
        "fixture_key": None,
    }
    draft = {
        "id": "dr_demo",
        "title": "草案",
        "status": "READY",
        "repo_url": "https://github.com/example/repository",
        "expected_metrics": {"accuracy": 0.9},
        "metric_tolerances": {"accuracy": 0.01},
        "run_command": ["{python}", "main.py"],
        "timeout_seconds": 60,
        "evidence": {},
    }
    cards = [
        guide_card(test_settings),
        draft_card(test_settings, draft),
        ack_card(test_settings, task),
        progress_card(test_settings, task, 1),
        tasks_card(test_settings, [task]),
        task_card(test_settings, task),
    ]

    for card in cards:
        assert "**[" in str(card)
        assert "https://reproduty.example" in str(card)
        assert "open_url" in str(card)


def test_final_notification_key_fits_feishu_limit():
    key = notification_key("rt_1234567890abcdef", "run_1234567890abcdef")
    assert len(key) <= 50


def test_feishu_message_key_is_bounded():
    key = message_key("help", "om_" + "x" * 100)
    assert len(key) <= 50
