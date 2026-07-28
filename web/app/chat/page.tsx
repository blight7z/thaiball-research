"use client";

import { useState, useEffect } from "react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ChatAssistant } from "@/components/ai/ChatAssistant";
import { useLanguage } from "@/components/i18n";
import { getTeams } from "@/lib/api";
import type { Team } from "@/lib/types";

export default function ChatPage() {
  const { translate } = useLanguage();
  const [teams, setTeams] = useState<Team[]>([]);
  const [selectedTeamId, setSelectedTeamId] = useState<string | undefined>(
    undefined,
  );

  useEffect(() => {
    getTeams()
      .then(setTeams)
      .catch(() => setTeams([]));
  }, []);

  return (
    <div className="p-6 space-y-4 max-w-4xl mx-auto flex flex-col h-[calc(100vh-0px)]">
      <div className="flex items-center justify-between shrink-0">
        <div>
          <h1 className="text-2xl font-bold text-white">Scout Chat</h1>
          <p className="text-sm text-muted-foreground mt-1">
            {translate({
              en: "An evidence-grounded RAG assistant for player and team questions",
              th: "ผู้ช่วย AI แบบ RAG ที่ตอบจากข้อมูลนักเตะและทีมพร้อมหลักฐานอ้างอิง",
            })}
          </p>
        </div>
        <div className="w-52">
          <Select
            value={selectedTeamId || "__none__"}
            onValueChange={(v) =>
              setSelectedTeamId(v === "__none__" ? undefined : v)
            }
          >
            <SelectTrigger>
              <SelectValue placeholder={translate({ en: "Context team (optional)", th: "ทีมประกอบคำถาม (ไม่บังคับ)" })} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__none__">
                <span className="text-muted-foreground">
                  {translate({ en: "No team context", th: "ไม่ระบุทีมประกอบ" })}
                </span>
              </SelectItem>
              {teams.map((t) => (
                <SelectItem key={t.id} value={t.id}>
                  <span className="flex items-center gap-2">
                    <span
                      className="h-2.5 w-2.5 rounded-full"
                      style={{ background: t.color || "#334155" }}
                    />
                    {t.name}
                  </span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex-1 min-h-0">
        <ChatAssistant teamId={selectedTeamId} />
      </div>
    </div>
  );
}
