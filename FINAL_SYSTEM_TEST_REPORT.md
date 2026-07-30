# Final Release Verification Report

วันที่ตรวจระบบอัตโนมัติรอบสุดท้าย: **30 กรกฎาคม 2026**

หลักฐาน UI smoke test เดิม: **23 กรกฎาคม 2026**
ขอบเขตส่งจริง: **Tactical Requirement Fit + Learned Similarity V3 + Scout Chat RAG V1.2**

## สรุปผล

**ผ่าน (PASS) — ไม่พบข้อผิดพลาดระดับ blocking ในขอบเขตส่งจริง**

ระบบพร้อมสร้าง Git commit/tag และ deploy เวอร์ชันสอบ อย่างไรก็ตาม ผลนี้เป็นการตรวจสอบเชิงเทคนิคของระบบ ไม่ใช่ผล usability test หรือการรับรองความถูกต้องเชิงฟุตบอลโดยผู้เชี่ยวชาญ

## 1. Automated checks

| รายการ | ผล |
|---|---:|
| Python unit/integration/evaluation contract tests | **124/124 ผ่าน** |
| TypeScript type check | **ผ่าน** |
| ESLint | **ผ่าน** |
| Next.js production build | **ผ่าน** |
| Next.js page generation | **10/10 สำเร็จ** |

คำสั่งที่ใช้ทำซ้ำ:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

