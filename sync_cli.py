import argparse
import datetime
import sys
from app.sync import run_full_etl, get_last_sync_range, logger, ALL_TABLES

def show_last_sync_info():
    """แสดงประวัติการซิงค์ครั้งล่าสุด"""
    last_range = get_last_sync_range()
    if last_range:
        status_emoji = "✅" if last_range["status"] == "completed" else "❌"
        print(f"{status_emoji} ครั้งล่าสุดที่ซิงค์: {last_range['start_date']} ถึง {last_range['end_date']}"
              f" ({last_range['total_records'] or 0} records)")
    else:
        print("📭 ยังไม่มีประวัติการซิงค์")

def main():
    parser = argparse.ArgumentParser(description="Hospital ETL Command Line Interface (CLI)")
    parser.add_argument("--start", help="วันที่เริ่มต้นดึงข้อมูล (YYYY-MM-DD) เช่น 2026-07-01")
    parser.add_argument("--end", help="วันที่สิ้นสุดการดึงข้อมูล (YYYY-MM-DD) เช่น 2026-07-02")
    parser.add_argument("--tables", help=f"เลือกตารางที่ต้องการซิงค์ คั่นด้วยคอมม่า เช่น opd_visit,items (มีทั้งหมด: {', '.join(ALL_TABLES)})")
    parser.add_argument("--empty-tables", help=f"เลือกตารางที่ต้องการล้างข้อมูลก่อนซิงค์ คั่นด้วยคอมม่า (มีทั้งหมด: {', '.join(ALL_TABLES)})")
    args = parser.parse_args()
    
    # ── แสดงประวัติการซิงค์ครั้งล่าสุดเสมอ ──
    print("📋 ประวัติการซิงค์:")
    show_last_sync_info()
    print()
    
    # ── จัดการวันที่ ──
    if args.start or args.end:
        if not args.start or not args.end:
            print("⚠️ ข้อผิดพลาด: หากระบุกำหนดวันเอง ต้องส่งทั้ง --start และ --end")
            sys.exit(1)
        start_date = args.start
        end_date = args.end
    else:
        today = datetime.date.today()
        yesterday = today - datetime.timedelta(days=1)
        start_date = yesterday.strftime("%Y-%m-%d")
        end_date = today.strftime("%Y-%m-%d")
        print(f"🕒 โหมดอัตโนมัติ: กำลังดำเนินการซิงค์ข้อมูลย้อนหลัง 1 วัน ({start_date} ถึง {end_date})")
    
    # ── จัดการตารางที่เลือก ──
    tables = None
    if args.tables:
        tables = [t.strip() for t in args.tables.split(",")]
        # ตรวจสอบว่าชื่อตารางถูกต้อง
        invalid = [t for t in tables if t not in ALL_TABLES]
        if invalid:
            print(f"❌ ไม่รู้จักตาราง: {', '.join(invalid)}")
            print(f"   ตารางที่มี: {', '.join(ALL_TABLES)}")
            sys.exit(1)
        print(f"📋 เลือกตาราง: {', '.join(tables)}")
    else:
        print(f"📋 ตารางทั้งหมด: {', '.join(ALL_TABLES)}")
    
    # ── จัดการตารางที่ต้องการล้างข้อมูลก่อนซิงค์ ──
    empty_tables = None
    if args.empty_tables:
        empty_tables = [t.strip() for t in args.empty_tables.split(",")]
        invalid = [t for t in empty_tables if t not in ALL_TABLES]
        if invalid:
            print(f"❌ ไม่รู้จักตาราง: {', '.join(invalid)}")
            print(f"   ตารางที่มี: {', '.join(ALL_TABLES)}")
            sys.exit(1)
        print(f"🗑️  ตารางที่เลือกให้ล้างข้อมูลก่อนซิงค์: {', '.join(empty_tables)}")
        confirm = input("   ยืนยันล้างข้อมูล? (yes/no): ").strip().lower()
        if confirm != "yes":
            print("❌ ยกเลิกการทำงาน")
            sys.exit(0)
        
    try:
        print(f"🚀 เริ่มกระบวนการ ETL จาก HOSxP ไปยัง DW ช่วง {start_date} ถึง {end_date}...")
        results = run_full_etl(start_date, end_date, tables, empty_tables)
        print("\n==============================================")
        print("🎉 เสร็จสิ้นกระบวนการประมวลผลข้อมูล!")
        print("==============================================")
        
        has_error = False
        for k, v in results.items():
            if k.endswith("_error"):
                print(f"  ❌ {k}: {v}")
                has_error = True
            else:
                print(f"  ✅ {k}: {v} แถวประมวลผลสำเร็จ")
        print("==============================================")
        
        if has_error:
            sys.exit(1)
            
    except ValueError as ve:
        # กรณีช่วงวันที่ซิงค์ไปแล้ว (ValueError จาก run_full_etl)
        print(f"ℹ️  {ve}")
        print("✅ ไม่จำเป็นต้องดำเนินการใดๆ เพิ่มเติม")
    except Exception as e:
        print(f"💥 เกิดข้อผิดพลาดร้ายแรงระหว่างกระบวนการ: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
