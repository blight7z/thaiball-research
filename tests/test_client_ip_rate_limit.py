from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import data
from api.core.config import get_settings
from api.core.rate_limit import CLIENT_IP_HEADER, reset_rate_limit_state
from api.main import app, create_app
from api.ml.learned_similarity import reset_cache as reset_similarity_cache

_CHAT_BODY = {"messages": [{"role": "user", "content": "Bissoli เหมาะกับ Buriram เพราะอะไร?"}]}
_TOKEN = "test-deployment-token"


def _spoofed_ip(index: int) -> str:
    return f"203.0.113.{index + 1}"


class _RateLimitCase(unittest.TestCase):
    def setUp(self) -> None:
        reset_rate_limit_state()
        self.addCleanup(reset_rate_limit_state)
        gemini = patch(
            "api.core.gemini._client_with_status",
            return_value=(None, "api_key_not_configured"),
        )
        gemini.start()
        self.addCleanup(gemini.stop)

    def _post_eleven(self, client: TestClient, headers_for) -> list[int]:
        return [
            client.post("/chat", json=_CHAT_BODY, headers=headers_for(index)).status_code
            for index in range(11)
        ]


class LocalClientIpTests(_RateLimitCase):
    def test_spoofed_forwarded_for_cannot_dodge_limit(self) -> None:
        statuses = self._post_eleven(
            TestClient(app),
            lambda index: {"x-forwarded-for": f"{_spoofed_ip(index)}, 10.0.0.1"},
        )

        self.assertEqual(statuses[:10], [200] * 10)
        self.assertEqual(statuses[10], 429)

    def test_proxy_header_without_token_is_ignored(self) -> None:
        statuses = self._post_eleven(
            TestClient(app),
            lambda index: {CLIENT_IP_HEADER: _spoofed_ip(index)},
        )

        self.assertEqual(statuses[10], 429)


class ProxiedClientIpTests(_RateLimitCase):
    def setUp(self) -> None:
        super().setUp()
        overrides = {
            "APP_ENV": "production",
            "ENABLE_OUTCOME_EXPERIMENTS": "false",
            "REQUIRE_DEPLOYMENT_TOKEN": "true",
            "DEPLOYMENT_API_TOKEN": _TOKEN,
        }
        env = patch.dict("os.environ", overrides)
        env.start()
        self.addCleanup(self._reset_caches)
        self.addCleanup(env.stop)
        self._reset_caches()
        self.client = TestClient(create_app())

    @staticmethod
    def _reset_caches() -> None:
        get_settings.cache_clear()
        reset_similarity_cache()
        data.reset_cache()

    def _proxied(self, client_ip: str, spoofed: str) -> dict[str, str]:
        return {
            "x-deployment-token": _TOKEN,
            CLIENT_IP_HEADER: client_ip,
            "x-forwarded-for": spoofed,
        }

    def test_same_client_is_one_key_despite_changing_forwarded_for(self) -> None:
        statuses = self._post_eleven(
            self.client,
            lambda index: self._proxied("198.51.100.7", _spoofed_ip(index)),
        )

        self.assertEqual(statuses[:10], [200] * 10)
        self.assertEqual(statuses[10], 429)

    def test_different_clients_behind_proxy_have_separate_limits(self) -> None:
        for index in range(10):
            response = self.client.post(
                "/chat", json=_CHAT_BODY, headers=self._proxied("198.51.100.7", _spoofed_ip(index))
            )
            self.assertEqual(response.status_code, 200, response.text)

        other_client = self.client.post(
            "/chat", json=_CHAT_BODY, headers=self._proxied("198.51.100.8", _spoofed_ip(0))
        )

        self.assertEqual(other_client.status_code, 200, other_client.text)


if __name__ == "__main__":
    unittest.main()
