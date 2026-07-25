"use client";

import { useState, useEffect } from "react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ChatAssistant } from "@/components/ai/ChatAssistant";
import { getTeams } from "@/lib/api";
import type { Team } from "@/lib/types";

export default function ChatPage() {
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
            ผู้ช่วย AI แบบ RAG ที่ตอบจากข้อมูลนักเตะและทีมพร้อมหลักฐานอ้างอิง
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
              <SelectValue placeholder="Context team (optional)" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__none__">
                <span className="text-muted-foreground">No team context</span>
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
