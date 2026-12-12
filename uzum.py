"""Uzum seller API client.

Endpointlar seller.uzum.uz frontend kodidan olingan (2026-11-22).
"""
import re
import time

import httpx

from config import UZUM_API, UZUM_OAUTH_BASIC


class UzumAuthError(Exception):
    pass


class UzumRateLimited(Exception):
    pass


class UzumApiError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def normalize_login(login: str) -> str:
    login = login.strip()
    if "@" in login:
        return login
    digits = re.sub(r"\D", "", login)
    if len(digits) == 9:
        digits = "998" + digits
    return digits


def _tokens(data: dict) -> tuple[str, str, int]:
    if "access_token" not in data:
        # Masalan, SMS tasdiqlash talab qilinsa - javob boshqacha bo'ladi
        raise UzumAuthError(f"Kutilmagan javob: {sorted(data.keys())}")
    expires_at = int(time.time()) + int(data.get("expires_in", 3600))
    return data["access_token"], data.get("refresh_token", ""), expires_at


class UzumClient:
    def __init__(self):
        self.http = httpx.AsyncClient(
            base_url=UZUM_API,
            timeout=20,
            headers={"Accept": "application/json", "Accept-Language": "uz-UZ"},
        )

    async def close(self):
        await self.http.aclose()

    async def _oauth(self, form: dict) -> tuple[str, str, int]:
        r = await self.http.post(
            "/oauth/token",
            data=form,
            headers={"Authorization": f"Basic {UZUM_OAUTH_BASIC}"},
        )
        if r.status_code in (400, 401):
            raise UzumAuthError(f"HTTP {r.status_code}")
        r.raise_for_status()
        return _tokens(r.json())

    async def login(self, login: str, password: str):
        return await self._oauth({
            "grant_type": "password",
            "username": normalize_login(login),
            "password": password,
            "referer": "",
        })

    async def refresh(self, refresh_token: str):
        return await self._oauth({"grant_type": "refresh_token", "refresh_token": refresh_token})

    async def _call(self, method: str, path: str, token: str, **kw):
        r = await self.http.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kw)
        if r.status_code == 401:
            raise UzumAuthError("HTTP 401")
        if r.status_code == 429:
            raise UzumRateLimited()
        if r.status_code >= 400:
            raise UzumApiError(f"HTTP {r.status_code} {path}: {r.text[:500]}", r.status_code)
        return r.json()

    async def get_slots(self, token: str, shop_id: int, invoice_id: int, pool_source: str) -> list[dict]:
        data = await self._call(
            "POST", f"/seller/shop/{shop_id}/v2/invoice/time-slot/get", token,
            # Sayt ham hozirgi vaqt + 1 soat yuboradi; o'tgan vaqt "validation-failed-001" beradi
            json={"invoiceIds": [invoice_id], "poolSource": pool_source, "timeFrom": int(time.time() * 1000) + 3_600_000},
        )
        return (data.get("payload") or {}).get("timeSlots") or []

    async def set_slot(self, token: str, shop_id: int, invoice_id: int, stock_id, pool_source: str, time_from: int):
        return await self._call(
            "POST", f"/seller/shop/{shop_id}/v2/invoice/time-slot/set", token,
            json={"timeFrom": time_from, "invoiceIds": [invoice_id], "stockId": stock_id, "poolSource": pool_source},
        )

    async def raw_invoices(self, token: str, shop_id: int):
        return await self._call("GET", f"/seller/shop/{shop_id}/invoice", token, params={"page": 0, "size": 50})

    async def list_invoices(self, token: str, shop_id: int) -> list[dict]:
        data = await self.raw_invoices(token, shop_id)
        if isinstance(data, list):
            return data
        payload = data.get("payload", data)
        if isinstance(payload, list):
            return payload
        for key in ("invoices", "content", "items", "list"):
            if isinstance(payload.get(key), list):
                return payload[key]
        return []

    async def list_shops(self, token: str) -> list[tuple[int, str]]:
        """Akkauntdagi do'konlar: [(id, nomi)]. Frontend: GET /seller/shop/ -> [{id, shopTitle, ...}]."""
        data = await self._call("GET", "/seller/shop/", token)
        if isinstance(data, dict):
            data = data.get("payload", data)
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), [])
        shops = []
        for s in data if isinstance(data, list) else []:
            if isinstance(s, dict) and s.get("id"):
                shops.append((int(s["id"]), str(s.get("shopTitle") or s.get("title") or s["id"])))
        return shops
