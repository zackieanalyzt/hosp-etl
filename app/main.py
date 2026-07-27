import os
import datetime
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv

from app.database import test_connections
from app.sync import run_full_etl, logger, sync_progress, SOURCE_TABLES, get_last_sync_range, ALL_TABLES

# โหลดค่าคอนฟิก
load_dotenv()

root_path = os.getenv("ROOT_PATH", "")
app = FastAPI(title="Hospital ETL Sync Service", root_path=root_path)

# ค้นหาและกำหนดที่อยู่โฟลเดอร์สำหรับ Static files และ Templates
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
static_dir = os.path.join(BASE_DIR, "static")
templates_dir = os.path.join(BASE_DIR, "templates")

# สร้างโฟลเดอร์สำหรับเก็บไฟล์ Static และ HTML หากยังไม่มี
os.makedirs(static_dir, exist_ok=True)
os.makedirs(templates_dir, exist_ok=True)

# Mount Static Files (เช่น CSS/JS)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

# ตัวแปรแสดงสถานะการทำงานหลัก
sync_status = {
    "is_running": False,
    "last_sync_time": None,
    "last_sync_result": None
}

# กำหนดรูปแบบข้อมูลสำหรับ Request API
class SyncRequest(BaseModel):
    startDate: str
    endDate: str
    tables: list[str] | None = None  # ถ้า None → ซิงค์ทั้งหมด
    emptyTables: list[str] | None = None  # ตารางที่ต้องการล้างข้อมูลก่อนซิงค์

# 1. ฟังก์ชันที่เรียกใช้โดย Scheduler (ตั้งเวลา)
def scheduled_sync_job():
    """ดึงข้อมูลย้อนหลัง 1 วันอัตโนมัติ (ข้อมูลของเมื่อวาน)"""
    if sync_status["is_running"]:
        logger.warning("สคริปต์การซิงค์อัตโนมัติถูกข้ามเนื่องจากงานก่อนหน้ายังทำงานไม่เสร็จ")
        return
        
    sync_status["is_running"] = True
    today = datetime.date.today()
    yesterday = today - datetime.timedelta(days=1)
    
    start_str = yesterday.strftime("%Y-%m-%d")
    end_str = today.strftime("%Y-%m-%d")
    
    logger.info(f"[Scheduler] เริ่มดึงข้อมูลอัตโนมัติช่วงวันที่ {start_str} ถึง {end_str}")
    
    try:
        res = run_full_etl(start_str, end_str)
        sync_status["last_sync_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sync_status["last_sync_result"] = res
    except Exception as e:
        logger.error(f"[Scheduler] เกิดข้อผิดพลาดในระว่างซิงค์ข้อมูล: {e}")
    finally:
        sync_status["is_running"] = False

# 2. เริ่มต้นระบบตั้งเวลาทำงาน (Scheduler)
scheduler = BackgroundScheduler()
cron_expr = os.getenv("SYNC_SCHEDULE", "0 1 * * *")

try:
    trigger = CronTrigger.from_crontab(cron_expr)
    scheduler.add_job(scheduled_sync_job, trigger, id="hospital_etl_job")
    scheduler.start()
    logger.info(f"เริ่มต้นระบบตั้งเวลาสำเร็จ ตั้งเวลาทำงานตามรูปแบบ Cron: '{cron_expr}'")
except Exception as e:
    logger.error(f"ไม่สามารถเริ่มการทำงานของ Scheduler ได้: {e}")

# 3. กำหนด endpoints API

@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    """ส่งหน้า Dashboard หลักกลับไปให้เว็บบราวเซอร์"""
    index_path = os.path.join(templates_dir, "index.html")
    if not os.path.exists(index_path):
        return HTMLResponse("<h3>ระบบเริ่มทำงานแล้วแต่ยังไม่พบไฟล์หน้าจอ Dashboard</h3>")
    return FileResponse(index_path)

@app.get("/api/status")
def get_status():
    """ตรวจสอบสถานะของฐานข้อมูล สเกดดูลเลอร์ และความคืบหน้าของงาน"""
    db_status = test_connections()
    
    # คำนวณเปอร์เซ็นต์ความสำเร็จของคิวรี่สะสมของการรันล่าสุด
    # เช็คว่ามี job ไหนสำเร็จบ้างจากโกลบอล sync_progress
    total_jobs = len(sync_progress)
    completed_jobs = sum(1 for j in sync_progress.values() if j["status"] == "completed")
    success_rate = int((completed_jobs / total_jobs) * 100) if total_jobs > 0 else 0
    
    return {
        "db_connection": db_status,
        "sync_status": sync_status,
        "sync_progress": sync_progress,
        "source_tables": SOURCE_TABLES,
        "query_success_rate": success_rate,
        "last_sync_range": get_last_sync_range(),
        "available_tables": ALL_TABLES,
        "scheduler": {
            "cron_expression": cron_expr,
            "next_run_time": str(scheduler.get_job("hospital_etl_job").next_run_time) if scheduler.get_job("hospital_etl_job") else None
        }
    }

def background_sync_task(start_date: str, end_date: str, tables: list[str] | None = None, empty_tables: list[str] | None = None):
    """รันงาน ETL ทั้งหมดเป็น Background Task"""
    sync_status["is_running"] = True
    try:
        res = run_full_etl(start_date, end_date, tables, empty_tables)
        sync_status["last_sync_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sync_status["last_sync_result"] = res
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดระหว่างรันแมนนวลซิงค์: {e}")
        sync_status["last_sync_result"] = {"error": str(e)}
    finally:
        sync_status["is_running"] = False

@app.post("/api/sync")
def trigger_manual_sync(req: SyncRequest, background_tasks: BackgroundTasks):
    """สั่งเริ่มการดึงข้อมูลแมนนวลแบบระบุวันที่"""
    try:
        datetime.datetime.strptime(req.startDate, "%Y-%m-%d")
        datetime.datetime.strptime(req.endDate, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="กรุณาระบุรูปแบบวันที่แบบ yyyy-mm-dd (เช่น 2026-07-13)")
        
    if sync_status["is_running"]:
        return {"status": "error", "message": "ระบบกำลังทำการ Sync ข้อมูลอยู่ขณะนี้ กรุณารอสักครู่"}
        
    # สั่งให้ทำงานเบื้องหลังโดยทันที
    tbl_desc = ", ".join(req.tables) if req.tables else "ทั้งหมด"
    if req.emptyTables:
        tbl_desc += f" (ล้างก่อน: {', '.join(req.emptyTables)})"
    background_tasks.add_task(background_sync_task, req.startDate, req.endDate, req.tables, req.emptyTables)
    return {"status": "success", "message": f"เริ่มทำการดึงข้อมูลช่วง {req.startDate} ถึง {req.endDate} ({tbl_desc}) แล้ว"}

@app.get("/api/logs")
def get_logs(lines: int = 50):
    """ดึงข้อมูล sync.log 50 บรรทัดล่าสุดแสดงบน Dashboard"""
    log_path = os.getenv("LOG_FILE_PATH", "sync.log")
    if not os.path.exists(log_path):
        return {"logs": ["ยังไม่มีบันทึกข้อมูลการทำงาน (Log)"]}
        
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            log_lines = f.readlines()
        
        last_lines = [line.strip() for line in log_lines[-lines:]]
        return {"logs": last_lines}
    except Exception as e:
        return {"logs": [f"ไม่สามารถอ่าน Log ได้: {e}"]}

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("APP_PORT", 8000))
    host = os.getenv("APP_HOST", "0.0.0.0")
    uvicorn.run(app, host=host, port=port)
