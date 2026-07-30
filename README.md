# ThaiBall

ระบบสนับสนุนการจัดหานักเตะและการวิเคราะห์สำหรับไทยลีกด้วยแมชชีนเลิร์นนิง

Repository: [blight7z/thaiball-research](https://github.com/blight7z/thaiball-research)

ThaiBall เป็นระบบสนับสนุนการตัดสินใจสำหรับการสเกาต์นักฟุตบอลตัวรุก โดยมีองค์ประกอบหลัก 3 ส่วน:

1. **Tactical Alignment** - ประเมินความสอดคล้องเชิงแท็กติกระหว่างโปรไฟล์นักเตะกับความต้องการของทีม
2. **Learned Similarity V3** - ใช้แมชชีนเลิร์นนิงค้นหาและจัดอันดับนักเตะที่มีรูปแบบการเล่นใกล้เคียงกัน
3. **Scout Chat RAG** - ตอบคำถามจากหลักฐานของนักเตะ ทีม Tactical Alignment และ Similarity พร้อมแสดงแหล่งอ้างอิง

หน้าเว็บรองรับภาษาไทยและอังกฤษผ่านปุ่ม `TH / EN` โดยจำภาษาที่เลือกไว้ในเบราว์เซอร์ รายงาน Compatibility, Scouting Report และ Team Tactical Summary จะตอบตามภาษาของหน้าจอ ส่วนหน้า `/guide` อธิบายขั้นตอนใช้งานและข้อจำกัดของคะแนนตั้งแต่ต้นจนจบ

โมเดลทำนายผลงานหลังย้ายทีมไม่อยู่ในขอบเขตหลักของงานวิจัยและถูกปิดในระบบสาธิต ขอบเขตฉบับส่งจริงระบุไว้ใน [FINAL_RESEARCH_SCOPE.md](FINAL_RESEARCH_SCOPE.md)

> คะแนนของระบบเป็น scouting index สำหรับช่วยคัดกรองและอธิบายข้อมูล ไม่ใช่ความน่าจะเป็นของความสำเร็จหลังย้ายทีม และไม่ใช้แทนการดูวิดีโอ การตรวจร่างกาย หรือการตัดสินใจของผู้เชี่ยวชาญ

## ระบบหลัก

| ส่วน | วิธีการ | สถานะ |
|---|---|---|
| Tactical Requirement Fit V3.1 | Rule-based tactical alignment จาก percentile 8 แกน | ใช้งานหลัก |
| Learned Similarity V3 | Logistic Regression จาก absolute Core23 differences | ใช้งานหลัก |
| Scout Chat RAG V1.2 | Structured retrieval + evidence-grounded explanation | ใช้งานหลัก |

## Tactical Requirement Fit V3.1

ระบบแปลงสถิตินักเตะเป็น percentile ภายในกลุ่มตำแหน่งตัวรุกที่เข้ากันได้ ได้แก่ ST, SS, AM, LW และ RW จากนั้นสรุปเป็น 8 แกน:

- Finishing
- Shooting
- Creativity
- Passing
- Progression
- Dribbling
- Box Presence
- Pressing

แต่ละแกนเปรียบเทียบ `player_percentile` กับ `team_requirement` โดยลงโทษเฉพาะส่วนที่นักเตะต่ำกว่าความต้องการของทีม:

```text
axis_fit = clamp(
    100 - 1.6 * max(team_requirement - player_percentile, 0),
    0,
    100
)

role_style_fit = weighted_mean(axis_fit, team_demand_weights)
team_need_fit  = weighted_mean(axis_fit, team_need_weights)

tactical_requirement_fit =
    0.70 * role_style_fit +
    0.30 * team_need_fit

compatibility_score = tactical_requirement_fit
```

คะแนนหลักใช้ Tactical Requirement Fit เพียงค่าเดียวและไม่รวม Role Quality การใช้งานปัจจุบันตรงกับ implementation version `attacker-fit-v3.1-tactical-only`:

| ค่า | รวมในคะแนนหลักหรือไม่ |
|---|---|
| Tactical Requirement Fit | รวม 100% |
| Role Quality | ไม่รวม แสดงเป็นข้อมูลประกอบ |
| Sample Reliability | ไม่รวม แสดงความน่าเชื่อถือของขนาดตัวอย่าง |
| Data Confidence | ไม่รวม แสดงความครบถ้วนของข้อมูล |
| Current Squad Context | ไม่รวม แสดงบริบทผู้เล่นตัวรุกที่พบใน snapshot |

ผลลัพธ์ใช้คำว่า `High`, `Good`, `Moderate` หรือ `Low Tactical Alignment` และแสดง radar กับตาราง Dimension Alignment เพื่ออธิบายที่มาของคะแนน

ข้อจำกัดสำคัญคือ team requirement เป็น proxy จากสถิติทีมและการเปรียบเทียบภายในลีก ระบบยังไม่มีข้อมูล formation, การเปลี่ยนผู้จัดการทีม, การบาดเจ็บ และ event-level progressive pass/carry ที่ตรวจสอบตามเวลาได้

## Learned Similarity V3

Similarity V3 เป็นโมเดล Logistic Regression สำหรับจัดอันดับความคล้ายคลึงของผู้เล่น โดยใช้:

- ฟีเจอร์ Core23 ที่ normalize ภายในลีก ฤดูกาล และกลุ่มตำแหน่ง
- absolute difference ของฟีเจอร์ผู้เล่นสองคนเป็น input
- positive pair จากผู้เล่นคนเดิมในฤดูกาลถัดไป
- role-matched proxy negative จากผู้เล่นคนอื่นในปีและตำแหน่งเดียวกัน
- player-disjoint validation, temporal test และ strict unseen-player test

ผลประเมินที่บันทึกใน model artifact:

- Temporal Recall@10: **51.91%**
- Temporal MRR: **0.2969**
- Strict unseen-player Recall@10: **54.78%**
- Strict unseen-player MRR: **0.3586**

ระบบ live ใช้ V3 เป็นตัวจัดอันดับหลัก ส่วน V2.1 ใช้สำหรับ radar และเป็น fallback เมื่อ target หรือ candidate มีฟีเจอร์ Core23 ที่ใช้ได้ไม่ถึง 19 ตัว

คะแนนนี้เป็น learned similarity index ไม่ใช่ probability ของความสำเร็จ การย้ายทีม หรือผลตอบแทนทางการเงิน

หน้าผลลัพธ์แยกความหมายของคะแนนให้ชัดเจน:

- `Core23 ML Similarity` คือคะแนนจัดอันดับจากโมเดล V3
- `8-axis visual agreement` ใช้อธิบายความเหมือน/ต่างบน radar เท่านั้น จึงไม่จำเป็นต้องเท่ากับคะแนน V3
- ตัวกรองงบเป็น **เพดานค่าตัวโดยประมาณ** เลือกได้ทั้ง EUR และ THB โดยกรองก่อน Top-K และคงลำดับ V3 เดิม
- ผู้เล่นที่ไม่มีข้อมูลค่าตัวจะถูกตัดออกเมื่อเปิดตัวกรองงบ ไม่ถือว่ามีราคาเป็นศูนย์
- ราคาเป็น dated estimate ไม่ใช่ค่าธรรมเนียมซื้อขายจริง ค่าเหนื่อย หรือ total transfer budget

## Scout Chat RAG V1.2

V1.1 เพิ่มตัวระบุชื่อนักเตะแบบหลายภาษา โดยใช้ชื่อเต็มและชื่อเรียกจาก
`api/data/player_aliases.json` ก่อนค้นด้วย token ที่ไม่กำกวม คำถามปัจจุบันมี
ลำดับความสำคัญเหนือประวัติแชต และระบบจะย้อนดูชื่อจากข้อความก่อนหน้าเฉพาะ
คำถามต่อเนื่อง เช่น “แล้วเขาอยู่ทีมอะไร” เพื่อลดหลักฐานผิดคน

Scout Chat ใช้ Structured RAG ตามลำดับดังนี้:

1. ตรวจจับผู้เล่น ทีม ตำแหน่ง และเงื่อนไขจากคำถามภาษาไทยหรืออังกฤษ
2. ดึงข้อมูลจาก static research snapshot
3. คำนวณ Tactical Alignment หรือ Similarity ด้วยโค้ดของระบบ
4. ส่งเฉพาะ evidence records ที่มี source ID ให้ Gemini อธิบาย
5. แสดง citation เช่น `[S1]` และ source cards ที่ตรวจสอบย้อนกลับได้

หน้าเว็บแสดงสถานะของทุกคำตอบอย่างชัดเจนเป็น `Generated by Gemini · <model>` หรือ `Local evidence fallback` หากไม่ได้ตั้งค่า key, provider ใช้งานไม่ได้ หรือโควตาหมด ระบบยังตอบจากหลักฐานด้วย deterministic local fallback โดยไม่แอบอ้างว่าเป็นคำตอบจาก Gemini

V1.2 เพิ่มการอ่านเพดานงบประมาณที่ระบุสกุลเงินชัดเจน เช่น `€1m`,
`1 ล้านยูโร` หรือ `38 ล้านบาท` และกรอง candidate ก่อนจัด Top-K
ตัวเลขอายุ ฤดูกาล หรือจำนวนผู้เล่นที่ไม่ได้ระบุ EUR/THB จะไม่ถูกตีความเป็นงบ

ชั้น retrieval แยก **ยอดรวมใน season snapshot** ออกจาก **อัตราต่อ 90 นาที**
โดยตรง คำถามอย่าง “ยิงไปกี่ลูกแล้ว” ใช้ `before_goals` ส่วนคำถามที่ระบุ
`G/90`, `/90` หรือ “ต่อ 90 นาที” จึงใช้ `before_goals_per90` หลักฐานของ
ผู้เล่นยังระบุประตูรวม แอสซิสต์รวม นัด ตัวจริง และนาทีแยกจากค่า G/90/A/90
หากไม่มีค่าที่ถาม ระบบต้องแจ้งว่าไม่มีข้อมูลและห้ามคำนวณยอดรวมย้อนจาก
อัตราต่อ 90 นาที ค่าเหล่านี้เป็นข้อมูลของลีก/ฤดูกาลที่แสดง ไม่ใช่ยอดตลอดอาชีพ

### การประเมิน Scout Chat

ชุดคำถามคงที่อยู่ที่ [evaluation/scout_chat_30.json](evaluation/scout_chat_30.json)
จำนวน 30 ข้อ แบ่งเป็น 6 หมวด หมวดละ 5 ข้อ ครอบคลุมข้อมูลผู้เล่น/ทีม,
สถิติ, Similarity, งบประมาณ, ภาษาไทย/คำถามต่อเนื่อง และกรณีหลักฐานไม่พอ

ผล benchmark ที่เผยแพร่ล่าสุดจาก frozen run ณ commit `395ad31a`:

- รัน **Gemini 3.5 Flash-Lite ครบ 30/30 ข้อ** โดยไม่มี fallback ปะปน
- runner ผูกผลกับโหมด โมเดล RAG version, snapshot, question hash,
  ลำดับประเมิน และ code manifest
- evidence audit ตรวจครบ **347 atomic claims** และ binding ผ่าน 30/30 ข้อ
- ชุด Gemini 2.5 Flash เดิมถูกแยกเป็น local backup และไม่นำมาปน
- local fallback ใช้เป็น diagnostic แยกและไม่อยู่ในตัวหารของ Gemini

| ตัวชี้วัด | ผล |
|---|---:|
| Semantic task completion | **29/30 = 96.67%** |
| Answer Success Rate แบบ strict | **13/30 = 43.33%** |
| Factual Accuracy | **340/347 = 97.98%** |
| Claim-level Citation Grounding Precision | **310/320 = 96.88%** |
| Citation Coverage | **320/347 = 92.22%** |
| Unsupported/Hallucination Rate | **7/347 = 2.02%** |

เกณฑ์ strict ลงโทษทั้งคำตอบที่ไม่ครบ ข้อความที่ไม่มี citation และถ้อยคำที่
สรุปเกินหลักฐาน จึงไม่ควรตีความแทน semantic completion หรือ factual
accuracy รายละเอียดนิยาม วิธีรันซ้ำ และข้อจำกัดอยู่ใน
[evaluation/README.md](evaluation/README.md) และ
[RAG_EVALUATION_FINAL.md](evaluation/results/RAG_EVALUATION_FINAL.md)

ชุด 30 ข้อข้างต้นเป็น benchmark ที่ freeze ไว้ก่อนเพิ่ม regression ของคำถาม
ยอดรวมเทียบกับต่อ 90 นาที จึงไม่แก้ gold เดิมย้อนหลัง ตัวแก้ดังกล่าวตรวจด้วย
unit/integration tests แยกต่างหาก และต้องสร้าง benchmark รุ่นใหม่หากต้องการ
รายงานผล Gemini หลังเปลี่ยนพฤติกรรมนี้เป็นตัวเลขอย่างเป็นทางการ

## ข้อมูล Runtime

Backend ใช้ข้อมูลจากไฟล์ที่ versioned ใน repository:

| ไฟล์ | เนื้อหา |
|---|---|
| `api/data/players.json` | นักเตะตัวรุก 2,571 คน จาก 26 ลีก |
| `api/data/teams.json` | ทีมเป้าหมายไทยลีก 16 ทีม |
| `api/models/model_learned_similarity_v3.json` | โมเดลและ metadata ของ Similarity V3 |

ไฟล์ `players.json` เป็นชุดเต็มที่ใช้จริง ไม่ใช่ชุดตัวอย่าง ข้อมูลใน `RawData` ใช้สำหรับกระบวนการเก็บและสร้างข้อมูลเท่านั้น และไม่ถูกคัดลอกเข้า backend image ตอน deploy

ระบบใช้ static research snapshot และไม่รัน scraper บน Render

## โครงสร้าง Repository

```text
thaiball-research/
├── api/                         FastAPI และ runtime inference
│   ├── data/                    players.json และ teams.json
│   ├── ml/                      Compatibility, Similarity และ RAG logic
│   ├── models/                  Learned Similarity V3 artifact
│   └── routers/                 API routes
├── web/                         Next.js 16 และ React 19
├── Clean/                       data cleaning, training และ validation
├── scripts/                     backend snapshot build utilities
├── RawData/                     source collectors ที่คัดไว้เพื่อ reproducibility
├── tests/                       automated API และ model contract tests
├── Dockerfile                   backend container
└── render.yaml                 Render Blueprint สำหรับ backend และ frontend
```

ไฟล์ข้อมูลดิบ cache, generated outputs, virtual environments, `node_modules` และ `.next` ไม่ควรถูก commit

## เริ่มใช้งานในเครื่อง

Clone repository:

```powershell
git clone https://github.com/blight7z/thaiball-research.git
cd thaiball-research
```

สร้าง Python virtual environment และติดตั้ง backend:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --port 3001
```

เปิดอีก terminal แล้วรัน frontend:

```powershell
cd web
npm ci
npm run dev
```

เปิด `http://localhost:3000`

การพัฒนาในเครื่องใช้ Webpack เพื่อความเสถียรบน Windows หาก development
cache มีปัญหา ให้ลบเฉพาะโฟลเดอร์ `web/.next` แล้วรัน `npm run dev` ใหม่

ค่า environment variables ดูได้จาก [.env.example](.env.example) ห้าม commit API key หรือไฟล์ `.env` ที่มี secret

## ตรวจสอบระบบ

Backend tests:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-research.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

ผลของ release checkout ที่รวมตัวแก้ stat intent: **132/132 tests ผ่าน**

Frontend checks:

```powershell
cd web
npm exec tsc -- --noEmit
npm run lint
npm run build
```

## Deploy ด้วย Render

ไฟล์ [render.yaml](render.yaml) สร้าง 2 services:

- `thaiball-public-api-blight7z` - FastAPI backend แบบ Docker
- `thaiball-public-demo` - Next.js frontend

ขั้นตอน:

1. เปิด Render Dashboard และเลือก **New > Blueprint**
2. เชื่อม repository `blight7z/thaiball-research`
3. เลือก branch `main`
4. ใส่ `GOOGLE_API_KEY` และ `GEMINI_MODEL` ที่ **backend service `thaiball-public-api-blight7z` เท่านั้น** โดยไม่ใส่ secret ลง Git
5. กด Apply และรอให้ทั้งสอง services แสดงสถานะ Deploy succeeded
6. ตรวจ `GET /ready` ของ backend ว่า `checks.gemini_configured=true`, ตรวจ `/health` ของ frontend และส่งคำถามใน Scout Chat เพื่อตรวจป้าย generation mode

เมื่อเปิด Auto-Deploy การ push หรือ merge เข้า branch `main` จะทำให้ Render deploy เวอร์ชันใหม่อัตโนมัติ รายละเอียดเพิ่มเติมอยู่ใน [DEPLOYMENT.md](DEPLOYMENT.md)

Render Free อาจพัก frontend และ backend แยกกันเมื่อไม่มีการใช้งาน หน้าเว็บจึง
รอและลองปลุก backend ซ้ำได้นานประมาณ 150 วินาที พร้อมแสดงสถานะ
`Server is waking up…` และปุ่มลองใหม่ สำหรับวันสาธิตควรเปิด backend
`/ready` ล่วงหน้า 2–3 นาที แล้วจึงเปิดหน้าเว็บ ไม่ใช่อาการข้อมูลหาย

## API หลัก

| Method | Path | หน้าที่ |
|---|---|---|
| GET | `/health` | สถานะ service |
| GET | `/ready` | ตรวจ runtime data และ model artifact |
| GET | `/model-info` | Model Card และ deployment policy |
| GET | `/teams` | รายการทีมเป้าหมาย |
| GET | `/teams/{id}` | รายละเอียดทีม |
| GET | `/players/search` | ค้นหาและกรองนักเตะ |
| GET | `/players/{id}` | รายละเอียดนักเตะ |
| POST | `/compatibility/score` | Tactical Requirement Fit |
| POST | `/compatibility/report` | รายงาน Compatibility จากคะแนนเดียวกับหน้าเว็บ |
| GET | `/compatibility/similarity/{id}` | Learned Similarity V3 |
| GET | `/compatibility/team-needs/{id}` | team requirement proxy |
| POST | `/compatibility/batch` | จัดอันดับผู้เล่นเทียบทีมเดียวกัน |
| POST | `/chat` | Scout Chat RAG ผ่าน SSE พร้อม source metadata |

Legacy post-transfer outcome routes ถูกปิดเป็นค่าเริ่มต้นและไม่อยู่ใน public API schema

## Research Framing

> ระบบสนับสนุนการจัดหานักฟุตบอลตัวรุกสำหรับไทยลีก โดยประเมินความสอดคล้องเชิงแท็กติก ค้นหาผู้เล่นที่มีรูปแบบการเล่นใกล้เคียงด้วย Learned Similarity V3 และอธิบายหลักฐานผ่าน Scout Chat RAG

ผลการทดสอบขอบเขตระบบอยู่ใน [FINAL_SYSTEM_TEST_REPORT.md](FINAL_SYSTEM_TEST_REPORT.md) และคำแนะนำด้านการเผยแพร่ข้อมูลอยู่ใน [DEPLOYMENT.md](DEPLOYMENT.md)
