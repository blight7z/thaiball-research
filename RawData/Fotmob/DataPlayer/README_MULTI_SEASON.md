# การดึงข้อมูลนักเตะหลายลีกและหลายฤดูกาล

แยกไฟล์เรียกใช้งานเป็นสองตัวอย่างชัดเจน เพื่อป้องกันข้อมูลย้อนหลังปนกับฐานข้อมูลบนเว็บ:

- `ดึงสถิติหลายลีกปัจจุบัน.py` — ดึงสแนปช็อตปัจจุบัน 26 ลีก และสร้าง `api/data/players.json`
- `ดึงสถิติหลายลีกย้อนหลัง.py` — ดึงหลายฤดูกาลสำหรับ Learned Similarity และไม่แก้ backend

ทั้งสองตัวใช้เครื่องยนต์ร่วม `ดึงสถิติหลายลีก.py` เพื่อให้กฎตำแหน่ง การคลีน การ resume และ cache เหมือนกัน โดยผู้ใช้ทั่วไปไม่จำเป็นต้องรันไฟล์เครื่องยนต์โดยตรง

> สำคัญ: การมีชื่อลีกอยู่ใน preset หมายถึง “ให้ลองเก็บข้อมูลลีกนี้” ไม่ได้แปลว่าทุกฤดูกาลของลีกนั้นมี deep stats ครบ หรือทุกแถวจะผ่านเกณฑ์เข้า training dataset

## Preset ที่มีให้ใช้

### `global` — ข้อมูลปัจจุบัน 26 ลีกสำหรับ Backend

ใช้เก็บสแนปช็อตผู้เล่นตัวรุกปัจจุบันให้ทำซ้ำฐานข้อมูลบนเว็บได้จากโฟลเดอร์ผลลัพธ์ว่าง
ประกอบด้วยลีกคุณภาพหลักจากหกทวีป รวม Thai League 1 และ K League 2 ตามขอบเขต
ของ `players.json` ปัจจุบัน ส่วนตัวสร้าง Backend ยังอ่านไฟล์ไทยจากตัวดึงเฉพาะทางก่อน
และตัดรายการซ้ำด้วย FotMob player id เพื่อรักษาแถวที่มีคุณภาพดีที่สุด

