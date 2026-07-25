"""
Feature 6 — Team Needs Analysis.

Given a team, compute:
  - Overview: key team metrics + their league percentile rank.
  - Diagnosis: tactical weak areas derived from those metrics.
  - Recommended profile: positions & attributes that would address the gaps.
  - Recommended players: top-ranked candidates from the pool (by predicted fit).
  - AI report: a markdown recruitment summary (Gemini if available, else offline).
"""
from __future__ import annotations

import logging
import statistics
from typing import Any

from api import data
from api.core.positions import normalize_position as _norm_pos
from api.ml.predict import predict_player_team
from api.schemas import (
    RecommendedPlayer,
    TeamDiagnosisItem,
    TeamNeedsReport,
    TeamOverviewStat,
)

logger = logging.getLogger("api.team_needs")

# Canonical recruitment roles → the normalized short codes for each role.
# The diagnosis logic maps team weaknesses to roles, and this dict turns
# those roles into the short codes used to filter the player pool.
ROLE_LABELS: dict[str, list[str]] = {
    "Striker": ["ST"],
    "Winger": ["LW", "RW"],
    "Attacking Mid": ["AM"],
    "Central Mid": ["CM"],
}

# Metrics surfaced in the overview. (json_key, human_label, "higher_is_better")
OVERVIEW_METRICS: list[tuple[str, str, bool]] = [
    ("average_possession", "Average Possession %", True),
    ("goals_per_match", "Goals per Match", True),
    ("goals_conceded_per_match", "Goals Conceded per Match", False),
    ("big_chances", "Big Chances Created", True),
    ("big_chances_missed", "Big Chances Missed", False),
    ("expected_goals", "Expected Goals (xG)", True),
    ("shots_on_target_per_match", "Shots on Target / Match", True),
    ("accurate_crosses_per_match", "Accurate Crosses / Match", True),
    ("accurate_long_balls_per_match", "Accurate Long Balls / Match", True),
    ("tackles_per_match", "Tackles / Match", True),
    ("interceptions_per_match", "Interceptions / Match", True),
    ("clean_sheets", "Clean Sheets", True),
    ("fotmob_rating", "FotMob Rating", True),
    ("touches_in_opposition_box", "Touches in Opposition Box", True),
]


def _fnum(v) -> float | None:
    if v is None:
        return None
    try:
        import math
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def _league_values(metric_key: str) -> list[float]:
    out: list[float] = []
    for t in data.teams():
        v = _fnum(t.get(metric_key))
        if v is not None:
            out.append(v)
    return out


def _percentile_rank(value: float, all_vals: list[float]) -> float:
    """0-100: share of teams at or below `value`."""
    if not all_vals:
        return 50.0
    below = sum(1 for v in all_vals if v <= value)
    return round(100.0 * below / len(all_vals), 1)


def _build_overview(team: dict[str, Any]) -> list[TeamOverviewStat]:
    rows: list[TeamOverviewStat] = []
    for key, label, _ in OVERVIEW_METRICS:
        value = _fnum(team.get(key))
        league = _league_values(key)
        median = round(statistics.median(league), 2) if league else None
        pct = _percentile_rank(value, league) if value is not None else None
        rows.append(TeamOverviewStat(
            key=key,
            label=label,
            value=value,
            league_median=median,
            league_percentile=pct,
        ))
    return rows


