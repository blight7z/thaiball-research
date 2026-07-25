# ThaiBall

ระบบสนับสนุนการสรรหานักฟุตบอลตัวรุกสำหรับไทยลีก โดยมี 3 ความสามารถหลัก:

1. **Player–Team Compatibility** — เปรียบเทียบโปรไฟล์นักเตะกับความต้องการของทีมตามบทบาท
2. **Learned Similarity V3** — ใช้ ML ค้นหานักเตะที่มีรูปแบบการเล่นใกล้เคียงกัน
3. **Scout Chat RAG** — ตอบคำถามจากหลักฐานผู้เล่น ทีม Compatibility และ Similarity พร้อม source citation

ขอบเขตฉบับส่งจริงถูกล็อกไว้ใน [FINAL_RESEARCH_SCOPE.md](FINAL_RESEARCH_SCOPE.md) โมเดลทำนายผลงานหลังย้ายทีมไม่อยู่ในข้ออ้างหลัก รายงาน หรือเว็บสาธิต และ API ทดลองถูกปิดเป็นค่าเริ่มต้น

> โครงงานนี้เป็น Decision Support System คะแนนทุกชนิดเป็น scouting index ไม่ใช่ probability และไม่ควรใช้แทน video scouting, medical review หรือการตัดสินใจของผู้เชี่ยวชาญ

## สถานะระบบปัจจุบัน

| ส่วน | สถานะ | หมายเหตุ |
|---|---|---|
| Compatibility V3 | ใช้งานหลัก | 8 แกน แยกตามบทบาท ST/SS/AM/LW/RW |
| Learned Similarity V3 | ใช้งานหลัก | Logistic Regression เรียนรู้จาก absolute Core23 differences; V2.1 เป็น fallback เมื่อข้อมูลไม่พอ |
| Scout Chat RAG V1 | ใช้งานหลัก | Structured retrieval + deterministic scoring + Gemini explanation + evidence citations |

ผลประเมิน Learned Similarity V3 ฉบับเต็มอยู่ที่:

- `Clean/output_similarity/benchmark/RESEARCH_REPORT.md`
- `api/models/model_learned_similarity_v3.json`

API แสดง Model Card ชุดเดียวกับนโยบายบนเว็บผ่าน `GET /model-info`

## Compatibility V3

โปรไฟล์นักเตะถูกแปลงเป็น percentile 8 แกนภายในกลุ่มตำแหน่งที่เข้ากันได้:

- Finishing
- Shooting
- Creativity
- Passing
- Progression (FotMob proxy)
- Dribbling
- Box Presence
- Pressing

คะแนน Tactical Fit มาจากช่องว่างระหว่าง **player percentile** และ **team-role requirement** ที่แสดงใน radar/table โดยตรง:

```text
axis_fit = 100 - 1.6 × max(team_requirement - player_percentile, 0)
compatibility = 75% tactical_requirement_fit + 25% role_quality
```

นาทีลงสนาม อายุ และความครบของข้อมูลจะแสดงเป็น sample reliability/data confidence แต่ไม่ถูกอ้างว่าเป็น fitness และไม่ถูกรวมในคะแนนหลัก

ข้อจำกัดสำคัญ: team requirement เป็น proxy จากสถิติทีมเทียบกับทีมในลีกเดียวกัน ยังไม่มี formation, manager changes, injuries และ event-level progressive pass/carry

หน้า Overview แสดง **Current Squad Context** เพิ่มเติมจากผู้เล่นตัวรุกที่พบใน `players.json`: จำนวนคู่แข่งบทบาทเดียวกัน, established depth, candidate-vs-median และ opportunity context โดยข้อมูลนี้ไม่ถูกรวมใน Compatibility V3 เพราะยังไม่ใช่ official registered squad และยังไม่มี formation/manager/injury history ที่ตรวจสอบวันที่ได้

### Historical validation ของ Compatibility

สคริปต์ `Clean/validate_compatibility_historical.py` ประเมิน V3 ด้วยข้อมูลก่อนย้าย + สถิติทีมปลายทางฤดูกาลก่อนหน้า แล้วเทียบกับผลหลังย้ายที่ยืนยันทีมปลายทางแล้ว 395 events (295 ผู้เล่น) พร้อม player-group bootstrap 95% CI

