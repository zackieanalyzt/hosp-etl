import datetime
import logging
import os
from psycopg2.extras import execute_values
from app.database import get_mysql_connection, get_pg_connection

# ── Mapping: ชื่อตาราง → ฟังก์ชันซิงค์ ──
ALL_TABLES = [
    "opd_visit",
    "items",
    "items_summary",
    "clinicmember_fullname",
    "clinicmember_main",
    "clinicmember_labvisit",
]

# ตั้งค่า Logging
log_file_path = os.getenv("LOG_FILE_PATH", "sync.log")
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(log_file_path, encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("ETL_Sync")

# ตัวแปรโกลบอลสำหรับติดตามความคืบหน้า (Progress Tracking)
sync_progress = {
    "opd_visit": {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None},
    "items": {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None},
    "items_summary": {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None},
    "clinicmember_fullname": {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None},
    "clinicmember_main": {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None},
    "clinicmember_labvisit": {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None}
}

# กำหนดรายชื่อตารางต้นทางที่แต่ละฟังก์ชันใช้งาน
SOURCE_TABLES = {
    "opd_visit": ["ovst", "patient", "opdscreen", "ovstdiag", "ovstist", "pt_priority", "pt_subtype", "pt_walk", "kskdepartment", "pttype", "referout", "referin", "thaiaddress"],
    "items": ["opitemrece", "income", "nondrugitems", "drugitems"],
    "items_summary": ["opitemrece", "income", "nondrugitems", "drugitems"],
    "clinicmember_fullname": ["clinicmember", "patient", "clinic", "clinic_member_status", "thaiaddress"],
    "clinicmember_main": ["clinicmember", "patient", "clinic", "clinic_member_status", "thaiaddress"],
    "clinicmember_labvisit": ["opdscreen", "clinicmember", "clinic", "lab_head", "lab_order", "lab_items"]
}

def get_current_timestamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def reset_progress():
    """รีเซ็ตความคืบหน้าทั้งหมดก่อนเริ่ม Sync ใหม่"""
    for key in sync_progress:
        sync_progress[key] = {"progress": 0, "status": "idle", "processed": 0, "total": 0, "error": None}

def update_progress(key, status, processed, total, error=None):
    """ฟังก์ชันช่วยอัปเดตสถานะและความคืบหน้า"""
    progress = 0
    if total > 0:
        progress = int((processed / total) * 100)
    elif status == "completed":
        progress = 100
        
    sync_progress[key] = {
        "progress": progress,
        "status": status,
        "processed": processed,
        "total": total,
        "error": error
    }

# ── Sync Audit Functions ──────────────────────────────────────────────────

def ensure_sync_audit_table():
    """สร้างตาราง sync_audit ถ้ายังไม่มี"""
    try:
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS sync_audit (
                    id SERIAL PRIMARY KEY,
                    start_date DATE NOT NULL,
                    end_date DATE NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'running',
                    total_records INTEGER,
                    error_message TEXT,
                    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    finished_at TIMESTAMP
                )
            """)
            pg_conn.commit()
        pg_conn.close()
    except Exception as e:
        logger.warning(f"ไม่สามารถสร้างตาราง sync_audit: {e}")


def is_date_range_synced(start_date, end_date):
    """ตรวจสอบว่าช่วงวันที่นี้เคยซิงค์สำเร็จไปแล้วหรือยัง"""
    try:
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as cur:
            cur.execute("""
                SELECT id FROM sync_audit
                WHERE start_date = %s AND end_date = %s AND status = 'completed'
                LIMIT 1
            """, (start_date, end_date))
            row = cur.fetchone()
        pg_conn.close()
        return row is not None
    except Exception:
        return False


def get_last_sync_range():
    """คืนค่า (start_date, end_date, status, total_records) ของการซิงค์ที่สำเร็จล่าสุด"""
    try:
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as cur:
            cur.execute("""
                SELECT start_date, end_date, status, total_records, finished_at
                FROM sync_audit
                WHERE status = 'completed'
                ORDER BY id DESC
                LIMIT 1
            """)
            row = cur.fetchone()
        pg_conn.close()
        if row:
            return {
                "start_date": str(row[0]),
                "end_date": str(row[1]),
                "status": row[2],
                "total_records": row[3],
                "finished_at": str(row[4]) if row[4] else None
            }
        return None
    except Exception:
        return None


def sync_audit_start(start_date, end_date):
    """บันทึกจุดเริ่มต้นการซิงค์ คืน audit_id"""
    try:
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as cur:
            cur.execute("""
                INSERT INTO sync_audit (start_date, end_date, status)
                VALUES (%s, %s, 'running')
                RETURNING id
            """, (start_date, end_date))
            audit_id = cur.fetchone()[0]
            pg_conn.commit()
        pg_conn.close()
        return audit_id
    except Exception as e:
        logger.warning(f"ไม่สามารถบันทึก audit start: {e}")
        return None


def sync_audit_success(audit_id, total_records):
    """อัปเดตสถานะการซิงค์เป็นสำเร็จ"""
    if audit_id is None:
        return
    try:
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as cur:
            cur.execute("""
                UPDATE sync_audit
                SET status = 'completed',
                    total_records = %s,
                    finished_at = CURRENT_TIMESTAMP
                WHERE id = %s
            """, (total_records, audit_id))
            pg_conn.commit()
        pg_conn.close()
    except Exception as e:
        logger.warning(f"ไม่สามารถบันทึก audit success: {e}")


def sync_audit_fail(audit_id, error_message):
    """อัปเดตสถานะการซิงค์เป็นล้มเหลว"""
    if audit_id is None:
        return
    try:
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as cur:
            # ตัดข้อความ太长 500 chars
            err_short = str(error_message)[:500]
            cur.execute("""
                UPDATE sync_audit
                SET status = 'failed',
                    error_message = %s,
                    finished_at = CURRENT_TIMESTAMP
                WHERE id = %s
            """, (err_short, audit_id))
            pg_conn.commit()
        pg_conn.close()
    except Exception as e:
        logger.warning(f"ไม่สามารถบันทึก audit fail: {e}")


def sync_opd_visit(start_date, end_date):
    """1. ดึงข้อมูล OPD Visit และบันทึกลง Postgres Table: opd_visit"""
    key = "opd_visit"
    logger.info(f"เริ่มดึงข้อมูล opd_visit ช่วง {start_date} ถึง {end_date}...")
    update_progress(key, "fetching", 0, 0)
    
    mysql_query = """
    SELECT
      ovst.vn,
      patient.hn,  
      FLOOR(DATEDIFF(ovst.vstdate, patient.birthday) / 365.25) AS age,
      CASE 
        WHEN patient.sex = '1' THEN 'ชาย' 
        WHEN patient.sex = '2' THEN 'หญิง' 
        ELSE 'ไม่ระบุ' 
      END AS sex,
      LPAD(patient.moopart, 2, '0') AS village,
      tmb.name AS district_name,
      amp.name AS amphur_name,
      chw.name AS changwat_name,
      UPPER(ovstdiag.icd10) AS diag_code,
      CASE 
        WHEN ovstdiag.diagtype NOT IN ('1', '2', '3', '4', '5') THEN '4'
        ELSE ovstdiag.diagtype
      END AS diag_type,
      CAST(YEAR(ovst.vstdate) + 543 AS CHAR(4)) AS year_visit,
      LPAD(MONTH(ovst.vstdate), 2, '0') AS month_visit,
      LPAD(DAY(ovst.vstdate), 2, '0') AS date_visit,
      CASE ovst.visit_type
        WHEN 'I' THEN 'ในเวลา'
        WHEN 'O' THEN 'นอกเวลา'
        ELSE 'ไม่ระบุ'
      END AS visit_type,
      ovstist.name AS ovstist,
      pt_subtype.name AS pt_subtype,
      pt_priority.name AS pt_priority,
      pt_walk.name AS pt_walk,
      kskdepartment.department,
      CASE 
        WHEN referout.vn IS NOT NULL THEN 'OUT'
        WHEN referin.vn IS NOT NULL THEN 'IN'
        ELSE '-'
      END AS refer_type,
      COALESCE(referout.refer_hospcode, referin.refer_hospcode, '-') AS refer_hos,
      pttype.name AS pttype,
      '2569' as byear,
      'Q1' as semester
    FROM
      ovst
      INNER JOIN patient ON ovst.hn = patient.hn
      INNER JOIN opdscreen ON ovst.vn = opdscreen.vn
      INNER JOIN ovstdiag ON ovst.vn = ovstdiag.vn
      LEFT JOIN ovstist ON ovst.ovstist = ovstist.ovstist
      LEFT JOIN pt_priority ON ovst.pt_priority = pt_priority.priority_code
      LEFT JOIN pt_subtype ON ovst.pt_subtype = pt_subtype.pt_subtype
      LEFT JOIN pt_walk ON opdscreen.walk_id = pt_walk.walk_id
      LEFT JOIN kskdepartment ON ovst.last_dep = kskdepartment.depcode
      LEFT JOIN pttype ON ovst.pttype = pttype.pttype
      LEFT JOIN referout ON referout.vn = ovst.vn
      LEFT JOIN referin ON referin.vn = ovst.vn
      LEFT JOIN thaiaddress tmb ON tmb.chwpart = patient.chwpart AND tmb.amppart = patient.amppart AND tmb.tmbpart = patient.tmbpart AND tmb.codetype = '3'
      LEFT JOIN thaiaddress amp ON amp.chwpart = patient.chwpart AND amp.amppart = patient.amppart AND amp.tmbpart = '00' AND amp.codetype = '2'
      LEFT JOIN thaiaddress chw ON chw.chwpart = patient.chwpart AND chw.amppart = '00' AND chw.tmbpart = '00' AND chw.codetype = '1'
    WHERE
      ovst.vstdate >= %s
      AND ovst.vstdate < %s
    """
    
    try:
        mysql_conn = get_mysql_connection()
        with mysql_conn.cursor() as mysql_cur:
            mysql_cur.execute(mysql_query, (start_date, end_date))
            rows = mysql_cur.fetchall()
        mysql_conn.close()
        
        total_rows = len(rows)
        if total_rows == 0:
            logger.info("ไม่พบข้อมูล opd_visit ใหม่")
            update_progress(key, "completed", 0, 0)
            return 0
            
        logger.info(f"ดึงข้อมูลจาก MySQL สำเร็จ {total_rows} แถว กำลังบันทึกแบบแบ่งเป็นส่วน (Chunk Insert)...")
        update_progress(key, "inserting", 0, total_rows)
        
        lastexec = get_current_timestamp()
        
        # ไม่ใช้ ON CONFLICT เพราะตารางไม่มี UNIQUE constraint (อนุญาตให้ vn ซ้ำได้)
        insert_query = """
        INSERT INTO opd_visit (
            vn, hn, age, sex, village, district, amphur, changwat, 
            diag_code, diag_type, year_visit, month_visit, date_visit, 
            visit_type, ovstist, pt_subtype, pt_priority, pt_walk, 
            department, refer_status, refer, ins_type, byear, semester,
            lastexec, querystartdate, queryenddate
        ) VALUES %s;
        """
        
        pg_conn = get_pg_connection()
        chunk_size = 500
        processed = 0
        
        with pg_conn.cursor() as pg_cur:
            # ลบข้อมูลเก่าช่วงวันที่นี้ก่อนเพื่อป้องกันข้อมูลซ้ำซ้อน
            pg_cur.execute("DELETE FROM opd_visit WHERE querystartdate = %s AND queryenddate = %s", (start_date, end_date))
            
            for i in range(0, total_rows, chunk_size):
                chunk = rows[i:i + chunk_size]
                data = [
                    (
                        r.get("vn"), r.get("hn"), r.get("age"), r.get("sex"), r.get("village"),
                        r.get("district_name"), r.get("amphur_name"), r.get("changwat_name"),
                        r.get("diag_code"), r.get("diag_type"), r.get("year_visit"), r.get("month_visit"),
                        r.get("date_visit"), r.get("visit_type"), r.get("ovstist"), r.get("pt_subtype"),
                        r.get("pt_priority"), r.get("pt_walk"), r.get("department"), r.get("refer_type"),
                        r.get("refer_hos"), r.get("pttype"), r.get("byear"), r.get("semester"),
                        lastexec, start_date, end_date
                    )
                    for r in chunk
                ]
                execute_values(pg_cur, insert_query, data)
                processed += len(chunk)
                update_progress(key, "inserting", processed, total_rows)
            pg_conn.commit()
            
        pg_conn.close()
        logger.info(f"บันทึกข้อมูล opd_visit ลง Postgres สำเร็จ {total_rows} แถว")
        update_progress(key, "completed", total_rows, total_rows)
        return total_rows
        
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดในการรัน sync_opd_visit: {e}")
        update_progress(key, "error", 0, 0, str(e))
        raise e

def sync_items(start_date, end_date):
    """2. ดึงข้อมูลรายการค่ารักษา (Items) และบันทึกลง Postgres Table: items"""
    key = "items"
    logger.info(f"เริ่มดึงข้อมูล items ช่วง {start_date} ถึง {end_date}...")
    update_progress(key, "fetching", 0, 0)
    
    # ใช้ LEFT JOIN แยก nondrugitems และ drugitems แล้ว COALESCE เพื่อหลีกเลี่ยงปัญหา UNION subquery
    mysql_query = """
    SELECT 
        main.HN,
        LEFT(main.vn_an, 12) AS vn,
        CASE 
            WHEN LENGTH(main.vn_an) > 10 THEN 'ผู้ป่วยนอก'
            ELSE 'ผู้ป่วยใน'
        END AS visit_type,
        main.quantity,
        main.Price,
        main.item_common_name,
        main.item_group,
        main.year,
        main.month,
        main.date,
        '2569' as byear,
        'Q2' as quarter
    FROM (
        SELECT 
            o.hn AS HN,
            CONCAT(COALESCE(o.vn, ''), COALESCE(o.an, '')) AS vn_an,
            CAST(COALESCE(o.qty, 0) AS DECIMAL(11,1)) AS quantity,
            CAST(COALESCE(o.sum_price, 0) AS DECIMAL(11,2)) AS Price,
            i.name AS item_group,
            CAST(YEAR(o.rxdate) + 543 AS CHAR) AS year,
            LPAD(MONTH(o.rxdate), 2, '0') AS month,
            LPAD(DAY(o.rxdate), 2, '0') AS date,
            COALESCE(di.name, ndi.name, '-') AS item_common_name
        FROM 
            opitemrece o
            LEFT JOIN income i ON i.income = o.income
            LEFT JOIN drugitems di ON di.icode = o.icode
            LEFT JOIN nondrugitems ndi ON ndi.icode = o.icode
        WHERE 
            o.rxdate >= %s
            AND o.rxdate < %s
    ) AS main
    """
    
    try:
        mysql_conn = get_mysql_connection()
        with mysql_conn.cursor() as mysql_cur:
            mysql_cur.execute(mysql_query, (start_date, end_date))
            rows = mysql_cur.fetchall()
        mysql_conn.close()
        
        total_rows = len(rows)
        if total_rows == 0:
            logger.info("ไม่พบข้อมูล items ใหม่")
            update_progress(key, "completed", 0, 0)
            return 0
            
        logger.info(f"ดึงข้อมูลจาก MySQL สำเร็จ {total_rows} แถว กำลังบันทึกลง Postgres แบบแบ่งส่วน...")
        update_progress(key, "inserting", 0, total_rows)
        
        lastexec = get_current_timestamp()
        
        insert_query = """
        INSERT INTO items (
            quantity, price, vn, hn, visit_type, item_common_name, 
            item_group, year, month, date, querystartdate, queryenddate, 
            lastexec, byear, quarter
        ) VALUES %s;
        """
        
        pg_conn = get_pg_connection()
        chunk_size = 1000
        processed = 0
        
        with pg_conn.cursor() as pg_cur:
            # ล้างข้อมูลเดิมของช่วงเวลาที่ส่งเข้ามาเพื่อหลีกเลี่ยงการบันทึกซ้ำ
            pg_cur.execute("DELETE FROM items WHERE querystartdate = %s AND queryenddate = %s", (start_date, end_date))
            
            for i in range(0, total_rows, chunk_size):
                chunk = rows[i:i + chunk_size]
                data = [
                    (
                        r.get("quantity"), r.get("Price"), r.get("vn"), r.get("HN"), r.get("visit_type"),
                        r.get("item_common_name"), r.get("item_group"), r.get("year"), r.get("month"),
                        r.get("date"), start_date, end_date, lastexec, r.get("byear"), r.get("quarter")
                    )
                    for r in chunk
                ]
                execute_values(pg_cur, insert_query, data)
                processed += len(chunk)
                update_progress(key, "inserting", processed, total_rows)
            pg_conn.commit()
            
        pg_conn.close()
        logger.info(f"บันทึกข้อมูล items ลง Postgres สำเร็จ {total_rows} แถว")
        update_progress(key, "completed", total_rows, total_rows)
        return total_rows
        
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดในการรัน sync_items: {e}")
        update_progress(key, "error", 0, 0, str(e))
        raise e

def sync_items_summary(start_date, end_date):
    """3. ดึงข้อมูลสรุปการใช้ยาและเวชภัณฑ์ และบันทึกลง Postgres Table: items_summary_by_2569"""
    key = "items_summary"
    logger.info(f"เริ่มดึงข้อมูล items_summary ช่วง {start_date} ถึง {end_date}...")
    update_progress(key, "fetching", 0, 0)
    
    # แก้ไข: เปลี่ยน UNION subquery เป็น LEFT JOIN แยก (เช่นเดียวกับ sync_items)
    # และใช้ CAST AS DECIMAL แทน SIGNED เพื่อป้องกัน bigint overflow
    mysql_query = """
    SELECT 
        CASE 
            WHEN o.an IS NOT NULL THEN 'ผู้ป่วยใน'
            ELSE 'ผู้ป่วยนอก'
        END AS visit_type,
        i.name AS item_group,
        COALESCE(di.name, ndi.name, '-') AS item_common_name,
        '2569' AS byear,
        CAST(YEAR(o.rxdate) + 543 AS CHAR(4)) AS year,
        LPAD(MONTH(o.rxdate), 2, '0') AS month,
        LPAD(DAY(o.rxdate), 2, '0') AS date,
        SUM(CAST(COALESCE(o.qty, 0) AS DECIMAL(20,1))) AS quantity,
        SUM(CAST(COALESCE(o.sum_price, 0) AS DECIMAL(12,2))) AS price
    FROM 
        opitemrece o
        LEFT JOIN income i ON i.income = o.income
        LEFT JOIN drugitems di ON di.icode = o.icode
        LEFT JOIN nondrugitems ndi ON ndi.icode = o.icode
    WHERE 
        o.rxdate >= %s
        AND o.rxdate < %s
    GROUP BY    
        visit_type,
        item_common_name,
        item_group,
        year,
        month,
        date
    """
    
    try:
        mysql_conn = get_mysql_connection()
        with mysql_conn.cursor() as mysql_cur:
            mysql_cur.execute(mysql_query, (start_date, end_date))
            rows = mysql_cur.fetchall()
        mysql_conn.close()
        
        total_rows = len(rows)
        if total_rows == 0:
            logger.info("ไม่พบข้อมูล items_summary ใหม่")
            update_progress(key, "completed", 0, 0)
            return 0
            
        logger.info(f"ดึงข้อมูลจาก MySQL สำเร็จ {total_rows} แถว กำลังประมวลผล...")
        update_progress(key, "inserting", 0, total_rows)
        
        last_update = get_current_timestamp()
        
        insert_query = """
        INSERT INTO items_summary_by_2569 (
            total_quantity, total_price, last_update, visit_type, 
            item_common_name, item_group, byear, year, month, date
        ) VALUES %s;
        """
        
        pg_conn = get_pg_connection()
        chunk_size = 500
        processed = 0
        
        with pg_conn.cursor() as pg_cur:
            # ลบประวัติเดิมของวันที่ตรงกันเพื่อเริ่มดึงรอบใหม่
            distinct_days = list(set([(r.get("year"), r.get("month"), r.get("date")) for r in rows]))
            for yr, mn, dt in distinct_days:
                pg_cur.execute("DELETE FROM items_summary_by_2569 WHERE year = %s AND month = %s AND date = %s", (yr, mn, dt))
            
            for i in range(0, total_rows, chunk_size):
                chunk = rows[i:i + chunk_size]
                data = [
                    (
                        r.get("quantity"), r.get("price"), last_update, r.get("visit_type"),
                        r.get("item_common_name"), r.get("item_group"), r.get("byear"), r.get("year"),
                        r.get("month"), r.get("date")
                    )
                    for r in chunk
                ]
                execute_values(pg_cur, insert_query, data)
                processed += len(chunk)
                update_progress(key, "inserting", processed, total_rows)
            pg_conn.commit()
            
        pg_conn.close()
        logger.info(f"บันทึกข้อมูล items_summary ลง Postgres สำเร็จ {total_rows} แถว")
        update_progress(key, "completed", total_rows, total_rows)
        return total_rows
        
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดในการรัน sync_items_summary: {e}")
        update_progress(key, "error", 0, 0, str(e))
        raise e

def sync_clinicmember_fullname(start_date, end_date):
    """4. ดึงข้อมูลทะเบียนผู้ป่วยคลินิกโรคเรื้อรัง (Fullname) -> clinicmember_fullname"""
    key = "clinicmember_fullname"
    logger.info(f"เริ่มดึงข้อมูล clinicmember_fullname ช่วง {start_date} ถึง {end_date}...")
    update_progress(key, "fetching", 0, 0)
    
    mysql_query = """
    SELECT
      CASE 
        WHEN pt.sex='1' THEN 'ชาย'
        WHEN pt.sex='2' THEN 'หญิง' 
        ELSE 'ไม่ระบุ' 
      END AS sexname,
      pt.fname AS fname_masked,
      pt.lname AS lname_masked,
      pt.birthday,
      pt.addrpart,
      TIMESTAMPDIFF(YEAR, pt.birthday, clm.lastvisit) AS age_year,  
      clm.*,
      LPAD(pt.moopart, 2, '0') AS village,
      tmb.name AS district_name,
      amp.name AS amphur_name,
      chw.name AS changwat_name,
      cl.NAME AS clinic_name,
      cls.clinic_member_status_name
    FROM
      clinicmember clm
      INNER JOIN patient pt ON clm.hn = pt.hn
      INNER JOIN clinic cl ON clm.clinic = cl.clinic
      INNER JOIN clinic_member_status cls ON clm.clinic_member_status_id = cls.clinic_member_status_id
      LEFT JOIN thaiaddress tmb ON tmb.chwpart = pt.chwpart AND tmb.amppart = pt.amppart AND tmb.tmbpart = pt.tmbpart AND tmb.codetype = '3'
      LEFT JOIN thaiaddress amp ON amp.chwpart = pt.chwpart AND amp.amppart = pt.amppart AND amp.tmbpart = '00' AND amp.codetype = '2'
      LEFT JOIN thaiaddress chw ON chw.chwpart = pt.chwpart AND chw.amppart = '00' AND chw.tmbpart = '00' AND chw.codetype = '1'
    WHERE
      clm.lastvisit >= %s
      AND clm.lastvisit < %s
    """
    
    try:
        mysql_conn = get_mysql_connection()
        with mysql_conn.cursor() as mysql_cur:
            mysql_cur.execute(mysql_query, (start_date, end_date))
            rows = mysql_cur.fetchall()
        mysql_conn.close()
        
        total_rows = len(rows)
        if total_rows == 0:
            logger.info("ไม่พบข้อมูล clinicmember_fullname ใหม่")
            update_progress(key, "completed", 0, 0)
            return 0
            
        logger.info(f"ดึงข้อมูลจาก MySQL สำเร็จ {total_rows} แถว กำลังบันทึกแบบแบ่งเป็นส่วน...")
        update_progress(key, "inserting", 0, total_rows)
        
        lastexec = get_current_timestamp()
        
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as pg_cur:
            pg_cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'clinicmember_fullname'")
            target_cols = [col[0] for col in pg_cur.fetchall()]
            
        columns_to_insert = [col for col in target_cols if col != 'id']
        insert_query = f"INSERT INTO clinicmember_fullname ({', '.join(columns_to_insert)}) VALUES %s"
        
        mapping = {
            "clinic_name": "disease_name",
            "age_year": "age_year",
            "fname_masked": "fname_masked",
            "lname_masked": "lname_masked",
            "birthday": "birthday",
            "addrpart": "addrpart",
            "sexname": "sexname",
            "village": "village",
            "district_name": "district_name",
            "amphur_name": "amphur_name",
            "changwat_name": "changwat_name",
            "clinic_member_status_name": "clinic_member_status_name"
        }
        
        chunk_size = 500
        processed = 0
        
        with pg_conn.cursor() as pg_cur:
            # ลบข้อมูลเก่าก่อนเพื่อป้องกันซ้ำ
            hns = list(set([r.get("hn") for r in rows if r.get("hn")]))
            if hns:
                pg_cur.execute("DELETE FROM clinicmember_fullname WHERE hn = ANY(%s) AND querystartdate = %s", (hns, start_date))
                
            for i in range(0, total_rows, chunk_size):
                chunk = rows[i:i + chunk_size]
                data = []
                for r in chunk:
                    row_data = []
                    for col in columns_to_insert:
                        if col == "lastexec":
                            val = lastexec
                        elif col == "querystartdate":
                            val = start_date
                        elif col == "queryenddate":
                            val = end_date
                        elif col == "age_y":
                            val = r.get("age_y") or r.get("age_year")
                        else:
                            mysql_key = mapping.get(col, col)
                            val = r.get(mysql_key)
                        
                        if isinstance(val, (datetime.date, datetime.datetime)):
                            val = val.strftime("%Y-%m-%d %H:%M:%S" if isinstance(val, datetime.datetime) else "%Y-%m-%d")
                        row_data.append(val)
                    data.append(tuple(row_data))
                
                execute_values(pg_cur, insert_query, data)
                processed += len(chunk)
                update_progress(key, "inserting", processed, total_rows)
                
            # อัปเดตที่อยู่
            update_query = """
            UPDATE clinicmember_fullname AS cl
            SET 
              h_name = h.h_name
            FROM h_office_coverage AS h
            WHERE cl.district_name = h.district_name
              AND cl.village = h.village
              AND (cl.h_name IS NULL OR cl.h_name = '');
            """
            pg_cur.execute(update_query)
            pg_conn.commit()
            
        pg_conn.close()
        logger.info(f"บันทึกข้อมูล clinicmember_fullname และแมป h_name สำเร็จ {total_rows} แถว")
        update_progress(key, "completed", total_rows, total_rows)
        return total_rows
        
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดในการรัน sync_clinicmember_fullname: {e}")
        update_progress(key, "error", 0, 0, str(e))
        raise e

def sync_clinicmember_main(start_date, end_date):
    """5. ดึงข้อมูลทะเบียนผู้ป่วยคลินิกโรคเรื้อรัง (Main - เข้ารหัสชื่อ) -> clinicmember"""
    key = "clinicmember_main"
    logger.info(f"เริ่มดึงข้อมูล clinicmember_main ช่วง {start_date} ถึง {end_date}...")
    update_progress(key, "fetching", 0, 0)
    
    mysql_query = """
    SELECT
      CASE 
        WHEN pt.sex='1' THEN 'ชาย'
        WHEN pt.sex='2' THEN 'หญิง' 
        ELSE 'ไม่ระบุ' 
      END AS sexname,
      CONCAT(CONVERT(SUBSTRING(pt.fname, 1, 1) USING utf8mb4), MD5(pt.fname)) AS fname_masked,
      CONCAT(CONVERT(SUBSTRING(pt.lname, 1, 1) USING utf8mb4), MD5(pt.lname)) AS lname_masked,
      pt.birthday,
      pt.addrpart,
      TIMESTAMPDIFF(YEAR, pt.birthday, clm.lastvisit) AS age_year,  
      clm.*,
      LPAD(pt.moopart, 2, '0') AS village,
      tmb.name AS district_name,
      amp.name AS amphur_name,
      chw.name AS changwat_name,
      cl.NAME AS clinic_name,
      cls.clinic_member_status_name
    FROM
      clinicmember clm
      INNER JOIN patient pt ON clm.hn = pt.hn
      INNER JOIN clinic cl ON clm.clinic = cl.clinic
      INNER JOIN clinic_member_status cls ON clm.clinic_member_status_id = cls.clinic_member_status_id
      LEFT JOIN thaiaddress tmb ON tmb.chwpart = pt.chwpart AND tmb.amppart = pt.amppart AND tmb.tmbpart = pt.tmbpart AND tmb.codetype = '3'
      LEFT JOIN thaiaddress amp ON amp.chwpart = pt.chwpart AND amp.amppart = pt.amppart AND amp.tmbpart = '00' AND amp.codetype = '2'
      LEFT JOIN thaiaddress chw ON chw.chwpart = pt.chwpart AND chw.amppart = '00' AND chw.tmbpart = '00' AND chw.codetype = '1'
    WHERE
      clm.lastvisit >= %s
      AND clm.lastvisit < %s
    """
    
    try:
        mysql_conn = get_mysql_connection()
        with mysql_conn.cursor() as mysql_cur:
            mysql_cur.execute(mysql_query, (start_date, end_date))
            rows = mysql_cur.fetchall()
        mysql_conn.close()
        
        total_rows = len(rows)
        if total_rows == 0:
            logger.info("ไม่พบข้อมูล clinicmember ใหม่")
            update_progress(key, "completed", 0, 0)
            return 0
            
        logger.info(f"ดึงข้อมูลจาก MySQL สำเร็จ {total_rows} แถว กำลังบันทึก...")
        update_progress(key, "inserting", 0, total_rows)
        
        lastexec = get_current_timestamp()
        
        pg_conn = get_pg_connection()
        with pg_conn.cursor() as pg_cur:
            pg_cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'clinicmember'")
            target_cols = [col[0] for col in pg_cur.fetchall()]
            
        columns_to_insert = [col for col in target_cols if col != 'id']
        insert_query = f"INSERT INTO clinicmember ({', '.join(columns_to_insert)}) VALUES %s"
        
        mapping = {
            "clinic_name": "disease_name",
            "age_year": "age_year",
            "fname_masked": "fname_masked",
            "lname_masked": "lname_masked",
            "birthday": "birthday",
            "addrpart": "addrpart",
            "sexname": "sexname",
            "village": "village",
            "district_name": "district_name",
            "amphur_name": "amphur_name",
            "changwat_name": "changwat_name",
            "clinic_member_status_name": "clinic_member_status_name"
        }
        
        chunk_size = 500
        processed = 0
        
        with pg_conn.cursor() as pg_cur:
            hns = list(set([r.get("hn") for r in rows if r.get("hn")]))
            if hns:
                pg_cur.execute("DELETE FROM clinicmember WHERE hn = ANY(%s) AND querystartdate = %s", (hns, start_date))
                
            for i in range(0, total_rows, chunk_size):
                chunk = rows[i:i + chunk_size]
                data = []
                for r in chunk:
                    row_data = []
                    for col in columns_to_insert:
                        if col == "lastexec":
                            val = lastexec
                        elif col == "querystartdate":
                            val = start_date
                        elif col == "queryenddate":
                            val = end_date
                        elif col == "age_y":
                            val = r.get("age_y") or r.get("age_year")
                        else:
                            mysql_key = mapping.get(col, col)
                            val = r.get(mysql_key)
                        
                        if isinstance(val, (datetime.date, datetime.datetime)):
                            val = val.strftime("%Y-%m-%d %H:%M:%S" if isinstance(val, datetime.datetime) else "%Y-%m-%d")
                        row_data.append(val)
                    data.append(tuple(row_data))
                
                execute_values(pg_cur, insert_query, data)
                processed += len(chunk)
                update_progress(key, "inserting", processed, total_rows)
                
            update_query = """
            UPDATE clinicmember AS cl
            SET 
              h_name = h.h_name
            FROM h_office_coverage AS h
            WHERE cl.district_name = h.district_name
              AND cl.village = h.village
              AND (cl.h_name IS NULL OR cl.h_name = '');
            """
            pg_cur.execute(update_query)
            pg_conn.commit()
            
        pg_conn.close()
        logger.info(f"บันทึกข้อมูล clinicmember และแมป h_name สำเร็จ {total_rows} แถว")
        update_progress(key, "completed", total_rows, total_rows)
        return total_rows
        
    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดในการรัน sync_clinicmember_main: {e}")
        update_progress(key, "error", 0, 0, str(e))
        raise e


def sync_clinicmember_labvisit(start_date, end_date):
    """6. ดึงข้อมูล LAB result ของผู้ป่วยคลินิก DM/HT และบันทึกลง Postgres Table: clinicmember_labvisit_result"""
    key = "clinicmember_labvisit"
    logger.info(f"เริ่มดึงข้อมูล lab visit (DM/HT) ช่วง {start_date} ถึง {end_date}...")
    update_progress(key, "fetching", 0, 0)

    # คิวรี่เดียวกับ n8n workflow — pivot lab results ของผู้ป่วย DM/HT
    mysql_query = """
    SELECT
        o.hn,
        o.vn,
        cm.number AS clinic_member_number,
        clinic.oldcode AS clinic,
        o.vstdate AS visit_date,
        TRIM(o.cc) AS cc,
        o.bps AS bp_bps_value,
        o.bpd AS bp_bpd_value,
        MAX(CASE WHEN ilab.provis_labcode = '0531601' THEN l.lab_order_result END) AS hba1c,
        MAX(CASE WHEN ilab.provis_labcode = '0531102' THEN l.lab_order_result END) AS dtx,
        MAX(CASE WHEN ilab.provis_labcode = '0531002' THEN l.lab_order_result END) AS fbs,
        MAX(CASE WHEN ilab.provis_labcode = '0531005' THEN l.lab_order_result END) AS cbc,
        MAX(CASE WHEN ilab.provis_labcode = '0541402' THEN l.lab_order_result END) AS ldl,
        MAX(CASE WHEN ilab.provis_labcode = '0541602' THEN l.lab_order_result END) AS cholesterol,
        MAX(CASE WHEN ilab.provis_labcode = '0581904' THEN l.lab_order_result END) AS egfr,
        MAX(CASE WHEN ilab.provis_labcode = '0581902' THEN l.lab_order_result END) AS creatinine,
        MAX(CASE WHEN ilab.provis_labcode = '0546602' THEN l.lab_order_result END) AS triglyceride,
        MAX(CASE WHEN ilab.provis_labcode = '0440204' THEN l.lab_order_result END) AS microalbuminuria
    FROM (
        SELECT vn, hn, vstdate, cc, bps, bpd
        FROM opdscreen
        WHERE vstdate >= %s
          AND vstdate < %s
    ) o
    LEFT JOIN clinicmember cm ON o.hn = cm.hn
    INNER JOIN clinic ON clinic.clinic = cm.clinic
    INNER JOIN lab_head lh ON lh.vn = o.vn
    INNER JOIN lab_order l ON l.lab_order_number = lh.lab_order_number
    INNER JOIN lab_items ilab ON ilab.lab_items_code = l.lab_items_code
    WHERE UPPER(clinic.oldcode) IN ('DM','HT')
    GROUP BY
        o.vn, o.hn, cm.number, clinic.oldcode, o.vstdate, o.cc, o.bps, o.bpd
    ORDER BY
        o.vstdate DESC, o.hn ASC
    """

    try:
        mysql_conn = get_mysql_connection()
        with mysql_conn.cursor() as mysql_cur:
            mysql_cur.execute(mysql_query, (start_date, end_date))
            rows = mysql_cur.fetchall()
        mysql_conn.close()

        total_rows = len(rows)
        if total_rows == 0:
            logger.info("ไม่พบข้อมูล lab visit (DM/HT) ใหม่")
            update_progress(key, "completed", 0, 0)
            return 0

        logger.info(f"ดึงข้อมูลจาก MySQL สำเร็จ {total_rows} แถว กำลังบันทึกแบบแบ่งส่วน...")
        update_progress(key, "inserting", 0, total_rows)

        lastexec = get_current_timestamp()

        insert_query = """
        INSERT INTO clinicmember_labvisit_result (
            hn, vn, clinic_member_number, clinic, visit_date, cc,
            bp_bps_value, bp_bpd_value,
            hba1c, dtx, fbs, cbc, ldl, cholesterol, egfr, creatinine, triglyceride, microalbuminuria,
            lastexec, querystartdate, queryenddate
        ) VALUES %s;
        """

        pg_conn = get_pg_connection()
        chunk_size = 500
        processed = 0

        with pg_conn.cursor() as pg_cur:
            # ลบข้อมูลเก่าช่วงวันที่นี้ก่อน
            pg_cur.execute(
                "DELETE FROM clinicmember_labvisit_result WHERE querystartdate = %s AND queryenddate = %s",
                (start_date, end_date)
            )

            for i in range(0, total_rows, chunk_size):
                chunk = rows[i:i + chunk_size]
                data = [
                    (
                        r.get("hn"), r.get("vn"), r.get("clinic_member_number"), r.get("clinic"),
                        r.get("visit_date"), r.get("cc"),
                        r.get("bp_bps_value"), r.get("bp_bpd_value"),
                        r.get("hba1c"), r.get("dtx"), r.get("fbs"), r.get("cbc"),
                        r.get("ldl"), r.get("cholesterol"), r.get("egfr"), r.get("creatinine"),
                        r.get("triglyceride"), r.get("microalbuminuria"),
                        lastexec, start_date, end_date
                    )
                    for r in chunk
                ]
                execute_values(pg_cur, insert_query, data)
                processed += len(chunk)
                update_progress(key, "inserting", processed, total_rows)
            pg_conn.commit()

        pg_conn.close()
        logger.info(f"บันทึกข้อมูล lab visit (DM/HT) ลง Postgres สำเร็จ {total_rows} แถว")
        update_progress(key, "completed", total_rows, total_rows)
        return total_rows

    except Exception as e:
        logger.error(f"เกิดข้อผิดพลาดในการรัน sync_clinicmember_labvisit: {e}")
        update_progress(key, "error", 0, 0, str(e))
        raise e


# ── Mapping: ชื่อตาราง → ฟังก์ชันซิงค์ ──
SYNC_FUNCTIONS = {
    "opd_visit": sync_opd_visit,
    "items": sync_items,
    "items_summary": sync_items_summary,
    "clinicmember_fullname": sync_clinicmember_fullname,
    "clinicmember_main": sync_clinicmember_main,
    "clinicmember_labvisit": sync_clinicmember_labvisit,
}

# ── Mapping: ชื่อตาราง → ชื่อจริงใน PostgreSQL ──
TABLE_MAP = {
    "opd_visit": "opd_visit",
    "items": "items",
    "items_summary": "items_summary_by_2569",
    "clinicmember_fullname": "clinicmember_fullname",
    "clinicmember_main": "clinicmember",
    "clinicmember_labvisit": "clinicmember_labvisit_result",
}


def run_full_etl(start_date, end_date, tables=None, empty_tables=None):
    """รันกระบวนการ ETL ตามที่เลือก พร้อมตรวจสอบและบันทึกประวัติ
    
    Args:
        start_date: วันที่เริ่มต้น (str, YYYY-MM-DD)
        end_date: วันที่สิ้นสุด (str, YYYY-MM-DD)  
        tables: รายชื่อตารางที่ต้องการซิงค์ (list of str)
                ถ้า None หรือ [] จะซิงค์ทั้งหมด
        empty_tables: รายชื่อตารางที่ต้องการล้างข้อมูลก่อนซิงค์ (list of str)
                      ถ้าไม่ต้องการล้าง ให้ส่ง None หรือ []
    """
    # ถ้าไม่ระบุตาราง → ซิงค์ทั้งหมด
    if not tables:
        tables = ALL_TABLES
    
    # ถ้าไม่ระบุ empty_tables → [] (ไม่ล้าง)
    if not empty_tables:
        empty_tables = []
    
    logger.info(f"============ เริ่มต้นกระบวนการ ETL ({start_date} ถึง {end_date}) ============")
    logger.info(f"📋 ตารางที่เลือก: {', '.join(tables)}")
    if empty_tables:
        logger.warning(f"🗑️ ตารางที่เลือกให้ล้างข้อมูลก่อน: {', '.join(empty_tables)}")
    
    # ── เช็คว่าตาราง audit มีอยู่หรือไม่ ──
    ensure_sync_audit_table()
    
    # ── แสดงประวัติการซิงค์ครั้งล่าสุด ──
    last_range = get_last_sync_range()
    if last_range:
        logger.info(f"📅 ครั้งล่าสุดที่ซิงค์: {last_range['start_date']} ถึง {last_range['end_date']}"
                     f" (สถานะ: {last_range['status']}, {last_range['total_records'] or 0} records)")
    
    # ── ตรวจสอบว่าช่วงวันที่นี้ซิงค์ไปแล้วหรือยัง (ถ้ามี empty_tables จะ bypass) ──
    if not empty_tables and is_date_range_synced(start_date, end_date):
        msg = f"⚠️ ช่วงวันที่ {start_date} ถึง {end_date} ได้ทำการซิงค์ไปแล้ว จะข้ามการดำเนินการ"
        logger.warning(msg)
        raise ValueError(msg)
    
    # ── บันทึกจุดเริ่มต้น ──
    audit_id = sync_audit_start(start_date, end_date)
    
    reset_progress()
    results = {}
    has_error = False
    
    # ── ถ้ามี empty_tables → ล้างข้อมูลเฉพาะตารางที่เลือกก่อน ──
    if empty_tables:
        logger.warning("🗑️ เริ่มล้างข้อมูลตารางปลายทางที่เลือก...")
        try:
            pg_conn = get_pg_connection()
            with pg_conn.cursor() as cur:
                for table_name in empty_tables:
                    pg_table = TABLE_MAP.get(table_name)
                    if pg_table:
                        cur.execute(f"DELETE FROM {pg_table}")
                        logger.warning(f"   🗑️ ล้างตาราง {pg_table} เรียบร้อย")
                pg_conn.commit()
            pg_conn.close()
            logger.warning("✅ ล้างข้อมูลตารางปลายทางเสร็จสิ้น")
        except Exception as e:
            logger.error(f"❌ ล้างข้อมูลล้มเหลว: {e}")
            raise
    
    # ── รันเฉพาะตารางที่เลือก ──
    for table_name in tables:
        if table_name not in SYNC_FUNCTIONS:
            logger.warning(f"⚠️ ไม่รู้จักตาราง '{table_name}' จะข้าม")
            continue
        
        try:
            logger.info(f"▶️  กำลังซิงค์ {table_name}...")
            results[table_name] = SYNC_FUNCTIONS[table_name](start_date, end_date)
        except Exception as e:
            results[f"{table_name}_error"] = str(e)
            logger.error(f"ล้มเหลวที่ขั้นตอน sync_{table_name}")
            has_error = True
    
    # ── คำนวณจำนวน records ทั้งหมด ──
    total_recs = sum(v for k, v in results.items() if not k.endswith("_error") and isinstance(v, (int, float)))
    
    # ── อัปเดต audit ──
    if has_error:
        error_msgs = [v for k, v in results.items() if k.endswith("_error")]
        sync_audit_fail(audit_id, " | ".join(error_msgs))
    else:
        sync_audit_success(audit_id, total_recs)
    
    logger.info(f"============ เสร็จสิ้นกระบวนการ ETL ทั้งหมด ============")
    return results
