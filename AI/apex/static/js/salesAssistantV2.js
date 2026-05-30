import { clearConfiguredChart, renderConfiguredChart } from "./chart.js";

const numberFormatter = new Intl.NumberFormat("en-IN");
const defaultPrompts = {
	sales: [
		"Give me a clean sales summary for this month",
		"Show the top 5 products by revenue this month",
		"Which branch is underperforming and what is dragging it down?",
		"Check dataset health",
	],
	projects: [
		"Summarize the current Apex project status",
		"What is pending before the next demo?",
		"What has already been completed?",
	],
	documents: [
		"Show the attached files in this workspace",
		"Show the latest files, spreadsheets, and previews in this workspace",
		"Compare the latest two spreadsheets in this workspace",
		"Validate the active spreadsheet",
		"Show spreadsheet exceptions and warnings",
		"Show the current workspace status",
	],
	tools: [
		"Show the registered tools in this workspace",
		"Show recent tool runs",
		"Show the latest tool log",
	],
	powerbi: [
		"Show the Power BI reports linked to this project",
		"Show the connected Power BI datasets",
		"Show exported Power BI snapshots",
	],
};
const MODULE_MODE_MAP = {
	sales: "sales_intelligence",
	projects: "sales_intelligence",
	documents: "documents",
	tools: "sales_intelligence",
	powerbi: "sales_intelligence",
};
const MODULE_LABEL_MAP = {
	sales: "Sales",
	projects: "Projects",
	documents: "Workspace Files",
	tools: "Tools",
	powerbi: "Power BI",
};

let activeBusinessModule = localStorage.getItem("apexBusinessModule") || "sales";
let moduleSelectionPrimed = sessionStorage.getItem("apexBusinessModuleSelected") === "true";
let modulePrompts = { ...defaultPrompts };

function getElement(id) {
	return document.getElementById(id);
}

