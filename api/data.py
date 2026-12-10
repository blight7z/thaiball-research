"""
In-memory data store: loads teams.json + players.json once at startup.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from api.core.config import get_settings


_EXTERNAL_URL = re.compile(r"^https?://", re.IGNORECASE)


def _without_external_urls(team: dict[str, Any]) -> dict[str, Any]:
    """Drop fields that point at externally hosted files, such as FotMob logos.

    The snapshot file stays frozen; the API simply never serves those URLs.
    """
    return {
        key: value
        for key, value in team.items()
        if not (isinstance(value, str) and _EXTERNAL_URL.match(value))
    }


@lru_cache(maxsize=4)
def _load_teams(_version: int) -> list[dict[str, Any]]:
    path = get_settings().data_path / "teams.json"
    if not path.exists():
        return []
    return [
        _without_external_urls(team)
        for team in json.loads(path.read_text(encoding="utf-8"))
    ]


@lru_cache(maxsize=4)
def _load_players(_version: int) -> list[dict[str, Any]]:
    path = get_settings().data_path / "players.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def _load_player_aliases(_version: int) -> dict[str, list[str]]:
    path = get_settings().data_path / "player_aliases.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return {}
    return {
        str(player_id): [str(alias) for alias in aliases if str(alias).strip()]
        for player_id, aliases in payload.items()
        if isinstance(aliases, list)
    }


def teams() -> list[dict[str, Any]]:
    path = get_settings().data_path / "teams.json"
    return _load_teams(path.stat().st_mtime_ns if path.exists() else 0)


def players() -> list[dict[str, Any]]:
    path = get_settings().data_path / "players.json"
    return _load_players(path.stat().st_mtime_ns if path.exists() else 0)


def player_aliases() -> dict[str, list[str]]:
    """Return curated multilingual aliases keyed by the stable player ID."""
    path = get_settings().data_path / "player_aliases.json"
    return _load_player_aliases(path.stat().st_mtime_ns if path.exists() else 0)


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
    _load_player_aliases.cache_clear()
