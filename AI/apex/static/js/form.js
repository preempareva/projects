import { renderChart } from "./chart.js";
import { clearSalesAssistantResponse, getActiveBusinessModule, initSalesWorkspace, renderSalesAssistantResponse, syncSalesWorkspaceMode } from "./salesAssistantV2.js";
import { applyThemeToUI } from "./theme.js";
import { renderSalesReport, renderStockReport, renderTransitReport, renderAgeingVendorLPDReport, renderAgeingBranchReport, renderVendorBacklogReport, renderVendorTransitReport, renderZSalesOrderReport, renderOpportunityAnalysisReport, renderOpportunityVsQuotationReport } from "./reports.js";

let abortController = null;
let isStreaming = false;
let selectedMode = localStorage.getItem("dataMode") || "general";
let modeSelectionPrimed = sessionStorage.getItem("apexModeSelected") === "true";
let showDashboard = localStorage.getItem("showDashboard") === 'true';
const numberFormatter = new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2
});

const MODE_LABELS = {
    general: "General AI",
    sap_hana: "SAP HANA",
    sales_intelligence: "Sales Assistant",
    documents: "Documents"
};

const MODE_HINTS = {
    general: "General AI is active. Best for conversation, writing support, and internal knowledge questions.",
    sap_hana: "SAP HANA is active. Best for direct live-business questions like sales, revenue, products, and month-wise checks.",
    sales_intelligence: "Sales Assistant is active. Best for trends, comparisons, chart-style answers, and recommendations.",
    documents: "Documents is active. Ask about the files attached to this workspace."
};

const MODE_PLACEHOLDERS = {
    general: "Ask Apex to write, explain, or summarize",
    sap_hana: "Ask a live SAP HANA business question",
    sales_intelligence: "Ask for a sales insight or comparison",
    documents: "Ask about attached PDF, Excel, or PPT files"
};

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

function refreshModeUI() {
    highlightSelectedMode();
    syncSalesWorkspaceMode(selectedMode);

    const badge = document.getElementById("activeModeBadge");
    if (badge) {
        badge.textContent = `${MODE_LABELS[selectedMode] || "General AI"} active`;
    }

    const hint = document.getElementById("apexModeHint");
    if (hint) {
        hint.textContent = MODE_HINTS[selectedMode] || MODE_HINTS.general;
    }

    document.querySelectorAll(".apex-mode-pill").forEach(button => {
        button.classList.toggle("is-active", button.dataset.mainMode === selectedMode);
    });

    const input = document.getElementById("userInput");
    if (input && !input.value.trim()) {
        input.placeholder = MODE_PLACEHOLDERS[selectedMode] || "Apex";
    }

    syncPromptBoard();
}

function syncPromptBoard() {
    const board = document.getElementById("apexPromptBoard");
    if (!board) return;
    board.style.display = "flex";
    board.querySelectorAll(".apex-prompt-card").forEach((card) => {
        card.style.display = "flex";
    });
    const placeholder = document.getElementById("apexPromptPlaceholder");
    if (placeholder) placeholder.style.display = "none";
}

function setSelectedMode(modeValue, explicitSelection = false) {
    selectedMode = modeValue || "general";
    localStorage.setItem("dataMode", selectedMode);
    if (explicitSelection) {
        modeSelectionPrimed = true;
        sessionStorage.setItem("apexModeSelected", "true");
    }
    document.querySelectorAll(".mode-radio").forEach(radio => {
        radio.checked = radio.value === selectedMode;
    });
    refreshModeUI();
}

function runPromptSuggestion(prompt, modeValue, autoSubmit = true) {
    const input = document.getElementById("userInput");
    const form = document.getElementById("queryForm");
    if (!input || !form) return;

    if (modeValue) {
        setSelectedMode(modeValue, true);
    }

    input.value = prompt;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();

    if (autoSubmit) {
        setTimeout(() => {
            if (form.requestSubmit) form.requestSubmit();
            else form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
        }, 60);
    }
}

function ensureChatContainer(wrapper) {
    let chatContainer = document.querySelector(".chat-container");
    if (!chatContainer) {
        chatContainer = document.createElement("div");
        chatContainer.className = "chat-container scroll-hide";
        chatContainer.style.cssText = "display:flex;flex-direction:column;justify-content:flex-start;padding:0 0 0.65rem;overflow-y:visible;margin:0 auto;background:transparent!important;backdrop-filter:none!important;box-shadow:none!important;";
        wrapper.insertAdjacentElement("beforebegin", chatContainer);
    }
    return chatContainer;
}

