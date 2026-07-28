"use client";

import { useLanguage } from "./LanguageProvider";

export function LocalizedSkipLink() {
  const { translate } = useLanguage();

  return (
    <a className="skip-link" href="#main-content">
      {translate({ th: "ข้ามไปยังเนื้อหา", en: "Skip to content" })}
    </a>
  );
}