ผลตรงไปตรงมา: V3 ยังไม่ชนะ quality-only baseline ใน Appearance/Minutes/Starts ทั้ง all-season และ 2025-2026 holdout จึงใช้เป็น explainable scouting view ได้ แต่ยังห้ามอ้างว่าทำนาย playing time หรือความสำเร็จได้ดีกว่า quality ของนักเตะเพียงอย่างเดียว รายงานอยู่ที่ `Clean/output_multileague/compatibility_validation/RESEARCH_REPORT.md`

อีก benchmark หนึ่งอยู่ที่ `Clean/validate_transfer_ranking.py`: นำคู่ย้ายทีมจริงไปจัดอันดับเทียบกับทีมทางเลือกและผู้เล่นทางเลือกย้อนหลัง วัด Hit@K, MRR, NDCG และ normalized rank พร้อม random/quality-only baseline, player-group bootstrap และ holdout 2025-2026 ผลปัจจุบันยังไม่ผ่าน robustness gate ทั้งสองทิศทาง รายงานอยู่ที่ `Clean/output_multileague/transfer_ranking/RESEARCH_REPORT.md`

## Scout Chat RAG V1

Scout Chat ใช้ **Structured RAG** แทนการส่งฐานข้อมูลทั้งหมดให้ LLM โดยตรง:

1. ตรวจจับทีม ผู้เล่น ตำแหน่ง และโควตาจากคำถามภาษาไทย/อังกฤษ
2. ค้นข้อมูล snapshot และคำนวณ Compatibility V3 หรือ Learned Similarity V3 ด้วย Python
3. ส่งเฉพาะ evidence records ที่มี source ID ให้ Gemini อธิบาย
4. บังคับอ้างอิง `[S1]`, `[S2]` และแสดง source cards ที่กดกลับไปยังหน้าผู้เล่น/ทีมได้
5. หากไม่มี Gemini ระบบยังตอบจาก evidence ด้วย deterministic local fallback

RAG ไม่ใช้ค่าโมเดลผลหลังย้ายทีม ไม่เรียก scouting index ว่า probability และไม่ทำนาย financial ROI

## Learned Similarity V3

Similarity V3 เป็นโมเดล ML แบบ Logistic Regression สำหรับคู่ผู้เล่น โดยใช้:

- ฟีเจอร์ Core23 ที่ normalize ภายในลีก + ฤดูกาล + ตำแหน่ง
- absolute difference ของฟีเจอร์ผู้เล่นสองคนเป็น input
- positive pair จากผู้เล่นคนเดิมในฤดูกาลถัดไป
- role-matched proxy negative จากผู้เล่นคนอื่นในปีและตำแหน่งเดียวกัน
- player-disjoint validation, temporal 2024→2025 และ strict unseen-player test

Temporal Recall@10 เท่ากับ 51.91% และ MRR 0.2969; strict unseen-player Recall@10 เท่ากับ 54.78% และ MRR 0.3586 โดยชนะทั้ง V2.1 และ Unweighted Core23 พร้อม paired-bootstrap 95% CI มากกว่า 0 ระบบ live ใช้ V3 เป็นตัวจัดอันดับหลัก ส่วน V2.1 ยังใช้สร้าง radar และ fallback เมื่อ target/candidate มี Core23 น้อยกว่า 19 ตัว

คะแนนเป็น learned similarity index ไม่ใช่ probability ของความสำเร็จ การย้ายทีม หรือ ROI

## ข้อมูล

- นักเตะตัวรุกปัจจุบัน: **2,571 คน**
- ลีกปัจจุบันใน backend: **25 ลีก** จากหลายทวีป
- ทีมเป้าหมายปัจจุบัน: **16 ทีมไทยลีก**
- ชุดวิจัยแบบ recommended:
  - Thai: 239 transfer events
  - EPL: 690 transfer events
  - EPL + Thai: 929 transfer events

หนึ่งแถวใน training dataset คือหนึ่งเหตุการณ์ย้ายทีม ผู้เล่นคนเดิมสามารถปรากฏหลายแถวได้ การประเมินแบบ grouped validation จะแยกผู้เล่นไม่ให้รั่วข้าม fold รายละเอียดอยู่ใน `Clean/README.md`

