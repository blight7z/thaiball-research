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
import { useLanguage } from "@/components/i18n";
import { EnglishGuideContent } from "./EnglishGuideContent";

const QUICK_STEPS = [
  {
    number: "01",
    icon: Crosshair,
    title: "เลือกทีมเป้าหมาย",
    description:
      "ไปที่ Dashboard แล้วเลือกทีมไทยลีกที่ต้องการเสริมทัพ ระบบจะใช้โปรไฟล์การเล่นและความต้องการตามบทบาทของทีมนั้น",
    action: "เปิด Dashboard",
    href: "/",
  },
  {
    number: "02",
    icon: UserRoundSearch,
    title: "เลือกนักเตะตัวรุก",
    description:
      "ค้นหาด้วยชื่อ หรือเลือกลีกและทีมปัจจุบัน รองรับ ST, CF, SS, AM, LW และ RW จากชุดข้อมูลที่มีอยู่",
    action: "ค้นหานักเตะ",
    href: "/players",
  },
  {
    number: "03",
    icon: BarChart3,
    title: "วิเคราะห์ Tactical Alignment",
    description:
      "กด Analyse Compatibility แล้วอ่านคะแนนหลัก พร้อม radar และตารางช่องว่างรายมิติ เพื่อดูว่าจุดใดผ่านหรือยังต่ำกว่าความต้องการ",
    action: "เริ่มวิเคราะห์",
    href: "/",
  },
  {
    number: "04",
    icon: Search,
    title: "หาผู้เล่นสไตล์ใกล้เคียง",
    description:
      "เปิด Similar Players เพื่อดูอันดับ Learned Similarity V3 แล้วกำหนดเพดานมูลค่าประเมินได้ทั้งบาทและยูโร",
    action: "ดู Player Pool",
    href: "/players",
  },
  {
    number: "05",
    icon: ListChecks,
    title: "บันทึกและเปรียบเทียบ Shortlist",
    description:
      "กด Shortlist ที่ผู้เล่นที่สนใจ เพิ่มสถานะและบันทึก แล้วเลือกได้สูงสุด 3 คนเพื่อเปรียบเทียบสถิติข้างกัน",
    action: "เปิด Shortlist",
    href: "/shortlist",
  },
  {
    number: "06",
    icon: MessageSquareText,
    title: "ถาม Scout Chat พร้อมหลักฐาน",
    description:
      "ถามเป็นภาษาไทยหรืออังกฤษ เลือกทีมประกอบได้ และตรวจ source cards กับป้ายว่า Gemini หรือ local evidence fallback เป็นผู้เรียบเรียงคำตอบ",
    action: "เปิด Scout Chat",
    href: "/chat",
  },
];

const SCORE_BANDS = [
  { range: "78–100", label: "ความเข้ากันเชิงแท็กติกสูง", tone: "bg-emerald-400" },
  { range: "62–77", label: "ความเข้ากันเชิงแท็กติกค่อนข้างดี", tone: "bg-blue-400" },
  { range: "48–61", label: "ความเข้ากันเชิงแท็กติกปานกลาง", tone: "bg-amber-400" },
  { range: "0–47", label: "ความเข้ากันเชิงแท็กติกต่ำ", tone: "bg-red-400" },
];

