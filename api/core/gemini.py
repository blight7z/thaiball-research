"""
Google Gemini client wrapper.

Provides:
  - explain_prediction(): single-shot structured markdown explanation.
  - stream_chat(): async generator yielding text deltas for the chat assistant.

When no API key is configured (or the SDK is unavailable), both functions fall
back to deterministic, fully-local content so the UI is always usable.
"""
from __future__ import annotations

import logging
from typing import Any, AsyncIterator

from api.core.config import get_settings

logger = logging.getLogger("api.gemini")

# How many recent messages the chat prompt includes. The /chat request window
# (api.schemas.CHAT_HISTORY_WINDOW) must be at least this large.
CHAT_PROMPT_HISTORY_MESSAGES = 8

SYSTEM_PROMPT = (
    "You are ThaiBall, a senior football recruitment analyst for the Thai League. "
    "You explain evidence from a role-aware compatibility index and a learned "
    "player-similarity model for attacking players (ST, SS, LW, RW, AMF). "
    "Be concrete, cite only the numbers provided, and never describe a scouting "
    "index as a probability of transfer success or financial return. Do not "
    "invent statistics that were not given. "
    "IMPORTANT — LANGUAGE: For conversational replies, respond in the SAME "
    "language the user wrote in (Thai in -> Thai out, English in -> English "
    "out). For standalone reports/summaries with no user message (explanation "
    "panels, scouting reports, tactical profiles), WRITE IN THAI by default "
    "unless the request explicitly specifies English, "
    "using natural, professional Thai football-scouting vocabulary. Keep "
    "player names, team names, position codes (ST/LW/etc.), and metric labels "
    "in their original form."
)

CHAT_SYSTEM_PROMPT = (
    "You are ThaiBall Scout Chat, an evidence-grounded football recruitment assistant "
    "for attacking roles (ST, CF, SS, AMF, LW and RW). Python retrieval and "
    "scoring code supplies the evidence; your task is to explain that evidence "
    "clearly, not to invent or recalculate statistics. Cite source IDs such as "
    "[S1] in every paragraph containing factual claims. Compatibility, role "
    "quality and similarity values are decision-support indices, never success "
    "probabilities or financial ROI predictions. If the evidence is insufficient, "
    "say so explicitly. Reply in the same language as the user's latest message. "
    "Keep player names, team names, position codes and metric names unchanged."
)

# Instruction appended to every non-chat prompt so Gemini writes Thai by default.
THAI_OUTPUT_INSTRUCTION = (
    "\n\nWrite the entire response in natural, professional Thai (ภาษาไทย). "
    "Keep player names, team names, position codes (ST, SS, LW, RW, AMF), and "
    "metric/stat labels in their original English form, but all prose, "
    "analysis, and section headings must be in Thai. Keep the required ## / ### "
    "markdown heading markers; translate only the wording, not the structure."
)

# The 9 canonical sections of a full scouting report, in display order.
REPORT_SECTIONS = [
    "Executive Summary",
    "Playing Style",
    "Strengths",
    "Review Areas",
    "Tactical Fit",
    "Evidence Reliability",
    "Risks",
    "Development Potential",
    "Recommendation",
]


def _client_with_status() -> tuple[Any | None, str | None]:
    """Return the Gemini client and a non-sensitive unavailability reason."""
    s = get_settings()
    if not s.gemini_enabled:
        return None, "api_key_not_configured"
    try:
        from google import genai  # type: ignore
    except Exception as e:  # pragma: no cover
        logger.warning("google-genai not available: %s", e)
        return None, "sdk_unavailable"
    try:
        return genai.Client(api_key=s.google_api_key), None
    except Exception as e:  # pragma: no cover
        logger.warning("Gemini client init failed: %s", e)
        return None, "client_initialization_failed"


def _client() -> Any | None:
    """Backwards-compatible client helper for non-streaming report functions."""
    return _client_with_status()[0]


def _provider_failure_code(error: Exception) -> str:
    """Map provider exceptions to safe UI codes without exposing secrets."""
    message = str(error).casefold()
    if "429" in message or "quota" in message or "rate limit" in message:
        return "quota_or_rate_limited"
    if "401" in message or "api key not valid" in message or "invalid api key" in message:
        return "invalid_api_key"
    if "403" in message or "permission" in message or "forbidden" in message:
        return "permission_denied"
    if "404" in message or "model not found" in message:
        return "model_unavailable"
    return "provider_request_failed"


def _local_explanation(context: dict[str, Any]) -> str:
    """Deterministic fallback used when Gemini is unavailable."""
    player = context.get("player", {})
    team = context.get("team", {})
    pred = context.get("prediction", {})
    score = pred.get("overall_score", 0)
    gc = pred.get("goal_contributions_per90", 0)
    fit = pred.get("tactical_fit", 0)
    contributions = pred.get("feature_contributions", [])[:5]

    band = pred.get("score_band", "medium")
    band_label = {"high": "a strong", "medium": "a moderate", "low": "a risky"}.get(band, "a moderate")

    lines = [
        f"### Why did the model give this score?",
        "",
        f"The model predicts **{band_label} fit** for **{player.get('name','this player')}** "
        f"({player.get('position','?')}) at **{team.get('name','the target team')}**, with an "
        f"**Overall Adaptation Score of {score}/100**.",
        "",
        "**Strengths.** " + (
            f"Predicted goal contributions of {gc:.2f} per 90 and a playing-time projection of "
            f"{pred.get('minutes_ratio',0)*100:.0f}% of available minutes suggest reliable attacking output."
            if gc >= 0.3 else
            f"Modest predicted goal involvement ({gc:.2f}/90) but a tactical-fit score of {fit:.0f}/100 "
            f"indicates stylistic alignment with the team's playing model."
        ),
        "",
        "**Weaknesses / Risks.** " + (
            "Smaller datasets and league-step transitions add uncertainty; injuries, dressing-room fit "
            "and coaching decisions are not captured by the model."
        ),
    ]
    if contributions:
        lines += ["", "**Key drivers of the score:**"]
        for c in contributions:
            direction = "boosts" if c.get("value", 0) >= 0 else "reduces"
            lines.append(f"- **{c['label']}** {direction} the score "
                         f"({abs(c.get('value',0)):.3f}).")

    lines += [
        "",
        f"**Style compatibility.** Tactical-fit cosine similarity is **{fit:.0f}/100** — "
        + ("the player's profile aligns well with the team's attacking style." if fit >= 60
           else "there is some divergence in playing style that may require adaptation."),
    ]
    return "\n".join(lines)


