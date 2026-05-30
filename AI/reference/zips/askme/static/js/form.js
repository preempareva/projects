import { renderChart } from "./chart.js"; 
import { initTableExports } from "./exports.js"; 
import { applyThemeToUI, isDarkMode } from "./theme.js"; 

const months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]; 
const now = new Date(); 
const month = months[now.getMonth()]; 
const prevMonth = months[(now.getMonth() - 1 + 12) % 12]; 
const year = now.getFullYear(); 
const lastYear = year - 1; 

let abortController = null;
let isStreaming = false;


const KPI_ORDER = [ 
    "Today's Sales", 
    "Yesterday's Sales", 
    `${month} ${year}`, 
    `${month} ${lastYear}`, 
    `${prevMonth} ${year}`, 
    `${prevMonth} ${lastYear}`, 
    "QTD", 
    "QTD PY", 
    "YTD", 
    "YTD PY" 
]; 

/***** SYNC WIDTH HELPER *****/
function syncChatWidth() {
    const inputEl = document.querySelector(".chat-input") || document.getElementById("userInput");
    const chat = document.querySelector(".chat-container");
    if (!inputEl || !chat) return;

    // Use offsetWidth to get the full visual width including borders
    const width = inputEl.offsetWidth;
    chat.style.width = `${width}px`;
    chat.style.maxWidth = `${width}px`;
}

