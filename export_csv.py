import csv
import sys
from app.database import get_mysql_connection

def export_opd_visit_sample():
    print("⏳ กำลังดึงข้อมูลตัวอย่าง OPD Visit จาก HOSxP (MySQL)...")
    query = """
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
      LPAD(DAY(ovst.vstdate), 2, '0') AS date_visit
    FROM
      ovst
      INNER JOIN patient ON ovst.hn = patient.hn
      INNER JOIN opdscreen ON ovst.vn = opdscreen.vn
      INNER JOIN ovstdiag ON ovst.vn = ovstdiag.vn
      LEFT JOIN thaiaddress tmb ON tmb.chwpart = patient.chwpart AND tmb.amppart = patient.amppart AND tmb.tmbpart = patient.tmbpart AND tmb.codetype = '3'
      LEFT JOIN thaiaddress amp ON amp.chwpart = patient.chwpart AND amp.amppart = patient.amppart AND amp.tmbpart = '00' AND amp.codetype = '2'
      LEFT JOIN thaiaddress chw ON chw.chwpart = patient.chwpart AND chw.amppart = '00' AND chw.tmbpart = '00' AND chw.codetype = '1'
    LIMIT 50;
    """
    
    try:
        conn = get_mysql_connection()
        with conn.cursor() as cur:
            cur.execute(query)
            rows = cur.fetchall()
        conn.close()
        
        if not rows:
            print("❌ ไม่พบข้อมูลในตารางต้นทาง")
            return
            
        csv_file = "/Users/chin/n8n_ETL/sample_opd_visit.csv"
        # ใช้ utf-8-sig เพื่อเปิดใช้งานภาษาไทยบน Microsoft Excel ได้ทันทีโดยไม่เพี้ยน
        with open(csv_file, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            
        print(f"🟢 ดึงข้อมูลและบันทึกไฟล์เสร็จสิ้น: {csv_file} (จำนวน {len(rows)} แถว)")
        
    except Exception as e:
        print(f"🔴 ข้อผิดพลาด: {e}")

def export_items_sample():
    print("⏳ กำลังดึงข้อมูลตัวอย่าง Items (ค่าใช้จ่าย) จาก HOSxP (MySQL)...")
    query = """
    SELECT 
        o.hn AS HN,
        o.vn AS vn,
        CAST(COALESCE(o.qty, 0) AS DECIMAL(11,1)) AS quantity,
        CAST(COALESCE(o.sum_price, 0) AS DECIMAL(11,2)) AS Price,
        i.name AS item_group,
        o.rxdate AS rxdate
    FROM 
        opitemrece o
        LEFT JOIN income i ON i.income = o.income
    LIMIT 50;
    """
    
    try:
        conn = get_mysql_connection()
        with conn.cursor() as cur:
            cur.execute(query)
            rows = cur.fetchall()
        conn.close()
        
        if not rows:
            print("❌ ไม่พบข้อมูลในตารางต้นทาง")
            return
            
        csv_file = "/Users/chin/n8n_ETL/sample_items.csv"
        with open(csv_file, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            
        print(f"🟢 ดึงข้อมูลและบันทึกไฟล์เสร็จสิ้น: {csv_file} (จำนวน {len(rows)} แถว)")
        
    except Exception as e:
        print(f"🔴 ข้อผิดพลาด: {e}")

if __name__ == "__main__":
    export_opd_visit_sample()
    export_items_sample()