def _local_chat_reply(messages: list[dict[str, str]], context: dict[str, Any]) -> str:
    """Deterministic fallback chat reply.

    When the retrieval layer has populated `context["retrieval"]`, the reply
    is grounded in real DB figures instead of a generic stub.
    """
    retrieval = context.get("retrieval")
    if retrieval:
        from api.ml.retrieval import offline_chat_reply
        return offline_chat_reply(messages, retrieval)

    last = (messages[-1]["content"] if messages else "").lower()
    team = context.get("team", {})
    team_name = team.get("name", "the selected team") if team else "your selected team"
    if "striker" in last or "forward" in last or "centre-forward" in last:
        return (f"จากข้อมูลในระบบ ตัวเลือกแนวรุกสำหรับ {team_name} แสดงอยู่ในตารางคำแนะนำ "
                f"กรองตำแหน่ง CF/ST เพื่อดูกองหน้าที่เกี่ยวข้อง คำตอบนี้ใช้หลักฐานในฐานข้อมูล "
                f"และไม่ได้ประเมินปัจจัยที่ไม่มีข้อมูล")
    if "winger" in last:
        return (f"สำหรับปีกของ {team_name} ให้ดูตารางคำแนะนำและกรองตำแหน่ง LW/RW "
                f"คำตอบนี้สรุปจากข้อมูลที่ระบบค้นคืนได้")
    return ("ขณะนี้ระบบตอบจากหลักฐานและสูตรในฐานข้อมูลโดยตรง จึงจะแสดงเฉพาะข้อเท็จจริงที่ค้นคืนได้ "
            "หากข้อมูลไม่เพียงพอควรตรวจสอบวิดีโอและข้อมูลสัญญาเพิ่มเติม")


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def explain_prediction(context: dict[str, Any], *, llm_allowed: bool = True) -> str:
    """Return a markdown explanation. Uses Gemini when available and allowed."""
    client = _client() if llm_allowed else None
    if client is None:
        return _local_explanation(context)

    s = get_settings()
    prompt = _build_explanation_prompt(context)
    try:
        resp = client.models.generate_content(
            model=s.gemini_model,
            contents=prompt,
            config={"system_instruction": SYSTEM_PROMPT, "temperature": 0.4},
        )
        text = getattr(getattr(resp, "text", None), "strip", lambda: "")() if resp else ""
        if not text:
            text = resp.candidates[0].content.parts[0].text  # type: ignore[union-attr]
        return text.strip() or _local_explanation(context)
    except Exception as e:  # pragma: no cover
        logger.warning("Gemini explain failed (%s); using local fallback.", e)
        return _local_explanation(context)