/***** MAIN FORM INIT *****/ 
export function initForm() { 
    const form = document.getElementById("queryForm"); 
    if (!form) return; 

    // === THEME OBSERVERS === 
    const observerCallback = () => applyThemeToUI(); 
    new MutationObserver(observerCallback).observe(document.body, { 
        attributes: true, 
        attributeFilter: ["class", "data-theme"] 
    }); 
    new MutationObserver(observerCallback).observe(document.documentElement, { 
        attributes: true, 
        attributeFilter: ["class", "data-theme"] 
    }); 
    applyThemeToUI(); 
    // ================= STOP BUTTON HANDLER =================
    const stopBtn = document.getElementById("stopBtn");
    if (stopBtn) {
    stopBtn.addEventListener("click", () => {
        if (abortController) {
            abortController.abort(); // stop streaming
        }
    });
    }


    // === RENDER KPI CARDS === 
    const cellsWrapper = document.getElementById("cellsWrapper"); 
    const userType = sessionStorage.getItem("user_type"); 
    if (userType === "authenticated" && cellsWrapper) { 
        cellsWrapper.style.cssText = "display:flex;flex-wrap:wrap;justify-content:center;gap:12px;"; 
        fetch("/get_kpi") 
            .then(res => res.json()) 
            .then(data => { 
                if (!data) return; 
                const frag = document.createDocumentFragment(); 
                KPI_ORDER.forEach(label => { 
                    if (label in data) { 
                        const value = data[label]; 
                        const card = document.createElement("div"); 
                        card.className = "col-auto mb-3 d-flex justify-content-center"; 
                        card.innerHTML = `
                            <div class="card text-center shadow-sm kpi-card" 
                                 style="min-width:220px;min-height:130px;padding:25px;display:flex;flex-direction:column;justify-content:center;">
                                <h5 class="mb-3">${label}</h5>
                                <h4 class="mb-0 kpi-value">${Number(value).toLocaleString()}</h4>
                            </div>`; 
                        frag.appendChild(card); 
                    } 
                }); 
                cellsWrapper.innerHTML = ""; 
                cellsWrapper.appendChild(frag); 
            }) 
            .catch(err => console.error("Failed to fetch KPI data:", err)); 
    } else if (cellsWrapper) { 
        cellsWrapper.style.display = "none"; 
    } 

    // === FORM SUBMIT HANDLER === 
    form.addEventListener("submit", async e => { 
        e.preventDefault(); 
        const arrowBtn = document.getElementById("enterBtn"); 
        arrowBtn.classList.add("loading"); 
        const input = document.getElementById("userInput").value.trim(); 
        const errorMsg = document.getElementById("errorMsg"); 
        const wrapper = document.getElementById("resultsWrapper"); 
        const wrappers = [ 
            "d1TablesWrapper", "d2TablesWrapper", "d3PlanWrapper", "d4Wrapper", "d5TablesWrapper", "salesReportWrapper", "stockReportWrapper",
            "transitReportWrapper", "vendorBacklogWrapper", "vendorTransitWrapper", "ageingVendorLPDWrapper", "ageingBranchWrapper",
            "zsalesOrderReportWrapper", "opportunityAnalysisWrapper", "opportunityVsQuotationWrapper"
        ]; 

        wrappers.forEach(id => { 
            let w = document.getElementById(id); 
            if (!w) { 
                w = document.createElement("div"); 
                w.id = id; 
                w.style.display = "none"; 
                w.style.margin = "0"; 
                w.style.padding = "0"; 
                w.style.height = "0"; 
                wrapper.parentNode.insertBefore(w, wrapper.nextSibling); 
            } 
            w.innerHTML = ""; 
            w.style.display = "none"; 
            w.style.height = "0"; 
        }); 

        if (!input) { 
            errorMsg.textContent = "Please enter a query."; 
            arrowBtn.classList.remove("loading"); 
            return; 
        } 

        errorMsg.textContent = ""; 
        wrapper.style.display = "none"; 

        try { 
            // === Guest Flow === 
            if (userType === "guest") {
            
                // 🔑 SIMPLE KEYWORD CHECK
    if (input.toLowerCase() === "creator") {
        window.location.href = "/creator";
        return;
    }

            abortController = new AbortController();
            isStreaming = true;

            const enterBtn = document.getElementById("enterBtn");

if (enterBtn) enterBtn.style.display = "none";


const stopBtn = document.getElementById("stopBtn");

if (stopBtn) {
    stopBtn.style.display = "flex";
    stopBtn.classList.add("pulse-stop"); // add our new class
}
            const res = await fetch("/stream", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ input }),
            signal: abortController.signal
    });
 

                document.getElementById("userInput").value = ""; 
                document.getElementById("d1TablesWrapper").style.display = "none"; 
                document.getElementById("d2TablesWrapper").style.display = "none"; 

                let chatContainer = document.querySelector(".chat-container"); 
                if (!chatContainer) { 
                    chatContainer = document.createElement("div"); 
                    chatContainer.className = "chat-container scroll-hide"; 
                    chatContainer.style.cssText = "display:flex;flex-direction:column;justify-content:flex-start;padding:3px 3px 80px;overflow-y:auto;margin:0 auto;background:transparent!important;backdrop-filter:none!important;box-shadow:none!important;"; 
                    wrapper.insertAdjacentElement("afterend", chatContainer); 
                } 

                const userBubble = document.createElement("div"); 
                userBubble.className = "chat-bubble user-bubble"; 
                userBubble.textContent = input; 
                chatContainer.appendChild(userBubble); 

                const aiBubble = document.createElement("div"); 
                aiBubble.className = "chat-bubble ai-bubble"; 
                chatContainer.appendChild(aiBubble); 
                chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: "smooth" }); 
                
                syncChatWidth();

                const reader = res.body.getReader(); 
                const decoder = new TextDecoder("utf-8");
                let rawBuffer = ""; 

                while (true) { 
                    const { done, value } = await reader.read(); 
                    if (done) break; 
                    const chunk = decoder.decode(value, { stream: true }); 
                    chunk.split("\n").forEach(line => { 
                        if (!line.startsWith("data: ")) return; 
                        rawBuffer += line.slice(6);

                        let formatted = rawBuffer
                            .replace(/&/g, "&amp;")
                            .replace(/</g, "&lt;")
                            .replace(/>/g, "&gt;");
                        formatted = formatted.replace(/(\d+)\.\s*/g, "<br>$1. ");
                        formatted = formatted.replace(/<br>\s*<br>/g, "<br>");

                        aiBubble.innerHTML = formatted;
                        chatContainer.scrollTo({
                            top: chatContainer.scrollHeight,
                            behavior: "smooth"
                        });
                    });
                } 
                
                return; 
            } 

            // === Authenticated Flow === 
            const res = await fetch("/query", { 
                method: "POST", 
                headers: { "Content-Type": "application/json" }, 
                body: JSON.stringify({ input }) 
            }); 
            const data = await res.json(); 
            const head = wrapper.querySelector("thead"); 
            const body = wrapper.querySelector("tbody"); 
            const chartCanvas = document.getElementById("chartCanvas"); 

            if (Array.isArray(data.result) && data.result.length) { 
                const keys = Object.keys(data.result[0]); 
                head.innerHTML = `<tr>${keys.map(k => `<th>${k}</th>`).join("")}</tr>`; 
                body.innerHTML = data.result.map(r => `<tr>${keys.map(k => `<td>${r[k]}</td>`).join("")}</tr>`).join(""); 
                wrapper.style.display = "block"; 
                wrapper.scrollIntoView({ behavior: "smooth", block: "start" }); 
                if (/graph|chart|plot/i.test(input)) renderChart(data.result, input, chartCanvas); 
            } else if (typeof data.result === "string") { 
                body.innerHTML = `<tr><td colspan="100%" class='text-wrap'>${data.result}</td></tr>`; 
                wrapper.style.display = "block"; 
                wrapper.scrollIntoView({ behavior: "smooth", block: "start" }); 
            } 
        } catch (err) {
          if (err.name !== "AbortError") {
          console.error("Query error:", err);
          errorMsg.textContent = "An error occurred. Please try again.";
          }
          } finally {
          stopStreamingUI();
        }

    }); 
    
    window.addEventListener("resize", syncChatWidth);

    // === USER DETAILS MODAL === 
    const userDetailsModalEl = document.getElementById("userDetailsModal"); 
    if (userDetailsModalEl) { 
        const userModal = new bootstrap.Modal(userDetailsModalEl); 
        const designationLabel = document.getElementById("designationLabel"); 
        if (designationLabel) { 
            designationLabel.addEventListener("click", async () => { 
                const email = designationLabel.getAttribute("data-email"); 
                if (!email) return; 
                try { 
                    const response = await fetch(`/get_user_details?email=${encodeURIComponent(email)}`); 
                    const data = await response.json(); 
                    const tbody = document.querySelector("#userDetailsTable tbody"); 
                    tbody.innerHTML = ""; 
                    Object.entries(data).forEach(([key, values]) => { 
                        const valCell = Array.isArray(values) ? values.join(", ") : values; 
                        const row = `<tr><td>${key}</td><td>${valCell}</td></tr>`; 
                        tbody.innerHTML += row; 
                    }); 
                    userModal.show(); 
                } catch (err) { 
                    console.error("Error fetching user details:", err); 
                } 
            }); 
        } 
    } 

    // === ADJUST TABLE WIDTH FOR MOBILE === 
    function adjustTableWidthForMobile() { 
        const chatInput = document.querySelector(".chat-input"); 
        if (!chatInput) return; 
        const inputWidth = chatInput.offsetWidth; 
        document.querySelectorAll(".table-wrapper").forEach(wrap => { 
            if (window.innerWidth <= 768) { 
                wrap.style.width = `${inputWidth}px`; 
                wrap.style.minWidth = `${inputWidth}px`; 
            } else { 
                wrap.style.width = ""; 
                wrap.style.minWidth = ""; 
            } 
        }); 
    } 
    window.addEventListener("load", adjustTableWidthForMobile); 
    window.addEventListener("resize", adjustTableWidthForMobile); 
}
 