const FAQ = [
  {
    question: "คะแนนสูงหมายความว่าย้ายทีมแล้วจะสำเร็จหรือไม่?",
    answer:
      "ไม่ใช่ คะแนนเป็น tactical scouting index สำหรับช่วยคัดกรองความสอดคล้องจากข้อมูลที่มี ไม่ใช่ความน่าจะเป็นของความสำเร็จหลังย้ายทีม",
  },
  {
    question: "ทำไมคะแนน Similarity สูง แต่เส้น Radar ไม่ทับกัน?",
    answer:
      "Learned Similarity V3 จัดอันดับจากฟีเจอร์ Core23 ส่วน Radar ย่อเหลือ 8 แกนเพื่ออธิบายภาพรวม จึงเป็นหลักฐานคนละระดับและไม่จำเป็นต้องให้คะแนนเท่ากัน",
  },
  {
    question: "งบประมาณรวมอะไรบ้าง?",
    answer:
      "เป็นเพดานมูลค่าตลาดโดยประมาณจาก snapshot เท่านั้น ไม่ใช่ราคาขายจริง ค่าเหนื่อย โบนัส หรือค่าใช้จ่ายรวมของการย้ายทีม ผู้เล่นที่ไม่มีราคาจะถูกตัดออกเมื่อเปิดตัวกรองงบ",
  },
  {
    question: "Shortlist ถูกเก็บไว้ที่ไหน?",
    answer:
      "เก็บในเบราว์เซอร์ของอุปกรณ์ที่ใช้งาน จึงไม่ใช่บัญชีออนไลน์และอาจหายเมื่อผู้ใช้ล้างข้อมูลเว็บไซต์หรือเปลี่ยนเบราว์เซอร์",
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

export default function GuidePage() {
  const { language } = useLanguage();

  if (language === "en") {
    return <EnglishGuideContent />;
  }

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
              คู่มือใช้งานประมาณ 5 นาที
            </Badge>
            <h1 className="mt-4 max-w-3xl text-3xl font-bold tracking-tight text-white sm:text-4xl">
              เริ่มใช้ ThaiBall เพื่อคัดกรองนักเตะอย่างมีหลักฐาน
            </h1>
            <p className="mt-4 max-w-3xl text-sm leading-7 text-slate-300 sm:text-base">
              คู่มือนี้พาไปตั้งแต่เลือกทีมและนักเตะ อ่านคะแนน Tactical Alignment
              หาตัวเลือกที่มีสไตล์ใกล้เคียงภายในงบ ไปจนถึงถาม Scout Chat
              โดยไม่ตีความคะแนนเกินกว่าข้อมูลที่ระบบรองรับ
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href="/"
                className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-sm font-semibold text-white transition-colors hover:bg-blue-500"
              >
                เริ่มวิเคราะห์
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link
                href="/players"
                className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--card-border)] px-4 text-sm font-semibold text-slate-200 transition-colors hover:bg-white/5"
              >
                สำรวจนักเตะ
              </Link>
            </div>
          </div>

          <div className="rounded-xl border border-[var(--card-border)] bg-[#0b1220]/80 p-5">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">
              ขั้นตอนหลัก
            </p>
            <div className="mt-4 space-y-3">
              {[
                "ทีมเป้าหมาย + นักเตะ",
                "Tactical Alignment + หลักฐาน",
                "Similar Players + Budget",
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
          eyebrow="เริ่มใช้งาน"
          title="ขั้นตอนใช้งานตั้งแต่ต้นจนจบ"
          description="ทำตามลำดับนี้สำหรับการสเกาต์หนึ่งกรณี แต่สามารถย้อนกลับไปเปลี่ยนทีม นักเตะ หรืองบประมาณได้ตลอด"
        />
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {QUICK_STEPS.map(({ number, icon: Icon, title, description, action, href }) => (
            <Card key={number} className="group flex h-full flex-col transition-colors hover:border-blue-500/30">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold tracking-[0.2em] text-blue-400">
                    ขั้นตอน {number}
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
          eyebrow="อ่านหลักฐาน"
          title="อ่านผลวิเคราะห์ให้ถูกความหมาย"
          description="คะแนนและกราฟแต่ละส่วนตอบคนละคำถาม การแยกความหมายให้ถูกช่วยลดการตัดสินใจจากตัวเลขเดียว"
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
                  <CardDescription>คะแนนหลัก 0–100</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm leading-6 text-slate-400">
                เปรียบเทียบ percentile ของนักเตะกับ threshold ตามบทบาทที่ทีมต้องการ
                โดยมิติสำคัญมีผลมากกว่า Radar ใช้สีน้ำเงินแทนนักเตะและสีส้มแทน threshold
                เส้นไม่จำเป็นต้องทับกัน—สีน้ำเงินสูงกว่าสีส้มหมายถึงผ่านความต้องการมิตินั้น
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
                Role Quality, Sample Reliability และ Data Confidence เป็นข้อมูลประกอบแยก
                ไม่ได้ถูกรวมเข้าในคะแนน Tactical Alignment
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
                  <CardDescription>ML ranking และ Radar คนละหน้าที่</CardDescription>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-blue-500/20 bg-blue-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-blue-300">Core23 ML Similarity</p>
                  <p className="mt-1 text-xs leading-5 text-slate-400">
                    ใช้ฟีเจอร์ละเอียด 23 ตัวเพื่อจัดอันดับผู้เล่นที่ใกล้เคียง
                  </p>
                </div>
                <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/[0.05] p-3">
                  <p className="text-xs font-semibold text-emerald-300">8-axis agreement</p>
                  <p className="mt-1 text-xs leading-5 text-slate-400">
                    ย่อเป็น 8 มิติเพื่ออธิบายรูปทรงและช่องว่างที่มองเห็น
                  </p>
                </div>
              </div>
              <p className="text-sm leading-6 text-slate-400">
                ผู้เล่นอาจได้อันดับ ML สูงแม้ Radar ไม่ทับกันทั้งหมด เพราะ Core23
                มีรายละเอียดมากกว่า คะแนนนี้เป็น similarity index ไม่ใช่เปอร์เซ็นต์ว่า
                “เหมือนกันทุกด้าน” และไม่ใช่โอกาสสำเร็จของการย้ายทีม
              </p>
              <div className="flex gap-3 rounded-lg border border-[var(--card-border)] bg-white/[0.02] p-3">
                <BadgeEuro className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" aria-hidden="true" />
                <p className="text-xs leading-5 text-slate-400">
                  ตัวกรองงบรองรับ EUR/THB และกรองก่อน Top-K โดยไม่เปลี่ยนคะแนน ML
                  ราคาเป็น dated estimate ไม่ใช่ราคาซื้อขายจริงหรือค่าใช้จ่ายรวม
                </p>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="ความโปร่งใสของ AI"
          title="ตรวจสอบว่า Scout Chat ตอบจากอะไร"
          description="Scout Chat เป็น Structured RAG: ระบบค้นหลักฐานและคำนวณค่าก่อนให้ตัวสร้างคำตอบเรียบเรียง"
        />
        <div className="grid gap-4 md:grid-cols-3">
          <Card>
            <CardHeader>
              <Database className="h-5 w-5 text-blue-300" aria-hidden="true" />
              <CardTitle className="pt-2 text-base text-white">1. ค้นหลักฐาน (Retrieve)</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm leading-6 text-slate-400">
                ค้นข้อมูลนักเตะ ทีม และ methodology ที่เกี่ยวข้องจาก static research snapshot
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <ClipboardCheck className="h-5 w-5 text-violet-300" aria-hidden="true" />
              <CardTitle className="pt-2 text-base text-white">2. ผูกคำตอบกับหลักฐาน (Ground)</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm leading-6 text-slate-400">
                แนบหลักฐานเป็น [S1], [S2] และ source cards เพื่อให้ตรวจย้อนกลับได้
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <Bot className="h-5 w-5 text-emerald-300" aria-hidden="true" />
              <CardTitle className="pt-2 text-base text-white">3. เรียบเรียงคำตอบ (Generate)</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm leading-6 text-slate-400">
                ป้ายสีเขียวคือ Generated by Gemini ส่วนป้ายสีเหลืองคือคำตอบสำรองจากหลักฐานในระบบ
              </p>
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="space-y-6">
        <SectionHeading
          eyebrow="ก่อนตัดสินใจ"
          title="สิ่งที่ระบบไม่ได้นำมาคำนวณ"
          description="ThaiBall เป็นเครื่องมือช่วยคัดกรอง ผู้ใช้ควรตรวจสอบข้อมูลภายนอกเพิ่มเติมก่อนตัดสินใจจริง"
        />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            "อาการบาดเจ็บและความฟิตล่าสุด",
            "ค่าเหนื่อย โบนัส และรายละเอียดสัญญา",
            "ความพร้อมย้ายทีมและการเจรจา",
            "การตัดสินใจของโค้ชและแผนในอนาคต",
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
          eyebrow="คำถามที่พบบ่อย"
          title="คำถามที่พบบ่อย"
          description="คำตอบสั้น ๆ สำหรับประเด็นที่อาจทำให้ตีความระบบผิด"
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
            <h2 className="text-lg font-bold text-white">พร้อมเริ่มวิเคราะห์แล้ว</h2>
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-400">
            เริ่มด้วยทีมและนักเตะหนึ่งคน แล้วใช้ผลลัพธ์หลายส่วนประกอบกันแทนการตัดสินจากคะแนนเดียว
          </p>
        </div>
        <Link
          href="/"
          className="inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-sm font-semibold text-white transition-colors hover:bg-blue-500"
        >
          ไปที่หน้าหลัก
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </section>
    </div>
  );
}
