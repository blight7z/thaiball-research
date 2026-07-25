"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { streamChat } from "@/lib/api";
import type { ChatMessage, RagSource } from "@/lib/types";

interface ChatAssistantProps {
  teamId?: string;
}

const EXAMPLE_QUESTIONS = [
  "Bissoli เหมาะกับ Buriram เพราะอะไร?",
  "หากองหน้าคนไทยที่เหมาะกับทีมนี้",
  "นักเตะที่สไตล์คล้าย Haaland มีใครบ้าง?",
  "Learned Similarity V3 คำนวณอย่างไร?",
];

export function ChatAssistant({ teamId }: ChatAssistantProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const updateLastAssistant = useCallback(
    (update: (message: ChatMessage) => ChatMessage) => {
      setMessages((previous) => {
        const next = [...previous];
        const last = next[next.length - 1];
        if (last?.role === "assistant") next[next.length - 1] = update(last);
        return next;
      });
    },
    [],
  );

  const sendMessage = useCallback(
    (text: string) => {
      if (!text.trim() || isStreaming) return;

      const userMessage: ChatMessage = { role: "user", content: text.trim() };
      const assistantMessage: ChatMessage = {
        role: "assistant",
        content: "",
        sources: [],
      };
      setMessages((previous) => [...previous, userMessage, assistantMessage]);
      setInput("");
      setIsStreaming(true);

      const controller = streamChat(
        [...messages, userMessage].map(({ role, content }) => ({ role, content })),
        teamId,
        (sources: RagSource[]) => {
          updateLastAssistant((message) => ({ ...message, sources }));
        },
        (delta) => {
          updateLastAssistant((message) => ({
            ...message,
            content: message.content + delta,
          }));
        },
        () => {
          setIsStreaming(false);
          abortRef.current = null;
        },
        (error) => {
          updateLastAssistant((message) => ({
            ...message,
            content: message.content || `เกิดข้อผิดพลาด: ${error.message}`,
          }));
          setIsStreaming(false);
          abortRef.current = null;
        },
      );
      abortRef.current = controller;
    },
    [isStreaming, messages, teamId, updateLastAssistant],
  );

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    sendMessage(input);
  };

  const handleStop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setIsStreaming(false);
  };

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex-shrink-0 pb-2">
        <CardTitle className="text-base font-medium text-slate-300">
          Scout Chat · RAG
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          ถามเรื่องนักเตะ แท็กติก และทีม พร้อมหลักฐานจากข้อมูลปัจจุบัน
        </p>
      </CardHeader>

      <CardContent className="min-h-0 flex-1 overflow-y-auto px-4 pb-2">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-center">
            <div className="mb-3 text-4xl">⌕</div>
            <p className="mb-4 text-sm text-muted-foreground">
              ระบบจะค้นข้อมูลจริง คำนวณคะแนน แล้วให้ AI อธิบายพร้อมแหล่งอ้างอิง
            </p>
            <div className="flex flex-wrap justify-center gap-2">
              {EXAMPLE_QUESTIONS.map((question) => (
                <button
                  key={question}
                  onClick={() => sendMessage(question)}
                  className="rounded-full border border-[#1e293b] px-3 py-1.5 text-xs text-slate-400 transition-all hover:border-blue-500/40 hover:bg-blue-500/10 hover:text-slate-200"
                >
                  {question}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((message, index) => (
          <div
            key={index}
            className={`mb-3 flex ${
              message.role === "user" ? "justify-end" : "justify-start"
            }`}
          >
            <div
              className={`max-w-[88%] rounded-xl border px-3.5 py-2.5 text-sm leading-relaxed ${
                message.role === "user"
                  ? "border-blue-500/20 bg-blue-600/20 text-blue-100"
                  : "border-[#1e293b] bg-[#1e293b] text-slate-300"
              }`}
            >
              {message.role === "assistant" && message.content
                ? renderChatMarkdown(message.content)
                : message.content || <TypingIndicator />}
              {message.role === "assistant" && message.sources?.length ? (
                <SourceList sources={message.sources} />
              ) : null}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </CardContent>

      <div className="flex-shrink-0 px-4 pb-4">
        <form onSubmit={handleSubmit} className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="เช่น Bissoli เหมาะกับ Buriram เพราะอะไร?"
            className="flex-1 rounded-lg border border-[#1e293b] bg-[#1e293b] px-3 py-2 text-sm text-slate-200 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-blue-500/50"
            disabled={isStreaming}
          />
          {isStreaming ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={handleStop}
              className="text-red-400 hover:text-red-300"
            >
              หยุด
            </Button>
          ) : (
            <Button type="submit" size="sm" disabled={!input.trim()}>
              ส่ง
            </Button>
          )}
        </form>
      </div>
    </Card>
  );
}

function TypingIndicator() {
  return (
    <span className="inline-flex gap-1">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  );
}

function SourceList({ sources }: { sources: RagSource[] }) {
  return (
    <details className="mt-3 border-t border-slate-700/70 pt-2">
      <summary className="cursor-pointer select-none text-xs font-medium text-blue-300 hover:text-blue-200">
        หลักฐานที่ใช้ {sources.length} รายการ
      </summary>
      <div className="mt-2 grid gap-1.5">
        {sources.map((source) => {
          const content = (
            <>
              <span className="block text-xs font-medium text-slate-200">
                [{source.id}] {source.title}
              </span>
              <span className="block text-[11px] leading-4 text-slate-400">
                {source.description}
              </span>
            </>
          );
          const classes =
            "rounded-md border border-slate-700/70 bg-slate-950/30 px-2.5 py-2";
          return source.href ? (
            <a
              key={source.id}
              href={source.href}
              className={`${classes} hover:border-blue-500/40 hover:bg-blue-500/5`}
            >
              {content}
            </a>
          ) : (
            <div key={source.id} className={classes}>
              {content}
            </div>
          );
        })}
      </div>
    </details>
  );
}

/** Lightweight markdown renderer for chat: bold, headings, bullets and paragraphs. */
function renderChatMarkdown(text: string) {
  return (
    <div className="space-y-1">
      {text.split("\n").map((line, index) => {
        const trimmed = line.trim();
        if (!trimmed) return null;
        if (trimmed.startsWith("### ")) {
          return (
            <p key={index} className="mt-1 font-semibold text-slate-100">
              {renderBold(trimmed.slice(4))}
            </p>
          );
        }
        if (trimmed.startsWith("## ")) {
          return (
            <p key={index} className="mt-1 font-semibold text-slate-100">
              {renderBold(trimmed.slice(3))}
            </p>
          );
        }
        if (trimmed.startsWith("- ")) {
          return (
            <div key={index} className="ml-1 flex gap-2">
              <span className="text-slate-500">•</span>
              <span>{renderBold(trimmed.slice(2))}</span>
            </div>
          );
        }
        return <p key={index}>{renderBold(trimmed)}</p>;
      })}
    </div>
  );
}

function renderBold(text: string) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={index} className="font-semibold text-slate-100">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <span key={index}>{part}</span>
    ),
  );
}