function appendChatBubbles(input, wrapper, thinkingText = "Working...") {
    const chatContainer = ensureChatContainer(wrapper);

    const userBubble = document.createElement("div");
    userBubble.className = "chat-bubble user-bubble";
    userBubble.textContent = input;
    chatContainer.appendChild(userBubble);

    const aiBubble = document.createElement("div");
    aiBubble.className = "chat-bubble ai-bubble";
    aiBubble.innerHTML = `<span class="thinking-pulse">${thinkingText}</span>`;
    chatContainer.appendChild(aiBubble);
    chatContainer.scrollTo({ top: chatContainer.scrollHeight, behavior: "smooth" });
    syncChatWidth();

    return { chatContainer, aiBubble };
}

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function markdownToHtml(text) {
    if (!text) return "";
    const lines = text.split("\n");
    let html = "";
    let i = 0;
    while (i < lines.length) {
        const line = lines[i].trim();
        if (line.startsWith("|") && line.endsWith("|")) {
            const tableLines = [];
            while (i < lines.length && lines[i].trim().startsWith("|")) {
                tableLines.push(lines[i].trim());
                i++;
            }
            const headers = tableLines[0].split("|").slice(1, -1).map(h => h.trim());
            let bodyStart = 1;
            if (tableLines.length > 1 && /^[\|\s:\-]+$/.test(tableLines[1])) bodyStart = 2;
            const rows = tableLines.slice(bodyStart).map(r => r.split("|").slice(1, -1).map(c => c.trim()));
            html += '<table class="md-table"><thead><tr>' + headers.map(h => '<th>' + escapeHtml(h) + '</th>').join('') + '</tr></thead>'
                + '<tbody>' + rows.map(r => '<tr>' + r.map(c => '<td>' + escapeHtml(c) + '</td>').join('') + '</tr>').join('') + '</tbody></table>';
        } else if (/^#{1,3}\s/.test(line)) {
            const level = line.match(/^(#{1,3})/)[1].length;
            const content = escapeHtml(line.replace(/^#{1,3}\s+/, ''));
            html += '<h' + level + ' class="md-heading">' + content + '</h' + level + '>';
            i++;
        } else {
            if (line) {
                const formatted = escapeHtml(line)
                    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
                    .replace(/\*(.+?)\*/g, '<em>$1</em>');
                html += '<p>' + formatted + '</p>';
            }
            i++;
        }
    }
    return html || escapeHtml(text);
}

function humanizeLabel(value) {
    const cleaned = String(value ?? "")
        .replace(/_/g, " ")
        .replace(/\s+/g, " ")
        .trim();

    if (!cleaned) return "Value";
    if (/^[A-Z0-9 ()/%-]+$/.test(cleaned)) return cleaned;
    return cleaned.replace(/\b\w/g, (char) => char.toUpperCase());
}

function isNumericLike(value) {
    if (typeof value === "number") return Number.isFinite(value);
    if (typeof value !== "string") return false;
    const trimmed = value.trim();
    return trimmed !== "" && /^-?\d+(\.\d+)?$/.test(trimmed);
}

function formatNumberValue(value) {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return escapeHtml(value);
    return numberFormatter.format(numeric);
}

function formatDateValue(value) {
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return escapeHtml(value);
    return escapeHtml(parsed.toLocaleString("en-IN", {
        dateStyle: "medium",
        timeStyle: value.includes("T") ? "short" : undefined
    }));
}

function formatCellValue(value, key = "") {
    if (value === null || value === undefined) {
        return "<span class='table-muted-cell'>—</span>";
    }

    if (Array.isArray(value)) {
        if (!value.length) return "<span class='table-muted-cell'>—</span>";
        return escapeHtml(value.join(", "));
    }

    if (typeof value === "number") {
        return formatNumberValue(value);
    }

    if (typeof value === "object") {
        return escapeHtml(JSON.stringify(value));
    }

    const trimmed = String(value).trim();
    if (!trimmed) {
        return "<span class='table-muted-cell'>—</span>";
    }

    if (/^\d{4}-\d{2}-\d{2}(T.*)?$/.test(trimmed)) {
        return formatDateValue(trimmed);
    }

    if (isNumericLike(trimmed) && /(value|revenue|sales|amount|qty|quantity|count|total|cr|rate|score)/i.test(String(key))) {
        return formatNumberValue(trimmed);
    }

    return escapeHtml(trimmed);
}

function normalizeStructuredRows(rawResult) {
    if (Array.isArray(rawResult)) {
        return rawResult.map((row) => {
            if (row && typeof row === "object" && !Array.isArray(row)) {
                return row;
            }
            return { Value: row };
        });
    }

    if (rawResult && typeof rawResult === "object") {
        return Object.entries(rawResult).map(([key, value]) => ({
            Metric: key,
            Value: value
        }));
    }

    return [];
}

function updateGeneralResultsMeta(data, rowCount, input) {
    const eyebrow = document.getElementById("generalResultsEyebrow");
    const title = document.getElementById("generalResultsTitle");
    const count = document.getElementById("generalResultsCount");

    if (eyebrow) {
        eyebrow.textContent = /sap_hana/i.test(data?.data_source || "")
            ? "SAP HANA output"
            : `${MODE_LABELS[selectedMode] || "Query"} output`;
    }

    if (title) {
        title.textContent = data?.title || `${MODE_LABELS[selectedMode] || "Query"} result`;
    }

    if (count) {
        count.textContent = rowCount > 0 ? `${rowCount} row${rowCount === 1 ? "" : "s"}` : "Text response";
        count.style.display = "inline-flex";
    }
}

function bindTableSearch({ inputId, tableId, countId, totalRows }) {
    const searchInput = document.getElementById(inputId);
    const table = document.getElementById(tableId);
    const countBadge = document.getElementById(countId);
    if (!searchInput || !table || !countBadge) return;

    const rows = Array.from(table.querySelectorAll("tbody tr"));
    if (!rows.length) {
        searchInput.value = "";
        searchInput.disabled = true;
        return;
    }

    searchInput.disabled = false;

    const applySearch = () => {
        const query = searchInput.value.trim().toLowerCase();
        let visibleRows = 0;

        rows.forEach((row) => {
            const rowText = row.innerText.toLowerCase();
            const matches = !query || rowText.includes(query);
            row.style.display = matches ? "" : "none";
            if (matches) visibleRows += 1;
        });

        countBadge.textContent = query
            ? `${visibleRows} of ${totalRows} rows`
            : `${totalRows} row${totalRows === 1 ? "" : "s"}`;
    };

    searchInput.oninput = applySearch;
    applySearch();
}

async function streamChatReply(input, aiBubble, chatContainer) {
    abortController = new AbortController();
    isStreaming = true;

    const enterBtn = document.getElementById("enterBtn");
    if (enterBtn) enterBtn.style.display = "none";

    const stopBtn = document.getElementById("stopBtn");
    if (stopBtn) {
        stopBtn.style.display = "flex";
        stopBtn.classList.add("pulse-stop");
    }

    const res = await fetch("/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input }),
        signal: abortController.signal
    });

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let streamBuffer = "";
    let rawBuffer = "";

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        streamBuffer += decoder.decode(value, { stream: true });
        const parts = streamBuffer.split("\n\n");
        streamBuffer = parts.pop();

        parts.forEach(msg => {
            if (!msg.trim()) return;

            let content = "";
            msg.split("\n").forEach(line => {
                if (line.startsWith("data: ")) {
                    content += line.slice(6);
                }
            });

            if (!content) return;

            if (content.includes("[Thinking...]")) {
                aiBubble.innerHTML = `<span class="thinking-pulse">Working...</span>`;
                return;
            }

            if (aiBubble.innerHTML.includes("thinking-pulse")) {
                aiBubble.innerHTML = "";
                rawBuffer = "";
            }

            rawBuffer += content.replace(/\\n/g, "\n");

            let formatted = rawBuffer
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;");

            formatted = formatted.replace(/\n\n/g, "<br><br>");
            formatted = formatted.replace(/\n/g, "<br>");
            formatted = formatted.replace(/(^|<br>)(\d+)\.\s+/g, "$1$2. ");

            aiBubble.innerHTML = formatted;
            chatContainer.scrollTo({
                top: chatContainer.scrollHeight,
                behavior: "smooth"
            });
        });
    }
}

function renderStructuredResult(data, input, wrapper) {
    const head = wrapper.querySelector("thead");
    const body = wrapper.querySelector("tbody");
    const chartCanvas = document.getElementById("chartCanvas");
    const normalizedRows = normalizeStructuredRows(data?.result);

    if (window.chartInstance) {
        window.chartInstance.destroy();
        window.chartInstance = null;
    }
    if (chartCanvas) {
        chartCanvas.style.display = "none";
    }

    if (data?.error) {
        updateGeneralResultsMeta({ title: "Request error", data_source: data?.data_source }, 0, input);
        const searchInput = document.getElementById("generalTableSearch");
        if (searchInput) {
            searchInput.value = "";
            searchInput.disabled = true;
        }
        head.innerHTML = "";
        body.innerHTML = `<tr><td colspan="1" class="text-wrap text-danger">${escapeHtml(data.error)}</td></tr>`;
        wrapper.style.display = "block";
        wrapper.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
    }

    if (normalizedRows.length) {
        const keys = [...new Set(normalizedRows.flatMap((row) => Object.keys(row)))];
        updateGeneralResultsMeta(data, normalizedRows.length, input);
        head.innerHTML = `<tr>${keys.map((key) => `<th>${escapeHtml(humanizeLabel(key))}</th>`).join("")}</tr>`;
        body.innerHTML = normalizedRows
            .map((row) => `<tr>${keys.map((key) => `<td>${formatCellValue(row[key], key)}</td>`).join("")}</tr>`)
            .join("");
        bindTableSearch({
            inputId: "generalTableSearch",
            tableId: "resultsTable",
            countId: "generalResultsCount",
            totalRows: normalizedRows.length
        });
        wrapper.style.display = "block";
        wrapper.scrollIntoView({ behavior: "smooth", block: "start" });
        if (/graph|chart|plot/i.test(input)) renderChart(normalizedRows, input, chartCanvas);
        return;
    }

    if (typeof data.result === "string") {
        updateGeneralResultsMeta(data, 0, input);
        const searchInput = document.getElementById("generalTableSearch");
        if (searchInput) {
            searchInput.value = "";
            searchInput.disabled = true;
        }
        head.innerHTML = "";
        body.innerHTML = `<tr><td colspan="1" class="text-wrap">${escapeHtml(data.result)}</td></tr>`;
        wrapper.style.display = "block";
        wrapper.scrollIntoView({ behavior: "smooth", block: "start" });
    }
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
    initSalesWorkspace();
    // ================= STOP BUTTON HANDLER =================
    const stopBtn = document.getElementById("stopBtn");
    if (stopBtn) {
        stopBtn.addEventListener("click", () => {
            if (abortController) {
                abortController.abort(); // stop streaming
            }
        });
    }


    const userType = sessionStorage.getItem("user_type");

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
        const generalSearchInput = document.getElementById("generalTableSearch");
        if (generalSearchInput) {
            generalSearchInput.value = "";
            generalSearchInput.disabled = true;
        }
        const salesSearchInput = document.getElementById("salesTableSearch");
        if (salesSearchInput) {
            salesSearchInput.value = "";
            salesSearchInput.disabled = true;
        }
        let aiBubble = null;
        let activeMode = null;

        try {
            // === Guest Flow === 
            if (userType === "guest") {
                clearSalesAssistantResponse();

                // 🔑 SIMPLE KEYWORD CHECK
                if (input.toLowerCase() === "creator") {
                    window.location.href = "/creator";
                    return;
                }

                document.getElementById("userInput").value = "";
                document.getElementById("d1TablesWrapper").style.display = "none";
                document.getElementById("d2TablesWrapper").style.display = "none";

                const bubbleState = appendChatBubbles(input, wrapper, "Working...");
                aiBubble = bubbleState.aiBubble;
                const chatContainer = bubbleState.chatContainer;
                await streamChatReply(input, aiBubble, chatContainer);

                return;
            }

            // === Authenticated Flow Bubbles === 
            document.getElementById("userInput").value = "";
            const bubbleState = appendChatBubbles(input, wrapper, "Working...");
            aiBubble = bubbleState.aiBubble;
            const chatContainer = bubbleState.chatContainer;

            // Respect the user-selected mode; don't silently override sap_hana/general with system_auto
            const queryMode = (selectedMode === "sap_hana" || selectedMode === "general") ? selectedMode : "system_auto";
            const reqBody = { input, active_module: queryMode === "system_auto" ? "system_auto" : "sales" };
            if (queryMode !== "system_auto") reqBody.query_mode = queryMode;
            activeMode = queryMode;
            let data;
            let chatData;
            if (window._apexChipCache && window._apexChipCache[input]) {
                chatData = window._apexChipCache[input];
                delete window._apexChipCache[input];
            } else {
                const res = await fetch("/sales/chat", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(reqBody)
                });
                chatData = await res.json();
                if (!res.ok) throw new Error(chatData.error || "Assistant request failed.");
            }

            aiBubble.innerHTML = markdownToHtml(chatData.answer || chatData.message || "Processing your request...");
            if (chatData.response_mode === "hana_fallback" || !chatData.module) {
                clearSalesAssistantResponse();
                data = chatData.result !== undefined ? chatData : { result: chatData.answer };
            } else {
                renderSalesAssistantResponse(chatData);
                return;
            }

            renderStructuredResult(data, input, wrapper);
        } catch (err) {
            if (err.name !== "AbortError") {
                console.error("Query error:", err);
                if (aiBubble) {
                    aiBubble.textContent = (activeMode === "sales_intelligence" || activeMode === "documents")
                        ? (err.message || "I couldn't complete that business request right now. Please try again.")
                        : (err.message || "I couldn't complete that request right now. Please try again.");
                } else {
                    errorMsg.textContent = "An error occurred. Please try again.";
                }
            }
        } finally {
            arrowBtn.classList.remove("loading");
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
                const response = await fetch(`/auth/get_user_details?email=${encodeURIComponent(email)}`);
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
document.addEventListener("DOMContentLoaded", () => {
    refreshModeUI();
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
                setSelectedMode(radio.value, true);
            });
        });
    }
    attachModeListeners();
    refreshModeUI();

    document.querySelectorAll(".apex-mode-pill").forEach(button => {
        button.addEventListener("click", () => {
            setSelectedMode(button.dataset.mainMode, true);
        });
    });

    document.querySelectorAll(".apex-prompt-card").forEach(card => {
        card.addEventListener("click", () => {
            runPromptSuggestion(card.dataset.uiPrompt || "", card.dataset.uiMode || "general", true);
        });
    });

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

