"""Deterministic report for the validated compatibility pipeline."""
from __future__ import annotations

from typing import Any


def build_compatibility_report(
    player: dict[str, Any],
    team: dict[str, Any],
    result: dict[str, Any],
    *,
    language: str = "th",
) -> str:
    name = player.get("name", "Player")
    team_name = team.get("name", "Team")
    components = result["components"]
    dimensions = sorted(result["dim_alignment"], key=lambda row: row.get("importance", 0), reverse=True)
    strongest = [row for row in dimensions if row["match"] == "strong"][:3]
    gaps = sorted(dimensions, key=lambda row: row["gap"])[:3]

    if language == "en":
        strong_lines = "\n".join(
            f"- **{row['dimension']}**: player {row['player_projected']:.0f}, team requirement {row['team_requirement']:.0f}"
            for row in strongest
        ) or "- No dimension clearly meets the role threshold yet."
        gap_lines = "\n".join(
            f"- **{row['dimension']}**: gap {row['gap']:+.1f} (priority {row.get('importance', 0):.0f}%)"
            for row in gaps
            if row["gap"] < 0
        ) or "- No material gap was found among the available dimensions."

        return f"""# Compatibility Report — {name} × {team_name}

## Summary

Tactical Alignment is **{result['compatibility_score']:.1f}/100 ({result['verdict']})**. This tactical scouting index compares the player's percentiles with the team's requirements for the selected role. It is not a probability of success after a transfer.

## Main score and supporting evidence

- Tactical Requirement Fit: **{components['tactical_fit']:.1f}/100** (100% of the main score)
- Role Quality: **{components['quality_score']:.1f}/100** (supporting context, not scored)
- Sample Reliability: **{components['readiness_score']:.1f}/100** (reported separately, not scored)
- Data Confidence: **{components['data_confidence']:.1f}%** (reported separately, not scored)

## Best-aligned dimensions

{strong_lines}

## Gaps to review

{gap_lines}

## Method and limitations

The player profile uses eight position-cohort percentile dimensions. Team requirements are estimated from the team's statistics relative to other clubs in the same league. The index does not include the actual formation, manager changes, injuries, contract context or video evidence. Progression is a proxy built from available FotMob data because event-level progressive-pass and progressive-carry data are unavailable.

## Recommendation

Use this score to screen and compare candidates, then validate the result with role-specific video, medical information, contract context and the current squad before making a recruitment decision.
"""

    verdict_th = {
        "High Tactical Alignment": "ความสอดคล้องทางแท็กติกสูง",
        "Good Tactical Alignment": "ความสอดคล้องทางแท็กติกค่อนข้างดี",
        "Moderate Tactical Alignment": "ความสอดคล้องทางแท็กติกปานกลาง",
        "Low Tactical Alignment": "ความสอดคล้องทางแท็กติกต่ำ",
    }.get(result["verdict"], result["verdict"])

    strong_lines = "\n".join(
        f"- **{row['dimension']}**: ผู้เล่น {row['player_projected']:.0f}, ทีมต้องการ {row['team_requirement']:.0f}"
        for row in strongest
    ) or "- ยังไม่มีมิติใดผ่านเกณฑ์บทบาทอย่างชัดเจน"
    gap_lines = "\n".join(
        f"- **{row['dimension']}**: ช่องว่าง {row['gap']:+.1f} (ความสำคัญ {row.get('importance', 0):.0f}%)"
        for row in gaps
        if row["gap"] < 0
    ) or "- ไม่พบช่องว่างสำคัญจากมิติที่มีข้อมูล"

    return f"""# รายงานความเข้ากัน — {name} × {team_name}

## สรุปผล

Tactical Alignment อยู่ที่ **{result['compatibility_score']:.1f}/100 ({verdict_th})** ค่านี้เป็นดัชนีสเกาต์ทางแท็กติกจากการเปรียบเทียบ percentile ของผู้เล่นกับความต้องการของทีมในบทบาทดังกล่าว ไม่ใช่ความน่าจะเป็นที่จะย้ายทีมแล้วประสบความสำเร็จ

## คะแนนหลักและข้อมูลประกอบ

- Tactical Requirement Fit: **{components['tactical_fit']:.1f}/100** (คะแนนหลัก 100%)
- คุณภาพตามบทบาท: **{components['quality_score']:.1f}/100** (ข้อมูลประกอบ ไม่รวมในคะแนน)
- ความน่าเชื่อถือของขนาดตัวอย่าง: **{components['readiness_score']:.1f}/100** (แสดงประกอบ ไม่รวมในคะแนน)
- ความครบถ้วนของข้อมูล: **{components['data_confidence']:.1f}%** (แสดงประกอบ ไม่รวมในคะแนน)

## มิติที่เข้ากันมากที่สุด

{strong_lines}

## ช่องว่างที่ควรตรวจสอบ

{gap_lines}

## วิธีการและข้อจำกัด

โปรไฟล์ผู้เล่นคำนวณจาก percentile 8 แกนภายในกลุ่มตำแหน่งที่ใกล้เคียงกัน ส่วนความต้องการของทีมเป็นค่าประมาณจากสถิติทีมเทียบกับทีมอื่นในลีก ระบบยังไม่รวมแผนการเล่นจริง อาการบาดเจ็บ การเปลี่ยนผู้จัดการทีม และหลักฐานจากวิดีโอ โดยแกน Progression เป็น proxy จากข้อมูล FotMob เพราะไม่มีข้อมูล progressive pass/carry ระดับเหตุการณ์

## ข้อเสนอแนะ

ใช้คะแนนนี้เพื่อคัดกรองและเปรียบเทียบผู้สมัครเบื้องต้น จากนั้นควรยืนยันด้วยวิดีโอตามบทบาท ข้อมูลทางการแพทย์ บริบทสัญญา และการประเมินขุมกำลังปัจจุบันก่อนตัดสินใจสรรหานักเตะ
"""
