"use client";

import Link from "next/link";
import {
  ArrowRight,
  BadgeEuro,
  BarChart3,
  BookOpen,
  Bot,
  CheckCircle2,
  CircleHelp,
  ClipboardCheck,
  Crosshair,
  Database,
  ListChecks,
  MessageSquareText,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
  UserRoundSearch,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

const STEPS = [
  {
    number: "01",
    icon: Crosshair,
    title: "Choose the target team",
    description:
      "Open the Dashboard and select the Thai League team you want to recruit for. Its playing profile and role requirements become the comparison target.",
    action: "Open Dashboard",
    href: "/",
  },
  {
    number: "02",
    icon: UserRoundSearch,
    title: "Choose an attacking player",
    description:
      "Search by name or browse by league and current club. The current research pool covers ST, CF, SS, AM, LW and RW roles.",
    action: "Search players",
    href: "/players",
  },
  {
    number: "03",
    icon: BarChart3,
    title: "Analyse Tactical Alignment",
    description:
      "Select Analyse Compatibility, then use the headline score, radar and dimension gaps together to understand the evidence.",
    action: "Start analysis",
    href: "/",
  },
  {
    number: "04",
    icon: Search,
    title: "Find similar alternatives",
    description:
      "Open Similar Players to see the Learned Similarity V3 ranking, then add a maximum estimated value in EUR or THB.",
    action: "Browse Player Pool",
    href: "/players",
  },
  {
    number: "05",
    icon: ListChecks,
    title: "Save and compare a Shortlist",
    description:
      "Save interesting players, add a status and note, and compare up to three shortlisted players side by side.",
    action: "Open Shortlist",
    href: "/shortlist",
  },
  {
    number: "06",
    icon: MessageSquareText,
    title: "Ask Scout Chat with evidence",
    description:
      "Ask in Thai or English, optionally select a team context, and inspect the source cards and generation-mode badge.",
    action: "Open Scout Chat",
    href: "/chat",
  },
];

const SCORE_BANDS = [
  { range: "78–100", label: "High Tactical Alignment", tone: "bg-emerald-400" },
  { range: "62–77", label: "Good Tactical Alignment", tone: "bg-blue-400" },
  { range: "48–61", label: "Moderate Tactical Alignment", tone: "bg-amber-400" },
  { range: "0–47", label: "Low Tactical Alignment", tone: "bg-red-400" },
];

const FAQ = [
  {
    question: "Does a high score predict transfer success?",
    answer:
      "No. It is a tactical scouting index for screening alignment from the available data, not a probability that a transfer will succeed.",
  },
  {
    question: "Why can Similarity be high when the radar does not overlap?",
    answer:
      "Learned Similarity V3 ranks with Core23 features, while the radar reduces the profile to eight explanatory axes. They describe different levels of detail.",
  },
  {
    question: "What does the budget include?",
    answer:
      "It is a ceiling on a dated estimated market value only. It does not include an actual transfer fee, wages, bonuses or total transfer cost.",
  },
  {
    question: "Where is my Shortlist stored?",
    answer:
      "It is stored in this browser on this device. It may be lost if site data is cleared or you switch browsers.",
  },
];

function SectionHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description: string;
}) {
  return (
    <div className="max-w-3xl">
      <p className="text-xs font-semibold uppercase tracking-[0.2em] text-blue-400">
        {eyebrow}
      </p>
      <h2 className="mt-2 text-2xl font-bold text-white">{title}</h2>
      <p className="mt-2 text-sm leading-6 text-slate-400">{description}</p>
    </div>
  );
}

