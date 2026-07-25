from __future__ import annotations

import unittest
from unittest.mock import patch

from api.routers import players as players_router


class PlayerFilterOptionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.players = [
            {"id": "1", "name": "One", "new_league": "League A", "new_team": "United"},
            {"id": "2", "name": "Two", "new_league": "League A", "new_team": "United"},
            {"id": "3", "name": "Three", "new_league": "League A", "new_team": "City United"},
            {"id": "4", "name": "Four", "new_league": "League B", "new_team": "United"},
            {"id": "5", "name": "No club", "new_league": "League B", "new_team": None},
        ]

    def test_team_options_group_by_league_and_team(self) -> None:
        with patch.object(players_router.data, "players", return_value=self.players):
            options = players_router.player_team_options()

        self.assertEqual(
            options,
            [
                {"league": "League A", "name": "City United", "count": 1},
                {"league": "League A", "name": "United", "count": 2},
                {"league": "League B", "name": "United", "count": 1},
            ],
        )

    def test_combined_filter_uses_exact_current_league_and_team(self) -> None:
        with (
            patch.object(players_router.data, "players", return_value=self.players),
            patch.object(players_router.data, "get_team", return_value=None),
        ):
            response = players_router.advanced_search(
                q=None,
                position=None,
                nationality=None,
                quota_status=None,
                preferred_foot=None,
                age_min=None,
                age_max=None,
                market_value_max=None,
                league="League A",
                country=None,
                new_team="United",
                sort=None,
                sort_dir=None,
                page=1,
                page_size=200,
            )

        self.assertEqual(response.total, 2)
        self.assertEqual([player.id for player in response.results], ["1", "2"])


if __name__ == "__main__":
    unittest.main()
