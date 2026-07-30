"""Collect the current attacking-player snapshot for the live ThaiBall backend.

This is the public entry point for current data.  The large shared collector
remains in ``ดึงสถิติหลายลีก.py`` so current and historical collection use the
same parsing, validation, resume and cache behaviour.

Running without arguments collects the curated 26-league ``global`` preset
and rebuilds ``api/data/players.json`` after the exports finish.

Examples::

    py -3.13 ดึงสถิติหลายลีกปัจจุบัน.py --dry-run
    py -3.13 ดึงสถิติหลายลีกปัจจุบัน.py
    py -3.13 ดึงสถิติหลายลีกปัจจุบัน.py --refresh-roster
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType


ENGINE_PATH = Path(__file__).with_name("ดึงสถิติหลายลีก.py")
ENGINE_MODULE_NAME = "_thaiball_multileague_engine"


def _has_option(args: list[str], name: str) -> bool:
    return any(arg == name or arg.startswith(f"{name}=") for arg in args)


def _option_value(args: list[str], name: str) -> str | None:
    for index, arg in enumerate(args):
        if arg.startswith(f"{name}="):
            return arg.split("=", 1)[1]
        if arg == name and index + 1 < len(args):
            return args[index + 1]
    return None


def build_engine_args(argv: list[str]) -> list[str]:
    """Apply safe current-snapshot defaults before invoking the shared engine."""
    args = list(argv)
    if _has_option(args, "--seasons"):
        raise SystemExit(
            "ข้อมูลปัจจุบันห้ามใช้ --seasons; "
            "ให้รัน ดึงสถิติหลายลีกย้อนหลัง.py แทน"
        )

    preset_supplied = _has_option(args, "--preset")
    leagues_supplied = _has_option(args, "--leagues")
    preset_value = _option_value(args, "--preset")
    if not preset_supplied and not leagues_supplied:
        args[0:0] = ["--preset", "global"]

    # Rebuild the live backend automatically only for a complete global run.
    # Dry-runs, validation and partial smoke tests must never replace the live
    # player pool with an incomplete subset.
    full_global = (
        not leagues_supplied
        and (not preset_supplied or str(preset_value).strip().lower() == "global")
    )
    partial_or_read_only = any(
        _has_option(args, option)
        for option in (
            "--dry-run",
            "--validate-only",
            "--list-leagues",
            "--limit",
            "--start",
        )
    )
    if (
        full_global
        and not partial_or_read_only
        and not _has_option(args, "--update-backend")
    ):
        args.append("--update-backend")
    return args


def _load_engine() -> ModuleType:
    existing = sys.modules.get(ENGINE_MODULE_NAME)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(ENGINE_MODULE_NAME, ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load shared collector: {ENGINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[ENGINE_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(ENGINE_MODULE_NAME, None)
        raise
    return module


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    return int(_load_engine().main(build_engine_args(list(args))))


if __name__ == "__main__":
    raise SystemExit(main())