def _build_diagnosis(team: dict[str, Any], overview: list[TeamOverviewStat]) -> list[TeamDiagnosisItem]:
    """Derive tactical weak spots from low-league-percentile metrics."""
    by_key = {r.key: r for r in overview}
    findings: list[TeamDiagnosisItem] = []

    def _issue(metric_keys: list[str], issue: str, severity_fn) -> tuple[str, str] | None:
        supporting = []
        worst_pct = 100.0
        for k in metric_keys:
            r = by_key.get(k)
            if r and r.value is not None:
                supporting.append({"label": r.label, "team_value": r.value, "league_median": r.league_median})
                if r.league_percentile is not None:
                    worst_pct = min(worst_pct, r.league_percentile)
        if not supporting:
            return None
        sev = severity_fn(worst_pct)
        if sev is None:
            return None
        return sev, _truncate(supporting, 3)

    def _truncate(supporting: list[dict], n: int) -> list[dict]:
        return supporting[:n]

    def _sev_from_pct(pct: float) -> str | None:
        if pct <= 25:
            return "high"
        if pct <= 40:
            return "medium"
        return None

    # Attacking output gaps
    res = _issue(["goals_per_match", "expected_goals", "big_chances"],
                 "Low attacking output", _sev_from_pct)
    if res:
        sev, sup = res
        findings.append(TeamDiagnosisItem(
            issue="Attacking output below league median — struggling to create and convert chances.",
            severity=sev,
            supporting_stats=sup,
        ))

    # Chance conversion / finishing
    res = _issue(["big_chances_missed"], "Poor chance conversion", _sev_from_pct)
    if res:
        sev, sup = res
        findings.append(TeamDiagnosisItem(
            issue="Underwhelming chance conversion — too many big chances missed.",
            severity=sev,
            supporting_stats=sup,
        ))

    # Chance creation / width
    res = _issue(["accurate_crosses_per_match", "accurate_long_balls_per_match", "shots_on_target_per_match"],
                 "Limited chance creation", _sev_from_pct)
    if res:
        sev, sup = res
        findings.append(TeamDiagnosisItem(
            issue="Limited chance creation from wide areas and progression.",
            severity=sev,
            supporting_stats=sup,
        ))

    # Box presence
    res = _issue(["touches_in_opposition_box"], "Low box presence", _sev_from_pct)
    if res:
        sev, sup = res
        findings.append(TeamDiagnosisItem(
            issue="Low presence in the opposition box — needs attackers who get into goalscoring positions.",
            severity=sev,
            supporting_stats=sup,
        ))

    # Defensive solidity
    res = _issue(["goals_conceded_per_match", "clean_sheets"],
                 "Defensive fragility", lambda p: None)  # handled below
    # Defensive: lower conceded is better, so invert percentile logic manually
    gc = by_key.get("goals_conceded_per_match")
    cs = by_key.get("clean_sheets")
    if gc and gc.value is not None:
        # percentile of conceded among league — higher conceded = higher pct = worse
        league_gc = _league_values("goals_conceded_per_match")
        if league_gc:
            gc_pct = _percentile_rank(gc.value, league_gc)
            cs_supp = []
            if cs and cs.value is not None:
                cs_supp.append({"label": cs.label, "team_value": cs.value, "league_median": cs.league_median})
            sev = "high" if gc_pct >= 75 else "medium" if gc_pct >= 60 else None
            if sev:
                findings.append(TeamDiagnosisItem(
                    issue="Defensive fragility — conceding more goals than the league median.",
                    severity=sev,
                    supporting_stats=[{"label": gc.label, "team_value": gc.value, "league_median": gc.league_median}] + cs_supp,
                ))

    # Sort: high first, then medium
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: order.get(f.severity, 3))
    return findings


def _build_recommended_profile(
    team: dict[str, Any],
    diagnosis: list[TeamDiagnosisItem],
    overview: list[TeamOverviewStat],
) -> dict[str, Any]:
    """Translate diagnosis into a concrete target player profile.

    `positions` are the pool labels we will actually match against
    (e.g. "Striker", "Left Winger"); `roles` are the higher-level codes
    (ST/W/AM) shown in the UI.
    """
    roles: list[str] = []
    attributes: list[str] = []

    issues = {d.issue for d in diagnosis}

    if any("Attacking output" in i or "chances" in i.lower() for i in issues):
        roles += ["ST"]
        attributes += ["Finishing", "Goal Threat", "Shot Volume"]
    if any("conversion" in i.lower() for i in issues):
        roles += ["ST"]
        attributes += ["Finishing", "Shot Accuracy", "Composure"]
    if any("creation" in i.lower() for i in issues):
        roles += ["AM", "W"]
        attributes += ["Chance Creation", "Passing", "Crossing", "Ball Progression"]
    if any("box presence" in i.lower() for i in issues):
        roles += ["ST"]
        attributes += ["Box Presence", "Positioning", "Aerial Threat"]

    # Possession profile: if low possession, recommend a controlling AM
    poss = next((r for r in overview if r.key == "average_possession"), None)
    if poss and poss.value is not None and poss.league_percentile is not None:
        if poss.league_percentile <= 40:
            roles += ["AM"]
            attributes += ["Passing", "Ball Retention", "Chance Creation"]

    # Deduplicate preserving order
    seen: set[str] = set()
    roles = [r for r in roles if not (r in seen or seen.add(r))]
    seen = set()
    attributes = [a for a in attributes if not (a in seen or seen.add(a))]

    # Map roles → pool position labels (the strings we filter on)
    role_to_labels: dict[str, list[str]] = {
        "ST": ROLE_LABELS["Striker"],
        "W": ROLE_LABELS["Winger"],
        "AM": ROLE_LABELS["Attacking Mid"],
        "CM": ROLE_LABELS["Central Mid"],
    }
    positions: list[str] = []
    for r in roles:
        for lbl in role_to_labels.get(r, []):
            if lbl not in positions:
                positions.append(lbl)

    # Always include the in-scope positions as a baseline if nothing triggered
    if not roles:
        roles = ["ST", "AM", "W"]
    if not positions:
        positions = (
            ROLE_LABELS["Striker"] + ROLE_LABELS["Attacking Mid"] + ROLE_LABELS["Winger"]
        )
    if not attributes:
        attributes = ["Finishing", "Chance Creation", "Dribbling"]

    return {
        "positions": positions,
        "roles": roles,
        "priority_roles": roles[:3],
        "desired_attributes": attributes,
    }


