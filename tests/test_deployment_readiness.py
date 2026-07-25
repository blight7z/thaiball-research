from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import data
from api.core.config import get_settings
from api.main import app, create_app
from api.ml.learned_similarity import reset_cache as reset_similarity_cache


class DeploymentReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_readiness_confirms_final_scope_data_and_similarity_model(self) -> None:
        response = self.client.get("/ready")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "ready")
        self.assertTrue(body["checks"]["players_loaded"])
        self.assertTrue(body["checks"]["teams_loaded"])
        self.assertTrue(body["checks"]["similarity_v3_loaded"])
        self.assertIn("similarity_v3_loaded", body["required_checks"])
        self.assertNotIn("legacy_outcome_models_loaded", body["checks"])
        self.assertNotIn("epl_outcome_models_loaded", body["checks"])

    def test_production_readiness_rejects_missing_similarity_model(self) -> None:
        overrides = {
            "APP_ENV": "production",
            "ENABLE_OUTCOME_EXPERIMENTS": "false",
            "MODEL_DIR": "api/models-does-not-exist",
        }
        with patch.dict("os.environ", overrides):
            get_settings.cache_clear()
            reset_similarity_cache()
            data.reset_cache()
            isolated = TestClient(create_app())
            response = isolated.get("/ready")
            self.assertEqual(response.status_code, 503, response.text)
            self.assertEqual(response.json()["status"], "not_ready")

        get_settings.cache_clear()
        reset_similarity_cache()
        data.reset_cache()

    def test_production_deployment_token_protects_research_endpoints(self) -> None:
        overrides = {
            "APP_ENV": "production",
            "ENABLE_OUTCOME_EXPERIMENTS": "false",
            "REQUIRE_DEPLOYMENT_TOKEN": "true",
            "DEPLOYMENT_API_TOKEN": "test-deployment-token",
        }
        try:
            with patch.dict("os.environ", overrides):
                get_settings.cache_clear()
                reset_similarity_cache()
                data.reset_cache()
                isolated = TestClient(create_app())

                ready = isolated.get("/ready")
                self.assertEqual(ready.status_code, 200, ready.text)
                self.assertTrue(
                    ready.json()["checks"]["deployment_access_configured"]
                )

                unauthorized = isolated.get("/teams")
                self.assertEqual(unauthorized.status_code, 401, unauthorized.text)

                authorized = isolated.get(
                    "/teams",
                    headers={"x-deployment-token": "test-deployment-token"},
                )
                self.assertEqual(authorized.status_code, 200, authorized.text)
        finally:
            get_settings.cache_clear()
            reset_similarity_cache()
            data.reset_cache()


if __name__ == "__main__":
    unittest.main()