คำสั่งสำหรับเก็บข้อมูลและสร้าง `api/data/players.json` ใหม่:

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกปัจจุบัน.py"
```

### `benchmark_quality` — 9 ลีก benchmark คุณภาพสูง

ใช้เป็นกลุ่มอ้างอิงว่าข้อมูลจากลีกที่โดยทั่วไปมี coverage ดีกว่าจะทำให้วิธี Learned Similarity ทำงานดีขึ้นหรือไม่

- English Premier League
- LaLiga
- Bundesliga
- Serie A (Italy)
- Ligue 1
- Eredivisie
- Liga Portugal
- Belgian Pro League
- Brazil Série A

### `thai_relevant` — 16 ลีกที่เกี่ยวข้องกับตลาดนักเตะไทย

ชุดนี้ตรงกับกลุ่มที่ต้องการสำหรับทีมไทยลีก:

- Thai League 1 และ Thai League 2
- J1 League และ J2 League
- K League 1 และ K League 2
- Chinese Super League
- Australian A-League
- Indian Super League
- Indonesia Liga 1 / Super League
- Malaysia Super League
- Vietnam V.League
- Brazil Série B
- Saudi Pro League
- UAE Pro League
- Qatar Stars League

### `similarity_pilot` — 12 ลีกเดิม

เก็บ preset เดิมไว้เพื่อทำซ้ำผล pilot และเปรียบเทียบกับการขยายข้อมูล ประกอบด้วย Thai League 1, EPL, J1, J2, K1, K2, CSL, Saudi, UAE, A-League, Brazil Série A และ MLS

### `similarity_train` — ชุดรวม 26 ลีก

เป็น union ของ `benchmark_quality` + `thai_relevant` + MLS ที่เก็บต่อจาก pilot รวมทั้งหมด 26 ลีกโดยไม่ซ้ำ เหมาะสำหรับรอบเก็บข้อมูลเต็มก่อนสร้าง Learned Similarity แบบ experimental

ไม่ควรรวมทุกแถวจาก 26 ลีกเข้าเทรนทันที ต้องใช้ manifest และ quality flags กรองอีกครั้งตามหัวข้อ “เกณฑ์เข้า training dataset” ด้านล่าง

## Coverage ที่ตรวจพบ

สถานะนี้เป็นผลตรวจ endpoint และตัวอย่างโปรไฟล์ ไม่ใช่คำรับประกันว่า FotMob จะมีข้อมูลเหมือนเดิมทุกวันหรือทุกฤดูกาล

| กลุ่ม/ลีก | Coverage ที่พบ | ผลต่อการใช้งาน |
|---|---|---|
| กลุ่ม benchmark คุณภาพสูง | ตั้งใจเลือกลีกที่มี coverage ลึกกว่าเป็นหลัก แต่ยังต้องตรวจแยกทุกฤดูกาล | ใช้เป็น benchmark ได้เมื่อแถวผ่าน quality flags |
| Indian Super League | พบ roster และ deep player stats แบบใช้งานได้ | มีโอกาสเข้า Full55 training หลังผ่านตัวกรอง |
| Brazil Série B | พบ roster และ deep player stats แบบใช้งานได้ | มีโอกาสเข้า Full55 training หลังผ่านตัวกรอง |
| Thai League 2 | FotMob มีฤดูกาลตั้งแต่ 2024/25 เป็นต้นไป; พบ roster/minutes แต่ตัวอย่างโปรไฟล์ที่ตรวจไม่มี deep stats | เก็บ basic roster ได้ แต่ไม่ควรนับเป็น Full55 training จนกว่าจะพบ `stats_available=true` |
| J2 League | ตรวจฤดูกาล 2022–2025 แล้วไม่พบ rating/minutes roster endpoint | อยู่ในกลุ่มที่เกี่ยวข้องกับไทย แต่ยังไม่ใช่แหล่ง Full55 training จากตัวดึงนี้ |
| Indonesia, Malaysia, Vietnam | การตรวจพบเพียง leaderboard พื้นฐาน และไม่พบ rating/minutes roster หรือ deep profile season stats ที่ต้องใช้ | เก็บไว้สำรวจและแสดง coverage ได้ แต่ basic-only rows ไม่เข้า deep-stat training |
| Qatar Stars League | coverage จำกัด และบางฤดูกาลไม่พบ rating endpoint | งานอาจถูกข้ามหรือล้มเหลวเฉพาะลีก/ฤดูกาลนี้ โดยงานอื่นยังทำต่อ |

`--validate-only` ตรวจเฉพาะ rating/minutes roster จึงยังไม่ยืนยัน deep stats ของโปรไฟล์นักเตะ การตรวจ deep stats ควรรัน smoke test ด้วย `--limit` จำนวนเล็กน้อย แล้วดู `stats_available`, `stats_deep_feature_count`, `stats_usable_for_training`, `error` และ manifest

## รูปแบบ `--seasons`

- `2022:2025` หมายถึงปีเริ่มต้น 2022, 2023, 2024 และ 2025 รวม 4 ฤดูกาล
- `2022-2023` หรือ `2022/2023` หมายถึงหนึ่งฤดูกาลแบบข้ามปี
- `2022,2024,2025` หมายถึงเลือกเฉพาะปีที่ระบุ

สคริปต์แปลงปีเริ่มต้นเป็นรูปแบบฤดูกาลของแต่ละลีกให้อัตโนมัติ ตัวอย่างสำคัญ:

- EPL และลีกยุโรปแบบข้ามปี: `2022` → `2022-2023`
- J1, K League, CSL, Brazil และ MLS แบบปีปฏิทิน: `2022` → `2022`
- Vietnam: `2022` → `2022` แต่ `2023` → `2023-2024`
- Malaysia: `2022` → `2022`, `2023` → `2023`, และ `2024` → `2024-2025`
- Indonesia ฤดูกาลเก่าใช้ชื่อทัวร์นาเมนต์ `Liga 1` ส่วนฤดูกาลปัจจุบันใช้ `Super League`
- Thai League 2 จะถูกข้ามอัตโนมัติสำหรับปีเริ่มต้น 2022 และ 2023 เพราะ coverage ที่พบเริ่มที่ 2024/25

ดังนั้น `--preset similarity_train --seasons 2022:2025` จะสร้างงานตามแผน 102 งาน: `26 ลีก × 4 ปี - 2 งาน Thai League 2 ที่ทราบว่าไม่มี coverage` จำนวนนี้คือ **งานที่จัดคิว** ไม่ใช่จำนวนงานที่จะสำเร็จหรือจำนวนแถวที่จะใช้เทรนได้

## คำสั่งที่แนะนำ

ดูรายชื่อลีกและ preset ทั้งหมด:

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกปัจจุบัน.py" --list-leagues
```

