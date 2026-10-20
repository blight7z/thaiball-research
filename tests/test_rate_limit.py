from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from api.core import rate_limit
from api.core.config import get_settings


def _request(forwarded_for: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/chat",
            "headers": [(b"x-forwarded-for", forwarded_for.encode("ascii"))],
            "client": ("10.0.0.1", 50000),
        }
    )


class LlmRateLimitTests(unittest.TestCase):
    def setUp(self) -> None:
        overrides = {
            "LLM_REQUESTS_PER_MINUTE": "2",
            "LLM_GLOBAL_REQUESTS_PER_MINUTE": "3",
        }
        env = patch.dict("os.environ", overrides)
        env.start()
        self.addCleanup(env.stop)
        get_settings.cache_clear()
        self.addCleanup(get_settings.cache_clear)
        rate_limit.reset_rate_limit_state()
        self.addCleanup(rate_limit.reset_rate_limit_state)
        self.now = 1000.0
        clock = patch.object(rate_limit, "monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def test_per_client_limit_applies_to_repeated_key(self) -> None:
        rate_limit.enforce_llm_rate_limit(_request("203.0.113.7"))
        rate_limit.enforce_llm_rate_limit(_request("203.0.113.7"))

        with self.assertRaises(HTTPException) as raised:
            rate_limit.enforce_llm_rate_limit(_request("203.0.113.7"))
        self.assertEqual(raised.exception.status_code, 429)
        self.assertIn("Retry-After", raised.exception.headers)

    def test_forged_forwarded_for_rotation_cannot_exceed_global_limit(self) -> None:
        for index in range(3):
            rate_limit.enforce_llm_rate_limit(_request(f"198.51.100.{index}"))

        with self.assertRaises(HTTPException) as raised:
            rate_limit.enforce_llm_rate_limit(_request("198.51.100.250"))
        self.assertEqual(raised.exception.status_code, 429)

    def test_rejected_and_expired_keys_do_not_accumulate(self) -> None:
        for index in range(3):
            rate_limit.enforce_llm_rate_limit(_request(f"198.51.100.{index}"))
        for index in range(50):
            with self.assertRaises(HTTPException):
                rate_limit.enforce_llm_rate_limit(_request(f"192.0.2.{index}"))
        self.assertEqual(len(rate_limit._requests), 3)

        self.now += 61.0
        rate_limit.enforce_llm_rate_limit(_request("203.0.113.9"))
        self.assertEqual(list(rate_limit._requests), ["203.0.113.9"])


if __name__ == "__main__":
    unittest.main()
