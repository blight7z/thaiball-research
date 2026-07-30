from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "RawData" / "Fotmob" / "DataPlayer"


def _load(filename: str, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, DATA_DIR / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {filename}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


current = _load("ดึงสถิติหลายลีกปัจจุบัน.py", "current_multileague_entrypoint")
historical = _load("ดึงสถิติหลายลีกย้อนหลัง.py", "historical_multileague_entrypoint")


class CurrentEntrypointTests(unittest.TestCase):
    def test_default_is_full_global_and_updates_backend(self) -> None:
        self.assertEqual(
            current.build_engine_args([]),
            ["--preset", "global", "--update-backend"],
        )

    def test_read_only_and_partial_runs_do_not_update_backend(self) -> None:
        for args in (["--dry-run"], ["--validate-only"], ["--limit", "2"]):
            with self.subTest(args=args):
                forwarded = current.build_engine_args(list(args))
                self.assertNotIn("--update-backend", forwarded)

    def test_historical_seasons_are_rejected(self) -> None:
        for args in (["--seasons", "2022:2025"], ["--seasons=2022:2025"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                current.build_engine_args(list(args))

    def test_default_dry_run_has_26_current_tasks(self) -> None:
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = current.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("selected leagues: 26", output.getvalue())
        self.assertIn("mode: current", output.getvalue())
        self.assertIn("collection tasks: 26", output.getvalue())


class HistoricalEntrypointTests(unittest.TestCase):
    def test_default_uses_similarity_train_and_2022_to_2025(self) -> None:
        self.assertEqual(
            historical.build_engine_args([]),
            ["--preset", "similarity_train", "--seasons", "2022:2025"],
        )

    def test_custom_seasons_and_leagues_are_preserved(self) -> None:
        args = ["--leagues", "epl,thai1", "--seasons", "2021:2023"]
        self.assertEqual(historical.build_engine_args(args), args)

    def test_backend_update_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            historical.build_engine_args(["--update-backend"])

    def test_empty_season_value_is_rejected(self) -> None:
        for args in (["--seasons="], ["--seasons"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                historical.build_engine_args(list(args))

    def test_default_dry_run_is_historical_and_separate(self) -> None:
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = historical.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("selected leagues: 26", output.getvalue())
        self.assertIn("mode: historical", output.getvalue())
        self.assertIn("collection tasks: 102", output.getvalue())
        self.assertIn("output_historical_leagues", output.getvalue())


class BackendSafetyTests(unittest.TestCase):
    def test_failed_current_collection_never_rebuilds_backend(self) -> None:
        engine = current._load_engine()
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "current"
            cache_dir = Path(tmp) / "cache"
            with (
                patch.object(engine, "load_base_module", return_value=object()),
                patch.object(
                    engine,
                    "collect_league",
                    side_effect=RuntimeError("simulated league failure"),
                ),
                patch.object(engine, "rebuild_combined_output", return_value=None),
                patch.object(engine.subprocess, "run") as backend_run,
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                code = engine.main(
                    [
                        "--leagues",
                        "epl",
                        "--out-root",
                        str(out_root),
                        "--cache-dir",
                        str(cache_dir),
                        "--update-backend",
                    ]
                )
            self.assertEqual(code, 1)
            backend_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
