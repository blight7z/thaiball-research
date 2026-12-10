"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { useLanguage } from "@/components/i18n";
import { CHAT_MESSAGE_MAX_CHARS, streamChat } from "@/lib/api";
import type { ChatGenerationMode, ChatMessage, RagSource } from "@/lib/types";

interface ChatAssistantProps {
  teamId?: string;
}

export function ChatAssistant({ teamId }: ChatAssistantProps) {
  const { translate } = useLanguage();
  const exampleQuestions = translate({
    en: [
      "Why is Bissoli a fit for Buriram?",
      "Find Thai strikers who fit this team",
      "Which players have a style similar to Haaland?",
      "How is Learned Similarity V3 calculated?",
    ],
    th: [
      "Bissoli เหมาะกับ Buriram เพราะอะไร?",
      "หากองหน้าคนไทยที่เหมาะกับทีมนี้",
      "นักเตะที่สไตล์คล้าย Haaland มีใครบ้าง?",
      "Learned Similarity V3 คำนวณอย่างไร?",
    ],
  });
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const atInputLimit = input.length >= CHAT_MESSAGE_MAX_CHARS;
  const nearInputLimit = input.length >= CHAT_MESSAGE_MAX_CHARS * 0.9;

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

  const sendMessage = (text: string) => {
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
        (
          generationMode: ChatGenerationMode,
          generationModel?: string | null,
          fallbackReason?: string | null,
        ) => {
          updateLastAssistant((message) => ({
            ...message,
            generation_mode: generationMode,
            generation_model: generationModel,
            fallback_reason: fallbackReason,
          }));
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
        () => {
          updateLastAssistant((message) => ({
            ...message,
            content:
              message.content ||
              translate({
                en: "The answer could not be generated. Please try again.",
                th: "ไม่สามารถสร้างคำตอบได้ กรุณาลองอีกครั้ง",
              }),
          }));
          setIsStreaming(false);
          abortRef.current = null;
        },
      );
      abortRef.current = controller;
  };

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
          {translate({
            en: "Ask about players, tactics, and teams with evidence from the current data",
            th: "ถามเรื่องนักเตะ แท็กติก และทีม พร้อมหลักฐานจากข้อมูลปัจจุบัน",
          })}
        </p>
      </CardHeader>

      <CardContent className="min-h-0 flex-1 overflow-y-auto px-4 pb-2">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-center">
            <div className="mb-3 text-4xl">⌕</div>
            <p className="mb-4 text-sm text-muted-foreground">
              {translate({
                en: "The system retrieves evidence and calculates scores first, then uses Gemini when available or builds a fallback answer from local evidence.",
                th: "ระบบค้นข้อมูลจริงและคำนวณคะแนนก่อน จากนั้นใช้ Gemini เมื่อพร้อม หรือสร้างคำตอบสำรองจากหลักฐานในระบบ",
              })}
            </p>
            <div className="flex flex-wrap justify-center gap-2">
              {exampleQuestions.map((question) => (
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
              {message.role === "assistant" && message.generation_mode ? (
                <GenerationBadge
                  mode={message.generation_mode}
                  model={message.generation_model}
                  fallbackReason={message.fallback_reason}
                />
              ) : null}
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
            placeholder={translate({
              en: "e.g. Why is Bissoli a fit for Buriram?",
              th: "เช่น Bissoli เหมาะกับ Buriram เพราะอะไร?",
            })}
            aria-label={translate({ en: "Ask Scout Chat", th: "ถาม Scout Chat" })}
            aria-describedby={nearInputLimit ? "chat-input-limit" : undefined}
            maxLength={CHAT_MESSAGE_MAX_CHARS}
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
              {translate({ en: "Stop", th: "หยุด" })}
            </Button>
          ) : (
            <Button type="submit" size="sm" disabled={!input.trim()}>
              {translate({ en: "Send", th: "ส่ง" })}
            </Button>
          )}
        </form>
        {nearInputLimit && (
          <p
            id="chat-input-limit"
            aria-live="polite"
            className={`mt-1 text-[11px] ${
              atInputLimit ? "text-amber-300" : "text-slate-500"
            }`}
          >
            {atInputLimit
              ? translate({
                  en: `Maximum length reached (${CHAT_MESSAGE_MAX_CHARS.toLocaleString()} characters)`,
                  th: `พิมพ์ได้สูงสุด ${CHAT_MESSAGE_MAX_CHARS.toLocaleString()} ตัวอักษรแล้ว`,
                })
              : `${input.length.toLocaleString()} / ${CHAT_MESSAGE_MAX_CHARS.toLocaleString()}`}
          </p>
        )}
      </div>
    </Card>
  );
}

