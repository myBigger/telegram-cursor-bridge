"""Telegram Bot API (getUpdates long polling, sendMessage)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx


class TelegramClient:
    def __init__(self, token: str, *, poll_timeout_sec: int = 50) -> None:
        self._base = f"https://api.telegram.org/bot{token}"
        self._poll_timeout = poll_timeout_sec

    async def get_updates(self, offset: Optional[int]) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"timeout": self._poll_timeout}
        if offset is not None:
            params["offset"] = offset
        async with httpx.AsyncClient(timeout=self._poll_timeout + 15) as client:
            r = await client.get(f"{self._base}/getUpdates", params=params)
            r.raise_for_status()
            data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"getUpdates failed: {data}")
        return list(data.get("result") or [])

    async def send_message(
        self,
        *,
        chat_id: int,
        text: str,
        reply_to_message_id: Optional[int] = None,
    ) -> None:
        chunks = _split_telegram_text(text, max_len=4000)
        async with httpx.AsyncClient(timeout=60) as client:
            for i, chunk in enumerate(chunks):
                payload: Dict[str, Any] = {"chat_id": chat_id, "text": chunk}
                if reply_to_message_id is not None and i == 0:
                    payload["reply_to_message_id"] = reply_to_message_id
                r = await client.post(f"{self._base}/sendMessage", json=payload)
                if not r.json().get("ok"):
                    r.raise_for_status()


def _split_telegram_text(text: str, *, max_len: int) -> List[str]:
    if len(text) <= max_len:
        return [text]
    parts: List[str] = []
    cur = ""
    for line in text.splitlines(keepends=True):
        if len(cur) + len(line) > max_len:
            if cur:
                parts.append(cur)
            # hard-split very long single line
            while len(line) > max_len:
                parts.append(line[:max_len])
                line = line[max_len:]
            cur = line
        else:
            cur += line
    if cur:
        parts.append(cur)
    return parts