function escapeHtml(value) {
	return String(value ?? "")
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;");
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



function normalizeBusinessModule(moduleValue) {
	if (moduleValue === "files" || moduleValue === "excel") {
		return "documents";
	}
	return moduleValue || "sales";
}

function moduleMode(moduleValue) {
	return MODULE_MODE_MAP[normalizeBusinessModule(moduleValue)] || "sales_intelligence";
}

function moduleLabel(moduleValue) {
	return MODULE_LABEL_MAP[normalizeBusinessModule(moduleValue)] || humanizeLabel(moduleValue);
}

function mergeModulePrompts(payloadPrompts = {}) {
	return {
		...defaultPrompts,
		...payloadPrompts,
		documents: [
			...(payloadPrompts.documents || defaultPrompts.documents || []),
			...(payloadPrompts.files || []),
			...(payloadPrompts.excel || []),
		].filter((item, index, list) => item && list.indexOf(item) === index),
	};
}

activeBusinessModule = normalizeBusinessModule(activeBusinessModule);

function formatNumber(value) {
	return numberFormatter.format(Number(value || 0));
}

function formatDateTime(value) {
	if (!value) return "Not available";
	const parsed = new Date(value);
	if (Number.isNaN(parsed.getTime())) return value;
	return parsed.toLocaleString("en-IN", {
		dateStyle: "medium",
		timeStyle: "short",
	});
}

function formatRelativeTime(value) {
	if (!value) return "Waiting for activity";
	const parsed = new Date(value);
	if (Number.isNaN(parsed.getTime())) return value;

	const diffMs = Date.now() - parsed.getTime();
	const diffMinutes = Math.max(1, Math.round(diffMs / 60000));
	if (diffMinutes < 60) return `${diffMinutes} min ago`;
	const diffHours = Math.round(diffMinutes / 60);
	if (diffHours < 24) return `${diffHours} hr ago`;
	const diffDays = Math.round(diffHours / 24);
	return `${diffDays} day${diffDays === 1 ? "" : "s"} ago`;
}

function humanizeLabel(value) {
	return String(value ?? "")
		.replace(/_/g, " ")
		.replace(/\s+/g, " ")
		.trim()
		.replace(/\b\w/g, (char) => char.toUpperCase());
}

function isNumericLike(value) {
	if (typeof value === "number") return Number.isFinite(value);
	if (typeof value !== "string") return false;
	return /^-?\d+(\.\d+)?$/.test(value.trim());
}

function formatTableValue(value, key = "") {
	if (value === null || value === undefined || value === "") {
		return "—";
	}

	if (typeof value === "number" || (isNumericLike(value) && /(value|revenue|sales|amount|qty|quantity|count|total|score|rows)/i.test(String(key)))) {
		return formatNumber(value);
	}

	return escapeHtml(value);
}

function updateUploadStatus(message, tone = "muted") {
	const statusTargets = [getElement("salesInlineUploadStatus"), getElement("salesUploadStatusModal")];
	const toneClassMap = {
		success: "text-success",
		danger: "text-danger",
		info: "text-primary",
		muted: "text-muted",
	};

	for (const target of statusTargets) {
		if (!target) continue;
		target.className = target.className.replace(/\btext-(success|danger|primary|muted)\b/g, "").trim();
		target.classList.add(toneClassMap[tone] || "text-muted");
		target.textContent = message;
	}
}

function setModeSelection(modeValue) {
	localStorage.setItem("dataMode", modeValue);
	const radio = document.querySelector(`input[name="queryMode"][value="${modeValue}"]`);
	if (radio) {
		radio.checked = true;
		radio.dispatchEvent(new Event("change", { bubbles: true }));
	}
}

function renderHealth(payload) {
	const dataStatus = payload?.data_status || {};
	const workspace = getElement("salesAssistantWorkspace");
	const attachmentSummary = payload?.attachment_summary || {};
	const datasetHealth = payload?.dataset_health || {};

	const mappings = [
		["salesClientName", payload?.module_config?.company_name || payload?.client_name || "Rashi Peripherals"],
		["salesRowCount", formatNumber(dataStatus.row_count)],
		["salesDatasetName", dataStatus.dataset_name || "Not uploaded"],
		["salesLastUpload", formatDateTime(dataStatus.uploaded_at)],
		["homeAttachmentCount", formatNumber(attachmentSummary.total_attachments)],
		["homeHealthScore", formatNumber(datasetHealth.health_score)],
		["homeExceptionCount", formatNumber((datasetHealth.warnings || []).length)],
	];

	for (const [id, value] of mappings) {
		const target = getElement(id);
		if (target) target.textContent = value;
	}

	if (attachmentSummary.total_attachments > 0) {
		updateUploadStatus(
			`${formatNumber(attachmentSummary.total_attachments)} attachment(s) ready${dataStatus.dataset_name ? `, active dataset: ${dataStatus.dataset_name}` : ""}.`,
			"success"
		);
	} else if (dataStatus.row_count > 0) {
		updateUploadStatus(`Dataset ready: ${dataStatus.dataset_name || "sales upload"} (${formatNumber(dataStatus.row_count)} rows)`, "success");
	} else {
		updateUploadStatus("Attach a spreadsheet, PDF, DOCX, TXT, or PPT file to ground this workspace.", "info");
	}

	if (workspace) {
		workspace.classList.toggle("sales-workspace-empty", !dataStatus.row_count && !attachmentSummary.total_attachments);
	}

	const workspaceLabel = getElement("salesWorkspaceLabel");
	if (workspaceLabel) {
		workspaceLabel.textContent = payload?.workspace_label || "Workspace not initialized";
	}

	if (payload?.module_prompts) {
		modulePrompts = mergeModulePrompts(payload.module_prompts);
		renderPromptChips();
	}

	renderWorkspaceOverview(payload);
}

function renderWorkspaceOverview(payload) {
	const overviewGrid = getElement("workspaceOverviewGrid");
	const warningBanner = getElement("workspaceWarningBanner");
	const timestamp = getElement("workspaceOverviewTimestamp");
	const attachmentGrid = getElement("workspaceAttachmentGrid");
	if (!overviewGrid || !warningBanner || !timestamp || !attachmentGrid) return;

	const overview = payload?.workspace_overview || {};
	const metrics = overview.metrics || [];
	const datasetHealth = payload?.dataset_health || {};
	const warnings = datasetHealth.warnings || overview.warnings || [];
	const attachments = payload?.attachments || [];

	overviewGrid.innerHTML = metrics
		.map(
			(metric) => `
				<div class="workspace-overview-card accent-${escapeHtml(metric.accent || "slate")}">
					<span class="workspace-overview-label">${escapeHtml(metric.label)}</span>
					<strong class="workspace-overview-value">${escapeHtml(typeof metric.value === "number" ? formatNumber(metric.value) : metric.value)}</strong>
				</div>
			`
		)
		.join("");

	if (warnings.length) {
		warningBanner.innerHTML = `
			<div class="workspace-warning-title">Attention needed</div>
			<div class="workspace-warning-copy">${escapeHtml(warnings.slice(0, 2).join(" "))}</div>
		`;
		warningBanner.style.display = "block";
	} else {
		warningBanner.innerHTML = "";
		warningBanner.style.display = "none";
	}

	timestamp.textContent = formatRelativeTime(overview?.last_active_at || payload?.workspace_engagement?.last_active_at);

	attachmentGrid.innerHTML = attachments.length
		? attachments
				.slice(0, 4)
				.map(
					(attachment) => `
						<div class="workspace-attachment-card">
							<div class="workspace-attachment-head">
								<span class="workspace-attachment-type">${escapeHtml(humanizeLabel(attachment.document_type || attachment.category || "attachment"))}</span>
								<span class="workspace-attachment-meta">${escapeHtml((attachment.file_ext || "").replace(".", "").toUpperCase())}</span>
							</div>
							<strong class="workspace-attachment-name">${escapeHtml(attachment.file_name || "Attachment")}</strong>
							<p class="workspace-attachment-preview">${escapeHtml((attachment.preview || "No preview available yet.").slice(0, 140))}</p>
							<div class="workspace-attachment-flags">
								${attachment.ingested_to_sales ? `<span class="workspace-flag">Sales ready</span>` : ""}
								${attachment.ocr_used ? `<span class="workspace-flag">OCR used</span>` : ""}
								${attachment.table_count ? `<span class="workspace-flag">${escapeHtml(attachment.table_count)} table${attachment.table_count === 1 ? "" : "s"}</span>` : ""}
								${attachment.warnings?.length ? `<span class="workspace-flag">Needs review</span>` : ""}
							</div>
						</div>
					`
				)
				.join("")
		: `<div class="workspace-attachment-empty">No attachments yet. Use the attach button above to add spreadsheets, PDFs, DOCX, TXT, or PPT decks.</div>`;
}

function renderFollowUpChips(prompts = []) {
	const target = getElement("salesFollowUpChips");
	if (!target) return;

	if (!prompts.length) {
		target.innerHTML = "";
		target.style.display = "none";
		return;
	}

	target.innerHTML = prompts
		.map(
			(prompt) => `
				<button type="button" class="sales-prompt-chip sales-follow-up-chip" data-sales-prompt="${escapeHtml(prompt)}">
					${escapeHtml(prompt)}
				</button>
			`
		)
		.join("");
	target.style.display = "flex";
}

function renderSourceBadges(badges = []) {
	const target = getElement("salesSourceBadges");
	if (!target) return;

	const filtered = badges.filter(Boolean);
	if (!filtered.length) {
		target.innerHTML = "";
		target.style.display = "none";
		return;
	}

	target.innerHTML = filtered
		.map((badge) => `<span class="sales-source-badge">${escapeHtml(String(badge))}</span>`)
		.join("");
	target.style.display = "flex";
}

function bindSalesTableSearch(totalRows) {
	const searchInput = getElement("salesTableSearch");
	const table = getElement("salesResultsTable");
	const count = getElement("salesResultsCount");
	if (!searchInput || !table || !count) return;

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
			const matches = !query || row.innerText.toLowerCase().includes(query);
			row.style.display = matches ? "" : "none";
			if (matches) visibleRows += 1;
		});

		count.textContent = query
			? `${visibleRows} of ${totalRows} rows`
			: `${totalRows} row${totalRows === 1 ? "" : "s"}`;
	};

	searchInput.oninput = applySearch;
	applySearch();
}

