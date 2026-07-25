# Final System Test Report — Step 3

วันที่ทดสอบ: **23 กรกฎาคม 2026**  
ขอบเขตส่งจริง: **Compatibility V3 + Learned Similarity V3 + Scout Chat RAG V1**

## สรุปผล

**ผ่าน (PASS) — ไม่พบข้อผิดพลาดระดับ blocking ในขอบเขตส่งจริง**

ระบบพร้อมเข้าสู่ขั้นที่ 4 คือสร้าง Git commit/tag สำหรับเวอร์ชันสอบ อย่างไรก็ตาม ผลนี้เป็นการตรวจสอบเชิงเทคนิคของระบบ ไม่ใช่ผล usability test หรือการรับรองความถูกต้องเชิงฟุตบอลโดยผู้เชี่ยวชาญ

## 1. Automated checks

| รายการ | ผล |
|---|---:|
| Backend unit/integration tests | **65/65 ผ่าน** |
| TypeScript type check | **ผ่าน** |
| ESLint | **ผ่าน** |
| Next.js production build | **ผ่าน** |
| Static pages ที่ build | **9/9 สำเร็จ** |

คำสั่งที่ใช้ทำซ้ำ:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

cd web
npm exec tsc -- --noEmit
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
| Public OpenAPI | 20 paths |
| Outcome/experimental paths ใน OpenAPI | **ไม่พบ** `/predict`, `/compare`, `/recommendations` หรือ `/experimental` |

ตรวจสัญญา API ด้วยกรณี **Bissoli × Buriram United**:

- Compatibility score = **77.7/100**
- Engine version = `attacker-fit-v3`
- response ไม่มี `ml_experiment` หรือ `ml_predictions`
- Similarity ใช้ `attacker-similarity-v3`
- `learned_model_active=true`
- ผลลัพธ์ที่ตรวจ 5 รายการใช้ `scoring_method=learned-v3`
- Compatibility report ระบุชัดว่าเป็น scouting index ไม่ใช่ success probability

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

พบและแก้ entity-matching false positive: คำทั่วไปว่า `evidence` เคยถูกจับเป็นชื่อนักเตะ **Evidence Makgopa** หลังแก้แล้วคำถามข้างต้นดึงเฉพาะ Bissoli, Buriram United และ methodology ที่เกี่ยวข้อง พร้อมเพิ่ม regression test ป้องกันปัญหากลับมาอีก

## 4. End-to-end UI

| เส้นทาง/งาน | ผล |
|---|---|
| Dashboard: เลือก Buriram + Bissoli แล้ววิเคราะห์ | ผ่าน |
| Overview และ score components | ผ่าน |
| Player Profile และ full-season statistics | ผ่าน |
| Tactical Fit: radar 8 แกนและตาราง requirement | ผ่าน |
| Similar Players: Learned V3, ราคา และ value screening | ผ่าน |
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

1. ปรับข้อความใน Report จากคำว่า model/prediction ให้ตรงขอบเขตเป็น **scouting index/analysis**
2. แก้ initial sizing ของ Tactical Fit radar และ Similar Players radar
3. แก้ RAG player entity matching ไม่ให้คำทั่วไปชนกับชื่อผู้เล่น
4. เพิ่ม regression test ทำให้ backend test suite เพิ่มเป็น 65 tests

## 7. ข้อจำกัดที่ยังต้องระบุ

- การทดสอบ UI รอบนี้ใช้ Chromium ใน Codex browser เป็นหลัก ยังไม่ใช่ cross-browser matrix
- Gemini เป็น external service จึงขึ้นกับ API key และ network แต่ระบบมี deterministic evidence-grounded fallback
- Compatibility เป็น explainable decision-support index ไม่ใช่โมเดลทำนายความสำเร็จหลังย้ายทีม
- Similarity V3 วัดความคล้ายเชิงสถิติ ไม่ได้รับรองคุณภาพ ราคา หรือความสำเร็จของการย้ายทีม
- ข้อมูลเป็น static research snapshot; ก่อน deploy สาธารณะต้องยืนยันสิทธิ์ข้อมูลและโลโก้
- Usability test 5–8 คนเป็นงานคนละส่วนกับ system test นี้ และยังต้องทำในขั้นถัดไปตามแผน

## Release verdict

**ผ่าน Step 3 และพร้อม freeze เวอร์ชันด้วย Git commit/tag ใน Step 4**

ก่อนเปิดสาธารณะยังต้องทำ usability evaluation, private deployment evidence และตรวจสิทธิ์ข้อมูลตามลำดับงานที่กำหนดไว้
