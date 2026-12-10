from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from app import main as main_module
from app.auth import FeishuAuth
from app.crypto import decrypt_secret, encrypt_secret
from app.db import init_db
from app.llm import get_llm_for_profile
from app.service import (
    create_llm_profile,
    get_active_llm_profile,
    list_llm_profiles,
    set_active_llm_profile,
)


def test_secret_roundtrip(test_settings):
    encrypted = encrypt_secret(test_settings, "sk-test-secret-123")
    assert "sk-test-secret-123" not in encrypted
    assert decrypt_secret(test_settings, encrypted) == "sk-test-secret-123"


def test_profile_lifecycle(test_settings):
    init_db(test_settings.db_path)
    profile = create_llm_profile(
        test_settings,
        name="DeepSeek",
        provider="openai-compatible",
        model="deepseek-chat",
        base_url="https://api.deepseek.com",
        api_key="sk-test-secret-123",
        temperature=0.1,
        timeout_seconds=30,
        enabled=True,
        actor_open_id="ou_admin",
    )
    assert profile["is_active"] == 1
    public = list_llm_profiles(test_settings)
    assert public[0]["api_key_hint"] == "sk-t…-123"
    assert "api_key_encrypted" not in public[0]
    assert get_active_llm_profile(test_settings)["id"] == profile["id"]
    client = get_llm_for_profile(test_settings, profile["id"])
    assert client.mode == "deepseek"


def test_admin_llm_api(test_settings, monkeypatch):
    settings = replace(
        test_settings,
        auth_mode="token",
        access_token="admin-token",
        llm_secret_key="test-master-key",
    )
    monkeypatch.setattr(main_module, "settings", settings)
    monkeypatch.setattr(main_module, "feishu_auth", FeishuAuth(settings))
    init_db(settings.db_path)
    client = TestClient(main_module.app)
    headers = {"X-ReproDuty-Token": "admin-token"}
    created = client.post(
        "/api/admin/llm/profiles",
        headers=headers,
        json={
            "name": "Qwen",
            "provider": "openai-compatible",
            "model": "qwen-plus",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "api_key": "sk-qwen-secret-123",
            "temperature": 0.2,
            "timeout_seconds": 30,
            "enabled": True,
        },
    )
    assert created.status_code == 201
    assert "api_key" not in created.json()
    profile_id = created.json()["id"]
    listed = client.get("/api/admin/llm/profiles", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["active_profile_id"] == profile_id
    activated = client.post(
        f"/api/admin/llm/profiles/{profile_id}/activate",
        headers=headers,
    )
    assert activated.status_code == 200