// Wire home-prompt-chip buttons (ribbon chips on index page)
document.querySelectorAll(".home-prompt-chip").forEach(chip => {
    chip.addEventListener("click", () => {
        const prompt = chip.dataset.homePrompt || "";
        const mode = chip.dataset.homeMode || "general";
        if (prompt) runPromptSuggestion(prompt, mode, true);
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
            w.innerHTML = "";
            w.style.display = "none";
        }
    });

    let apiEndpoint = "", renderWrapper = null, renderFunction = null;
    switch (target) {
        case "d1": apiEndpoint = "/dashboard/d1"; renderWrapper = wrappers.d1; renderFunction = renderD1Dashboard; break;
        case "d2": apiEndpoint = "/dashboard/d2"; renderWrapper = wrappers.d2; renderFunction = renderD2Dashboard; break;
        case "d3": apiEndpoint = "/dashboard/d3"; renderWrapper = wrappers.d3; renderFunction = renderD3Dashboard; break;
        case "d4": apiEndpoint = "/dashboard/d4"; renderWrapper = wrappers.d4; renderFunction = data => renderD4(data.result); break;
        case "d5": apiEndpoint = "/dashboard/d5"; renderWrapper = wrappers.d5; renderFunction = renderD5Dashboard; break;
        case "salesReport": apiEndpoint = "/report/sales"; renderWrapper = wrappers.salesReport; renderFunction = renderSalesReport; break;
        case "stockReport": apiEndpoint = "/report/stock"; renderWrapper = wrappers.stockReport; renderFunction = renderStockReport; break;
        case "transitReport": apiEndpoint = "/report/transit"; renderWrapper = wrappers.transitReport; renderFunction = renderTransitReport; break;
        case "ageingVendorLPD": apiEndpoint = "/report/vendor-ageing"; renderWrapper = wrappers.ageingVendorLPD; renderFunction = renderAgeingVendorLPDReport; break;
        case "ageingBranch": apiEndpoint = "/report/branch-ageing"; renderWrapper = wrappers.ageingBranch; renderFunction = renderAgeingBranchReport; break;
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
        stopBtn.classList.remove("active");
        stopBtn.classList.remove("pulse-stop");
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
