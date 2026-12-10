from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.core.gemini import CHAT_PROMPT_HISTORY_MESSAGES
from api.core.rate_limit import reset_rate_limit_state
from api.main import app
from api.schemas import (
    CHAT_HISTORY_WINDOW,
    CHAT_MESSAGE_MAX_CHARS,
    CHAT_MESSAGES_HARD_CAP,
)


class _RecordingModels:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def generate_content_stream(self, **kwargs):
        self.prompts.append(kwargs["contents"])
        return [SimpleNamespace(text="Gemini answer")]


class _RecordingClient:
    def __init__(self) -> None:
        self.models = _RecordingModels()


def _conversation(turns: int, assistant_text: str = "Previous answer") -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for turn in range(turns):
        messages.append({"role": "user", "content": f"Question number {turn}"})
        messages.append({"role": "assistant", "content": f"{assistant_text} {turn}"})
    messages.append({"role": "user", "content": "Bissoli เหมาะกับ Buriram เพราะอะไร?"})
    return messages


class ChatHistoryLimitTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_rate_limit_state()
        self.client = TestClient(app)
        self.gemini = _RecordingClient()
        patcher = patch(
            "api.core.gemini._client_with_status",
            return_value=(self.gemini, None),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(reset_rate_limit_state)

    def _post(self, messages: list[dict[str, str]]):
        return self.client.post("/chat", json={"messages": messages})

    def test_thirty_message_history_streams_to_done(self) -> None:
        messages = _conversation(turns=15)[:30]
        messages[-1] = {"role": "user", "content": "Latest question about Bissoli"}
        self.assertEqual(len(messages), 30)

        response = self._post(messages)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('"generation_mode": "gemini"', response.text)
        self.assertIn("Gemini answer", response.text)
        self.assertTrue(response.text.rstrip().endswith("data: [DONE]"))
        prompt = self.gemini.models.prompts[-1]
        self.assertIn("Latest question about Bissoli", prompt)
        self.assertNotIn("Question number 0", prompt)

    def test_long_assistant_answer_in_history_does_not_fail(self) -> None:
        long_answer = "ก" * (CHAT_MESSAGE_MAX_CHARS * 2)

        response = self._post(_conversation(turns=3, assistant_text=long_answer))

        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.text.rstrip().endswith("data: [DONE]"))

    def test_user_message_over_limit_is_still_rejected(self) -> None:
        response = self._post(
            [{"role": "user", "content": "x" * (CHAT_MESSAGE_MAX_CHARS + 1)}]
        )

        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.gemini.models.prompts, [])

    def test_abnormally_large_history_is_rejected(self) -> None:
        messages = [
            {"role": "user", "content": f"Question {index}"}
            for index in range(CHAT_MESSAGES_HARD_CAP + 1)
        ]

        response = self._post(messages)

        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.gemini.models.prompts, [])

    def test_request_window_covers_prompt_history(self) -> None:
        self.assertGreaterEqual(CHAT_HISTORY_WINDOW, CHAT_PROMPT_HISTORY_MESSAGES)


if __name__ == "__main__":
    unittest.main()