function renderTableRows(rows) {
	const wrapper = getElement("salesResultsWrapper");
	const head = getElement("salesTableHead");
	const body = getElement("salesTableBody");
	const count = getElement("salesResultsCount");
	const searchInput = getElement("salesTableSearch");
	if (!wrapper || !head || !body) return;

	if (!rows.length) {
		head.innerHTML = "";
		body.innerHTML = "";
		if (searchInput) {
			searchInput.value = "";
			searchInput.disabled = true;
		}
		if (count) count.textContent = "";
		wrapper.style.display = "none";
		return;
	}

	const keys = [...new Set(rows.flatMap((row) => Object.keys(row)))];
	head.innerHTML = `<tr>${keys.map((key) => `<th>${escapeHtml(humanizeLabel(key))}</th>`).join("")}</tr>`;
	body.innerHTML = rows
		.map((row) => `<tr>${keys.map((key) => `<td>${formatTableValue(row[key], key)}</td>`).join("")}</tr>`)
		.join("");

	if (count) {
		count.textContent = `${rows.length} row${rows.length === 1 ? "" : "s"}`;
	}

	bindSalesTableSearch(rows.length);
	wrapper.style.display = "block";
}

function renderChartPanel(payload) {
	const chartShell = getElement("salesChartShell");
	const chartCanvas = getElement("salesChartCanvas");
	if (!chartShell || !chartCanvas) return;

	if (payload?.visualization_type === "bar" && payload?.visualization_config) {
		renderConfiguredChart(chartCanvas, payload.visualization_config);
		chartShell.style.display = "block";
		return;
	}

	clearConfiguredChart(chartCanvas);
	chartShell.style.display = "none";
}