export function EnglishGuideContent() {
  return (
    <div className="mx-auto max-w-7xl space-y-10 px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
      <section className="relative overflow-hidden rounded-2xl border border-blue-500/20 bg-[var(--card)] px-5 py-8 sm:px-8 lg:px-10 lg:py-10">
        <div
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(37,99,235,0.18),transparent_42%)]"
          aria-hidden="true"
        />
        <div className="relative grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-center">
          <div>
            <Badge className="border-blue-500/30 bg-blue-500/10 text-blue-300">
              <BookOpen className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              About five minutes
            </Badge>
            <h1 className="mt-4 max-w-3xl text-3xl font-bold tracking-tight text-white sm:text-4xl">
              Use ThaiBall to screen players with traceable evidence
            </h1>
            <p className="mt-4 max-w-3xl text-sm leading-7 text-slate-300 sm:text-base">
              This guide covers target-team and player selection, Tactical Alignment,
              similar alternatives within budget, Shortlist management and evidence-grounded Scout Chat.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href="/"
                className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-sm font-semibold text-white transition-colors hover:bg-blue-500"
              >
                Start analysis
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link
                href="/players"
                className="inline-flex h-10 items-center justify-center rounded-lg border border-[var(--card-border)] px-4 text-sm font-semibold text-slate-200 transition-colors hover:bg-white/5"
              >
                Browse players
              </Link>
            </div>
          </div>
          <div className="rounded-xl border border-[var(--card-border)] bg-[#0b1220]/80 p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">
              Core workflow
            </p>
            <div className="mt-4 space-y-3">
              {[
                "Target team + player",
                "Tactical Alignment + evidence",
                "Similar Players + budget",
                "Shortlist + Scout Chat",
              ].map((label, index) => (
                <div key={label} className="flex items-center gap-3">
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-blue-500/15 text-xs font-bold text-blue-300">
                    {index + 1}
                  </span>
                  <span className="text-sm text-slate-300">{label}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="Quick start"
          title="A complete scouting workflow"
          description="Follow these steps for one case, then change the team, player or budget whenever you need to explore another scenario."
        />
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {STEPS.map(({ number, icon: Icon, title, description, action, href }) => (
            <Card key={number} className="group flex h-full flex-col transition-colors hover:border-blue-500/30">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold tracking-[0.2em] text-blue-400">
                    STEP {number}
                  </span>
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-500/10 text-blue-300">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </span>
                </div>
                <CardTitle className="pt-3 text-base text-white">{title}</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                <p className="flex-1 text-sm leading-6 text-slate-400">{description}</p>
                <Link
                  href={href}
                  className="mt-5 inline-flex items-center gap-1.5 text-xs font-semibold text-blue-400 hover:text-blue-300"
                >
                  {action}
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="Read the evidence"
          title="Interpret each result correctly"
          description="Scores and charts answer different questions. Use them together rather than making a decision from one number."
        />
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-500/10 text-blue-300">
                  <Target className="h-5 w-5" aria-hidden="true" />
                </span>
                <div>
                  <CardTitle className="text-base text-white">Tactical Alignment</CardTitle>
                  <CardDescription>Headline score from 0 to 100</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm leading-6 text-slate-400">
                The system compares player percentiles with role thresholds for the selected team.
                Higher-priority dimensions have more influence. On the radar, blue represents the player
                and orange the requirement; blue above orange meets that threshold.
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {SCORE_BANDS.map((band) => (
                  <div
                    key={band.range}
                    className="flex items-center gap-2 rounded-lg border border-[var(--card-border)] bg-white/[0.02] px-3 py-2"
                  >
                    <span className={`h-2.5 w-2.5 rounded-full ${band.tone}`} />
                    <span className="text-xs font-semibold text-slate-200">{band.range}</span>
                    <span className="text-[11px] text-slate-500">{band.label}</span>
                  </div>
                ))}
              </div>
              <div className="rounded-lg border border-amber-500/20 bg-amber-500/[0.05] px-3 py-2 text-xs leading-5 text-amber-100/80">
                Role Quality, Sample Reliability and Data Confidence are supporting context.
                They are not included in Tactical Alignment.
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-violet-500/10 text-violet-300">
                  <Sparkles className="h-5 w-5" aria-hidden="true" />
                </span>
                <div>
                  <CardTitle className="text-base text-white">Learned Similarity V3</CardTitle>
                  <CardDescription>ML ranking and radar have different jobs</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-blue-500/20 bg-blue-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-blue-300">Core23 ML Similarity</p>
                  <p className="mt-1 text-xs leading-5 text-slate-400">
                    Uses 23 detailed features to rank nearby playing profiles.
                  </p>
                </div>
                <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-emerald-300">8-axis agreement</p>
                  <p className="mt-1 text-xs leading-5 text-slate-400">
                    Reduces the profile to eight axes for visual explanation.
                  </p>
                </div>
              </div>
              <p className="text-sm leading-6 text-slate-400">
                A player may rank highly even if the radar does not fully overlap.
                Similarity is neither “percent identical” nor a transfer-success probability.
              </p>
              <div className="flex gap-3 rounded-lg border border-[var(--card-border)] bg-white/[0.02] p-3">
                <BadgeEuro className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" aria-hidden="true" />
                <p className="text-xs leading-5 text-slate-400">
                  The EUR/THB budget filter is applied before Top-K without changing ML scores.
                  Values are dated estimates, not asking prices or total transfer costs.
                </p>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="AI transparency"
          title="Check how Scout Chat produced its answer"
          description="Scout Chat uses Structured RAG: retrieve evidence, ground the context, then generate an explanation."
        />
        <div className="grid gap-4 md:grid-cols-3">
          {[
            {
              icon: Database,
              title: "1. Retrieve",
              text: "Find relevant player, team and methodology records in the static research snapshot.",
              tone: "text-blue-300",
            },
            {
              icon: ClipboardCheck,
              title: "2. Ground",
              text: "Attach [S1], [S2] citations and source cards that can be checked after the answer.",
              tone: "text-violet-300",
            },
            {
              icon: Bot,
              title: "3. Generate",
              text: "Green means Generated by Gemini; amber means the deterministic local evidence fallback.",
              tone: "text-emerald-300",
            },
          ].map(({ icon: Icon, title, text, tone }) => (
            <Card key={title}>
              <CardHeader>
                <Icon className={`h-5 w-5 ${tone}`} aria-hidden="true" />
                <CardTitle className="pt-2 text-base text-white">{title}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm leading-6 text-slate-400">{text}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="Before deciding"
          title="Inputs not covered by this system"
          description="ThaiBall is a screening aid. Verify external information before making a real recruitment decision."
        />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            "Current injuries and physical condition",
            "Wages, bonuses and full contract terms",
            "Transfer availability and negotiations",
            "Future coaching decisions and tactical changes",
          ].map((item) => (
            <div
              key={item}
              className="flex gap-3 rounded-xl border border-[var(--card-border)] bg-[var(--card)] p-4"
            >
              <ShieldCheck className="h-4 w-4 shrink-0 text-amber-300" aria-hidden="true" />
              <span className="text-xs leading-5 text-slate-400">{item}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="FAQ"
          title="Frequently asked questions"
          description="Short answers to the points most likely to be misinterpreted."
        />
        <div className="grid gap-4 md:grid-cols-2">
          {FAQ.map((item) => (
            <Card key={item.question}>
              <CardHeader>
                <div className="flex items-start gap-3">
                  <CircleHelp className="mt-0.5 h-4 w-4 shrink-0 text-blue-300" aria-hidden="true" />
                  <CardTitle className="text-sm leading-5 text-white">{item.question}</CardTitle>
                </div>
              </CardHeader>
              <CardContent>
                <p className="text-sm leading-6 text-slate-400">{item.answer}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section className="flex flex-col items-start justify-between gap-5 rounded-2xl border border-blue-500/20 bg-blue-500/[0.05] p-6 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-5 w-5 text-emerald-300" aria-hidden="true" />
            <h2 className="text-lg font-bold text-white">Ready to begin</h2>
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-400">
            Start with one team and one player, then combine several pieces of evidence rather than relying on one score.
          </p>
        </div>
        <Link
          href="/"
          className="inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-sm font-semibold text-white transition-colors hover:bg-blue-500"
        >
          Go to Dashboard
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </section>
    </div>
  );
}
