"""FeelFit Cloud API client with RSA authentication and multi-account support."""

import base64
import time
import urllib.parse
from typing import Any

import httpx
from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA

BASE_URL = "https://feelfit.qnclouds.com/api/v4"

PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQC+25I2upukpfQ7rIaaTZtVE744
u2zV+HaagrUhDOTq8fMVf9yFQvEZh2/HKxFudUxP0dXUa8F6X4XmWumHdQnum3zm
Jr04fz2b2WCcN0ta/rbF2nYAnMVAk2OJVZAMudOiMWhcxV1nNJiKgTNNr13de0EQ
IiOL2CUBzu+HmIfUbQIDAQAB
-----END PUBLIC KEY-----"""

DEFAULT_PARAMS: dict[str, str] = {
    "app_revision": "4.16.0",
    "html_version": "14.16.0",
    "cellphone_type": "samsung SM-T510",
    "system_type": "11_30",
    "zone": "America/Santiago",
    "area_code": "CL",
    "locale": "es",
    "app_id": "Feelfit",
    "platform": "android",
}

COMMON_HEADERS: dict[str, str] = {
    "Accept-Encoding": "gzip",
    "Connection": "Keep-Alive",
    "Host": "feelfit.qnclouds.com",
    "User-Agent": "okhttp/4.9.1",
}


class FeelFitClient:
    """API client for a single FeelFit account."""

    def __init__(self, email: str, password: str) -> None:
        self.email = email
        self._password = password
        self._token: str | None = None
        self._token_expires: float = 0
        self._user_id: str | None = None
        self._user_info: dict[str, Any] = {}

    @property
    def is_authenticated(self) -> bool:
        return self._token is not None and time.time() < self._token_expires

    def _encrypt_password(self) -> str:
        rsa_key = RSA.import_key(PUBLIC_KEY)
        cipher = PKCS1_v1_5.new(rsa_key)
        encrypted = cipher.encrypt(self._password.encode("utf-8"))
        return base64.b64encode(encrypted).decode("utf-8")

    def _build_url(self, path: str, extra: dict[str, str] | None = None) -> str:
        params = dict(DEFAULT_PARAMS)
        if extra:
            params.update(extra)
        query = urllib.parse.urlencode(params)
        return f"{BASE_URL}{path}?{query}"

    def _auth_headers(self) -> dict[str, str]:
        headers = dict(COMMON_HEADERS)
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    async def login(self) -> dict[str, Any]:
        encrypted_pw = self._encrypt_password()
        url = self._build_url("/users/sign_in")
        headers = {
            **COMMON_HEADERS,
            "Authorization": "Bearer",
            "Content-Type": "application/json;charset=UTF-8",
        }
        payload = {"email": self.email, "password": encrypted_pw}

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            result = resp.json()

        if str(result.get("code")) not in ("200", "0"):
            raise Exception(f"Login failed for {self.email}: {result.get('msg', result)}")

        data = result.get("data", {})
        token_info = data.get("token_info", {})
        self._token = token_info.get("token")
        self._token_expires = time.time() + float(token_info.get("remaining_time", 0))
        self._user_info = data.get("user_info", {})
        self._user_id = str(self._user_info.get("user_id", ""))
        return data

    async def _ensure_auth(self) -> None:
        if not self.is_authenticated:
            await self.login()

    async def _get(self, path: str, extra: dict[str, str] | None = None) -> dict[str, Any]:
        await self._ensure_auth()
        url = self._build_url(path, extra)
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(url, headers=self._auth_headers())
            resp.raise_for_status()
            result = resp.json()

        if isinstance(result, dict) and "data" in result:
            return result["data"]
        return result

    async def get_profile(self) -> dict[str, Any]:
        data = await self._get("/users/get_primary_user")
        if "user_info" in data:
            self._user_info = data["user_info"]
            self._user_id = str(self._user_info.get("user_id", ""))
        return data

    async def get_sub_users(self) -> list[dict[str, Any]]:
        data = await self._get("/sub_users/list_sub_user")
        if isinstance(data, dict):
            return data.get("sub_users") or data.get("users") or []
        if isinstance(data, list):
            return data
        return []

    async def get_measurements(self, last_updated_at: int = 0) -> dict[str, Any]:
        await self._ensure_auth()
        extra = {
            "user_id": self._user_id or "",
            "last_updated_at": str(last_updated_at),
            "last_measurement_id": "0",
        }
        return await self._get("/measurements/list_measurement", extra)

    async def get_devices(self) -> dict[str, Any]:
        return await self._get("/device_binds/list_device_bind")

    async def get_goals(self) -> dict[str, Any]:
        await self._ensure_auth()
        extra = {"user_id": self._user_id or ""}
        return await self._get("/goals/list_goal", extra)

    async def get_user_settings(self) -> dict[str, Any]:
        return await self._get("/user_settings/show_common_setting")

    def summary(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "user_id": self._user_id,
            "authenticated": self.is_authenticated,
            "account_name": self._user_info.get("account_name", ""),
        }
