document.addEventListener("DOMContentLoaded", () => {
    // 1. อ้างอิงอิลิเมนต์ในหน้าจอ
    const serverStatusDot = document.getElementById("server-status-dot");
    const serverStatusText = document.getElementById("server-status-text");
    
    const statusMysql = document.getElementById("status-mysql");
    const statusPg = document.getElementById("status-pg");
    
    const nextRun = document.getElementById("next-run");
    const cronExpr = document.getElementById("cron-expr");
    const lastSyncTime = document.getElementById("last-sync-time");
    
    const startDateInput = document.getElementById("start-date");
    const endDateInput = document.getElementById("end-date");
    const btnSync = document.getElementById("btn-sync");
    const btnSyncText = document.getElementById("btn-sync-text");
    const btnSyncLoader = document.getElementById("btn-sync-loader");
    
    const logOutput = document.getElementById("log-output");
    const autoScroll = document.getElementById("auto-scroll");
    const btnRefreshLog = document.getElementById("btn-refresh-log");
    
    const globalSuccessRate = document.getElementById("global-success-rate");
    
    // อ้างอิง Checkbox เลือกตาราง
    const tblCheckboxes = document.querySelectorAll(".tbl-checkbox");
    const btnSelectAll = document.getElementById("btn-select-all");
    const btnDeselectAll = document.getElementById("btn-deselect-all");
    
    // อ้างอิง Checkbox ล้างข้อมูล
    const emptyCheckboxes = document.querySelectorAll(".empty-checkbox-input");
    const btnEmptySelectAll = document.getElementById("btn-empty-select-all");
    const btnEmptyDeselectAll = document.getElementById("btn-empty-deselect-all");

    // Select All / Deselect All สำหรับเลือกซิงค์
    if (btnSelectAll) {
        btnSelectAll.addEventListener("click", () => {
            tblCheckboxes.forEach(cb => cb.checked = true);
        });
    }
    if (btnDeselectAll) {
        btnDeselectAll.addEventListener("click", () => {
            tblCheckboxes.forEach(cb => cb.checked = false);
        });
    }
    
    // Select All / Deselect All สำหรับล้างข้อมูล
    if (btnEmptySelectAll) {
        btnEmptySelectAll.addEventListener("click", () => {
            emptyCheckboxes.forEach(cb => cb.checked = true);
        });
    }
    if (btnEmptyDeselectAll) {
        btnEmptyDeselectAll.addEventListener("click", () => {
            emptyCheckboxes.forEach(cb => cb.checked = false);
        });
    }

    // กำหนดวันที่เริ่มต้นในช่องเลือก (เริ่มต้นเป็นวันนี้และเมื่อวาน)
    const today = new Date();
    const yesterday = new Date(today);
    yesterday.setDate(yesterday.getDate() - 1);
    
    startDateInput.value = formatDate(yesterday);
    endDateInput.value = formatDate(today);

    // 2. ฟังก์ชันช่วยจัดฟอร์แมตวันที่ (yyyy-mm-dd)
    function formatDate(date) {
        const d = new Date(date);
        let month = '' + (d.getMonth() + 1);
        let day = '' + d.getDate();
        const year = d.getFullYear();

        if (month.length < 2) month = '0' + month;
        if (day.length < 2) day = '0' + day;

        return [year, month, day].join('-');
    }

    // 3. ดึงสถานะระบบ (Status)
    async function updateStatus() {
        try {
            const res = await fetch("/api/status");
            if (!res.ok) throw new Error("Server response not OK");
            const data = await res.json();
            
            // อัปเดตสถานะของเซิร์ฟเวอร์หลัก
            serverStatusDot.className = "dot green";
            serverStatusText.textContent = "เชื่อมต่อระบบควบคุมสำเร็จ";
            
            // อัปเดตสถานะการเชื่อมต่อฐานข้อมูล
            updateDatabaseBadge(statusMysql, data.db_connection.mysql, data.db_connection.mysql_err);
            updateDatabaseBadge(statusPg, data.db_connection.postgres, data.db_connection.postgres_err);
            
            // อัปเดตข้อมูล Scheduler
            cronExpr.textContent = data.scheduler.cron_expression || "-";
            nextRun.textContent = data.scheduler.next_run_time ? formatDisplayDateTime(data.scheduler.next_run_time) : "ไม่ได้ตั้งเวลา";
            
            // อัปเดตสถานะการ Sync
            lastSyncTime.textContent = data.sync_status.last_sync_time ? formatDisplayDateTime(data.sync_status.last_sync_time) : "ยังไม่มีการดึงข้อมูล";
            
            // อัปเดตช่วงวันที่ล่าสุดที่ดึง
            const lastSyncRange = document.getElementById("last-sync-range");
            if (lastSyncRange && data.last_sync_range) {
                const lr = data.last_sync_range;
                const emoji = lr.status === "completed" ? "✅" : "❌";
                lastSyncRange.textContent = `${lr.start_date} ถึง ${lr.end_date} (${emoji} ${lr.total_records || 0} records)`;
            } else if (lastSyncRange) {
                lastSyncRange.textContent = "ยังไม่มีการดึงข้อมูล";
            }
            
            // อัปเดตอัตราความสำเร็จคิวรี่สะสม
            if (globalSuccessRate) {
                globalSuccessRate.textContent = `${data.query_success_rate}%`;
            }
            
            // อัปเดตความคืบหน้าของรายตาราง (Sync Progress)
            if (data.sync_progress) {
                updatePipelineProgress(data.sync_progress);
            }
            
            if (data.sync_status.is_running) {
                // กำลังทำงานอยู่
                btnSync.disabled = true;
                btnSyncText.textContent = "ระบบกำลังโอนถ่ายข้อมูลและเขียนทับปลายทาง...";
                btnSyncLoader.classList.remove("hidden");
                startDateInput.disabled = true;
                endDateInput.disabled = true;
            } else {
                // สถานะว่าง (Idle)
                btnSync.disabled = false;
                btnSyncText.textContent = "🚀 เริ่มประมวลผลข้อมูลย้อนหลัง";
                btnSyncLoader.classList.add("hidden");
                startDateInput.disabled = false;
                endDateInput.disabled = false;
            }
            
        } catch (err) {
            console.error("Error fetching status:", err);
            serverStatusDot.className = "dot red";
            serverStatusText.textContent = "ขาดการติดต่อกับเซิร์ฟเวอร์ควบคุม";
            
            statusMysql.className = "badge red";
            statusMysql.textContent = "ไม่สามารถเชื่อมต่อได้";
            statusPg.className = "badge red";
            statusPg.textContent = "ไม่สามารถเชื่อมต่อได้";
        }
    }

    // ฟังก์ชันย่อยสำหรับอัปเดต Badge ฐานข้อมูล
    function updateDatabaseBadge(element, isOk, errorMsg) {
        if (isOk) {
            element.className = "badge green";
            element.textContent = "ออนไลน์ (Online)";
            element.title = "เชื่อมต่อสำเร็จ";
        } else {
            element.className = "badge red";
            element.textContent = "ออฟไลน์ (Error)";
            element.title = errorMsg || "ไม่สามารถเชื่อมต่อฐานข้อมูลได้";
        }
    }

    // ฟังก์ชันช่วยจัดรูปแบบวันที่ในการแสดงผล
    function formatDisplayDateTime(dateTimeStr) {
        if (!dateTimeStr) return "-";
        return dateTimeStr.replace("T", " ").split(".")[0];
    }

    // ฟังก์ชันอัปเดตแถบความคืบหน้าของแต่ละตารางปลายทาง
    function updatePipelineProgress(progressData) {
        for (const [key, job] of Object.entries(progressData)) {
            const itemEl = document.getElementById(`item-${key}`);
            const barEl = document.getElementById(`pb-${key}`);
            const textEl = document.getElementById(`pt-${key}`);
            
            if (itemEl && barEl && textEl) {
                // 1. อัปเดตความยาวแถบเปอร์เซ็นต์ (ความคืบหน้าการ insert)
                barEl.style.width = `${job.progress}%`;
                
                // 2. ปรับเปลี่ยนคลาสตามสเตตัสเพื่อสลับสีแถบ (Teal, Amber, Green, Red)
                itemEl.className = `pipeline-item status-${job.status}`;
                
                // 3. แสดงคำอธิบายความคืบหน้า
                if (job.status === "idle") {
                    textEl.textContent = "รอรันระบบ (Idle)";
                } else if (job.status === "fetching") {
                    textEl.textContent = "กำลังคิวรี่ข้อมูลจาก MySQL HOSxP...";
                } else if (job.status === "inserting") {
                    textEl.textContent = `นำเข้า ${job.processed.toLocaleString()}/${job.total.toLocaleString()} แถว (${job.progress}%)`;
                } else if (job.status === "completed") {
                    textEl.textContent = `เสร็จสมบูรณ์ (${job.total.toLocaleString()} แถว)`;
                } else if (job.status === "error") {
                    // แสดงข้อผิดพลาดหากเกิดปัญหาขึ้น
                    textEl.textContent = `ล้มเหลว: ${job.error ? job.error.substring(0, 30) : "ข้อผิดพลาดฐานข้อมูล"}`;
                    textEl.title = job.error || "";
                }
            }
        }
    }

    // 4. ดึงบันทึกการทำงาน (Log)
    async function fetchLogs() {
        try {
            const res = await fetch("/api/logs?lines=60");
            const data = await res.json();
            
            // เคลียร์ Log เก่า
            logOutput.innerHTML = "";
            
            if (data.logs && data.logs.length > 0) {
                data.logs.forEach(line => {
                    const lineEl = document.createElement("div");
                    lineEl.className = "log-line";
                    
                    if (line.includes("[ERROR]")) {
                        lineEl.classList.add("error");
                    } else if (line.includes("[WARNING]")) {
                        lineEl.classList.add("warning");
                    } else if (line.includes("[INFO]")) {
                        lineEl.classList.add("info");
                    } else {
                        lineEl.classList.add("system");
                    }
                    
                    lineEl.textContent = line;
                    logOutput.appendChild(lineEl);
                });
                
                // เลื่อนลงล่างสุดอัตโนมัติ (ถ้าเลือกไว้)
                if (autoScroll.checked) {
                    logOutput.scrollTop = logOutput.scrollHeight;
                }
            } else {
                logOutput.innerHTML = '<div class="log-line system">ไม่มีบันทึกข้อมูลในขณะนี้</div>';
            }
        } catch (err) {
            console.error("Error fetching logs:", err);
        }
    }

    // 5. เหตุการณ์เมื่อกดปุ่ม Sync
    btnSync.addEventListener("click", async () => {
        const start = startDateInput.value;
        const end = endDateInput.value;
        
        if (!start || !end) {
            alert("กรุณาระบุช่วงวันที่เริ่มต้นและสิ้นสุดการดึงข้อมูลให้ครบถ้วน");
            return;
        }
        
        if (new Date(start) >= new Date(end)) {
            alert("วันที่เริ่มต้น ต้องน้อยกว่า วันที่สิ้นสุด");
            return;
        }
        
        // อ่านค่าตารางที่เลือกจาก Checkbox
        const checkedTables = [...document.querySelectorAll(".tbl-checkbox:checked")].map(cb => cb.value);
        const totalTables = document.querySelectorAll(".tbl-checkbox").length;
        const selectedTables = checkedTables.length === totalTables ? null : checkedTables;
        
        // อ่านค่าตารางที่ต้องการล้างข้อมูล
        const checkedEmpty = [...document.querySelectorAll(".empty-checkbox-input:checked")].map(cb => cb.value);
        const emptyTables = checkedEmpty.length > 0 ? checkedEmpty : null;
        
        const confirmMsg = `ยืนยันการเริ่มประมวลผลข้อมูลช่วงวันที่ ${start} ถึง ${end}? (ข้อมูลเก่าใน PostgreSQL ของช่วงวันที่ระบุจะถูกล้างและดึงทับใหม่)`;
        if (!confirm(confirmMsg)) return;
        
        try {
            btnSync.disabled = true;
            btnSyncText.textContent = "กำลังส่งคำสั่งเข้าระบบ...";
            
            const res = await fetch("/api/sync", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ 
                    startDate: start, 
                    endDate: end, 
                    tables: selectedTables,
                    emptyTables: emptyTables
                })
            });
            
            const data = await res.json();
            
            if (data.status === "success") {
                // เปลี่ยนสถานะทันทีบน UI
                btnSyncText.textContent = "กำลังซิงค์ข้อมูลในเบื้องหลัง...";
                btnSyncLoader.classList.remove("hidden");
                setTimeout(updateStatus, 500);
                setTimeout(fetchLogs, 1000);
            } else {
                alert("ไม่สามารถรันระบบได้: " + data.message);
                btnSync.disabled = false;
                btnSyncText.textContent = "🚀 เริ่มประมวลผลข้อมูลย้อนหลัง";
            }
        } catch (err) {
            console.error("Error triggering sync:", err);
            alert("ไม่สามารถส่งคำสั่งเชื่อมต่อหลังบ้านได้");
            btnSync.disabled = false;
            btnSyncText.textContent = "🚀 เริ่มประมวลผลข้อมูลย้อนหลัง";
        }
    });

    // ปุ่มรีเฟรช Log ด้วยตนเอง
    btnRefreshLog.addEventListener("click", fetchLogs);

    // 6. ตั้งรอบการทำงานสืบค้นข้อมูลอัตโนมัติ (Polling)
    updateStatus();
    fetchLogs();
    
    // รีเฟรชสถานะทุกๆ 2 วินาทีเพื่อความเรียลไทม์ของแถบเปอร์เซ็นต์
    setInterval(updateStatus, 2000);
    // รีเฟรช Log ทุกๆ 2.5 วินาที
    setInterval(fetchLogs, 2500);
});
