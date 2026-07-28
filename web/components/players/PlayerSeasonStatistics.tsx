"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useLanguage, type Language } from "@/components/i18n";
import { formatMarketValueDual, MARKET_VALUE_RATE_NOTE } from "@/lib/currency";
import type { Player } from "@/lib/types";
import { ChevronRight } from "lucide-react";

type StatFormat = "integer" | "decimal" | "rating" | "percent";

interface StatRow {
  label: string;
  totalKey?: keyof Player;
  per90Key?: keyof Player;
  totalFormat?: StatFormat;
  per90Format?: StatFormat;
}

interface StatSection {
  title: string;
  rows: StatRow[];
}

const STAT_SECTIONS: StatSection[] = [
  {
    title: "Playing time",
    rows: [
      { label: "Rating", totalKey: "before_rating", totalFormat: "rating" },
      { label: "Matches", totalKey: "before_matches" },
      { label: "Starts", totalKey: "before_started" },
      { label: "Minutes", totalKey: "before_minutes" },
      { label: "Minutes / match", totalKey: "before_minutes_per_match", totalFormat: "decimal" },
    ],
  },
  {
    title: "Attacking output & expected goals",
    rows: [
      { label: "Goals", totalKey: "before_goals", per90Key: "before_goals_per90" },
      { label: "Assists", totalKey: "before_assists", per90Key: "before_assists_per90" },
      { label: "Goal involvement", totalKey: "before_goal_involvement", totalFormat: "decimal" },
      { label: "Expected goals (xG)", totalKey: "before_xg", per90Key: "before_xg_per90", totalFormat: "decimal" },
      { label: "xG on target (xGOT)", totalKey: "before_xgot", per90Key: "before_xgot_per90", totalFormat: "decimal" },
      { label: "Non-penalty xG", totalKey: "before_npxg", per90Key: "before_npxg_per90", totalFormat: "decimal" },
      { label: "Expected assists (xA)", totalKey: "before_xa", per90Key: "before_xa_per90", totalFormat: "decimal" },
      { label: "Big chances created", totalKey: "before_big_chances_created", per90Key: "before_big_chances_created_per90" },
    ],
  },
  {
    title: "Shooting & box activity",
    rows: [
      { label: "Shots", totalKey: "before_shots", per90Key: "before_shots_per90" },
      { label: "Shots on target", totalKey: "before_shots_on_target", per90Key: "before_shots_on_target_per90" },
      { label: "Headed shots", totalKey: "before_headed_shots", per90Key: "before_headed_shots_per90" },
      { label: "Touches", totalKey: "before_touches", per90Key: "before_touches_per90" },
      { label: "Touches in opposition box", totalKey: "before_touches_in_opposition_box", per90Key: "before_touches_in_opposition_box_per90" },
    ],
  },
  {
    title: "Passing, creation & carrying",
    rows: [
      { label: "Chances created", totalKey: "before_chances_created", per90Key: "before_chances_created_per90" },
      { label: "Accurate passes", totalKey: "before_accurate_passes", per90Key: "before_accurate_passes_per90" },
      { label: "Pass accuracy", totalKey: "before_pass_accuracy", totalFormat: "percent" },
      { label: "Accurate long balls", totalKey: "before_accurate_long_balls", per90Key: "before_accurate_long_balls_per90" },
      { label: "Long-ball accuracy", totalKey: "before_long_ball_accuracy", totalFormat: "percent" },
      { label: "Successful crosses", totalKey: "before_successful_crosses", per90Key: "before_successful_crosses_per90" },
      { label: "Cross accuracy", totalKey: "before_cross_accuracy", totalFormat: "percent" },
      { label: "Successful dribbles", totalKey: "before_dribbles", per90Key: "before_dribbles_per90" },
      { label: "Dribble success", totalKey: "before_dribbles_success_rate", totalFormat: "percent" },
    ],
  },
  {
    title: "Defensive output",
    rows: [
      { label: "Tackles", totalKey: "before_tackles", per90Key: "before_tackles_per90" },
      { label: "Interceptions", totalKey: "before_interceptions", per90Key: "before_interceptions_per90" },
      { label: "Recoveries", totalKey: "before_recoveries", per90Key: "before_recoveries_per90" },
      { label: "Defensive actions", totalKey: "before_defensive_actions", per90Key: "before_defensive_actions_per90" },
      { label: "Blocked shots", totalKey: "before_blocked_shots", per90Key: "before_blocked_shots_per90" },
      { label: "Clearances", totalKey: "before_clearances", per90Key: "before_clearances_per90" },
      { label: "Dribbled past", totalKey: "before_dribbled_past", per90Key: "before_dribbled_past_per90" },
      { label: "Clean sheets", totalKey: "before_clean_sheets", per90Key: "before_clean_sheets_per90" },
      { label: "Goals conceded while on pitch", totalKey: "before_goals_conceded_while_on_pitch", per90Key: "before_goals_conceded_while_on_pitch_per90" },
      { label: "Expected goals against", totalKey: "before_xg_against", per90Key: "before_xg_against_per90", totalFormat: "decimal" },
    ],
  },
  {
    title: "Duels",
    rows: [
      { label: "Duels won", totalKey: "before_duels_won", per90Key: "before_duels_won_per90" },
      { label: "Duel win rate", totalKey: "before_duels_won_pct", totalFormat: "percent" },
      { label: "Aerials won", totalKey: "before_aerials_won", per90Key: "before_aerials_won_per90" },
      { label: "Aerial win rate", totalKey: "before_aerials_won_pct", totalFormat: "percent" },
    ],
  },
  {
    title: "Ball security & discipline",
    rows: [
      { label: "Fouls won", totalKey: "before_fouls_won", per90Key: "before_fouls_won_per90" },
      { label: "Dispossessed", totalKey: "before_dispossessed", per90Key: "before_dispossessed_per90" },
      { label: "Fouls committed", totalKey: "before_fouls_committed", per90Key: "before_fouls_committed_per90" },
      { label: "Yellow cards", totalKey: "before_yellow_cards", per90Key: "before_yellow_cards_per90" },
      { label: "Red cards", totalKey: "before_red_cards", per90Key: "before_red_cards_per90" },
    ],
  },
];

