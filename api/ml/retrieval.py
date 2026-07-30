"""Structured retrieval-augmented generation for Scout Chat.

The retrieval layer is deliberately deterministic: Python computes player
profiles, team requirements, compatibility and similarity first.  Gemini only
turns the retrieved evidence into natural language.  This prevents an LLM from
inventing football statistics or treating a scouting index as a probability.
"""
from __future__ import annotations

from functools import lru_cache
import math
import re
import unicodedata
from typing import Any, Iterable

from api import data
from api.ml.attacker_profiles import (
    ATTACKER_AXES,
    ROLE_AXIS_WEIGHTS,
    build_attacker_profile,
    build_attacker_profiles,
    build_team_attacker_requirements,
    compute_attacker_team_fit,
    primary_attacker_role,
    role_compatibility,
    score_attacker_team_fit,
)
from api.ml.similar_compat import build_similarity_report


RAG_VERSION = "scout-rag-v1.2"

POSITION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ST": (
        "striker", "centre-forward", "centre forward", "center-forward",
        "number 9", "กองหน้า", "หน้าเป้า", "ศูนย์หน้า",
    ),
    "SS": ("second striker", "shadow striker", "หน้าต่ำ", "กองหน้าตัวต่ำ"),
    "LW": ("left winger", "left wing", "ปีกซ้าย"),
    "RW": ("right winger", "right wing", "ปีกขวา"),
    "AM": (
        "attacking midfielder", "attacking mid", "playmaker", "number 10",
        "กลางรุก", "กองกลางตัวรุก", "เพลย์เมกเกอร์",
    ),
}

SHORT_POSITION_PATTERNS: dict[str, re.Pattern[str]] = {
    code: re.compile(rf"(?<![a-z0-9]){code.lower()}(?![a-z0-9])")
    for code in POSITION_KEYWORDS
}

QUOTA_PATTERNS: dict[str, tuple[str, ...]] = {
    "thai": ("thai player", "thai nationality", "คนไทย", "นักเตะไทย", "สัญชาติไทย"),
    "asean": ("asean", "อาเซียน"),
    "foreign": ("foreign player", "foreign quota", "import player", "นักเตะต่างชาติ", "โควตาต่างชาติ"),
}

SIMILARITY_TERMS = (
    "similar", "similarity", "replacement", "alternative", "successor",
    "คล้าย", "ตัวแทน", "ทดแทน", "หาแทน", "มาแทน", "คนแทน",
    "แทนเขา", "แทนที่", "ผู้เล่นแทน",
)
METHODOLOGY_TERMS = (
    "formula", "method", "methodology", "calculate", "why",
    "สูตร", "วิธี", "คำนวณ", "ทำไม", "หลักการ",
)
LEAGUE_TERMS = (
    "league strength", "league rating", "league tier", "ความแข็งแกร่งลีก",
    "ระดับลีก", "แรงก์ลีก", "อันดับลีก",
)
AFFORDABLE_TERMS = (
    "affordable", "budget option", "budget replacement", "cheap", "low cost",
    "ไม่แพง", "ราคาถูก", "งบจำกัด", "ประหยัด", "คุ้มราคา",
)

_REQUESTED_STAT_FIELDS = {
    "total_goals": "before_goals",
    "total_assists": "before_assists",
    "goals_per90": "before_goals_per90",
    "assists_per90": "before_assists_per90",
    "minutes": "before_minutes",
    "matches": "before_matches",
    "starts": "before_started",
}

_BUDGET_NUMBER_PATTERN = r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
_BUDGET_MULTIPLIER_PATTERN = r"(?:ล้าน|พัน|m|k)"
_BUDGET_CURRENCY_PATTERN = (
    r"(?:€|฿|ยูโร|บาท|(?<![a-z])eur(?![a-z])|(?<![a-z])thb(?![a-z]))"
)
_BUDGET_PATTERNS = (
    re.compile(
        rf"(?P<currency>{_BUDGET_CURRENCY_PATTERN})\s*"
        rf"(?P<amount>{_BUDGET_NUMBER_PATTERN})"
        rf"(?:\s*(?P<multiplier>{_BUDGET_MULTIPLIER_PATTERN}))?"
    ),
    re.compile(
        rf"(?P<amount>{_BUDGET_NUMBER_PATTERN})"
        rf"(?:\s*(?P<multiplier>{_BUDGET_MULTIPLIER_PATTERN}))?\s*"
        rf"(?P<currency>{_BUDGET_CURRENCY_PATTERN})"
    ),
)

# Common scouting-question words must never be treated as a partial player-name
# match.  This matters for real names such as "Evidence Makgopa": a request to
# "use the available evidence" should not silently add that player.
PLAYER_TOKEN_STOPWORDS = {
    "alternative",
    "available",
    "club",
    "evidence",
    "fit",
    "football",
    "league",
    "method",
    "player",
    "replacement",
    "scout",
    "season",
    "similar",
    "similarity",
    "team",
    "united",
}

FOLLOW_UP_ENTITY_TERMS = (
    "he", "him", "his", "that player", "this player", "both", "they", "them",
    "what about", "แล้วเขา", "เขาล่ะ", "เขาละ", "คนนี้", "คนนั้น", "รายนี้",
    "ทั้งคู่", "สองคนนี้", "พวกเขา", "แล้วคนนี้", "แล้วทั้งคู่",
)


