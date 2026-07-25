"""
In-memory data store: loads teams.json + players.json once at startup.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from api.core.config import get_settings


@lru_cache(maxsize=4)
def _load_teams(_version: int) -> list[dict[str, Any]]:
    path = get_settings().data_path / "teams.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def _load_players(_version: int) -> list[dict[str, Any]]:
    path = get_settings().data_path / "players.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def teams() -> list[dict[str, Any]]:
    path = get_settings().data_path / "teams.json"
    return _load_teams(path.stat().st_mtime_ns if path.exists() else 0)


def players() -> list[dict[str, Any]]:
    path = get_settings().data_path / "players.json"
    return _load_players(path.stat().st_mtime_ns if path.exists() else 0)


def players_version() -> int:
    """Return a cheap cache key that changes whenever ``players.json`` changes."""
    path = get_settings().data_path / "players.json"
    return path.stat().st_mtime_ns if path.exists() else 0


def teams_version() -> int:
    """Return a cheap cache key that changes whenever ``teams.json`` changes."""
    path = get_settings().data_path / "teams.json"
    return path.stat().st_mtime_ns if path.exists() else 0


def get_team(team_id: str) -> dict[str, Any] | None:
    for t in teams():
        if t["id"] == team_id:
            return t
    return None


def get_player(player_id: str) -> dict[str, Any] | None:
    for p in players():
        if p["id"] == player_id:
            return p
    return None


def reset_cache() -> None:
    """Test/rebuild helper."""
    _load_teams.cache_clear()
    _load_players.cache_clear()