async def stream_chat(
    messages: list[dict[str, str]],
    context: dict[str, Any],
    *,
    blocked_reason: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Yield typed stream events and identify the generator used.

    Gemini output is buffered before emission. This prevents a partial Gemini
    answer from being followed by a second deterministic answer if the
    provider fails midway through a stream.

    ``blocked_reason`` lets the HTTP layer skip Gemini (for example when the
    daily cap is used up); it is reported as the fallback reason.
    """
    if blocked_reason is not None:
        client, unavailable_reason = None, blocked_reason
    else:
        client, unavailable_reason = _client_with_status()
    if client is None:
        yield {
            "generation_mode": "local_evidence_fallback",
            "generation_model": None,
            "fallback_reason": unavailable_reason,
        }
        yield {"delta": _local_chat_reply(messages, context)}
        return

    s = get_settings()
    prompt = _build_chat_prompt(messages, context)
    try:
        buffered_chunks: list[str] = []
        stream = client.models.generate_content_stream(
            model=s.gemini_model,
            contents=prompt,
            config={"system_instruction": CHAT_SYSTEM_PROMPT, "temperature": 0.25},
        )
        for chunk in stream:
            text = getattr(chunk, "text", None)
            if text:
                buffered_chunks.append(str(text))
        if not buffered_chunks:
            yield {
                "generation_mode": "local_evidence_fallback",
                "generation_model": None,
                "fallback_reason": "empty_provider_response",
            }
            yield {"delta": _local_chat_reply(messages, context)}
            return
        yield {
            "generation_mode": "gemini",
            "generation_model": s.gemini_model,
            "fallback_reason": None,
        }
        for text in buffered_chunks:
            yield {"delta": text}
    except Exception as e:  # pragma: no cover
        logger.warning("Gemini chat stream failed (%s); using local fallback.", e)
        yield {
            "generation_mode": "local_evidence_fallback",
            "generation_model": None,
            "fallback_reason": _provider_failure_code(e),
        }
        yield {"delta": _local_chat_reply(messages, context)}


# --------------------------------------------------------------------------- #
# Prompt builders
# --------------------------------------------------------------------------- #
def local_team_summary(team: dict[str, Any], language: str = "th") -> str:
    """Deterministic tactical summary used when Gemini is unavailable."""
    poss = team.get("average_possession") or 0
    gpm = team.get("goals_per_match") or 0
    gcpm = team.get("goals_conceded_per_match") or 0
    rating = team.get("fotmob_rating") or 0
    bc = team.get("big_chances") or 0
    sot = team.get("shots_on_target_per_match") or 0
    box = team.get("touches_in_opposition_box") or 0

    if language == "en":
        style_en = (
            "a possession-led attacking approach" if poss >= 58 else
            "a balanced mix of possession and direct attacking play" if poss >= 50 else
            "a transition-led, direct approach"
        )
        defence_en = (
            "an excellent defensive record" if gcpm <= 1.0 else
            "a relatively strong defensive record" if gcpm <= 1.4 else
            "defensive numbers that require further review"
        )
        danger_level = "high" if box >= 700 else "moderate"
        return (
            f"### {team.get('name', 'This team')} — Tactical Profile\n\n"
            f"{team.get('name', 'This team')} use **{style_en}**, averaging {poss:.0f}% possession "
            f"and **{gpm:.2f} goals per match**, with {defence_en} at {gcpm:.2f} goals conceded per match. "
            f"They created **{bc:.0f} big chances**, produced {sot:.1f} shots on target per match and "
            f"recorded {box:.0f} touches in the opposition box across the season, indicating a {danger_level} "
            f"level of penalty-area presence. Their FotMob rating is **{rating:.2f}**.\n\n"
            "*Summary based on the displayed team-stat snapshot; it is not a match-outcome prediction.*"
        )

    style = (
        "เน้นครองบอลและควบคุมเกมรุก" if poss >= 58 else
        "สมดุลระหว่างการครองบอลกับการเล่นเกมรุกโดยตรง" if poss >= 50 else
        "เน้นเกมเปลี่ยนผ่านและการเล่นโดยตรง"
    )
    defence = "เกมรับอยู่ในระดับโดดเด่น" if gcpm <= 1.0 else "เกมรับค่อนข้างแข็งแกร่ง" if gcpm <= 1.4 else "เกมรับยังมีจุดให้ตรวจสอบ"

    return (
        f"### {team.get('name','ทีมนี้')} — โปรไฟล์แท็กติก\n\n"
        f"{team.get('name','ทีมนี้')} มีรูปแบบการเล่นแบบ **{style}** โดยครองบอลเฉลี่ย {poss:.0f}% "
        f"ทำได้ **{gpm:.2f} ประตูต่อเกม** และ{defence}จากการเสีย {gcpm:.2f} ประตูต่อเกม "
        f"ทีมสร้าง **{bc:.0f} โอกาสสำคัญ** และยิงตรงกรอบ {sot:.1f} ครั้งต่อเกม พร้อมสัมผัสบอล "
        f"ในกรอบเขตโทษคู่แข่ง {box:.0f} ครั้งตลอดฤดูกาล ซึ่งสะท้อนการเข้าพื้นที่อันตรายในระดับ"
        f"{'สูง' if box >= 700 else 'ปานกลาง'} ค่า FotMob rating อยู่ที่ **{rating:.2f}**\n\n"
        f"*สรุปจากสถิติทีมใน snapshot ที่แสดง ไม่ใช่การทำนายผลการแข่งขัน*"
    )


def explain_team_tactics(team: dict[str, Any]) -> str:
    """Markdown tactical summary for the Team Detail page."""
    client = _client()
    if client is None:
        return local_team_summary(team)
    s = get_settings()
    prompt = (
        f"Write a concise (<=120 words) markdown tactical profile of this Thai League team "
        f"for a recruitment analyst. Cover playing style, attacking approach, defensive "
        f"behaviour, and what *type of attacker* (ST/SS/LW/RW/AMF) would suit them.\n\n"
        f"TEAM: {team.get('name')}\n"
        f"Possession: {team.get('average_possession')}% | Goals/match: {team.get('goals_per_match')} | "
        f"Conceded/match: {team.get('goals_conceded_per_match')} | Big chances: {team.get('big_chances')} | "
        f"Shots on target/match: {team.get('shots_on_target_per_match')} | "
        f"Touches in opp box: {team.get('touches_in_opposition_box')} | FotMob rating: {team.get('fotmob_rating')}"
        + THAI_OUTPUT_INSTRUCTION
    )
    try:
        resp = client.models.generate_content(
            model=s.gemini_model,
            contents=prompt,
            config={"system_instruction": SYSTEM_PROMPT, "temperature": 0.4},
        )
        text = getattr(resp, "text", None)
        if text:
            return text.strip()
        return local_team_summary(team)
    except Exception as e:  # pragma: no cover
        logger.warning("Gemini team summary failed (%s); local fallback.", e)
        return local_team_summary(team)


# --------------------------------------------------------------------------- #
# Feature 4 — Full AI Scouting Report (9 sections)
# --------------------------------------------------------------------------- #
def _f(v) -> float | None:
    if v is None:
        return None
    try:
        import math
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def _legacy_local_scouting_report(context: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 9-section scouting report used when Gemini is offline.

    Returns {"sections": [{"title","content"}], "markdown": str, "is_mock": True}.
    """
    player = context.get("player", {})
    team = context.get("team")
    pred = context.get("prediction") or {}
    percentiles = context.get("percentiles") or {}
    similar = context.get("similar_players") or []

    name = player.get("name", "this player")
    pos = player.get("position", "—")
    age = player.get("age", "—")
    nat = player.get("nationality", "—")
    foot = player.get("preferred_foot", "—")
    club = player.get("old_club", "—")
    league = player.get("old_league", "—")

    score = pred.get("overall_score", 0)
    band = pred.get("score_band", "medium")
    gc = pred.get("goal_contributions_per90", 0)
    mr = pred.get("minutes_ratio", 0)
    sr = pred.get("starts_ratio", 0)
    fit = pred.get("tactical_fit", 0)
    p_axes = pred.get("style_axes", {}).get("player", {})
    contributions = pred.get("feature_contributions", [])

    team_name = team.get("name", "the target team") if team else "the target team"
    has_team = team is not None

    def _pct(metric: str) -> float | None:
        return percentiles.get(metric)

    # Identify top/bottom percentile metrics
    sorted_pcts = sorted(
        ((k, v) for k, v in percentiles.items() if v is not None),
        key=lambda x: x[1],
        reverse=True,
    )
    top_metrics = sorted_pcts[:3]
    bottom_metrics = sorted_pcts[-3:] if len(sorted_pcts) >= 3 else []

    band_label = {"high": "a strong", "medium": "a moderate", "low": "a risky"}.get(band, "a moderate")

    sections: list[dict[str, str]] = []

    # 1. Executive Summary
    summary = (
        f"**{name}** ({pos}, {age} yrs, {nat}) is a {foot}-footed attacker currently at "
        f"{club} ({league}). "
    )
    if has_team:
        summary += (
            f"The model projects {band_label} adaptation to **{team_name}**, with an "
            f"**Overall Adaptation Score of {score:.0f}/100** ({band}). "
            f"Predicted goal contributions of {gc:.2f}/90 over {mr*100:.0f}% of available minutes."
        )
    else:
        summary += (
            f"Based on league-wide percentiles, {name} profiles as a "
            f"{'high-impact' if top_metrics and top_metrics[0][1] >= 80 else 'solid'} attacker."
        )
    sections.append({"title": "Executive Summary", "content": summary})

    # 2. Playing Style
    style_lines = [f"{name}'s style is characterised by the following axes (0-100):"]
    for axis in ["Passing", "Chance Creation", "Dribbling", "Box Presence", "Defensive Contribution", "Finishing"]:
        v = p_axes.get(axis)
        if v is not None:
            style_lines.append(f"- **{axis}**: {v:.0f}")
    dominant = max(p_axes.items(), key=lambda x: x[1])[0] if p_axes else None
    if dominant:
        if "Pass" in dominant or "Creat" in dominant:
            profile_desc = "creative, build-up-oriented"
        elif "Finish" in dominant or "Box" in dominant:
            profile_desc = "direct, goal-threatening"
        elif "Dribbl" in dominant:
            profile_desc = "ball-carrying"
        else:
            profile_desc = "balanced"
        style_lines.append(
            f"\nThe dominant trait is **{dominant}**, suggesting a {profile_desc} profile."
        )
    sections.append({"title": "Playing Style", "content": "\n".join(style_lines)})

    # 3. Strengths
    strength_lines = []
    if top_metrics:
        for metric, pct in top_metrics:
            strength_lines.append(f"- **{metric.replace('_', ' ').title()}**: top {100-pct:.0f}% of the league ({pct:.0f}th percentile).")
    for c in contributions[:3]:
        if c.get("value", 0) > 0:
            strength_lines.append(f"- **{c['label']}** is a key driver boosting the predicted output.")
    if not strength_lines:
        strength_lines.append(f"- Consistent minutes ({mr*100:.0f}% availability projected) indicating reliability.")
    sections.append({"title": "Strengths", "content": "\n".join(strength_lines)})

    # 4. Weaknesses
    weak_lines = []
    if bottom_metrics:
        for metric, pct in bottom_metrics:
            weak_lines.append(f"- **{metric.replace('_', ' ').title()}**: only {pct:.0f}th percentile — a relative weakness.")
    for c in contributions[:5]:
        if c.get("value", 0) < 0:
            weak_lines.append(f"- **{c['label']}** drags down the predicted output.")
    if not weak_lines:
        weak_lines.append("- No standout statistical weaknesses detected in the available data.")
    sections.append({"title": "Weaknesses", "content": "\n".join(weak_lines)})

    # 5. Tactical Fit
    if has_team:
        fit_lines = [
            f"Tactical-fit cosine similarity between {name}'s style and {team_name}'s playing model "
            f"is **{fit:.0f}/100**.",
        ]
        if fit >= 70:
            fit_lines.append(f"The profile aligns strongly with how {team_name} attack.")
        elif fit >= 50:
            fit_lines.append(f"There is moderate stylistic alignment with {team_name}.")
        else:
            fit_lines.append(f"There is notable stylistic divergence that may require an adjustment period.")
        sections.append({"title": "Tactical Fit", "content": "\n".join(fit_lines)})
    else:
        sections.append({
            "title": "Tactical Fit",
            "content": "Select a target team to compute tactical-fit similarity against the club's playing model.",
        })

    # 6. Predicted Adaptation
    if has_team:
        adapt_lines = [
            f"Three trained regression models project the following for {name} at {team_name}:",
            f"- **Minutes Ratio**: {mr*100:.0f}% of available minutes",
            f"- **Starts Ratio**: {sr*100:.0f}% of matches started",
            f"- **Goal Contributions / 90**: {gc:.2f}",
            f"- **Overall Adaptation Score**: {score:.0f}/100 ({band} fit)",
        ]
        sections.append({"title": "Predicted Adaptation", "content": "\n".join(adapt_lines)})
    else:
        sections.append({
            "title": "Predicted Adaptation",
            "content": "Select a target team to generate ML-based adaptation predictions (minutes, starts, goal contributions).",
        })

    # 7. Risks
    risk_lines = [
        "- **League transition**: stepping up or across leagues adds variance not captured by the model.",
        "- **Sample size**: per-90 metrics can be noisy over limited minutes.",
        "- **Off-model factors**: injuries, dressing-room fit, coaching decisions and motivation are not encoded.",
    ]
    if has_team and fit < 50:
        risk_lines.append(f"- **Stylistic mismatch**: low tactical fit ({fit:.0f}/100) with {team_name}.")
    if has_team and band == "low":
        risk_lines.append(f"- **Low confidence band**: the model rates this a risky adaptation.")
    sections.append({"title": "Risks", "content": "\n".join(risk_lines)})

    # 8. Development Potential
    age_num = age if isinstance(age, (int, float)) else None
    if age_num is not None:
        if age_num < 23:
            phase = "early-development"
        elif age_num < 29:
            phase = "prime"
        else:
            phase = "experienced"
    else:
        phase = "unknown"
    dev_lines = [
        f"At {age} years old, {name} is in the {phase} phase of their career.",
    ]
    if bottom_metrics:
        dev_lines.append("Targeted improvement areas based on percentile gaps:")
        for metric, _ in bottom_metrics[:2]:
            dev_lines.append(f"- **{metric.replace('_', ' ').title()}**")
    sections.append({"title": "Development Potential", "content": "\n".join(dev_lines)})

    # 9. Recommendation
    if not has_team:
        strong = top_metrics and top_metrics[0][1] >= 75
        rec = (
            f"{name} is a statistically {'strong' if strong else 'solid'} profile. "
            f"Select a target team to receive a quantified transfer recommendation."
        )
    elif band == "high":
        rec = (
            f"**Recommend pursuing.** The model rates {name} as a high-fit acquisition for {team_name} "
            f"(score {score:.0f}/100). The projected output and tactical alignment support the transfer."
        )
    elif band == "medium":
        rec = (
            f"**Conditional pursuit.** {name} offers moderate projected value for {team_name} "
            f"(score {score:.0f}/100). Recommended as a squad option rather than a marquee signing; "
            f"validate with video and medical due diligence."
        )
    else:
        rec = (
            f"**Proceed with caution.** The model rates {name} as a low-fit, higher-risk option for "
            f"{team_name} (score {score:.0f}/100). Consider alternatives unless there are mitigating scouting insights."
        )
    sections.append({"title": "Recommendation", "content": rec})

    # Compose markdown
    md_lines = [f"# Scouting Report — {name}"]
    for s in sections:
        md_lines += ["", f"## {s['title']}", "", s["content"]]
    md_lines += ["", "*รายงานสำรองจากหลักฐานและสูตรในระบบ เมื่อบริการสร้างภาษาภายนอกไม่พร้อมใช้งาน*"]
    markdown = "\n".join(md_lines)

    return {"sections": sections, "markdown": markdown, "is_mock": True}


def _local_scouting_report(context: dict[str, Any]) -> dict[str, Any]:
    """Build an evidence-grounded report without requiring an LLM.

    This is a useful deterministic fallback, not a fabricated AI prediction.
    It uses the same compatibility payload shown in the dashboard.
    """
    if context.get("language") == "en":
        return _local_scouting_report_en(context)

    player = context.get("player") or {}
    team = context.get("team")
    compatibility = context.get("compatibility") or {}
    percentiles = context.get("percentiles") or {}

    name = str(player.get("name") or "ผู้เล่น")
    position = str(player.get("position_code") or player.get("position") or "—")
    age = player.get("age")
    team_name = str(team.get("name") or "ทีมเป้าหมาย") if team else ""
    score = _f(compatibility.get("compatibility_score"))
    verdict = str(compatibility.get("verdict") or "")
    components = compatibility.get("components") or {}
    axes = compatibility.get("player_style_vector") or {}
    alignments = compatibility.get("dim_alignment") or []
    strengths = list(compatibility.get("strengths") or [])
    weaknesses = list(compatibility.get("weaknesses") or [])

    numeric_axes = sorted(
        ((str(key), float(value)) for key, value in axes.items() if _f(value) is not None),
        key=lambda item: item[1],
        reverse=True,
    )
    if not numeric_axes:
        numeric_axes = sorted(
            ((str(key), float(value)) for key, value in percentiles.items() if _f(value) is not None),
            key=lambda item: item[1],
            reverse=True,
        )

    strongest_axes = numeric_axes[:3]
    lowest_axes = numeric_axes[-3:] if len(numeric_axes) >= 3 else []
    best_alignment = sorted(
        (row for row in alignments if row.get("match") == "strong"),
        key=lambda row: float(row.get("importance") or 0),
        reverse=True,
    )[:3]
    biggest_gaps = sorted(
        (row for row in alignments if float(row.get("gap") or 0) < 0),
        key=lambda row: float(row.get("gap") or 0),
    )[:3]

    def bullets(items: list[str], fallback: str) -> str:
        return "\n".join(f"- {item}" for item in items) if items else fallback

    profile_bits = [position]
    if age is not None:
        profile_bits.append(f"อายุ {age} ปี")
    if player.get("new_team") or player.get("old_club"):
        profile_bits.append(str(player.get("new_team") or player.get("old_club")))

    if team and score is not None:
        summary = (
            f"**{name}** ({', '.join(profile_bits)}) มี Tactical Alignment กับ **{team_name}** "
            f"ที่ **{score:.1f}/100 ({verdict})** ค่านี้เป็นดัชนีช่วยคัดกรองจากสถิติและ "
            "team-role requirements ไม่ใช่ความน่าจะเป็นที่จะย้ายทีมแล้วประสบความสำเร็จ"
        )
    else:
        summary = (
            f"**{name}** ({', '.join(profile_bits)}) ถูกสรุปจากสถิติฤดูกาลล่าสุดที่มีอยู่ "
            "โปรดเลือกทีมเป้าหมายเพื่อเพิ่มการวิเคราะห์ความเข้ากันทางแท็กติก"
        )

    style_items = [f"**{axis}** {value:.0f} percentile" for axis, value in strongest_axes]
    style_text = bullets(style_items, "- ข้อมูลไม่เพียงพอสำหรับสรุปแกนสไตล์การเล่น")

    strength_items = strengths or [axis for axis, _ in strongest_axes]
    strength_text = bullets(
        [f"**{item}** เป็นจุดเด่นเมื่อเทียบกับผู้เล่นในกลุ่มบทบาทเดียวกัน" for item in strength_items[:3]],
        "- ยังไม่มีแกนที่เด่นชัดจากข้อมูลที่มี",
    )

    review_items = weaknesses or [axis for axis, _ in lowest_axes]
    review_text = bullets(
        [f"**{item}** ควรตรวจสอบเพิ่มเติมด้วยวิดีโอและบริบทการแข่งขัน" for item in review_items[:3]],
        "- ไม่พบช่องว่างเด่นชัด แต่ยังต้องตรวจด้วยวิดีโอ",
    )

    if team and score is not None:
        tactical = [
            f"Tactical Alignment **{score:.1f}/100** ซึ่งเท่ากับ Tactical Requirement Fit; "
            f"Role Quality **{_f(components.get('quality_score')) or 0:.1f}/100** "
            "เป็นข้อมูลประกอบและไม่รวมในคะแนนหลัก",
        ]
        tactical.extend(
            f"**{row.get('dimension')}**: ผู้เล่น {float(row.get('player_projected') or 0):.0f}, "
            f"ทีมต้องการ {float(row.get('team_requirement') or 0):.0f}"
            for row in best_alignment
        )
        tactical_text = bullets(tactical, "- ไม่มีข้อมูลความเข้ากัน")
    else:
        tactical_text = "เลือกทีมเป้าหมายเพื่อคำนวณ Tactical Alignment จากบทบาทและความต้องการของทีม"

    reliability = _f(components.get("readiness_score"))
    confidence = _f(components.get("data_confidence"))
    reliability_text = (
        f"Sample reliability **{reliability:.1f}/100** และ Data confidence **{confidence:.1f}%** "
        "ถูกรายงานแยกจากคะแนนหลัก โดย reliability สะท้อนขนาดตัวอย่างนาทีและอายุ "
        "ไม่ใช่ข้อมูลอาการบาดเจ็บหรือความฟิต"
        if reliability is not None and confidence is not None
        else "รายงานนี้ใช้เฉพาะข้อมูลที่มีใน snapshot; metric ที่ขาดจะไม่ถูกแต่งเติม"
    )

    risk_items = [
        "Formation, manager changes, injuries, contract details และข้อมูลจากวิดีโอไม่ได้อยู่ในดัชนี",
        "ค่าต่อ 90 นาทีอาจผันผวนเมื่อจำนวนนาทีลงเล่นน้อย",
        "Market value เป็นค่าประเมินตามวันที่ระบุ ไม่ใช่ราคาที่สโมสรตั้งขาย",
    ]
    risk_items.extend(
        f"ช่องว่าง **{row.get('dimension')}** {float(row.get('gap') or 0):+.1f} จุด"
        for row in biggest_gaps
    )

    age_num = _f(age)
    if age_num is None:
        development = "ไม่พบข้อมูลอายุที่เพียงพอ ควรประเมินพัฒนาการจากหลายฤดูกาลและวิดีโอ"
    elif age_num <= 22:
        development = f"อายุ {age_num:.0f} ปี ยังมี development runway แต่ควรดูแนวโน้มหลายฤดูกาลก่อนสรุป"
    elif age_num <= 28:
        development = f"อายุ {age_num:.0f} ปี อยู่ในช่วง prime; ให้น้ำหนักกับความพร้อมใช้และความสม่ำเสมอ"
    else:
        development = f"อายุ {age_num:.0f} ปี ควรตรวจภาระนาที อาการบาดเจ็บ และความเหมาะสมของสัญญาเพิ่มเติม"

    if team and score is not None:
        recommendation = (
            f"ใช้ {name} เป็น **{'ผู้สมัครลำดับต้น' if score >= 62 else 'ผู้สมัครที่ต้องตรวจเพิ่ม'}** "
            f"สำหรับ {team_name} จากดัชนี {score:.1f}/100 แล้วตรวจวิดีโอเฉพาะบทบาท, medical, "
            "contract และ squad context ก่อนตัดสินใจ"
        )
    else:
        recommendation = "เลือกทีมเป้าหมาย แล้วจึงใช้ผลร่วมกับ Similar Players, วิดีโอ และข้อมูลสัญญาเพื่อสร้าง shortlist"

    sections = [
        {"title": "สรุปผู้บริหาร", "content": summary},
        {"title": "สไตล์การเล่น", "content": style_text},
        {"title": "จุดแข็ง", "content": strength_text},
        {"title": "ประเด็นที่ต้องตรวจสอบ", "content": review_text},
        {"title": "ความเข้ากันทางแท็กติก", "content": tactical_text},
        {"title": "ความน่าเชื่อถือของหลักฐาน", "content": reliability_text},
        {"title": "ความเสี่ยงและข้อจำกัด", "content": bullets(risk_items, "- ไม่มีข้อมูล")},
        {"title": "ศักยภาพในการพัฒนา", "content": development},
        {"title": "ข้อเสนอแนะ", "content": recommendation},
    ]
    markdown_lines = [f"# Scouting Report — {name}"]
    for section in sections:
        markdown_lines.extend(["", f"## {section['title']}", "", section["content"]])
    markdown_lines.extend([
        "",
        "*Local evidence report — Gemini ไม่พร้อมใช้งาน จึงสร้างจากข้อมูลและสูตรที่แสดงบนหน้าเว็บโดยตรง*",
    ])
    return {"sections": sections, "markdown": "\n".join(markdown_lines), "is_mock": True}


def _local_scouting_report_en(context: dict[str, Any]) -> dict[str, Any]:
    """English deterministic report for the bilingual interface."""
    player = context.get("player") or {}
    team = context.get("team")
    compatibility = context.get("compatibility") or {}
    percentiles = context.get("percentiles") or {}

    name = str(player.get("name") or "Player")
    position = str(player.get("position_code") or player.get("position") or "—")
    age = player.get("age")
    team_name = str(team.get("name") or "target team") if team else ""
    score = _f(compatibility.get("compatibility_score"))
    verdict = str(compatibility.get("verdict") or "")
    components = compatibility.get("components") or {}
    axes = compatibility.get("player_style_vector") or {}
    alignments = compatibility.get("dim_alignment") or []
    strengths = list(compatibility.get("strengths") or [])
    weaknesses = list(compatibility.get("weaknesses") or [])

    numeric_axes = sorted(
        ((str(key), float(value)) for key, value in axes.items() if _f(value) is not None),
        key=lambda item: item[1],
        reverse=True,
    )
    if not numeric_axes:
        numeric_axes = sorted(
            ((str(key), float(value)) for key, value in percentiles.items() if _f(value) is not None),
            key=lambda item: item[1],
            reverse=True,
        )

    strongest_axes = numeric_axes[:3]
    lowest_axes = numeric_axes[-3:] if len(numeric_axes) >= 3 else []
    best_alignment = sorted(
        (row for row in alignments if row.get("match") == "strong"),
        key=lambda row: float(row.get("importance") or 0),
        reverse=True,
    )[:3]
    biggest_gaps = sorted(
        (row for row in alignments if float(row.get("gap") or 0) < 0),
        key=lambda row: float(row.get("gap") or 0),
    )[:3]

    def bullets(items: list[str], fallback: str) -> str:
        return "\n".join(f"- {item}" for item in items) if items else fallback

    profile_bits = [position]
    if age is not None:
        profile_bits.append(f"age {age}")
    if player.get("new_team") or player.get("old_club"):
        profile_bits.append(str(player.get("new_team") or player.get("old_club")))

    if team and score is not None:
        summary = (
            f"**{name}** ({', '.join(profile_bits)}) has a Tactical Alignment of "
            f"**{score:.1f}/100 ({verdict})** with **{team_name}**. This is a screening "
            "index built from player statistics and team-role requirements, not a "
            "probability of transfer success."
        )
    else:
        summary = (
            f"**{name}** ({', '.join(profile_bits)}) is summarised from the latest "
            "available season snapshot. Select a target team to add tactical-alignment evidence."
        )

    style_text = bullets(
        [f"**{axis}**: {value:.0f}th percentile" for axis, value in strongest_axes],
        "- There is insufficient evidence to summarise the playing-style dimensions.",
    )
    strength_items = strengths or [axis for axis, _ in strongest_axes]
    strength_text = bullets(
        [f"**{item}** stands out within the comparable role cohort." for item in strength_items[:3]],
        "- No dimension clearly stands out in the available data.",
    )
    review_items = weaknesses or [axis for axis, _ in lowest_axes]
    review_text = bullets(
        [f"**{item}** should be checked with role-specific video and match context." for item in review_items[:3]],
        "- No major statistical gap is evident, but video validation is still required.",
    )

    if team and score is not None:
        tactical_items = [
            f"Tactical Alignment is **{score:.1f}/100** and equals Tactical Requirement Fit. "
            f"Role Quality is **{_f(components.get('quality_score')) or 0:.1f}/100** "
            "and is reported separately rather than included in the main score.",
        ]
        tactical_items.extend(
            f"**{row.get('dimension')}**: player {float(row.get('player_projected') or 0):.0f}, "
            f"team requirement {float(row.get('team_requirement') or 0):.0f}"
            for row in best_alignment
        )
        tactical_text = bullets(tactical_items, "- No tactical-alignment evidence is available.")
    else:
        tactical_text = (
            "Select a target team to calculate Tactical Alignment from the role profile "
            "and the team's requirements."
        )

    reliability = _f(components.get("readiness_score"))
    confidence = _f(components.get("data_confidence"))
    reliability_text = (
        f"Sample Reliability is **{reliability:.1f}/100** and Data Confidence is "
        f"**{confidence:.1f}%**. Both are reported separately from the main score; "
        "reliability reflects sample size and age, not injury status or fitness."
        if reliability is not None and confidence is not None
        else "This report uses only the available snapshot; missing metrics are not invented."
    )

    risk_items = [
        "Formation, manager changes, injuries, contract details and video evidence are outside the index.",
        "Per-90 values may be volatile when the player has limited minutes.",
        "Market value is a dated estimate, not a club's asking price.",
    ]
    risk_items.extend(
        f"**{row.get('dimension')}** gap: {float(row.get('gap') or 0):+.1f} points"
        for row in biggest_gaps
    )

    age_num = _f(age)
    if age_num is None:
        development = "Age evidence is unavailable; assess development from multiple seasons and video."
    elif age_num <= 22:
        development = f"At {age_num:.0f}, the player may have development runway, but a multi-season trend is needed."
    elif age_num <= 28:
        development = f"At {age_num:.0f}, the player is in a typical prime-age range; prioritise readiness and consistency."
    else:
        development = f"At {age_num:.0f}, review workload, injury history and contract suitability in more detail."

    if team and score is not None:
        tier = "leading candidate" if score >= 62 else "candidate requiring further review"
        recommendation = (
            f"Treat {name} as a **{tier}** for {team_name} based on the {score:.1f}/100 "
            "index, then verify role-specific video, medical, contract and squad context."
        )
    else:
        recommendation = (
            "Select a target team, then combine the result with Similar Players, video "
            "and contract information to build the shortlist."
        )

    sections = [
        {"title": "Executive Summary", "content": summary},
        {"title": "Playing Style", "content": style_text},
        {"title": "Strengths", "content": strength_text},
        {"title": "Review Areas", "content": review_text},
        {"title": "Tactical Fit", "content": tactical_text},
        {"title": "Evidence Reliability", "content": reliability_text},
        {"title": "Risks and Limitations", "content": bullets(risk_items, "- No evidence available.")},
        {"title": "Development Potential", "content": development},
        {"title": "Recommendation", "content": recommendation},
    ]
    markdown_lines = [f"# Scouting Report — {name}"]
    for section in sections:
        markdown_lines.extend(["", f"## {section['title']}", "", section["content"]])
    markdown_lines.extend([
        "",
        "*Local evidence report — Gemini was unavailable, so this report was generated directly from the displayed data and methodology.*",
    ])
    return {"sections": sections, "markdown": "\n".join(markdown_lines), "is_mock": True}


def scouting_report(context: dict[str, Any], *, llm_allowed: bool = True) -> dict[str, Any]:
    """Generate the 9-section scouting report.

    Uses Gemini when available and allowed; otherwise falls back to the
    deterministic offline builder. Returns {"sections", "markdown", "is_mock"}.
    """
    client = _client() if llm_allowed else None
    if client is None:
        return _local_scouting_report(context)

    s = get_settings()
    prompt = _build_report_prompt(context)
    try:
        resp = client.models.generate_content(
            model=s.gemini_model,
            contents=prompt,
            config={"system_instruction": SYSTEM_PROMPT, "temperature": 0.5},
        )
        text = getattr(resp, "text", None)
        if not text:
            text = resp.candidates[0].content.parts[0].text  # type: ignore[union-attr]
        text = (text or "").strip()
        sections = _parse_sections(text)
        if len(sections) >= 5:
            md_lines = [f"# Scouting Report — {context.get('player', {}).get('name', 'Player')}"]
            for sec in sections:
                md_lines += ["", f"## {sec['title']}", "", sec["content"]]
            markdown = "\n".join(md_lines)
            return {"sections": sections, "markdown": markdown, "is_mock": False}
        # If parsing failed, fall back
        logger.warning("Gemini report parsing yielded too few sections; using local fallback.")
    except Exception as e:  # pragma: no cover
        logger.warning("Gemini scouting report failed (%s); local fallback.", e)
    return _local_scouting_report(context)


def _parse_sections(text: str) -> list[dict[str, str]]:
    """Best-effort split of an LLM response into the 9 canonical sections."""
    import re
    sections: list[dict[str, str]] = []
    # Match ## or ### headings
    parts = re.split(r"\n(?=#{2,3}\s)", text)
    for part in parts:
        m = re.match(r"^#{2,3}\s+(.+?)\s*\n(.*)", part.strip(), re.DOTALL)
        if m:
            title = m.group(1).strip().rstrip(":")
            content = m.group(2).strip()
            # Normalise title to match canonical where possible
            sections.append({"title": title, "content": content})
    return sections


def _build_report_prompt(context: dict[str, Any]) -> str:
    player = context.get("player", {})
    team = context.get("team")
    compatibility = context.get("compatibility") or {}
    percentiles = context.get("percentiles") or {}
    similar = context.get("similar_players") or []

    p_axes = compatibility.get("player_style_vector") or {}
    t_axes = compatibility.get("team_style_vector") or {}
    components = compatibility.get("components") or {}
    alignments = compatibility.get("dim_alignment") or []

    pct_lines = "\n".join(
        f"  - {k}: {v:.0f}th percentile" for k, v in percentiles.items() if v is not None
    ) or "  (no percentile data)"

    similar_lines = "\n".join(
        f"  - {s.get('name')} ({s.get('position', '?')}): {s.get('similarity_score', 0):.0f}/100 similarity index"
        for s in similar[:5]
    ) or "  (none)"

    alignment_lines = "\n".join(
        f"  - {row.get('dimension')}: player {row.get('player_projected')}, "
        f"requirement {row.get('team_requirement')}, gap {row.get('gap')}, "
        f"importance {row.get('importance')}%, match {row.get('match')}"
        for row in alignments
    ) or "  (no team alignment data)"

    team_block = ""
    if team:
        team_block = (
            f"TARGET TEAM: {team.get('name')} | Possession {team.get('average_possession')}% | "
            f"Goals/match {team.get('goals_per_match')} | Conceded/match {team.get('goals_conceded_per_match')} | "
            f"Big chances {team.get('big_chances')} | Rating {team.get('fotmob_rating')}\n"
            f"TACTICAL ALIGNMENT INDEX: {compatibility.get('compatibility_score')}/100 "
            f"({compatibility.get('verdict')}); Tactical Requirement Fit "
            f"{components.get('tactical_fit')}/100 (100% of headline score); "
            f"Role Quality {components.get('quality_score')}/100 (context only, not scored); "
            f"Sample reliability {components.get('readiness_score')}/100 (not scored); "
            f"Data confidence {components.get('data_confidence')}% (not scored)\n"
            f"TEAM STYLE AXES: { {k: round(v) for k,v in t_axes.items()} }\n"
            f"DIMENSION ALIGNMENT:\n{alignment_lines}\n"
        )

    language = context.get("language", "th")
    if language == "en":
        section_headers = """## Executive Summary
## Playing Style
## Strengths
## Review Areas
## Tactical Fit
## Evidence Reliability
## Risks and Limitations
## Development Potential
## Recommendation"""
        output_instruction = (
            "\nWrite all prose and section headings in clear professional English. "
            "Keep player names, team names, position codes and metric labels unchanged."
        )
        language_name = "English"
    else:
        section_headers = """## สรุปผู้บริหาร
## สไตล์การเล่น
## จุดแข็ง
## ประเด็นที่ต้องตรวจสอบ
## ความเข้ากันทางยุทธวิธี
## ความน่าเชื่อถือของหลักฐาน
## ความเสี่ยงและข้อจำกัด
## ศักยภาพในการพัฒนา
## ข้อเสนอแนะ"""
        output_instruction = THAI_OUTPUT_INSTRUCTION
        language_name = "Thai"

    return f"""Write a comprehensive football scouting report in MARKDOWN for a Thai League
recruitment analyst. Use EXACTLY these 9 section headers (as ## headings), in {language_name}:

{section_headers}

Be specific, cite the numbers, and keep each section to 2-4 sentences. Do not invent stats.
The compatibility score is a transparent decision-support index, NOT a success
probability, transfer-outcome prediction, financial ROI, or guarantee. Do not make
claims about predicted minutes, starts, goals after transfer, or transfer success.

PLAYER:
- Name: {player.get('name')}
- Position: {player.get('position')} | Age: {player.get('age')} | Nationality: {player.get('nationality')}
- Foot: {player.get('preferred_foot')} | Height: {player.get('height_cm')} cm
- Previous club: {player.get('old_club')} ({player.get('old_league')})
- Quota status: {player.get('quota_status')}

PLAYER STYLE AXES (0-100): { {k: round(v) for k,v in p_axes.items()} }

LEAGUE PERCENTILES:
{pct_lines}

MOST SIMILAR PLAYERS IN POOL:
{similar_lines}

{team_block}
""" + output_instruction


def _build_explanation_prompt(context: dict[str, Any]) -> str:
    player = context.get("player", {})
    team = context.get("team", {})
    pred = context.get("prediction", {})
    contributions = pred.get("feature_contributions", [])
    p_axes = pred.get("style_axes", {}).get("player", {})
    t_axes = pred.get("style_axes", {}).get("team", {})

    feat_lines = "\n".join(
        f"  - {c['label']}: SHAP value {c.get('value',0):.3f}"
        for c in contributions[:6]
    ) or "  (no contribution data)"

    return f"""You are evaluating a player's predicted adaptation to a Thai League club.
Write a structured scouting report in MARKDOWN using these EXACT section headers:

### Why did the model give this score?

**Strengths.**
**Weaknesses / Risks.**
**Fit with {team.get('name','the target team')}.**
**Playing style compatibility.**

Use the data below. Be specific and cite the numbers. Keep it under ~200 words.

PLAYER:
- Name: {player.get('name')}
- Position: {player.get('position')} | Age: {player.get('age')} | Nationality: {player.get('nationality')} | Quota: {player.get('quota_status')}

TARGET TEAM:
- Name: {team.get('name')} | Possession: {team.get('average_possession')}% | Goals/match: {team.get('goals_per_match')} | Rating: {team.get('fotmob_rating')}

PREDICTIONS (from 3 trained regression models):
- Overall Adaptation Score: {pred.get('overall_score')}/100 ({pred.get('score_band')})
- Predicted Minutes Ratio: {pred.get('minutes_ratio')}
- Predicted Starts Ratio: {pred.get('starts_ratio')}
- Predicted Goal Contributions per 90: {pred.get('goal_contributions_per90')}
- Tactical Fit (cosine similarity): {pred.get('tactical_fit')}/100

PLAYER STYLE AXES (0-100): { {k: round(v) for k,v in p_axes.items()} }
TEAM STYLE AXES (0-100): { {k: round(v) for k,v in t_axes.items()} }

TOP FEATURE CONTRIBUTIONS (SHAP, main model):
{feat_lines}
""" + THAI_OUTPUT_INSTRUCTION


def _build_chat_prompt(messages: list[dict[str, str]], context: dict[str, Any]) -> str:
    team = context.get("team")
    retrieval = context.get("retrieval")

    context_block = ""
    if team:
        context_block = (
            f"\n[SCOUTING CONTEXT — the user's currently selected team is "
            f"{team.get('name')} (possession {team.get('average_possession')}%, "
            f"goals/match {team.get('goals_per_match')}, rating {team.get('fotmob_rating')}). "
            f"Use this only to resolve the selected team; factual claims must still "
            f"come from the structured evidence below. Positions in scope: ST, CF, "
            f"SS, LW, RW, AMF.]\n"
        )

    # Feature 5 — inject retrieved DB data so the LLM grounds its answer in
    # real player/team/prediction figures instead of hallucinating.
    if retrieval:
        from api.ml.retrieval import retrieval_to_prompt_block
        context_block += "\n" + retrieval_to_prompt_block(retrieval) + "\n"

    convo = "\n".join(
        f"{m['role'].capitalize()}: {m['content']}"
        for m in messages[-CHAT_PROMPT_HISTORY_MESSAGES:]
    )
    return f"{context_block}\nConversation so far:\n{convo}\n\nAssistant:"
