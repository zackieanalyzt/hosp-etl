# hosp-etl

ETL pipeline สำหรับซิงค์ข้อมูลจากระบบ HOSxP (MySQL) ไปยัง PostgreSQL Data Warehouse

## Features

- ดึงข้อมูล OPD Visit, รายการค่ารักษา (Items), สรุปการใช้ยา และทะเบียนคลินิกโรคเรื้อรัง
- CLI interface (`sync_cli.py`) และ Web Dashboard (FastAPI)
- กำหนดเวลาทำงานอัตโนมัติด้วย Cron (APScheduler)
- ตรวจสอบและป้องกันการซิงค์ซ้ำ (`sync_audit`)
- Dashboard แสดงสถานะแบบ Real-time

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Source | MySQL (HOSxP) |
| Target | PostgreSQL |
| Backend | Python (FastAPI + APScheduler) |
| Frontend | HTML + CSS + Vanilla JS |

## Quick Start

```bash
# 1. ติดตั้ง dependencies
pip install -r requirements.txt

# 2. ตั้งค่า .env (copy จาก .env.example)
cp .env.example .env
# แก้ไขค่าการเชื่อมต่อฐานข้อมูลใน .env

# 3. CLI mode
python sync_cli.py                              # ซิงค์อัตโนมัติย้อนหลัง 1 วัน
python sync_cli.py --start 2026-07-01 --end 2026-07-02  # ระบุช่วงวันที่

# 4. Web Dashboard
python -m app.main
# เปิด http://localhost:8000
```

## Default Schedule

รันอัตโนมัติทุกวันเวลา 01:00 น. (ปรับได้ที่ `SYNC_SCHEDULE` ใน `.env`)
