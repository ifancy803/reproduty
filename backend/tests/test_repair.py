from __future__ import annotations

from dataclasses import replace

from app.repair import (
    propose_repair,
    rule_repair,
    validate_repair_commands,
)


def test_validate_repair_commands_keeps_only_safe_python_module_commands():
    commands = validate_repair_commands(
        [
            ["{python}", "-m", "pip", "install", "-r", "requirements.txt"],
            ["{python}", "-c", "import os; os.system('rm -rf /')"],
            ["{python}", "-m", "pip", "install", "torch", "&&", "rm", "-rf", "x"],
            ["bash", "-c", "echo bad"],
            ["{python}", "-m", "pip", "install", "torch"],
        ]
    )
    assert len(commands) == 2
    assert commands[0][0] == "{python}"
    assert "rm" not in " ".join(commands[1])


def test_rule_repair_suggests_dependency_install():
    result = rule_repair(
        {"category": "DEPENDENCY_FAILURE", "summary": "缺少依赖"},
        [],
    )
    assert result["commands"] == [["{python}", "-m", "pip", "install", "-r", "requirements.txt"]]
    assert result["mode"] == "rule-fallback"


def test_rule_repair_refuses_risky_categories():
    result = rule_repair(
        {"category": "RUNTIME_ERROR", "summary": "除零错误"},
        [],
    )
    assert result["commands"] == []


async def test_propose_repair_falls_back_to_rules(test_settings):
    from app.llm import get_llm

    settings = replace(test_settings, deepseek_api_key="")
    result = await propose_repair(
        settings,
        get_llm(settings),
        task={"title": "x", "repo_url": "https://github.com/x/x", "expected_metrics": {}},
        diagnosis={"category": "DEPENDENCY_FAILURE"},
        log_text="ModuleNotFoundError",
        metrics=[],
    )
    assert result["commands"]
