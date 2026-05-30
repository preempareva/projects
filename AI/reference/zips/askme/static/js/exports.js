// static/js/exports.js
// ======= UNIVERSAL TABLE EXPORT (DATA + DOM FALLBACK, FILTER-SAFE, AUTO WIDTH) =======

let EXPORT_CONTEXT = {};

/**
 * Initialize export buttons
 * @param {Object} options
 * @param {String} options.tableId
 * @param {Array}  options.fullData   // FULL dataset (optional)
 * @param {Array}  options.columns    // Column order (optional)
 */
export function initTableExports(options = {}) {
  EXPORT_CONTEXT = options;

  // Remove old listeners
  document.querySelectorAll("[data-export-table]").forEach(btn => {
    btn.replaceWith(btn.cloneNode(true));
  });

  document.querySelectorAll("[data-export-table]").forEach(btn => {
    btn.addEventListener("click", () => {
      const tableId  = btn.getAttribute("data-export-table");
      const filename = btn.getAttribute("data-export-filename") || "Export";

      // ===============================
      // DATA-DRIVEN EXPORT (PREFERRED)
      // ===============================
      if (EXPORT_CONTEXT.fullData && EXPORT_CONTEXT.columns) {
        exportFromData(
          EXPORT_CONTEXT.fullData,
          EXPORT_CONTEXT.columns,
          filename
        );
        return;
      }

      // ===============================
      // DOM FALLBACK (OLD BEHAVIOR)
      // ===============================
      const table = document.getElementById(tableId);
      if (!table) {
        alert(`⚠️ Table with ID "${tableId}" not found.`);
        return;
      }

      exportFromDOM(table, filename);
    });
  });
}

/* ============================================================
   DATA-DRIVEN EXPORT (ALL ROWS)
   ============================================================ */
function exportFromData(fullData, columns, filename) {
  const data = [];

  // Header
  data.push(columns);

  // Rows
  fullData.forEach(row => {
    data.push(columns.map(col => row[col] ?? ""));
  });

  generateWorkbook(data, filename);
}

/* ============================================================
   DOM EXPORT (LIMITED ROWS – FALLBACK)
   ============================================================ */
function exportFromDOM(table, filename) {
  const data = [];

  // Header
  const headers = [];
  table.querySelectorAll("thead th").forEach(th => {
    headers.push(th.dataset.label || th.innerText.trim());
  });
  data.push(headers);

  // Body
  table.querySelectorAll("tbody tr").forEach(tr => {
    const row = [];
    tr.querySelectorAll("td").forEach(td => {
      row.push(td.innerText.trim());
    });
    data.push(row);
  });

  generateWorkbook(data, filename);
}

/* ============================================================
   WORKBOOK CREATION (SHARED)
   ============================================================ */
function generateWorkbook(data, filename) {
  const wb = XLSX.utils.book_new();
  const ws = XLSX.utils.aoa_to_sheet(data);

  // Auto column width
  ws["!cols"] = data[0].map((_, colIdx) => {
    let max = 10;
    data.forEach(row => {
      if (row[colIdx]) {
        max = Math.max(max, row[colIdx].toString().length + 2);
      }
    });
    return { wch: max };
  });

  XLSX.utils.book_append_sheet(wb, ws, "Sheet1");
  XLSX.writeFile(wb, `${filename}.xlsx`);
}