function renderEmptyState(payload, rows) {
	const emptyState = getElement("salesEmptyState");
	if (!emptyState) return;

	if (payload?.no_data || rows.length === 0) {
		emptyState.innerHTML = `
			<div class="sales-empty-title">No matching rows for this request</div>
			<div class="sales-empty-copy">${escapeHtml(payload?.answer || "Try broadening the date range or removing a filter.")}</div>
		`;
		emptyState.style.display = "block";
		return;
	}

	emptyState.style.display = "none";
	emptyState.innerHTML = "";
}

function updateModuleSelectionUI() {
	document.querySelectorAll("#salesModuleGrid .sales-module-card[data-module]").forEach((card) => {
		card.classList.toggle("is-active", card.dataset.module === activeBusinessModule);
	});

	const modeBadge = getElement("salesModeBadge");
	if (modeBadge) {
		modeBadge.textContent = `${moduleLabel(activeBusinessModule)} module active`;
	}

	const promptLabel = getElement("salesPromptSectionLabel");
	if (promptLabel) {
		promptLabel.textContent = moduleSelectionPrimed
			? `${moduleLabel(activeBusinessModule)} prompts`
			: "Select a module to see guided prompts";
	}
}

export function getActiveBusinessModule() {
	return activeBusinessModule;
}

export function setActiveBusinessModule(moduleValue, options = {}) {
	const nextModule = normalizeBusinessModule(moduleValue);
	activeBusinessModule = nextModule;
	localStorage.setItem("apexBusinessModule", activeBusinessModule);
	if (options.explicitSelection) {
		moduleSelectionPrimed = true;
		sessionStorage.setItem("apexBusinessModuleSelected", "true");
	}
	updateModuleSelectionUI();
	renderPromptChips();

	if (options.syncMode !== false) {
		setModeSelection(moduleMode(activeBusinessModule));
	}
}

