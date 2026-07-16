#!/bin/bash
# บันทึกไดเรกทอรีปัจจุบัน
cd "$(dirname "$0")"

echo "=================================================="
echo "⚡ กำลังเริ่มต้นบริการ Hospital ETL Sync Dashboard..."
echo "=================================================="

# ตรวจสอบว่ามี .env หรือไม่
if [ ! -f .env ]; then
    echo "⚠️ ไม่พบไฟล์ .env ระบบกำลังสร้างจาก .env.example..."
    cp .env.example .env
    echo "💡 กรุณาแก้ไขการเชื่อมต่อฐานข้อมูลในไฟล์ .env"
fi

# รันเว็บแอป
PYTHONPATH=. python3 app/main.py