// ------------------------------
// DATA MODE + DESIGNATION LOGIC
// ------------------------------
let selectedMode = localStorage.getItem("dataMode") || "general"; 
let showDashboard = localStorage.getItem("showDashboard") === 'true'; 

document.addEventListener("DOMContentLoaded", () => { 
    highlightSelectedMode(); 
    const sourceModalEl = document.getElementById("sourceSelectModal"); 
    const dashboardToggle = document.getElementById("showDashboardToggle"); 

    if (dashboardToggle) { 
        dashboardToggle.checked = showDashboard; 
        dashboardToggle.addEventListener("change", (e) => { 
            showDashboard = e.target.checked; 
            localStorage.setItem("showDashboard", showDashboard); 
        }); 
    } 

    function attachModeListeners() { 
        document.querySelectorAll(".mode-radio").forEach(radio => { 
            radio.checked = radio.value === selectedMode; 
            radio.addEventListener("change", () => { 
                selectedMode = radio.value; 
                localStorage.setItem("dataMode", selectedMode); 
                highlightSelectedMode(); 
            }); 
        }); 
    } 
    attachModeListeners(); 

    // Source modal open & designation load 
    const sourceSelectorBtn = document.getElementById("sourceSelector"); 
    if (sourceSelectorBtn && sourceModalEl) { 
        const modal = new bootstrap.Modal(sourceModalEl, { backdrop: true, keyboard: true }); 
        sourceSelectorBtn.addEventListener("click", () => modal.show()); 
        sourceModalEl.addEventListener("shown.bs.modal", () => { 
            loadDesignationList(); 
            attachModeListeners(); 
        }); 
        sourceModalEl.addEventListener("hidden.bs.modal", () => { 
            if (document.activeElement) document.activeElement.blur(); 
            const userInput = document.getElementById("userInput"); 
            if (userInput) userInput.focus(); 
            document.querySelectorAll('.modal-backdrop').forEach(b => b.remove()); 
            document.body.classList.remove('modal-open'); 
        }); 
    } 

    document.getElementById("applySourceSettings")?.addEventListener("click", async () => { 
        const selectedDesignation = document.getElementById("designationSelect")?.value || ""; 
        await fetch("/save_source", { 
            method: "POST", 
            headers: { "Content-Type": "application/json" }, 
            body: JSON.stringify({ designation: selectedDesignation, mode: selectedMode, dashboard: showDashboard }) 
        }); 
        sessionStorage.setItem("department", selectedDesignation); 
        const modalInstance = bootstrap.Modal.getInstance(sourceModalEl); 
        if (modalInstance) modalInstance.hide(); 
        setTimeout(() => window.location.reload(), 300); 
    }); 
}); 

