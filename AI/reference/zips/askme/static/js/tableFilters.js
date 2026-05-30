// tableFilter.js

// ============================
// CSS for Filter Menus (EXACT COPY FROM TRANSIT REPORT)
// ============================
const filterCSS = `
.filter-menu {
    position: absolute;
    top: 100%;
    left: 0;
    width: 240px;
    background: var(--bs-body-bg, #fff);
    color: var(--bs-body-color, #212529);
    border: 1px solid #ccc;
    border-radius: 8px;
    padding: 12px;
    z-index: 2000;
    display: none;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
    font-size: 0.875rem;
    transition: opacity 0.2s ease-in-out;
}

.filter-menu input[type="text"] {
    background-color: var(--bs-body-bg, #fff);
    color: var(--bs-body-color, #212529);
    border: 1px solid #ccc;
    padding: 6px;
    border-radius: 4px;
    width: 100%;
    margin-bottom: 8px;
    transition: border-color 0.2s;
}

.filter-menu input[type="text"]:focus {
    border-color: #80bdff;
    outline: none;
}

.filter-menu .select-all {
    font-size: 0.875rem;
    padding-left: 0;
    display: flex;
}

.filter-menu .select-all input {
    margin-right: 8px;
}

.filter-options {
    max-height: 200px;
    overflow-y: auto;
    border: 1px solid #ddd;
    margin-top: 8px;
    padding: 8px;
    background: var(--bs-body-bg, #fff);
    color: var(--bs-body-color, #212529);
    border-radius: 4px;
    transition: background-color 0.2s;
}

.filter-options div {
    display: flex;
    align-items: center;
    justify-content: flex-start;
}

.filter-options div input[type="checkbox"] {
    margin-right: 6px;
}

.filter-menu .ok-button {
    margin-top: 12px;
    display: block;
    width: 100%;
    background-color: #28a745;
    color: white;
    border: none;
    padding: 8px;
    text-align: center;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.875rem;
    transition: background-color 0.2s;
}

.filter-menu .ok-button:hover {
    background-color: #218838;
}

body.dark-mode .filter-menu {
    background: #333;
    color: #ddd;
    border-color: #444;
}

body.dark-mode .filter-menu input[type="text"] {
    background: #555;
    color: #ddd;
    border-color: #666;
}

body.dark-mode .filter-menu .select-all {
    color: #ddd;
}

body.dark-mode .filter-options {
    background: #444;
    color: #ddd;
    border-color: #666;
}

body.dark-mode .filter-menu .ok-button {
    background-color: #17a2b8;
}

body.dark-mode .filter-menu .ok-button:hover {
    background-color: #138496;
}

.filter-menu input[type="checkbox"]:checked {
    background-color: #80d9ff;
}

.filter-menu input[type="checkbox"] {
    transition: background-color 0.2s;
}

.filter-icon {
    cursor: pointer;
    margin-left: 8px;
    font-size: 16px;
}

.filter-icon:hover {
    color: #007bff;
}
`;

// Add CSS once
if (!document.getElementById("table-filter-css")) {
    const style = document.createElement("style");
    style.id = "table-filter-css";
    style.innerHTML = filterCSS;
    document.head.appendChild(style);
}

