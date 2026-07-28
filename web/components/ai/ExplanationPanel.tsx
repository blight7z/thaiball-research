"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useLanguage } from "@/components/i18n";

interface ExplanationPanelProps {
  markdown: string | null;
  isLoading: boolean;
  error?: string | null;
  title?: string;
  description?: string;
}

export function ExplanationPanel({
  markdown,
  isLoading,
  error,
  title,
  description,
}: ExplanationPanelProps) {
  const { translate } = useLanguage();
  const resolvedTitle = title ?? translate({
    th: "คำอธิบายจากข้อมูล",
    en: "Evidence-based explanation",
  });
  const resolvedDescription = description ?? translate({
    th: "อธิบายหลักฐาน วิธีคำนวณ และข้อจำกัดของดัชนีที่แสดง",
    en: "Explains the evidence, calculation method and limitations of the displayed index.",
  });

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base font-medium text-slate-300">
          {resolvedTitle}
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          {resolvedDescription}
        </p>
      </CardHeader>
      <CardContent>
        {isLoading && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
            <div className="h-4 w-4 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
            {translate({ th: "กำลังสร้างคำอธิบาย…", en: "Generating explanation…" })}
          </div>
        )}
        {error && (
          <div className="rounded-md bg-red-500/10 border border-red-500/30 p-3 text-sm text-red-300">
            {error}
          </div>
        )}
        {markdown && !isLoading && (
          <div
            className="markdown-body text-sm text-slate-300 leading-relaxed"
            dangerouslySetInnerHTML={{
              __html: simpleMarkdownToHtml(markdown),
            }}
          />
        )}
        {!markdown && !isLoading && !error && (
          <p className="text-sm text-muted-foreground py-4 text-center">
            {translate({
              th: "เริ่มการวิเคราะห์เพื่อดูคำอธิบายจากหลักฐาน",
              en: "Run an analysis to view the evidence-based explanation.",
            })}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

/** Very lightweight markdown→HTML converter (no external dep needed). */
function simpleMarkdownToHtml(md: string): string {
  let html = md
    // Bold
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    // Italic
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    // Headers
    .replace(/^### (.+)$/gm, "<h3>$1</h3>")
    .replace(/^## (.+)$/gm, "<h3 class='text-base'>$1</h3>")
    .replace(/^# (.+)$/gm, "<h2>$1</h2>")
    // Unordered list items
    .replace(/^\- (.+)$/gm, "<li>$1</li>")
    // Ordered list items
    .replace(/^\d+\. (.+)$/gm, "<li>$1</li>")
    // Horizontal rule
    .replace(/^---$/gm, "<hr class='border-[#1e293b] my-2' />")
    // Line breaks (double newline → paragraph break)
    .replace(/\n\n/g, "</p><p>")
    // Single newlines
    .replace(/\n/g, "<br/>");

  // Wrap loose <li> in <ul>
  html = html.replace(
    /((?:<li>.*?<\/li>(?:<br\/?>)?)+)/g,
    "<ul>$1</ul>"
  );
  html = `<p>${html}</p>`;
  // Clean empty paragraphs
  html = html.replace(/<p><\/p>/g, "");
  return html;
}