cd web
npm exec tsc -- --noEmit --incremental false
npm run lint
npm run build
```

## 2. Backend และ API contract

| จุดตรวจ | ผล |
|---|---|
| `GET /ready` | HTTP 200, `status=ready` |
| Player data | โหลดสำเร็จ **2,571 คน** |
| Team data | โหลดสำเร็จ **16 ทีม** |
| Learned Similarity V3 artifact | โหลดสำเร็จ |
| Public OpenAPI | 21 paths |
| Outcome/experimental paths ใน OpenAPI | **ไม่พบ** `/predict`, `/compare`, `/recommendations` หรือ `/experimental` |

ตรวจสัญญา API ด้วยกรณี **Bissoli × Buriram United**:

- Tactical Alignment = **81.3/100**
- Headline score = `tactical_requirement_fit`
- Engine version = `attacker-fit-v3.1-tactical-only`
- response ไม่มี `ml_experiment` หรือ `ml_predictions`
- Similarity ใช้ `attacker-similarity-v3`
- `learned_model_active=true`
- ผลลัพธ์ที่ตรวจ 5 รายการใช้ `scoring_method=learned-v3`
- Tactical Alignment report ระบุชัดว่าเป็น scouting index ไม่ใช่ success probability

## 3. Scout Chat RAG

ทดสอบคำถาม:

> Why does Bissoli fit Buriram United? Use the available evidence.

ผลทดสอบ streaming:

- HTTP 200 และ `content-type: text/event-stream`
- ส่ง source metadata ก่อนคำตอบ
- คำตอบมี source citation เช่น `[S1]`
- ปิด stream ด้วย `[DONE]`
- live smoke test ใช้เวลาประมาณ **3.96 วินาที**
- deterministic local fallback ยังตอบจาก evidence ได้เมื่อ Gemini ใช้งานไม่ได้
- stream ระบุโหมดการสร้างคำตอบเป็น `gemini` หรือ `local_evidence_fallback` อย่างชัดเจน โดยไม่เปิดเผย API key

พบและแก้ entity-matching false positive: คำทั่วไปว่า `evidence` เคยถูกจับเป็นชื่อนักเตะ **Evidence Makgopa** หลังแก้แล้วคำถามข้างต้นดึงเฉพาะ Bissoli, Buriram United และ methodology ที่เกี่ยวข้อง พร้อมเพิ่ม regression test ป้องกันปัญหากลับมาอีก

### 3.1 ชุดประเมิน RAG 30 ข้อ

สร้างชุดคำถามคงที่ 30 ข้อ แบ่งเป็นข้อมูลผู้เล่น/ทีม, สถิติ,
Similarity ranking, งบประมาณ EUR/THB, ภาษาไทย/คำถามต่อเนื่อง
และคำถามที่หลักฐานไม่เพียงพอ โดย freeze gold answer ก่อนรันระบบ

- Benchmark model ที่กำหนด: **Gemini 3.5 Flash-Lite**
- Gemini และ local fallback ใช้ output/run identity แยกกัน
- Resume จะถูกปฏิเสธเมื่อโมเดล ข้อมูล คำถาม ลำดับ หรือ source code ต่างกัน
- คำตอบและ audit ผูกกันด้วย SHA-256 ของ answer, retrieval และ case input
- ใช้ลำดับ seeded category round-robin เพื่อลดอคติของ partial run

ผลจาก Gemini 2.5 Flash เดิมไม่นำมาปนกับ benchmark ใหม่ ผล FINAL ใช้
**Gemini 3.5 Flash-Lite ครบ 30/30 ข้อ**, RAG `scout-rag-v1.2`,
ไม่มี fallback ปะปน และ claim audit ผ่าน cryptographic binding ทั้ง 30 ข้อ

| ตัวชี้วัด | ผล |
|---|---:|
| Semantic task completion | **29/30 = 96.67%** |
| Answer Success Rate แบบ strict | **13/30 = 43.33%** |
| Factual Accuracy | **340/347 = 97.98%** |
| Claim-level Citation Grounding Precision | **310/320 = 96.88%** |
| Citation Coverage | **320/347 = 92.22%** |
| Unsupported/Hallucination Rate | **7/347 = 2.02%** |

Strict ASR ต่ำกว่า semantic completion เพราะไม่ผ่านทันทีเมื่อคำตอบขาด
citation บาง claim หรือใช้ถ้อยคำที่แรงกว่าหลักฐาน เช่นคำว่า
“แตกต่างอย่างมีนัยสำคัญ” โดยไม่มี statistical significance test
ผลนี้เป็น evidence audit ไม่ใช่ expert-labelled football validation
และไม่ใช่ usability test

## 4. End-to-end UI

| เส้นทาง/งาน | ผล |
|---|---|
| Dashboard: เลือก Buriram + Bissoli แล้ววิเคราะห์ | ผ่าน |
| Overview และ score components | ผ่าน |
| Player Profile และ full-season statistics | ผ่าน |
| Tactical Fit: radar 8 แกนและตาราง requirement | ผ่าน |
| Similar Players: Learned V3, radar อธิบาย 8 แกน และกรองงบสูงสุด EUR/THB | ผ่าน |
| Report: deterministic compatibility explanation | ผ่าน |
| Players: ค้นหา รายการ และหน้ารายละเอียด | ผ่าน |
| Teams: รายการ 16 ทีม โลโก้ และหน้ารายละเอียด Buriram | ผ่าน |
| Shortlist: เพิ่ม/ลบและแก้ note/status | ผ่าน |
| Scout Chat: ส่งคำถาม, stream คำตอบ, แสดง sources | ผ่าน |
| Experimental ML tab และ EPL Outlook navigation | **ไม่แสดง** |

ข้อมูลทดสอบ shortlist ถูกล้างออกหลังจบการทดสอบ จึงไม่ทิ้ง state จำลองไว้ในเครื่องผู้ใช้

## 5. Responsive และ browser logs

ทดสอบที่ viewport **390 × 844 px**:

- Dashboard, Teams, Player detail และ Scout Chat ไม่มี horizontal overflow
- navigation และช่องพิมพ์ Chat ยังใช้งานได้
- โลโก้ทีมโหลดครบในการทดสอบ
- fresh browser retest ของ Tactical Fit และ Similar Players ไม่พบ console warning/error

ขณะทดสอบพบ warning จากกราฟ Recharts เรื่องขนาดเริ่มต้นติดลบ และแก้ด้วย explicit initial dimensions กับ `min-width: 0` แล้ว ผล retest ไม่พบ warning เดิม

## 6. จุดที่แก้ระหว่าง Step 3

1. กำหนดคะแนนหลักเป็น **Tactical Requirement Fit เพียงค่าเดียว** และแสดง Role Quality, Sample Reliability กับ Data Confidence แยกจากคะแนน
2. ปรับข้อความจากคำว่า model/prediction ให้ตรงขอบเขตเป็น **tactical scouting index/analysis**
3. แก้ initial sizing ของ Tactical Fit radar และ Similar Players radar
4. แก้ RAG player entity matching ไม่ให้คำทั่วไปชนกับชื่อผู้เล่น
5. ปิด public outcome experiment และเพิ่ม regression test ของ tactical-only contract
6. เพิ่ม generation-mode contract ของ Scout Chat เพื่อแยก `Generated by Gemini` ออกจาก `Local evidence fallback`
7. เพิ่ม budget-filter contract ของ Similar Players: กรองก่อน Top-K, ใช้งบสูงสุด EUR/THB, ไม่เปลี่ยนคะแนนหรืออันดับ V3 และไม่นับผู้เล่นที่ไม่มีราคาเป็นผู้เล่นราคาศูนย์
8. ชุดทดสอบรอบสุดท้ายพบ **124 tests และผ่านครบ 124 รายการ**
   ครอบคลุม Compatibility,
   Similarity, RAG retrieval/generation mode, งบประมาณ EUR/THB,
   bilingual reports, API contracts, deployment readiness
   และสัญญาของชุดประเมิน RAG 30 ข้อ

## 7. ข้อจำกัดที่ยังต้องระบุ

- การทดสอบ UI รอบนี้ใช้ Chromium ใน Codex browser เป็นหลัก ยังไม่ใช่ cross-browser matrix
- Gemini เป็น external service จึงขึ้นกับ API key และ network แต่ระบบมี deterministic evidence-grounded fallback
- Tactical Requirement Fit เป็น explainable decision-support index ไม่ใช่โมเดลทำนายความสำเร็จหลังย้ายทีม
- Similarity V3 วัดความคล้ายเชิงสถิติ ไม่ได้รับรองคุณภาพ ราคา หรือความสำเร็จของการย้ายทีม
- ข้อมูลเป็น static research snapshot; ก่อน deploy สาธารณะต้องยืนยันสิทธิ์ข้อมูลและโลโก้
- Usability test 5–8 คนเป็นงานคนละส่วนกับ system test นี้ และยังต้องทำในขั้นถัดไปตามแผน

## Release verdict

**ผ่าน Final Release Verification และพร้อม freeze เวอร์ชันด้วย Git commit/tag**

Usability evaluation เป็นงานประเมินแยกจาก technical release verification และยังไม่รวมอยู่ในชุดทดสอบ 124 รายการนี้ ก่อนนำไปใช้เชิงพาณิชย์ต้องยืนยันสิทธิ์ข้อมูลและโลโก้หรือเปลี่ยนไปใช้ผู้ให้บริการข้อมูลที่มีใบอนุญาตเหมาะสม