// ============================
// JS Logic to Enable Table Filters
// ============================
export function enableTableFilters(tableId, data, columnOrder) {
    const table = document.getElementById(tableId);
    if (!table || !Array.isArray(data) || data.length === 0) return;

    const thead = table.querySelector("thead");
    const tbody = table.querySelector("tbody");
    const FILTERABLE_COLUMNS = [...columnOrder];
    const activeFilters = {};

    // ----------------------------
    // Build Filter Menus in Headers
    // ----------------------------
    thead.querySelectorAll("th").forEach((th, index) => {
        const col = columnOrder[index];
        if (!FILTERABLE_COLUMNS.includes(col)) return;

        th.style.position = "relative";
        th.innerHTML = `
            <span>${col}</span>
            <span class="filter-icon" data-col="${col}">▼</span>
            <div class="filter-menu" data-menu="${col}">
                <input type="text" class="filter-search" data-search="${col}" placeholder="Search…" />
                <div class="select-all">
                    <input type="checkbox" data-select-all="${col}" checked> Select All
                </div>
                <div class="filter-options" data-options="${col}"></div>
                <button class="ok-button" data-filter-col="${col}">OK</button>
            </div>
        `;

        // Unique values
        const values = [...new Set(data.map(r => r[col]))].filter(v => v != null);
        activeFilters[col] = new Set(values);

        const optDiv = th.querySelector(`[data-options="${col}"]`);
        optDiv.innerHTML = values
            .map(v => `<div><input type="checkbox" data-opt="${col}" value="${v}" checked> ${v}</div>`)
            .join("");
    });

    // ----------------------------
    // Render Table Rows
    // ----------------------------
    function renderRows(rows) {
        tbody.innerHTML = "";
        rows.forEach(row => {
            const tr = document.createElement("tr");
            columnOrder.forEach(col => {
                const td = document.createElement("td");
                td.textContent = row[col] ?? "";
                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });
    }

    function applyFilters() {
        let filtered = [...data];

        FILTERABLE_COLUMNS.forEach(col => {
            filtered = filtered.filter(r => activeFilters[col].has(r[col]));
        });

        renderRows(filtered);
    }

    // ----------------------------
    // EVENTS
    // ----------------------------

    // Toggle filter dropdown
    document.addEventListener("click", e => {
        if (e.target.classList.contains("filter-icon")) {
            const col = e.target.dataset.col;
            const menu = table.querySelector(`[data-menu="${col}"]`);

            table.querySelectorAll(".filter-menu").forEach(m => {
                if (m !== menu) m.style.display = "none";
            });

            menu.style.display = menu.style.display === "block" ? "none" : "block";
            return;
        }

        if (!e.target.closest(".filter-menu")) {
            table.querySelectorAll(".filter-menu").forEach(m => (m.style.display = "none"));
        }
    });

    // Search filter
    table.querySelectorAll(".filter-search").forEach(input => {
        input.addEventListener("input", e => {
            const col = e.target.dataset.search;
            const query = e.target.value.toLowerCase();
            const optDiv = table.querySelector(`[data-options="${col}"]`);
            optDiv.querySelectorAll("div").forEach(div => {
                div.style.display = div.textContent.toLowerCase().includes(query) ? "" : "none";
            });
        });
    });

// Select All
table.querySelectorAll("input[data-select-all]").forEach(sa =>
    sa.addEventListener("change", e => {
        const col = e.target.dataset.selectAll;
        const checked = e.target.checked;

        const optDiv = table.querySelector(`[data-options="${col}"]`);
        const allValues = [...new Set(data.map(r => r[col]))];

        // Update checkboxes visually
        optDiv.querySelectorAll("input[type=checkbox]").forEach(cb => (cb.checked = checked));

        // Only update activeFilters when checked
        if (checked) {
            activeFilters[col] = new Set(allValues);
            applyFilters();
        }
        // If unchecked, do NOT modify activeFilters → table stays as-is
    })
);

    // Individual checkbox
    table.querySelectorAll("input[data-opt]").forEach(ch =>
        ch.addEventListener("change", e => {
            const col = e.target.dataset.opt;
            const val = e.target.value;

            if (!activeFilters[col]) activeFilters[col] = new Set();
            e.target.checked ? activeFilters[col].add(val) : activeFilters[col].delete(val);
        })
    );

    // OK button
    table.querySelectorAll(".ok-button").forEach(btn =>
        btn.addEventListener("click", e => {
            const col = e.target.dataset.filterCol;
            const optDiv = table.querySelector(`[data-options="${col}"]`);

            const checkedValues = new Set();
            optDiv.querySelectorAll("input:checked").forEach(cb => checkedValues.add(cb.value));

            activeFilters[col] = checkedValues;
            applyFilters();

            btn.closest(".filter-menu").style.display = "none";
        })
    );
}

