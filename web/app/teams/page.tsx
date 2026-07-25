"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { Card, CardContent } from "@/components/ui/card";
import { ServerLoading } from "@/components/ui/server-loading";
import { TeamLogo } from "@/components/teams/TeamLogo";
import { getTeams } from "@/lib/api";
import type { Team } from "@/lib/types";

export default function TeamsPage() {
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
        <h1 className="text-2xl font-bold text-white">Thai League Teams</h1>
        <p className="text-sm text-muted-foreground mt-1">
          {teams.length} teams available for scouting analysis
        </p>
      </div>

      {/* Team Cards Grid — just logo + name */}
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
    </div>
  );
}