## โครงสร้างหลัก

```text
Code/
├── api/                         FastAPI, data store, compatibility/similarity engines
│   ├── data/                    players.json, teams.json
│   ├── ml/                      scoring, profiles, model registry, reports
│   ├── models/                  deployable V3 similarity + outcome artifacts
│   └── routers/                 API routes
├── web/                         Next.js 16 + React 19 frontend
├── Clean/                       reproducible clean/dataset/training pipelines
├── RawData/                     source collectors and raw/intermediate data
├── scripts/                     data/build utilities
├── tests/                       inference, API and profile contract tests
└── _thesis/                     research artifacts
```

## Quick start

Backend:

```powershell
cd C:\Users\satha\Desktop\Project\Code
.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --port 3001
```

Frontend:

```powershell
cd C:\Users\satha\Desktop\Project\Code\web
npm install
npm run dev
```

เปิด `http://localhost:3000`

## Production deployment

โครงการเตรียม `Dockerfile` และ `render.yaml` สำหรับ deploy เป็น 2 services แล้ว:

- FastAPI backend พร้อม `/ready` ที่บังคับตรวจข้อมูลและ model artifacts ใน production
- Next.js frontend ที่เรียก backend ผ่าน same-origin runtime proxy

ขั้นตอน deploy และขอบเขตการเผยแพร่ข้อมูลอยู่ใน [DEPLOYMENT.md](DEPLOYMENT.md) ส่วนผลตรวจความพร้อมทั้งงานและรายงานอยู่ใน [RESEARCH_READINESS_AUDIT.md](RESEARCH_READINESS_AUDIT.md)

ผลทดสอบระบบรอบสุดท้ายของขอบเขตส่งจริงอยู่ใน [FINAL_SYSTEM_TEST_REPORT.md](FINAL_SYSTEM_TEST_REPORT.md)

## Quality checks

```powershell
# Backend tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend
cd web
npm exec tsc -- --noEmit
npm run lint
npm run build
```

## API หลัก

| Method | Path | หน้าที่ |
|---|---|---|
| GET | `/health` | service status |
| GET | `/model-info` | validation protocol และ deployment policy |
| GET | `/teams` | รายการทีมเป้าหมาย |
| GET | `/teams/{id}` | รายละเอียดทีม |
| GET | `/players/search` | ค้นหาและกรองนักเตะ |
| GET | `/players/{id}` | รายละเอียดนักเตะ |
| POST | `/compatibility/score` | Compatibility V3 |
| POST | `/chat` | Scout Chat RAG V1 ผ่าน SSE พร้อม source metadata |
| POST | `/compatibility/report` | รายงานจากคะแนน V3 ชุดเดียวกับหน้าเว็บ |
| GET | `/compatibility/similarity/{id}` | Learned Similarity V3 report + V2.1 radar/fallback payload |
| GET | `/compatibility/team-needs/{id}` | team gap proxy |
| POST | `/compatibility/batch` | จัดอันดับนักเตะหลายคนเทียบทีมเดียวกัน |

Legacy outcome routes ถูกปิดใน runtime ปกติและไม่ปรากฏใน public API schema หากต้องตรวจงานทดลองย้อนหลังโดยเจตนาเท่านั้น จึงตั้ง `ENABLE_OUTCOME_EXPERIMENTS=true`

## Research framing ที่แนะนำ

> ระบบสนับสนุนการสรรหานักฟุตบอลตัวรุก โดยประเมินความเข้ากันเชิงแท็กติก ค้นหาผู้เล่นที่มีรูปแบบการเล่นใกล้เคียงด้วย Learned Similarity V3 และอธิบายหลักฐานผ่าน Scout Chat RAG

งานถัดไปที่มีคุณค่าสูงสุดคือ usability/task evaluation กับผู้ใช้ทั่วไป, การเก็บ live deployment evidence และการจัดการสิทธิ์ข้อมูล ไม่ใช่การเพิ่มโมเดลใหม่โดยไม่มีหลักฐานเพิ่มเติม
