from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import data
from api.core.config import get_settings
from api.core.gemini import stream_chat
from api.core.rate_limit import DAILY_LLM_CAP_REASON, reset_rate_limit_state
from api.main import app

_BANGKOK = timezone(timedelta(hours=7))
_DAY_ONE_LATE = datetime(2026, 12, 10, 23, 59, tzinfo=_BANGKOK)
_DAY_TWO_EARLY = datetime(2026, 12, 11, 0, 1, tzinfo=_BANGKOK)


class _CountingModels:
    def __init__(self) -> None:
        self.calls = 0

    def generate_content_stream(self, **_kwargs):
        self.calls += 1
        return [SimpleNamespace(text="Gemini answer")]

    def generate_content(self, **_kwargs):
        self.calls += 1
        sections = "\n".join(f"## Section {index}\nBody {index}" for index in range(9))
        return SimpleNamespace(text=sections)


class _CountingClient:
    def __init__(self) -> None:
        self.models = _CountingModels()


class DailyLlmCapTests(unittest.TestCase):
    def setUp(self) -> None:
        env = patch.dict("os.environ", {"LLM_DAILY_REQUEST_CAP": "2"})
        env.start()
        get_settings.cache_clear()
        reset_rate_limit_state()
        self.addCleanup(get_settings.cache_clear)
        self.addCleanup(env.stop)
        self.addCleanup(reset_rate_limit_state)

        self.gemini = _CountingClient()
        client_patch = patch(
            "api.core.gemini._client_with_status",
            return_value=(self.gemini, None),
        )
        client_patch.start()
        self.addCleanup(client_patch.stop)

        self.clock = [_DAY_ONE_LATE]
        clock_patch = patch("api.core.rate_limit._now", side_effect=lambda: self.clock[0])
        clock_patch.start()
        self.addCleanup(clock_patch.stop)

        self.client = TestClient(app)

    def _chat(self):
        response = self.client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "Bissoli เหมาะกับ Buriram เพราะอะไร?"}]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.text

    def test_request_over_cap_uses_fallback_without_calling_gemini(self) -> None:
        first = self._chat()
        second = self._chat()
        third = self._chat()

        self.assertIn('"generation_mode": "gemini"', first)
        self.assertIn('"generation_mode": "gemini"', second)
        self.assertIn('"generation_mode": "local_evidence_fallback"', third)
        self.assertIn(f'"fallback_reason": "{DAILY_LLM_CAP_REASON}"', third)
        self.assertTrue(third.rstrip().endswith("data: [DONE]"))
        self.assertEqual(self.gemini.models.calls, 2)

    def test_counter_resets_on_next_bangkok_day(self) -> None:
        self._chat()
        self._chat()
        capped = self._chat()
        self.assertIn(DAILY_LLM_CAP_REASON, capped)

        self.clock[0] = _DAY_TWO_EARLY
        next_day = self._chat()

        self.assertIn('"generation_mode": "gemini"', next_day)
        self.assertEqual(self.gemini.models.calls, 3)

    def test_report_route_shares_the_same_counter(self) -> None:
        self._chat()
        self._chat()
        player_id = data.players()[0]["id"]

        response = self.client.post("/explain/report", json={"player_id": player_id})

        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["is_mock"])
        self.assertEqual(self.gemini.models.calls, 2)

    def test_direct_generation_is_not_counted(self) -> None:
        self._chat()
        self._chat()

        async def collect():
            messages = [{"role": "user", "content": "Explain Bissoli"}]
            return [event async for event in stream_chat(messages, {})]

        events = asyncio.run(collect())

        self.assertEqual(events[0]["generation_mode"], "gemini")
        self.assertEqual(self.gemini.models.calls, 3)


if __name__ == "__main__":
    unittest.main()
