from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, Request, Response

from .config import Settings


AUTH_EXEMPT_PATHS = {
    "/api/health",
    "/api/auth/feishu/start",
    "/api/auth/feishu/callback",
    "/api/auth/logout",
}


def validate_auth_settings(settings: Settings) -> None:
    if settings.auth_mode not in {"disabled", "token", "feishu"}:
        raise RuntimeError("REPRODUTY_AUTH_MODE 必须是 disabled、token 或 feishu")
    if settings.auth_mode == "token" and not settings.access_token:
        raise RuntimeError("token 认证模式需要配置 REPRODUTY_ACCESS_TOKEN")
    if settings.auth_mode == "feishu":
        missing = [
            name
            for name, value in {
                "FEISHU_APP_ID": settings.feishu_app_id,
                "FEISHU_APP_SECRET": settings.feishu_app_secret,
                "FEISHU_REDIRECT_URI": settings.feishu_redirect_uri,
                "REPRODUTY_SESSION_SECRET": settings.session_secret,
            }.items()
            if not value
        ]
        if missing:
            raise RuntimeError(f"飞书登录配置不完整：{', '.join(missing)}")
        if not settings.feishu_allowed_tenant_keys:
            raise RuntimeError("飞书登录必须配置 FEISHU_ALLOWED_TENANT_KEYS")


@dataclass(frozen=True)
class AuthUser:
    open_id: str
    name: str
    avatar_url: str
    tenant_key: str

    def as_dict(self) -> dict[str, str]:
        return {
            "open_id": self.open_id,
            "name": self.name,
            "avatar_url": self.avatar_url,
            "tenant_key": self.tenant_key,
        }