const TH_STAT_LABELS: Record<string, string> = {
  "Playing time": "เวลาในการลงเล่น",
  "Rating": "คะแนน",
  "Matches": "นัด",
  "Starts": "ตัวจริง",
  "Minutes": "นาที",
  "Minutes / match": "นาที / นัด",
  "Attacking output & expected goals": "ผลงานเกมรุกและประตูคาดการณ์",
  "Goals": "ประตู",
  "Assists": "แอสซิสต์",
  "Goal involvement": "การมีส่วนร่วมกับประตู",
  "Expected goals (xG)": "ประตูคาดการณ์ (xG)",
  "xG on target (xGOT)": "xG จากลูกตรงกรอบ (xGOT)",
  "Non-penalty xG": "xG ไม่รวมจุดโทษ",
  "Expected assists (xA)": "แอสซิสต์คาดการณ์ (xA)",
  "Big chances created": "โอกาสสำคัญที่สร้าง",
  "Shooting & box activity": "การยิงและการเล่นในกรอบเขตโทษ",
  "Shots": "ยิงทั้งหมด",
  "Shots on target": "ยิงตรงกรอบ",
  "Headed shots": "โหม่งยิง",
  "Touches": "สัมผัสบอล",
  "Touches in opposition box": "สัมผัสบอลในกรอบคู่แข่ง",
  "Passing, creation & carrying": "การจ่ายบอล สร้างโอกาส และพาบอล",
  "Chances created": "โอกาสที่สร้าง",
  "Accurate passes": "จ่ายบอลสำเร็จ",
  "Pass accuracy": "ความแม่นยำในการจ่าย",
  "Accurate long balls": "วางบอลยาวสำเร็จ",
  "Long-ball accuracy": "ความแม่นยำของบอลยาว",
  "Successful crosses": "เปิดบอลสำเร็จ",
  "Cross accuracy": "ความแม่นยำในการเปิดบอล",
  "Successful dribbles": "เลี้ยงบอลผ่านสำเร็จ",
  "Dribble success": "อัตราเลี้ยงบอลผ่าน",
  "Defensive output": "ผลงานเกมรับ",
  "Tackles": "เข้าสกัด",
  "Interceptions": "ตัดบอล",
  "Recoveries": "เก็บบอลคืน",
  "Defensive actions": "การเล่นเกมรับ",
  "Blocked shots": "บล็อกลูกยิง",
  "Clearances": "เคลียร์บอล",
  "Dribbled past": "ถูกเลี้ยงผ่าน",
  "Clean sheets": "คลีนชีต",
  "Goals conceded while on pitch": "เสียประตูขณะอยู่ในสนาม",
  "Expected goals against": "ประตูคาดการณ์ที่เสีย",
  "Duels": "การดวล",
  "Duels won": "ชนะการดวล",
  "Duel win rate": "อัตราชนะการดวล",
  "Aerials won": "ชนะลูกกลางอากาศ",
  "Aerial win rate": "อัตราชนะลูกกลางอากาศ",
  "Ball security & discipline": "การรักษาบอลและวินัย",
  "Fouls won": "เรียกฟาวล์",
  "Dispossessed": "เสียการครองบอล",
  "Fouls committed": "ทำฟาวล์",
  "Yellow cards": "ใบเหลือง",
  "Red cards": "ใบแดง",
};

