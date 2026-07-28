import type { Language } from "@/components/i18n";

const THAI_DIMENSIONS: Record<string, string> = {
  Finishing: "การจบสกอร์",
  Shooting: "การยิง",
  Creativity: "การสร้างสรรค์",
  Passing: "การจ่ายบอล",
  Progression: "การพาบอลขึ้นหน้า",
  Dribbling: "การเลี้ยงบอล",
  "Box Presence": "การอยู่ในกรอบเขตโทษ",
  Pressing: "การเพรสซิ่ง",
};

export function localizePreferredFoot(
  value: string | null | undefined,
  language: Language,
): string {
  if (!value) return "—";
  if (language === "en") return value;

  const normalized = value.trim().toLowerCase();
  if (normalized === "left") return "ซ้าย";
  if (normalized === "right") return "ขวา";
  if (normalized === "both") return "ทั้งสองข้าง";
  return value;
}

export function localizeQuotaStatus(
  value: string | null | undefined,
  language: Language,
): string {
  if (!value) return "—";
  if (language === "en") return value;

  const labels: Record<string, string> = {
    thai: "นักเตะไทย",
    domestic: "นักเตะในประเทศ",
    foreign: "นักเตะต่างชาติ",
    asean: "โควตาอาเซียน",
    asian: "โควตาเอเชีย",
  };
  return labels[value.trim().toLowerCase()] ?? value;
}

export function localizeDimensionLabel(value: string, language: Language): string {
  return language === "th" ? THAI_DIMENSIONS[value] ?? value : value;
}
