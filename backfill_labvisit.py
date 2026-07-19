"""
Backfill script: รันเฉพาะ sync_clinicmember_labvisit แบ่งเป็นปีๆ
ตั้งแต่ 2023-01-01 ถึง 2026-07-16
"""
import sys
import datetime
import time
from app.sync import (
    sync_clinicmember_labvisit, ensure_sync_audit_table,
    sync_audit_start, sync_audit_success, sync_audit_fail,
    get_last_sync_range, is_date_range_synced, logger
)

def run_year(year_start, year_end):
    """รัน backfill สำหรับ 1 ช่วงปี"""
    print(f"\n{'='*60}")
    print(f"📆 {year_start} → {year_end}")
    print(f"{'='*60}")

    if is_date_range_synced(year_start, year_end):
        print(f"⏭️  ข้าม (ซิงค์ไปแล้ว)")
        return 0

    audit_id = sync_audit_start(year_start, year_end)
    try:
        t0 = time.time()
        total = sync_clinicmember_labvisit(year_start, year_end)
        elapsed = time.time() - t0
        sync_audit_success(audit_id, total)
        print(f"✅ {total} แถว ({elapsed:.1f}s)")
        return total
    except Exception as ex:
        sync_audit_fail(audit_id, str(ex))
        print(f"❌ {ex}")
        return -1

if __name__ == "__main__":
    print("🏥 Backfill: clinicmember_labvisit_result")
    print("📅 2023-01-01 ถึง 2026-07-16")
    ensure_sync_audit_table()

    last_range = get_last_sync_range()
    if last_range:
        print(f"📋 ครั้งล่าสุดที่ซิงค์: {last_range['start_date']} ถึง {last_range['end_date']} ({last_range['total_records'] or 0} records)")

    total_all = 0
    results = []

    # รันทีละปี
    for s, e, label in [
        ("2023-01-01", "2024-01-01", "ปี 2023"),
        ("2024-01-01", "2025-01-01", "ปี 2024"),
        ("2025-01-01", "2026-01-01", "ปี 2025"),
        ("2026-01-01", "2026-07-16", "ปี 2026 (ถึง 16 ก.ค.)"),
    ]:
        print(f"\n▶️  กำลังรัน {label}")
        res = run_year(s, e)
        results.append((label, s, e, res))
        if isinstance(res, int) and res > 0:
            total_all += res

    print(f"\n{'='*60}")
    print(f"📊 สรุป Backfill")
    for label, s, e, res in results:
        if res >= 0:
            print(f"   ✅ {label} ({s}→{e}): {res} แถว")
        else:
            print(f"   ❌ {label} ({s}→{e}): ล้มเหลว")
    print(f"   รวมทั้งหมด: {total_all} แถว")
    print(f"{'='*60}")
