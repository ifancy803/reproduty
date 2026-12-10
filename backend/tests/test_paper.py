from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.auth import FeishuAuth
from app.db import init_db
from app.models import TaskCreate
from app.paper import (
    PaperSource,
    _fallback_spec,
    build_paper_spec,
    paper_spec_payload,
    render_paper_spec_markdown,
    validate_paper_url,
)
from app.service import create_task, get_paper_spec, save_paper_spec


def test_validate_paper_url_rejects_private_targets():
    for url in (
        "http://127.0.0.1/paper",
        "https://10.0.0.1/paper",
        "https://192.168.1.2/paper",
        "https://[::1]/paper",
    ):
        with pytest.raises(Exception, match="内网|保留"):
            validate_paper_url(url)


def test_validate_paper_url_rejects_credentials_and_ports():
    with pytest.raises(Exception, match="用户名"):
        validate_paper_url("https://user:pass@example.com/paper")
    with pytest.raises(Exception, match="80/443"):
        validate_paper_url("https://example.com:8080/paper")


def test_fallback_spec_extracts_claims_and_metrics():
    text = (
        "Attention Is All You Need\n\n"
        "We assume a fixed vocabulary. We achieve 28.4 BLEU on WMT 2014. "
        "We set the batch size to 4096 and use the Adam optimizer. "
        "The model achieves 93.7% accuracy on CIFAR-10 with a fixed seed."
    )
    spec = _fallback_spec(text, "Attention Is All You Need", "https://arxiv.org/abs/1706.03762")
    assert spec["title"] == "Attention Is All You Need"
    assert any(item["kind"] == "CLAIM" and "28.4" in item["claim"] for item in spec["requirements"])
    assert any(item["name"] in {"bleu", "accuracy"} for item in spec["metrics"])
    assert spec["requirements"][0]["status"] == "unverified"


def test_fallback_spec_strips_html_before_title_detection():
    text = (
        "<!DOCTYPE html><html><body>"
        "<h1>Transformer Paper</h1>"
        "<p>We achieve 28.4 BLEU on WMT 2014.</p>"
        "</body></html>"
    )
    spec = _fallback_spec(text, "", "https://example.com/paper")
    assert spec["title"] == "Transformer Paper"
    assert "<html" not in spec["summary"]


async def test_build_paper_spec_uses_rule_fallback(test_settings):
    source = PaperSource(
        text="We achieve 93.7% accuracy on CIFAR-10. We assume a fixed seed.",
        source_kind="text",
        paper_url="",
        title="Demo Paper",
    )
    spec, mode = await build_paper_spec(test_settings, source)
    assert mode == "fallback"
    assert spec["title"] == "Demo Paper"
    assert any(item["claim"].startswith("论文方法") for item in spec["requirements"])


def test_paper_spec_roundtrip(test_settings):
    init_db(test_settings.db_path)
    task = create_task(
        test_settings,
        TaskCreate(title="带论文的任务", fixture_key="success"),
    )
    save_paper_spec(
        test_settings,
        task["id"],
        paper_url="https://example.com/paper",
        paper_title="Demo",
        source_kind="text",
        source_text="hello",
        spec={"title": "Demo", "requirements": []},
        generated_by="fallback",
    )
    payload = get_paper_spec(test_settings, task["id"])
    assert payload is not None
    assert payload["paper_title"] == "Demo"
    assert payload["spec"]["title"] == "Demo"


def test_render_markdown_contains_checklist():
    payload = paper_spec_payload(
        "https://example.com/paper",
        "text",
        "body",
        "Demo",
        {
            "title": "Demo",
            "summary": "",
            "objective": "验证方法",
            "datasets": [],
            "requirements": [
                {"id": "req-01", "kind": "METHOD", "claim": "方法有实现", "section": "3", "status": "unverified", "notes": ""}
            ],
            "metrics": [],
            "assumptions": [],
            "risks": [],
        },
        "fallback",
    )
    markdown = render_paper_spec_markdown(payload)
    assert "论文要求清单" in markdown
    assert "req-01" in markdown


def test_paper_api_roundtrip(test_settings, monkeypatch):
    settings = replace(test_settings, auth_mode="token", access_token="test-token")
    monkeypatch.setattr(main_module, "settings", settings)
    monkeypatch.setattr(main_module, "feishu_auth", FeishuAuth(settings))
    init_db(settings.db_path)
    task = create_task(settings, TaskCreate(title="API 测试任务", fixture_key="success"))
    client = TestClient(main_module.app)
    response = client.post(
        f"/api/tasks/{task['id']}/paper",
        headers={"X-ReproDuty-Token": "test-token"},
        json={"paper_text": "We achieve 93.7% accuracy on CIFAR-10."},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["generated_by"] == "fallback"
    assert payload["spec"]["requirements"]
    fetched = client.get(
        f"/api/tasks/{task['id']}/paper",
        headers={"X-ReproDuty-Token": "test-token"},
    )
    assert fetched.status_code == 200
    assert fetched.json()["paper_title"]