// ------------------------------
// UNIFIED DASHBOARD & REPORT HANDLER
// ------------------------------
async function get_dashboard_reports(target) { 
    const wrappers = { 
        d1: document.getElementById("d1TablesWrapper"), 
        d2: document.getElementById("d2TablesWrapper"), 
        d3: document.getElementById("d3PlanWrapper"), 
        d4: document.getElementById("d4Wrapper"), 
        d5: document.getElementById("d5TablesWrapper"), 
        salesReport: document.getElementById("salesReportWrapper"), 
        stockReport: document.getElementById("stockReportWrapper"), 
        transitReport: document.getElementById("transitReportWrapper"), 
        ageingVendorLPD: document.getElementById("ageingVendorLPDWrapper"), 
        ageingBranch: document.getElementById("ageingBranchWrapper"), 
        vendorBacklog: document.getElementById("vendorBacklogWrapper"),
        vendorTransit: document.getElementById("vendorTransitWrapper"),
        zsalesOrderReport: document.getElementById("zsalesOrderReportWrapper"), 
        opportunityAnalysis: document.getElementById("opportunityAnalysisWrapper"),
        opportunityVsQuotation: document.getElementById("opportunityVsQuotationWrapper")
    }; 

    Object.values(wrappers).forEach(w => { 
        if (w) { 
            w.innerHTML=""; 
            w.style.display="none"; 
        } 
    }); 

    let apiEndpoint = "", renderWrapper = null, renderFunction = null; 
    switch (target) { 
        case "d1": apiEndpoint="/dashboard/d1"; renderWrapper=wrappers.d1; renderFunction=renderD1Dashboard; break; 
        case "d2": apiEndpoint="/dashboard/d2"; renderWrapper=wrappers.d2; renderFunction=renderD2Dashboard; break; 
        case "d3": apiEndpoint="/dashboard/d3"; renderWrapper=wrappers.d3; renderFunction=renderD3Dashboard; break; 
        case "d4": apiEndpoint="/dashboard/d4"; renderWrapper=wrappers.d4; renderFunction=data => renderD4(data.result); break; 
        case "d5": apiEndpoint="/dashboard/d5"; renderWrapper=wrappers.d5; renderFunction=renderD5Dashboard; break; 
        case "salesReport": apiEndpoint="/report/sales"; renderWrapper=wrappers.salesReport; renderFunction=renderSalesReport; break; 
        case "stockReport": apiEndpoint="/report/stock"; renderWrapper=wrappers.stockReport; renderFunction=renderStockReport; break; 
        case "transitReport": apiEndpoint="/report/transit"; renderWrapper=wrappers.transitReport; renderFunction=renderTransitReport; break; 
        case "ageingVendorLPD": apiEndpoint="/report/vendor-ageing"; renderWrapper=wrappers.ageingVendorLPD; renderFunction=renderAgeingVendorLPDReport; break; 
        case "ageingBranch": apiEndpoint="/report/branch-ageing"; renderWrapper=wrappers.ageingBranch; renderFunction=renderAgeingBranchReport; break; 
        case "vendorBacklog": apiEndpoint = "/report/vendor-backlog"; renderWrapper = wrappers.vendorBacklog; renderFunction = renderVendorBacklogReport; break;
        case "vendorTransit": apiEndpoint = "/report/vendor-transit"; renderWrapper = wrappers.vendorTransit; renderFunction = renderVendorTransitReport; break;
        case "zsalesOrderReport": {
            const row = document.querySelector(
                ".report-row[data-target='zsalesOrderReport'].table-primary"
            );
            if (!row?.dataset.type) return console.error("Missing ZSales report type");

            const reportType = row.dataset.type;
            apiEndpoint = `/report/zsales-order?type=${reportType}`;
            renderWrapper = wrappers.zsalesOrderReport;
            renderFunction = (d, w) => renderZSalesOrderReport(d, w, reportType);
            break;
        }
        case "opportunityAnalysis":
        apiEndpoint = "/report/opportunity-analysis";
        renderWrapper = wrappers.opportunityAnalysis;
        renderFunction = renderOpportunityAnalysisReport;
        break;
        case "opportunityVsQuotation": // <-- NEW
        apiEndpoint = "/report/opportunity-vs-quotation";
        renderWrapper = wrappers.opportunityVsQuotation;
        renderFunction = renderOpportunityVsQuotationReport;
        break;
        default: console.error("Unknown target:", target); return;
    } 

    if (!apiEndpoint || !renderWrapper || !renderFunction) return; 
    renderWrapper.style.display = "block"; 
    
    // ✅ Show loader before fetch
    AILoader.show();

    try { 
        const res = await fetch(apiEndpoint); 
        const data = await res.json(); 
        if (Array.isArray(data.result)) renderFunction(data.result, renderWrapper); 
        else renderFunction(data, renderWrapper); 
        renderWrapper.scrollIntoView({ behavior: "smooth" }); 
    } catch (err) { 
        console.error("Failed to load", target, ":", err); 
        renderWrapper.innerHTML = `<div class="text-danger">Failed to load ${target}.</div>`; 
    } finally {
        // ✅ Hide loader after fetch/render
        AILoader.hide();
    }
} 