function GenerationBadge({
  mode,
  model,
  fallbackReason,
}: {
  mode: ChatGenerationMode;
  model?: string | null;
  fallbackReason?: string | null;
}) {
  const { translate } = useLanguage();
  const isGemini = mode === "gemini";
  const reasonLabels: Record<string, string> = translate({
    en: {
      api_key_not_configured: "The backend API key is not configured",
      sdk_unavailable: "The Gemini SDK is unavailable",
      client_initialization_failed: "The Gemini client could not be initialized",
      quota_or_rate_limited: "The API quota or rate limit was reached",
      invalid_api_key: "The API key is invalid",
      permission_denied: "The API key does not have permission",
      model_unavailable: "The model is unavailable",
      empty_provider_response: "Gemini returned an empty response",
      provider_request_failed: "The Gemini request failed",
      daily_llm_cap_reached: "Today's Gemini quota for this demo is used up, so it is in evidence-only mode",
    },
    th: {
      api_key_not_configured: "ไม่ได้ตั้งค่า API key ที่ backend",
      sdk_unavailable: "ไม่พบ Gemini SDK",
      client_initialization_failed: "เริ่มต้น Gemini client ไม่สำเร็จ",
      quota_or_rate_limited: "โควตาหรืออัตราการเรียก API เต็ม",
      invalid_api_key: "API key ใช้งานไม่ได้",
      permission_denied: "API key ไม่มีสิทธิ์ใช้งาน",
      model_unavailable: "โมเดลไม่พร้อมใช้งาน",
      empty_provider_response: "Gemini ไม่ส่งข้อความกลับมา",
      provider_request_failed: "เรียก Gemini ไม่สำเร็จ",
      daily_llm_cap_reached: "โควตา Gemini ของ demo วันนี้หมดแล้ว ตอนนี้เป็นโหมด evidence-only",
    },
  });
  const detail = fallbackReason
    ? reasonLabels[fallbackReason] ?? translate({ en: "Gemini is unavailable", th: "Gemini ไม่พร้อมใช้งาน" })
    : translate({ en: "Gemini is unavailable", th: "Gemini ไม่พร้อมใช้งาน" });

  return (
    <div className="mt-3">
      <span
        title={isGemini
          ? translate({
              en: "This answer was written by Gemini from evidence retrieved by the system",
              th: "คำตอบนี้เรียบเรียงโดย Gemini จากหลักฐานที่ระบบค้นคืน",
            })
          : detail}
        className={`inline-flex items-center rounded-full border px-2 py-1 text-[10px] font-semibold ${
          isGemini
            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
            : "border-amber-500/30 bg-amber-500/10 text-amber-300"
        }`}
      >
        {isGemini
          ? translate({
              en: `Generated by Gemini${model ? ` · ${model}` : ""}`,
              th: `สร้างด้วย Gemini${model ? ` · ${model}` : ""}`,
            })
          : translate({ en: "Local evidence fallback", th: "คำตอบสำรองจากหลักฐานในระบบ" })}
      </span>
      {!isGemini && (
        <p className="mt-1 text-[10px] leading-4 text-slate-500">
          {detail} — {translate({
            en: "this answer was built from local evidence and rules, not written by Gemini",
            th: "คำตอบนี้สร้างจากหลักฐานและกฎในระบบ ไม่ได้เขียนโดย Gemini",
          })}
        </p>
      )}
    </div>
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
  const { translate } = useLanguage();
  return (
    <details className="mt-3 border-t border-slate-700/70 pt-2">
      <summary className="cursor-pointer select-none text-xs font-medium text-blue-300 hover:text-blue-200">
        {translate({
          en: `${sources.length} evidence source${sources.length === 1 ? "" : "s"} used`,
          th: `หลักฐานที่ใช้ ${sources.length} รายการ`,
        })}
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