def _fnum(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _fmt(value: Any, digits: int = 2) -> str:
    number = _fnum(value)
    return "—" if number is None else f"{number:.{digits}f}"


def _fmt_count(value: Any) -> str:
    number = _fnum(value)
    if number is None:
        return "—"
    if number.is_integer():
        return f"{number:,.0f}"
    return f"{number:,.2f}"


def _contains_thai(text: str) -> bool:
    return bool(re.search(r"[\u0E00-\u0E7F]", text))


def _normalise_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _detect_requested_metrics(query: str) -> list[str]:
    """Resolve whether the latest question asks for totals or per-90 rates.

    A season total and a per-90 rate are different facts.  The distinction is
    made before generation so an LLM cannot silently substitute one for the
    other when the user asks a short question such as "ยิงไปกี่ลูกแล้ว".
    """
    q = _normalise_text(query)

    def matches(*patterns: str) -> bool:
        return any(re.search(pattern, q) is not None for pattern in patterns)

    shared_goal_assist_per90 = matches(
        r"\bgoals?\s+(?:and|&)\s+assists?\s+per\s*90\b",
        r"(?:ประตู|ยิง)\s*(?:และ|กับ|,)\s*(?:แอสซิสต์|แอสซิส)\s*ต่อ\s*90",
    )
    goal_per90 = shared_goal_assist_per90 or matches(
        r"(?<![a-z0-9])g\s*/\s*90(?![a-z0-9])",
        r"\bgoals?\s*(?:/|per)\s*90\b",
        r"(?:ยิง|ประตู)[^?\n]{0,16}ต่อ\s*90",
    )
    assist_per90 = shared_goal_assist_per90 or matches(
        r"(?<![a-z0-9])a\s*/\s*90(?![a-z0-9])",
        r"\bassists?\s*(?:/|per)\s*90\b",
        r"(?:แอสซิสต์|แอสซิส)[^?\n]{0,16}ต่อ\s*90",
    )
    total_goals = matches(
        r"\bhow many\s+(?:total\s+)?goals?\b",
        r"\b(?:total|season(?:al)?)\s+goals?\b",
        r"\bgoals?\s+(?:total|altogether)\b",
        r"(?:ยิง|ทำประตู)[^?\n]{0,20}กี่(?:ลูก|ประตู)",
        r"กี่ประตู",
        r"(?:ประตู|ยิง)[^?\n]{0,10}(?:รวม|ทั้งหมด)",
        r"(?:จำนวน|รวม)[^?\n]{0,10}ประตู",
        r"(?:ใคร|คนไหน)[^?\n]{0,28}(?:ยิง|ทำประตู)[^?\n]{0,18}(?:มากกว่า|น้อยกว่า|สูงกว่า)",
        r"(?:ยิง|ทำประตู)[^?\n]{0,18}(?:มากกว่า|น้อยกว่า)",
        r"\bwho\b[^?\n]{0,40}\b(?:more|fewer)\s+goals?\b",
    )
    total_assists = matches(
        r"\bhow many\s+(?:total\s+)?assists?\b",
        r"\b(?:total|season(?:al)?)\s+assists?\b",
        r"\bassists?\s+(?:total|altogether)\b",
        r"(?:ทำ|มี)?(?:แอสซิสต์|แอสซิส)[^?\n]{0,16}กี่(?:ครั้ง|ลูก)?",
        r"กี่(?:แอสซิสต์|แอสซิส)",
        r"(?:แอสซิสต์|แอสซิส)[^?\n]{0,10}(?:รวม|ทั้งหมด)",
        r"(?:ใคร|คนไหน)[^?\n]{0,28}(?:แอสซิสต์|แอสซิส)[^?\n]{0,18}(?:มากกว่า|น้อยกว่า|สูงกว่า)",
        r"\bwho\b[^?\n]{0,40}\b(?:more|fewer)\s+assists?\b",
    )
    minutes = matches(
        r"\bhow many\s+minutes\b",
        r"\b(?:total\s+minutes|minutes\s+played)\b",
        r"กี่นาที",
        r"นาที(?:รวม|ทั้งหมด)",
    )
    matches_played = matches(
        r"\bhow many\s+matches\b",
        r"\b(?:total\s+matches|matches\s+played)\b",
        r"กี่นัด",
        r"ลง(?:สนาม|เล่น)[^?\n]{0,10}กี่(?:นัด|เกม)",
    )
    starts = matches(
        r"\bhow many\s+starts\b",
        r"\b(?:total\s+starts|starts\s+made)\b",
        r"ตัวจริง[^?\n]{0,10}กี่(?:นัด|ครั้ง)",
    )

    requested: list[str] = []
    if total_goals:
        requested.append("total_goals")
    if goal_per90:
        requested.append("goals_per90")
    if total_assists:
        requested.append("total_assists")
    if assist_per90:
        requested.append("assists_per90")
    if minutes:
        requested.append("minutes")
    if matches_played:
        requested.append("matches")
    if starts:
        requested.append("starts")
    return requested


def _latin_fold(text: str) -> str:
    """Remove Latin diacritics for matching without altering stored names."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _phrase_in_text(text: str, phrase: str) -> bool:
    """Match a phrase with token boundaries for Latin text and substring for Thai."""
    phrase = _normalise_text(phrase)
    if not phrase:
        return False
    if not _contains_thai(phrase):
        haystack = _latin_fold(text)
        needle = _latin_fold(phrase)
        return bool(
            re.search(
                rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])",
                haystack,
            )
        )
    return phrase in text


def _detect_positions(query: str) -> list[str]:
    q = _normalise_text(query)
    hits: list[str] = []
    for code, keywords in POSITION_KEYWORDS.items():
        if any(keyword in q for keyword in keywords) or SHORT_POSITION_PATTERNS[code].search(q):
            hits.append(code)
    return hits


def _detect_quota(query: str) -> str | None:
    q = _normalise_text(query)
    for quota, patterns in QUOTA_PATTERNS.items():
        if any(pattern in q for pattern in patterns):
            return quota
    return None


def _detect_numeric_budget(query: str) -> tuple[float, str] | None:
    """Return an explicit money ceiling without treating bare numbers as budgets.

    A currency marker is mandatory, so ages, seasons and requested result counts
    cannot silently become transfer-budget filters.
    """
    q = _normalise_text(query)
    matches = [
        match
        for pattern in _BUDGET_PATTERNS
        if (match := pattern.search(q)) is not None
    ]
    if not matches:
        return None

    match = min(matches, key=lambda item: item.start())
    amount = _fnum(match.group("amount").replace(",", ""))
    if amount is None or amount <= 0:
        return None

    multiplier = str(match.group("multiplier") or "").casefold()
    if multiplier in {"ล้าน", "m"}:
        amount *= 1_000_000
    elif multiplier in {"พัน", "k"}:
        amount *= 1_000

    currency_token = str(match.group("currency") or "").casefold()
    currency = "EUR" if currency_token in {"eur", "ยูโร", "€"} else "THB"
    return amount, currency


def detect_named_team(query: str) -> dict[str, Any] | None:
    """Resolve a team mentioned by full name or an unambiguous name token."""
    q = _normalise_text(query)
    ranked: list[tuple[int, dict[str, Any]]] = []
    for team in data.teams():
        name = _normalise_text(str(team.get("name") or ""))
        if not name:
            continue
        tokens = [token for token in re.split(r"[^\w]+", name) if len(token) >= 4]
        score = 100 if name in q else max((len(token) for token in tokens if token in q), default=0)
        if score:
            ranked.append((score, team))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1] if ranked else None


def _detect_named_players_in_text(text: str) -> list[dict[str, Any]]:
    """Resolve full names, curated aliases and only unambiguous name tokens."""
    q = _normalise_text(text)
    if not q:
        return []

    players = data.players()
    by_id = {str(player.get("id") or ""): player for player in players}
    normalised_names = {
        player_id: _normalise_text(str(player.get("name") or ""))
        for player_id, player in by_id.items()
    }

    scores: dict[str, int] = {}
    explicit_ids: set[str] = set()
    for player_id, name in normalised_names.items():
        if len(name) >= 3 and _phrase_in_text(q, name):
            scores[player_id] = 4000 + len(name)
            explicit_ids.add(player_id)

    claimed_latin_tokens: set[str] = set()
    for player_id, aliases in data.player_aliases().items():
        player = by_id.get(player_id)
        if player is None:
            continue
        best_alias_length = 0
        for alias in aliases:
            normalised_alias = _normalise_text(alias)
            if not _phrase_in_text(q, normalised_alias):
                continue

            # A short alias such as "Ronaldo" must not override an explicitly
            # named different player such as "Ronaldo Martínez".
            shadowed_by_explicit_name = any(
                explicit_id != player_id
                and normalised_alias in normalised_names.get(explicit_id, "")
                for explicit_id in explicit_ids
            )
            if shadowed_by_explicit_name:
                continue

            best_alias_length = max(best_alias_length, len(normalised_alias))
            if not _contains_thai(normalised_alias):
                claimed_latin_tokens.update(
                    token
                    for token in re.split(r"[^a-z0-9]+", _latin_fold(normalised_alias))
                    if len(token) >= 4
                )
        if best_alias_length:
            scores[player_id] = max(
                scores.get(player_id, 0),
                3000 + best_alias_length,
            )

    token_owners: dict[str, set[str]] = {}
    player_tokens: dict[str, list[str]] = {}
    for player_id, name in normalised_names.items():
        tokens = [
            _latin_fold(token)
            for token in re.split(r"[^\w]+", name)
            if len(token) >= 4
        ]
        usable = [
            token
            for token in tokens
            if token not in PLAYER_TOKEN_STOPWORDS
        ]
        player_tokens[player_id] = usable
        for token in set(usable):
            token_owners.setdefault(token, set()).add(player_id)

    for player_id, tokens in player_tokens.items():
        if player_id in scores:
            continue
        token_hits = [
            token
            for token in tokens
            if token not in claimed_latin_tokens
            and len(token_owners.get(token, set())) == 1
            and _phrase_in_text(q, token)
        ]
        if token_hits:
            scores[player_id] = sum(len(token) for token in token_hits)

    ranked = sorted(
        (
            (score, str(by_id[player_id].get("name") or ""), by_id[player_id])
            for player_id, score in scores.items()
            if player_id in by_id
        ),
        key=lambda item: (-item[0], item[1]),
    )
    return [player for _, _, player in ranked[:3]]


def _detect_named_players(
    query: str,
    messages: Iterable[dict[str, str]] = (),
) -> list[dict[str, Any]]:
    """Prefer current-query entities; consult one prior turn only for follow-ups."""
    current = _detect_named_players_in_text(query)
    if current:
        return current

    q = _normalise_text(query)
    if not any(term in q for term in FOLLOW_UP_ENTITY_TERMS):
        return []

    for message in reversed(list(messages)[-6:]):
        if message.get("role") != "user":
            continue
        content = str(message.get("content") or "")
        if _normalise_text(content) == q:
            continue
        previous = _detect_named_players_in_text(content)
        if previous:
            return previous
    return []


def _current_team_name(player: dict[str, Any]) -> str:
    return str(
        player.get("profile_current_team")
        or player.get("new_team")
        or player.get("old_club")
        or "Unknown club"
    )


def _already_at_team(player: dict[str, Any], team: dict[str, Any]) -> bool:
    target = _normalise_text(str(team.get("name") or ""))
    if not target:
        return False
    values = {
        _normalise_text(str(player.get(key) or ""))
        for key in ("profile_current_team", "new_team", "old_club")
    }
    return target in values


def _role_quality(profile: dict[str, Any], role: str) -> float:
    weights = ROLE_AXIS_WEIGHTS.get(role, ROLE_AXIS_WEIGHTS["AM"])
    return float(sum(float(profile["axes"][axis]) * weights[axis] for axis in ATTACKER_AXES))


@lru_cache(maxsize=8)
def _league_metadata_coverage(players_version: int) -> tuple[int, int]:
    """Return complete league-strength rows for the current player snapshot."""
    del players_version  # cache key only; the data module owns the snapshot.
    players = data.players()
    covered = sum(
        1
        for player in players
        if _fnum(player.get("old_league_rating")) is not None
        and _fnum(player.get("old_league_tier")) is not None
        and _fnum(player.get("old_league_global_rank")) is not None
    )
    return covered, len(players)


@lru_cache(maxsize=128)
def _rank_team_role(
    players_version: int,
    teams_version: int,
    team_id: str,
    reference_role: str,
    quota: str | None,
) -> tuple[dict[str, Any], ...]:
    """Cache a role-specific compatibility ranking for structured retrieval."""
    del players_version, teams_version
    team = data.get_team(team_id)
    if team is None:
        return ()
    players = data.players()
    profiles = build_attacker_profiles(players, reference_role=reference_role)
    team_profile = build_team_attacker_requirements(team, data.teams(), reference_role)
    rows: list[dict[str, Any]] = []
    for player in players:
        player_id = str(player.get("id") or "")
        player_role = primary_attacker_role(player)
        if not player_id or player_id not in profiles or player_role is None:
            continue
        if role_compatibility(reference_role, player_role) < 0.72:
            continue
        if quota and str(player.get("quota_status") or "").casefold() != quota:
            continue
        if _already_at_team(player, team):
            continue
        profile = profiles[player_id]
        if float(profile.get("minutes") or 0.0) < 450 or float(profile.get("data_confidence") or 0.0) < 60:
            continue
        fit = score_attacker_team_fit(player, profile, team_profile)
        rows.append({"player": player, "fit": fit, "profile": profile})
    rows.sort(
        key=lambda row: (
            row["fit"]["compatibility_score"],
            row["fit"]["components"]["data_confidence"],
            row["fit"]["components"]["quality_score"],
        ),
        reverse=True,
    )
    return tuple(rows)


@lru_cache(maxsize=32)
def _rank_quality_role(
    players_version: int,
    reference_role: str,
    quota: str | None,
) -> tuple[dict[str, Any], ...]:
    del players_version
    players = data.players()
    profiles = build_attacker_profiles(players, reference_role=reference_role)
    rows: list[dict[str, Any]] = []
    for player in players:
        player_id = str(player.get("id") or "")
        player_role = primary_attacker_role(player)
        if not player_id or player_id not in profiles or player_role is None:
            continue
        if role_compatibility(reference_role, player_role) < 0.72:
            continue
        if quota and str(player.get("quota_status") or "").casefold() != quota:
            continue
        profile = profiles[player_id]
        if float(profile.get("minutes") or 0.0) < 450 or float(profile.get("data_confidence") or 0.0) < 60:
            continue
        rows.append({
            "player": player,
            "profile": profile,
            "quality_score": round(_role_quality(profile, reference_role), 1),
        })
    rows.sort(
        key=lambda row: (row["quality_score"], row["profile"]["data_confidence"]),
        reverse=True,
    )
    return tuple(rows)


def _merge_candidate_rankings(
    team: dict[str, Any] | None,
    roles: list[str],
    quota: str | None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    by_player: dict[str, dict[str, Any]] = {}
    for role in roles:
        if team is not None:
            ranking = _rank_team_role(
                data.players_version(), data.teams_version(), str(team["id"]), role, quota,
            )
            rows = list(ranking[: max(20, top_k * 4)])
            for row in rows:
                row = dict(row)
                row["retrieval_role"] = role
                score = float(row["fit"]["compatibility_score"])
                player_id = str(row["player"]["id"])
                if player_id not in by_player or score > float(by_player[player_id]["fit"]["compatibility_score"]):
                    by_player[player_id] = row
        else:
            ranking = _rank_quality_role(data.players_version(), role, quota)
            rows = list(ranking[: max(20, top_k * 4)])
            for row in rows:
                row = dict(row)
                row["retrieval_role"] = role
                score = float(row["quality_score"])
                player_id = str(row["player"]["id"])
                if player_id not in by_player or score > float(by_player[player_id]["quality_score"]):
                    by_player[player_id] = row
    merged = list(by_player.values())
    if team is not None:
        merged.sort(key=lambda row: row["fit"]["compatibility_score"], reverse=True)
    else:
        merged.sort(key=lambda row: row["quality_score"], reverse=True)
    return merged[:top_k]


def _source(
    source_id: str,
    kind: str,
    title: str,
    description: str,
    href: str | None = None,
) -> dict[str, Any]:
    return {
        "id": source_id,
        "kind": kind,
        "title": title,
        "description": description,
        "href": href,
    }


def _top_axes(profile: dict[str, Any], count: int = 3) -> str:
    axes = profile.get("axes") or {}
    ranked = sorted(axes.items(), key=lambda item: float(item[1]), reverse=True)[:count]
    return ", ".join(f"{axis} {float(value):.1f}" for axis, value in ranked)


def _player_facts(
    player: dict[str, Any],
    profile: dict[str, Any],
    fit: dict[str, Any] | None = None,
    similarity: float | None = None,
) -> list[str]:
    facts = [
        f"Name: {player.get('name')} | role: {profile.get('comparison_role') or profile.get('role')} | position: {player.get('position')}",
        f"Current club: {_current_team_name(player)} | source league: {player.get('old_league')} | season: {player.get('season')}",
        f"Age: {_fmt(player.get('age'), 0)} | nationality: {player.get('nationality') or '—'} | minutes in sample: {_fmt(profile.get('minutes'), 0)}",
        (
            f"Snapshot season totals: goals {_fmt_count(player.get('before_goals'))} | "
            f"assists {_fmt_count(player.get('before_assists'))} | "
            f"matches {_fmt_count(player.get('before_matches'))} | "
            f"starts {_fmt_count(player.get('before_started'))} | "
            f"minutes {_fmt_count(player.get('before_minutes'))}"
        ),
        f"G/90 {_fmt(player.get('before_goals_per90'))} | A/90 {_fmt(player.get('before_assists_per90'))} | chances created/90 {_fmt(player.get('before_chances_created_per90'))}",
        f"Strongest role-percentile axes: {_top_axes(profile)} | data confidence {float(profile.get('data_confidence') or 0):.1f}/100",
        (
            f"League context: rating {_fmt(player.get('old_league_rating'))}, "
            f"Thai-relative tier {_fmt(player.get('old_league_tier'), 3)}, "
            f"global rank {_fmt(player.get('old_league_global_rank'), 0)}"
        ),
    ]
    if player.get("market_value_text"):
        facts.append(
            f"Estimated market-value snapshot: {player.get('market_value_text')}"
            + (f" ({player.get('market_value_date')})" if player.get("market_value_date") else "")
        )
    if fit is not None:
        components = fit["components"]
        facts.extend([
            f"Tactical Alignment index: {fit['compatibility_score']}/100 (not a transfer-success probability)",
            (
                f"Fit components: tactical requirement fit {components['tactical_fit']}/100, "
                f"role quality {components['quality_score']}/100 (context only), "
                f"data confidence {components['data_confidence']}/100 (not scored)"
            ),
            f"Strengths for this comparison: {', '.join(fit.get('strengths') or []) or 'none above threshold'}",
            f"Requirement shortfalls: {', '.join(fit.get('weaknesses') or []) or 'none above threshold'}",
        ])
    if similarity is not None:
        facts.append(f"Learned Similarity V3 to the reference player: {similarity:.1f}/100 (an ML index, not quality or transfer-success probability)")
    return facts


def _team_facts(team: dict[str, Any]) -> list[str]:
    return [
        f"Team: {team.get('name')} | league: {team.get('league')} | season: {team.get('season')}",
        f"Possession {_fmt(team.get('average_possession'), 1)}% | goals/match {_fmt(team.get('goals_per_match'))} | conceded/match {_fmt(team.get('goals_conceded_per_match'))}",
        f"xG {_fmt(team.get('expected_goals'), 1)} | big chances {_fmt(team.get('big_chances'), 0)} | shots on target/match {_fmt(team.get('shots_on_target_per_match'), 1)}",
        f"Accurate passes/match {_fmt(team.get('accurate_passes_per_match'), 1)} | crosses/match {_fmt(team.get('accurate_crosses_per_match'), 1)} | FotMob rating {_fmt(team.get('fotmob_rating'))}",
    ]


def retrieve_context(
    query: str,
    team: dict[str, Any] | None = None,
    messages: Iterable[dict[str, str]] = (),
) -> dict[str, Any]:
    """Retrieve auditable evidence for a scouting-chat question."""
    messages = list(messages)
    if team is None:
        team = detect_named_team(query)
    positions = _detect_positions(query)
    quota = _detect_quota(query)
    named = _detect_named_players(query, messages)
    q = _normalise_text(query)
    wants_similarity = any(term in q for term in SIMILARITY_TERMS)
    wants_methodology = any(term in q for term in METHODOLOGY_TERMS)
    wants_league = any(term in q for term in LEAGUE_TERMS)
    requested_metrics = _detect_requested_metrics(query)
    numeric_budget = _detect_numeric_budget(query) if wants_similarity else None
    wants_affordable = numeric_budget is not None or any(
        term in q for term in AFFORDABLE_TERMS
    )

    evidence: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    top_blocks: list[str] = []
    named_blocks: list[str] = []
    requested_stat_answers: list[dict[str, Any]] = []

    def add_evidence(kind: str, title: str, description: str, facts: list[str], href: str | None = None) -> str:
        source_id = f"S{len(sources) + 1}"
        sources.append(_source(source_id, kind, title, description, href))
        evidence.append({"source_id": source_id, "kind": kind, "title": title, "facts": facts})
        return source_id

    team_source_id: str | None = None
    if team is not None:
        team_source_id = add_evidence(
            "team",
            str(team.get("name") or "Target team"),
            f"Current team-stat snapshot · {team.get('league')} · {team.get('season')}",
            _team_facts(team),
            f"/teams/{team.get('id')}",
        )

    for player in named:
        role = primary_attacker_role(player)
        if role is None:
            continue
        profile = build_attacker_profile(player, data.players(), reference_role=role)
        fit = compute_attacker_team_fit(player, team, data.players(), data.teams()) if team is not None else None
        source_id = add_evidence(
            "player",
            str(player.get("name") or "Player"),
            f"Current player-stat snapshot · {player.get('old_league')} · {player.get('season')}",
            _player_facts(player, profile, fit=fit),
            f"/players/{player.get('id')}",
        )
        if requested_metrics:
            requested_stat_answers.append({
                "source_id": source_id,
                "player_name": str(player.get("name") or "Player"),
                "season": player.get("season"),
                "league": player.get("old_league"),
                "values": {
                    metric: player.get(_REQUESTED_STAT_FIELDS[metric])
                    for metric in requested_metrics
                },
            })
        named_blocks.append(
            f"[{source_id}] {player.get('name')} — {_top_axes(profile)}"
            + (f"; Tactical Alignment {fit['compatibility_score']}/100" if fit else "")
        )

        if wants_similarity:
            if numeric_budget is not None:
                budget_amount, budget_currency = numeric_budget
            else:
                budget_amount = (
                    _fnum(player.get("market_value_eur")) if wants_affordable else None
                )
                budget_currency = "EUR"
            report = build_similarity_report(
                str(player.get("id")), top_k=5, team_id=str(team.get("id")) if team else None,
                max_market_value=budget_amount,
                budget_currency=budget_currency,
            )
            if report:
                for row in report.get("results", [])[:5]:
                    candidate = data.get_player(str(row.get("id")))
                    if candidate is None:
                        continue
                    candidate_role = primary_attacker_role(candidate) or role
                    candidate_profile = build_attacker_profile(
                        candidate, data.players(), reference_role=role,
                    )
                    candidate_fit = (
                        compute_attacker_team_fit(candidate, team, data.players(), data.teams())
                        if team is not None else None
                    )
                    candidate_source = add_evidence(
                        "similar-player",
                        str(candidate.get("name") or "Similar player"),
                        f"Learned Similarity V3 result for {player.get('name')}",
                        _player_facts(
                            candidate,
                            candidate_profile,
                            fit=candidate_fit,
                            similarity=float(row.get("similarity_score") or 0.0),
                        ),
                        f"/players/{candidate.get('id')}",
                    )
                    top_blocks.append(
                        f"[{candidate_source}] {candidate.get('name')} — Learned Similarity V3 "
                        f"{float(row.get('similarity_score') or 0):.1f}/100"
                        + (f"; Tactical Alignment {candidate_fit['compatibility_score']}/100" if candidate_fit else "")
                    )
                budget = report.get("budget_filter") or {}
                if budget.get("active"):
                    ceiling_eur = _fnum(budget.get("max_market_value_eur"))
                    ceiling_thb = _fnum(budget.get("max_market_value_thb"))
                    add_evidence(
                        "budget-screen",
                        f"Affordable replacement screen for {player.get('name')}",
                        (
                            "Explicit numeric budget ceiling extracted from the question"
                            if numeric_budget is not None
                            else
                            "Qualitative budget request interpreted as candidates at or below "
                            "the reference player's estimated market-value snapshot"
                        ),
                        [
                            (
                                f"Applied ceiling: EUR {ceiling_eur:,.0f} "
                                f"(approximately THB {ceiling_thb:,.0f} at the prototype rate)"
                                if ceiling_eur is not None and ceiling_thb is not None
                                else "A qualitative affordability filter was requested"
                            ),
                            (
                                f"Eligible candidates with known values: "
                                f"{int(budget.get('eligible_candidate_count') or 0):,}"
                            ),
                            (
                                f"Excluded over budget: "
                                f"{int(budget.get('excluded_over_budget_count') or 0):,}; "
                                f"excluded for missing values: "
                                f"{int(budget.get('excluded_missing_value_count') or 0):,}"
                            ),
                            "Market values are dated estimates, not asking prices, wages or total transfer costs",
                            (
                                "The explicit currency amount from the question was applied before top-k ranking"
                                if numeric_budget is not None
                                else
                                "State the inferred ceiling in the answer and ask the user to provide a numeric budget if they want a different limit"
                            ),
                        ],
                    )

    # A question about a named player should stay focused on that player.
    # Candidate ranking is retrieved only when the user has not named anyone;
    # a similarity request has its own result set above.
    if not named and not requested_metrics and not (wants_methodology or wants_similarity or wants_league):
        roles = positions or ["ST", "AM", "LW", "RW"]
        candidates = _merge_candidate_rankings(team, roles, quota, top_k=5)
        for row in candidates:
            player = row["player"]
            profile = row["profile"]
            fit = row.get("fit")
            source_id = add_evidence(
                "candidate",
                str(player.get("name") or "Candidate"),
                (
                    f"Tactical-alignment-ranked candidate for {team.get('name')}"
                    if team else "Role-quality shortlist candidate"
                ),
                _player_facts(player, profile, fit=fit),
                f"/players/{player.get('id')}",
            )
            if fit:
                top_blocks.append(
                    f"[{source_id}] {player.get('name')} ({row['retrieval_role']}) — "
                    f"Tactical Alignment {fit['compatibility_score']}/100; "
                    f"confidence {fit['components']['data_confidence']}/100"
                )
            else:
                top_blocks.append(
                    f"[{source_id}] {player.get('name')} ({row['retrieval_role']}) — "
                    f"role quality {row['quality_score']}/100; "
                    f"confidence {profile['data_confidence']}/100"
                )

    if team is not None or (wants_methodology and not wants_similarity and not wants_league):
        add_evidence(
            "methodology",
            "Tactical Requirement Fit V3.1 methodology",
            "Auditable rule-based team-fit index; not a trained prediction model",
            [
                "axis_fit = 100 - 1.6 × max(team requirement - player percentile, 0)",
                "tactical fit = 70% role-style fit + 30% team-need fit",
                "Tactical Alignment = 100% Tactical Requirement Fit",
                "Role quality is supporting context and is not added to Tactical Alignment",
                "Minutes/age readiness and data confidence are shown separately and are not added to the headline score",
                "The score is a scouting index, not transfer-success probability",
            ],
        )

    if wants_similarity:
        add_evidence(
            "methodology",
            "Learned Similarity V3 methodology",
            "ML-based Core23 similar-player retrieval with a V2.1 safety fallback",
            [
                "V3 is a logistic-regression pair model trained on absolute differences across 23 role-normalized player features",
                "Positive examples are the same player in adjacent seasons; negatives are deterministic exact-role proxy players",
                "The model passed 2024→2025 temporal retrieval and strict unseen-player tests against V2.1 and unweighted Core23 baselines",
                "Live features are normalized within league-season-role, with a season-role fallback and low-minute shrinkage",
                "V2.1 is used only when the model artifact or at least 19 of 23 live features are unavailable",
                "The result is a learned similarity index, not player quality, tactical fit, or transfer-success probability",
            ],
        )

    if wants_league or named:
        covered, total = _league_metadata_coverage(data.players_version())
        add_evidence(
            "methodology",
            "League-strength metadata",
            "Opta league meta mapped by league and country during data collection",
            [
                "Available fields: seasonAverageRating, globalRank and Thai-relative tier",
                f"Current player snapshot coverage: {covered:,} of {total:,} players have league rating/tier/rank",
                "League strength is contextual evidence; a normalization formula must be validated before changing player percentiles",
            ],
        )

    return {
        "version": RAG_VERSION,
        "language": "th" if _contains_thai(query) else "en",
        "resolved_team_id": str(team.get("id")) if team else None,
        "resolved_team_name": str(team.get("name")) if team else None,
        "team_summary": " | ".join(_team_facts(team)) if team else None,
        "top_players": top_blocks,
        "named_players": named_blocks,
        "positions_detected": positions,
        "quota_detected": quota,
        "budget_detected": (
            {"amount": numeric_budget[0], "currency": numeric_budget[1]}
            if numeric_budget is not None
            else None
        ),
        "requested_metrics": requested_metrics,
        "requested_stat_answers": requested_stat_answers,
        "pool_size": len(data.players()),
        "evidence": evidence,
        "sources": sources,
        "policy": {
            "uses_post_transfer_prediction": False,
            "uses_financial_roi_prediction": False,
            "generation_must_cite_evidence_ids": True,
            "scores_are_indices_not_probabilities": True,
        },
        "debug": {
            "team_source_id": team_source_id,
            "named_player_count": len(named),
            "evidence_count": len(evidence),
        },
    }


def retrieval_public_sources(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the small, browser-safe source cards for an SSE metadata event."""
    return [dict(source) for source in ctx.get("sources", [])]


def retrieval_to_prompt_block(ctx: dict[str, Any]) -> str:
    """Render structured evidence into a strict grounding block for Gemini."""
    lines = [
        f"[SCOUT RAG EVIDENCE — {ctx.get('version', RAG_VERSION)}]",
        "Use only the evidence below for factual claims and numerical values.",
        "Cite the supporting evidence ID, for example [S1], in every factual paragraph.",
        "If evidence is missing, say that the current data cannot answer the question.",
        "Never call a fit/similarity/quality index a probability, prediction of success, or financial ROI.",
        "Do not use or mention legacy post-transfer model outputs.",
    ]
    requested_metrics = list(ctx.get("requested_metrics") or [])
    if requested_metrics:
        metric_labels = {
            "total_goals": "snapshot season-total goals",
            "total_assists": "snapshot season-total assists",
            "goals_per90": "G/90 rate",
            "assists_per90": "A/90 rate",
            "minutes": "snapshot minutes",
            "matches": "snapshot matches",
            "starts": "snapshot starts",
        }
        lines.extend([
            "The latest question explicitly requests: "
            + ", ".join(metric_labels[metric] for metric in requested_metrics) + ".",
            "Answer the requested metric or metrics first, using the matching field from each named-player source.",
            "A snapshot season total is not a career or all-competitions total; state the displayed league/season context.",
            "If a requested field is missing or shown as —, state that it is unavailable; never derive a total from a per-90 rate and minutes.",
        ])
        if not ctx.get("requested_stat_answers"):
            lines.append(
                "No matching named-player statistic was resolved for this request. Abstain instead of answering with unrelated candidates."
            )
        if any(metric in {"total_goals", "total_assists"} for metric in requested_metrics):
            lines.append(
                "Never substitute G/90 or A/90 for a requested total; per-90 values are rates, not event counts."
            )
        if any(metric in {"goals_per90", "assists_per90"} for metric in requested_metrics):
            lines.append(
                "For an explicit per-90 request, report the per-90 rate and do not relabel a season total as a rate."
            )
    if int((ctx.get("debug") or {}).get("named_player_count") or 0) >= 2:
        lines.extend(
            [
                "This is a multi-player comparison: compare like-for-like metrics only.",
                "State material differences in league, season, age and sample minutes.",
                "Do not declare one player universally better when the evidence supports only specific dimensions.",
            ]
        )
    for record in ctx.get("evidence", []):
        lines.append(f"\n[{record['source_id']}] {record['title']}")
        lines.extend(f"- {fact}" for fact in record.get("facts", []))
    lines.append("\n[END SCOUT RAG EVIDENCE]")
    return "\n".join(lines)


def _requested_stat_text(metric: str, value: Any, thai: bool) -> str:
    if _fnum(value) is None:
        labels_th = {
            "total_goals": "จำนวนประตูรวม",
            "total_assists": "จำนวนแอสซิสต์รวม",
            "goals_per90": "G/90",
            "assists_per90": "A/90",
            "minutes": "จำนวนนาที",
            "matches": "จำนวนนัด",
            "starts": "จำนวนการลงตัวจริง",
        }
        labels_en = {
            "total_goals": "total goals",
            "total_assists": "total assists",
            "goals_per90": "G/90",
            "assists_per90": "A/90",
            "minutes": "minutes",
            "matches": "matches",
            "starts": "starts",
        }
        if thai:
            return f"ไม่มีข้อมูล{labels_th.get(metric, metric)}ใน snapshot"
        return f"{labels_en.get(metric, metric)} unavailable in the snapshot"
    if metric == "total_goals":
        return f"{_fmt_count(value)} ประตูรวม" if thai else f"{_fmt_count(value)} total goals"
    if metric == "total_assists":
        return f"{_fmt_count(value)} แอสซิสต์รวม" if thai else f"{_fmt_count(value)} total assists"
    if metric == "goals_per90":
        return f"G/90 {_fmt(value)}"
    if metric == "assists_per90":
        return f"A/90 {_fmt(value)}"
    if metric == "minutes":
        return f"{_fmt_count(value)} นาที" if thai else f"{_fmt_count(value)} minutes"
    if metric == "matches":
        return f"{_fmt_count(value)} นัด" if thai else f"{_fmt_count(value)} matches"
    if metric == "starts":
        return f"ตัวจริง {_fmt_count(value)} นัด" if thai else f"{_fmt_count(value)} starts"
    return _fmt_count(value)


def offline_chat_reply(messages: list[dict[str, str]], ctx: dict[str, Any]) -> str:
    """Deterministic evidence-grounded answer when Gemini is unavailable."""
    thai = ctx.get("language") == "th"
    top = list(ctx.get("top_players") or [])
    named = list(ctx.get("named_players") or [])
    methodology = [
        record
        for record in ctx.get("evidence", [])
        if record.get("kind") == "methodology"
    ]
    requested_metrics = list(ctx.get("requested_metrics") or [])
    requested_stat_answers = list(ctx.get("requested_stat_answers") or [])
    if thai:
        lines = ["### คำตอบจากข้อมูลที่ตรวจสอบได้", ""]
        if requested_stat_answers:
            lines.append("**คำตอบตรงคำถาม**")
            for answer in requested_stat_answers:
                values = answer.get("values") or {}
                details = [
                    _requested_stat_text(metric, values.get(metric), True)
                    for metric in requested_metrics
                ]
                context_text = " · ".join(
                    str(value)
                    for value in (answer.get("league"), answer.get("season"))
                    if value not in (None, "")
                )
                suffix = f" จาก snapshot {context_text}" if context_text else " จาก snapshot ที่มีอยู่"
                lines.append(
                    f"- **{answer.get('player_name')}**: {', '.join(details)}{suffix} "
                    f"[{answer.get('source_id')}]"
                )
            if any(metric in {"total_goals", "total_assists"} for metric in requested_metrics):
                lines.append("- ค่ารวมข้างต้นเป็นยอดใน snapshot ไม่ใช่ค่า G/90 หรือ A/90 และไม่ใช่ยอดตลอดอาชีพ")
            lines.append("")
        if named:
            lines.append("**นักเตะที่พบในคำถาม**")
            lines.extend(f"- {row}" for row in named)
            lines.append("")
        if top:
            lines.append("**ผลลัพธ์ที่เกี่ยวข้อง**")
            lines.extend(f"- {row}" for row in top)
            lines.append("")
        if not named and not top and methodology:
            lines.append("**วิธีการและขอบเขตของระบบ**")
            for record in methodology:
                lines.append(f"- **{record['title']}** [{record['source_id']}]")
                lines.extend(f"  - {fact}" for fact in record.get("facts", []))
            lines.append("")
        if ctx.get("resolved_team_name"):
            team_source = (ctx.get("debug") or {}).get("team_source_id")
            citation = f" [{team_source}]" if team_source else ""
            lines.append(f"ทีมเป้าหมายที่ใช้คำนวณคือ **{ctx['resolved_team_name']}**{citation}")
        lines.extend([
            "",
            "คะแนนทั้งหมดเป็นดัชนีช่วยคัดกรอง ไม่ใช่ความน่าจะเป็นที่จะย้ายทีมสำเร็จ "
            "และไม่รวมอาการบาดเจ็บ ค่าเหนื่อย สัญญา หรือการตัดสินใจของโค้ช",
        ])
    else:
        lines = ["### Evidence-grounded answer", ""]
        if requested_stat_answers:
            lines.append("**Direct answer**")
            for answer in requested_stat_answers:
                values = answer.get("values") or {}
                details = [
                    _requested_stat_text(metric, values.get(metric), False)
                    for metric in requested_metrics
                ]
                context_text = " · ".join(
                    str(value)
                    for value in (answer.get("league"), answer.get("season"))
                    if value not in (None, "")
                )
                suffix = f" from the {context_text} snapshot" if context_text else " from the available snapshot"
                lines.append(
                    f"- **{answer.get('player_name')}**: {', '.join(details)}{suffix} "
                    f"[{answer.get('source_id')}]"
                )
            if any(metric in {"total_goals", "total_assists"} for metric in requested_metrics):
                lines.append("- These are snapshot totals, not G/90 or A/90 rates and not career totals.")
            lines.append("")
        if named:
            lines.append("**Players found in the question**")
            lines.extend(f"- {row}" for row in named)
            lines.append("")
        if top:
            lines.append("**Relevant results**")
            lines.extend(f"- {row}" for row in top)
            lines.append("")
        if not named and not top and methodology:
            lines.append("**Method and scope**")
            for record in methodology:
                lines.append(f"- **{record['title']}** [{record['source_id']}]")
                lines.extend(f"  - {fact}" for fact in record.get("facts", []))
            lines.append("")
        if ctx.get("resolved_team_name"):
            team_source = (ctx.get("debug") or {}).get("team_source_id")
            citation = f" [{team_source}]" if team_source else ""
            lines.append(
                f"The target team used for the calculation is "
                f"**{ctx['resolved_team_name']}**.{citation}"
            )
        lines.extend([
            "",
            "All scores are decision-support indices, not probabilities. Injuries, wages, contracts and coaching decisions are not available.",
        ])
    return "\n".join(lines)
