"""Player routes: search, advanced filter, detail, similar players."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query

from api import data
from api.core.positions import normalize_position as _norm_pos
from api.ml.similar_compat import find_similar_players
from api.schemas import (
    PlayerSearchResponse,
    PlayerSummaryRich,
    SimilarPlayerRow,
)

logger = logging.getLogger("api.players")

router = APIRouter(prefix="/players", tags=["players"])


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _summary(p: dict) -> dict:
    """Lightweight summary used by the basic search/autocomplete route."""
    return {
        "id": p["id"],
        "name": p["name"],
        "position": p.get("position"),
        "position_code": _norm_pos(p.get("position")),
        "age": p.get("age"),
        "nationality": p.get("nationality"),
        "quota_status": p.get("quota_status"),
        "preferred_foot": p.get("preferred_foot"),
        "market_value_eur": p.get("market_value_eur"),
        "market_value_text": p.get("market_value_text"),
        "old_club": p.get("old_club"),
        "old_league": p.get("old_league"),
        "new_team": p.get("new_team"),
        "new_league": p.get("new_league"),
    }


def _rich_summary(p: dict) -> dict:
    """Richer summary used by the public player-pool page."""
    return {
        "id": p["id"],
        "name": p["name"],
        "position": p.get("position"),
        "position_code": _norm_pos(p.get("position")),
        "age": p.get("age"),
        "nationality": p.get("nationality"),
        "quota_status": p.get("quota_status"),
        "preferred_foot": p.get("preferred_foot"),
        "market_value_eur": p.get("market_value_eur"),
        "market_value_text": p.get("market_value_text"),
        "old_club": p.get("old_club"),
        "old_league": p.get("old_league"),
        "new_team": p.get("new_team"),
        "new_league": p.get("new_league"),
        "goals_per90": p.get("before_goals_per90"),
    }


def _fnum(v) -> float | None:
    """Safe float coercion for filtering; None for missing/NaN."""
    if v is None:
        return None
    try:
        x = float(v)
        import math
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Basic search (unchanged contract — autocomplete)
# --------------------------------------------------------------------------- #
@router.get("")
def search_players(
    q: str | None = Query(None, description="Name / nationality / position substring"),
    position: str | None = Query(None, description="Filter by position label"),
    limit: int = Query(20, ge=1, le=200),
) -> list[dict]:
    """Autocomplete search over the player pool."""
    query = (q or "").strip().lower()
    out = []
    for p in data.players():
        if query:
            haystack = " ".join(str(p.get(k, "")) for k in
                                 ("name", "nationality", "position", "old_club", "old_league", "new_team", "new_league")).lower()
            if query not in haystack:
                continue
        if position:
            if _norm_pos(p.get("position")) != _norm_pos(position):
                continue
        out.append(_summary(p))
        if len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------- #
# Feature 3 — Advanced multi-filter search
# --------------------------------------------------------------------------- #
@router.get("/search", response_model=PlayerSearchResponse)
def advanced_search(
    q: str | None = Query(None, description="Free-text substring"),
    position: str | None = Query(None, description="Comma-separated positions, e.g. LW,RW"),
    nationality: str | None = Query(None, description="Substring match"),
    quota_status: str | None = Query(None, description="thai | asean | foreign"),
    preferred_foot: str | None = Query(None, description="Left | Right"),
    age_min: float | None = Query(None, ge=14, le=50),
    age_max: float | None = Query(None, ge=14, le=50),
    market_value_max: float | None = Query(None, ge=0, description="Max market value in EUR"),
    league: str | None = Query(None, description="Current league name"),
    country: str | None = Query(None, description="old_country substring"),
    new_team: str | None = Query(None, description="Filter to players belonging to this team (by team id or name)"),
    sort: str | None = Query(None, description="age | market_value | goals_per90"),
    sort_dir: str | None = Query(None, description="asc | desc (default depends on sort field)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
) -> PlayerSearchResponse:
    """Advanced, multi-filter, paginated player search."""
    positions = (
        [s.strip() for s in position.split(",") if s.strip()]
        if position else None
    )
    # Normalize to canonical short codes (e.g. "ST", "LW"); also accept the
    # raw codes so a filter value of "ST,LW" works directly.
    if positions:
        positions = [_norm_pos(p) for p in positions]
    positions_upper = [p.upper() for p in positions] if positions else None
    query_text = (q or "").strip().lower()
    nationality_q = (nationality or "").strip().lower()
    league_q = (league or "").strip().lower()
    country_q = (country or "").strip().lower()
    foot_q = (preferred_foot or "").strip().lower()
    quota_q = (quota_status or "").strip().lower()

    # Resolve new_team filter: accept team id (e.g. "buriram-united") or name
    new_team_name: str | None = None
    if new_team:
        # Try to match by team id first
        matched_team = data.get_team(new_team)
        if matched_team:
            new_team_name = matched_team.get("name", "").lower()
        else:
            new_team_name = new_team.strip().lower()

    candidates: list[dict] = []
    for p in data.players():
        # --- text filters ---
        if query_text:
            haystack = " ".join(str(p.get(k, "")) for k in
                                 ("name", "nationality", "position", "old_club", "old_league", "new_team", "new_league")).lower()
            if query_text not in haystack:
                continue
        if positions and _norm_pos(p.get("position")) not in positions_upper:
            continue
        if nationality_q and nationality_q not in (p.get("nationality") or "").lower():
            continue
        if quota_q and (p.get("quota_status") or "").lower() != quota_q:
            continue
        if foot_q and (p.get("preferred_foot") or "").lower() != foot_q:
            continue
        if league_q:
            current_league = str(p.get("new_league") or p.get("old_league") or "").strip().lower()
            if league_q != current_league:
                continue
        if country_q and country_q not in (p.get("old_country") or "").lower():
            continue
        if new_team_name and new_team_name != str(p.get("new_team") or "").strip().lower():
            continue

        # --- numeric filters ---
        age = _fnum(p.get("age"))
        if age_min is not None and (age is None or age < age_min):
            continue
        if age_max is not None and (age is None or age > age_max):
            continue
        mv = _fnum(p.get("market_value_eur"))
        if market_value_max is not None:
            if mv is None or mv > market_value_max:
                continue

        candidates.append(p)

    # --- sort ---
    def sort_key(p):
        if sort == "age":
            return _fnum(p.get("age")) or 0
        if sort == "market_value":
            return _fnum(p.get("market_value_eur")) or 0
        if sort == "goals_per90":
            return _fnum(p.get("before_goals_per90")) or 0
        return 0  # default: insertion order (CSV order)

    default_reverse = sort in ("market_value", "goals_per90")
    if sort_dir == "asc":
        reverse = False
    elif sort_dir == "desc":
        reverse = True
    else:
        reverse = default_reverse
    candidates.sort(key=sort_key, reverse=reverse)

    total = len(candidates)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = candidates[start:end]

    results = [PlayerSummaryRich(**_rich_summary(p)) for p in page_items]
    return PlayerSearchResponse(
        total=total,
        page=page,
        page_size=page_size,
        results=results,
    )


@router.get("/leagues")
def player_leagues() -> list[dict[str, str | int]]:
    """Current leagues represented in the scouting pool."""
    counts: dict[str, int] = {}
    for player in data.players():
        league = str(player.get("new_league") or "").strip()
        if league:
            counts[league] = counts.get(league, 0) + 1
    return [
        {"name": name, "count": count}
        for name, count in sorted(counts.items())
    ]


@router.get("/team-options")
def player_team_options() -> list[dict[str, str | int]]:
    """League/team pairs represented in the current scouting player pool."""
    counts: dict[tuple[str, str], int] = {}
    for player in data.players():
        league = str(player.get("new_league") or "").strip()
        team = str(player.get("new_team") or "").strip()
        if not league or not team:
            continue
        key = (league, team)
        counts[key] = counts.get(key, 0) + 1

    return [
        {"league": league, "name": team, "count": count}
        for (league, team), count in sorted(
            counts.items(),
            key=lambda item: (item[0][0].casefold(), item[0][1].casefold()),
        )
    ]


# --------------------------------------------------------------------------- #
# Feature 2 — Similar players
# --------------------------------------------------------------------------- #
@router.get("/{player_id}/similar", response_model=list[SimilarPlayerRow])
def similar_players_route(
    player_id: str,
    top_k: int = Query(5, ge=1, le=30),
    team_id: str | None = Query(None, description="If given, compute overall adaptation score for this team"),
) -> list[SimilarPlayerRow]:
    """Rank the pool by playing-style similarity to the given player."""
    if not data.get_player(player_id):
        raise HTTPException(404, f"Player '{player_id}' not found")

    team = data.get_team(team_id) if team_id else None
    if team_id and team is None:
        raise HTTPException(404, f"Team '{team_id}' not found")

    rows = find_similar_players(player_id, top_k=top_k, team_id=team_id)
    out: list[SimilarPlayerRow] = []
    for r in rows:
        overall = r.get("team_fit_score") if team is not None else None
        out.append(SimilarPlayerRow(
            rank=r["rank"],
            id=r["id"],
            name=r["name"],
            position=r.get("position"),
            nationality=r.get("nationality"),
            age=r.get("age"),
            similarity_score=r["similarity_score"],
            overall_adaptation_score=overall,
            market_value_eur=r.get("market_value_eur"),
            market_value_text=r.get("market_value_text"),
            market_value_date=r.get("market_value_date"),
            value_assessment=r.get("value_assessment"),
        ))
    return out


# --------------------------------------------------------------------------- #
# Detail
# --------------------------------------------------------------------------- #
@router.get("/{player_id}")
def get_player(player_id: str) -> dict:
    p = data.get_player(player_id)
    if not p:
        raise HTTPException(404, f"Player '{player_id}' not found")
    # Return full record incl. all raw before_* stat columns.
    return p
