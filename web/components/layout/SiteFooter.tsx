"use client";

import { useLanguage } from "@/components/i18n";

// Keep in sync with the data section of README.md.
const DATA_SNAPSHOT_LABEL = { en: "July 2026", th: "กรกฎาคม 2026" };

const DATA_SOURCES = [
  {
    name: "FotMob",
    use: { en: "player and team statistics, market values", th: "สถิตินักเตะและทีม, มูลค่าตลาด" },
  },
  {
    name: "Transfermarkt",
    use: { en: "player transfer and profile lists", th: "รายชื่อนักเตะและข้อมูลการย้ายทีม" },
  },
  {
    name: "Opta Power Rankings (The Analyst)",
    use: { en: "league strength ratings", th: "คะแนนความแข็งแกร่งของลีก" },
  },
];

export function SiteFooter() {
  const { translate } = useLanguage();

  return (
    <footer className="border-t border-[#1e293b] px-6 py-4 text-[11px] leading-5 text-slate-500">
      <p>
        <span className="font-medium text-slate-400">
          {translate({ en: "Data sources", th: "แหล่งข้อมูล" })}:
        </span>{" "}
        {DATA_SOURCES.map((source, index) => (
          <span key={source.name}>
            {index > 0 && " · "}
            {source.name} ({translate(source.use)})
          </span>
        ))}
      </p>
      <p>
        {translate({
          en: `Static data snapshot: ${DATA_SNAPSHOT_LABEL.en}. Non-commercial portfolio project, not affiliated with these sources or with any club.`,
          th: `ข้อมูลเป็น snapshot ณ ${DATA_SNAPSHOT_LABEL.th} · non-commercial portfolio project ไม่มีส่วนเกี่ยวข้องกับแหล่งข้อมูลหรือสโมสรใด`,
        })}
      </p>
    </footer>
  );
}
