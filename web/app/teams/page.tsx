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

  useEffect(() => {
    getTeams()
      .then(setTeams)
      .catch(() => setTeams([]))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <ServerLoading className="min-h-[50vh]" />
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
                    logo={team.logo}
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
