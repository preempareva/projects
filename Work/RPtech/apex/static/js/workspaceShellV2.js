function getElement(id) {
	return document.getElementById(id);
}

function escapeHtml(value) {
	return String(value ?? "")
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;")
		.replace(/'/g, "&#39;");
}

function humanizeLabel(value) {
	return String(value ?? "")
		.replace(/_/g, " ")
		.replace(/\s+/g, " ")
		.trim()
		.replace(/\b\w/g, (char) => char.toUpperCase());
}

function formatValue(value) {
	if (value === null || value === undefined || value === "") return "-";
	if (typeof value === "number") return new Intl.NumberFormat("en-IN").format(value);
	return escapeHtml(value);
}

function renderCellValue(value) {
	const formatted = formatValue(value);
	const raw = String(value ?? "").trim();
	if (/^(https?:\/\/|\/)/i.test(raw)) {
		return `<a href="${escapeHtml(raw)}" target="_blank" rel="noopener noreferrer">${escapeHtml(raw)}</a>`;
	}
	return formatted;
}

function uniqueStrings(...groups) {
	const merged = [];
	const seen = new Set();
	groups.flat().forEach((item) => {
		const value = String(item ?? "").trim();
		if (!value) return;
		const key = value.toLowerCase();
		if (seen.has(key)) return;
		seen.add(key);
		merged.push(value);
	});
	return merged;
}

function readInitialState() {
	const node = getElement("workspaceInitialState");
	if (!node?.textContent) return null;
	try {
		return JSON.parse(node.textContent);
	} catch {
		return null;
	}
}

let currentSapReport = null;
let currentStateController = null;
const workspaceStateCache = new Map();
const WORKSPACE_HISTORY_LIMIT = 6;

function cacheKey(moduleName, viewName) {
	return `${moduleName || "workspace"}::${viewName || "default"}`;
}

function rememberState(state) {
	if (!state?.module_name || !state?.view_name) return;
	workspaceStateCache.set(cacheKey(state.module_name, state.view_name), state);
}

function parseWorkspacePath(href) {
	try {
		const url = new URL(href, window.location.origin);
		const segments = url.pathname.split("/").filter(Boolean);
		if (segments[0] !== "workspace" || segments.length < 3) {
			return null;
		}
		return { moduleName: segments[1], viewName: segments[2] };
	} catch {
		return null;
	}
}

function workspaceHistoryStorageKey(moduleName, viewName) {
	return `apexWorkspaceHistory::${moduleName || "workspace"}::${viewName || "default"}`;
}

function readWorkspaceHistory(moduleName, viewName) {
	try {
		const raw = localStorage.getItem(workspaceHistoryStorageKey(moduleName, viewName));
		const payload = raw ? JSON.parse(raw) : [];
		return Array.isArray(payload) ? payload.filter(Boolean).slice(0, WORKSPACE_HISTORY_LIMIT) : [];
	} catch {
		return [];
	}
}

function writeWorkspaceHistory(moduleName, viewName, promptText) {
	const nextPrompt = String(promptText || "").trim();
	if (!nextPrompt) return;
	const existing = readWorkspaceHistory(moduleName, viewName);
	const merged = [nextPrompt, ...existing.filter((item) => item !== nextPrompt)].slice(0, WORKSPACE_HISTORY_LIMIT);
	localStorage.setItem(workspaceHistoryStorageKey(moduleName, viewName), JSON.stringify(merged));
}

function renderWorkspaceHistory(moduleName, viewName) {
	const target = getElement("workspaceRecentChats");
	if (!target) return;
	const history = readWorkspaceHistory(moduleName, viewName);
	if (!history.length) {
		target.innerHTML = `<div class="workspace-chat-empty-state"><div class="workspace-chat-empty-icon">💬</div><p class="workspace-chat-empty-title">No recent questions yet</p><p class="workspace-chat-empty-hint">Ask something about this module — your history will appear here.</p></div>`;
		return;
	}
	target.innerHTML = history
		.map(
			(item) => `
				<button type="button" class="workspace-history-chip" data-chat-suggestion="${escapeHtml(item)}">
					${escapeHtml(item)}
				</button>
			`
		)
		.join("");
}

function _trendHtml(card) {
	const delta = card.delta;
	if (delta === null || delta === undefined || delta === "") return "";
	const num = parseFloat(delta);
	if (isNaN(num)) return "";
	const isUp = num >= 0;
	const sign = isUp ? "+" : "";
	const cls = isUp ? "trend-up" : "trend-down";
	const arrow = isUp ? "↑" : "↓";
	return `<span class="workspace-stat-trend ${cls}">${arrow} ${sign}${num}%</span>`;
}

function renderCards(cards = []) {
	const target = getElement("workspaceCards");
	if (!target) return;
	if (!cards.length) {
		target.innerHTML = "";
		target.style.display = "none";
		return;
	}
	target.style.display = "";
	target.innerHTML = cards.map((card, i) => {
		const sparkHtml = card.spark && Array.isArray(card.spark) && card.spark.length > 1
			? `<div class="workspace-stat-spark" aria-hidden="true">${_buildSparkBars(card.spark)}</div>`
			: "";
			return `<div class="workspace-stat-card tone-${escapeHtml(card.tone || "slate")}" style="animation-delay:${i * 60}ms">
				<div class="workspace-stat-head">
					<span class="workspace-stat-label">${escapeHtml(card.label)}</span>
					${card.icon ? `<i class="bi ${escapeHtml(card.icon)} workspace-stat-icon" aria-hidden="true"></i>` : ""}
				</div>
				<strong class="workspace-stat-value">${formatValue(card.value)}</strong>
				${card.desc ? `<span class="workspace-stat-desc">${escapeHtml(card.desc)}</span>` : ""}
				<div class="workspace-stat-footer">
					${_trendHtml(card)}
					${sparkHtml}
				</div>
			</div>`;
	}).join("");
}

function _buildSparkBars(values) {
	const nums = values.map((v) => parseFloat(v) || 0);
	const max = Math.max(...nums, 1);
	return nums
		.map((v) => {
			const h = Math.max(4, Math.round((v / max) * 28));
			return `<span class="spark-bar" style="height:${h}px"></span>`;
		})
		.join("");
}

function renderList(targetId, items = []) {
	const target = getElement(targetId);
	if (!target) return;
	if (!items.length) {
		target.style.display = "none";
		target.innerHTML = "";
		return;
	}
	target.style.display = "";
	target.innerHTML = items.map((item) => `<div class="workspace-list-item">${escapeHtml(item)}</div>`).join("");
}

function renderWarnings(warnings = []) {
	const target = getElement("workspaceWarnings");
	if (!target) return;
	if (!warnings.length) {
		target.style.display = "none";
		target.innerHTML = "";
		return;
	}
	target.style.display = "block";
	target.innerHTML = warnings.map((item) => `<div class="workspace-warning-item">${escapeHtml(item)}</div>`).join("");
}

function renderRowNotice(notice) {
	const target = getElement("workspaceRowNotice");
	if (!target) return;
	if (!notice) { target.style.display = "none"; target.innerHTML = ""; return; }
	target.style.display = "block";
	target.innerHTML = `<div class="workspace-row-notice">${escapeHtml(notice)}</div>`;
}

function renderViewNav(moduleName, views = [], currentView) {
	const target = getElement("workspaceViewNav");
	if (!target) return;
	target.innerHTML = views
		.map(
			(view) => `
				<a class="workspace-view-link ${view.name === currentView ? "is-active" : ""}" href="/workspace/${moduleName}/${view.name}">
					<span>${escapeHtml(view.label)}</span>
				</a>
			`
		)
		.join("");
}

function renderActions(moduleName, actions = []) {
	const target = getElement("workspaceActions");
	if (!target) return;
	target.innerHTML = actions
		.map(
			(action) => `
				<button
					type="button"
					class="workspace-action-btn"
					data-module-action="${escapeHtml(action.action || "refresh")}"
					data-tool-name="${escapeHtml(action.tool_name || "")}"
				>
					${escapeHtml(action.label || "Run action")}
				</button>
			`
		)
		.join("");
}

function renderTable(table = {}) {
	const title = getElement("workspaceTableTitle");
	const head = getElement("workspaceTableHead");
	const body = getElement("workspaceTableBody");
	const empty = getElement("workspaceTableEmpty");
	const panel = getElement("workspaceTablePanel");
	if (!title || !head || !body || !empty) return;

	title.textContent = table.title || "Workspace data";
	const rows = _sortRows(table.rows || []);
	if (!rows.length) {
		head.innerHTML = "";
		body.innerHTML = "";
		empty.style.display = "none";
		if (panel) panel.style.display = "none";
		return;
	}

	const columns = table.columns?.length
		? table.columns
		: Array.from(new Set(rows.flatMap((row) => Object.keys(row))));
	head.innerHTML = `<tr>${columns.map((column) => `<th>${escapeHtml(humanizeLabel(column))}</th>`).join("")}</tr>`;
	body.innerHTML = rows.map((row) => `<tr>${columns.map((column) => `<td>${renderCellValue(row[column])}</td>`).join("")}</tr>`).join("");
	empty.style.display = "none";
	if (panel) panel.style.display = "";
}

function renderArtifacts(artifacts = []) {
	const target = getElement("workspaceArtifacts");
	if (!target) return;
	if (!artifacts.length) {
		target.innerHTML = `<div class="workspace-empty-copy">No artifacts generated yet.</div>`;
		return;
	}
	target.innerHTML = artifacts
		.map((artifact) => `<div class="workspace-artifact-item">${escapeHtml(artifact)}</div>`)
		.join("");
}

function renderSuggestions(suggestions = []) {
	const target = getElement("workspaceChatSuggestions");
	if (!target) return;
	target.innerHTML = suggestions
		.map(
			(item) => `
				<button type="button" class="workspace-suggestion-chip" data-chat-suggestion="${escapeHtml(item)}">
					${escapeHtml(item)}
				</button>
			`
		)
		.join("");
}

function renderPromptLibrary(suggestions = []) {
	const target = getElement("workspacePromptLibrary");
	if (!target) return;
	if (!suggestions.length) {
		target.innerHTML = `<div class="workspace-empty-copy">Prompt suggestions will appear here for this section.</div>`;
		return;
	}
	target.innerHTML = suggestions
		.map(
			(item) => `
				<button type="button" class="workspace-library-chip" data-chat-suggestion="${escapeHtml(item)}">
					${escapeHtml(item)}
				</button>
			`
		)
		.join("");
}

function renderGuideSteps(steps = []) {
	const target = getElement("workspaceGuideSteps");
	if (!target) return;
	if (!steps.length) {
		target.innerHTML = `<div class="workspace-empty-copy">Open a view tab or upload a file to get started.</div>`;
		return;
	}
	target.innerHTML = steps
		.map(
			(step, index) => `
				<div class="workspace-guide-step">
					<span class="workspace-guide-step-index">0${index + 1}</span>
					<span class="workspace-guide-step-copy">${escapeHtml(step)}</span>
				</div>
			`
		)
		.join("");
}

function renderQuickInsights(insights = [], cards = []) {
	const target = getElement("workspaceQuickInsights");
	if (!target) return;

	// Auto-generate insights from cards when explicit list is empty
	let items = insights.filter(Boolean);
	if (!items.length && cards.length) {
		items = cards
			.filter((c) => c.delta !== undefined && c.delta !== null && c.delta !== "")
			.map((c) => {
				const num = parseFloat(c.delta);
				if (isNaN(num)) return null;
				const dir = num >= 0 ? "up" : "down";
				const sign = num >= 0 ? "+" : "";
				return { text: `${c.label} ${dir} ${sign}${num}%`, dir };
			})
			.filter(Boolean)
			.slice(0, 4);
	}

	if (!items.length) {
		target.style.display = "none";
		target.innerHTML = "";
		return;
	}

	target.style.display = "";
	target.innerHTML = items
		.map((item) => {
			const text = typeof item === "string" ? item : item.text;
			const dir = typeof item === "object" ? (item.dir || "neutral") : "neutral";
			return `<div class="workspace-insight-pill insight-${escapeHtml(dir)}">${escapeHtml(text)}</div>`;
		})
		.join("");
}

function renderSpotlights(cards = []) {
	const target = getElement("workspaceSpotlights");
	if (!target) return;
	if (!cards.length) {
		target.innerHTML = "";
		target.style.display = "none";
		return;
	}

	target.innerHTML = cards
		.map((card) => {
			const badges = (card.badges || [])
				.filter(Boolean)
				.map((badge) => `<span class="workspace-spotlight-badge">${escapeHtml(String(badge))}</span>`)
				.join("");
			const isLink = Boolean(card.link_url);
			const tag = isLink ? "a" : "article";
			const linkAttrs = isLink
				? ` href="${escapeHtml(card.link_url)}" target="_blank" rel="noopener noreferrer"`
				: "";
			return `
				<${tag} class="workspace-spotlight-card${isLink ? " is-link" : ""}"${linkAttrs}>
					${card.eyebrow ? `<span class="workspace-spotlight-eyebrow">${escapeHtml(card.eyebrow)}</span>` : ""}
					<h4 class="workspace-spotlight-title">${escapeHtml(card.title || "Item")}</h4>
					${card.description ? `<p class="workspace-spotlight-copy">${escapeHtml(card.description)}</p>` : ""}
					${card.meta ? `<div class="workspace-spotlight-meta">${escapeHtml(card.meta)}</div>` : ""}
					${badges ? `<div class="workspace-spotlight-badges">${badges}</div>` : ""}
					${isLink ? `<span class="workspace-spotlight-open">${escapeHtml(card.link_label || "Open report")}</span>` : ""}
				</${tag}>
			`;
		})
		.join("");
	target.style.display = "grid";
}

function markdownTableToHtml(text) {
	if (!text || !text.includes("|")) return escapeHtml(text);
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
			html += `<table class="md-table"><thead><tr>${headers.map(h => `<th>${escapeHtml(h)}</th>`).join("")}</tr></thead>`
				+ `<tbody>${rows.map(r => `<tr>${r.map(c => `<td>${escapeHtml(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
		} else {
			if (line) html += `<p>${escapeHtml(line)}</p>`;
			i++;
		}
	}
	return html || escapeHtml(text);
}

function renderAnswer(payload) {
	const answerTarget = getElement("workspaceChatAnswer");
	if (!answerTarget) return;
	const answer = payload?.error || payload?.answer || payload?.message || "The AI assistant was unable to generate a response. Please try again.";
	const extras = (payload?.next_actions || []).slice(0, 3);
	const metaItems = uniqueStrings(
		payload?.module ? `Module: ${payload.module}` : "",
		payload?.view ? `View: ${payload.view}` : "",
	);

	// Resolve data rows from payload (array or object summary)
	let dataRows = null;
	let tableTitle = payload.title || "Results";
	if (payload?.data && Array.isArray(payload.data) && payload.data.length) {
		dataRows = payload.data;
		tableTitle = payload.title || "Assistant Output";
	} else if (payload?.result && Array.isArray(payload.result) && payload.result.length) {
		dataRows = payload.result;
		tableTitle = payload.title || "SAP HANA Results";
	} else if (payload?.data && typeof payload.data === "object" && !Array.isArray(payload.data)) {
		const labelMap = {
			total_rows: "Total Rows", total_revenue: "Total Revenue", date_range: "Date Range",
			unique_products: "Unique Products", unique_regions: "Unique Regions",
			unique_customers: "Unique Customers", avg_order_value: "Avg Order Value",
			top_product: "Top Product", top_region: "Top Region",
		};
		const kvRows = Object.entries(payload.data)
			.filter(([, v]) => v !== null && v !== undefined && v !== "")
			.map(([k, v]) => ({ Metric: labelMap[k] || k.replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase()), Value: typeof v === "number" ? v.toLocaleString() : String(v) }));
		if (kvRows.length) { dataRows = kvRows; tableTitle = payload.title || "Sales Summary"; }
	}

	// Build inline table for chat bubble (first 20 rows)
	let inlineHtml = "";
	if (dataRows && dataRows.length) {
		const MAX = 20;
		const display = dataRows.slice(0, MAX);
		const cols = Array.from(new Set(display.flatMap(r => Object.keys(r))));
		const thead = `<tr>${cols.map(c => `<th>${escapeHtml(humanizeLabel(c))}</th>`).join("")}</tr>`;
		const tbody = display.map(r => `<tr>${cols.map(c => `<td>${renderCellValue(r[c])}</td>`).join("")}</tr>`).join("");
		const moreNote = dataRows.length > MAX
			? `<div style="padding:5px 10px;font-size:11px;color:var(--bs-secondary-color,#6c757d);">${dataRows.length - MAX} more rows in the table panel</div>`
			: "";
		inlineHtml = `<div class="workspace-inline-table" style="overflow-x:auto;margin-top:12px;border-radius:8px;border:1px solid var(--bs-border-color,#dee2e6);"><div style="padding:6px 10px;font-size:11px;font-weight:600;color:var(--bs-secondary-color,#6c757d);border-bottom:1px solid var(--bs-border-color,#dee2e6);">${escapeHtml(tableTitle)} &middot; ${dataRows.length} row${dataRows.length !== 1 ? "s" : ""}</div><table class="md-table" style="margin:0;width:100%;"><thead>${thead}</thead><tbody>${tbody}</tbody></table>${moreNote}</div>`;
	}

	answerTarget.innerHTML = `
		${metaItems.length ? `<div class="workspace-chat-answer-meta">${metaItems.map((item) => `<span class="workspace-answer-badge">${escapeHtml(item)}</span>`).join("")}</div>` : ""}
		<div class="workspace-answer-copy">${markdownTableToHtml(answer)}${inlineHtml}</div>
		${extras.length ? `<div class="workspace-answer-next">Next: ${escapeHtml(extras.join(" | "))}</div>` : ""}
	`;

	// Also populate the workspace table panel (full dataset)
	if (dataRows && dataRows.length) {
		renderTable({ title: tableTitle, rows: dataRows });
	}

	const suggestions = uniqueStrings(payload?.next_actions || [], payload?.follow_up_suggestions || []);
	renderArtifacts(payload?.artifacts || []);
	renderWarnings(payload?.warnings || []);
	renderRowNotice(payload?.row_notice || null);
	renderSuggestions(suggestions);
	renderPromptLibrary(suggestions);
}


let _brandMap = {};
let _brandMapLoaded = false;
function _loadBrandMap() {
	if (_brandMapLoaded) return;
	_brandMapLoaded = true;
	fetch("/inventory/api/master/brands").then(r => r.json()).then(list => {
		list.forEach(b => { _brandMap[b.value] = b.label; });
	}).catch(() => {});
}

function _sapOptionLabel(rawVal) {
	if (!rawVal && rawVal !== 0) return "All";
	const m = String(rawVal).match(/^\[\{(\w+):([^}]*)\}\]$/);
	if (!m) return String(rawVal);
	const type = m[1];
	const val = m[2];
	if (!val) return "All";
	if (type === "brand") {
		const codes = val.split(",").map(s => s.trim()).filter(Boolean);
		if (codes.length === 1) return _brandMap[codes[0]] ? `${_brandMap[codes[0]]} (${codes[0]})` : codes[0];
		return codes.map(c => _brandMap[c] || c).join(" + ");
	}
	return val.split(",").map(s => s.trim()).filter(Boolean).join(" + ");
}

function _parseSapDateRange(val) {
	const m = val && val.match(/\[\{date:(\d{8}),(\d{8})\}\]/);
	if (!m) return null;
	const iso = s => `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
	return { from: iso(m[1]), to: iso(m[2]) };
}

function _parseSapDateDDMMYYYY(val) {
	const m = val && val.match(/^(\d{2})-(\d{2})-(\d{4})$/);
	if (!m) return "";
	return `${m[3]}-${m[2]}-${m[1]}`;
}

function _parseSapPeriod(val) {
	const m = val && val.match(/\[\{period:(\w{3})-(\d{2})\}\]/);
	if (!m) return "";
	const months = { JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6, JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12 };
	const mm = months[m[1].toUpperCase()];
	if (!mm) return "";
	return `${2000 + parseInt(m[2])}-${String(mm).padStart(2, "0")}`;
}

function _sortRows(rows) {
	if (!rows || rows.length < 2) return rows || [];
	const keys = Object.keys(rows[0] || {});
	const dateKey = keys.find(k => /date|billing|period/i.test(k));
	if (dateKey) {
		return [...rows].sort((a, b) => String(b[dateKey] ?? "").localeCompare(String(a[dateKey] ?? "")));
	}
	const numKey = keys.find(k => rows.some(r => r[k] !== null && r[k] !== undefined && r[k] !== "" && !isNaN(parseFloat(r[k]))));
	if (numKey) {
		return [...rows].sort((a, b) => (parseFloat(b[numKey]) || 0) - (parseFloat(a[numKey]) || 0));
	}
	return rows;
}

function renderSapReportMeta(lastRun = {}) {
	_loadBrandMap();
	const target = getElement("sapReportMeta");
	if (!target) return;
	if (!currentSapReport) { target.innerHTML = ""; return; }

	const fields = currentSapReport.fields || [];
	const lastParams = lastRun?.parameters || {};

	const fieldsHtml = fields.map(f => {
		// Hidden fields — backend-only, no UI
		if (f.field_type === "hidden") return "";

		const val = (lastParams[f.name] !== undefined && lastParams[f.name] !== null)
			? lastParams[f.name]
			: (f.default || "");
		const req = f.required ? '<span class="sap-req">*</span>' : "";
		const nm = escapeHtml(f.name);

		// Date range: [{date:YYYYMMDD,YYYYMMDD}]
		if (f.field_type === "text" && f.help_text && f.help_text.includes("{date:")) {
			const dr = _parseSapDateRange(val) || { from: "", to: "" };
			return `<div class="sap-report-field sap-report-field--daterange">
				<label class="sap-report-label">Date${req}</label>
				<div class="sap-daterange-wrap">
					<div class="sap-daterange-group">
						<span class="sap-daterange-sub">From</span>
						<input type="date" id="sap-dr-from-${nm}" class="sap-date-input form-control form-control-sm" value="${escapeHtml(dr.from)}" />
					</div>
					<span class="sap-daterange-sep">&rarr;</span>
					<div class="sap-daterange-group">
						<span class="sap-daterange-sub">To</span>
						<input type="date" id="sap-dr-to-${nm}" class="sap-date-input form-control form-control-sm" value="${escapeHtml(dr.to)}" />
					</div>
				</div>
				<input type="hidden" data-sap-field="${nm}" data-sap-field-type="daterange"
					data-sap-dr-from="sap-dr-from-${nm}" data-sap-dr-to="sap-dr-to-${nm}"
					value="${escapeHtml(val)}" />
			</div>`;
		}

		// Individual date DD-MM-YYYY
		if (f.field_type === "text" && f.help_text && f.help_text.includes("DD-MM-YYYY")) {
			const isoVal = _parseSapDateDDMMYYYY(val);
			return `<div class="sap-report-field">
				<label class="sap-report-label">${escapeHtml(f.label)}${req}</label>
				<input type="date" data-sap-field="${nm}" data-sap-field-type="date-ddmmyyyy"
					class="sap-date-input form-control form-control-sm" value="${escapeHtml(isoVal)}" />
			</div>`;
		}

		// Period [{period:MMM-YY}]
		if (f.field_type === "text" && f.help_text && f.help_text.includes("{period:")) {
			const monthVal = _parseSapPeriod(val);
			return `<div class="sap-report-field">
				<label class="sap-report-label">${escapeHtml(f.label)}${req}</label>
				<input type="month" data-sap-field="${nm}" data-sap-field-type="period"
					class="sap-date-input form-control form-control-sm" value="${escapeHtml(monthVal)}" />
			</div>`;
		}

		// Plant bracket: [{plant:NNNN}]
		if (f.field_type === "text" && f.help_text && f.help_text.includes("{plant:")) {
			const pm = val && val.match(/\[\{plant:([^}]*)\}\]/);
			const displayVal = pm ? pm[1] : val;
			return `<div class="sap-report-field">
				<label class="sap-report-label">${escapeHtml(f.label)}${req}</label>
				<input type="text" data-sap-field="${nm}" data-sap-field-type="plant-bracket"
					value="${escapeHtml(displayVal)}"
					placeholder="${escapeHtml(f.placeholder || "Plant code")}"
					class="sap-report-input" />
			</div>`;
		}

		// Checkbox toggle (RMA etc.)
		if (f.field_type === "checkbox") {
			const isChecked = (val === "1" || val === "X" || val === "true");
			return `<div class="sap-report-field sap-report-field--checkbox">
				<label class="sap-report-label">${escapeHtml(f.label)}</label>
				<label class="sap-toggle-wrap">
					<input type="checkbox" data-sap-field="${nm}" data-sap-field-type="checkbox"
						class="sap-toggle-input" ${isChecked ? "checked" : ""} />
					<span class="sap-toggle-track"><span class="sap-toggle-thumb"></span></span>
					<span class="sap-toggle-label">${isChecked ? "Yes" : "No"}</span>
				</label>
			</div>`;
		}

		// Select / dropdown
		if (f.field_type === "select" && f.options?.length) {
			const opts = f.options.map(o =>
			`<option value="${escapeHtml(o)}"${o === val ? " selected" : ""}>${escapeHtml(_sapOptionLabel(o))}</option>`
			).join("");
			return `<div class="sap-report-field">
				<label class="sap-report-label">${escapeHtml(f.label)}${req}</label>
				<select data-sap-field="${nm}" class="sap-report-select">${opts}</select>
			</div>`;
		}

		// Plain text
		return `<div class="sap-report-field">
			<label class="sap-report-label">${escapeHtml(f.label)}${req}</label>
			<input type="text" data-sap-field="${nm}"
				value="${escapeHtml(String(val))}"
				placeholder="${escapeHtml(f.placeholder || f.label)}"
				class="sap-report-input" />
		</div>`;
	}).join("");

	const metaText = lastRun?.fetched_at
		? `Last run: ${escapeHtml(lastRun.fetched_at)}`
		: escapeHtml(currentSapReport.description || "");

	target.innerHTML = `
		<p class="sap-report-desc">${metaText}</p>
		${fields.length ? `<div class="sap-report-fields">${fieldsHtml}</div>` : ""}
	`;

	// Wire date-range hidden inputs
	target.querySelectorAll("[data-sap-field-type='daterange']").forEach(hidden => {
		const fromEl = document.getElementById(hidden.dataset.sapDrFrom);
		const toEl = document.getElementById(hidden.dataset.sapDrTo);
		function _upd() {
			const f = (fromEl?.value || "").replace(/-/g, "");
			const t = (toEl?.value || "").replace(/-/g, "");
			if (f && t) hidden.value = `[{date:${f},${t}}]`;
		}
		fromEl?.addEventListener("change", _upd);
		toEl?.addEventListener("change", _upd);
		_upd();
	});

	// Wire checkbox Yes/No label
	target.querySelectorAll("[data-sap-field-type='checkbox']").forEach(cb => {
		const labelEl = cb.closest(".sap-toggle-wrap")?.querySelector(".sap-toggle-label");
		if (labelEl) {
			cb.addEventListener("change", () => { labelEl.textContent = cb.checked ? "Yes" : "No"; });
		}
	});
}


function renderSapReportForm(state) {
	currentSapReport = state?.sap_report || null;
	renderSapReportMeta(state?.sap_last_run || null);
}

function renderState(state) {
	if (!state) return;
	rememberState(state);
	const shell = getElement("workspaceShell");
	if (shell) {
		shell.dataset.module = state.module_name || shell.dataset.module;
		shell.dataset.view = state.view_name || shell.dataset.view;
			if (state.module_name === "sap_reports") {
				shell.dataset.sapEndpoint = `/workspace/sap_reports/${state.view_name}/execute`;
				shell.dataset.chatEndpoint = `/sap/query`;
				delete shell.dataset.chatMode;
			} else if (state.data_source === "sap_hana_live") {
				shell.dataset.chatMode = "sap_hana";
				shell.dataset.chatEndpoint = `/assistant/chat`;
			} else {
				delete shell.dataset.chatMode;
				shell.dataset.chatEndpoint = `/assistant/chat`;
			}
	}

	const workspaceTitle = `${state.module_label || "Workspace"} / ${state.view?.label || "View"}`;
	getElement("workspaceEyebrow").textContent = state.module_label || "Workspace";
	getElement("workspaceTitle").textContent = workspaceTitle;
	getElement("workspaceSubtitle").textContent = state.view?.description || state.module?.description || "";
	if (getElement("workspaceHeroTitle")) getElement("workspaceHeroTitle").textContent = workspaceTitle;
	if (getElement("workspaceHeroNote")) getElement("workspaceHeroNote").textContent = state.view_note || state.view?.description || state.module?.description || "";
	document.title = `${workspaceTitle} | Apex`;

	renderViewNav(state.module_name, state.view_nav, state.view_name);
	renderCards(state.overview_cards || []);
	renderQuickInsights(state.quick_insights || [], state.overview_cards || []);
	renderSpotlights(state.spotlight_cards || []);
	renderGuideSteps(state.guide_steps || []);
	renderList("workspaceHighlights", state.highlights || []);
	renderWarnings(state.warnings || []);
	renderRowNotice(state.row_notice || null);
	renderActions(state.module_name, state.workspace_actions || []);
	renderTable(state.table || {});
	renderArtifacts(state.artifacts || []);

	const suggestions = uniqueStrings(state.suggested_prompts || [], state.next_actions || [], state.view?.prompts || []);
	renderSuggestions(suggestions);
	renderPromptLibrary(suggestions);

	const heroTarget = getElement("workspaceHeroChips");
	if (heroTarget) {
		heroTarget.innerHTML = suggestions
			.slice(0, 3)
			.map(
				(item) => `
					<button type="button" class="workspace-hero-chip" data-chat-suggestion="${escapeHtml(item)}">
						${escapeHtml(item)}
					</button>
				`
			)
			.join("");
	}

	const input = getElement("workspaceChatInput");
	if (input) {
		input.placeholder = state.local_chat_prompt || "Ask a workspace question";
	}
	renderWorkspaceHistory(state.module_name, state.view_name);

	const uploadButton = getElement("workspaceUploadBtn");
	const uploadInput = getElement("workspaceUploadInput");
	const uploadContext = state.upload_context || {};
	if (uploadButton) {
		uploadButton.textContent = "📎";
		uploadButton.style.display = uploadContext.enabled === false ? "none" : "";
		uploadButton.title = uploadContext.hint || uploadContext.label || "Attach a file";
	}
	if (uploadInput) {
		uploadInput.accept = uploadContext.accept || uploadInput.accept;
		uploadInput.disabled = uploadContext.enabled === false;
	}

	renderSapReportForm(state);

	const sapSwitch = getElement("sapReportSwitch");
	if (sapSwitch && state.module_name === "sap_reports") {
		sapSwitch.value = state.view_name || "";
	}
}

async function loadState(moduleName, viewName, options = {}) {
	const shell = getElement("workspaceShell");
	if (!shell) return null;
	const resolvedModule = moduleName || shell.dataset.module;
	const resolvedView = viewName || shell.dataset.view || "";
	const cachedState = workspaceStateCache.get(cacheKey(resolvedModule, resolvedView));
	if (options.instantFromCache && cachedState) {
		renderState(cachedState);
	}

	if (currentStateController) {
		currentStateController.abort();
	}
	const requestController = new AbortController();
	currentStateController = requestController;
	try {
		const endpoint = shell.dataset.stateEndpoint;
		const response = await fetch(`${endpoint}?view=${encodeURIComponent(resolvedView)}`, {
			signal: requestController.signal,
		});
		const payload = await response.json();
		if (response.ok) {
			renderState(payload);
			if (options.updateHistory !== false) {
				const nextUrl = `/workspace/${encodeURIComponent(payload.module_name)}/${encodeURIComponent(payload.view_name)}`;
				const historyMethod = options.replaceHistory ? "replaceState" : "pushState";
				window.history[historyMethod]({ moduleName: payload.module_name, viewName: payload.view_name }, "", nextUrl);
			}
		}
		return payload;
	} catch (error) {
		if (error?.name === "AbortError") {
			return cachedState || null;
		}
		throw error;
	} finally {
		if (currentStateController === requestController) {
			currentStateController = null;
		}
	}
}

async function submitAction(actionName, toolName = "") {
	const shell = getElement("workspaceShell");
	if (!shell) return;
	const moduleName = shell.dataset.module;
	const endpoint = `${shell.dataset.actionEndpoint}/${actionName}`;
	const response = await fetch(endpoint, {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify(toolName ? { tool_name: toolName } : {}),
	});
	const payload = await response.json();
	await loadState(moduleName, shell.dataset.view);
	renderAnswer(payload);
}

async function uploadFile(file) {
	const shell = getElement("workspaceShell");
	if (!shell || !file) return;
	const formData = new FormData();
	formData.append("file", file);
	formData.append("module", shell.dataset.module || "documents");
	const response = await fetch(shell.dataset.uploadEndpoint, {
		method: "POST",
		body: formData,
	});
	const payload = await response.json();
	const answerTarget = getElement("workspaceChatAnswer");
	if (answerTarget) {
		answerTarget.innerHTML = `<div class="workspace-answer-copy">${escapeHtml(payload.message || "Upload completed.")}</div>`;
	}
	await loadState(shell.dataset.module, shell.dataset.view);
}

async function submitLocalChat(promptText) {
	const shell = getElement("workspaceShell");
	const answerTarget = getElement("workspaceChatAnswer");
	if (!shell) return;
	const moduleName = shell.dataset.module;
	const viewName = shell.dataset.view;
	const chatMode = shell.dataset.chatMode || "workspace";
	if (answerTarget) {
		answerTarget.innerHTML = `<div class="workspace-chat-thinking"><span class="workspace-thinking-dot"></span><span class="workspace-thinking-dot"></span><span class="workspace-thinking-dot"></span><span class="workspace-thinking-label">Working on it…</span></div>`;
	}
	try {
		const response = await fetch(shell.dataset.chatEndpoint, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({
				input: promptText,
				module: moduleName,
				active_module: moduleName,
				view: viewName,
				query_mode: chatMode,
			}),
		});
		const payload = await response.json();
		renderAnswer(payload);
		writeWorkspaceHistory(moduleName, viewName, promptText);
		renderWorkspaceHistory(moduleName, viewName);
		const input = getElement("workspaceChatInput");
		if (input) {
			input.value = "";
		}
	} catch (err) {
		if (answerTarget) {
			answerTarget.innerHTML = `<div class="workspace-answer-copy" style="color:var(--bs-danger,#dc3545);">Request failed — the assistant may be unavailable. Please try again.</div>`;
		}
		console.error("[chat] submitLocalChat error:", err);
	}
}

function collectSapReportParameters() {
	const parameters = {};
	document.querySelectorAll("[data-sap-field]").forEach(field => {
		const name = field.dataset.sapField;
		const type = field.dataset.sapFieldType || "";
		if (type === "daterange") {
			parameters[name] = field.value;
		} else if (type === "date-ddmmyyyy") {
			const iso = field.value;
			if (iso) {
				const [y, m, d] = iso.split("-");
				parameters[name] = `${d}-${m}-${y}`;
			} else {
				parameters[name] = "";
			}
		} else if (type === "period") {
			const ym = field.value;
			if (ym) {
				const [y, m] = ym.split("-");
				const names = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"];
				parameters[name] = `[{period:${names[parseInt(m) - 1]}-${y.slice(2)}}]`;
			} else {
				parameters[name] = "";
			}
		} else if (type === "plant-bracket") {
			const v = field.value.trim();
			parameters[name] = v ? `[{plant:${v}}]` : "";
		} else if (type === "checkbox") {
			parameters[name] = field.checked ? "1" : "";
		} else {
			parameters[name] = field.value;
		}
	});
	return parameters;
}


async function submitSapReport() {
	const shell = getElement("workspaceShell");
	const answerTarget = getElement("workspaceChatAnswer");
	const runBtn = getElement("sapRunBtn");
	if (!shell?.dataset.sapEndpoint) return;

	const parameters = collectSapReportParameters();

	if (runBtn) {
		runBtn.classList.add("is-loading");
		runBtn.textContent = "Fetching from SAP…";
		runBtn.disabled = true;
	}
	if (answerTarget) {
		answerTarget.innerHTML = `<div class="workspace-answer-copy">Calling SAP API — this may take a few seconds...</div>`;
	}

	try {
		const response = await fetch(shell.dataset.sapEndpoint, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ parameters }),
		});
		const payload = await response.json();
		renderSapReportMeta(payload.sap_last_run || { parameters, request_url: payload?.execution_trace?.request_url });
		if (response.ok) {
			await loadState(shell.dataset.module, shell.dataset.view);
		}
		renderAnswer(payload);
	} finally {
		if (runBtn) {
			runBtn.classList.remove("is-loading");
			runBtn.textContent = "Run Report";
			runBtn.disabled = false;
		}
	}
}

