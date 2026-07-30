"""Collect historical attacking-player seasons for similarity research.

This entry point is intentionally separated from the live backend workflow.
It defaults to the ``similarity_train`` league set and season start years
2022--2025, writes under ``output_historical_leagues`` and refuses to rebuild
``api/data/players.json``.

Examples::

    py -3.13 ดึงสถิติหลายลีกย้อนหลัง.py --dry-run
    py -3.13 ดึงสถิติหลายลีกย้อนหลัง.py
    py -3.13 ดึงสถิติหลายลีกย้อนหลัง.py --seasons 2021:2025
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
        if arg == name and index + 1 < len(args) and not args[index + 1].startswith("--"):
            return args[index + 1]
    return None


def build_engine_args(argv: list[str]) -> list[str]:
    """Apply historical defaults and prevent changes to the live backend."""
    args = list(argv)
    if _has_option(args, "--update-backend"):
        raise SystemExit(
            "ข้อมูลย้อนหลังห้ามใช้ --update-backend; "
            "ไฟล์ย้อนหลังต้องไม่ปนกับรายชื่อนักเตะปัจจุบัน"
        )
    if not _has_option(args, "--preset") and not _has_option(args, "--leagues"):
        args[0:0] = ["--preset", "similarity_train"]
    if not _has_option(args, "--seasons"):
        args.extend(["--seasons", "2022:2025"])
    elif not str(_option_value(args, "--seasons") or "").strip():
        raise SystemExit(
            "--seasons ต้องมีช่วงฤดูกาล เช่น --seasons 2022:2025"
        )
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
