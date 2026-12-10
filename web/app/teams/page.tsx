"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { Card, CardContent } from "@/components/ui/card";
import { ServerLoading } from "@/components/ui/server-loading";
import { TeamLogo } from "@/components/teams/TeamLogo";
import { useLanguage } from "@/components/i18n";
import { getTeams } from "@/lib/api";
import type { Team } from "@/lib/types";

export default function TeamsPage() {
  const { translate } = useLanguage();
  const [teams, setTeams] = useState<Team[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [retryToken, setRetryToken] = useState(0);

  useEffect(() => {
    getTeams()
      .then(setTeams)
      .catch(() => {
        setTeams([]);
        setLoadError(true);
      })
      .finally(() => setLoading(false));
  }, [retryToken]);

  if (loading) {
    return (
      <ServerLoading className="min-h-[50vh]" />
    );
  }

  if (loadError) {
    return (
      <div className="p-6 max-w-3xl mx-auto">
        <Card>
          <CardContent className="p-8 text-center space-y-4">
            <div>
              <p className="font-semibold text-slate-200">
                {translate({
                  en: "The data server is not ready yet.",
                  th: "เซิร์ฟเวอร์ข้อมูลยังไม่พร้อมใช้งาน",
                })}
              </p>
              <p className="mt-1 text-sm text-muted-foreground">
                {translate({
                  en: "No data has been deleted. The free server may still be waking up.",
                  th: "ข้อมูลไม่ได้ถูกลบ เซิร์ฟเวอร์แบบฟรีอาจยังกำลังเริ่มทำงาน",
                })}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                setLoadError(false);
                setRetryToken((value) => value + 1);
              }}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500"
            >
              {translate({ en: "Try again", th: "ลองโหลดอีกครั้ง" })}
            </button>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      <div>
        <h1 className="text-2xl font-bold text-white">
          {translate({ en: "Thai League Teams", th: "ทีมในไทยลีก" })}
        </h1>
        <p className="text-sm text-muted-foreground mt-1">
          {translate({
            en: `${teams.length} teams available for scouting analysis`,
            th: `มี ${teams.length} ทีมสำหรับการวิเคราะห์สเกาต์`,
          })}
        </p>
      </div>

      {/* Team Cards Grid — just logo + name */}
      {teams.length === 0 ? (
        <Card>
          <CardContent className="p-8 text-center text-sm text-muted-foreground">
            {translate({
              en: "No teams are available right now.",
              th: "ยังไม่มีข้อมูลทีมในขณะนี้",
            })}
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-4">
          {teams.map((team) => (
            <Link key={team.id} href={`/teams/${team.id}`}>
              <Card className="hover:border-blue-500/40 transition-colors cursor-pointer h-full group">
                <CardContent className="p-5 flex flex-col items-center text-center gap-3">
                  <TeamLogo
                    name={team.name}
                    code={team.short_code}
                    color={team.color}
                    size={80}
                    className="transition-transform group-hover:scale-105"
                  />
                  <p className="font-semibold text-white text-sm leading-tight">
                    {team.name}
                  </p>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
