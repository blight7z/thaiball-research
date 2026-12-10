from __future__ import annotations

import re
import unittest

from fastapi.testclient import TestClient

from api.main import app

_EXTERNAL_URL = re.compile(r"https?://", re.IGNORECASE)


class TeamBadgeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        response = cls.client.get("/teams")
        assert response.status_code == 200, response.text
        cls.teams = response.json()

    def test_team_list_has_no_external_image_urls(self) -> None:
        response = self.client.get("/teams")

        self.assertNotIn("fotmob.com", response.text)
        self.assertIsNone(_EXTERNAL_URL.search(response.text))
        self.assertTrue(all("logo" not in team for team in self.teams))

    def test_team_details_have_no_external_image_urls(self) -> None:
        for team in self.teams:
            for language in ("th", "en"):
                response = self.client.get(f"/teams/{team['id']}?language={language}")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertNotIn("fotmob.com", response.text, team["id"])
                self.assertNotIn("logo", response.json(), team["id"])

    def test_each_team_has_a_distinct_short_code(self) -> None:
        codes = [team["short_code"] for team in self.teams]

        self.assertEqual(len(codes), len(set(codes)))
        for code in codes:
            self.assertRegex(code, r"^[A-Z]{2,3}$")

    def test_team_detail_short_code_matches_list(self) -> None:
        team = self.teams[0]

        detail = self.client.get(f"/teams/{team['id']}").json()

        self.assertEqual(detail["short_code"], team["short_code"])


if __name__ == "__main__":
    unittest.main()
