from dataclasses import replace
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.auth import AuthUser, FeishuAuth, validate_auth_settings


def _auth_settings(test_settings):
    return replace(
        test_settings,
        auth_mode="feishu",
        session_secret="test-session-secret-" * 4,
        feishu_app_id="cli_test",
        feishu_app_secret="secret",
        feishu_redirect_uri="https://reproduty.lab.internal/api/auth/feishu/callback",
        feishu_allowed_tenant_keys=("tenant_lab",),
    )


def test_authorization_url_contains_signed_state(test_settings):
    auth = FeishuAuth(_auth_settings(test_settings))
    parsed = urlparse(auth.authorization_url("/tasks?view=mine"))
    query = parse_qs(parsed.query)
    assert parsed.path == "/oauth/v3/authorize"
    assert query["client_id"] == ["cli_test"]
    assert query["response_type"] == ["code"]
    assert auth.verify_state(query["state"][0]) == "/tasks?view=mine"


def test_tampered_state_is_rejected(test_settings):
    auth = FeishuAuth(_auth_settings(test_settings))
    state = auth.authorization_url("/")
    state_value = parse_qs(urlparse(state).query)["state"][0]
    with pytest.raises(HTTPException):
        auth.verify_state(state_value + "x")


def test_session_roundtrip(test_settings):
    auth = FeishuAuth(_auth_settings(test_settings))
    user = AuthUser("ou_test", "测试用户", "", "tenant_lab")
    token = auth.create_session(user)
    payload = auth._unpack(token, auth.settings.session_secret)
    assert payload is not None
    assert payload["open_id"] == "ou_test"
    assert payload["tenant_key"] == "tenant_lab"


def _request_with_session(auth, token):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [
                (b"cookie", f"{auth.settings.session_cookie}={token}".encode("latin-1"))
            ],
        }
    )


def test_expired_session_is_rejected(test_settings):
    auth = FeishuAuth(_auth_settings(test_settings))
    token = auth._pack(
        {
            "v": 1,
            "exp": int(time.time()) - 1,
            "open_id": "ou_test",
            "name": "测试用户",
            "avatar_url": "",
            "tenant_key": "tenant_lab",
        },
        auth.settings.session_secret,
    )
    assert auth.read_session(_request_with_session(auth, token)) is None


def test_foreign_tenant_session_is_rejected(test_settings):
    auth = FeishuAuth(_auth_settings(test_settings))
    token = auth.create_session(AuthUser("ou_test", "测试用户", "", "tenant_other"))
    assert auth.read_session(_request_with_session(auth, token)) is None


@pytest.mark.parametrize("return_to", ["https://evil.example", "//evil.example"])
def test_oauth_return_url_is_restricted_to_local_paths(test_settings, return_to):
    auth = FeishuAuth(_auth_settings(test_settings))
    state = parse_qs(urlparse(auth.authorization_url(return_to)).query)["state"][0]
    assert auth.verify_state(state) == "/"


def test_unconfigured_feishu_login_fails_clearly(test_settings):
    auth = FeishuAuth(replace(test_settings, feishu_app_id="", feishu_redirect_uri=""))
    with pytest.raises(HTTPException) as error:
        auth.authorization_url("/")
    assert error.value.status_code == 503


def test_token_mode_requires_token(test_settings):
    settings = replace(test_settings, auth_mode="token", access_token="")
    with pytest.raises(RuntimeError, match="REPRODUTY_ACCESS_TOKEN"):
        validate_auth_settings(settings)
