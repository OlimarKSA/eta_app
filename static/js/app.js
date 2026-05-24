"use strict";

/**
 * ANALOG_DONE Web App — frontend logic
 *
 * Mirrors the VBA macro buttons in NCCScadamom.xlsb / ANALOG_DONE sheet:
 *   btnRunHabdde  ↔  Run HABDDE button  → run_habdde()
 *   Export menu   ↔  create_export_file()
 */

const App = (() => {

  // ── state ──────────────────────────────────────────────────────────
  let _table     = null;   // Tabulator instance
  let _data      = [];     // current row data
  let _types     = {};     // {column: type_str}
  let _nbRecords = 0;

  // Bootstrap modal instances
  let _exportModal = null;

  // ── Bootstrap toast helper ──────────────────────────────────────────
  function toast(msg, variant = "dark") {
    const el   = document.getElementById("toastEl");
    const body = document.getElementById("toastBody");
    el.className = `toast align-items-center text-bg-${variant} border-0`;
    body.textContent = msg;
    bootstrap.Toast.getOrCreateInstance(el, { delay: 3500 }).show();
  }

  // ── Spinner helper ──────────────────────────────────────────────────
  function setLoading(on, msg) {
    document.getElementById("spinnerWrap").classList.toggle("d-none", !on);
    document.getElementById("btnRunHabdde").disabled = on;
    if (msg !== undefined) {
      document.getElementById("spinnerMsg").textContent = msg;
    }
  }

  // ── Collect config from form fields ────────────────────────────────
  function getConfig() {
    return {
      db:     document.getElementById("cfgDb").value.trim(),
      app:    document.getElementById("cfgApp").value.trim(),
      family: document.getElementById("cfgFamily").value.trim(),
      record: document.getElementById("cfgRecord").value.trim(),
      filter: document.getElementById("cfgFilter").value.trim() || "*",
    };
  }

  // ── Live clock in navbar ────────────────────────────────────────────
  function startClock() {
    const el = document.getElementById("liveClock");
    function tick() {
      const now = new Date();
      el.textContent = now.toLocaleString(undefined, {
        year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit",
        hour12: false,
      });
    }
    tick();
    setInterval(tick, 1000);
  }

  // ── Update status counters ──────────────────────────────────────────
  function updateStatus() {
    document.getElementById("statTotal").textContent = _nbRecords;
    const vis = _table
      ? _table.getDataCount("active")   // Tabulator: rows passing current filter
      : _data.length;
    document.getElementById("statVisible").textContent = vis;
  }

  // ══════════════════════════════════════════════════════════════════
  //  TABLE DEFINITION
  // ══════════════════════════════════════════════════════════════════

  /**
   * Build Tabulator column definitions from the COLUMNS / LABELS arrays
   * injected by the server into the page.
   */
  function buildColDefs(types) {
    const FLAG_COLS = new Set(["good", "suspect", "garbage"]);
    const NUM_COLS  = new Set(["HIREAS", "LOREAS", "prep", "dis"]);

    const defs = [];

    // ── Data columns ───────────────────────────────────────────────
    for (const col of COLUMNS) {
      const label    = LABELS[col] || col;
      const typeStr  = (types && types[col]) || "";
      const isFlag   = FLAG_COLS.has(col);
      const isNum    = NUM_COLS.has(col);
      const isKey    = col === "$key";
      const isSub    = col === "$SUB";

      const def = {
        title:   `${label}<span class="col-type-tag">${typeStr}</span>`,
        field:   col,
        tooltip: col,
      };

      if (isSub) {
        def.width     = 72;
        def.hozAlign  = "center";
        def.formatter = cell => `<span class="col-sub">${cell.getValue() ?? ""}</span>`;
      } else if (isFlag) {
        def.width    = 78;
        def.hozAlign = "center";
        def.formatter = cell => {
          const v = String(cell.getValue() ?? "").trim();
          const is1 = v === "1" || v.toUpperCase() === "T";
          let cls, lbl;
          if (col === "good")    { cls = is1 ? "flag-good"    : "flag-bad";     lbl = is1 ? "1" : "0"; }
          if (col === "suspect") { cls = is1 ? "flag-suspect"  : "flag-bad";    lbl = is1 ? "!" : "0"; }
          if (col === "garbage") { cls = is1 ? "flag-garbage"  : "flag-bad";    lbl = is1 ? "✕" : "0"; }
          return `<span class="flag-badge ${cls}" title="${is1}">${lbl}</span>`;
        };
        def.sorter = (a, b) => {
          const toN = v => (v === "1" || v === "T" ? 1 : 0);
          return toN(a) - toN(b);
        };
      } else if (isNum) {
        def.hozAlign = "right";
        def.formatter = cell => {
          const v = parseFloat(cell.getValue());
          return isNaN(v) ? "" : `<span class="cell-num">${v.toLocaleString(undefined, {maximumFractionDigits: 3})}</span>`;
        };
        def.sorter = "number";
      } else if (isKey) {
        def.minWidth = 260;
        def.formatter = cell =>
          `<span class="cell-key" title="${cell.getValue() ?? ""}">${cell.getValue() ?? ""}</span>`;
      } else {
        def.minWidth = 90;
        def.formatter = cell => cell.getValue() ?? "";
      }

      defs.push(def);
    }

    return defs;
  }

  // ── Row formatter: colour-code entire row by quality ───────────────
  function rowFormatter(row) {
    const d = row.getData();
    row.getElement().classList.remove("row-suspect", "row-garbage");
    if (d.suspect === "1" || d.suspect === "T") {
      row.getElement().classList.add("row-suspect");
    } else if (d.garbage === "1" || d.garbage === "T") {
      row.getElement().classList.add("row-garbage");
    }
  }

  // ── Initialise (or re-initialise) the Tabulator table ──────────────
  function initTable(data, types) {
    const colDefs = buildColDefs(types);

    if (_table) {
      _table.destroy();
      _table = null;
    }

    _table = new Tabulator("#dataTable", {
      data,
      columns:          colDefs,
      layout:           "fitDataStretch",
      height:           "calc(100vh - 290px)",
      renderVertical:   "virtual",
      movableColumns:   true,
      resizableColumns: true,
      selectable:       true,
      selectableRange:  true,
      rowFormatter,
      dataFiltered(filters, rows) {
        document.getElementById("statVisible").textContent = rows.length;
      },
    });
  }

  // ══════════════════════════════════════════════════════════════════
  //  PUBLIC API (called from HTML buttons)
  // ══════════════════════════════════════════════════════════════════

  /**
   * Poll /api/progress every 2 s until done, then fetch /api/data.
   * setLoading(false) is called only in terminal paths, NOT during polling.
   */
  async function _pollProgress() {
    try {
      const res = await fetch("/api/progress");
      const job = await res.json();

      if (job.status === "running") {
        const pct = job.col_total > 0
          ? `col ${job.col_done}/${job.col_total}`
          : "starting…";
        setLoading(true, `Fetching… (${pct})`);
        setTimeout(_pollProgress, 2000);
        return;   // still polling — do NOT turn off the spinner
      }

      if (job.status === "error") {
        toast("❌ " + job.error, "danger");
        document.getElementById("emptyState").style.display = "block";
        setLoading(false, "Fetching…");
        return;
      }

      // status === "done" — Phase 1: fetch first 1 000 rows and show immediately
      setLoading(true, "Loading data…");
      const dataRes  = await fetch("/api/data?offset=0&limit=1000");
      const dataJson = await dataRes.json();

      if (!dataRes.ok) {
        throw new Error(dataJson.error || `Server error ${dataRes.status}`);
      }

      _types     = dataJson.types      || {};
      _nbRecords = dataJson.nb_records  || 0;
      _data      = dataJson.data        || [];

      initTable(_data, _types);
      document.getElementById("filterToolbar").classList.remove("d-none");
      updateStatus();
      setLoading(false, "Fetching…");

      if (_data.length < _nbRecords) {
        // Phase 2: stream the remaining rows in the background
        _loadRemainingData(_data.length, _nbRecords);
      } else {
        toast(`✅ ${_nbRecords.toLocaleString()} records loaded.`, "success");
      }

    } catch (err) {
      toast("Error: " + err.message, "danger");
      document.getElementById("emptyState").style.display = "block";
      setLoading(false, "Fetching…");
    }
  }

  /**
   * Stream remaining rows in 5 000-row chunks after the initial fast display.
   * Rows are appended to the live table; the status bar updates after each chunk.
   */
  async function _loadRemainingData(offset, total) {
    const CHUNK = 5000;
    try {
      while (offset < total) {
        const res   = await fetch(`/api/data?offset=${offset}&limit=${CHUNK}`);
        if (!res.ok) break;
        const json  = await res.json();
        const chunk = json.data || [];
        if (!chunk.length) break;

        _data.push(...chunk);
        if (_table) _table.addData(chunk);
        offset    += chunk.length;
        _nbRecords = _data.length;
        updateStatus();
      }
      toast(`✅ All ${_nbRecords.toLocaleString()} records loaded.`, "success");
    } catch {
      toast(`⚠️ ${_nbRecords.toLocaleString()} records loaded (stream interrupted).`, "warning");
    }
  }

  /**
   * Run HABDDE — mirrors the "Run HABDDE" button macro (run_habdde).
   * Kicks off a background fetch on the server and polls for progress.
   */
  async function runHabdde() {
    setLoading(true, "Starting…");
    document.getElementById("emptyState").style.display = "none";

    try {
      const res  = await fetch("/api/run-habdde", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ config: getConfig() }),
      });
      const json = await res.json();

      if (!json.success) {
        toast("❌ " + json.error, "danger");
        document.getElementById("emptyState").style.display = "block";
        setLoading(false, "Fetching…");
        return;
      }

      // Server accepted the job — start polling
      setTimeout(_pollProgress, 2000);

    } catch (err) {
      toast("Network error: " + err.message, "danger");
      setLoading(false, "Fetching…");
    }
  }

  /**
   * Apply quick-filter toolbar values — equivalent to using Excel AutoFilter.
   */
  function applyFilter() {
    if (!_table) return;
    const filters = [];

    const key     = document.getElementById("filterKey").value.trim();
    const devId   = document.getElementById("filterDeviceId").value.trim();
    const area    = document.getElementById("filterArea").value.trim();
    const suspect = document.getElementById("filterSuspect").checked;

    if (key)     filters.push({ field: "$key",                                  type: "like", value: key });
    if (devId)   filters.push({ field: "P$MEAS_ANALOG>P$DEVICE_MEAS>ID_DEVICE", type: "like", value: devId });
    if (area)    filters.push({ field: "area",                                  type: "like", value: area });
    if (suspect) filters.push({ field: "suspect",                               type: "=",    value: "1" });

    _table.setFilter(filters);
    updateStatus();
  }

  function clearFilter() {
    if (!_table) return;
    _table.clearHeaderFilter();
    document.getElementById("filterKey").value       = "";
    document.getElementById("filterDeviceId").value  = "";
    document.getElementById("filterArea").value      = "";
    document.getElementById("filterSuspect").checked = false;
    updateStatus();
  }

  /**
   * Show export modal — equivalent to opening ExportForm.frm.
   * @param {boolean} byKey - true = #keys mode, false = #nokeys/subscript
   */
  function exportFile(byKey = false) {
    document.getElementById(byKey ? "modeKey" : "modeSubscript").checked = true;

    if (!_exportModal) {
      _exportModal = new bootstrap.Modal(document.getElementById("exportModal"));
    }
    _exportModal.show();
  }

  /**
   * Perform the actual export (called from modal OK button).
   * Mirrors export_file() — triggers file download from /api/export.
   */
  async function doExport() {
    const byKey = document.querySelector('input[name="exportMode"]:checked').value === "key";

    const btnExport = document.getElementById("btnModalExport");
    btnExport.disabled = true;
    btnExport.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Working…';

    try {
      const res = await fetch("/api/export", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          export_by_key: byKey,
          config: getConfig(),
        }),
      });

      if (!res.ok) {
        const err = await res.json();
        toast("Export failed: " + (err.error || res.statusText), "danger");
        return;
      }

      // Trigger browser download
      const blob     = await res.blob();
      const header   = res.headers.get("Content-Disposition") || "";
      const nameMatch = header.match(/filename="?([^";]+)"?/);
      const dlName   = nameMatch ? nameMatch[1] : "export.imp";

      const url = URL.createObjectURL(blob);
      const a   = document.createElement("a");
      a.href     = url;
      a.download = dlName;
      a.click();
      URL.revokeObjectURL(url);

      _exportModal && _exportModal.hide();
      toast(`✅ Export downloaded: ${dlName}`, "success");

    } catch (err) {
      toast("Network error: " + err.message, "danger");
    } finally {
      btnExport.disabled = false;
      btnExport.innerHTML = '<i class="bi bi-download me-1"></i>Download';
    }
  }

  // ── Init on page load ───────────────────────────────────────────────
  function init() {
    document.getElementById("emptyState").style.display = "block";
    startClock();
    updateStatus();
  }

  // ── Public surface ──────────────────────────────────────────────────
  return {
    init,
    runHabdde,
    applyFilter,
    clearFilter,
    exportFile,
    doExport,
  };

})();

document.addEventListener("DOMContentLoaded", () => App.init());