### 1. Dry run — ดูแผน 102 งานโดยไม่ดาวน์โหลด

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกย้อนหลัง.py" --dry-run
```

### 2. Validate — ตรวจ rating roster ก่อน

ตรวจชุดที่เกี่ยวกับไทย:

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกย้อนหลัง.py" `
  --preset thai_relevant --seasons 2022:2025 --validate-only --sleep 0.3
```

ตรวจกลุ่ม benchmark แยกต่างหาก:

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกย้อนหลัง.py" `
  --preset benchmark_quality --seasons 2022:2025 --validate-only --sleep 0.3
```

### 3. Smoke test — ตรวจ deep stats จากโปรไฟล์จริง

ตัวอย่างตรวจ 3 คนต่อลีก/ฤดูกาลก่อนรันชุดใหญ่:

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกย้อนหลัง.py" `
  --leagues thai2,j2,india,indonesia,malaysia,vietnam,brazil_b,qatar `
  --seasons 2024 --limit 3 --min-minutes 90 --sleep 0.3
```

### 4. Full collection — เก็บ 26 ลีก 4 ปี

```powershell
.\.venv\Scripts\python.exe ".\RawData\Fotmob\DataPlayer\ดึงสถิติหลายลีกย้อนหลัง.py" `
  --min-minutes 90 --sleep 0.3
```

หากต้องการควบคุมเวลาและตรวจผลเป็นช่วง แนะนำให้รัน `benchmark_quality` และ `thai_relevant` แยกกันก่อน แล้วค่อยรัน `similarity_train`; ระบบรวมไฟล์ด้วย identity ของลีก ฤดูกาล และผู้เล่น จึงไม่ทำให้คนละ season ทับกัน

## Resume และ cache

- Resume เปิดเป็นค่าเริ่มต้น หากงานหยุดกลางทางให้รันคำสั่งเดิมอีกครั้ง สคริปต์จะข้ามผู้เล่นที่สำเร็จแล้วและลองใหม่เฉพาะส่วนที่ยังไม่สำเร็จ
- ใช้ `--no-resume` เมื่อต้องการไม่อาศัยแถวผลลัพธ์เดิม
- ใช้ `--refresh-roster` เมื่อต้องการสร้าง rating/minutes roster ของลีก/ฤดูกาลนั้นใหม่
- ใช้ `--no-cache` เฉพาะเมื่อจำเป็นต้องขอข้อมูลใหม่ทั้งหมด เพราะจะเพิ่มจำนวน request มาก
- ใช้ `--out-root` เพื่อแยกการทดลองใหม่ออกจาก output เดิม

## ไฟล์ผลลัพธ์

ข้อมูลย้อนหลังอยู่ภายใต้ `output_historical_leagues` โดยแยก league-season partition เช่น:

```text
output_historical_leagues/
  2022-2023/epl/epl_player_season_stats.csv
  2022-2023/thai1/thai1_player_season_stats.csv
  ...
  multileague_player_seasons.csv
  historical_collection_manifest.csv
