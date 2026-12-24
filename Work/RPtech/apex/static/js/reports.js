/**
 * reports.js — render functions for /report/* endpoints.
 * Each function: shows a highlight summary strip only when data exists,
 * then the data table. If no data → plain "No data" message, no highlight.
 */

const _fmt = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// ── helpers ──────────────────────────────────────────────────────────────────

function _sum(rows, key) {
    return rows.reduce((s, r) => s + (parseFloat(r[key]) || 0), 0);
}

function _top(rows, nameKey, valKey) {
    if (!rows.length) return "—";
    const t = rows.reduce((a, b) => (parseFloat(b[valKey]) || 0) > (parseFloat(a[valKey]) || 0) ? b : a);
    return t[nameKey] || "—";
}

function _cr(n) { return `₹${_fmt.format(n)} Cr`; }

/** Returns HTML for a summary highlight strip. */
function _highlightHTML(chips) {
    const items = chips
        .map(c => `<span class="rpt-chip"><span class="rpt-chip-label">${c.label}</span><strong class="rpt-chip-val">${c.value}</strong></span>`)
        .join("");
    return `<div class="rpt-highlight">${items}</div>`;
}

/** Returns HTML for a data table. */
function _tableHTML(rows, colDefs) {
    const cols = colDefs;
    let h = `<div class="table-responsive"><table class="table table-sm table-hover table-bordered align-middle mb-0 report-table"><thead class="table-dark"><tr>`;
    h += cols.map(c => `<th class="text-nowrap">${c.label}</th>`).join("");
    h += `</tr></thead><tbody>`;
    for (const row of rows) {
        h += "<tr>";
        for (const c of cols) {
            const raw = row[c.key] ?? "";
            let val = raw;
            if (c.num && raw !== "" && raw !== null) {
                const n = parseFloat(raw);
                val = isNaN(n) ? raw : _fmt.format(n);
            }
            const cls = c.num && parseFloat(raw) < 0 ? ' class="text-danger fw-semibold"' : "";
            h += `<td${cls}>${val}</td>`;
        }
        h += "</tr>";
    }
    h += `</tbody></table></div>`;
    return h;
}

/** Renders highlight + table into wrapper, or a plain "No data" if empty. */
function _render(rows, colDefs, chips, wrapper) {
    if (!rows || !rows.length) {
        wrapper.innerHTML = `<p class="text-muted p-3 text-center fst-italic">No data for this period.</p>`;
        return;
    }
    wrapper.innerHTML = _tableHTML(rows, colDefs);
}

// ── render functions ─────────────────────────────────────────────────────────

export function renderSalesReport(rows, wrapper) {
    _render(rows, [
        { key: "BRANDCODE",    label: "Brand" },
        { key: "MAT_GRP_NAME", label: "Category" },
        { key: "REVENUE_CR",   label: "Revenue (Cr)", num: true },
        { key: "LINES",        label: "Lines" },
    ], r => [
        { label: "Total Revenue",  value: _cr(_sum(r, "REVENUE_CR")) },
        { label: "Top Brand",      value: _top(r, "BRANDCODE", "REVENUE_CR") },
        { label: "Brands",         value: r.length },
    ], wrapper);
}

export function renderStockReport(rows, wrapper) {
    _render(rows, [
        { key: "MATERIALGROUP", label: "Mtrl Group" },
        { key: "MAT_GRP_NAME",  label: "Category" },
        { key: "BRANDCODE",     label: "Brand" },
        { key: "REVENUE_CR",    label: "Revenue (Cr)", num: true },
        { key: "LINES",         label: "Lines" },
    ], r => [
        { label: "Total Revenue",   value: _cr(_sum(r, "REVENUE_CR")) },
        { label: "Top Category",    value: _top(r, "MAT_GRP_NAME", "REVENUE_CR") },
        { label: "Product Groups",  value: r.length },
    ], wrapper);
}

export function renderTransitReport(rows, wrapper) {
    _render(rows, [
        { key: "BILLINGDATE", label: "Date" },
        { key: "PLANTNAME",   label: "Branch" },
        { key: "STATENAME",   label: "State" },
        { key: "REVENUE_CR",  label: "Revenue (Cr)", num: true },
        { key: "LINES",       label: "Lines" },
    ], r => [
        { label: "Total Revenue", value: _cr(_sum(r, "REVENUE_CR")) },
        { label: "Top Branch",    value: _top(r, "PLANTNAME", "REVENUE_CR") },
        { label: "Records",       value: r.length },
    ], wrapper);
}

