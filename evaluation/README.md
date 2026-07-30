# ThaiBall Scout Chat RAG Evaluation

ชุดประเมินนี้ใช้ตรวจว่า Scout Chat ตอบจากหลักฐานของระบบได้ถูกต้องเพียงใด
โดยแยกการประเมินออกจาก usability test และการรับรองความถูกต้องเชิงฟุตบอล
โดยผู้เชี่ยวชาญ

## ชุดคำถาม

ไฟล์ `scout_chat_30.json` เป็นชุดคำถามคงที่ 30 ข้อ แบ่งเป็น 6 หมวด
หมวดละ 5 ข้อ:

1. ข้อมูลประจำตัวผู้เล่นและทีม
2. สถิติและการเปรียบเทียบ
3. อันดับผู้เล่นที่คล้ายกัน
4. การกรองตามงบประมาณ EUR/THB
5. ภาษาไทยและคำถามต่อเนื่อง
6. คำถามกำกวมหรือหลักฐานไม่เพียงพอ

Gold answer ถูกบันทึกจาก research snapshot ก่อนรันคำตอบ และไม่สร้างใหม่
จากระบบที่กำลังถูกประเมิน เพื่อป้องกันการใช้คำตอบของระบบเป็นเฉลยให้ตัวเอง

## ตัวชี้วัด

- **Answer Success Rate (ASR):** สัดส่วนคำถามที่ตอบงานครบ ถูกโหมด
  และไม่มีข้ออ้างที่ไม่มีหลักฐานจนทำให้คำตอบไม่ผ่าน
- **Semantic Task Completion:** ตอบสาระที่โจทย์ต้องการครบหรือไม่
  โดยรายงานปัญหาการอ้างอิงแยกต่างหาก
- **Factual Accuracy:** ข้อเท็จจริงระดับ atomic claim ที่ถูกต้อง
  หารด้วยข้อเท็จจริงทั้งหมด
- **Claim-level Citation Grounding Precision:** claim ที่มี citation และ citation รองรับจริง
  หารด้วย claim ที่มี citation ทั้งหมด
- **Citation Coverage:** claim ที่มี citation หารด้วย claim ทั้งหมด
- **Hallucination / Unsupported Rate:** claim ที่ขัดแย้ง ไม่มีในหลักฐาน
  หรือสรุปเกินขอบเขตหลักฐาน หารด้วย claim ทั้งหมด
- **Retrieval Coverage:** คำถามที่ชั้น retrieval ดึง source และลำดับที่กำหนด
  ใน gold ได้ครบ หารด้วยคำถามทั้งหมด

## วิธีรัน

รันจากราก repository:

```powershell
.\.venv\Scripts\python.exe scripts\run_rag_evaluation.py `
  --mode fallback
```

เมื่อตั้ง `GOOGLE_API_KEY` และ
`GEMINI_MODEL=gemini-3.5-flash-lite` แล้ว:

```powershell
.\.venv\Scripts\python.exe scripts\run_rag_evaluation.py `
  --mode gemini
```

หากการรันหยุดกลางทาง ใช้คำสั่งเดิมร่วมกับ `--resume` ตัว runner จะตรวจ
run identity ทั้งโหมด โมเดล RAG version, snapshot, question hash, ลำดับสุ่ม
และ code manifest ก่อนรันต่อ หากต่างกันแม้หนึ่งค่า ระบบจะปฏิเสธการ resume
เพื่อไม่ผสมผลคนละชุด

หลังตรวจ atomic claims ของคำตอบที่สร้างสำเร็จแล้ว:

```powershell
.\.venv\Scripts\python.exe scripts\score_rag_evaluation.py
```

ผลหลักอยู่ใน:

- `results/rag_gemini_v1_metrics.json`
- `results/rag_gemini_v1_claims.csv`
- `results/RAG_EVALUATION_FINAL.md`
- `results/rag_fallback_v1_raw.json`

## สถานะปัจจุบัน

- โมเดล benchmark ที่กำหนด: **gemini-3.5-flash-lite**
- ชุดเดิมจาก Gemini 2.5 Flash ถูกเก็บเป็น local backup และไม่นำมาปน
- สถานะ: **FINAL — รันครบ 30/30 ข้อและ audit binding ผ่าน 30/30**

| ตัวชี้วัด | ผล |
|---|---:|
| Semantic task completion | **29/30 = 96.67%** |
| Answer Success Rate แบบ strict | **13/30 = 43.33%** |
| Factual Accuracy | **340/347 = 97.98%** |
| Claim-level Citation Grounding Precision | **310/320 = 96.88%** |
| Citation Coverage | **320/347 = 92.22%** |
| Unsupported/Hallucination Rate | **7/347 = 2.02%** |

แถว local fallback จะไม่ถูกนับรวมในตัวหาร Gemini การประเมินระดับ claim
เป็น evidence audit ไม่ใช่ expert validation และไม่ใช่ usability test
