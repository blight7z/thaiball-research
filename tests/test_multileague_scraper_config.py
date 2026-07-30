from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import pandas as pd


SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "RawData"
    / "Fotmob"
    / "DataPlayer"
    / "ดึงสถิติหลายลีก.py"
)


def _load_scraper_module():
    module_name = "fotmob_multileague_scraper_for_tests"
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot import scraper from {SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


scraper = _load_scraper_module()


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


class MultiLeagueCatalogTests(unittest.TestCase):
    def test_default_cli_preset_is_global(self) -> None:
        self.assertEqual(scraper.parse_args([]).preset, "global")
        self.assertEqual(len(scraper.PRESETS["global"]), 26)
        self.assertIn("thai1", scraper.PRESETS["global"])
        self.assertIn("k2", scraper.PRESETS["global"])
        self.assertEqual(len(scraper.PRESETS["benchmark_quality"]), 9)
        self.assertEqual(len(scraper.PRESETS["thai_relevant"]), 16)
        self.assertEqual(len(scraper.PRESETS["similarity_train"]), 26)
        self.assertIn("mls", scraper.PRESETS["similarity_train"])
        self.assertEqual(
            set(scraper.PRESETS["thai_relevant"]),
            {
                "thai1", "thai2", "j1", "j2", "k1", "k2", "csl",
                "a_league", "india", "indonesia", "malaysia", "vietnam",
                "brazil_b", "saudi", "uae", "qatar",
            },
        )
        self.assertIn("thai1", scraper.PRESETS["similarity_train"])
        self.assertIn("thai2", scraper.PRESETS["thai_relevant"])
        self.assertIn("vietnam", scraper.PRESETS["thai_relevant"])
        self.assertIn("brazil_b", scraper.PRESETS["thai_relevant"])
        self.assertEqual(scraper.LEAGUES["thai1"].league_id, 8984)
        self.assertEqual(scraper.LEAGUES["thai2"].league_id, 9498)
        self.assertEqual(scraper.LEAGUES["india"].league_id, 9478)
        self.assertEqual(scraper.LEAGUES["indonesia"].league_id, 8983)
        self.assertEqual(scraper.LEAGUES["malaysia"].league_id, 8985)
        self.assertEqual(scraper.LEAGUES["vietnam"].league_id, 9088)
        self.assertEqual(scraper.LEAGUES["brazil_b"].league_id, 8814)
        self.assertEqual(scraper.LEAGUES["thai2"].collection_status, "basic_only")
        self.assertEqual(scraper.LEAGUES["j2"].collection_status, "basic_only")
        self.assertEqual(
            scraper.LEAGUES["indonesia"].collection_status,
            "basic_only",
        )
        self.assertEqual(scraper.LEAGUES["qatar"].collection_status, "limited")
        self.assertNotIn("qatar", scraper.PRESETS["global"])
        self.assertEqual(
            scraper.LEAGUES["belgium"].expected_tournament,
            "Belgian Pro League",
        )

    def test_every_preset_references_known_unique_leagues(self) -> None:
        for preset_name, league_keys in scraper.PRESETS.items():
            with self.subTest(preset=preset_name):
                self.assertEqual(len(league_keys), len(set(league_keys)))
                self.assertLessEqual(set(league_keys), set(scraper.LEAGUES))

        for key, league in scraper.LEAGUES.items():
            self.assertEqual(key, league.key)
            self.assertGreater(league.league_id, 0)
            self.assertTrue(league.query_season)
            self.assertTrue(league.player_season)
            self.assertIn(
                key,
                scraper.CONTINENT_PRESETS[
                    league.continent.lower().replace(" ", "_")
                ],
            )

    def test_global_is_curated_across_six_continents(self) -> None:
        global_keys = scraper.PRESETS["global"]
        continents = {
            scraper.LEAGUES[key].continent
            for key in global_keys
        }
        self.assertEqual(
            continents,
            {
                "Europe",
                "Asia",
                "North America",
                "South America",
                "Africa",
                "Oceania",
            },
        )
        self.assertTrue(
            {"qatar", "costa_rica", "morocco", "tunisia"}.isdisjoint(global_keys)
        )
        self.assertTrue(
            {"j1", "costa_rica", "morocco", "tunisia"}.issubset(scraper.LEAGUES)
        )

    def test_explicit_leagues_override_preset_and_are_deduplicated(self) -> None:
        selected = scraper.resolve_requested_leagues(
            "global",
            " EPL, j1, epl, liga-mx, J1 ",
        )
        self.assertEqual(selected, ["epl", "j1", "liga_mx"])
        self.assertNotEqual(selected, list(scraper.PRESETS["global"]))

        with self.assertRaisesRegex(ValueError, "at least one league key"):
            scraper.resolve_requested_leagues("core", " , ")
        with self.assertRaisesRegex(ValueError, "Unknown league"):
            scraper.resolve_requested_leagues("core", "epl,not-a-league")

    def test_league_urls_encode_season_values(self) -> None:
        for key in ("epl", "liga_mx", "colombia"):
            league = scraper.LEAGUES[key]
            url = scraper.league_page_url(league)
            parsed = urlparse(url)
            with self.subTest(league=key, url=url):
                self.assertNotIn(" ", url)
                self.assertEqual(
                    parsed.path,
                    (
                        f"/leagues/{league.league_id}/stats/"
                        f"{league.slug}/players"
                    ),
                )
                self.assertEqual(
                    parse_qs(parsed.query),
                    {"season": [league.query_season]},
                )

    def test_historical_season_parser_and_league_formats(self) -> None:
        self.assertEqual(scraper.parse_season_start_years(None), [])
        self.assertEqual(
            scraper.parse_season_start_years(
                "2021:2023, 2023-2024, 2025/2026"
            ),
            [2021, 2022, 2023, 2025],
        )
        with self.assertRaisesRegex(ValueError, "descending"):
            scraper.parse_season_start_years("2025:2021")
        with self.assertRaisesRegex(ValueError, "consecutive"):
            scraper.parse_season_start_years("2021-2024")

        epl = scraper.historical_preset(scraper.LEAGUES["epl"], 2021)
        self.assertEqual(epl.query_season, "2021-2022")
        self.assertEqual(epl.player_season, "2021/2022")
        self.assertEqual(epl.snapshot_type, "historical_season")
        self.assertEqual(scraper.season_partition(epl), "2021-2022")
        start, end = scraper.season_date_bounds(epl)
        self.assertEqual(start.date().isoformat(), "2021-07-01")
        self.assertEqual(end.date().isoformat(), "2022-06-30")

        brazil = scraper.historical_preset(
            scraper.LEAGUES["brazil"], 2021,
        )
        self.assertEqual(brazil.query_season, "2021")
        self.assertEqual(brazil.player_season, "2021")

        historical_j1 = scraper.historical_preset(
            scraper.LEAGUES["j1"], 2021,
        )
        self.assertEqual(historical_j1.collection_status, "standard")

        malaysia_2022 = scraper.historical_preset(
            scraper.LEAGUES["malaysia"], 2022,
        )
        self.assertEqual(malaysia_2022.query_season, "2022")
        self.assertEqual(malaysia_2022.player_season, "2022")
        malaysia_2024 = scraper.historical_preset(
            scraper.LEAGUES["malaysia"], 2024,
        )
        self.assertEqual(malaysia_2024.query_season, "2024-2025")
        self.assertEqual(malaysia_2024.player_season, "2024/2025")

        vietnam_2022 = scraper.historical_preset(
            scraper.LEAGUES["vietnam"], 2022,
        )
        self.assertEqual(vietnam_2022.query_season, "2022")
        self.assertEqual(vietnam_2022.player_season, "2022")
        vietnam_2023 = scraper.historical_preset(
            scraper.LEAGUES["vietnam"], 2023,
        )
        self.assertEqual(vietnam_2023.query_season, "2023-2024")
        self.assertEqual(vietnam_2023.player_season, "2023/2024")

        indonesia_2024 = scraper.historical_preset(
            scraper.LEAGUES["indonesia"], 2024,
        )
        self.assertEqual(indonesia_2024.expected_tournament, "Liga 1")
        indonesia_2025 = scraper.historical_preset(
            scraper.LEAGUES["indonesia"], 2025,
        )
        self.assertEqual(indonesia_2025.expected_tournament, "Super League")

        liga_mx = scraper.historical_preset(
            scraper.LEAGUES["liga_mx"], 2021,
        )
        self.assertEqual(liga_mx.query_season, "2021-2022 - Clausura")
        self.assertEqual(liga_mx.player_season, "2021/2022")

        colombia = scraper.historical_preset(
            scraper.LEAGUES["colombia"], 2021,
        )
        self.assertEqual(colombia.query_season, "2021 - Apertura")
        self.assertEqual(colombia.player_season, "2021")

    def test_historical_mode_rejects_backend_update(self) -> None:
        with self.assertRaisesRegex(
            SystemExit,
            "historical snapshots must stay separate",
        ):
            scraper.main([
                "--leagues", "thai1",
                "--seasons", "2024-2025",
                "--update-backend",
                "--dry-run",
            ])

    def test_roster_preserves_primary_role_order_and_filters_non_attackers(self) -> None:
        base = Mock()
        base.http_get_json.return_value = {
            "TopLists": [{
                "StatName": "rating",
                "StatList": [
                    {
                        "ParticiantId": 10,
                        "ParticipantName": "Historical winger",
                        "Positions": [87, 83],
                        "MinutesPlayed": 900,
                    },
                    {
                        # An advanced role appears second, but the source
                        # season's primary role is not an attacker.
                        "ParticiantId": 20,
                        "ParticipantName": "Central midfielder",
                        "Positions": [72, 83],
                        "MinutesPlayed": 900,
                    },
                ],
            }]
        }
        with patch.object(scraper, "rating_endpoint", return_value="rating"):
            roster = scraper.build_roster(
                base,
                scraper.LEAGUES["epl"],
                Path("cache"),
                True,
                0.0,
                90,
            )

        self.assertEqual(len(roster), 1)
        self.assertEqual(roster.iloc[0]["position_codes"], "87,83")
        self.assertEqual(roster.iloc[0]["primary_position_code"], 87)
        self.assertEqual(roster.iloc[0]["primary_position"], "Left Winger")
        self.assertTrue(bool(roster.iloc[0]["played_lw"]))
        self.assertTrue(bool(roster.iloc[0]["played_rw"]))

    def test_roster_endpoint_prefers_rating_then_falls_back_to_minutes(self) -> None:
        base_payload = {
            "props": {
                "pageProps": {
                    "stats": {
                        "players": [
                            {
                                "name": "mins_played",
                                "fetchAllUrl": "https://data.test/mins_played.json",
                            },
                            {
                                "name": "goals",
                                "fetchAllUrl": "https://data.test/goals.json",
                            },
                        ]
                    }
                }
            }
        }
        with patch.object(scraper, "load_next_data", return_value=base_payload):
            self.assertEqual(
                scraper.rating_endpoint(scraper.LEAGUES["thai2"]),
                "https://data.test/mins_played.json",
            )

        rating_payload = {
            "props": {
                "pageProps": {
                    "stats": {
                        "players": [
                            {
                                "name": "mins_played",
                                "fetchAllUrl": "https://data.test/mins_played.json",
                            },
                            {
                                "name": "rating",
                                "fetchAllUrl": "https://data.test/rating.json",
                            },
                        ]
                    }
                }
            }
        }
        with patch.object(scraper, "load_next_data", return_value=rating_payload):
            self.assertEqual(
                scraper.rating_endpoint(scraper.LEAGUES["epl"]),
                "https://data.test/rating.json",
            )

    def test_historical_selection_never_falls_back_to_latest_season(self) -> None:
        base = Mock()
        base.season_groups.return_value = [{"seasonName": "2024/2025"}]
        base.find_season_group.return_value = (None, None)
        base.clean_season.side_effect = lambda value: value
        preset = scraper.historical_preset(scraper.LEAGUES["epl"], 2021)

        with self.assertRaisesRegex(
            RuntimeError,
            "Historical player stats are unavailable for 2021/2022",
        ):
            scraper.choose_selection(base, {"id": "10"}, preset)

    def test_historical_row_uses_roster_role_and_time_safe_profile(self) -> None:
        base = Mock()
        group = {
            "seasonName": "2021/2022",
            "tournaments": [{"name": "Premier League", "entryId": 1}],
        }
        base.season_groups.return_value = [group]
        base.find_season_group.return_value = (0, group)
        base.choose_tournament.return_value = (
            {"name": "Premier League", "entryId": 1},
            1.0,
        )
        base.clean_season.side_effect = lambda value: value
        base.get_player_position.return_value = "Defender"
        base.get_player_all_positions.return_value = []
        base.get_stats_payload_for_selection.return_value = (
            {"statsSection": [{"items": []}]},
            "playerStats",
        )
        base.extract_profile.return_value = {
            "player_name": "Historical Winger",
            "team": "Current FC",
            "position": "Defender",
            "all_positions": "Defender",
            "age": 25,
            "birth_date": "2000-08-01",
            "market_value_text": "current",
            "market_value_eur": 3_000_000,
            "market_value_date": "2026-01-01",
            "contract_end": "2028-06-30",
        }
        base.PROFILE_COLUMN_ORDER = list(base.extract_profile.return_value)
        base.STAT_COLUMN_ORDER = ["minutes_played", "matches", "goals"]
        base.flatten_stats.return_value = {
            "minutes_played": 900,
            "matches": 20,
            "goals": 5,
        }
        base.to_iso_date.side_effect = lambda value: value
        player_data = {
            "id": "10",
            "primaryTeam": {"teamName": "Current FC", "teamId": 99},
            "marketValues": {
                "values": [
                    {"date": "2022-05-01", "value": 1_000_000},
                    {"date": "2023-01-01", "value": 2_000_000},
                ]
            },
        }
        roster = pd.Series({
            "club": "Historical FC",
            "fotmob_team_id": 1,
            "primary_position_code": 83,
            "primary_position": "Right Winger",
            "position_codes": "83,85",
            "played_rw": True,
            "played_amf": True,
            "played_lw": False,
            "played_st": False,
            "minutes_played": 900,
            "matches": 20,
        })
        preset = scraper.historical_preset(scraper.LEAGUES["epl"], 2021)

        row = scraper.build_player_row(
            base,
            player_data,
            preset,
            Path("cache"),
            True,
            0.0,
            {},
            roster,
        )

        self.assertIsNotNone(row)
        self.assertEqual(row["position"], "Right Winger")
        self.assertEqual(row["position_source"], "historical_roster_primary")
        self.assertEqual(row["historical_primary_position_code"], 83)
        self.assertEqual(row["historical_position_codes"], "83,85")
        self.assertEqual(row["age"], 20)
        self.assertEqual(row["age_reference_date"], "2021-07-01")
        self.assertEqual(row["market_value_eur"], 1_000_000)
        self.assertEqual(row["market_value_date"], "2022-05-01")
        self.assertEqual(row["feature_cutoff_date"], "2022-06-30")
        self.assertIsNone(row["contract_end"])
        self.assertIsNone(row["all_positions"])
        self.assertTrue(row["stats_available"])
        self.assertTrue(row["stats_usable_for_training"])
        self.assertIsNone(row["training_exclusion_reason"])
        self.assertEqual(row["league_strength_snapshot_type"], "historical_unavailable")
        self.assertIsNone(row["old_league_rating"])
        self.assertIsNone(row["old_league_tier"])
        self.assertIsNone(row["old_league_global_rank"])


class CombinedOutputTests(unittest.TestCase):
    def test_rebuild_keeps_other_leagues_and_deduplicates_within_league(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            epl_path = root / "epl" / "epl_player_current_season_stats.csv"
            brazil_path = (
                root
                / "brazil"
                / "brazil_player_current_season_stats.csv"
            )
            _write_csv(
                epl_path,
                [
                    {
                        "league_key": "epl",
                        "fotmob_player_id": 10,
                        "player_name": "Old EPL row",
                        "error": "temporary",
                    },
                    {
                        "league_key": "epl",
                        "fotmob_player_id": 10,
                        "player_name": "Recovered EPL row",
                        "error": "",
                    },
                ],
            )
            _write_csv(
                brazil_path,
                [
                    {
                        # The same FotMob id in another league must remain:
                        # league context is part of the combined-row identity.
                        "league_key": "brazil",
                        "fotmob_player_id": 10,
                        "player_name": "Brazil row",
                        "error": "",
                    },
                    {
                        "league_key": "brazil",
                        "fotmob_player_id": 20,
                        "player_name": "Another Brazil row",
                        "error": "",
                    },
                ],
            )

            combined_path = scraper.rebuild_combined_output(root)

            self.assertEqual(
                combined_path,
                root / "multileague_player_current_season_stats.csv",
            )
            combined = pd.read_csv(combined_path)
            self.assertEqual(len(combined), 3)
            self.assertEqual(set(combined["league_key"]), {"epl", "brazil"})
            epl_row = combined.loc[combined["league_key"] == "epl"].iloc[0]
            self.assertEqual(epl_row["player_name"], "Recovered EPL row")

            # Rebuilding after one league changes must still rediscover and
            # retain the untouched league's per-league CSV.
            _write_csv(
                epl_path,
                [
                    {
                        "league_key": "epl",
                        "fotmob_player_id": 30,
                        "player_name": "New EPL snapshot",
                        "error": "",
                    }
                ],
            )
            scraper.rebuild_combined_output(root)
            rebuilt = pd.read_csv(combined_path)
            self.assertEqual(
                set(rebuilt["league_key"]),
                {"epl", "brazil"},
            )
            self.assertEqual(len(rebuilt.loc[rebuilt["league_key"] == "brazil"]), 2)

    def test_historical_combined_keeps_same_player_across_seasons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = (
                root / "2021-2022" / "epl" / "epl_player_season_stats.csv"
            )
            second = (
                root / "2022-2023" / "epl" / "epl_player_season_stats.csv"
            )
            _write_csv(
                first,
                [
                    {
                        "league_key": "epl",
                        "source_season": "2021-2022",
                        "fotmob_player_id": 10,
                        "player_name": "Old duplicate",
                        "stats_season_exact": "False",
                        "stats_available": "False",
                        "error": "temporary",
                    },
                    {
                        "league_key": "epl",
                        "source_season": "2021-2022",
                        "fotmob_player_id": 10,
                        "player_name": "Season one",
                        "stats_season_exact": "False",
                        "stats_available": "True",
                        "error": "",
                    },
                ],
            )
            _write_csv(
                second,
                [
                    {
                        "league_key": "epl",
                        "source_season": "2022-2023",
                        "fotmob_player_id": 10,
                        "player_name": "Season two",
                        "stats_season_exact": "True",
                        "stats_available": "True",
                        "error": "",
                    }
                ],
            )

            combined_path = scraper.rebuild_historical_output(root)

            self.assertEqual(
                combined_path,
                root / "multileague_player_seasons.csv",
            )
            combined = pd.read_csv(combined_path)
            self.assertEqual(len(combined), 2)
            self.assertEqual(
                set(combined["source_season"]),
                {"2021-2022", "2022-2023"},
            )
            self.assertTrue(
                (root / "historical_collection_manifest.csv").exists()
            )
            manifest = pd.read_csv(
                root / "historical_collection_manifest.csv"
            )
            exact_by_season = manifest.set_index("source_season")[
                "exact_stats_rows"
            ].to_dict()
            self.assertEqual(exact_by_season["2021-2022"], 0)
            self.assertEqual(exact_by_season["2022-2023"], 1)
            usable_by_season = manifest.set_index("source_season")[
                "usable_rows"
            ].to_dict()
            self.assertEqual(usable_by_season["2021-2022"], 0)
            self.assertEqual(usable_by_season["2022-2023"], 1)
            training_by_season = manifest.set_index("source_season")[
                "training_usable_rows"
            ].to_dict()
            self.assertEqual(training_by_season["2021-2022"], 0)
            self.assertEqual(training_by_season["2022-2023"], 1)

    def test_historical_rebuild_skips_malformed_identity_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_csv(
                root / "2021-2022" / "epl" / "epl_player_season_stats.csv",
                [{
                    "league_key": "epl",
                    "source_season": "2021-2022",
                    "fotmob_player_id": 10,
                    "stats_season_exact": True,
                    "stats_available": True,
                    "error": "",
                }],
            )
            _write_csv(
                root / "bad" / "epl" / "bad_player_season_stats.csv",
                [{"league_key": "epl", "fotmob_player_id": 20}],
            )

            combined_path = scraper.rebuild_historical_output(root)

            combined = pd.read_csv(combined_path)
            self.assertEqual(len(combined), 1)
            self.assertEqual(str(combined.iloc[0]["fotmob_player_id"]), "10")


class ResumeTests(unittest.TestCase):
    @staticmethod
    def _args(
        root: Path,
        *,
        refresh_roster: bool = False,
        min_minutes: int = 0,
        limit: int | None = None,
        start: int = 0,
    ) -> argparse.Namespace:
        return argparse.Namespace(
            out_root=root,
            cache_dir=root / "cache",
            refresh_roster=refresh_roster,
            no_cache=False,
            sleep=0.0,
            min_minutes=min_minutes,
            limit=limit,
            start=start,
            resume=True,
        )

    @staticmethod
    def _write_current_roster(
        root: Path,
        league,
        rows: list[dict],
    ) -> tuple[Path, Path]:
        league_dir = root / league.key
        roster_path = league_dir / f"{league.key}_attackers_roster.csv"
        stats_path = (
            league_dir
            / f"{league.key}_player_current_season_stats.csv"
        )
        _write_csv(roster_path, rows)
        (league_dir / f"{league.key}_attackers_roster.meta.json").write_text(
            json.dumps(
                {
                    "cache_version": scraper.ROSTER_CACHE_VERSION,
                    "query_season": league.query_season,
                    "league_id": league.league_id,
                }
            ),
            encoding="utf-8",
        )
        return roster_path, stats_path

    def test_resume_skips_successes_but_retries_previous_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            league = scraper.LEAGUES["epl"]
            league_dir = root / league.key
            roster_path = league_dir / "epl_attackers_roster.csv"
            meta_path = league_dir / "epl_attackers_roster.meta.json"
            stats_path = league_dir / "epl_player_current_season_stats.csv"
            roster_rows = [
                {
                    "fotmob_player_id": player_id,
                    "player": f"Player {player_id}",
                    "club": "Test FC",
                    "minutes_played": 900,
                }
                for player_id in (100, 200, 300)
            ]
            _write_csv(roster_path, roster_rows)
            meta_path.write_text(
                json.dumps(
                    {
                        "cache_version": scraper.ROSTER_CACHE_VERSION,
                        "query_season": league.query_season,
                        "league_id": league.league_id,
                    }
                ),
                encoding="utf-8",
            )
            _write_csv(
                stats_path,
                [
                    {
                        "fotmob_player_id": 100,
                        "player_name": "Already complete",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "",
                    },
                    {
                        "fotmob_player_id": 200,
                        "player_name": "Previous failure",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "temporary API error",
                    },
                ],
            )
            args = argparse.Namespace(
                out_root=root,
                cache_dir=root / "cache",
                refresh_roster=False,
                no_cache=False,
                sleep=0.0,
                min_minutes=0,
                limit=None,
                start=0,
                resume=True,
            )
            base = Mock()
            base.load_player_data.side_effect = (
                lambda player_id, *_args: {"id": str(player_id)}
            )

            def successful_row(
                _base,
                player_data,
                preset,
                _cache_dir,
                _use_cache,
                _sleep_seconds,
                _strength,
                _roster_row,
            ):
                player_id = str(player_data["id"])
                return {
                    "fotmob_player_id": player_id,
                    "player_name": f"Recovered {player_id}",
                    "league_key": preset.key,
                    "source_season": preset.query_season,
                    "error": None,
                }

            with (
                patch.object(scraper, "league_strength", return_value={}),
                patch.object(
                    scraper,
                    "build_player_row",
                    side_effect=successful_row,
                ),
            ):
                result_path = scraper.collect_league(base, league, args)

            requested_ids = [
                str(call.args[0]).removesuffix(".0")
                for call in base.load_player_data.call_args_list
            ]
            self.assertEqual(requested_ids, ["200", "300"])
            self.assertEqual(result_path, stats_path)

            result = pd.read_csv(stats_path)
            normalized_ids = (
                result["fotmob_player_id"].astype(str).str.removesuffix(".0")
            )
            self.assertEqual(set(normalized_ids), {"100", "200", "300"})
            self.assertEqual(normalized_ids.value_counts().max(), 1)
            recovered = result.loc[normalized_ids == "200"].iloc[0]
            self.assertEqual(recovered["player_name"], "Recovered 200")
            self.assertTrue(pd.isna(recovered["error"]) or recovered["error"] == "")

    def test_refresh_roster_bypasses_the_roster_api_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            league = scraper.LEAGUES["epl"]
            # A valid local roster proves --refresh-roster, rather than a
            # missing cache file, is what forces roster discovery.
            self._write_current_roster(
                root,
                league,
                [
                    {
                        "fotmob_player_id": 100,
                        "player": "Cached Player",
                        "club": "Cached FC",
                        "minutes_played": 900,
                    }
                ],
            )
            refreshed_roster = pd.DataFrame(
                [
                    {
                        "fotmob_player_id": "200",
                        "player": "Fresh Player",
                        "club": "Fresh FC",
                        "minutes_played": 900,
                    }
                ]
            )
            args = self._args(root, refresh_roster=True, limit=0)
            base = Mock()

            with (
                patch.object(
                    scraper,
                    "build_roster",
                    return_value=refreshed_roster,
                ) as build_roster,
                patch.object(scraper, "league_strength", return_value={}),
            ):
                scraper.collect_league(base, league, args)

            build_roster.assert_called_once()
            self.assertIs(build_roster.call_args.args[3], False)
            written = pd.read_csv(
                root / "epl" / "epl_attackers_roster.csv"
            )
            self.assertEqual(
                written["fotmob_player_id"].astype(str).tolist(),
                ["200"],
            )

    def test_full_resume_prunes_rows_outside_the_eligible_roster(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            league = scraper.LEAGUES["epl"]
            _, stats_path = self._write_current_roster(
                root,
                league,
                [
                    {
                        "fotmob_player_id": 100,
                        "player": "Eligible",
                        "club": "Test FC",
                        "minutes_played": 900,
                    },
                    {
                        "fotmob_player_id": 200,
                        "player": "Below threshold",
                        "club": "Test FC",
                        "minutes_played": 20,
                    },
                ],
            )
            _write_csv(
                stats_path,
                [
                    {
                        "fotmob_player_id": 100,
                        "player_name": "Eligible",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "",
                    },
                    {
                        "fotmob_player_id": 200,
                        "player_name": "Below threshold",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "",
                    },
                    {
                        "fotmob_player_id": 999,
                        "player_name": "No longer in roster",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "",
                    },
                ],
            )
            base = Mock()
            args = self._args(root, min_minutes=90)

            with patch.object(scraper, "league_strength", return_value={}):
                scraper.collect_league(base, league, args)

            base.load_player_data.assert_not_called()
            result = pd.read_csv(stats_path)
            ids = result["fotmob_player_id"].astype(str).str.removesuffix(".0")
            self.assertEqual(ids.tolist(), ["100"])

    def test_sliced_resume_preserves_successes_outside_the_slice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            league = scraper.LEAGUES["epl"]
            _, stats_path = self._write_current_roster(
                root,
                league,
                [
                    {
                        "fotmob_player_id": player_id,
                        "player": f"Player {player_id}",
                        "club": "Test FC",
                        "minutes_played": 900,
                    }
                    for player_id in (100, 200, 300)
                ],
            )
            _write_csv(
                stats_path,
                [
                    {
                        "fotmob_player_id": player_id,
                        "player_name": f"Complete {player_id}",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "",
                    }
                    for player_id in (100, 200, 300)
                ],
            )
            base = Mock()
            args = self._args(root, limit=1, start=1)

            with patch.object(scraper, "league_strength", return_value={}):
                scraper.collect_league(base, league, args)

            base.load_player_data.assert_not_called()
            result = pd.read_csv(stats_path)
            ids = result["fotmob_player_id"].astype(str).str.removesuffix(".0")
            self.assertEqual(set(ids), {"100", "200", "300"})

    def test_refresh_roster_reprocesses_selected_successful_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            league = scraper.LEAGUES["epl"]
            league_dir = root / league.key
            stats_path = (
                league_dir
                / f"{league.key}_player_current_season_stats.csv"
            )
            refreshed_roster = pd.DataFrame(
                [
                    {
                        "fotmob_player_id": player_id,
                        "player": f"Player {player_id}",
                        "club": "Fresh FC",
                        "minutes_played": 900,
                    }
                    for player_id in (100, 200)
                ]
            )
            _write_csv(
                stats_path,
                [
                    {
                        "fotmob_player_id": player_id,
                        "player_name": f"Old {player_id}",
                        "league_key": "epl",
                        "source_season": league.query_season,
                        "error": "",
                    }
                    for player_id in (100, 200)
                ],
            )
            args = self._args(
                root,
                refresh_roster=True,
                limit=1,
                start=0,
            )
            base = Mock()
            base.load_player_data.side_effect = (
                lambda player_id, *_args: {"id": str(player_id)}
            )

            def refreshed_row(
                _base,
                player_data,
                preset,
                _cache_dir,
                _use_cache,
                _sleep_seconds,
                _strength,
                _roster_row,
            ):
                player_id = str(player_data["id"])
                return {
                    "fotmob_player_id": player_id,
                    "player_name": f"Fresh {player_id}",
                    "league_key": preset.key,
                    "source_season": preset.query_season,
                    "error": None,
                }

            with (
                patch.object(
                    scraper,
                    "build_roster",
                    return_value=refreshed_roster,
                ),
                patch.object(scraper, "league_strength", return_value={}),
                patch.object(
                    scraper,
                    "build_player_row",
                    side_effect=refreshed_row,
                ),
            ):
                scraper.collect_league(base, league, args)

            requested_ids = [
                str(call.args[0]).removesuffix(".0")
                for call in base.load_player_data.call_args_list
            ]
            self.assertEqual(requested_ids, ["100"])
            result = pd.read_csv(stats_path)
            ids = result["fotmob_player_id"].astype(str).str.removesuffix(".0")
            by_id = result.assign(_id=ids).set_index("_id")
            self.assertEqual(by_id.loc["100", "player_name"], "Fresh 100")
            self.assertEqual(by_id.loc["200", "player_name"], "Old 200")


if __name__ == "__main__":
    unittest.main()