class FeishuAuth:
    authorize_endpoint = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
    token_endpoint = "https://accounts.feishu.cn/oauth/v3/token"
    user_info_endpoint = "https://open.feishu.cn/open-apis/authen/v1/user_info"

    def __init__(self, settings: Settings):
        self.settings = settings

    def authorization_url(self, return_to: str = "/") -> str:
        if not self.settings.feishu_app_id or not self.settings.feishu_redirect_uri:
            raise HTTPException(
                status_code=503,
                detail="飞书登录未配置：请设置 FEISHU_APP_ID 和 FEISHU_REDIRECT_URI",
            )
        state = self._sign_state(return_to)
        query = urlencode(
            {
                "client_id": self.settings.feishu_app_id,
                "response_type": "code",
                "redirect_uri": self.settings.feishu_redirect_uri,
                "state": state,
            }
        )
        return f"{self.authorize_endpoint}?{query}"

    async def exchange_code(self, code: str) -> AuthUser:
        if not self.settings.feishu_app_id or not self.settings.feishu_app_secret:
            raise HTTPException(
                status_code=503,
                detail="飞书登录未配置：请设置 FEISHU_APP_ID 和 FEISHU_APP_SECRET",
            )
        async with httpx.AsyncClient(timeout=20) as client:
            token_response = await client.post(
                self.token_endpoint,
                headers={"Content-Type": "application/json; charset=utf-8"},
                json={
                    "grant_type": "authorization_code",
                    "client_id": self.settings.feishu_app_id,
                    "client_secret": self.settings.feishu_app_secret,
                    "code": code,
                    "redirect_uri": self.settings.feishu_redirect_uri,
                },
            )
            token_data = token_response.json()
            if token_response.status_code >= 400 or token_data.get("code", 0) != 0:
                raise HTTPException(status_code=401, detail="飞书授权码交换失败")
            payload = token_data.get("data", token_data)
            access_token = payload.get("access_token")
            if not access_token:
                raise HTTPException(status_code=401, detail="飞书未返回 access_token")

            user_response = await client.get(
                self.user_info_endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            user_data = user_response.json()
            if user_response.status_code >= 400 or user_data.get("code", 0) != 0:
                raise HTTPException(status_code=401, detail="获取飞书用户信息失败")

        user = user_data.get("data", user_data)
        tenant_key = str(user.get("tenant_key") or "")
        allowed_keys = self.settings.feishu_allowed_tenant_keys
        if not allowed_keys or tenant_key not in allowed_keys:
            raise HTTPException(status_code=403, detail="当前飞书租户未被允许访问")
        return AuthUser(
            open_id=str(user.get("open_id") or ""),
            name=str(user.get("name") or user.get("en_name") or "飞书用户"),
            avatar_url=str(
                user.get("avatar_middle")
                or user.get("avatar_url")
                or user.get("avatar_thumb")
                or ""
            ),
            tenant_key=tenant_key,
        )

    def create_session(self, user: AuthUser) -> str:
        payload = {
            "v": 1,
            "exp": int(time.time()) + self.settings.session_max_age,
            **user.as_dict(),
        }
        return self._pack(payload, self.settings.session_secret)

    def read_session(self, request: Request) -> AuthUser | None:
        raw = request.cookies.get(self.settings.session_cookie)
        if not raw or not self.settings.session_secret:
            return None
        payload = self._unpack(raw, self.settings.session_secret)
        if payload is None or int(payload.get("exp", 0)) < int(time.time()):
            return None
        tenant_key = str(payload.get("tenant_key") or "")
        if tenant_key not in self.settings.feishu_allowed_tenant_keys:
            return None
        return AuthUser(
            open_id=str(payload.get("open_id") or ""),
            name=str(payload.get("name") or "飞书用户"),
            avatar_url=str(payload.get("avatar_url") or ""),
            tenant_key=tenant_key,
        )

    def set_session_cookie(self, response: Response, user: AuthUser) -> None:
        response.set_cookie(
            key=self.settings.session_cookie,
            value=self.create_session(user),
            max_age=self.settings.session_max_age,
            httponly=True,
            secure=self.settings.cookie_secure,
            samesite="lax",
            path="/",
        )

    def clear_session_cookie(self, response: Response) -> None:
        response.delete_cookie(
            key=self.settings.session_cookie,
            path="/",
            secure=self.settings.cookie_secure,
            httponly=True,
            samesite="lax",
        )

    def verify_state(self, state: str) -> str:
        payload = self._unpack(state, self.settings.session_secret)
        if payload is None or int(payload.get("exp", 0)) < int(time.time()):
            raise HTTPException(status_code=400, detail="登录状态已过期")
        return_to = str(payload.get("return_to") or "/")
        if not return_to.startswith("/") or return_to.startswith("//"):
            return "/"
        return return_to

    def _sign_state(self, return_to: str) -> str:
        safe_return_to = return_to if return_to.startswith("/") and not return_to.startswith("//") else "/"
        payload = {
            "v": 1,
            "exp": int(time.time()) + 300,
            "nonce": secrets.token_urlsafe(18),
            "return_to": safe_return_to,
        }
        return self._pack(payload, self.settings.session_secret)

    @staticmethod
    def _pack(payload: dict[str, Any], secret: str) -> str:
        if not secret:
            raise HTTPException(status_code=503, detail="未配置 REPRODUTY_SESSION_SECRET")
        body = base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).rstrip(b"=")
        signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
        encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=")
        return f"{body.decode()}.{encoded_signature.decode()}"

    @staticmethod
    def _unpack(token: str, secret: str) -> dict[str, Any] | None:
        if not secret:
            return None
        try:
            body, signature = token.split(".", 1)
            expected = base64.urlsafe_b64encode(
                hmac.new(secret.encode("utf-8"), body.encode(), hashlib.sha256).digest()
            ).rstrip(b"=")
            if not hmac.compare_digest(expected.decode(), signature):
                return None
            padding = "=" * (-len(body) % 4)
            payload = json.loads(base64.urlsafe_b64decode(body + padding))
            return payload if isinstance(payload, dict) else None
        except (ValueError, TypeError, json.JSONDecodeError):
            return None