function resetSapReportForm() {
	if (!currentSapReport?.fields?.length) return;
	currentSapReport.fields.forEach((field) => {
		const input = document.querySelector(`[data-sap-field="${field.name}"]`);
		if (input) {
			input.value = field.default ?? "";
		}
	});
}

function exportTableToCSV() {
	const table = document.getElementById("workspaceTable");
	if (!table) return;
	const rows = [];
	const head = table.querySelector("thead tr");
	if (head) {
		rows.push(Array.from(head.cells).map(c => `"${c.textContent.trim().replace(/"/g, '""')}"`).join(","));
	}
	table.querySelectorAll("tbody tr").forEach(tr => {
		rows.push(Array.from(tr.cells).map(td => `"${td.textContent.trim().replace(/"/g, '""')}"`).join(","));
	});
	if (rows.length < 2) { alert("No data to export yet — run a report first."); return; }
	const ts = new Date().toISOString().slice(0, 19).replace(/[:.]/g, "-");
	const blob = new Blob(["\uFEFF" + rows.join("\r\n")], { type: "text/csv;charset=utf-8;" });
	const url = URL.createObjectURL(blob);
	const a = Object.assign(document.createElement("a"), { href: url, download: `sap-report-${ts}.csv` });
	document.body.appendChild(a); a.click(); document.body.removeChild(a);
	URL.revokeObjectURL(url);
}