export function clearSalesAssistantResponse() {
	const panel = getElement("salesResponsePanel");
	const answer = getElement("salesResponseAnswer");
	const emptyState = getElement("salesEmptyState");
	const searchInput = getElement("salesTableSearch");
	const followUp = getElement("salesFollowUpChips");
	const sourceBadges = getElement("salesSourceBadges");

	if (panel) panel.style.display = "none";
	if (answer) {
		answer.textContent = "";
		answer.style.display = "none";
	}
	if (emptyState) {
		emptyState.innerHTML = "";
		emptyState.style.display = "none";
	}
	if (searchInput) {
		searchInput.value = "";
		searchInput.disabled = true;
	}
	if (followUp) {
		followUp.innerHTML = "";
		followUp.style.display = "none";
	}
	if (sourceBadges) {
		sourceBadges.innerHTML = "";
		sourceBadges.style.display = "none";
	}

	renderChartPanel(null);
	renderTableRows([]);
}

export function renderSalesAssistantResponse(payload) {
	const panel = getElement("salesResponsePanel");
	if (!panel) return;

	if (!payload?.use_sales_panel) {
		clearSalesAssistantResponse();
		return;
	}

	const normalizedRows = Array.isArray(payload?.data)
		? payload.data
		: payload?.data && typeof payload.data === "object"
		? [payload.data]
		: [];

	const normalizedModule = normalizeBusinessModule(payload?.module);
	if (normalizedModule && normalizedModule !== activeBusinessModule) {
		setActiveBusinessModule(normalizedModule, { explicitSelection: true, syncMode: false });
	}

	panel.style.display = "block";
	getElement("salesResponseModuleLabel").textContent = `${(payload?.module_label || payload?.module || "assistant").toUpperCase()} insight`;
	getElement("salesResponseTitle").textContent = payload?.title || "Business assistant response";
	getElement("salesResponseAnswer").innerHTML = markdownToHtml(payload?.answer || "");
	getElement("salesResponseAnswer").style.display = payload?.answer ? "block" : "none";
	getElement("salesToolBadge").textContent = payload?.tool_used || "No tool";
	getElement("salesConfidenceBadge").textContent = payload?.confidence || "Trace available";
	getElement("salesRecommendation").textContent = payload?.recommendation || "No recommendation generated yet.";
	getElement("salesExplanation").textContent = payload?.explanation || "The assistant will describe the routing path here.";

	renderSourceBadges(payload?.source_badges || []);
	renderFollowUpChips(payload?.follow_up_suggestions || []);
	renderHealth({
		data_status: payload?.data_status || {},
		workspace_label: payload?.workspace_label,
		client_name: payload?.client_name,
		module_config: { company_name: payload?.client_name || "Rashi Peripherals" },
		attachment_summary: { total_attachments: payload?.attachments?.length || payload?.data_status?.attachment_count || 0 },
		dataset_health: payload?.dataset_health,
		attachments: payload?.attachments,
		workspace_engagement: payload?.workspace_engagement,
		workspace_overview: payload?.workspace_overview,
	});
	renderChartPanel(payload);
	renderTableRows(normalizedRows);
	renderEmptyState(payload, normalizedRows);
}

export function syncSalesWorkspaceMode(modeValue) {
	const workspace = getElement("salesAssistantWorkspace");
	if (!workspace) return;

	const isAssistantMode = modeValue === "sales_intelligence" || modeValue === "documents";
	workspace.classList.toggle("sales-workspace-passive", !isAssistantMode);

	if (modeValue === "documents") {
		setActiveBusinessModule("documents", { syncMode: false });
	} else if (modeValue === "sales_intelligence" && !["sales", "projects", "documents", "tools", "powerbi"].includes(activeBusinessModule)) {
		setActiveBusinessModule("sales", { syncMode: false });
	}

	if (!isAssistantMode) {
		clearSalesAssistantResponse();
	}
}

function renderPromptChips() {
	const container = getElement("salesPromptChips");
	if (!container) return;

	if (!moduleSelectionPrimed) {
		container.innerHTML = `<span class="sales-prompt-empty">Select a module card to reveal focused prompts.</span>`;
		return;
	}

	const prompts = modulePrompts[activeBusinessModule] || [];
	container.innerHTML = prompts
		.map(
			(prompt) => `
				<button type="button" class="sales-prompt-chip" data-sales-prompt="${escapeHtml(prompt)}">
					${escapeHtml(prompt)}
				</button>
			`
		)
		.join("");
}

