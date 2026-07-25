from __future__ import annotations

import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from scripts import build_player_pool


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def _attacker(
    player_id: int,
    name: str,
    team: str,
    *,
    league: str = "",
    country: str = "",
    season: str = "",
    **metadata,
) -> dict:
    row = {
        "fotmob_player_id": player_id,
        "player_name": name,
        "position": "Striker",
        "all_positions": "Striker",
        "birth_date": "2000-01-01",
        "team": team,
        "minutes_played": 900,
        "matches": 10,
        "started": 10,
        "source_league": league,
        "source_country": country,
        "source_season": season,
    }
    row.update(metadata)
    return row


class PlayerPoolSourceDiscoveryTests(unittest.TestCase):
    def test_discovers_per_league_files_in_deterministic_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "thai.csv"
            root = base / "multi"
            _write_csv(thai, [_attacker(1, "Thai Player", "Thai Club")])
            _write_csv(
                root / "zeta" / "zeta_player_current_season_stats.csv",
                [_attacker(3, "Zeta Player", "Zeta Club")],
            )
            _write_csv(
                root / "alpha" / "alpha_player_current_season_stats.csv",
                [_attacker(2, "Alpha Player", "Alpha Club")],
            )
            _write_csv(
                root / "multileague_player_current_season_stats.csv",
                [_attacker(999, "Combined Only", "Combined Club")],
            )
            _write_csv(
                root / "alpha" / "alpha_attackers_roster.csv",
                [_attacker(998, "Roster Only", "Roster Club")],
            )

            specs = build_player_pool._source_specs(thai, root)

            self.assertEqual(
                [path for path, *_ in specs],
                [
                    thai,
                    root / "alpha" / "alpha_player_current_season_stats.csv",
                    root / "zeta" / "zeta_player_current_season_stats.csv",
                ],
            )

    def test_legacy_five_leagues_keep_their_previous_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "multi"
            for key in ("epl", "j1", "k1", "k2", "csl"):
                _write_csv(
                    root / key / f"{key}_player_current_season_stats.csv",
                    [_attacker(1, key, key)],
                )

            specs = build_player_pool._source_specs(Path(tmp) / "thai.csv", root)
            discovered = {
                path.parent.name: (league, country, season)
                for path, league, country, season in specs[1:]
            }

            self.assertEqual(discovered, build_player_pool.LEGACY_MULTI_DEFAULTS)
            self.assertEqual(
                [path.parent.name for path, *_ in specs[1:]],
                ["epl", "j1", "k1", "k2", "csl"],
            )

    def test_build_uses_csv_metadata_and_deduplicates_by_fotmob_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "thai.csv"
            root = base / "multi"
            _write_csv(
                thai,
                [
                    _attacker(
                        100,
                        "Same Player",
                        "Thai Club",
                        league="Thai League 1",
                        country="Thailand",
                        season="2025-2026",
                    )
                ],
            )
            _write_csv(
                root / "alpha" / "alpha_player_current_season_stats.csv",
                [
                    # Calendar 2026 is newer than the split 2025-2026 season,
                    # so source order must not leave the stale Thai row active.
                    _attacker(
                        100,
                        "Same Player",
                        "Foreign Club",
                        league="Alpha League",
                        country="Alpha Country",
                        season="2026",
                        stats_team="Foreign Club",
                        stats_team_id=501,
                        profile_current_team="New Foreign Club",
                        profile_current_team_id=777,
                        data_snapshot_type="latest_usable_season",
                    ),
                    _attacker(
                        200,
                        "Alpha Player",
                        "Alpha Club",
                        league="Alpha League",
                        country="Alpha Country",
                        season="2026",
                    ),
                ],
            )
            _write_csv(
                root / "zeta" / "zeta_player_current_season_stats.csv",
                [
                    _attacker(
                        300,
                        "Zeta Player",
                        "Zeta Club",
                        league="Zeta League",
                        country="Zeta Country",
                        season="2025/2026",
                    )
                ],
            )
            _write_csv(
                root / "multileague_player_current_season_stats.csv",
                [
                    _attacker(
                        999,
                        "Combined Only",
                        "Combined Club",
                        league="Combined League",
                    )
                ],
            )

            with (
                patch.object(build_player_pool, "THAI_SRC", thai),
                patch.object(build_player_pool, "MULTI_ROOT", root),
            ):
                players = build_player_pool.build()

            self.assertEqual([player["id"] for player in players], ["fm-100", "fm-200", "fm-300"])
            self.assertEqual(players[0]["new_team"], "Foreign Club")
            self.assertEqual(players[0]["new_league"], "Alpha League")
            self.assertEqual(players[0]["stats_team"], "Foreign Club")
            self.assertEqual(players[0]["stats_team_id"], "501")
            self.assertEqual(players[0]["profile_current_team"], "New Foreign Club")
            self.assertEqual(players[0]["profile_current_team_id"], "777")
            self.assertEqual(players[0]["data_snapshot_type"], "latest_usable_season")
            self.assertEqual(
                (players[1]["new_league"], players[1]["source_country"], players[1]["season"]),
                ("Alpha League", "Alpha Country", "2026"),
            )
            self.assertEqual(
                (players[2]["new_league"], players[2]["source_country"], players[2]["season"]),
                ("Zeta League", "Zeta Country", "2025/2026"),
            )
            self.assertNotIn("fm-999", {player["id"] for player in players})

    def test_duplicate_quality_ties_keep_original_thai_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "thai.csv"
            root = base / "multi"
            _write_csv(
                thai,
                [_attacker(100, "Same Player", "Thai Club", season="2026")],
            )
            _write_csv(
                root / "alpha" / "alpha_player_current_season_stats.csv",
                [_attacker(100, "Same Player", "Alpha Club", season="2026")],
            )

            with (
                patch.object(build_player_pool, "THAI_SRC", thai),
                patch.object(build_player_pool, "MULTI_ROOT", root),
            ):
                players = build_player_pool.build()

            self.assertEqual(len(players), 1)
            self.assertEqual(players[0]["new_team"], "Thai Club")

    def test_unusable_newer_duplicate_cannot_displace_a_valid_older_row(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "thai.csv"
            root = base / "multi"
            _write_csv(
                thai,
                [_attacker(100, "Valid Player", "Thai Club", season="2025-2026")],
            )
            _write_csv(
                root / "alpha" / "alpha_player_current_season_stats.csv",
                [
                    _attacker(
                        100,
                        "Valid Player",
                        "Broken Alpha Club",
                        season="2026",
                        error="profile request failed",
                    )
                ],
            )

            with (
                patch.object(build_player_pool, "THAI_SRC", thai),
                patch.object(build_player_pool, "MULTI_ROOT", root),
            ):
                players = build_player_pool.build()

            self.assertEqual(len(players), 1)
            self.assertEqual(players[0]["new_team"], "Thai Club")

    def test_exact_season_and_current_team_match_break_duplicate_ties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "thai.csv"
            root = base / "multi"
            _write_csv(
                thai,
                [
                    _attacker(
                        100,
                        "Exact Wins",
                        "Thai Club",
                        season="2026",
                        stats_season="2026",
                        stats_season_exact=False,
                    ),
                    _attacker(
                        200,
                        "Team Match Wins",
                        "Old Thai Club",
                        season="2026",
                        stats_season="2026",
                        stats_season_exact=True,
                        stats_team_id=10,
                        profile_current_team_id=11,
                    ),
                ],
            )
            _write_csv(
                root / "alpha" / "alpha_player_current_season_stats.csv",
                [
                    _attacker(
                        100,
                        "Exact Wins",
                        "Alpha Club",
                        season="2026",
                        stats_season="2026",
                        stats_season_exact=True,
                    ),
                    _attacker(
                        200,
                        "Team Match Wins",
                        "Current Alpha Club",
                        season="2026",
                        stats_season="2026",
                        stats_season_exact=True,
                        stats_team="Current Alpha Club",
                        stats_team_id=20,
                        profile_current_team="Current Alpha Club",
                        profile_current_team_id=20,
                    ),
                ],
            )

            with (
                patch.object(build_player_pool, "THAI_SRC", thai),
                patch.object(build_player_pool, "MULTI_ROOT", root),
            ):
                players = build_player_pool.build()

            by_id = {player["fotmob_player_id"]: player for player in players}
            self.assertEqual(by_id["100"]["new_team"], "Alpha Club")
            self.assertEqual(by_id["200"]["new_team"], "Current Alpha Club")

    def test_invalid_or_empty_sources_warn_and_do_not_abort_the_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "thai.csv"
            root = base / "multi"
            _write_csv(thai, [_attacker(1, "Valid Player", "Thai Club")])

            empty = root / "empty" / "empty_player_current_season_stats.csv"
            empty.parent.mkdir(parents=True, exist_ok=True)
            empty.write_bytes(b"")

            header_only = root / "header" / "header_player_current_season_stats.csv"
            header_only.parent.mkdir(parents=True, exist_ok=True)
            header_only.write_text("player_name,position\n", encoding="utf-8")

            corrupt = root / "corrupt" / "corrupt_player_current_season_stats.csv"
            corrupt.parent.mkdir(parents=True, exist_ok=True)
            corrupt.write_bytes(b"\xff\xfe\x00\x80")

            with (
                patch.object(build_player_pool, "THAI_SRC", thai),
                patch.object(build_player_pool, "MULTI_ROOT", root),
                warnings.catch_warnings(record=True) as caught,
            ):
                warnings.simplefilter("always")
                players = build_player_pool.build()

            self.assertEqual([player["name"] for player in players], ["Valid Player"])
            messages = "\n".join(str(item.message) for item in caught)
            self.assertIn(str(empty), messages)
            self.assertIn(str(header_only), messages)
            self.assertIn(str(corrupt), messages)

    def test_legacy_default_is_used_only_when_row_metadata_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            thai = base / "missing-thai.csv"
            root = base / "multi"
            _write_csv(
                root / "epl" / "epl_player_current_season_stats.csv",
                [_attacker(47, "Legacy EPL Player", "EPL Club")],
            )

            with (
                patch.object(build_player_pool, "THAI_SRC", thai),
                patch.object(build_player_pool, "MULTI_ROOT", root),
            ):
                players = build_player_pool.build()

            self.assertEqual(len(players), 1)
            self.assertEqual(players[0]["new_league"], "English Premier League")
            self.assertEqual(players[0]["source_country"], "England")
            self.assertEqual(players[0]["source_continent"], "Europe")
            self.assertEqual(players[0]["season"], "2025-2026")


if __name__ == "__main__":
    unittest.main()
