(() => {
  const PAGE_META = {
    overviewPage: {
      title: "Overview",
      subtitle: "Summary of your current file system and storage analysis.",
    },
    scanPage: {
      title: "Scan Files",
      subtitle: "Browse folders, run full storage scans, and monitor progress & permissions.",
    },
    explorerPage: {
      title: "File Explorer",
      subtitle: "Browse files and folders with search, sorting, and OS metadata inspection.",
    },
    largestPage: {
      title: "Largest Files Finder",
      subtitle: "Identify the top 20 largest files arranged in descending order of size.",
    },
    duplicatesPage: {
      title: "Duplicate File Detection",
      subtitle: "Detect identical content using SHA-256 hashing without deleting any files.",
    },
    typesPage: {
      title: "File Type Statistics",
      subtitle: "Breakdown of file counts and storage used across 6 file categories.",
    },
    foldersPage: {
      title: "Folder-wise Storage Analysis",
      subtitle: "Recursive folder sizes ranked from largest to smallest consumption.",
    },
    diskPage: {
      title: "Disk Usage Analysis",
      subtitle: "Total, used, and free disk space with graphical utilization indicators.",
    },
    reportsPage: {
      title: "Reports",
      subtitle: "Generate and export structured UTF-8 CSV reports across analysis categories.",
    },
    settingsPage: {
      title: "Settings",
      subtitle: "Configure theme preference, scan defaults, and view application info.",
    },
  };

  const CATEGORY_COLORS = {
    Images: "#2563EB",
    Videos: "#1D4ED8",
    Documents: "#0EA5E9",
    Audio: "#059669",
    Archives: "#D97706",
    Others: "#64748B",
  };

  const FOLDER_COLORS = [
    "#1E3A8A",
    "#2563EB",
    "#3B82F6",
    "#0EA5E9",
    "#059669",
    "#D97706",
    "#64748B",
  ];

  const state = {
    initializedDashboard: false,
    defaultPath: "",
    quickLocations: [],
    currentDirectory: "",
    activePage: "overviewPage",
    activeJobId: null,
    pollTimer: null,

    explorerEntries: [],
    selectedExplorerPath: "",
    isSearchActive: false,

    largestEntries: [],
    selectedLargestPath: "",

    selectedFolderRowPath: "",
    drivesList: [],
    detailsPath: "",

    pickerCurrentDir: "",
    pickerParentDir: "",
    pickerSelectedDir: "",
  };

  const el = (id) => document.getElementById(id);

  // ------------------------------------------------------------------
  // Helpers
  // ------------------------------------------------------------------
  function makeCell(text, className = "") {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) td.className = className;
    return td;
  }

  async function apiGet(url) {
    const resp = await fetch(url);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
    return data;
  }

  async function apiPost(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
    return data;
  }

  // ------------------------------------------------------------------
  // Screen Navigation & Sidebar Pages
  // ------------------------------------------------------------------
  function openDashboardScreen() {
    el("welcomeScreen").classList.add("hidden");
    el("dashboardShell").classList.remove("hidden");
    if (!state.initializedDashboard) {
      state.initializedDashboard = true;
      bootDashboardData();
    }
  }

  function openWelcomeScreen() {
    el("dashboardShell").classList.add("hidden");
    el("welcomeScreen").classList.remove("hidden");
  }

  function navigateToPage(pageId) {
    if (!PAGE_META[pageId]) return;
    state.activePage = pageId;

    for (const btn of document.querySelectorAll(".nav-item")) {
      btn.classList.toggle("active", btn.dataset.page === pageId);
    }
    for (const page of document.querySelectorAll(".dash-page")) {
      page.classList.toggle("active", page.id === pageId);
    }

    el("pageHeading").textContent = PAGE_META[pageId].title;
    el("pageSubheading").textContent = PAGE_META[pageId].subtitle;
    el("backToOverviewBtn").classList.toggle("hidden", pageId === "overviewPage");
    el("sidebar").classList.remove("open");

    if (pageId === "diskPage") {
      refreshDiskPage();
    }
  }

  // ------------------------------------------------------------------
  // Shared Chart Renderers (Donut SVG & Bar Lists)
  // ------------------------------------------------------------------
  function renderDonut(container, segments, centerTop, centerBottom, size = 150) {
    container.innerHTML = "";
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 140 140");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));

    const cx = 70;
    const cy = 70;
    const r = 52;
    const circ = 2 * Math.PI * r;

    const track = document.createElementNS(ns, "circle");
    track.setAttribute("cx", cx);
    track.setAttribute("cy", cy);
    track.setAttribute("r", r);
    track.setAttribute("fill", "none");
    track.setAttribute("stroke", "var(--surface-muted)");
    track.setAttribute("stroke-width", "18");
    svg.appendChild(track);

    const total = segments.reduce((sum, s) => sum + (s.value || 0), 0);
    let offset = 0;
    if (total > 0) {
      for (const segData of segments) {
        if (!segData.value || segData.value <= 0) continue;
        const dash = (segData.value / total) * circ;
        const seg = document.createElementNS(ns, "circle");
        seg.setAttribute("cx", cx);
        seg.setAttribute("cy", cy);
        seg.setAttribute("r", r);
        seg.setAttribute("fill", "none");
        seg.setAttribute("stroke", segData.color);
        seg.setAttribute("stroke-width", "18");
        seg.setAttribute("stroke-dasharray", `${dash} ${circ - dash}`);
        seg.setAttribute("stroke-dashoffset", String(-offset));
        seg.setAttribute("transform", `rotate(-90 ${cx} ${cy})`);
        svg.appendChild(seg);
        offset += dash;
      }
    }

    const t1 = document.createElementNS(ns, "text");
    t1.setAttribute("x", cx);
    t1.setAttribute("y", cy - 2);
    t1.setAttribute("text-anchor", "middle");
    t1.setAttribute("fill", "var(--text)");
    t1.setAttribute("font-size", "14");
    t1.setAttribute("font-weight", "800");
    t1.textContent = centerTop;
    svg.appendChild(t1);

    const t2 = document.createElementNS(ns, "text");
    t2.setAttribute("x", cx);
    t2.setAttribute("y", cy + 14);
    t2.setAttribute("text-anchor", "middle");
    t2.setAttribute("fill", "var(--text-muted)");
    t2.setAttribute("font-size", "10");
    t2.textContent = centerBottom;
    svg.appendChild(t2);

    container.appendChild(svg);
  }

  function renderBarList(container, items, { emptyText, onClick } = {}) {
    container.innerHTML = "";
    if (!items || items.length === 0) {
      const p = document.createElement("p");
      p.className = "muted-text";
      p.textContent = emptyText || "No data available.";
      container.appendChild(p);
      return;
    }

    const maxVal = Math.max(...items.map((i) => i.value), 1);
    items.forEach((item, idx) => {
      const wrap = document.createElement("div");
      wrap.className = "bar-item" + (onClick && item.clickable ? " clickable" : "");

      const top = document.createElement("div");
      top.className = "bar-top";
      const lbl = document.createElement("span");
      lbl.className = "bar-label";
      lbl.textContent = item.label;
      lbl.title = item.label;
      const val = document.createElement("span");
      val.className = "bar-value";
      val.textContent = item.rightText;
      top.appendChild(lbl);
      top.appendChild(val);

      const track = document.createElement("div");
      track.className = "bar-track";
      const fill = document.createElement("div");
      fill.className = "bar-fill";
      fill.style.width = `${item.value > 0 ? Math.max(2, (item.value / maxVal) * 100) : 0}%`;
      fill.style.backgroundColor = item.color || FOLDER_COLORS[idx % FOLDER_COLORS.length];
      track.appendChild(fill);

      wrap.appendChild(top);
      wrap.appendChild(track);
      if (onClick && item.clickable) {
        wrap.addEventListener("click", () => onClick(item));
      }
      container.appendChild(wrap);
    });
  }

  // ------------------------------------------------------------------
  // Background Job Polling
  // ------------------------------------------------------------------
  function stopJobPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    state.activeJobId = null;
    el("globalScanBar").classList.add("hidden");
  }

  function updateProgressUI(statusData) {
    const p = statusData.progress || {};
    el("globalScanPhase").textContent = p.phase || "Scanning...";
    const bits = [];
    if (p.files_scanned) bits.push(`${p.files_scanned.toLocaleString()} files`);
    if (p.dirs_scanned) bits.push(`${p.dirs_scanned.toLocaleString()} folders`);
    if (p.bytes_scanned_display && p.bytes_scanned > 0) bits.push(p.bytes_scanned_display);
    if (p.total_candidates) bits.push(`hashed ${p.hashed_files || 0}/${p.total_candidates}`);

    el("globalScanCounts").textContent = bits.join(" • ");
    el("globalScanElapsed").textContent = `${(p.elapsed_seconds || 0).toFixed(1)}s`;

    el("scanStatusBadge").textContent = "Scanning";
    el("scanPageProgressFill").style.width = "65%";
    el("scanPageStatusText").textContent = `${p.phase || "Scanning..."} ${bits.length ? "(" + bits.join(", ") + ")" : ""}`;
  }

  async function runJob(jobType, params, onComplete) {
    if (state.activeJobId) {
      await apiPost("/api/jobs/cancel", { job_id: state.activeJobId }).catch(() => {});
      stopJobPolling();
    }

    el("globalScanBar").classList.remove("hidden");
    el("globalScanPhase").textContent = "Starting scan...";
    el("globalScanCounts").textContent = "";
    el("globalScanElapsed").textContent = "0.0s";

    try {
      const started = await apiPost("/api/jobs/start", { type: jobType, ...params });
      const jobId = started.job_id;
      state.activeJobId = jobId;

      const pollOnce = async () => {
        if (state.activeJobId !== jobId) return;
        try {
          const st = await apiGet(`/api/jobs/status?job_id=${encodeURIComponent(jobId)}`);
          updateProgressUI(st);
          if (st.status === "completed" || st.status === "cancelled") {
            stopJobPolling();
            if (st.result) {
              onComplete(st.result, st.status === "cancelled");
            }
          } else if (st.status === "error") {
            stopJobPolling();
            el("scanStatusBadge").textContent = "Error";
            el("scanPageStatusText").textContent = st.error || "Scan failed.";
            alert(st.error || "Scan failed.");
          }
        } catch (err) {
          stopJobPolling();
          alert(err.message);
        }
      };

      state.pollTimer = setInterval(pollOnce, 250);
      await pollOnce();
    } catch (err) {
      stopJobPolling();
      alert(err.message);
    }
  }

  // ------------------------------------------------------------------
  // Unified Scan & Populating All Pages
  // ------------------------------------------------------------------
  function applyFullAnalysis(data, wasCancelled = false) {
    state.currentDirectory = data.directory;
    el("activeDirText").textContent = data.directory;
    el("activeDirBadge").title = data.directory;
    el("scanPathInput").value = data.directory;
    el("settingsDefaultPath").textContent = data.directory;

    const s = data.summary;
    const d = data.disk;

    // PAGE 1: OVERVIEW
    el("ovFiles").textContent = s.total_files_scanned.toLocaleString();
    el("ovFilesNote").textContent = s.warnings_count ? `${s.warnings_count} skipped` : "Accessible files";
    el("ovFolders").textContent = s.total_folders_scanned.toLocaleString();
    el("ovFoldersNote").textContent = `Inside ${data.directory_name}`;
    el("ovStorage").textContent = s.total_storage_display;
    el("ovStorageNote").textContent = `${s.total_storage_bytes.toLocaleString()} bytes`;
    el("ovDuplicates").textContent = s.duplicate_files.toLocaleString();
    el("ovDuplicatesNote").textContent = `${s.duplicate_groups} group(s) • Save ${s.potential_savings_display}`;
    el("ovFreeDisk").textContent = d ? `${d.free_gb.toFixed(2)} GB` : "—";
    el("ovFreeDiskNote").textContent = d ? `Free on ${d.drive} (${d.free_percent.toFixed(1)}%)` : "";

    renderDonut(
      el("ovDonutChart"),
      (data.categories || []).map((c) => ({
        value: c.total_bytes,
        color: CATEGORY_COLORS[c.category] || "#64748B",
      })),
      s.total_storage_display,
      "Analyzed"
    );
    renderBarList(
      el("ovCategoryBars"),
      (data.categories || []).map((c) => ({
        label: c.category,
        value: c.total_bytes,
        rightText: `${c.size_display} (${c.count})`,
        color: CATEGORY_COLORS[c.category] || "#64748B",
      })),
      { emptyText: "No files found." }
    );
    renderBarList(
      el("ovFolderBars"),
      (data.folders || []).slice(0, 6).map((f, i) => ({
        label: f.name,
        value: f.total_bytes,
        rightText: `${f.size_display} (${f.percent.toFixed(1)}%)`,
        color: FOLDER_COLORS[i % FOLDER_COLORS.length],
        clickable: !f.is_root_files,
        path: f.path,
      })),
      {
        emptyText: "No subfolders found.",
        onClick: (item) => runFullFolderScan(item.path),
      }
    );

    // PAGE 2: SCAN FILES
    el("scanStatusBadge").textContent = wasCancelled ? "Cancelled" : "Completed";
    el("scanPageProgressFill").style.width = "100%";
    el("scanPageStatusText").textContent = wasCancelled
      ? `Scan cancelled for ${data.directory} (partial results displayed).`
      : `Completed read-only scan of ${data.directory}.`;
    el("scanResFiles").textContent = s.total_files_scanned.toLocaleString();
    el("scanResFolders").textContent = s.total_folders_scanned.toLocaleString();
    el("scanResBytes").textContent = s.total_storage_display;
    el("scanResDups").textContent = `${s.duplicate_groups} (${s.potential_savings_display})`;

    const warns = data.warnings || [];
    el("scanWarnCountBadge").textContent = `${warns.length} Warning${warns.length === 1 ? "" : "s"}`;
    const warnBox = el("scanWarningsContainer");
    warnBox.innerHTML = "";
    if (warns.length === 0) {
      const p = document.createElement("p");
      p.className = "muted-text";
      p.textContent = "No permission warnings reported.";
      warnBox.appendChild(p);
    } else {
      const ul = document.createElement("ul");
      ul.className = "warnings-ul";
      for (const w of warns.slice(0, 100)) {
        const li = document.createElement("li");
        li.textContent = w;
        ul.appendChild(li);
      }
      warnBox.appendChild(ul);
    }

    // PAGE 4: LARGEST FILES
    renderLargestTable(
      data.largest_files || [],
      `Top ${(data.largest_files || []).length} largest files in ${data.directory}.`
    );

    // PAGE 5: DUPLICATES
    renderDuplicateGroups(data.duplicates || { rows: [], summary: {} });

    // PAGE 6: FILE TYPE STATISTICS
    renderTypeStatistics({
      categories: data.categories || [],
      total_bytes: s.total_storage_bytes,
      total_size_display: s.total_storage_display,
    });

    // PAGE 7: FOLDER-WISE STORAGE
    renderFolderStorage({
      directory: data.directory,
      folders: data.folders || [],
      total_size_display: s.total_storage_display,
      total_files: s.total_files_scanned,
    });

    // PAGE 8: DISK USAGE
    if (d) renderDiskUsagePanel(d);
  }

  async function runFullFolderScan(dirPath) {
    const target = (dirPath || el("scanPathInput").value || state.currentDirectory).trim();
    if (!target) {
      alert("Please choose a folder to scan.");
      return;
    }
    const excludeEmpty = el("dupExcludeEmptyChk").checked;
    await runJob(
      "dashboard",
      { path: target, top_n: 20, exclude_empty: excludeEmpty },
      async (result, cancelled) => {
        applyFullAnalysis(result, cancelled);
        try {
          await loadExplorerDirectory(result.directory);
        } catch (_err) {}
      }
    );
  }

  // ------------------------------------------------------------------
  // PAGE 3: FILE EXPLORER
  // ------------------------------------------------------------------
  function getExplorerSortParams() {
    return new URLSearchParams({
      sort_by: el("expSortBy").value,
      ascending: String(el("expSortOrder").value === "Ascending"),
      folders_first: String(el("expFoldersFirst").checked),
    });
  }

  function renderExplorerTable(entries) {
    state.explorerEntries = entries;
    state.selectedExplorerPath = "";
    const tbody = el("explorerTbody");
    tbody.innerHTML = "";

    for (const entry of entries) {
      const tr = document.createElement("tr");
      if (entry.is_dir) tr.classList.add("is-folder");
      tr.appendChild(makeCell(entry.name));
      tr.appendChild(makeCell(entry.file_type));
      tr.appendChild(makeCell(entry.size_display, "align-right"));
      tr.appendChild(makeCell(entry.modified_display));
      tr.appendChild(makeCell(entry.permissions_display, "align-center"));

      tr.addEventListener("click", () => {
        for (const r of tbody.querySelectorAll("tr.selected")) r.classList.remove("selected");
        tr.classList.add("selected");
        state.selectedExplorerPath = entry.path;
      });
      tr.addEventListener("dblclick", () => openDetailsModal(entry));
      tbody.appendChild(tr);
    }
  }

  async function loadExplorerDirectory(dirPath) {
    if (!dirPath) return;
    const qs = getExplorerSortParams();
    qs.set("path", dirPath);
    const data = await apiGet(`/api/list?${qs.toString()}`);
    state.isSearchActive = false;
    renderExplorerTable(data.entries || []);
    el("explorerStatusLine").textContent = `Showing ${data.entries.length} item(s) in ${data.directory}.`;
  }

  async function runExplorerSearch() {
    if (!state.currentDirectory) return;
    const query = el("expSearchQuery").value.trim();
    const ext = el("expSearchExt").value.trim();
    if (!query && !ext) {
      alert("Enter a search keyword or file extension (e.g. .pdf).");
      return;
    }
    const qs = getExplorerSortParams();
    qs.set("path", state.currentDirectory);
    qs.set("query", query);
    qs.set("ext", ext);
    qs.set("recursive", String(el("expSearchRecursive").checked));
    const data = await apiGet(`/api/search?${qs.toString()}`);
    state.isSearchActive = true;
    renderExplorerTable(data.entries || []);
    el("explorerStatusLine").textContent = `Found ${data.entries.length} matching item(s) in ${data.directory}.`;
  }

  // ------------------------------------------------------------------
  // PAGE 4: LARGEST FILES FINDER
  // ------------------------------------------------------------------
  function renderLargestTable(entries, note) {
    state.largestEntries = entries;
    state.selectedLargestPath = "";
    el("largestNote").textContent = note;

    const tbody = el("largestTbody");
    tbody.innerHTML = "";
    entries.forEach((entry, idx) => {
      const tr = document.createElement("tr");
      tr.appendChild(makeCell(String(idx + 1), "align-center"));
      tr.appendChild(makeCell(entry.name));
      tr.appendChild(makeCell(entry.path));
      tr.appendChild(makeCell(entry.size_display, "align-right"));

      tr.addEventListener("click", () => {
        for (const r of tbody.querySelectorAll("tr.selected")) r.classList.remove("selected");
        tr.classList.add("selected");
        state.selectedLargestPath = entry.path;
      });
      tr.addEventListener("dblclick", () => openDetailsModal(entry));
      tbody.appendChild(tr);
    });
  }

  // ------------------------------------------------------------------
  // PAGE 5: DUPLICATE FILE DETECTION (GROUPED CARDS)
  // ------------------------------------------------------------------
  function renderDuplicateGroups(dupPayload) {
    const rows = dupPayload.rows || [];
    const summary = dupPayload.summary || {};

    el("dupGroupsVal").textContent = (summary.total_groups || 0).toLocaleString();
    el("dupFilesVal").textContent = (summary.total_duplicate_files || 0).toLocaleString();
    el("dupSavingsVal").textContent = summary.wasted_display || "0 Bytes";

    const container = el("dupGroupsContainer");
    container.innerHTML = "";

    if (rows.length === 0) {
      const card = document.createElement("div");
      card.className = "card";
      const p = document.createElement("p");
      p.className = "muted-text";
      p.textContent = summary.total_files_scanned
        ? `No duplicate files found across ${summary.total_files_scanned.toLocaleString()} scanned files.`
        : 'Click "Scan for Duplicates" to analyze identical files by SHA-256 content hash.';
      card.appendChild(p);
      container.appendChild(card);
      return;
    }

    // Group rows by group label cleanly
    const grouped = new Map();
    for (const r of rows) {
      if (!grouped.has(r.group)) grouped.set(r.group, []);
      grouped.get(r.group).push(r);
    }

    for (const [groupName, items] of grouped.entries()) {
      const first = items[0];
      const card = document.createElement("div");
      card.className = "dup-group-card";

      const head = document.createElement("div");
      head.className = "dup-group-head";

      const title = document.createElement("span");
      title.className = "dup-group-title";
      title.textContent = `${groupName} • ${items.length} identical files • SHA-256: ${first.short_hash || (first.hash || "").slice(0, 12)}`;

      const savings = document.createElement("span");
      savings.className = "dup-group-savings";
      savings.textContent = `Potential Savings: ${first.group_savings_display || first.size_display}`;

      head.appendChild(title);
      head.appendChild(savings);
      card.appendChild(head);

      const tbl = document.createElement("table");
      tbl.className = "data-table";
      tbl.innerHTML =
        "<thead><tr><th>File Name</th><th>Location</th><th class='align-right'>Size</th><th class='align-right'>Action</th></tr></thead>";
      const tbody = document.createElement("tbody");

      for (const item of items) {
        const tr = document.createElement("tr");
        tr.appendChild(makeCell(item.name));
        tr.appendChild(makeCell(item.path));
        tr.appendChild(makeCell(item.size_display, "align-right"));

        const actionTd = document.createElement("td");
        actionTd.className = "align-right";
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-sm";
        btn.textContent = "Open Folder";
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          openInExplorer(item.path);
        });
        actionTd.appendChild(btn);
        tr.appendChild(actionTd);

        tr.addEventListener("dblclick", () => inspectPathByMetadata(item.path));
        tbody.appendChild(tr);
      }

      tbl.appendChild(tbody);
      card.appendChild(tbl);
      container.appendChild(card);
    }
  }

  // ------------------------------------------------------------------
  // PAGE 6: FILE TYPE STATISTICS
  // ------------------------------------------------------------------
  function renderTypeStatistics(catData) {
    const cats = catData.categories || [];
    renderDonut(
      el("typesPieChart"),
      cats.map((c) => ({
        value: c.total_bytes,
        color: CATEGORY_COLORS[c.category] || "#64748B",
      })),
      catData.total_size_display || "0 Bytes",
      "Total Storage"
    );

    renderBarList(
      el("typesStorageBars"),
      cats.map((c) => ({
        label: c.category,
        value: c.total_bytes,
        rightText: `${c.size_display} (${c.size_percent.toFixed(1)}%)`,
        color: CATEGORY_COLORS[c.category] || "#64748B",
      })),
      { emptyText: "No storage data." }
    );

    renderBarList(
      el("typesCountBars"),
      cats.map((c) => ({
        label: c.category,
        value: c.count,
        rightText: `${c.count.toLocaleString()} (${c.count_percent.toFixed(1)}%)`,
        color: CATEGORY_COLORS[c.category] || "#64748B",
      })),
      { emptyText: "No file counts." }
    );

    const tbody = el("typesTbody");
    tbody.innerHTML = "";
    for (const c of cats) {
      const tr = document.createElement("tr");
      tr.appendChild(makeCell(c.category));
      tr.appendChild(makeCell(c.count.toLocaleString(), "align-right"));
      tr.appendChild(makeCell(`${c.count_percent.toFixed(1)}%`, "align-right"));
      tr.appendChild(makeCell(c.size_display, "align-right"));
      tr.appendChild(makeCell(`${c.size_percent.toFixed(1)}%`, "align-right"));
      tbody.appendChild(tr);
    }
  }

  // ------------------------------------------------------------------
  // PAGE 7: FOLDER-WISE STORAGE ANALYSIS
  // ------------------------------------------------------------------
  function renderFolderStorage(folderData) {
    state.selectedFolderRowPath = "";
    const list = folderData.folders || [];
    el("foldersSummaryText").textContent =
      `Analyzed ${folderData.total_size_display} across ${folderData.total_files.toLocaleString()} files in ${folderData.directory}.`;

    renderBarList(
      el("foldersBarChart"),
      list.slice(0, 10).map((f, i) => ({
        label: f.name,
        value: f.total_bytes,
        rightText: `${f.size_display} (${f.percent.toFixed(1)}%)`,
        color: FOLDER_COLORS[i % FOLDER_COLORS.length],
        clickable: !f.is_root_files,
        path: f.path,
      })),
      {
        emptyText: "No subfolders found.",
        onClick: (item) => runFullFolderScan(item.path),
      }
    );

    const tbody = el("foldersTbody");
    tbody.innerHTML = "";
    list.forEach((f, idx) => {
      const tr = document.createElement("tr");
      if (!f.is_root_files) tr.classList.add("is-folder");
      tr.appendChild(makeCell(String(idx + 1), "align-center"));
      tr.appendChild(makeCell(f.name));
      tr.appendChild(makeCell(f.size_display, "align-right"));
      tr.appendChild(makeCell(`${f.percent.toFixed(1)}%`, "align-right"));
      tr.appendChild(makeCell(f.file_count.toLocaleString(), "align-right"));

      tr.addEventListener("click", () => {
        for (const r of tbody.querySelectorAll("tr.selected")) r.classList.remove("selected");
        tr.classList.add("selected");
        state.selectedFolderRowPath = f.path;
      });
      tr.addEventListener("dblclick", () => {
        if (!f.is_root_files) runFullFolderScan(f.path);
      });
      tbody.appendChild(tr);
    });
  }

  // ------------------------------------------------------------------
  // PAGE 8: DISK USAGE ANALYSIS
  // ------------------------------------------------------------------
  function renderDiskUsagePanel(disk) {
    if (!disk) return;
    el("diskTotalVal").textContent = `${disk.total_gb.toFixed(2)} GB`;
    el("diskDriveLabel").textContent = `Drive ${disk.drive}`;
    el("diskUsedVal").textContent = `${disk.used_gb.toFixed(2)} GB`;
    el("diskFreeVal").textContent = `${disk.free_gb.toFixed(2)} GB`;
    el("diskPctVal").textContent = `${disk.used_percent.toFixed(1)}%`;
    el("diskFreePctNote").textContent = `${disk.free_percent.toFixed(1)}% free`;
    el("diskUsedBarFill").style.width = `${Math.min(100, Math.max(0, disk.used_percent)).toFixed(1)}%`;
    el("diskLegendUsed").textContent = `Used: ${disk.used_gb.toFixed(2)} GB (${disk.used_percent.toFixed(1)}%)`;
    el("diskLegendFree").textContent = `Free: ${disk.free_gb.toFixed(2)} GB (${disk.free_percent.toFixed(1)}%)`;

    renderDonut(
      el("diskGaugeChart"),
      [
        { value: disk.used_bytes, color: "#2563EB" },
        { value: disk.free_bytes, color: "#CBD5E1" },
      ],
      `${disk.used_percent.toFixed(1)}%`,
      `Used (${disk.drive})`,
      170
    );
  }

  async function refreshDiskPage() {
    try {
      const drivesData = await apiGet("/api/drives");
      state.drivesList = drivesData.drives || [];
      const select = el("diskDriveSelect");
      const prev = select.value;
      select.innerHTML = "";
      for (const drv of state.drivesList) {
        const opt = document.createElement("option");
        opt.value = drv;
        opt.textContent = drv;
        select.appendChild(opt);
      }
      if (prev && state.drivesList.includes(prev)) select.value = prev;
      const target = select.value || state.currentDirectory || "";
      const diskRes = await apiGet(`/api/disk-usage?path=${encodeURIComponent(target)}`);
      renderDiskUsagePanel(diskRes.disk);
    } catch (err) {
      alert(err.message);
    }
  }

  // ------------------------------------------------------------------
  // Modals: Folder Picker & File Details
  // ------------------------------------------------------------------
  async function loadPickerDirectory(dirPath) {
    try {
      const data = await apiGet(`/api/subdirs?path=${encodeURIComponent(dirPath)}`);
      state.pickerCurrentDir = data.current_path;
      state.pickerParentDir = data.parent_path;
      state.pickerSelectedDir = data.current_path;
      el("pickerCurrentInput").value = data.current_path;
      el("pickerUpBtn").disabled = !data.parent_path;

      const listEl = el("pickerList");
      listEl.innerHTML = "";
      if (!data.subdirectories || data.subdirectories.length === 0) {
        const empty = document.createElement("div");
        empty.className = "picker-row";
        empty.textContent = "(No subdirectories)";
        listEl.appendChild(empty);
        return;
      }

      for (const sub of data.subdirectories) {
        const row = document.createElement("div");
        row.className = "picker-row";
        row.textContent = `📁 ${sub.name}`;
        row.addEventListener("click", () => {
          for (const r of listEl.querySelectorAll(".picker-row.selected")) r.classList.remove("selected");
          row.classList.add("selected");
          state.pickerSelectedDir = sub.path;
          el("pickerCurrentInput").value = sub.path;
        });
        row.addEventListener("dblclick", () => loadPickerDirectory(sub.path));
        listEl.appendChild(row);
      }
    } catch (err) {
      alert(err.message);
    }
  }

  function openFolderPicker() {
    const quick = el("pickerQuickLocs");
    quick.innerHTML = "";
    for (const loc of state.quickLocations) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip-btn";
      btn.textContent = loc.label;
      btn.addEventListener("click", () => loadPickerDirectory(loc.path));
      quick.appendChild(btn);
    }
    el("pickerModal").classList.remove("hidden");
    loadPickerDirectory(state.currentDirectory || state.defaultPath);
  }

  async function inspectPathByMetadata(targetPath) {
    try {
      const data = await apiGet(`/api/metadata?path=${encodeURIComponent(targetPath)}`);
      openDetailsModal(data.entry);
    } catch (err) {
      alert(err.message);
    }
  }

  function addInfoRow(dl, label, value) {
    const dt = document.createElement("dt");
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.textContent = value;
    dl.appendChild(dt);
    dl.appendChild(dd);
  }

  function openDetailsModal(entry) {
    state.detailsPath = entry.path;
    el("detailsTitle").textContent = entry.name;
    el("detailsSubtitle").textContent = `Type: ${entry.file_type}`;

    const meta = el("detailsMetaGrid");
    meta.innerHTML = "";
    addInfoRow(meta, "File Name", entry.name);
    addInfoRow(meta, "Full Path", entry.path);
    addInfoRow(meta, "Type", entry.file_type);
    addInfoRow(
      meta,
      "Size",
      entry.is_dir ? "<DIR>" : `${entry.size_display} (${entry.size_bytes.toLocaleString()} bytes)`
    );
    addInfoRow(meta, "Created Date", entry.created_display);
    addInfoRow(meta, "Modified Date", entry.modified_display);
    addInfoRow(meta, "Last Accessed", entry.accessed_display);

    const perms = entry.permissions_info || {};
    const permGrid = el("detailsPermGrid");
    permGrid.innerHTML = "";
    addInfoRow(permGrid, "Read", perms.read ? "Allowed" : "Denied");
    addInfoRow(permGrid, "Write", perms.write ? "Allowed" : "Denied");
    addInfoRow(permGrid, "Execute", perms.execute ? "Allowed" : "Denied");
    addInfoRow(permGrid, "Mode (os.stat)", `${perms.mode_string || "Unavailable"} (${perms.octal_mode || "N/A"})`);
    el("detailsPermNote").textContent = perms.platform_note || "";
    el("detailsModal").classList.remove("hidden");
  }

  async function openInExplorer(targetPath) {
    if (!targetPath) {
      alert("Please select an item first.");
      return;
    }
    try {
      await apiPost("/api/open-explorer", { path: targetPath });
    } catch (err) {
      alert(err.message);
    }
  }

  // ------------------------------------------------------------------
  // Bindings
  // ------------------------------------------------------------------
  // Screen 1 bindings
  el("getStartedBtn").addEventListener("click", openDashboardScreen);
  el("exploreFeaturesBtn").addEventListener("click", () => {
    const sec = el("featuresSection");
    sec.classList.toggle("hidden");
    if (!sec.classList.contains("hidden")) {
      sec.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });

  // Screen 2 Navigation bindings
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => navigateToPage(btn.dataset.page));
  });
  document.querySelectorAll("[data-goto-page]").forEach((btn) => {
    btn.addEventListener("click", () => navigateToPage(btn.dataset.gotoPage));
  });
  el("backToOverviewBtn").addEventListener("click", () => navigateToPage("overviewPage"));
  el("backToWelcomeBtn").addEventListener("click", openWelcomeScreen);
  el("mobileMenuBtn").addEventListener("click", () => el("sidebar").classList.toggle("open"));

  // Global cancel
  el("globalCancelScanBtn").addEventListener("click", async () => {
    if (state.activeJobId) {
      await apiPost("/api/jobs/cancel", { job_id: state.activeJobId }).catch(() => {});
    }
  });

  // Page 2: Scan Files
  el("scanBrowseBtn").addEventListener("click", openFolderPicker);
  el("startScanBtn").addEventListener("click", () => runFullFolderScan(el("scanPathInput").value));
  el("scanPathInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") runFullFolderScan(el("scanPathInput").value);
  });

  // Page 3: File Explorer
  document.querySelectorAll("#explorerTable thead th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const f = th.dataset.sort;
      if (el("expSortBy").value === f) {
        el("expSortOrder").value = el("expSortOrder").value === "Ascending" ? "Descending" : "Ascending";
      } else {
        el("expSortBy").value = f;
        el("expSortOrder").value = "Ascending";
      }
      if (state.isSearchActive) runExplorerSearch();
      else loadExplorerDirectory(state.currentDirectory);
    });
  });
  el("expSearchBtn").addEventListener("click", runExplorerSearch);
  el("expClearBtn").addEventListener("click", () => {
    el("expSearchQuery").value = "";
    el("expSearchExt").value = "";
    loadExplorerDirectory(state.currentDirectory);
  });
  el("expSortBy").addEventListener("change", () =>
    state.isSearchActive ? runExplorerSearch() : loadExplorerDirectory(state.currentDirectory)
  );
  el("expSortOrder").addEventListener("change", () =>
    state.isSearchActive ? runExplorerSearch() : loadExplorerDirectory(state.currentDirectory)
  );
  el("expFoldersFirst").addEventListener("change", () =>
    state.isSearchActive ? runExplorerSearch() : loadExplorerDirectory(state.currentDirectory)
  );
  el("expInspectBtn").addEventListener("click", () => {
    const entry = state.explorerEntries.find((e) => e.path === state.selectedExplorerPath);
    if (!entry) return alert("Select a file or folder first.");
    openDetailsModal(entry);
  });
  el("expOpenFolderBtn").addEventListener("click", () => openInExplorer(state.selectedExplorerPath));

  // Page 4: Largest Files
  el("findLargestBtn").addEventListener("click", () => {
    const scope = el("largestScope").value;
    if (scope === "pc") {
      runJob("largest_pc", { top_n: 20 }, (res, cancelled) => {
        const stats = res.stats || {};
        const drives = (stats.roots_scanned || []).join(", ");
        renderLargestTable(
          res.entries || [],
          `${cancelled ? "Cancelled — partial " : ""}Top ${(res.entries || []).length} across [${drives}] (${(stats.files_scanned || 0).toLocaleString()} files scanned).`
        );
      });
    } else if (state.currentDirectory) {
      runJob("largest_folder", { path: state.currentDirectory, top_n: 20 }, (res) => {
        renderLargestTable(
          res.entries || [],
          `Top ${(res.entries || []).length} largest files in ${state.currentDirectory}.`
        );
      });
    }
  });
  el("largestInspectBtn").addEventListener("click", () => {
    const entry = state.largestEntries.find((e) => e.path === state.selectedLargestPath);
    if (!entry) return alert("Select a file first.");
    openDetailsModal(entry);
  });
  el("largestOpenBtn").addEventListener("click", () => openInExplorer(state.selectedLargestPath));

  // Page 5: Duplicates
  el("scanDuplicatesBtn").addEventListener("click", () => {
    if (!state.currentDirectory) return;
    runJob(
      "duplicates",
      { path: state.currentDirectory, exclude_empty: el("dupExcludeEmptyChk").checked },
      renderDuplicateGroups
    );
  });

  // Page 6: File Type Statistics
  el("runTypesBtn").addEventListener("click", () => {
    if (!state.currentDirectory) return;
    runJob(
      "storage_categories",
      { path: state.currentDirectory, recursive: el("typesRecursiveChk").checked },
      renderTypeStatistics
    );
  });

  // Page 7: Folder Storage
  el("runFolderStorageBtn").addEventListener("click", () => {
    if (!state.currentDirectory) return;
    runJob("folder_storage", { path: state.currentDirectory }, renderFolderStorage);
  });
  el("foldersDrillBtn").addEventListener("click", () => {
    if (!state.selectedFolderRowPath) return alert("Select a folder from the table first.");
    runFullFolderScan(state.selectedFolderRowPath);
  });
  el("foldersOpenBtn").addEventListener("click", () =>
    openInExplorer(state.selectedFolderRowPath || state.currentDirectory)
  );

  // Page 8: Disk Usage
  el("refreshDiskPageBtn").addEventListener("click", refreshDiskPage);
  el("diskDriveSelect").addEventListener("change", async () => {
    const diskRes = await apiGet(`/api/disk-usage?path=${encodeURIComponent(el("diskDriveSelect").value)}`);
    renderDiskUsagePanel(diskRes.disk);
  });

  // Page 9: Reports
  document.querySelectorAll(".report-export-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const reportType = btn.dataset.report;
      if (!state.currentDirectory && reportType !== "largest_pc") {
        alert("Please scan or select a directory first.");
        return;
      }
      const qs = new URLSearchParams({
        report_type: reportType,
        path: state.currentDirectory,
        top_n: "20",
        exclude_empty: String(el("dupExcludeEmptyChk").checked),
        recursive: String(el("typesRecursiveChk").checked),
      });
      if (reportType === "explorer") {
        const expQs = getExplorerSortParams();
        expQs.forEach((v, k) => qs.set(k, v));
        qs.set("is_search", String(state.isSearchActive));
        qs.set("query", el("expSearchQuery").value.trim());
        qs.set("ext", el("expSearchExt").value.trim());
      }

      const banner = el("reportStatusBanner");
      banner.textContent = `Generating ${reportType} CSV report for ${state.currentDirectory}...`;
      banner.classList.remove("hidden");

      window.location.href = `/api/export-csv?${qs.toString()}`;
      setTimeout(() => {
        banner.textContent = `CSV report (${reportType}) exported successfully at ${new Date().toLocaleTimeString()}.`;
      }, 300);
    });
  });

  // Page 10: Settings (Theme + Preferences)
  function applyTheme(theme) {
    const resolved = theme === "dark" ? "dark" : "light";
    if (resolved === "dark") document.documentElement.setAttribute("data-theme", "dark");
    else document.documentElement.removeAttribute("data-theme");
    el("themeLightBtn").classList.toggle("active", resolved === "light");
    el("themeLightBtn").setAttribute("aria-pressed", String(resolved === "light"));
    el("themeDarkBtn").classList.toggle("active", resolved === "dark");
    el("themeDarkBtn").setAttribute("aria-pressed", String(resolved === "dark"));
    try {
      localStorage.setItem("fsa-theme", resolved);
    } catch (_err) {}
  }

  el("themeLightBtn").addEventListener("click", () => applyTheme("light"));
  el("themeDarkBtn").addEventListener("click", () => applyTheme("dark"));
  el("settingsExcludeEmpty").addEventListener("change", () => {
    el("dupExcludeEmptyChk").checked = el("settingsExcludeEmpty").checked;
  });
  el("dupExcludeEmptyChk").addEventListener("change", () => {
    el("settingsExcludeEmpty").checked = el("dupExcludeEmptyChk").checked;
  });

  // Modal bindings
  el("pickerCloseX").addEventListener("click", () => el("pickerModal").classList.add("hidden"));
  el("pickerCancelBtn").addEventListener("click", () => el("pickerModal").classList.add("hidden"));
  el("pickerUpBtn").addEventListener("click", () => {
    if (state.pickerParentDir) loadPickerDirectory(state.pickerParentDir);
  });
  el("pickerConfirmBtn").addEventListener("click", () => {
    const chosen = state.pickerSelectedDir || el("pickerCurrentInput").value.trim();
    if (!chosen) return;
    el("pickerModal").classList.add("hidden");
    el("scanPathInput").value = chosen;
    runFullFolderScan(chosen);
  });

  el("detailsCloseX").addEventListener("click", () => el("detailsModal").classList.add("hidden"));
  el("detailsCloseBtn").addEventListener("click", () => el("detailsModal").classList.add("hidden"));
  el("detailsOpenFolderBtn").addEventListener("click", () => openInExplorer(state.detailsPath));

  // ------------------------------------------------------------------
  // Boot Dashboard Data (runs when user clicks GET STARTED)
  // ------------------------------------------------------------------
  async function bootDashboardData() {
    try {
      const defaults = await apiGet("/api/default-dir");
      state.defaultPath = defaults.default_path || "";
      state.quickLocations = defaults.quick_locations || [];

      const chipsEl = el("scanQuickChips");
      chipsEl.innerHTML = "";
      for (const loc of state.quickLocations) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "chip-btn";
        chip.textContent = loc.label;
        chip.addEventListener("click", () => {
          el("scanPathInput").value = loc.path;
          runFullFolderScan(loc.path);
        });
        chipsEl.appendChild(chip);
      }

      if (state.defaultPath) {
        el("scanPathInput").value = state.defaultPath;
        await runFullFolderScan(state.defaultPath);
      }
    } catch (err) {
      alert(err.message);
    }
  }

  // Apply persisted theme on initial Welcome load (stay on Welcome screen!)
  try {
    applyTheme(localStorage.getItem("fsa-theme") || "light");
  } catch (_err) {
    applyTheme("light");
  }
})();
