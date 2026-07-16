import sys
from app.database import test_connections

print("==================================================")
print("📋 กำลังตรวจสอบการเชื่อมต่อฐานข้อมูล HOSxP & DW...")
print("==================================================")

status = test_connections()

print(f"MySQL (HOSxP Source): {'🟢 ออนไลน์ (Online)' if status['mysql'] else '🔴 ออฟไลน์ (Offline)'}")
if status["mysql_err"]:
    print(f"   ⚠️ ข้อผิดพลาด: {status['mysql_err']}")

print(f"PostgreSQL (DW Target): {'🟢 ออนไลน์ (Online)' if status['postgres'] else '🔴 ออฟไลน์ (Offline)'}")
if status["postgres_err"]:
    print(f"   ⚠️ ข้อผิดพลาด: {status['postgres_err']}")

print("==================================================")
if status["mysql"] and status["postgres"]:
    print("🎉 ทุกระบบทำงานปกติ! คุณสามารถเริ่มใช้งานหน้าจอ Dashboard ได้")
else:
    print("💡 คำแนะนำ: โปรดเปิดไฟล์ .env และแก้ไขข้อมูลโฮสต์/ผู้ใช้/รหัสผ่านของฐานข้อมูลให้ถูกต้อง")
print("==================================================")