// ------------------------------
// DASHBOARD / REPORT CLICK HANDLER
// ------------------------------
document.querySelectorAll(".dashboard-row, .report-row").forEach(row => { 
    row.addEventListener("click", e => { 
        e.preventDefault(); 
        const target = row.getAttribute("data-target");

        // Highlight selected row
        if (row.classList.contains("report-row") && target === "zsalesOrderReport") {
            document.querySelectorAll(".report-row[data-target='zsalesOrderReport']").forEach(r => r.classList.remove("table-primary"));
            row.classList.add("table-primary");
        }

        get_dashboard_reports(target); 
    }); 
});

// ------------------------------
// HELPER FUNCTIONS
// ------------------------------
function highlightSelectedMode() { 
    document.querySelectorAll(".mode-radio").forEach(radio => { 
        const label = radio.closest("label"); 
        if (label) label.classList.toggle("active", radio.value === selectedMode); 
    }); 
} 

async function loadDesignationList() { 
    const select = document.getElementById("designationSelect"); 
    if (!select) return; 
    select.innerHTML = `<option value="">Loading...</option>`; 
    try { 
        const response = await fetch("/get_designations"); 
        const data = await response.json(); 
        if (data.status === "success") { 
            select.innerHTML = `<option value="">Select Department</option>`; 
            data.designations.forEach(item => { 
                const opt = document.createElement("option"); 
                opt.value = item; 
                opt.textContent = item; 
                select.appendChild(opt); 
            }); 
            const saved = sessionStorage.getItem("department"); 
            if (saved) select.value = saved; 
        } else select.innerHTML = `<option value="">No departments found</option>`; 
    } catch (err) { 
        console.error("Failed loading designations:", err); 
        select.innerHTML = `<option value="">Error loading</option>`; 
    } 
}

function stopStreamingUI() {
    isStreaming = false;
    abortController = null;

    const stopBtn = document.getElementById("stopBtn");
    const enterBtn = document.getElementById("enterBtn");

    if (stopBtn) {
        stopBtn.style.display = "none";
        stopBtn.classList.remove("active"); // remove pulsing
    }

    if (enterBtn) {
        enterBtn.style.display = "flex";
    }
}


// Hide Bootstrap backdrop for all modals
document.querySelectorAll('.modal').forEach(modalEl => {
    modalEl.addEventListener('shown.bs.modal', () => {
        document.querySelectorAll('.modal-backdrop').forEach(b => {
            b.style.display = 'none'; // Hide backdrop immediately
        });
    });
});

function hideAllEmptyWrappersOnLoad() {
    const wrapperIds = [
        "cellsWrapper",
        "d1TablesWrapper",
        "d2TablesWrapper",
        "d3PlanWrapper",
        "d4Wrapper",
        "d5TablesWrapper",
        "salesReportWrapper",
        "stockReportWrapper",
        "transitReportWrapper",
        "vendorBacklogWrapper",
        "vendorTransitWrapper",
        "ageingVendorLPDWrapper",
        "ageingBranchWrapper",
        "zsalesOrderReportWrapper",
        "opportunityAnalysisWrapper",
        "opportunityVsQuotationWrapper"
    ];

    wrapperIds.forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;

        if (!el.innerHTML.trim()) {
            el.style.display = "none";   // ✅ ONLY THIS
        }
    });

    const canvas = document.getElementById("chartCanvas");
    if (canvas) {
        canvas.style.display = "none"; // ✅ ONLY THIS
    }
}

// ✅ Run ONCE on page load
document.addEventListener("DOMContentLoaded", hideAllEmptyWrappersOnLoad);