export function initWorkspaceShell() {
	const shell = getElement("workspaceShell");
	if (!shell) return;
	document.body.classList.add("workspace-page");

	const initialState = readInitialState();
	if (initialState) {
		renderState(initialState);
		rememberState(initialState);
		window.history.replaceState(
			{ moduleName: initialState.module_name, viewName: initialState.view_name },
			"",
			`/workspace/${encodeURIComponent(initialState.module_name)}/${encodeURIComponent(initialState.view_name)}`
		);
	}

	getElement("workspaceUploadBtn")?.addEventListener("click", () => getElement("workspaceUploadInput")?.click());
	getElement("workspaceUploadInput")?.addEventListener("change", async (event) => {
		const file = event.target.files?.[0];
		if (!file) return;
		await uploadFile(file);
		event.target.value = "";
	});

	getElement("workspaceChatForm")?.addEventListener("submit", async (event) => {
		event.preventDefault();
		const input = getElement("workspaceChatInput");
		const promptText = input?.value?.trim();
		if (!promptText) return;
		await submitLocalChat(promptText);
	});

	getElement("workspaceRefreshBtn")?.addEventListener("click", async () => {
		await loadState(shell.dataset.module, shell.dataset.view, { updateHistory: false });
	});

	getElement("sapReportSwitch")?.addEventListener("change", (event) => {
		const nextView = event.target.value;
		if (!nextView) return;
		loadState("sap_reports", nextView, { instantFromCache: true }).catch(() => {
			window.location.href = `/workspace/sap_reports/${encodeURIComponent(nextView)}`;
		});
	});

	getElement("sapReportForm")?.addEventListener("submit", async (event) => {
		event.preventDefault();
		await submitSapReport();
	});
	getElement("sapReportResetBtn")?.addEventListener("click", resetSapReportForm);

	getElement("sapExportBtn")?.addEventListener("click", exportTableToCSV);

	document.addEventListener("click", async (event) => {
		const viewLink = event.target.closest(".workspace-view-link");
		if (viewLink) {
			const targetPath = parseWorkspacePath(viewLink.href);
			if (targetPath && targetPath.moduleName === shell.dataset.module) {
				event.preventDefault();
				await loadState(targetPath.moduleName, targetPath.viewName, { instantFromCache: true });
			}
			return;
		}

		const actionButton = event.target.closest("[data-module-action]");
		if (actionButton) {
			await submitAction(actionButton.dataset.moduleAction, actionButton.dataset.toolName || "");
			return;
		}

		const suggestion = event.target.closest("[data-chat-suggestion]");
		if (suggestion) {
			const promptText = suggestion.dataset.chatSuggestion || "";
			if (!promptText) return;
			await submitLocalChat(promptText);
		}
	});

	window.addEventListener("popstate", async (event) => {
		const state = event.state;
		if (!state?.moduleName || !state?.viewName || state.moduleName !== shell.dataset.module) {
			return;
		}
		await loadState(state.moduleName, state.viewName, {
			instantFromCache: true,
			updateHistory: false,
		});
	});
}