export function renderAgeingVendorLPDReport(rows, wrapper) {
    _render(rows, [
        { key: "PARTNERCODE",   label: "Code" },
        { key: "PARTNERNAME",   label: "Vendor" },
        { key: "MTD_CR",        label: "MTD (Cr)",         num: true },
        { key: "PREV_MONTH_CR", label: "Prior Month (Cr)", num: true },
    ], r => [
        { label: "MTD Revenue",        value: _cr(_sum(r, "MTD_CR")) },
        { label: "Prior Month Revenue", value: _cr(_sum(r, "PREV_MONTH_CR")) },
        { label: "Vendors",            value: r.length },
    ], wrapper);
}

export function renderAgeingBranchReport(rows, wrapper) {
    _render(rows, [
        { key: "PLANTNAME",     label: "Branch" },
        { key: "STATENAME",     label: "State" },
        { key: "MTD_CR",        label: "MTD (Cr)",         num: true },
        { key: "PREV_MONTH_CR", label: "Prior Month (Cr)", num: true },
    ], r => [
        { label: "MTD Revenue",        value: _cr(_sum(r, "MTD_CR")) },
        { label: "Prior Month Revenue", value: _cr(_sum(r, "PREV_MONTH_CR")) },
        { label: "Branches",           value: r.length },
    ], wrapper);
}

export function renderVendorBacklogReport(rows, wrapper) {
    _render(rows, [
        { key: "PARTNERCODE",   label: "Code" },
        { key: "PARTNERNAME",   label: "Vendor" },
        { key: "PREV_MONTH_CR", label: "Prior Month (Cr)", num: true },
        { key: "MTD_CR",        label: "MTD (Cr)",          num: true },
    ], r => [
        { label: "Backlog Vendors",    value: r.length },
        { label: "Prior Month Total",  value: _cr(_sum(r, "PREV_MONTH_CR")) },
        { label: "MTD Total",          value: _cr(_sum(r, "MTD_CR")) },
    ], wrapper);
}

export function renderVendorTransitReport(rows, wrapper) {
    _render(rows, [
        { key: "BILLINGDATE",  label: "Date" },
        { key: "PARTNERCODE",  label: "Code" },
        { key: "PARTNERNAME",  label: "Vendor" },
        { key: "PLANTNAME",    label: "Branch" },
        { key: "REVENUE_CR",   label: "Revenue (Cr)", num: true },
        { key: "LINES",        label: "Lines" },
    ], r => [
        { label: "Total Revenue", value: _cr(_sum(r, "REVENUE_CR")) },
        { label: "Top Vendor",    value: _top(r, "PARTNERNAME", "REVENUE_CR") },
        { label: "Records",       value: r.length },
    ], wrapper);
}

export function renderZSalesOrderReport(rows, wrapper, reportType) {
    const dimLabel = reportType
        ? reportType.charAt(0).toUpperCase() + reportType.slice(1)
        : "Dimension";
    _render(rows, [
        { key: "DIMENSION",  label: dimLabel },
        { key: "REVENUE_CR", label: "Revenue (Cr)", num: true },
        { key: "LINES",      label: "Lines" },
    ], r => [
        { label: "Total Revenue", value: _cr(_sum(r, "REVENUE_CR")) },
        { label: `Top ${dimLabel}`, value: _top(r, "DIMENSION", "REVENUE_CR") },
        { label: "Items",         value: r.length },
    ], wrapper);
}

export function renderOpportunityAnalysisReport(rows, wrapper) {
    _render(rows, [
        { key: "PARTNERCODE",    label: "Code" },
        { key: "PARTNERNAME",    label: "Partner" },
        { key: "BRANDCODE",      label: "Brand" },
        { key: "YTD_REVENUE_CR", label: "YTD Revenue (Cr)", num: true },
        { key: "LINES",          label: "Lines" },
    ], r => [
        { label: "YTD Revenue",  value: _cr(_sum(r, "YTD_REVENUE_CR")) },
        { label: "Top Partner",  value: _top(r, "PARTNERNAME", "YTD_REVENUE_CR") },
        { label: "Partners",     value: r.length },
    ], wrapper);
}

export function renderOpportunityVsQuotationReport(rows, wrapper) {
    _render(rows, [
        { key: "PARTNERCODE",   label: "Code" },
        { key: "PARTNERNAME",   label: "Partner" },
        { key: "THIS_MONTH_CR", label: "This Month (Cr)",  num: true },
        { key: "LAST_MONTH_CR", label: "Last Month (Cr)",  num: true },
        { key: "DELTA_CR",      label: "Delta (Cr)",        num: true },
    ], r => [
        { label: "This Month",  value: _cr(_sum(r, "THIS_MONTH_CR")) },
        { label: "Last Month",  value: _cr(_sum(r, "LAST_MONTH_CR")) },
        { label: "Net Delta",   value: _cr(_sum(r, "DELTA_CR")) },
    ], wrapper);
}
