"use client";

import { useEffect, useState } from "react";
import { LoaderCircle } from "lucide-react";
import { useLanguage } from "@/components/i18n";
import { cn } from "@/lib/utils";

interface ServerLoadingProps {
  className?: string;
  compact?: boolean;
  wakeDelayMs?: number;
}

export function ServerLoading({
  className,
  compact = false,
  wakeDelayMs = 2_500,
}: ServerLoadingProps) {
  const { translate } = useLanguage();
  const [isWaking, setIsWaking] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => setIsWaking(true), wakeDelayMs);
    return () => window.clearTimeout(timer);
  }, [wakeDelayMs]);

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center justify-center text-center",
        compact ? "gap-2 py-2" : "min-h-40 flex-col gap-3 py-12",
        className,
      )}
    >
      <LoaderCircle
        className={cn(
          "animate-spin text-blue-400",
          compact ? "h-4 w-4" : "h-7 w-7",
        )}
        aria-hidden="true"
      />
      <div className={compact ? "text-left" : undefined}>
        <p className="text-sm font-medium text-slate-300">
          {isWaking
            ? translate({ en: "Server is waking up…", th: "กำลังปลุกเซิร์ฟเวอร์…" })
            : translate({ en: "Loading data…", th: "กำลังโหลดข้อมูล…" })}
        </p>
        {isWaking && (
          <p className="mt-0.5 text-xs text-slate-500">
            {translate({
              en: "The free research server can sometimes take 1–2 minutes to start.",
              th: "เซิร์ฟเวอร์วิจัยแบบฟรีอาจใช้เวลาเริ่มทำงานประมาณ 1–2 นาที",
            })}
          </p>
        )}
      </div>
    </div>
  );
}