function formatStat(
  value: unknown,
  format: StatFormat = "integer",
  language: Language = "en",
): string {
  if (value === null || value === undefined || value === "") return "—";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "—";

  if (format === "percent") return `${numeric.toFixed(1)}%`;
  if (format === "rating") return numeric.toFixed(2);
  if (format === "decimal") return numeric.toFixed(1);
  return Number.isInteger(numeric)
    ? numeric.toLocaleString(language === "th" ? "th-TH" : "en-US")
    : numeric.toFixed(2);
}

function displayDate(value: string | null | undefined, language: Language): string {
  if (!value) return "—";
  const date = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(language === "th" ? "th-TH" : "en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
}

export function PlayerSeasonStatistics({ player }: { player: Player }) {
  const { language, translate } = useLanguage();
  const statLabel = (label: string) => language === "th" ? TH_STAT_LABELS[label] ?? label : label;
  const statKeys = STAT_SECTIONS.flatMap((section) =>
    section.rows.flatMap((row) => [row.totalKey, row.per90Key].filter(Boolean) as (keyof Player)[]),
  );
  const availableMetrics = statKeys.filter((key) => player[key] !== null && player[key] !== undefined).length;
  const totalMetrics = statKeys.length;

  const profileItems = [
    [translate({ th: "ฤดูกาลของข้อมูล", en: "Snapshot season" }), player.season || "—"],
    [translate({ th: "สโมสรปัจจุบัน", en: "Current club" }), player.new_team || "—"],
    [translate({ th: "ลีกปัจจุบัน", en: "Current league" }), player.new_league || "—"],
    [translate({ th: "สโมสรก่อนหน้า", en: "Previous club" }), player.old_club || "—"],
    [translate({ th: "ลีกก่อนหน้า", en: "Previous league" }), player.old_league || "—"],
    [translate({ th: "ตำแหน่ง", en: "Positions" }), player.all_positions || player.position || "—"],
    [translate({ th: "วันเกิด", en: "Date of birth" }), displayDate(player.birth_date, language)],
    [translate({ th: "สัญญาถึง", en: "Contract until" }), displayDate(player.contract_end, language)],
    [translate({ th: "มูลค่าตลาด", en: "Market value" }), formatMarketValueDual(player.market_value_eur, player.market_value_text, language)],
    [translate({ th: "วันที่ประเมินมูลค่า", en: "Valuation date" }), displayDate(player.market_value_date, language)],
  ];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base font-medium text-slate-200">
            {translate({ th: "ประวัติผู้เล่นและบริบทข้อมูล", en: "Player history & data context" })}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {profileItems.map(([label, value]) => (
              <div key={label} className="rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/35 px-3 py-2.5">
                <p className="text-[10px] uppercase tracking-wide text-slate-500">{label}</p>
                <p className="mt-1 text-xs font-medium text-slate-200">{value}</p>
              </div>
            ))}
          </div>
          <p className="mt-3 text-[10px] text-slate-500">
            {language === "th"
              ? "มูลค่าตลาดเป็นค่าประเมิน ณ วันที่ระบุ ไม่ใช่ราคาที่สโมสรตั้งขาย และใช้อัตราแลกเปลี่ยนคงที่สำหรับการแสดงผล"
              : `${MARKET_VALUE_RATE_NOTE}. Market values are dated estimates, not asking prices.`}
          </p>
        </CardContent>
      </Card>

      <details
        open
        className="group overflow-hidden rounded-xl border border-[var(--card-border)] bg-[var(--card)]"
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-4 border-b border-[var(--card-border)] px-5 py-4 transition-colors hover:bg-white/[0.02]">
          <div className="min-w-0">
            <h2 className="text-base font-medium text-slate-200">
              {translate({ th: "สถิติเต็มฤดูกาล", en: "Full season statistics" })}
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">
              {translate({
                th: "ยอดรวมทั้งฤดูกาลและอัตราต่อ 90 นาทีจากข้อมูลล่าสุดที่มี",
                en: "Season totals and per-90 rates from the latest available snapshot.",
              })}
            </p>
          </div>
          <span className="flex shrink-0 items-center gap-2 text-[10px] text-slate-500">
            {translate({
              th: `มีข้อมูล ${availableMetrics}/${totalMetrics} รายการ · ${player.season || "ไม่ระบุฤดูกาล"}`,
              en: `${availableMetrics}/${totalMetrics} available · ${player.season || "season unavailable"}`,
            })}
            <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
          </span>
        </summary>

        <div className="space-y-3 p-3 sm:p-4">
          {STAT_SECTIONS.map((section, sectionIndex) => {
            const sectionMetricCount = section.rows.reduce(
              (count, row) => count + Number(Boolean(row.totalKey)) + Number(Boolean(row.per90Key)),
              0,
            );

            return (
              <section
                key={section.title}
                className="overflow-hidden rounded-lg border border-[var(--card-border)] bg-[#111827]/60"
              >
                <div className="flex items-center justify-between gap-3 border-b border-white/[0.06] bg-white/[0.015] px-4 py-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-blue-500/10 text-[10px] font-bold text-blue-300">
                      {String(sectionIndex + 1).padStart(2, "0")}
                    </span>
                    <h3 className="truncate text-[11px] font-semibold uppercase tracking-wider text-blue-300">
                      {statLabel(section.title)}
                    </h3>
                  </div>
                  <span className="shrink-0 text-[10px] text-slate-600">
                    {translate({
                      th: `${sectionMetricCount} ตัวชี้วัด`,
                      en: `${sectionMetricCount} metrics`,
                    })}
                  </span>
                </div>

                <div className="grid grid-cols-[minmax(0,1fr)_92px_82px] border-b border-white/[0.05] bg-[#0c0f1a]/45 px-4 py-2 text-[9px] font-medium uppercase tracking-wider text-slate-600 sm:grid-cols-[minmax(0,1fr)_130px_110px]">
                  <span>{translate({ th: "ตัวชี้วัด", en: "Metric" })}</span>
                  <span className="text-right">{translate({ th: "ฤดูกาล / อัตรา", en: "Season / rate" })}</span>
                  <span className="text-right">{translate({ th: "ต่อ 90 นาที", en: "Per 90" })}</span>
                </div>

                <div className="divide-y divide-white/[0.045]">
                  {section.rows.map((row, rowIndex) => (
                    <div
                      key={row.label}
                      className={`grid grid-cols-[minmax(0,1fr)_92px_82px] items-center px-4 py-2.5 text-xs transition-colors hover:bg-white/[0.025] sm:grid-cols-[minmax(0,1fr)_130px_110px] ${
                        rowIndex % 2 === 1 ? "bg-white/[0.01]" : ""
                      }`}
                    >
                      <span className="min-w-0 truncate pr-3 text-[11px] text-slate-400" title={statLabel(row.label)}>
                        {statLabel(row.label)}
                      </span>
                      <span className="text-right font-semibold tabular-nums text-slate-200">
                        {row.totalKey ? formatStat(player[row.totalKey], row.totalFormat, language) : "—"}
                      </span>
                      <span className="text-right font-semibold tabular-nums text-blue-300">
                        {row.per90Key ? formatStat(player[row.per90Key], row.per90Format ?? "decimal", language) : "—"}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            );
          })}

          <p className="px-1 text-[10px] text-slate-600">
            {translate({
              th: "เครื่องหมายขีดหมายถึงไม่มีข้อมูลตัวชี้วัดนั้นสำหรับผู้เล่นรายนี้ การจัดกลุ่มสอดคล้องกับโปรไฟล์ผู้เล่นใน Dashboard",
              en: "A dash means that metric was not supplied for this player. Values are grouped consistently with the Dashboard player profile.",
            })}
          </p>
        </div>
      </details>
    </div>
  );
}