async function uploadWorkspaceFile(file) {
	const formData = new FormData();
	formData.append("file", file);
	formData.append("module", normalizeBusinessModule(activeBusinessModule) || "documents");
	updateUploadStatus("Uploading and indexing your attachment...", "info");

	const response = await fetch("/workspace/attachments", {
		method: "POST",
		body: formData,
	});

	const payload = await response.json();
	if (!response.ok || !payload.success) {
		throw new Error(payload.error || "Upload failed");
	}

	const attachment = payload.attachment || {};
	const summary = payload.summary || attachment.dataset_summary || {};
	const attachmentLabel = attachment.file_name || file.name;
	if (summary.row_count) {
		updateUploadStatus(`${attachmentLabel} attached and sales dataset refreshed (${formatNumber(summary.row_count)} rows).`, "success");
	} else {
		updateUploadStatus(`${attachmentLabel} attached to the workspace.`, "success");
	}

	await refreshSalesWorkspace();
	return payload;
}

export async function refreshSalesWorkspace() {
	const response = await fetch("/sales/health");
	const payload = await response.json();
	renderHealth(payload);
	return payload;
}

function bindUploadControls() {
	const fileInput = getElement("salesFileInput");
	const uploadButtons = Array.from(
		document.querySelectorAll("#homeQuickUploadBtn, #uploadSalesBtnModal, #salesInlineUploadBtn")
	);

	for (const button of uploadButtons) {
		if (button.dataset.uploadBound === "true") continue;
		button.dataset.uploadBound = "true";
		button.addEventListener("click", () => fileInput?.click());
	}

	if (fileInput && fileInput.dataset.uploadBound !== "true") {
		fileInput.dataset.uploadBound = "true";
		fileInput.addEventListener("change", async (event) => {
			const file = event.target.files?.[0];
			if (!file) return;

			try {
				await uploadWorkspaceFile(file);
			} catch (error) {
				updateUploadStatus(error.message || "Upload failed", "danger");
			} finally {
				fileInput.value = "";
			}
		});
	}
}

export function initSalesWorkspace() {
	bindUploadControls();

	const workspace = getElement("salesAssistantWorkspace");
	if (!workspace) return;
	if (workspace.dataset.enabled === "false" || window.getComputedStyle(workspace).display === "none") return;

	if (sessionStorage.getItem("user_type") === "guest") {
		workspace.style.display = "none";
		return;
	}

	updateModuleSelectionUI();
	renderPromptChips();
	syncSalesWorkspaceMode(localStorage.getItem("dataMode") || "general");

	document.querySelectorAll("#salesModuleGrid .sales-module-card[data-module]").forEach((card) => {
		card.addEventListener("click", () => {
			setActiveBusinessModule(card.dataset.module, { explicitSelection: true, syncMode: false });
			syncSalesWorkspaceMode(card.dataset.mode || moduleMode(card.dataset.module));
			updateUploadStatus(`Switched to the ${moduleLabel(card.dataset.module)} module.`, "muted");
		});
	});

	document.addEventListener("click", (event) => {
		const promptButton = event.target.closest("[data-sales-prompt]");
		if (!promptButton) return;

		const input = getElement("userInput");
		const form = getElement("queryForm");
		if (!input) return;

		const requestedModule = promptButton.dataset.salesModule;
		if (requestedModule) {
			setActiveBusinessModule(requestedModule, { explicitSelection: true, syncMode: false });
		}

		setModeSelection(moduleMode(requestedModule || activeBusinessModule));
		input.value = promptButton.dataset.salesPrompt || "";
		input.dispatchEvent(new Event("input", { bubbles: true }));
		input.focus();

		if (form) {
			setTimeout(() => {
				if (form.requestSubmit) form.requestSubmit();
				else form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
			}, 60);
		}
	});

	refreshSalesWorkspace().catch(() => {
		updateUploadStatus("Unable to load workspace health right now.", "danger");
	});
}