```

ไฟล์รวมใช้ตัวตน `league_key + source_season + fotmob_player_id` ผู้เล่นคนเดิมจึงอยู่ได้หลายฤดูกาล แต่แถวซ้ำภายในลีกและฤดูกาลเดียวกันจะเหลือแถวล่าสุด

`historical_collection_manifest.csv` ใช้ตรวจจำนวนแถวทั้งหมด, `usable_rows`, `training_usable_rows`, ผู้เล่นไม่ซ้ำ, exact-season matches และ error ของแต่ละลีก/ฤดูกาล ห้ามสรุปเพียงจำนวนไฟล์หรือจำนวนแถวที่ดาวน์โหลดสำเร็จ

สำหรับแถวย้อนหลัง:

- `age` คำนวณใหม่ ณ วันเริ่มฤดูกาล
- market value ใช้ snapshot ล่าสุดที่วันที่ไม่เกินวันจบฤดูกาล เมื่อมีข้อมูลวันที่ให้เลือก
- contract end และ league strength ที่มีเฉพาะค่าปัจจุบันจะไม่ถูกใส่เป็นค่าประวัติศาสตร์
- ตำแหน่งใช้รหัสจาก roster ของฤดูกาลนั้น และเก็บ flag `played_rw`, `played_amf`, `played_lw`, `played_st`

FotMob จัดรหัสตำแหน่งตัวรุกบางรหัสเป็น `Striker` เหมือนกัน จึงไม่ควรอ้างว่าข้อมูลนี้แยก ST, CF และ SS ได้สมบูรณ์ หากต้องการ label ย่อยที่แม่นยำต้องมีแหล่งตำแหน่งเพิ่มเติม

## เกณฑ์เข้า training dataset และ Full55

ชุด `Full55` คือ schema ของ 55 pre-transfer features ใน `Clean/pipeline_common.py` ครอบคลุมบริบทผู้เล่น/ลีก, one-hot ตำแหน่งและโควตา, สถิติก่อนย้ายแบบ per-90 และ engineered features ชุดนี้เป็น **ตัวกรอง/ตัวเลือก feature หลังการเก็บข้อมูล** ไม่ใช่สิ่งที่ทุกลีกใน preset รับประกันว่าจะมีครบ

แถวที่มีสิทธิ์เข้าสู่ขั้นสร้าง training dataset อย่างน้อยต้องผ่าน:

1. `error` เป็นค่าว่าง
2. `stats_season_exact = true`
3. `stats_available = true`
4. `stats_usable_for_training = true` ซึ่งตัดลีกสถานะ `basic_only`, `limited` และฤดูกาลที่ไม่ตรงออกอย่างชัดเจน
5. เป็นตำแหน่งตัวรุกที่อยู่ในขอบเขตงาน และผ่านเกณฑ์ minutes ที่กำหนด

จากนั้นจึง map/derive คอลัมน์ Full55 และตรวจ missingness ของ feature ที่ต้องใช้จริง การมี `stats_available=true` หมายถึงพบ deep stats ที่ใช้งานได้อย่างน้อยบางส่วน ไม่ได้แปลว่าครบทั้ง 55 ค่า Missing values ที่ยอมรับควรถูก impute ภายในแต่ละ training fold เท่านั้น เพื่อป้องกัน data leakage

สรุปความหมายของสถานะ:

- **อยู่ใน preset**: สคริปต์จะลองเก็บ
- **เก็บ roster ได้**: รู้รายชื่อ/นาทีพื้นฐาน แต่ยังอาจไม่มี deep stats
- **usable row**: ผ่าน error + exact season + stats availability
- **Full55 eligible**: usable row ที่ผ่านการ map, quality/missingness checks และเงื่อนไขของ training experiment

ดังนั้น J2, Indonesia, Malaysia, Vietnam และ Thai League 2 ที่เป็น basic-only ในการตรวจตัวอย่าง ไม่ควรถูกนับรวมเป็นหลักฐานว่าโมเดลได้ฝึกจาก 26 ลีก หากแถวเหล่านั้นไม่ผ่าน Full55 filter รายงานวิจัยควรแสดงทั้ง “ลีกที่พยายามเก็บ”, “ลีกที่เก็บสำเร็จ”, “ลีกที่มี usable deep rows” และ “ลีก/จำนวนแถวที่เข้าเทรนจริง” แยกกัน

## ข้อควรระวัง

- ห้ามใช้ `--update-backend` พร้อม `--seasons`; สคริปต์ปฏิเสธคำสั่งนี้เพื่อป้องกันข้อมูลย้อนหลังปนกับรายชื่อนักเตะปัจจุบันบนเว็บ
- การรันย้อนหลังไม่เปลี่ยน `api/data/players.json`
- ควรใช้ cache และตั้ง `--sleep` เพื่อลดคำขอซ้ำ
- หากลีกหรือฤดูกาลหนึ่งไม่มี endpoint สคริปต์จะทำลีกถัดไปต่อและสรุป failure ตอนจบ
- ก่อนเทรนต้องตรวจ manifest และเก็บเฉพาะแถวที่ผ่าน quality flags; อย่าใช้จำนวน roster rows เป็นจำนวน training samples
- ข้อมูลนี้เป็น snapshot สำหรับงานวิจัย ไม่ควรรันตัวดึงข้อมูลบน production server หรือเปิด raw data ให้ดาวน์โหลดสาธารณะ
