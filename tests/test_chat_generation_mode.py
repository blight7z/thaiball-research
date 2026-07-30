from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.core.gemini import stream_chat
from api.main import app


class _FakeModels:
    def __init__(self, stream):
        self._stream = stream

    def generate_content_stream(self, **_kwargs):
        return self._stream


class _FakeClient:
    def __init__(self, stream):
        self.models = _FakeModels(stream)


async def _events(client, reason=None):
    messages = [{"role": "user", "content": "Explain Bissoli"}]
    with patch(
        "api.core.gemini._client_with_status",
        return_value=(client, reason),
    ):
        return [event async for event in stream_chat(messages, {})]


class ChatGenerationModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_client_reports_local_evidence_fallback(self) -> None:
        events = await _events(None, "api_key_not_configured")

        self.assertEqual(events[0]["generation_mode"], "local_evidence_fallback")
        self.assertEqual(events[0]["fallback_reason"], "api_key_not_configured")
        self.assertIsNone(events[0]["generation_model"])
        self.assertTrue(events[1]["delta"])

    async def test_successful_provider_reports_gemini_and_model(self) -> None:
        client = _FakeClient(
            [SimpleNamespace(text="คำตอบ"), SimpleNamespace(text="จาก Gemini")]
        )
        events = await _events(client)

        self.assertEqual(events[0]["generation_mode"], "gemini")
        self.assertEqual(events[0]["generation_model"], "gemini-3.5-flash-lite")
        self.assertIsNone(events[0]["fallback_reason"])
        self.assertEqual(
            "".join(event.get("delta", "") for event in events),
            "คำตอบจาก Gemini",
        )

    async def test_empty_provider_response_falls_back(self) -> None:
        events = await _events(_FakeClient([]))

        self.assertEqual(events[0]["generation_mode"], "local_evidence_fallback")
        self.assertEqual(events[0]["fallback_reason"], "empty_provider_response")
        self.assertTrue(events[1]["delta"])

    async def test_partial_provider_failure_never_mixes_answers(self) -> None:
        def broken_stream():
            yield SimpleNamespace(text="partial provider answer")
            raise RuntimeError("429 quota")

        events = await _events(_FakeClient(broken_stream()))
        combined = "".join(event.get("delta", "") for event in events)

        self.assertEqual(events[0]["generation_mode"], "local_evidence_fallback")
        self.assertEqual(events[0]["fallback_reason"], "quota_or_rate_limited")
        self.assertNotIn("partial provider answer", combined)
        self.assertTrue(combined)


class ChatSseContractTests(unittest.TestCase):
    def test_sse_exposes_generator_and_current_methodology_name(self) -> None:
        client = TestClient(app)
        with patch(
            "api.core.gemini._client_with_status",
            return_value=(None, "api_key_not_configured"),
        ):
            response = client.post(
                "/chat",
                json={
                    "messages": [
                        {
                            "role": "user",
                            "content": "Bissoli เหมาะกับ Buriram เพราะอะไร?",
                        }
                    ]
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn('"generation_mode": "local_evidence_fallback"', response.text)
        self.assertIn("Tactical Requirement Fit V3.1 methodology", response.text)
        self.assertNotIn("Compatibility V3", response.text)
        self.assertNotIn("your-api-key", response.text)


if __name__ == "__main__":
    unittest.main()