def _build_recommended_players(
    team: dict[str, Any],
    profile: dict[str, Any],
    top_k: int = 8,
) -> list[RecommendedPlayer]:
    """Score the pool by predicted fit, filtered by the recommended profile."""
    desired = list(profile.get("positions", []))  # short codes, e.g. ["ST","LW"]
    team_name = team.get("name")
    scored: list[tuple[dict, dict, str]] = []
    for p in data.players():
        # Exclude players already on the target team — they can't be transfer targets.
        if team_name and (p.get("new_team") or "") == team_name:
            continue
        pos_code = _norm_pos(p.get("position"))
        if desired and pos_code not in desired:
            continue
        try:
            pred = predict_player_team(p, team)
        except Exception as e:  # pragma: no cover
            logger.debug("predict failed for %s: %s", p.get("id"), e)
            continue
        score = pred.get("overall_score", 0)
        reason = (
            f"Predicted Overall {score:.0f}/100, GC/90 {pred.get('goal_contributions_per90', 0):.2f}, "
            f"minutes {pred.get('minutes_ratio', 0)*100:.0f}%."
        )
        scored.append((p, pred, reason))

    scored.sort(key=lambda x: x[1].get("overall_score", 0), reverse=True)

    out: list[RecommendedPlayer] = []
    for i, (p, pred, reason) in enumerate(scored[:top_k], 1):
        out.append(RecommendedPlayer(
            rank=i,
            id=p["id"],
            name=p.get("name", "?"),
            position=p.get("position"),
            overall_fit=round(pred.get("overall_score", 0), 1),
            reason=reason,
        ))
    return out


def _build_ai_report(
    team: dict[str, Any],
    overview: list[TeamOverviewStat],
    diagnosis: list[TeamDiagnosisItem],
    profile: dict[str, Any],
    recommended: list[RecommendedPlayer],
) -> str:
    """Offline deterministic recruitment summary (markdown), written in Thai."""
    team_name = team.get("name", "ทีมนี้")

    # Strengths: top-3 highest-percentile metrics
    strengths = sorted(
        [r for r in overview if r.league_percentile is not None and r.value is not None],
        key=lambda r: r.league_percentile or 0,
        reverse=True,
    )[:3]

    lines = [
        f"### {team_name} — วิเคราะห์ความต้องการนักเตะ",
        "",
        f"**จุดแข็งของทีม (ค่าที่อยู่เปอร์เซ็นต์ไทล์สูงสุดของลีก):**",
    ]
    if strengths:
        for r in strengths:
            lines.append(
                f"- **{r.label}**: {r.value} (อยู่ที่เปอร์เซ็นต์ไทล์ที่ {r.league_percentile:.0f} ของลีก, "
                f"ค่ามัธยฐาน {r.league_median})."
            )
    else:
        lines.append("- (ข้อมูลไม่เพียงพอที่จะจัดอันดับจุดแข็ง)")

    if diagnosis:
        lines += ["", f"**ช่องว่างที่ต้องเร่งแก้ไข (พบ {len(diagnosis)} ประเด็น):**"]
        for d in diagnosis:
            sev_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(d.severity, "⚪")
            sev_th = {"high": "สูง", "medium": "ปานกลาง", "low": "ต่ำ"}.get(d.severity, d.severity)
            lines.append(f"- {sev_icon} **[ความสำคัญ{sev_th}]** {d.issue}")

    pos_str = ", ".join(profile.get("priority_roles", []) or profile.get("roles", []))
    attr_str = ", ".join(profile.get("desired_attributes", []))
    lines += [
        "",
        f"**โปรไฟล์นักเตะที่ควรเสริม:**",
        f"- ตำแหน่งเป้าหมาย: **{pos_str}**",
        f"- คุณสมบัติที่ต้องการ: **{attr_str}**",
    ]

    if recommended:
        lines += ["", f"**ผู้เล่นที่น่าสนใจจากฐานข้อมูล:**"]
        for r in recommended[:5]:
            lines.append(f"{r.rank}. **{r.name}** ({r.position}) — {r.reason}")

    lines += ["", "*(โหมดออฟไลน์ — เชื่อมต่อ Gemini API key เพื่อรับรายงานที่เขียนโดย AI โดยเฉพาะ)*"]
    return "\n".join(lines)


def analyze_team_needs(team_id: str, top_k: int = 8) -> TeamNeedsReport:
    team = data.get_team(team_id)
    if not team:
        raise ValueError(f"Team '{team_id}' not found")

    overview = _build_overview(team)
    diagnosis = _build_diagnosis(team, overview)
    profile = _build_recommended_profile(team, diagnosis, overview)
    recommended = _build_recommended_players(team, profile, top_k=top_k)
    ai_report = _build_ai_report(team, overview, diagnosis, profile, recommended)

    return TeamNeedsReport(
        team_id=team_id,
        team_name=team.get("name", "?"),
        overview=overview,
        diagnosis=diagnosis,
        recommended_profile=profile,
        recommended_players=recommended,
        ai_report=ai_report,
    )
