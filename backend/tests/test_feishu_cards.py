from app.feishu import message_key
from app.feishu_cards import guide_card, task_card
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
        },
    )
    assert card["schema"] == "2.0"
    assert card["header"]["template"] == "orange"
    serialized = str(card)
    assert "open_url" not in serialized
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
    assert "open_url" not in str(card)


def test_final_notification_key_fits_feishu_limit():
    key = notification_key("rt_1234567890abcdef", "run_1234567890abcdef")
    assert len(key) <= 50


def test_feishu_message_key_is_bounded():
    key = message_key("help", "om_" + "x" * 100)
    assert len(key) <= 50
