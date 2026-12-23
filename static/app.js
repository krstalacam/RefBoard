(() => {
  "use strict";

  // Preloaded 1x1 transparent image so Chromium NEVER falls back to screenshotting card overlays on drag (#4)
  const TRANSPARENT_DRAG_IMG = new Image();
  TRANSPARENT_DRAG_IMG.src = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";

  // Unified shared palette for BOTH Frames and Sticky Notes (#5!)
  const SHARED_COLORS = ["#f0b93a", "#d97757", "#4ea8de", "#2ec4b6", "#a3be8c", "#9b87f5", "#64748b"];
  const CUSTOM_COLORS_KEY = "refboard_custom_colors";

  function loadCustomColors() {
    try {
      const arr = JSON.parse(localStorage.getItem(CUSTOM_COLORS_KEY) || "[]");
      return Array.isArray(arr) ? arr.filter((c) => /^#[0-9a-f]{6}$/i.test(c)) : [];
    } catch (_) { return []; }
  }
  function saveCustomColors(arr) {
    localStorage.setItem(CUSTOM_COLORS_KEY, JSON.stringify(arr));
  }

  const ICO = {
    star: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
    starFill: `<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
    edit: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
    gray: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/></svg>`,
    flip: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 3H5a2 2 0 0 0-2 2v14c0 1.1.9 2 2 2h3"/><path d="M16 3h3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-3"/><line x1="12" y1="20" x2="12" y2="4"/></svg>`,
    more: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="5" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="19" cy="12" r="1.4" fill="currentColor"/></svg>`,
    grid: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>`,
    png: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>`,
    fit: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M15 3h6v6"/><path d="M9 21H3v-6"/><path d="M21 3l-7 7"/><path d="M3 21l7-7"/></svg>`,
    trash: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>`,
    plus: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>`,
    zoom: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>`,
    matchW: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="7 8 3 12 7 16"/><polyline points="17 8 21 12 17 16"/><line x1="3" y1="12" x2="21" y2="12"/></svg>`,
    matchH: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="8 7 12 3 16 7"/><polyline points="8 17 12 21 16 17"/><line x1="12" y1="3" x2="12" y2="21"/></svg>`,
    alignL: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="4" y1="3" x2="4" y2="21"/><rect x="8" y="6" width="12" height="4" rx="1"/><rect x="8" y="14" width="8" height="4" rx="1"/></svg>`,
    alignT: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="3" y1="4" x2="21" y2="4"/><rect x="6" y="8" width="4" height="12" rx="1"/><rect x="14" y="8" width="4" height="8" rx="1"/></svg>`,
    ext: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>`,
    folder: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
    chevR: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="9 18 15 12 9 6"/></svg>`,
    check: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`,
    thumbUp: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 10v11H3V10z"/><path d="M7 10l4-8a2.5 2.5 0 0 1 2.5 2.5V8H20a2 2 0 0 1 2 2.3l-1.4 8A2 2 0 0 1 18.6 20H7"/></svg>`,
    thumbDown: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 14V3h4v11z"/><path d="M17 14l-4 8a2.5 2.5 0 0 1-2.5-2.5V16H4a2 2 0 0 1-2-2.3l1.4-8A2 2 0 0 1 5.4 4H17"/></svg>`,
    like: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`,
    dislike: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
    unmark: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="5.6" y1="5.6" x2="18.4" y2="18.4"/></svg>`,
    reset: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>`,
    closeSm: `<svg width="9" height="9" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
  };

  // --- STATE ---
  const state = {
    online: true,
    defaultExportDir: "",
    exportDirHandle: null,
    projects: [],
    activeProjectId: null,
    board: {
      version: 1,
      viewport: { x: 100, y: 80, zoom: 0.35 },
      grayscale_all: false,
      frames: [],
      items: [],
      notes: [],
      arrows: [],
    },
    boardMtime: 0,
    projectsRev: null,
    assetsRev: null,
    assets: [],
    assetsById: {},
    assetsTotal: 0,
    assetsMatched: 0,
    assetFacets: { categories: [], collections: [] },
    fbTally: { approve: 0, reject: 0, none: 0 }, // marks changed since the last save (history summary)
    assetFilterMode: "all",
    assetSearch: "",
    assetBoardFilter: "",
    selectedAssetIds: new Set(),
    lastSelectedAssetId: null,
    lastSelectedAssetIdx: null,

    selectedItemIds: new Set(),
    selectedNoteIds: new Set(),
    selectedFrameIds: new Set(),
    selectedFrameId: null,
    selectedNoteId: null,
    editingNoteId: null,
    clipboard: null,
    lastMouseClient: null,

    spaceDown: false,
    isDirty: false,
    saveTimer: null,
    saving: false,

    frameModalId: null,
    frameModalColor: "#4ea8de",
    imageNoteModalItemId: null,

    connecting: null,
    lightboxList: [],
    lightboxIdx: 0,
    toastTimer: null,
  };

  const $ = (id) => document.getElementById(id);
  const el = {
    bootSplash: $("bootSplash"),
    offlineBanner: $("offlineBanner"),
    connDot: $("connDot"),

    btnProjectSwitcher: $("btnProjectSwitcher"),
    activeProjectName: $("activeProjectName"),
    projectPopover: $("projectPopover"),
    projectList: $("projectList"),
    btnImportProjectMenu: $("btnImportProjectMenu"),
    projectZipInput: $("projectZipInput"),
    btnNewProject: $("btnNewProject"),

    btnFrameJump: $("btnFrameJump"),
    frameJumpPopover: $("frameJumpPopover"),
    frameJumpList: $("frameJumpList"),

    btnOpenImport: $("btnOpenImport"),
    btnExportMenu: $("btnExportMenu"),
    btnExportFullPng: $("btnExportFullPng"),
    btnBoardMenu: $("btnBoardMenu"),
    boardMenuPopover: $("boardMenuPopover"),
    boardStatsMini: $("boardStatsMini"),
    btnOpenHistoryModal: $("btnOpenHistoryModal"),
    btnOpenAgentModal: $("btnOpenAgentModal"),
    agentMenuDot: $("agentMenuDot"),
    agentModal: $("agentModal"),
    lbVideo: $("lbVideo"),
    lbLikeBtn: $("lbLikeBtn"),
    lbDislikeBtn: $("lbDislikeBtn"),
    btnToggleTheme: $("btnToggleTheme"),
    themeToggleLabel: $("themeToggleLabel"),

    floatTopLeft: $("floatTopLeft"),
    leftDrawerWrap: $("leftDrawerWrap"),
    btnCollapseLeft: $("btnCollapseLeft"),
    btnReopenLeft: $("btnReopenLeft"),
    drawerResizer: $("drawerResizer"),
    assetCountBadge: $("assetCountBadge"),
    assetSearch: $("assetSearch"),
    assetFilterRow: $("assetFilterRow"),
    assetBulkBar: $("assetBulkBar"),
    assetSelCount: $("assetSelCount"),
    btnPlaceSelectedAssets: $("btnPlaceSelectedAssets"),
    btnDeleteSelectedAssets: $("btnDeleteSelectedAssets"),
    btnClearAssetSel: $("btnClearAssetSel"),
    assetGridWrap: $("assetGridWrap"),
    assetGrid: $("assetGrid"),
    assetScrollbar: $("assetScrollbar"),
    assetScrollThumb: $("assetScrollThumb"),
    assetScrollTip: $("assetScrollTip"),

    viewport: $("canvasViewport"),
    grid: $("canvasGrid"),
    world: $("canvasWorld"),
    worldZoom: $("canvasZoom"),
    framesLayer: $("framesLayer"),
    arrowsLayer: $("arrowsLayer"),
    itemsLayer: $("itemsLayer"),
    notesLayer: $("notesLayer"),
    marqueeBox: $("marqueeBox"),
    dropBanner: $("dropBanner"),
    dropGhost: $("dropGhost"),

    btnPickLocalMedia: $("btnPickLocalMedia"),
    fileUploadInput: $("fileUploadInput"),
    btnAddFrame: $("btnAddFrame"),
    btnAddNote: $("btnAddNote"),
    btnPackSel: $("btnPackSel"),
    btnGrayscaleAll: $("btnGrayscaleAll"),
    btnUndo: $("btnUndo"),
    btnRedo: $("btnRedo"),

    btnZoomOut: $("btnZoomOut"),
    btnZoomReset: $("btnZoomReset"),
    zoomLabel: $("zoomLabel"),
    btnZoomIn: $("btnZoomIn"),
    btnFitAll: $("btnFitAll"),

    contextMenu: $("contextMenu"),
    toastContainer: $("toastContainer"),

    importModal: $("importModal"),
    importUrlInput: $("importUrlInput"),
    importUrlType: $("importUrlType"),
    importPlaceOnBoard: $("importPlaceOnBoard"),
    importProgressWrap: $("importProgressWrap"),
    importProgressFill: $("importProgressFill"),
    importProgressText: $("importProgressText"),
    btnStartImport: $("btnStartImport"),

    exportFolderModal: $("exportFolderModal"),
    exportDirInput: $("exportDirInput"),
    btnBrowseExportDir: $("btnBrowseExportDir"),
    btnConfirmExportFolders: $("btnConfirmExportFolders"),

    frameModal: $("frameModal"),
    fmTitleInput: $("fmTitleInput"),
    fmSubInput: $("fmSubInput"),
    fmColorGrid: $("fmColorGrid"),
    fmBgOpacityInput: $("fmBgOpacityInput"),
    fmBgOpacityVal: $("fmBgOpacityVal"),
    fmDeleteBtn: $("fmDeleteBtn"),
    fmSaveBtn: $("fmSaveBtn"),

    imageNoteModal: $("imageNoteModal"),
    inmTextarea: $("inmTextarea"),
    inmSaveBtn: $("inmSaveBtn"),

    historyModal: $("historyModal"),
    tabHistory: $("tabHistory"),
    tabBackups: $("tabBackups"),
    backupLabelInput: $("backupLabelInput"),
    btnCreateBackup: $("btnCreateBackup"),
    historyList: $("historyList"),
    backupsList: $("backupsList"),

    projectModal: $("projectModal"),
    projectModalTitle: $("projectModalTitle"),
    projectModalMeta: $("projectModalMeta"),
    projectSaveStatus: $("projectSaveStatus"),
    projectNameInput: $("projectNameInput"),
    projectDescInput: $("projectDescInput"),
    projectTemplateField: $("projectTemplateField"),
    projectTemplateSelect: $("projectTemplateSelect"),
    btnDeleteProject: $("btnDeleteProject"),
    btnSaveProjectModal: $("btnSaveProjectModal"),

    dialogModal: $("dialogModal"),
    dialogTitle: $("dialogTitle"),
    dialogMessage: $("dialogMessage"),
    dialogInput: $("dialogInput"),
    dialogCheckWrap: $("dialogCheckWrap"),
    dialogCheckbox: $("dialogCheckbox"),
    dialogCheckboxLabel: $("dialogCheckboxLabel"),
    dialogExtraBtn: $("dialogExtraBtn"),
    dialogOkBtn: $("dialogOkBtn"),
    dialogCloseX: $("dialogCloseX"),

    lightboxModal: $("lightboxModal"),
    lbTitle: $("lbTitle"),
    lbPrimaryBtn: $("lbPrimaryBtn"),
    lbSourceLink: $("lbSourceLink"),
    lbCloseBtn: $("lbCloseBtn"),
    lbPrevBtn: $("lbPrevBtn"),
    lbNextBtn: $("lbNextBtn"),
    lbImage: $("lbImage"),
    lbNoteInput: $("lbNoteInput"),
    lbMoveFrameSelect: $("lbMoveFrameSelect"),
    lbMeta: $("lbMeta"),
  };

  // --- UTILS ---
  function uid(prefix = "id") { return `${prefix}_${Math.random().toString(36).slice(2, 10)}`; }
  function escapeHtml(s) {
    return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  // FIX #5: Never stack toasts — replace active toast smoothly!
  function toast(msg, type = "info", duration = 2600) {
    clearTimeout(state.toastTimer);
    el.toastContainer.innerHTML = "";
    const div = document.createElement("div");
    div.className = `toast ${type}`;
    div.textContent = msg;
    el.toastContainer.appendChild(div);
    state.toastTimer = setTimeout(() => {
      div.style.opacity = "0";
      div.style.transition = "opacity 0.22s";
      setTimeout(() => { if (div.parentNode) div.remove(); }, 230);
    }, duration);
  }

  function setOnline(isOnline) {
    state.online = isOnline;
    el.connDot.className = `conn-dot ${isOnline ? "online" : "offline"}`;
    el.offlineBanner.classList.toggle("hidden", isOnline);
  }

  async function api(url, opts = {}) {
    let res;
    try {
      res = await fetch(url, opts);
    } catch (err) {
      setOnline(false);
      throw new Error("Sunucuya bağlanılamadı");
    }
    if (!state.online) setOnline(true);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try { detail = (await res.json()).detail || detail; } catch (_) {}
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return res.json();
  }

  // --- HSV / HEX HELPERS & DIRECT IN-APP SPECTRUM COLOR PICKER (#5) ---
  function hsvToHex(h, s, v) {
    const c = v * s;
    const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
    const m = v - c;
    let r = 0, g = 0, b = 0;
    if (h < 60) [r, g, b] = [c, x, 0];
    else if (h < 120) [r, g, b] = [x, c, 0];
    else if (h < 180) [r, g, b] = [0, c, x];
    else if (h < 240) [r, g, b] = [0, x, c];
    else if (h < 300) [r, g, b] = [x, 0, c];
    else [r, g, b] = [c, 0, x];
    const to2 = (n) => Math.round((n + m) * 255).toString(16).padStart(2, "0");
    return `#${to2(r)}${to2(g)}${to2(b)}`;
  }

  function hexToHsv(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
    if (!m) return { h: 215, s: 0.76, v: 0.96 };
    const r = parseInt(m[1].slice(0, 2), 16) / 255;
    const g = parseInt(m[1].slice(2, 4), 16) / 255;
    const b = parseInt(m[1].slice(4, 6), 16) / 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
    let h = 0;
    if (d !== 0) {
      if (max === r) h = 60 * (((g - b) / d) % 6);
      else if (max === g) h = 60 * ((b - r) / d + 2);
      else h = 60 * ((r - g) / d + 4);
    }
    if (h < 0) h += 360;
    return { h, s: max === 0 ? 0 : d / max, v: max };
  }

  function renderColorPalette(container, activeColor, onSelect) {
    let pickerOpen = false;
    let hsv = hexToHsv(activeColor);

    const render = () => {
      container.innerHTML = "";
      const root = document.createElement("div");
      root.className = "color-palette-root";

      const grid = document.createElement("div");
      grid.className = "color-grid";

      const addSwatch = (hex, isCustom) => {
        const wrap = document.createElement("div");
        wrap.className = "swatch-wrap";
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `swatch-btn ${activeColor.toLowerCase() === hex.toLowerCase() ? "active" : ""}`;
        btn.style.background = hex;
        btn.onclick = (ev) => {
          ev.stopPropagation();
          activeColor = hex;
          hsv = hexToHsv(hex);
          pickerOpen = false;
          onSelect(hex);
          render();
        };
        wrap.appendChild(btn);
        if (isCustom) {
          const del = document.createElement("button");
          del.type = "button";
          del.className = "swatch-del";
          del.innerHTML = ICO.closeSm;
          del.onclick = (ev) => {
            ev.stopPropagation();
            const cur = loadCustomColors().filter((c) => c.toLowerCase() !== hex.toLowerCase());
            saveCustomColors(cur);
            render();
          };
          wrap.appendChild(del);
        }
        grid.appendChild(wrap);
      };

      SHARED_COLORS.forEach((c) => addSwatch(c, false));
      loadCustomColors().forEach((c) => addSwatch(c, true));

      const addBtn = document.createElement("button");
      addBtn.type = "button";
      addBtn.className = "color-add-btn";
      addBtn.innerHTML = ICO.plus;
      addBtn.onclick = (ev) => {
        ev.stopPropagation();
        pickerOpen = !pickerOpen;
        if (pickerOpen) hsv = hexToHsv(activeColor);
        render();
      };
      grid.appendChild(addBtn);
      root.appendChild(grid);

      // Direct 2D HSV Spectrum Picker (no extra click on native input!) (#5)
      if (pickerOpen) {
        const box = document.createElement("div");
        box.className = "hsv-picker";
        box.onclick = (ev) => ev.stopPropagation();
        box.onmousedown = (ev) => ev.stopPropagation();

        const sv = document.createElement("div");
        sv.className = "hsv-sv";
        const svDot = document.createElement("div");
        svDot.className = "hsv-sv-dot";
        sv.appendChild(svDot);

        const hueBar = document.createElement("div");
        hueBar.className = "hsv-hue";
        const hueThumb = document.createElement("div");
        hueThumb.className = "hsv-hue-thumb";
        hueBar.appendChild(hueThumb);

        const foot = document.createElement("div");
        foot.className = "hsv-footer";
        const preview = document.createElement("span");
        preview.className = "hsv-preview";
        const hexLbl = document.createElement("span");
        hexLbl.className = "color-picker-hex";
        const okBtn = document.createElement("button");
        okBtn.type = "button";
        okBtn.className = "btn-xs btn-blue";
        okBtn.textContent = "Onayla";
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "btn-xs btn-subtle";
        cancelBtn.innerHTML = ICO.closeSm;
        foot.append(preview, hexLbl, okBtn, cancelBtn);

        const syncUi = () => {
          const hex = hsvToHex(hsv.h, hsv.s, hsv.v);
          sv.style.backgroundColor = `hsl(${Math.round(hsv.h)}, 100%, 50%)`;
          svDot.style.left = `${(hsv.s * 100).toFixed(1)}%`;
          svDot.style.top = `${((1 - hsv.v) * 100).toFixed(1)}%`;
          hueThumb.style.left = `${((hsv.h / 360) * 100).toFixed(1)}%`;
          preview.style.background = hex;
          hexLbl.textContent = hex.toUpperCase();
        };
        syncUi();

        const bindDrag = (targetEl, onMove) => {
          targetEl.addEventListener("mousedown", (e) => {
            e.preventDefault();
            e.stopPropagation();
            const update = (ev) => {
              const r = targetEl.getBoundingClientRect();
              const rx = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
              const ry = Math.max(0, Math.min(1, (ev.clientY - r.top) / r.height));
              onMove(rx, ry);
              syncUi();
            };
            update(e);
            const mm = (ev) => update(ev);
            const mu = () => {
              window.removeEventListener("mousemove", mm);
              window.removeEventListener("mouseup", mu);
            };
            window.addEventListener("mousemove", mm);
            window.addEventListener("mouseup", mu);
          });
        };

        bindDrag(sv, (rx, ry) => { hsv.s = rx; hsv.v = 1 - ry; });
        bindDrag(hueBar, (rx) => { hsv.h = rx * 360; });

        okBtn.onclick = () => {
          const picked = hsvToHex(hsv.h, hsv.s, hsv.v).toLowerCase();
          const cur = loadCustomColors();
          if (!SHARED_COLORS.map((x) => x.toLowerCase()).includes(picked) && !cur.includes(picked)) {
            cur.push(picked);
            saveCustomColors(cur);
          }
          activeColor = picked;
          pickerOpen = false;
          onSelect(picked);
          render();
        };
        cancelBtn.onclick = () => {
          pickerOpen = false;
          render();
        };

        box.append(sv, hueBar, foot);
        root.appendChild(box);
      }

      container.appendChild(root);
    };
    render();
  }

  // --- IN-APP CONFIRM & PROMPT DIALOGS ---
  function showConfirm({ title = "Onay", message, okText = "Sil", danger = true, checkboxLabel = "", checkboxChecked = false }) {
    return new Promise((resolve) => {
      el.dialogTitle.textContent = title;
      el.dialogMessage.textContent = message;
      el.dialogInput.classList.add("hidden");
      el.dialogExtraBtn.classList.add("hidden");
      const hasCheck = !!checkboxLabel;
      if (el.dialogCheckWrap) {
        el.dialogCheckWrap.classList.toggle("hidden", !hasCheck);
        if (hasCheck) {
          el.dialogCheckbox.checked = !!checkboxChecked;
          el.dialogCheckboxLabel.textContent = checkboxLabel;
        }
      }
      el.dialogOkBtn.textContent = okText;
      el.dialogOkBtn.className = `pill-btn ${danger ? "pill-danger" : "pill-blue"}`;
      el.dialogModal.classList.remove("hidden");

      const done = (val) => {
        const checked = !!(hasCheck && el.dialogCheckbox && el.dialogCheckbox.checked);
        el.dialogModal.classList.add("hidden");
        if (el.dialogCheckWrap) el.dialogCheckWrap.classList.add("hidden");
        el.dialogOkBtn.onclick = null;
        el.dialogCloseX.onclick = null;
        resolve(hasCheck ? { ok: val, checked } : val);
      };
      el.dialogOkBtn.onclick = () => done(true);
      el.dialogCloseX.onclick = () => done(false);
    });
  }

  function showPrompt({ title, message = "", value = "", placeholder = "", okText = "Kaydet", extraDeleteText = null }) {
    return new Promise((resolve) => {
      el.dialogTitle.textContent = title;
      el.dialogMessage.textContent = message;
      el.dialogMessage.classList.toggle("hidden", !message);
      el.dialogInput.classList.remove("hidden");
      el.dialogInput.value = value;
      el.dialogInput.placeholder = placeholder;
      el.dialogOkBtn.textContent = okText;
      el.dialogOkBtn.className = "pill-btn pill-blue";
      if (extraDeleteText) {
        el.dialogExtraBtn.textContent = extraDeleteText;
        el.dialogExtraBtn.classList.remove("hidden");
      } else {
        el.dialogExtraBtn.classList.add("hidden");
      }
      el.dialogModal.classList.remove("hidden");
      setTimeout(() => { el.dialogInput.focus(); el.dialogInput.select(); }, 30);

      const done = (res) => {
        el.dialogModal.classList.add("hidden");
        el.dialogMessage.classList.remove("hidden");
        el.dialogOkBtn.onclick = null;
        el.dialogCloseX.onclick = null;
        el.dialogExtraBtn.onclick = null;
        el.dialogInput.onkeydown = null;
        resolve(res);
      };
      el.dialogOkBtn.onclick = () => done({ action: "ok", value: el.dialogInput.value });
      el.dialogCloseX.onclick = () => done({ action: "cancel" });
      el.dialogExtraBtn.onclick = () => done({ action: "delete" });
      el.dialogInput.onkeydown = (e) => {
        if (e.key === "Enter") { e.preventDefault(); done({ action: "ok", value: el.dialogInput.value }); }
        if (e.key === "Escape") { e.preventDefault(); done({ action: "cancel" }); }
      };
    });
  }

  function screenToWorld(clientX, clientY) {
    const rect = el.viewport.getBoundingClientRect();
    const vp = state.board.viewport;
    return { x: (clientX - rect.left - vp.x) / vp.zoom, y: (clientY - rect.top - vp.y) / vp.zoom };
  }

  let currentDrawerW = 270;
  function getDrawerWidth() {
    return currentDrawerW;
  }

  function setDrawerWidth(px) {
    const maxW = Math.min(720, Math.max(280, window.innerWidth - 160));
    const clamped = Math.max(230, Math.min(maxW, Math.round(px)));
    if (clamped === currentDrawerW) return;
    currentDrawerW = clamped;
    // Scope width directly to drawer + top-left bar (never mutate :root, which would restyle the entire canvas!)
    el.leftDrawerWrap.style.setProperty("--drawer-w", `${clamped}px`);
    if (el.floatTopLeft) el.floatTopLeft.style.width = `${Math.min(clamped, 360)}px`;
    syncVirtualAssetLayout(true);
  }
  // FIX #1: Always start at clean default width on page load (do not persist stretched width)

  function viewportCenterWorld() {
    const rect = el.viewport.getBoundingClientRect();
    const leftOffset = el.leftDrawerWrap.classList.contains("collapsed") ? 0 : getDrawerWidth() / 2;
    return screenToWorld(rect.left + rect.width / 2 + leftOffset, rect.top + rect.height / 2);
  }

  function maxZ() {
    let m = 0;
    for (const it of state.board.items) if ((it.z || 0) > m) m = it.z || 0;
    return m;
  }

  function minZ() {
    if (!state.board.items.length) return 1;
    let m = Infinity;
    for (const it of state.board.items) if ((it.z || 0) < m) m = it.z || 0;
    return m === Infinity ? 1 : m;
  }

  function itemInsideFrame(obj, f) {
    const cx = obj.x + obj.w / 2, cy = obj.y + obj.h / 2;
    return cx >= f.x && cx <= f.x + f.w && cy >= f.y && cy <= f.y + f.h;
  }

  function closeTopPopovers(exceptId = null) {
    for (const pop of [el.projectPopover, el.frameJumpPopover, el.boardMenuPopover]) {
      if (pop && pop.id !== exceptId) pop.classList.add("hidden");
    }
  }

  function setDrawerCollapsed(collapsed) {
    el.leftDrawerWrap.classList.toggle("collapsed", collapsed);
    el.btnReopenLeft.classList.toggle("hidden", !collapsed);
    syncBoardMedia();
  }

  // --- RESIZABLE LEFT DRAWER (#10!) ---
  let drawerResizeOp = null;
  el.drawerResizer.addEventListener("mousedown", (e) => {
    e.preventDefault();
    e.stopPropagation();
    drawerResizeOp = {
      startX: e.clientX,
      startW: getDrawerWidth(),
      anchorIdx: getTopVisibleAssetIndex(),
    };
    el.drawerResizer.classList.add("resizing");
    document.body.classList.add("drawer-resizing");
  });
  function endDrawerResize() {
    if (!drawerResizeOp) return;
    drawerResizeOp = null;
    el.drawerResizer.classList.remove("resizing");
    document.body.classList.remove("drawer-resizing");
    syncVirtualAssetLayout(false);
    scheduleVisibleAssetPages(0);
    syncBoardMedia();
    flushPendingBoardSync();
  }

  // --- THEME (First run follows OS theme; manual choice persists across OS theme changes) ---
  const themeMedia = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;
  function systemTheme() { return themeMedia && themeMedia.matches ? "light" : "dark"; }
  function applyTheme(theme, persist = false) {
    const t = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
    if (persist) localStorage.setItem("refboard_theme", t);
    el.themeToggleLabel.textContent = t === "dark" ? "Açık Tema" : "Koyu Tema";
    const meta = $("themeColorMeta");
    if (meta) meta.setAttribute("content", t === "dark" ? "#0a0b0f" : "#eeebe3");
  }
  const savedTheme = localStorage.getItem("refboard_theme");
  applyTheme(savedTheme === "light" || savedTheme === "dark" ? savedTheme : systemTheme(), false);
  if (themeMedia && themeMedia.addEventListener) {
    themeMedia.addEventListener("change", () => {
      if (!localStorage.getItem("refboard_theme")) applyTheme(systemTheme(), false);
    });
  }

  function openExternalUrl(url) {
    if (!url || !/^https?:\/\//i.test(url)) return;
    if (window.chrome && window.chrome.webview && typeof window.chrome.webview.postMessage === "function") {
      window.chrome.webview.postMessage("open_external:" + url);
      return;
    }
    window.open(url, "_blank", "noopener");
  }

  // --- SAVE / UNDO / REDO / HEALTH POLLING ---
  function scheduleSave(summary = "", immediate = false) {
    if (!state.online) {
      el.offlineBanner.classList.remove("hidden");
      toast("Sunucuya bağlı değil — değişiklik kaydedilemedi", "error", 2800);
    }
    state.isDirty = true;
    clearTimeout(state.saveTimer);
    if (immediate) saveBoardNow(summary);
    else state.saveTimer = setTimeout(() => saveBoardNow(summary), 420);
  }

  // Last board state known to be on the server — the common ancestor for merging
  // when an agent (CLI/API) changed the board while the user was editing.
  function markServerBoard(rev, sentJson = null) {
    state.boardRev = rev;
    if (typeof rev === "number" && rev >= pendingBoardSyncRev) pendingBoardSyncRev = 0;
    state.baseBoard = JSON.parse(sentJson || JSON.stringify(state.board));
  }

  // 3-way merge per entity id: user's changes win for entities the user touched,
  // everything else (agent additions/edits/deletions) is taken from the server.
  function mergeBoards(base, mine, theirs) {
    const out = { ...theirs, viewport: mine.viewport };
    for (const key of ["frames", "items", "notes", "arrows"]) {
      const baseMap = new Map((base[key] || []).map((o) => [o.id, JSON.stringify(o)]));
      const mineMap = new Map((mine[key] || []).map((o) => [o.id, o]));
      const res = [];
      const seen = new Set();
      for (const o of theirs[key] || []) {
        seen.add(o.id);
        if (mineMap.has(o.id)) {
          const mo = mineMap.get(o.id);
          res.push(baseMap.get(o.id) !== JSON.stringify(mo) ? mo : o);
        } else if (!baseMap.has(o.id) || baseMap.get(o.id) !== JSON.stringify(o)) {
          res.push(o); // added by them, or I deleted it but they changed it meanwhile
        }
      }
      for (const mo of mine[key] || []) {
        if (!seen.has(mo.id) && !baseMap.has(mo.id)) res.push(mo); // added by me
      }
      out[key] = res;
    }
    if (!!base.grayscale_all !== !!mine.grayscale_all) out.grayscale_all = mine.grayscale_all;
    return out;
  }

  async function saveBoardNow(summary = "") {
    if (!state.activeProjectId) return;
    if (state.saving) {
      // Don't drop this edit: retry once the in-flight save finishes.
      clearTimeout(state.saveTimer);
      state.saveTimer = setTimeout(() => saveBoardNow(summary), 250);
      return;
    }
    state.saving = true;
    state.fbTally = { approve: 0, reject: 0, none: 0 };
    const pid = state.activeProjectId;
    let sentJson = "";
    const put = (board) => {
      const params = new URLSearchParams({ actor: "user" });
      if (summary) params.set("summary", summary);
      if (state.boardRev != null) params.set("base_rev", String(state.boardRev));
      sentJson = JSON.stringify(board);
      return api(`/api/projects/${pid}/board?${params}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: sentJson,
      });
    };
    try {
      let res;
      try {
        res = await put(state.board);
      } catch (e) {
        if (e.status !== 409 || !state.baseBoard) throw e;
        // Board changed elsewhere (e.g. AI agent): merge instead of overwriting it.
        const fresh = await api(`/api/projects/${pid}/board`);
        state.board = mergeBoards(state.baseBoard, state.board, fresh.board);
        state.boardRev = fresh.rev;
        res = await put(state.board);
        // Mid-drag the dragged nodes carry a translate() for the move while it.x/y already hold it:
        // rendering now would draw them twice as far. Render when the drag / note edit ends.
        if (dragOp || state.editingNoteId) state.renderAfterBusy = true;
        else renderAll();
        toast("Ajan değişiklikleriyle birleştirildi", "info", 1800);
      }
      // Base = exactly what the server now has (edits made during the request stay "mine").
      markServerBoard(res.rev, sentJson);
      if (JSON.stringify(state.board) === sentJson) state.isDirty = false;
      state.saveRetries = 0;
    } catch (e) {
      // Keep the edit: retry a few times (server busy/restarting) before giving up loudly.
      state.saveRetries = (state.saveRetries || 0) + 1;
      if (state.saveRetries <= 5) {
        clearTimeout(state.saveTimer);
        state.saveTimer = setTimeout(() => { if (state.isDirty) saveBoardNow(summary); }, 1500 * state.saveRetries);
        if (state.saveRetries === 1) toast(`Kayıt hatası, tekrar denenecek: ${e.message}`, "error");
      } else {
        toast(`Kayıt yapılamadı: ${e.message}`, "error", 6000);
      }
    } finally {
      state.saving = false;
    }
    // An agent's board event that arrived while we were saving was parked: apply it now.
    flushPendingBoardSync();
  }

  // Closing the window: send any pending edit right away (keepalive survives page teardown).
  function flushOnClose() {
    if (!state.isDirty || !state.activeProjectId) return;
    clearTimeout(state.saveTimer);
    const params = new URLSearchParams({ actor: "user" });
    if (state.boardRev != null) params.set("base_rev", String(state.boardRev));
    try {
      fetch(`/api/projects/${state.activeProjectId}/board?${params}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state.board), keepalive: true,
      }).catch(() => {});
    } catch (_) { /* body over the keepalive limit: nothing more we can do here */ }
  }
  const ACTOR_NAMES = { user: "Sen", system: "Başlangıç", claude: "Claude", gemini: "Gemini", antigravity: "Gemini", codex: "Codex", kiro: "Kiro", cursor: "Cursor", windsurf: "Windsurf", agent: "Ajan" };
  function actorName(a) { return ACTOR_NAMES[a] || a || "?"; }

  let agentBannerTimer = null;
  function showAgentBanner(a) {
    const b = $("agentBanner");
    if (!b) return;
    clearTimeout(agentBannerTimer);
    if (!a) { b.classList.add("hidden"); return; }
    const who = a.name || "Ajan";
    $("agentBannerText").textContent = `${who} ${a.doing}…`;
    b.classList.remove("hidden");
    if (!a.inflight) {
      agentBannerTimer = setTimeout(() => { b.classList.add("hidden"); }, 4200);
    }
  }

  let eventSource = null;
  function closeEventStream() {
    if (eventSource) {
      try { eventSource.close(); } catch (_) {}
      eventSource = null;
    }
  }

  // Desktop window closing: finish saving, then tell the launcher it may stop the server.
  window.__refboardBeforeClose = async () => {
    closeEventStream();
    try {
      const wait = (ms) => new Promise((r) => setTimeout(r, ms));
      for (let i = 0; i < 60 && state.saving; i++) await wait(50);
      if (state.isDirty) { clearTimeout(state.saveTimer); await saveBoardNow(); }
      if (typeof flushProjectSave === "function") await flushProjectSave();
    } catch (_) { /* close anyway */ }
    window.chrome?.webview?.postMessage("close_ready");
  };
  window.addEventListener("pagehide", () => { closeEventStream(); flushOnClose(); });
  window.addEventListener("beforeunload", flushOnClose);

  async function undo() {
    if (!state.activeProjectId) return;
    if (state.isDirty) await saveBoardNow();
    try {
      const res = await api(`/api/projects/${state.activeProjectId}/undo`, { method: "POST" });
      state.board = res.board;
      markServerBoard(res.rev);
      clearSelection();
      renderAll();
      toast(`Geri alındı: ${(res.from_entry || res.entry).summary}`, "info", 1600);
    } catch (e) {
      toast(e.message, "info", 1400);
    }
  }

  async function redo() {
    if (!state.activeProjectId) return;
    if (state.isDirty) await saveBoardNow();
    try {
      const res = await api(`/api/projects/${state.activeProjectId}/redo`, { method: "POST" });
      state.board = res.board;
      markServerBoard(res.rev);
      clearSelection();
      renderAll();
      toast(`Yinelendi: ${res.entry.summary}`, "info", 1600);
    } catch (e) {
      toast(e.message, "info", 1400);
    }
  }

  // Real-time Server-Sent Events (SSE) live sync: zero idle polling, instant AI/external updates.
  let sseConnected = false;
  let sseHasOpenedOnce = false;
  let boardPoll = false;
  let pendingBoardSyncRev = 0;
  let sseAssetsTimer = null;
  let sseOfflineTimer = null;

  function isUiBusyForSync(project) {
    return state.activeProjectId !== project || state.saving || state.editingNoteId
      || dragOp || canvasMoving || drawerResizeOp || libThumbDrag;
  }

  async function syncProjectsFromServer() {
    const pRes = await api("/api/projects");
    state.projects = pRes.projects || [];
    state.projectsRev = pRes.projects_rev ?? state.projectsRev;
    renderProjectList();
    renderAssetFilterChips();
    if (state.projects.length && !state.projects.some((p) => p.id === state.activeProjectId)) {
      state.activeProjectId = state.projects[0].id;
      renderProjectList();
      await loadBoard(state.activeProjectId);
      return true;
    }
    return false;
  }

  async function syncActiveBoardFromServer(expectedRev = null) {
    const project = state.activeProjectId;
    if (!project) return;
    if (expectedRev != null && state.boardRev != null && expectedRev <= state.boardRev) return;
    if (isUiBusyForSync(project)) {
      if (typeof expectedRev === "number") pendingBoardSyncRev = Math.max(pendingBoardSyncRev, expectedRev);
      else pendingBoardSyncRev = Math.max(pendingBoardSyncRev, (state.boardRev || 0) + 1);
      return;
    }
    pendingBoardSyncRev = 0;
    if (state.isDirty) {
      await saveBoardNow();
    } else if (await loadBoard(project, true, { skipIf: () => state.isDirty || isUiBusyForSync(project), keepSelection: true })) {
      toast("Pano güncellendi", "success", 1800);
    } else if (state.activeProjectId === project) {
      // The user started a drag/edit while we fetched: the load was skipped, so park the revision
      // again (the end of that drag/edit flushes it) instead of losing the agent's change.
      const want = typeof expectedRev === "number" ? expectedRev : (state.boardRev || 0) + 1;
      if (state.boardRev == null || want > state.boardRev) pendingBoardSyncRev = Math.max(pendingBoardSyncRev, want);
    }
  }

  function flushPendingBoardSync() {
    if (state.renderAfterBusy && !dragOp && !state.editingNoteId) {
      state.renderAfterBusy = false;
      renderAll();
    }
    if (state.pollAfterBusy && !isUiBusyForSync(state.activeProjectId)) {
      state.pollAfterBusy = false;
      pollRevOnce();
    }
    if (!pendingBoardSyncRev) return;
    if (state.boardRev != null && pendingBoardSyncRev <= state.boardRev) {
      pendingBoardSyncRev = 0;
      return;
    }
    const targetRev = pendingBoardSyncRev;
    pendingBoardSyncRev = 0;
    syncActiveBoardFromServer(targetRev).catch(() => {});
  }

  async function pollRevOnce() {
    if (!state.activeProjectId || boardPoll || canvasMoving || dragOp || drawerResizeOp || libThumbDrag) return;
    boardPoll = true;
    const project = state.activeProjectId;
    try {
      const res = await api(`/api/projects/${project}/board/rev`);
      if (state.activeProjectId !== project || canvasMoving || dragOp || drawerResizeOp || libThumbDrag) return;
      showAgentBanner(res.agent);
      if (res.assets_rev != null && state.assetsRev != null && res.assets_rev !== state.assetsRev) {
        await loadAssets();
      }
      if (res.projects_rev != null && state.projectsRev != null && res.projects_rev !== state.projectsRev) {
        if (await syncProjectsFromServer()) return;
      }
      if (res.rev != null && state.boardRev != null && res.rev !== state.boardRev) {
        await syncActiveBoardFromServer(res.rev);
      }
    } catch (_) {
      // api() already flips setOnline(false) & shows offlineBanner!
    } finally {
      boardPoll = false;
    }
  }

  function connectEvents() {
    if (typeof EventSource === "undefined" || eventSource) return;
    try {
      const es = new EventSource("/api/events");
      eventSource = es;
      es.onopen = () => {
        clearTimeout(sseOfflineTimer);
        const isReconnect = sseHasOpenedOnce || !state.online;
        sseHasOpenedOnce = true;
        sseConnected = true;
        if (!state.online) setOnline(true);
        if (isReconnect) {
          // Changes made while we were disconnected: check now, or when the user's drag ends.
          if (canvasMoving || dragOp || drawerResizeOp || libThumbDrag) state.pollAfterBusy = true;
          else pollRevOnce();
        }
      };
      es.onmessage = (ev) => {
        if (!ev.data) return;
        let msg;
        try { msg = JSON.parse(ev.data); } catch (_) { return; }
        if (msg.type === "hello") {
          if (msg.assets_rev != null && state.assetsRev != null && msg.assets_rev !== state.assetsRev) {
            loadAssets().catch(() => {});
          }
          if (msg.projects_rev != null && state.projectsRev != null && msg.projects_rev !== state.projectsRev) {
            syncProjectsFromServer().catch(() => {});
          }
        } else if (msg.type === "board") {
          if (msg.project_id === state.activeProjectId && msg.rev != null && msg.rev !== state.boardRev) {
            syncActiveBoardFromServer(msg.rev).catch(() => {});
          }
        } else if (msg.type === "assets") {
          if (msg.assets_rev != null && state.assetsRev != null && msg.assets_rev !== state.assetsRev) {
            clearTimeout(sseAssetsTimer);
            sseAssetsTimer = setTimeout(() => { loadAssets().catch(() => {}); }, 120);
          }
        } else if (msg.type === "projects") {
          if (msg.projects_rev != null && state.projectsRev != null && msg.projects_rev !== state.projectsRev) {
            syncProjectsFromServer().catch(() => {});
          }
        } else if (msg.type === "show") {
          showProject(msg.project_id).catch(() => {});
        } else if (msg.type === "agent") {
          if (!msg.project_id || msg.project_id === state.activeProjectId) {
            showAgentBanner(msg.agent);
          }
        }
      };
      es.onerror = () => {
        sseConnected = false;
        if (es.readyState === EventSource.CLOSED && eventSource === es) {
          // The browser gave up (e.g. an error page while the server restarts for an update):
          // it won't retry by itself, so open a new stream; the 15 s poll covers the gap.
          eventSource = null;
          setTimeout(() => { if (!eventSource && !document.hidden) connectEvents(); }, 3000);
        }
        clearTimeout(sseOfflineTimer);
        sseOfflineTimer = setTimeout(() => {
          if (!sseConnected && !document.hidden) pollRevOnce();
        }, 1800);
      };
    } catch (_) {
      sseConnected = false;
    }
  }

  // Gentle fallback ONLY while SSE is disconnected (zero network traffic while SSE is open!)
  setInterval(() => {
    if (!sseConnected && !document.hidden) pollRevOnce();
  }, 15000);

  // --- DATA LOADING ---
  async function loadHealth() {
    try {
      const h = await api("/api/health");
      state.defaultExportDir = h.default_export_dir || "";
      if (h.moved_from) {
        const saved = localStorage.getItem("refboard_export_dir") || "";
        const from = h.moved_from.replace(/[\\/]+$/, "");
        if (saved.toLowerCase().startsWith(from.toLowerCase() + "\\")) {
          localStorage.setItem("refboard_export_dir", h.home + saved.slice(from.length));
        }
      }
    } catch (_) {}
  }

  // --- LIBRARY (virtualized sparse pages: constant total height = zero scrollbar jump, ~30 DOM cards max!) ---
  const ASSET_PAGE = 200;
  const LIB_PAD_TOP = 10, LIB_PAD_BOTTOM = 10, LIB_PAD_LEFT = 10, LIB_PAD_RIGHT = 16;
  const LIB_GAP = 8, LIB_MIN_COL_W = 110, LIB_ROW_H = 112, LIB_STRIDE = LIB_ROW_H + LIB_GAP;
  const LIB_MIN_THUMB_H = 64;
  let assetLoadSeq = 0;
  let assetListReady = false;
  let assetQueryKey = "";
  const assetSlots = new Map();
  const fetchedAssetPages = new Set();
  const pendingAssetPages = new Set();
  const renderedAssetCards = new Map();
  let assetSpacerEl = null;
  let libCols = 2, libCardW = 110, libTotalRows = 0;
  let libScrollFrame = 0;
  let libPageFetchTimer = null;
  let libThumbDrag = null;
  let libLayoutDirty = true;

  function assetQuery(offset, limit) {
    const p = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    const m = state.assetFilterMode;
    if (m === "unused") { if (state.activeProjectId) p.set("unused_in", state.activeProjectId); }
    else if (m.startsWith("cat:")) p.set("category", m.slice(4));
    else if (m.startsWith("col:")) p.set("collection", m.slice(4));
    else if (m.startsWith("proj:")) p.set("project", m.slice(5));
    const q = state.assetSearch.trim();
    if (q) p.set("q", q);
    return p.toString();
  }

  function getTopVisibleAssetIndex() {
    if (!state.assetsMatched || !el.assetGrid) return 0;
    const row = Math.max(0, Math.floor((el.assetGrid.scrollTop - LIB_PAD_TOP) / LIB_STRIDE));
    return Math.min(state.assetsMatched - 1, row * Math.max(1, libCols));
  }

  function getLoadedAssetsOrdered() {
    const out = [];
    const keys = Array.from(assetSlots.keys()).sort((a, b) => a - b);
    for (const k of keys) {
      const a = assetSlots.get(k);
      if (a) out.push(a);
    }
    return out;
  }

  function renderAssetFilterChips() {
    if (!el.assetFilterRow) return;
    const f = state.assetFacets || {};
    const cats = new Set(f.categories || []);
    const chips = [
      { id: "all", label: "Tümü", title: "Tüm görseller" },
      { id: "unused", label: "Boşta", title: "Panoda olmayan görseller" },
    ];
    if (cats.has("pinterest")) chips.push({ id: "cat:pinterest", label: "Pinterest", title: "Pinterest'ten içe aktarılanlar" });
    if (cats.has("local")) chips.push({ id: "cat:local", label: "Yerel", title: "Bilgisayardan eklenenler" });
    if (cats.has("web")) chips.push({ id: "cat:web", label: "Web", title: "Web bağlantısından eklenenler" });

    // Collections (dragged folders + Pinterest board names)
    for (const col of f.collections || []) {
      chips.push({ id: `col:${col}`, label: col, title: `Klasör / Pano: ${col}` });
    }

    // Projects as library categories (browse & drag assets used in any project)
    for (const p of state.projects || []) {
      const cnt = (p.asset_ids || []).length;
      if (cnt > 0) {
        chips.push({ id: `proj:${p.id}`, label: p.name, cls: "proj-chip", title: `Proje: ${p.name} (${cnt} görsel)` });
      }
    }

    if (!chips.some((c) => c.id === state.assetFilterMode)) {
      state.assetFilterMode = "all";
    }
    el.assetFilterRow.innerHTML = "";
    for (const c of chips) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "seg-chip" + (c.cls ? ` ${c.cls}` : "") + (state.assetFilterMode === c.id ? " active" : "");
      btn.dataset.filter = c.id;
      btn.textContent = c.label;
      if (c.title) btn.title = c.title;
      btn.onclick = () => {
        state.assetFilterMode = c.id;
        el.assetFilterRow.querySelectorAll(".seg-chip").forEach((x) => x.classList.toggle("active", x.dataset.filter === c.id));
        restartAssetList();
      };
      el.assetFilterRow.appendChild(btn);
    }
  }
  if (el.assetFilterRow) {
    el.assetFilterRow.addEventListener("wheel", (e) => {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && el.assetFilterRow.scrollWidth > el.assetFilterRow.clientWidth) {
        e.preventDefault();
        el.assetFilterRow.scrollLeft += e.deltaY;
      }
    }, { passive: false });
  }

  function takeAssets(list) {
    for (const a of list || []) {
      const prev = state.assetsById[a.id];
      if (prev?.poster && !a.poster && a.kind === "video") {
        a.poster = true;
        a.thumb_url = prev.thumb_url;
      }
      // Covers made by older versions may still have a cached placeholder at this URL.
      if (a.kind === "video" && a.poster && a.thumb_url && !a.thumb_url.includes("?")) a.thumb_url += "?poster=1";
      state.assetsById[a.id] = a;
      if (a.kind === "video" && !a.poster && !posterAttempts.has(a.id)) posterQueue.add(a.id);
    }
    scheduleVideoPosters();
  }

  // Reload library metadata + page 0 (after an import, delete, external change…), keeping scroll position.
  async function loadAssets() {
    clearTimeout(restartTimer);
    clearTimeout(libPageFetchTimer);
    const seq = ++assetLoadSeq;
    const query = assetQuery(0, ASSET_PAGE);
    assetListReady = false;
    try {
      const res = await api(`/api/assets?${query}`);
      if (seq !== assetLoadSeq) return;
      applyAssetPage(res, true);
    } finally {
      if (seq === assetLoadSeq) assetListReady = true;
    }
  }

  function clearLibraryCache() {
    assetSlots.clear();
    fetchedAssetPages.clear();
    pendingAssetPages.clear();
    clearTimeout(libPageFetchTimer);
    for (const card of renderedAssetCards.values()) cleanupAssetCard(card);
    renderedAssetCards.clear();
  }

  function applyAssetPage(res, keepScroll) {
    const st = keepScroll ? el.assetGrid.scrollTop : 0;
    if (res.assets_rev != null) state.assetsRev = res.assets_rev;
    state.assetsTotal = res.total ?? 0;
    state.assetsMatched = res.matched ?? (res.assets || []).length;
    state.assetFacets = res.facets || state.assetFacets;
    clearLibraryCache();
    const list = res.assets || [];
    state.assets = list;
    for (let i = 0; i < list.length; i++) assetSlots.set(i, list[i]);
    if (list.length > 0 || state.assetsMatched === 0) fetchedAssetPages.add(0);
    assetQueryKey = assetQuery(0, ASSET_PAGE);
    assetListReady = true;
    takeAssets(list);
    renderAssetFilterChips();
    resetVirtualAssetGrid(st);
    renderBoardStats();
  }

  // Filter / search changed: start again from the first page.
  let restartTimer = null;
  function restartAssetList(delay = 0) {
    clearTimeout(restartTimer);
    clearTimeout(libPageFetchTimer);
    state.lastSelectedAssetIdx = null;
    const seq = ++assetLoadSeq;
    assetListReady = false;
    restartTimer = setTimeout(async () => {
      state.assets = [];
      clearLibraryCache();
      el.assetGrid.scrollTop = 0;
      try {
        const res = await api(`/api/assets?${assetQuery(0, ASSET_PAGE)}`);
        if (seq === assetLoadSeq) applyAssetPage(res, false);
      } catch (_) { /* offline banner shows */ }
    }, delay);
  }

  async function fetchAssetPage(pageIdx, seq) {
    if (!assetListReady || seq !== assetLoadSeq || pageIdx < 0) return;
    const offset = pageIdx * ASSET_PAGE;
    if (offset >= state.assetsMatched) return;
    if (fetchedAssetPages.has(pageIdx) || pendingAssetPages.has(pageIdx)) return;
    if (assetQueryKey !== assetQuery(0, ASSET_PAGE)) { restartAssetList(); return; }
    pendingAssetPages.add(pageIdx);
    try {
      const res = await api(`/api/assets?${assetQuery(offset, ASSET_PAGE)}`);
      if (seq !== assetLoadSeq) return;
      if (res.assets_rev !== state.assetsRev) { await loadAssets(); return; }
      const fresh = res.assets || [];
      state.assetsMatched = res.matched ?? state.assetsMatched;
      for (let i = 0; i < fresh.length; i++) assetSlots.set(offset + i, fresh[i]);
      fetchedAssetPages.add(pageIdx);
      takeAssets(fresh);
      state.assets = getLoadedAssetsOrdered();
      renderVirtualAssets(true);
    } catch (_) { /* retried on next scroll */ }
    finally { pendingAssetPages.delete(pageIdx); }
  }

  function scheduleVisibleAssetPages(delayMs = 0) {
    clearTimeout(libPageFetchTimer);
    if (!assetListReady || state.assetsMatched <= 0) return;
    const run = () => {
      const seq = assetLoadSeq;
      const { startIdx, endIdx } = getVisibleAssetRange();
      if (endIdx < startIdx) return;
      const p0 = Math.floor(startIdx / ASSET_PAGE);
      const p1 = Math.floor(endIdx / ASSET_PAGE);
      for (let p = p0; p <= p1; p++) fetchAssetPage(p, seq);
    };
    if (delayMs <= 0) run();
    else libPageFetchTimer = setTimeout(run, delayMs);
  }

  el.assetGrid.addEventListener("scroll", () => {
    if (!libScrollFrame) {
      libScrollFrame = requestAnimationFrame(() => {
        libScrollFrame = 0;
        renderVirtualAssets(false);
      });
    }
  }, { passive: true });

  // The board only needs the library entries of its own images (never the whole library).
  async function ensureAssets(ids) {
    const missing = [...new Set(ids)].filter((id) => id && !state.assetsById[id]);
    for (let k = 0; k < missing.length; k += 150) {
      const res = await api(`/api/assets?ids=${missing.slice(k, k + 150).join(",")}`);
      takeAssets(res.assets);
    }
  }

  // Videos get a placeholder thumbnail on import (no video decoder on the server). The app grabs a real
  // frame once and sends it back, so contact sheets / exports / agents see the clip, not a placeholder.
  const posterQueue = new Set();
  const posterAttempts = new Map();
  let posterBusy = false;
  let posterTimer = null;
  function captureVideoFrame(url) {
    return new Promise((resolve) => {
      const v = document.createElement("video");
      v.muted = true; v.preload = "metadata"; v.playsInline = true;
      let done = false;
      let capturing = false;
      const finish = (blob) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        v.removeAttribute("src"); v.load();
        resolve(blob);
      };
      const timer = setTimeout(() => finish(null), 15000);
      v.addEventListener("error", () => finish(null));
      const draw = () => {
        if (done || capturing || v.seeking || v.readyState < 2 || !v.videoWidth || !v.videoHeight) return;
        capturing = true;
        const k = Math.min(1, 520 / Math.max(v.videoWidth || 1, v.videoHeight || 1));
        const c = document.createElement("canvas");
        c.width = Math.max(1, Math.round((v.videoWidth || 1) * k));
        c.height = Math.max(1, Math.round((v.videoHeight || 1) * k));
        try {
          c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
          c.toBlob((b) => finish(b), "image/webp", 0.84);
        } catch (_) { finish(null); }
      };
      v.addEventListener("loadeddata", draw);
      v.addEventListener("seeked", draw);
      v.src = url;
    });
  }
  function scheduleVideoPosters() {
    if (posterBusy || posterTimer || !posterQueue.size || document.hidden || canvasMoving || lightboxOpen()) return;
    posterTimer = setTimeout(async () => {
      posterTimer = null;
      if (document.hidden || canvasMoving || lightboxOpen()) return;
      await makeVideoPoster();
    }, 180);
  }
  async function makeVideoPoster() {
    const id = posterQueue.values().next().value;
    posterQueue.delete(id);
    const a = state.assetsById[id];
    if (!a || a.poster) { scheduleVideoPosters(); return; }
    const attempt = (posterAttempts.get(id) || 0) + 1;
    posterAttempts.set(id, attempt);
    posterBusy = true;
    try {
      const blob = await captureVideoFrame(a.url);
      if (!blob) throw new Error("Video kapağı okunamadı");
      const fd = new FormData();
      fd.append("file", blob, "poster.webp");
      const res = await api(`/api/assets/${id}/poster`, { method: "POST", body: fd });
      if (res.asset) {
        const updated = res.asset;
        state.assetsById[id] = updated;
        const i = state.assets.findIndex((asset) => asset.id === id);
        if (i >= 0) state.assets[i] = updated;
        for (const [slotIdx, slotAsset] of assetSlots) {
          if (slotAsset && slotAsset.id === id) { assetSlots.set(slotIdx, updated); break; }
        }
        const card = el.assetGrid.querySelector(`[data-asset-id="${CSS.escape(id)}"] img`);
        if (card) card.src = updated.thumb_url;
        for (const video of el.itemsLayer.querySelectorAll("video")) {
          if (video.dataset.videoUrl === updated.url) video.poster = updated.thumb_url;
        }
        if (res.assets_rev === state.assetsRev + 1) state.assetsRev = res.assets_rev;
      }
    } catch (_) {
      if (attempt < 3) setTimeout(() => { posterQueue.add(id); scheduleVideoPosters(); }, attempt * 1500);
    } finally {
      posterBusy = false;
      scheduleVideoPosters();
    }
  }

  async function loadProjects(selectId = null) {
    const res = await api("/api/projects");
    if (res.projects_rev != null) state.projectsRev = res.projects_rev;
    state.projects = res.projects || [];
    const exists = (id) => id && state.projects.some((p) => p.id === id);
    // Reopen the project the user had open last (stored on the server, survives restarts).
    const target = [selectId, state.activeProjectId, res.last_project_id].find(exists)
      || (state.projects[0] && state.projects[0].id);
    if (target) {
      state.activeProjectId = target;
      renderProjectList();
      renderAssetFilterChips();
      await loadBoard(target);
    }
  }

  // Switches the open window to a board another program asked for; unsaved edits are saved first.
  async function showProject(projectId) {
    if (!projectId || projectId === state.activeProjectId) return;
    if (!state.projects.some((p) => p.id === projectId)) await syncProjectsFromServer();
    if (!state.projects.some((p) => p.id === projectId)) return;
    if (state.isDirty) await saveBoardNow();
    state.activeProjectId = projectId;
    renderProjectList();
    await loadBoard(projectId);
    requestAnimationFrame(() => fitAll());
  }

  function renderProjectList() {
    const active = state.projects.find((p) => p.id === state.activeProjectId);
    el.activeProjectName.textContent = active ? active.name : "Proje Seç";

    el.projectList.innerHTML = "";
    for (const p of state.projects) {
      const btn = document.createElement("div");
      btn.setAttribute("role", "button");
      btn.tabIndex = 0;
      btn.className = `popover-item project-row ${p.id === state.activeProjectId ? "active" : ""}`;
      btn.title = p.description || "";
      btn.innerHTML = `
        <span class="row-name">${escapeHtml(p.name)}</span>
        <button class="row-edit" type="button" title="Proje ayarları" aria-label="Proje ayarları">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>
        </button>
      `;
      btn.querySelector(".row-edit").onclick = (e) => { e.stopPropagation(); openProjectModal("edit", p.id); };
      btn.onkeydown = (e) => { if (e.key === "Enter" && e.target === btn) btn.click(); };
      btn.onclick = async () => {
        closeTopPopovers();
        if (p.id === state.activeProjectId) return;
        if (state.isDirty) await saveBoardNow();
        state.activeProjectId = p.id;
        renderProjectList();
        await loadBoard(p.id);
        requestAnimationFrame(() => fitAll());
      };
      el.projectList.appendChild(btn);
    }
  }

  async function loadBoard(projectId, preserveViewport = false, opts = {}) {
    const res = await api(`/api/projects/${projectId}/board`);
    // The user started dragging/editing while we were fetching: keep their state.
    if (opts.skipIf && opts.skipIf()) return false;
    // An agent may have placed images imported after our last library load.
    try { await ensureAssets((res.board.items || []).map((it) => it.asset_id)); } catch (_) { /* rendered once the library loads */ }
    if (opts.skipIf && opts.skipIf()) return false;
    const oldVp = preserveViewport ? { ...state.board.viewport } : null;
    if (state.lastOpenedSent !== projectId) {
      state.lastOpenedSent = projectId;
      api("/api/ui-state", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ last_project_id: projectId }),
      }).catch(() => {});
    }
    state.activeProjectId = projectId;
    state.board = res.board;
    if (!state.board.viewport) state.board.viewport = { x: 100, y: 80, zoom: 0.35 };
    if (!state.board.frames) state.board.frames = [];
    if (!state.board.items) state.board.items = [];
    if (!state.board.notes) state.board.notes = [];
    if (!state.board.arrows) state.board.arrows = [];
    if (oldVp) state.board.viewport = oldVp;
    markServerBoard(res.rev);
    const keep = opts.keepSelection ? {
      items: [...state.selectedItemIds], notes: [...state.selectedNoteIds], frames: [...state.selectedFrameIds],
    } : null;
    clearSelection();
    if (keep) {
      const has = (k, id) => (state.board[k] || []).some((o) => o.id === id);
      keep.items.filter((id) => has("items", id)).forEach((id) => state.selectedItemIds.add(id));
      keep.notes.filter((id) => has("notes", id)).forEach((id) => state.selectedNoteIds.add(id));
      keep.frames.filter((id) => has("frames", id)).forEach((id) => state.selectedFrameIds.add(id));
    }
    renderAll();
    return true;
  }

  // --- RENDERING (Universal 3-Tier Image LOD Pyramid — Miro/Figma standard) ---
  // Tier 0: 520px WebP thumbnail (/thumbs/...) for tiny far-out overviews (< 84px screen size)
  // Tier 1: 1440px cached Lanczos LOD (/api/assets/<id>/lod) for large >1800px images at mid-zoom (84–720px)
  // Tier 2: Full original (/assets/...) at >= 84px for <=1800px images, or >= 720px for >1800px images.
  // Upgrades monotonically (0 -> 1 -> 2, never downgrades = zero flicker) nearest viewport center first.
  const LOD_MED_START_PX = 84;
  const LOD_ORIG_HUGE_PX = 720;
  const LOD_HUGE_DIM = 1800;
  function assetMedLodUrl(asset) {
    return `/api/assets/${encodeURIComponent(asset.id)}/lod`;
  }
  function pickItemLod(it, asset) {
    // GIF / animated WebP / video: the thumbnail is one still frame, so the canvas always plays the original.
    if (asset.animated || asset.kind === "video") return { tier: 2, url: asset.url };
    if (!asset.thumb_url) return { tier: 2, url: asset.url };
    const screenPx = Math.max(it.w, it.h) * state.board.viewport.zoom * (window.devicePixelRatio || 1);
    if (screenPx < LOD_MED_START_PX) return { tier: 0, url: asset.thumb_url };
    const maxDim = Math.max(asset.width || 0, asset.height || 0);
    if (maxDim > LOD_HUGE_DIM && screenPx < LOD_ORIG_HUGE_PX) {
      return { tier: 1, url: assetMedLodUrl(asset) };
    }
    return { tier: 2, url: asset.url };
  }
  function pickItemSrc(it, asset) {
    return pickItemLod(it, asset).url;
  }

  // Swap an <img> to a higher LOD tier only once downloaded AND decoded, so it never blanks out.
  function upgradeImg(img, url, tier = 2) {
    if (img.getAttribute("src") === url || img.dataset.pendingSrc === url) return;
    img.dataset.pendingSrc = url;
    const pre = new Image();
    pre.src = url;
    return pre.decode().then(() => {
      if (img.dataset.pendingSrc === url) {
        img.src = url;
        img.dataset.lodTier = String(tier);
      }
    }, () => { /* higher tier failed to load: keep current image */ }).finally(() => {
      if (img.dataset.pendingSrc === url) delete img.dataset.pendingSrc;
    });
  }

  // After zooming in, swap visible images monotonically to their target LOD tier nearest viewport center first.
  let srcUpgradeTimer = null;
  let srcUpgradeGeneration = 0;
  function scheduleSrcUpgrade() {
    const generation = ++srcUpgradeGeneration;
    clearTimeout(srcUpgradeTimer);
    srcUpgradeTimer = setTimeout(async () => {
      if (canvasMoving || lightboxOpen()) return;
      const vp = state.board.viewport;
      const width = el.viewport.clientWidth, height = el.viewport.clientHeight;
      const cx = width * 0.5, cy = height * 0.5;
      const byId = new Map(state.board.items.map((item) => [item.id, item]));
      const visibleImages = [];
      for (const dom of el.itemsLayer.querySelectorAll(".canvas-item")) {
        const it = byId.get(dom.dataset.itemId);
        const asset = it && state.assetsById[it.asset_id];
        const img = dom.querySelector("img");
        if (!asset || asset.animated || !img) continue;
        const curTier = Number(img.dataset.lodTier || (img.getAttribute("src") === asset.url ? 2 : 0));
        if (curTier >= 2) continue;
        const sx0 = vp.x + it.x * vp.zoom, sy0 = vp.y + it.y * vp.zoom;
        const sx1 = vp.x + (it.x + it.w) * vp.zoom, sy1 = vp.y + (it.y + it.h) * vp.zoom;
        const visible = sx1 > 0 && sx0 < width && sy1 > 0 && sy0 < height;
        if (!visible) continue;
        const target = pickItemLod(it, asset);
        if (target.tier > curTier && img.getAttribute("src") !== target.url) {
          const dist2 = ((sx0 + sx1) * 0.5 - cx) ** 2 + ((sy0 + sy1) * 0.5 - cy) ** 2;
          visibleImages.push({ img, url: target.url, tier: target.tier, dist2 });
        }
      }
      visibleImages.sort((a, b) => a.dist2 - b.dist2);
      for (let i = 0; i < visibleImages.length; i += 4) {
        if (generation !== srcUpgradeGeneration || canvasMoving || lightboxOpen()) return;
        await Promise.all(visibleImages.slice(i, i + 4).map(({ img, url, tier }) => img.isConnected && upgradeImg(img, url, tier)));
      }
    }, 35);
  }

  let canvasMoving = false, canvasIdleTimer = null, viewportFrame = 0;
  let appliedZoom = null;
  let lastFrameBw = "", lastFrameBr = "", lastFbRing = "", lastSelRing = "", lastHoverRing = "", lastHandleScale = "", lastGridSize = "";
  let lastTitleSz = "", lastHeadGap = "", lastHeadingSz = "", lastArrowSw = "", lastArrowDash = "", lastMicroOp = "";
  function noteCanvasMotion() {
    if (!canvasMoving) {
      canvasMoving = true;
    }
    if (dragOp?.type === "pan") clearTimeout(canvasIdleTimer);
    else scheduleCanvasIdle();
  }
  function scheduleCanvasIdle() {
    clearTimeout(canvasIdleTimer);
    if (canvasMoving) canvasIdleTimer = setTimeout(endCanvasMotion, 240);
  }
  function endCanvasMotion() {
    if (dragOp?.type === "pan") return;
    canvasMoving = false;
    applyViewportTransform();
    syncBoardMedia();
    scheduleVideoPosters();
    flushPendingBoardSync();
  }
  function queueViewportTransform() {
    if (!viewportFrame) viewportFrame = requestAnimationFrame(() => {
      viewportFrame = 0;
      applyViewportTransform();
    });
  }
  function applyViewportTransform() {
    const vp = state.board.viewport;
    // Outer world translates in exact screen px (zero relayout on pure pan!); inner container uses CSS zoom
    // so Chromium/Skia downscales images with high-quality Lanczos/bicubic resampling instead of bilinear scale().
    el.world.style.transform = `translate(${Math.round(vp.x)}px, ${Math.round(vp.y)}px)`;
    const zoomText = `${Math.round(vp.zoom * 100)}%`;
    if (el.zoomLabel.textContent !== zoomText) el.zoomLabel.textContent = zoomText;
    const gridSize = Math.max(12, 28 * vp.zoom);
    el.grid.style.transform = `translate3d(${vp.x % gridSize}px, ${vp.y % gridSize}px, 0)`;

    // Update CSS zoom + zoom-compensated borders, titles, arrows, handles, and dot spacing on the SAME frame as zoom
    // (never runs during pure panning since vp.zoom is unchanged!).
    if (appliedZoom !== vp.zoom) {
      appliedZoom = vp.zoom;
      if (el.worldZoom) el.worldZoom.style.zoom = String(vp.zoom);
      const bw = `${Math.max(0.5, Math.min(18, +(1.8 / vp.zoom).toFixed(2)))}px`;
      const br = `${Math.max(10, Math.min(52, +(14 / vp.zoom).toFixed(1)))}px`;
      const fr = `${Math.max(2, Math.min(16, +(2.5 / vp.zoom).toFixed(1)))}px`;
      const sr = `${Math.max(1.5, Math.min(12, +(2.4 / vp.zoom).toFixed(2)))}px`;
      const hr = `${Math.max(1.2, Math.min(8, +(1.8 / vp.zoom).toFixed(2)))}px`;
      const hs = `${Math.max(0.45, Math.min(3.6, +(1 / vp.zoom).toFixed(3)))}`;
      const tsz = `${Math.max(26, Math.min(54, +(12.5 / vp.zoom).toFixed(1)))}px`;
      const hgap = `${Math.max(10, Math.min(22, +(4.5 / vp.zoom).toFixed(1)))}px`;
      const hsz = `${Math.max(28, Math.min(46, +(12.5 / vp.zoom).toFixed(1)))}px`;
      const asw = `${Math.max(2.6, Math.min(6.5, +(1.6 / vp.zoom).toFixed(2)))}px`;
      const dA = Math.max(8, Math.min(18, +(4.2 / vp.zoom).toFixed(1)));
      const dB = Math.max(6, Math.min(14, +(3.2 / vp.zoom).toFixed(1)));
      const adash = `${dA} ${dB}`;
      const mop = `${Math.max(0, Math.min(1, +((vp.zoom - 0.28) / 0.14).toFixed(2)))}`;
      const gs = `${gridSize.toFixed(1)}px ${gridSize.toFixed(1)}px`;
      if (bw !== lastFrameBw) { lastFrameBw = bw; el.world.style.setProperty("--frame-bw", bw); }
      if (br !== lastFrameBr) { lastFrameBr = br; el.world.style.setProperty("--frame-br", br); }
      if (fr !== lastFbRing) { lastFbRing = fr; el.world.style.setProperty("--fb-ring", fr); }
      if (sr !== lastSelRing) { lastSelRing = sr; el.world.style.setProperty("--sel-ring", sr); }
      if (hr !== lastHoverRing) { lastHoverRing = hr; el.world.style.setProperty("--hover-ring", hr); }
      if (hs !== lastHandleScale) { lastHandleScale = hs; el.world.style.setProperty("--handle-scale", hs); }
      if (tsz !== lastTitleSz) { lastTitleSz = tsz; el.world.style.setProperty("--frame-title-size", tsz); }
      if (hgap !== lastHeadGap) { lastHeadGap = hgap; el.world.style.setProperty("--frame-head-gap", hgap); }
      if (hsz !== lastHeadingSz) { lastHeadingSz = hsz; el.world.style.setProperty("--heading-size", hsz); }
      if (asw !== lastArrowSw) { lastArrowSw = asw; el.world.style.setProperty("--arrow-sw", asw); }
      if (adash !== lastArrowDash) { lastArrowDash = adash; el.world.style.setProperty("--arrow-dash", adash); }
      if (mop !== lastMicroOp) { lastMicroOp = mop; el.world.style.setProperty("--micro-text-op", mop); }
      if (gs !== lastGridSize) { lastGridSize = gs; el.grid.style.backgroundSize = gs; }
    }
    if (canvasMoving) return;
    scheduleSrcUpgrade();
    if (state.board.items.length > CULL_MIN) scheduleCull();
  }

  function applyGrayscaleAll() {
    const on = !!state.board.grayscale_all;
    el.viewport.classList.toggle("grayscale-all", on);
    if (el.btnGrayscaleAll) el.btnGrayscaleAll.classList.toggle("active", on);
  }

  function toggleGrayscaleAll() {
    state.board.grayscale_all = !state.board.grayscale_all;
    applyGrayscaleAll();
    scheduleSave(state.board.grayscale_all ? "Gri ton görünümü açıldı" : "Gri ton görünümü kapatıldı");
  }

  function renderAll() {
    applyViewportTransform();
    applyGrayscaleAll();
    renderFrames();
    renderArrows();
    renderItems();
    renderNotes();
    renderFrameJumpList();
    refreshAssetGridState();
    renderBoardStats();
  }

  function renderBoardStats() {
    const primCount = state.board.items.filter((x) => x.is_primary).length;
    el.boardStatsMini.innerHTML = `
      <div class="mini-stat"><div class="mini-stat-v">${state.board.items.length}</div><div class="mini-stat-l">Panoda</div></div>
      <div class="mini-stat"><div class="mini-stat-v">${state.assetsTotal || state.assets.length}</div><div class="mini-stat-l">Asset</div></div>
      <div class="mini-stat"><div class="mini-stat-v">${state.board.frames.length}</div><div class="mini-stat-l">Çerçeve</div></div>
      <div class="mini-stat"><div class="mini-stat-v">${primCount}</div><div class="mini-stat-l">Ana Ref</div></div>
    `;
  }

  function renderFrameJumpList() {
    el.frameJumpList.innerHTML = "";
    if (!state.board.frames.length) {
      el.frameJumpList.innerHTML = `<div class="muted" style="padding:10px;text-align:center">Henüz çerçeve yok</div>`;
      return;
    }
    for (const f of state.board.frames) {
      const count = state.board.items.filter((it) => itemInsideFrame(it, f)).length;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "popover-item";
      btn.innerHTML = `
        <span style="width:9px;height:9px;border-radius:99px;background:${f.color || "#4ea8de"};flex-shrink:0"></span>
        <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escapeHtml(f.title)}</span>
        <span class="item-count">${count}</span>
      `;
      btn.onclick = () => { closeTopPopovers(); focusFrame(f.id); };
      el.frameJumpList.appendChild(btn);
    }
  }

  function getFramePorts(f) {
    return {
      n: { x: f.x + f.w / 2, y: f.y },
      e: { x: f.x + f.w, y: f.y + f.h / 2 },
      s: { x: f.x + f.w / 2, y: f.y + f.h },
      w: { x: f.x, y: f.y + f.h / 2 },
    };
  }

  function renderFrames() {
    // Reconcile existing .canvas-frame nodes in place (never wipes innerHTML = "" on redraw/SSE sync).
    const existing = new Map();
    for (const d of Array.from(el.framesLayer.children)) {
      if (d.dataset.frameId) existing.set(d.dataset.frameId, d);
    }
    const items = state.board.items || [];
    const newNodes = document.createDocumentFragment();

    for (const f of state.board.frames) {
      let div = existing.get(f.id);
      if (div) {
        existing.delete(f.id);
      } else {
        div = document.createElement("div");
        div.className = "canvas-frame";
        div.dataset.frameId = f.id;
        div.innerHTML = `
          <div class="frame-floating-head" data-frame-drag="${f.id}">
            <div class="frame-title-group">
              <span class="frame-color-dot"></span>
              <span class="frame-title"></span>
              <span class="frame-count-pill"></span>
            </div>
            <button class="frame-more-btn" data-frame-more="${f.id}" type="button">${ICO.more}</button>
          </div>
          <div class="connect-port cp-n" data-port="n" data-frame-id="${f.id}"></div>
          <div class="connect-port cp-e" data-port="e" data-frame-id="${f.id}"></div>
          <div class="connect-port cp-s" data-port="s" data-frame-id="${f.id}"></div>
          <div class="connect-port cp-w" data-port="w" data-frame-id="${f.id}"></div>
          <div class="resize-handle rh-nw" data-frame-resize="nw" data-frame-id="${f.id}"></div>
          <div class="resize-handle rh-ne" data-frame-resize="ne" data-frame-id="${f.id}"></div>
          <div class="resize-handle rh-sw" data-frame-resize="sw" data-frame-id="${f.id}"></div>
          <div class="resize-handle rh-se" data-frame-resize="se" data-frame-id="${f.id}"></div>
        `;
        newNodes.appendChild(div);
      }

      div.classList.toggle("selected", state.selectedFrameId === f.id || state.selectedFrameIds.has(f.id));
      div.classList.toggle("connect-source", !!(state.connecting && state.connecting.fromId === f.id));
      div.classList.toggle("connect-target", !!(state.connecting && state.connecting.hoverTargetId === f.id));

      const lx = `${f.x}px`, ly = `${f.y}px`, lw = `${f.w}px`, lh = `${f.h}px`;
      if (div.style.left !== lx) div.style.left = lx;
      if (div.style.top !== ly) div.style.top = ly;
      if (div.style.width !== lw) div.style.width = lw;
      if (div.style.height !== lh) div.style.height = lh;
      const fc = f.color || "#4ea8de";
      if (div.style.getPropertyValue("--frame-color") !== fc) div.style.setProperty("--frame-color", fc);
      const fba = String(f.bg_opacity != null ? f.bg_opacity : 0);
      if (div.style.getPropertyValue("--frame-bg-alpha") !== fba) div.style.setProperty("--frame-bg-alpha", fba);

      let itemCount = 0;
      for (const it of items) if (itemInsideFrame(it, f)) itemCount++;
      const titleEl = div.querySelector(".frame-title");
      const titleTxt = f.title || "";
      if (titleEl && titleEl.textContent !== titleTxt) titleEl.textContent = titleTxt;
      const countEl = div.querySelector(".frame-count-pill");
      const countTxt = String(itemCount);
      if (countEl && countEl.textContent !== countTxt) countEl.textContent = countTxt;

      let subEl = div.querySelector(":scope > .frame-subtitle");
      if (f.subtitle) {
        if (!subEl) {
          subEl = document.createElement("div");
          subEl.className = "frame-subtitle";
          const headEl = div.querySelector(":scope > .frame-floating-head");
          div.insertBefore(subEl, headEl ? headEl.nextSibling : div.firstChild);
        }
        if (subEl.textContent !== f.subtitle) subEl.textContent = f.subtitle;
      } else if (subEl) {
        subEl.remove();
      }

      const snapPort = (state.connecting && state.connecting.hoverTargetId === f.id) ? state.connecting.hoverPort : null;
      for (const p of div.querySelectorAll(":scope > .connect-port")) {
        p.classList.toggle("snapped", snapPort === p.dataset.port);
      }
    }

    if (newNodes.childNodes.length) el.framesLayer.appendChild(newNodes);
    for (const stale of existing.values()) stale.remove();
    scheduleSelectionSync();
  }

  function renderArrows() {
    const svg = el.arrowsLayer;
    const frameMap = {};
    for (const f of state.board.frames) frameMap[f.id] = f;

    let inner = `
      <defs>
        <marker id="arrowhead" markerUnits="userSpaceOnUse" markerWidth="30" markerHeight="21" refX="9" refY="3.5" viewBox="0 0 10 7" orient="auto">
          <polygon points="0 0, 10 3.5, 0 7" fill="#60a5fa" />
        </marker>
        <marker id="arrowhead-live" markerUnits="userSpaceOnUse" markerWidth="30" markerHeight="21" refX="9" refY="3.5" viewBox="0 0 10 7" orient="auto">
          <polygon points="0 0, 10 3.5, 0 7" fill="#f0b93a" />
        </marker>
      </defs>
    `;

    const sidePt = (box, side) => {
      if (side === "top") return [box.x + box.w / 2, box.y];
      if (side === "bottom") return [box.x + box.w / 2, box.y + box.h];
      if (side === "left") return [box.x, box.y + box.h / 2];
      if (side === "right") return [box.x + box.w, box.y + box.h / 2];
      return [box.x + box.w / 2, box.y + box.h / 2];
    };
    const sideDir = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] };

    for (const arr of state.board.arrows) {
      const a = frameMap[arr.from], b = frameMap[arr.to];
      if (!a || !b) continue;
      const ax = a.x + a.w / 2, ay = a.y + a.h / 2;
      const bx = b.x + b.w / 2, by = b.y + b.h / 2;
      const dx = bx - ax, dy = by - ay;

      let fside = arr.from_side && arr.from_side !== "auto" ? arr.from_side : (Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? "right" : "left") : (dy >= 0 ? "bottom" : "top"));
      let tside = arr.to_side && arr.to_side !== "auto" ? arr.to_side : (Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? "left" : "right") : (dy >= 0 ? "top" : "bottom"));
      const [x1, y1] = sidePt(a, fside);
      const [x2, y2] = sidePt(b, tside);
      const style = (arr.style || "curve").toLowerCase();
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;

      let d, lx = mx, ly = my;
      if (style === "straight") {
        d = `M ${x1} ${y1} L ${x2} ${y2}`;
      } else if (style === "elbow") {
        const horiz = fside === "left" || fside === "right";
        d = horiz
          ? `M ${x1} ${y1} L ${mx} ${y1} L ${mx} ${y2} L ${x2} ${y2}`
          : `M ${x1} ${y1} L ${x1} ${my} L ${x2} ${my} L ${x2} ${y2}`;
      } else {
        const [d1x, d1y] = sideDir[fside] || [1, 0];
        const [d2x, d2y] = sideDir[tside] || [-1, 0];
        const dist = Math.max(60, Math.min(260, Math.hypot(x2 - x1, y2 - y1) * 0.4));
        const cx1 = x1 + d1x * dist, cy1 = y1 + d1y * dist;
        const cx2 = x2 + d2x * dist, cy2 = y2 + d2y * dist;
        d = `M ${x1} ${y1} C ${cx1} ${cy1}, ${cx2} ${cy2}, ${x2} ${y2}`;
        lx = 0.125 * x1 + 0.375 * cx1 + 0.375 * cx2 + 0.125 * x2;
        ly = 0.125 * y1 + 0.375 * cy1 + 0.375 * cy2 + 0.125 * y2;
      }
      inner += `
        <path class="arrow-line" d="${d}" fill="none" stroke="rgba(96,165,250,0.68)" marker-end="url(#arrowhead)" />
        <path class="arrow-hit" data-arrow-id="${arr.id}" d="${d}" fill="none" stroke="transparent" stroke-width="24" />
      `;
      if (arr.label) {
        const w = Math.max(66, arr.label.length * 8.2 + 22);
        inner += `
          <g class="arrow-label-group" data-arrow-id="${arr.id}" transform="translate(${lx}, ${ly})">
            <rect x="${-w / 2}" y="-13" width="${w}" height="26" rx="13" fill="#161820" stroke="rgba(96,165,250,0.75)" stroke-width="1.3" />
            <text x="0" y="4.5" text-anchor="middle" fill="#e5e7eb" font-size="12.5" font-weight="600" font-family="Inter, Segoe UI, sans-serif">${escapeHtml(arr.label)}</text>
          </g>
        `;
      }
    }

    if (state.connecting) {
      const c = state.connecting;
      const snapped = !!c.hoverTargetId;
      const mx = (c.startX + c.curX) / 2;
      const my = (c.startY + c.curY) / 2;
      const horiz = Math.abs(c.curX - c.startX) >= Math.abs(c.curY - c.startY);
      const d = horiz
        ? `M ${c.startX} ${c.startY} C ${mx} ${c.startY}, ${mx} ${c.curY}, ${c.curX} ${c.curY}`
        : `M ${c.startX} ${c.startY} C ${c.startX} ${my}, ${c.curX} ${my}, ${c.curX} ${c.curY}`;
      if (snapped) {
        inner += `<path d="${d}" fill="none" stroke="#f0b93a" stroke-width="3.5" marker-end="url(#arrowhead-live)" />`;
      } else {
        inner += `<path d="${d}" fill="none" stroke="rgba(148,163,184,0.45)" stroke-width="2.5" stroke-dasharray="6 6" />`;
      }
    }
    svg.innerHTML = inner;
  }

  const CULL_MIN = 300;
  let mediaIO = null;
  const boardMedia = new Set();
  function getMediaIO() {
    if (!mediaIO) mediaIO = new IntersectionObserver(onMediaVisibility, { root: el.viewport, rootMargin: "40px" });
    return mediaIO;
  }
  function syncGifMedia(media, onScreen, cardWidthPx) {
    if (!document.hidden && !lightboxOpen() && onScreen && cardWidthPx >= 24) {
      upgradeImg(media, media.dataset.animUrl);
    } else if (document.hidden && media.dataset.still) {
      // Only revert to still when tab/app is hidden — never on pan or zoom so GIFs never restart to frame 0!
      delete media.dataset.pendingSrc;
      if (media.getAttribute("src") !== media.dataset.still) media.src = media.dataset.still;
    }
  }
  // Adaptive weak-PC smoothness guard + staggered decoder ramp-up for simultaneous video playback:
  // - Fast PCs keep adaptiveVideoCap = Infinity (ALL visible videos play simultaneously).
  // - Staggering new decoders (up to 4 per animation frame, center/hovered/selected first) prevents
  //   1-frame decode spikes when zooming out over 20–36+ videos on any machine.
  // - If sustained frames exceed 36ms (< 28 FPS for 10+ consecutive frames) while > 6 videos play,
  //   the guard silently steps down the cap without ever resetting currentTime, and auto-recovers smoothly.
  let adaptiveVideoCap = Infinity;
  let activePlayingVideos = 0;
  let videoGuardRaf = 0;
  let videoGuardPrevTs = 0;
  let videoGuardSlowStreak = 0;
  let videoGuardSmoothSince = 0;
  let videoRampRaf = 0;
  let videoRampQueue = [];

  function stopVideoRamp() {
    if (videoRampRaf) { cancelAnimationFrame(videoRampRaf); videoRampRaf = 0; }
    videoRampQueue = [];
  }

  function stepVideoRamp() {
    videoRampRaf = 0;
    if (document.hidden || lightboxOpen() || !videoRampQueue.length) {
      videoRampQueue = [];
      return;
    }
    const batch = videoRampQueue.splice(0, 4);
    for (const media of batch) {
      if (!media.isConnected) continue;
      if (!media.getAttribute("src")) media.src = media.dataset.videoUrl;
      if (media.paused) media.play().catch(() => {});
    }
    if (videoRampQueue.length) {
      videoRampRaf = requestAnimationFrame(stepVideoRamp);
    }
  }

  function stopVideoGuard() {
    if (videoGuardRaf) { cancelAnimationFrame(videoGuardRaf); videoGuardRaf = 0; }
    videoGuardPrevTs = 0;
    videoGuardSlowStreak = 0;
    videoGuardSmoothSince = 0;
  }

  function tickVideoGuard(ts) {
    videoGuardRaf = 0;
    if (document.hidden || lightboxOpen() || (activePlayingVideos <= 6 && adaptiveVideoCap === Infinity)) {
      stopVideoGuard();
      return;
    }
    if (videoGuardPrevTs > 0 && !canvasMoving && !dragOp && !drawerResizeOp && !libThumbDrag) {
      const dt = ts - videoGuardPrevTs;
      if (dt >= 36 && activePlayingVideos > 6) {
        videoGuardSlowStreak++;
        videoGuardSmoothSince = 0;
        if (videoGuardSlowStreak >= 10) {
          videoGuardSlowStreak = 0;
          const base = Number.isFinite(adaptiveVideoCap) ? Math.min(adaptiveVideoCap, activePlayingVideos) : activePlayingVideos;
          const nextCap = Math.max(6, Math.floor(base * 0.65));
          if (nextCap < adaptiveVideoCap) {
            adaptiveVideoCap = nextCap;
            syncBoardMedia();
          }
        }
      } else {
        videoGuardSlowStreak = 0;
        if (adaptiveVideoCap < Infinity && dt < 22) {
          if (!videoGuardSmoothSince) videoGuardSmoothSince = ts;
          else if (ts - videoGuardSmoothSince > 20000) {
            adaptiveVideoCap = Infinity;
            videoGuardSmoothSince = 0;
            syncBoardMedia();
          }
        } else {
          videoGuardSmoothSince = 0;
        }
      }
    }
    videoGuardPrevTs = ts;
    if (activePlayingVideos > 6 || adaptiveVideoCap < Infinity) {
      videoGuardRaf = requestAnimationFrame(tickVideoGuard);
    }
  }

  function ensureVideoGuard() {
    if (document.hidden || lightboxOpen() || (activePlayingVideos <= 6 && adaptiveVideoCap === Infinity)) {
      stopVideoGuard();
    } else if (!videoGuardRaf) {
      videoGuardPrevTs = 0;
      videoGuardRaf = requestAnimationFrame(tickVideoGuard);
    }
  }

  function syncBoardMedia() {
    const blocked = document.hidden || lightboxOpen();
    const vp = state.board.viewport;
    const vw = el.viewport.clientWidth || 1280;
    const vh = el.viewport.clientHeight || 720;
    const leftEdge = el.leftDrawerWrap.classList.contains("collapsed") ? 0 : getDrawerWidth() + 12;
    const centerX = (leftEdge + vw) * 0.5;
    const centerY = vh * 0.5;
    const visibleVideos = [];
    stopVideoRamp();

    for (const media of boardMedia) {
      if (!media.isConnected) continue;
      const card = media.parentElement;
      if (!card) continue;
      const x = (parseFloat(card.style.left) || 0) * vp.zoom + vp.x;
      const y = (parseFloat(card.style.top) || 0) * vp.zoom + vp.y;
      const w = (parseFloat(card.style.width) || 0) * vp.zoom;
      const h = (parseFloat(card.style.height) || 0) * vp.zoom;
      const onScreen = x + w > leftEdge && x < vw && y + h > 0 && y < vh;
      if (media.tagName !== "VIDEO") {
        syncGifMedia(media, onScreen, w);
        continue;
      }
      if (!blocked && onScreen && w >= 24) {
        const dist2 = ((x + w * 0.5) - centerX) ** 2 + ((y + h * 0.5) - centerY) ** 2;
        const itemId = card.dataset.itemId || "";
        const hovered = card.matches(":hover");
        const selected = state.selectedItemIds.has(itemId);
        visibleVideos.push({ media, dist2, prio: (hovered ? 2 : 0) + (selected ? 1 : 0) });
      } else if (!media.paused) {
        // Off-screen videos pause in place at exact currentTime (never resets to 0!)
        media.pause();
      }
    }

    if (visibleVideos.length <= 6 && adaptiveVideoCap < Infinity) {
      adaptiveVideoCap = Infinity;
    }

    if (visibleVideos.length > 4) {
      visibleVideos.sort((a, b) => (b.prio - a.prio) || (a.dist2 - b.dist2));
    }
    let playing = 0;
    let startedNow = 0;
    for (let i = 0; i < visibleVideos.length; i++) {
      const { media } = visibleVideos[i];
      if (i < adaptiveVideoCap) {
        playing++;
        if (media.paused) {
          if (startedNow < 4) {
            if (!media.getAttribute("src")) media.src = media.dataset.videoUrl;
            media.play().catch(() => {});
            startedNow++;
          } else {
            videoRampQueue.push(media);
          }
        }
      } else if (!media.paused) {
        media.pause();
      }
    }
    if (videoRampQueue.length) {
      videoRampRaf = requestAnimationFrame(stepVideoRamp);
    }
    activePlayingVideos = playing;
    ensureVideoGuard();
  }
  function onMediaVisibility(entries) {
    let changed = false;
    for (const e of entries) {
      const m = e.target;
      if (!m.isConnected) { mediaIO.unobserve(m); continue; }
      const next = e.isIntersecting ? "yes" : "no";
      if (m.dataset.nearViewport !== next) {
        m.dataset.nearViewport = next;
        changed = true;
      }
    }
    if (changed && !canvasMoving) syncBoardMedia();
  }
  document.addEventListener("visibilitychange", () => {
    videoGuardPrevTs = 0;
    syncBoardMedia();
    scheduleVideoPosters();
  });
  window.addEventListener("focus", () => { videoGuardPrevTs = 0; });
  let cullTimer = null;
  function scheduleCull() {
    clearTimeout(cullTimer);
    cullTimer = setTimeout(() => { if (!canvasMoving && !dragOp && state.board.items.length > CULL_MIN) renderItems(); }, 140);
  }

  function renderItems() {
    // Reconcile existing .canvas-item nodes in place so <video> and animated GIFs are NEVER detached
    // from the DOM (detaching a <video> pauses/resets playback and causes spikes on drag/save/like).
    const existing = new Map();
    for (const d of Array.from(el.itemsLayer.children)) {
      if (d.dataset.itemId) existing.set(d.dataset.itemId, d);
    }
    const sorted = [...state.board.items].sort((a, b) => (a.z || 0) - (b.z || 0));
    let cull = null;
    if (sorted.length > CULL_MIN) {
      const vp = state.board.viewport, r = el.viewport.getBoundingClientRect();
      const w = r.width / vp.zoom, h = r.height / vp.zoom;
      cull = { x0: -vp.x / vp.zoom - w * 0.5, x1: -vp.x / vp.zoom + w * 1.5, y0: -vp.y / vp.zoom - h * 0.5, y1: -vp.y / vp.zoom + h * 1.5 };
    }
    const newNodes = document.createDocumentFragment();
    let mediaAdded = false;

    for (const it of sorted) {
      const asset = state.assetsById[it.asset_id];
      if (!asset) continue;
      if (cull && !state.selectedItemIds.has(it.id) && (it.x > cull.x1 || it.x + it.w < cull.x0 || it.y > cull.y1 || it.y + it.h < cull.y0)) continue;

      const isVideo = asset.kind === "video";
      const want = pickItemSrc(it, asset);
      const medUrl = !isVideo && !asset.animated ? assetMedLodUrl(asset) : null;
      let div = existing.get(it.id);
      let img = div ? div.querySelector(":scope > img, :scope > video") : null;
      const cur = img && (isVideo ? img.dataset.videoUrl : img.getAttribute("src"));
      const sameKind = !!img && (img.tagName === "VIDEO") === isVideo;
      const canReuseDiv = !!div && sameKind && (cur === asset.url || cur === asset.thumb_url || (medUrl && cur === medUrl));

      if (canReuseDiv) {
        existing.delete(it.id);
      } else {
        if (div) {
          if (img) {
            mediaIO?.unobserve(img);
            boardMedia.delete(img);
            releaseVideo(img);
            delete img.dataset.pendingSrc;
          }
          div.remove();
          existing.delete(it.id);
        }
        div = document.createElement("div");
        div.className = "canvas-item";
        div.dataset.itemId = it.id;
        if (isVideo) {
          img = document.createElement("video");
          img.muted = true; img.defaultMuted = true; img.loop = true;
          img.playsInline = true; img.preload = "none"; img.disablePictureInPicture = true; img.draggable = false;
          img.dataset.videoUrl = asset.url;
          if (asset.thumb_url) img.poster = asset.thumb_url;
        } else {
          img = document.createElement("img");
          img.decoding = "async";
          img.draggable = false;
          img.alt = asset.title || "";
          const initSrc = asset.thumb_url || want;
          img.src = initSrc;
          img.dataset.lodTier = initSrc === asset.url ? "2" : (medUrl && initSrc === medUrl ? "1" : "0");
        }
        div.innerHTML = `
          <div class="resize-handle rh-nw" data-item-resize="nw" data-item-id="${it.id}"></div>
          <div class="resize-handle rh-ne" data-item-resize="ne" data-item-id="${it.id}"></div>
          <div class="resize-handle rh-sw" data-item-resize="sw" data-item-id="${it.id}"></div>
          <div class="resize-handle rh-se" data-item-resize="se" data-item-id="${it.id}"></div>
        `;
        div.prepend(img);
        if (isVideo || asset.animated) {
          if (!isVideo) { img.dataset.animUrl = asset.url; img.dataset.still = asset.thumb_url || ""; }
          boardMedia.add(img);
          getMediaIO().observe(img);
          mediaAdded = true;
        }
        newNodes.appendChild(div);
      }

      // Sync classes, geometry, poster, and caption in place
      div.classList.toggle("selected", state.selectedItemIds.has(it.id));
      div.classList.toggle("primary", !!it.is_primary);
      div.classList.toggle("item-grayscale", !!it.grayscale);
      div.classList.toggle("item-flipx", !!it.flip_x);
      const fb = fbOf(it);
      div.classList.toggle("fb-approve", fb === "approve");
      div.classList.toggle("fb-reject", fb === "reject");
      div.classList.toggle("fb-star", fb === "star");

      const lx = `${it.x}px`, ly = `${it.y}px`, lw = `${it.w}px`, lh = `${it.h}px`, lz = String(it.z || 1);
      if (div.style.left !== lx) div.style.left = lx;
      if (div.style.top !== ly) div.style.top = ly;
      if (div.style.width !== lw) div.style.width = lw;
      if (div.style.height !== lh) div.style.height = lh;
      if (div.style.zIndex !== lz) div.style.zIndex = lz;
      const opStr = it.opacity != null && it.opacity < 1 ? String(it.opacity) : "";
      if (div.style.opacity !== opStr) div.style.opacity = opStr;

      if (isVideo && asset.thumb_url && img.getAttribute("poster") !== asset.thumb_url) {
        img.poster = asset.thumb_url;
      }

      let cap = div.querySelector(":scope > .item-caption");
      if (it.note) {
        if (!cap) {
          cap = document.createElement("div");
          cap.className = "item-caption";
          div.insertBefore(cap, img.nextSibling);
        }
        if (cap.textContent !== it.note) cap.textContent = it.note;
      } else if (cap) {
        cap.remove();
      }
    }

    if (newNodes.childNodes.length) el.itemsLayer.appendChild(newNodes);
    for (const staleDiv of existing.values()) {
      const media = staleDiv.querySelector(":scope > img, :scope > video");
      if (media) {
        mediaIO?.unobserve(media);
        boardMedia.delete(media);
        releaseVideo(media);
        delete media.dataset.pendingSrc;
      }
      staleDiv.remove();
    }
    if (mediaAdded) syncBoardMedia();
    scheduleSrcUpgrade();
    scheduleSelectionSync();
  }

  // =========================================================================
  // LIKE / DISLIKE  (item.feedback: "approve" = Beğen, "reject" = Beğenme, "star", or absent)
  // =========================================================================
  function fbOf(it) { return String(it.feedback || "").toLowerCase(); }

  function setFeedback(ids, value) {
    const set = new Set(ids);
    const targets = state.board.items.filter((x) => set.has(x.id));
    if (!targets.length) return;
    let changed = 0;
    for (const it of targets) {
      if (fbOf(it) === value) continue;
      changed++;
      if (value) it.feedback = value; else delete it.feedback;
    }
    const label = value === "approve" ? "Beğenildi" : value === "reject" ? "Beğenilmedi" : "Beğeni işareti kaldırıldı";
    if (!changed) { toast(`${label} (zaten öyle)`, "info", 1100); return; }
    renderItems();
    state.fbTally[value || "none"] += changed;
    scheduleSave(fbSummary());
    toast(`${label}: ${changed} görsel`, value === "reject" ? "info" : "success", 1300);
  }

  // Saves are debounced (several quick marks become one history step), so the summary is the running total.
  function fbSummary() {
    const t = state.fbTally, p = [];
    if (t.approve) p.push(`${t.approve} beğenildi`);
    if (t.reject) p.push(`${t.reject} beğenilmedi`);
    if (t.none) p.push(`${t.none} işareti kaldırıldı`);
    return "Beğeni: " + (p.join(", ") || "güncellendi");
  }

  // Toggle: if every given image already has this mark it is removed, otherwise all get it.
  function toggleFeedback(ids, value) {
    const set = new Set(ids);
    const targets = state.board.items.filter((x) => set.has(x.id));
    if (!targets.length) return;
    setFeedback(ids, targets.every((x) => fbOf(x) === value) ? "" : value);
  }

  function toggleFeedbackOnSelection(value) {
    const ids = [...state.selectedItemIds];
    if (!ids.length) { toast("Önce görsel seç (sonra J = beğen, K = beğenme)", "info", 1500); return; }
    toggleFeedback(ids, value);
  }

  function renderNotes() {
    // Reconcile existing .canvas-note nodes in place (never wipes active note typing or DOM identity).
    const existing = new Map();
    for (const d of Array.from(el.notesLayer.children)) {
      if (d.dataset.noteId) existing.set(d.dataset.noteId, d);
    }
    const newNodes = document.createDocumentFragment();

    for (const n of state.board.notes) {
      const isHeading = n.kind === "heading";
      const isEditing = state.editingNoteId === n.id;
      let div = existing.get(n.id);
      if (div) {
        existing.delete(n.id);
      } else {
        div = document.createElement("div");
        div.className = "canvas-note";
        div.dataset.noteId = n.id;
        div.innerHTML = `
          <div class="note-content"></div>
          <div class="resize-handle rh-nw" data-note-resize="nw" data-note-id="${n.id}"></div>
          <div class="resize-handle rh-ne" data-note-resize="ne" data-note-id="${n.id}"></div>
          <div class="resize-handle rh-sw" data-note-resize="sw" data-note-id="${n.id}"></div>
          <div class="resize-handle rh-se" data-note-resize="se" data-note-id="${n.id}"></div>
        `;
        newNodes.appendChild(div);
      }

      div.classList.toggle("canvas-heading", isHeading);
      div.classList.toggle("selected", state.selectedNoteId === n.id || state.selectedNoteIds.has(n.id));
      div.classList.toggle("editing", isEditing);

      const lx = `${n.x}px`, ly = `${n.y}px`, lw = `${n.w}px`, lh = `${n.h}px`;
      if (div.style.left !== lx) div.style.left = lx;
      if (div.style.top !== ly) div.style.top = ly;
      if (div.style.width !== lw) div.style.width = lw;
      if (div.style.height !== lh) div.style.height = lh;
      if (isHeading) {
        if (div.style.background !== "transparent") div.style.background = "transparent";
        const col = n.color || "#e2e8f0";
        if (div.style.color !== col) div.style.color = col;
      } else {
        const bg = n.color || "#fef08a";
        if (div.style.background !== bg) div.style.background = bg;
        if (div.style.color) div.style.color = "";
      }

      const content = div.querySelector(":scope > .note-content");
      if (content && !isEditing) {
        if (content.isContentEditable) content.contentEditable = "false";
        content.onpaste = null;
        const txt = n.text || "Çift tıkla…";
        if (content.textContent !== txt) content.textContent = txt;
      }
    }

    if (newNodes.childNodes.length) el.notesLayer.appendChild(newNodes);
    for (const stale of existing.values()) stale.remove();
    scheduleSelectionSync();
  }

  // A <video> taken off the board: pausing alone keeps its decoder and buffer until GC.
  function releaseVideo(media) {
    if (!media || media.tagName !== "VIDEO") return;
    media.pause();
    media.removeAttribute("src");
    media.load();
  }

  function cleanupAssetCard(card) {
    if (!card) return;
    if (card._hoverTimer) { clearTimeout(card._hoverTimer); card._hoverTimer = null; }
    const thumbImg = card.querySelector("img");
    if (thumbImg) delete thumbImg.dataset.hoverUrl;
    const v = card.querySelector("video");
    if (v) { v.pause(); v.removeAttribute("src"); v.load(); v.remove(); }
    card.remove();
  }

  function computeVirtualAssetMetrics() {
    const gridW = el.assetGrid.clientWidth || Math.max(200, getDrawerWidth() - 2);
    const innerW = Math.max(LIB_MIN_COL_W, gridW - LIB_PAD_LEFT - LIB_PAD_RIGHT);
    const cols = Math.max(1, Math.floor((innerW + LIB_GAP) / (LIB_MIN_COL_W + LIB_GAP)));
    const cardW = (innerW - (cols - 1) * LIB_GAP) / cols;
    const total = Math.max(0, state.assetsMatched || 0);
    const totalRows = total > 0 ? Math.ceil(total / cols) : 0;
    const totalH = totalRows > 0
      ? LIB_PAD_TOP + LIB_PAD_BOTTOM + totalRows * LIB_ROW_H + (totalRows - 1) * LIB_GAP
      : 0;
    return { cols, cardW, total, totalRows, totalH };
  }

  function getVisibleAssetRange() {
    const total = Math.max(0, state.assetsMatched || 0);
    if (!total || !libTotalRows) return { startIdx: 0, endIdx: -1 };
    const st = el.assetGrid.scrollTop;
    const vh = el.assetGrid.clientHeight || 600;
    const firstRow = Math.max(0, Math.floor((st - LIB_PAD_TOP) / LIB_STRIDE) - 2);
    const lastRow = Math.min(libTotalRows - 1, Math.ceil((st + vh - LIB_PAD_TOP) / LIB_STRIDE) + 2);
    return {
      startIdx: firstRow * libCols,
      endIdx: Math.min(total - 1, (lastRow + 1) * libCols - 1),
    };
  }

  function updateAssetScrollbar() {
    const track = el.assetScrollbar;
    const thumb = el.assetScrollThumb;
    if (!track || !thumb) return;
    const viewH = el.assetGrid.clientHeight;
    const scrollH = el.assetGrid.scrollHeight;
    const maxScroll = Math.max(0, scrollH - viewH);
    const trackH = track.clientHeight || Math.max(0, viewH - 8);
    if (maxScroll <= 1 || trackH <= 0 || state.assetsMatched <= 0) {
      track.classList.add("hidden");
      return;
    }
    track.classList.remove("hidden");
    const rawThumbH = Math.round((viewH / scrollH) * trackH);
    const thumbH = Math.max(LIB_MIN_THUMB_H, Math.min(trackH - 12, rawThumbH));
    const maxThumbTop = Math.max(1, trackH - thumbH);
    const ratio = Math.max(0, Math.min(1, el.assetGrid.scrollTop / maxScroll));
    const thumbTop = Math.round(ratio * maxThumbTop);
    thumb.style.height = `${thumbH}px`;
    thumb.style.transform = `translateY(${thumbTop}px)`;
    if (libThumbDrag && el.assetScrollTip) {
      const topIdx = Math.min(state.assetsMatched, getTopVisibleAssetIndex() + 1);
      el.assetScrollTip.textContent = `${topIdx} / ${state.assetsMatched}`;
      const tipY = Math.max(0, Math.min(trackH - 24, thumbTop + Math.round(thumbH / 2) - 11));
      el.assetScrollTip.style.transform = `translateY(${tipY}px)`;
    }
  }

  function positionVirtualCard(card, idx, cols, cardW) {
    const row = Math.floor(idx / cols);
    const col = idx - row * cols;
    const left = `${(LIB_PAD_LEFT + col * (cardW + LIB_GAP)).toFixed(1)}px`;
    const top = `${LIB_PAD_TOP + row * LIB_STRIDE}px`;
    const width = `${cardW.toFixed(1)}px`;
    if (card.style.left !== left) card.style.left = left;
    if (card.style.top !== top) card.style.top = top;
    if (card.style.width !== width) card.style.width = width;
  }

  function createVirtualAssetCard(a, idx, usedIds) {
    const card = document.createElement("div");
    card.className = "asset-card";
    const onBoard = usedIds.has(a.id);
    if (state.selectedAssetIds.has(a.id)) card.classList.add("selected");
    card.draggable = true;
    card.dataset.assetId = a.id;
    card.dataset.slotIdx = String(idx);
    const mediaTag = a.kind === "video"
      ? `<div class="asset-media-tag" title="Video">▶${a.duration ? ` ${Math.floor(a.duration / 60)}:${String(Math.round(a.duration % 60)).padStart(2, "0")}` : ""}</div>`
      : a.animated ? `<div class="asset-media-tag" title="Hareketli görsel">GIF</div>` : "";
    card.innerHTML = `
      <img src="${a.thumb_url || a.url}" decoding="async" alt="${escapeHtml(a.title)}" />
      ${mediaTag}
      ${onBoard ? `<div class="asset-onboard-badge" title="Panoda mevcut">${ICO.check}</div>` : ""}
      <div class="asset-card-overlay">
        <div class="asset-card-btns">
          <button data-act="add" type="button" title="Panoya Ekle">${ICO.plus}</button>
          <button data-act="view" type="button" title="İncele">${ICO.zoom}</button>
          <button data-act="del" class="del-btn" type="button" title="Sil">${ICO.trash}</button>
        </div>
        <div class="asset-card-title">${escapeHtml(a.title)}</div>
      </div>
    `;
    const cardImg = card.querySelector("img");
    if (cardImg) {
      cardImg.addEventListener("error", () => {
        if (a.kind !== "video" && a.url && cardImg.getAttribute("src") !== a.url) {
          cardImg.src = a.url;
        } else {
          cardImg.classList.add("img-broken");
        }
      });
    }
    // Hover is a class, not CSS :hover: after a native drag WebView2 never sends mouse-leave.
    card.addEventListener("pointerenter", () => {
      if (drawerResizeOp || libThumbDrag) return;
      card.classList.add("hov");
      if (!(a.animated || a.kind === "video")) return;
      const thumbImg = card.querySelector("img");
      clearTimeout(card._hoverTimer);
      // 85ms hover intent avoids spawning video/GIF decoders when quickly sweeping across the library.
      card._hoverTimer = setTimeout(() => {
        card._hoverTimer = null;
        if (!card.isConnected || !card.classList.contains("hov") || drawerResizeOp || libThumbDrag) return;
        if (a.kind === "video") {
          if (card.querySelector("video")) return;
          const v = document.createElement("video");
          v.className = "asset-hover-video";
          v.style.opacity = "0";
          v.muted = true; v.loop = true; v.autoplay = true; v.playsInline = true;
          if (a.thumb_url) v.poster = a.thumb_url;
          const reveal = () => { v.style.opacity = "1"; };
          v.addEventListener("loadeddata", reveal, { once: true });
          v.addEventListener("playing", reveal, { once: true });
          v.src = a.url;
          card.insertBefore(v, thumbImg.nextSibling);
          v.play().catch(() => {});
        } else {
          const sep = a.url.includes("?") ? "&" : "?";
          const hoverUrl = `${a.url}${sep}h=${Date.now()}`;
          thumbImg.dataset.hoverUrl = hoverUrl;
          const pre = new Image();
          pre.src = hoverUrl;
          pre.decode().then(() => {
            if (thumbImg.dataset.hoverUrl === hoverUrl) thumbImg.src = hoverUrl;
          }, () => {
            if (thumbImg.dataset.hoverUrl === hoverUrl) thumbImg.src = a.url;
          });
        }
      }, 85);
    });
    card.addEventListener("pointerleave", () => {
      card.classList.remove("hov");
      if (card._hoverTimer) { clearTimeout(card._hoverTimer); card._hoverTimer = null; }
      const thumbImg = card.querySelector("img");
      if (thumbImg) delete thumbImg.dataset.hoverUrl;
      const v = card.querySelector("video");
      if (v) { v.pause(); v.removeAttribute("src"); v.load(); v.remove(); }
      if (a.animated && a.kind !== "video" && a.thumb_url && thumbImg) thumbImg.src = a.thumb_url;
    });
    card.addEventListener("dragstart", (ev) => {
      card.classList.remove("hov");
      if (card._hoverTimer) { clearTimeout(card._hoverTimer); card._hoverTimer = null; }
      requestAnimationFrame(() => { if (state.draggingAssetPreview) document.body.classList.add("asset-dragging"); });
      const ids = state.selectedAssetIds.has(a.id) ? Array.from(state.selectedAssetIds) : [a.id];
      ev.dataTransfer.setData("application/x-refboard-assets", JSON.stringify(ids));
      ev.dataTransfer.effectAllowed = "copy";
      const draggedAssets = ids.map((id) => state.assetsById[id]).filter(Boolean);
      const ratio = a.width && a.height ? a.height / a.width : 1;
      const placeW = 280;
      const placeH = Math.max(80, Math.min(520, Math.round(placeW * ratio)));
      state.draggingAssetPreview = {
        src: a.thumb_url || a.url,
        thumbs: draggedAssets.slice(0, 4).map((x) => x.thumb_url || x.url),
        w: placeW,
        h: placeH,
        count: draggedAssets.length,
      };
      if (ev.dataTransfer.setDragImage) {
        ev.dataTransfer.setDragImage(TRANSPARENT_DRAG_IMG, 0, 0);
      }
    });
    card.addEventListener("dragend", () => {
      card.classList.remove("hov");
      document.body.classList.remove("asset-dragging");
      state.draggingAssetPreview = null;
      el.dropGhost.classList.add("hidden");
      el.dropGhost.innerHTML = "";
      delete el.dropGhost.dataset.key;
    });
    card.addEventListener("click", async (ev) => {
      const btn = ev.target.closest("button[data-act]");
      if (btn) {
        ev.stopPropagation();
        const act = btn.dataset.act;
        if (act === "add") { const c = viewportCenterWorld(); placeAssetOnBoard(a, c.x, c.y); }
        else if (act === "view") {
          const ordered = getLoadedAssetsOrdered();
          openLightboxForAssets(ordered, Math.max(0, ordered.findIndex((x) => x.id === a.id)));
        }
        else if (act === "del") deleteAssetFromLibrary(a.id);
        return;
      }
      if (ev.shiftKey && state.lastSelectedAssetIdx != null) {
        const lo = Math.min(state.lastSelectedAssetIdx, idx);
        const hi = Math.max(state.lastSelectedAssetIdx, idx);
        let missing = false;
        for (let k = lo; k <= hi; k++) {
          const slot = assetSlots.get(k);
          if (slot) state.selectedAssetIds.add(slot.id);
          else missing = true;
        }
        state.lastSelectedAssetId = a.id;
        state.lastSelectedAssetIdx = idx;
        refreshAssetGridState();
        if (missing && (hi - lo + 1) <= 2000) {
          const seq = assetLoadSeq;
          try {
            const res = await api(`/api/assets?${assetQuery(lo, hi - lo + 1)}`);
            if (seq === assetLoadSeq) {
              const list = res.assets || [];
              takeAssets(list);
              for (let k = 0; k < list.length; k++) {
                assetSlots.set(lo + k, list[k]);
                state.selectedAssetIds.add(list[k].id);
              }
              refreshAssetGridState();
            }
          } catch (_) {}
        }
        return;
      } else if (ev.ctrlKey || ev.metaKey) {
        if (state.selectedAssetIds.has(a.id)) state.selectedAssetIds.delete(a.id);
        else state.selectedAssetIds.add(a.id);
        state.lastSelectedAssetId = a.id;
        state.lastSelectedAssetIdx = idx;
      } else {
        if (state.selectedAssetIds.has(a.id) && state.selectedAssetIds.size === 1) {
          state.selectedAssetIds.clear();
          state.lastSelectedAssetId = null;
          state.lastSelectedAssetIdx = null;
        } else {
          state.selectedAssetIds.clear();
          state.selectedAssetIds.add(a.id);
          state.lastSelectedAssetId = a.id;
          state.lastSelectedAssetIdx = idx;
        }
      }
      refreshAssetGridState();
    });
    card.addEventListener("dblclick", () => {
      const c = viewportCenterWorld();
      placeAssetOnBoard(a, c.x, c.y);
    });
    return card;
  }

  function resetVirtualAssetGrid(restoreScrollTop = 0) {
    const usedIds = new Set(state.board.items.map((it) => it.asset_id));
    if (state.assetFilterMode === "unused") state.unusedSig = [...usedIds].sort().join(",");
    updateAssetBulkBar();
    for (const card of renderedAssetCards.values()) cleanupAssetCard(card);
    renderedAssetCards.clear();
    el.assetGrid.innerHTML = "";
    assetSpacerEl = null;

    if (!state.assetsMatched) {
      el.assetGrid.innerHTML = `<div class="asset-empty">${
        state.assetsTotal === 0 ? "Henüz görsel yok." :
        state.assetFilterMode === "unused" ? "Tüm görseller panoya eklenmiş." : "Sonuç bulunamadı."
      }</div>`;
      if (el.assetScrollbar) el.assetScrollbar.classList.add("hidden");
      return;
    }

    assetSpacerEl = document.createElement("div");
    assetSpacerEl.className = "asset-virtual-spacer";
    el.assetGrid.appendChild(assetSpacerEl);
    libLayoutDirty = true;
    const m = computeVirtualAssetMetrics();
    libCols = m.cols; libCardW = m.cardW; libTotalRows = m.totalRows;
    assetSpacerEl.style.height = `${m.totalH}px`;
    if (restoreScrollTop > 0) {
      el.assetGrid.scrollTop = Math.min(restoreScrollTop, Math.max(0, m.totalH - el.assetGrid.clientHeight));
    }
    renderVirtualAssets(true);
  }

  function syncVirtualAssetLayout(fromDrawerResize = false) {
    if (!assetSpacerEl || !state.assetsMatched) return;
    const oldCols = libCols;
    const m = computeVirtualAssetMetrics();
    const colsChanged = m.cols !== oldCols;
    const widthChanged = Math.abs(m.cardW - libCardW) > 0.25;
    if (!colsChanged && !widthChanged && !libLayoutDirty) {
      updateAssetScrollbar();
      return;
    }
    const anchor = fromDrawerResize && drawerResizeOp ? drawerResizeOp.anchorIdx : getTopVisibleAssetIndex();
    libCols = m.cols;
    libCardW = m.cardW;
    libTotalRows = m.totalRows;
    libLayoutDirty = false;
    assetSpacerEl.style.height = `${m.totalH}px`;
    if (colsChanged) {
      const targetRow = Math.floor(anchor / libCols);
      const maxSt = Math.max(0, m.totalH - el.assetGrid.clientHeight);
      el.assetGrid.scrollTop = Math.max(0, Math.min(maxSt, targetRow * LIB_STRIDE));
    }
    renderVirtualAssets(true);
  }

  function renderVirtualAssets(forceUpdate = false) {
    if (!assetSpacerEl || !state.assetsMatched) {
      updateAssetScrollbar();
      return;
    }
    const m = computeVirtualAssetMetrics();
    if (m.cols !== libCols || Math.abs(m.cardW - libCardW) > 0.25 || m.totalRows !== libTotalRows) {
      libCols = m.cols;
      libCardW = m.cardW;
      libTotalRows = m.totalRows;
      assetSpacerEl.style.height = `${m.totalH}px`;
      forceUpdate = true;
    }
    const { startIdx, endIdx } = getVisibleAssetRange();
    const usedIds = new Set(state.board.items.map((it) => it.asset_id));

    for (const [slotIdx, card] of renderedAssetCards) {
      if (slotIdx < startIdx || slotIdx > endIdx) {
        cleanupAssetCard(card);
        renderedAssetCards.delete(slotIdx);
      }
    }

    const frag = document.createDocumentFragment();
    let needsFetch = false;
    for (let idx = startIdx; idx <= endIdx; idx++) {
      const a = assetSlots.get(idx);
      let card = renderedAssetCards.get(idx);
      if (a) {
        if (!card || card.dataset.assetId !== a.id) {
          if (card) cleanupAssetCard(card);
          card = createVirtualAssetCard(a, idx, usedIds);
          positionVirtualCard(card, idx, libCols, libCardW);
          renderedAssetCards.set(idx, card);
          frag.appendChild(card);
        } else if (forceUpdate) {
          positionVirtualCard(card, idx, libCols, libCardW);
        }
      } else {
        needsFetch = true;
        if (!card || card.dataset.assetId !== "") {
          if (card) cleanupAssetCard(card);
          card = document.createElement("div");
          card.className = "asset-card asset-skeleton";
          card.dataset.assetId = "";
          card.dataset.slotIdx = String(idx);
          positionVirtualCard(card, idx, libCols, libCardW);
          renderedAssetCards.set(idx, card);
          frag.appendChild(card);
        } else if (forceUpdate) {
          positionVirtualCard(card, idx, libCols, libCardW);
        }
      }
    }
    if (frag.childNodes.length) assetSpacerEl.appendChild(frag);
    updateAssetScrollbar();
    if (needsFetch) {
      scheduleVisibleAssetPages(libThumbDrag || drawerResizeOp ? 45 : 0);
    }
  }

  // Cards in the virtual viewport only reflect state that can change without a reload: selection & "on board".
  function refreshAssetGridState() {
    const used = new Set(state.board.items.map((it) => it.asset_id));
    for (const card of renderedAssetCards.values()) {
      const id = card.dataset.assetId;
      if (!id) continue;
      card.classList.toggle("selected", state.selectedAssetIds.has(id));
      const badge = card.querySelector(".asset-onboard-badge");
      if (used.has(id) && !badge) {
        const d = document.createElement("div");
        d.className = "asset-onboard-badge"; d.title = "Panoda mevcut"; d.innerHTML = ICO.check;
        card.insertBefore(d, card.querySelector(".asset-card-overlay"));
      } else if (!used.has(id) && badge) badge.remove();
    }
    updateAssetBulkBar();
    if (state.assetFilterMode === "unused") {
      const sig = [...used].sort().join(",");
      if (state.unusedSig !== undefined && state.unusedSig !== sig) restartAssetList(400);
      state.unusedSig = sig;
    }
  }

  function updateAssetBulkBar() {
    el.assetCountBadge.textContent = String(state.assetsMatched);
    if (state.selectedAssetIds.size > 0) {
      el.assetBulkBar.classList.remove("hidden");
      el.assetSelCount.textContent = `${state.selectedAssetIds.size} seçili`;
    } else {
      el.assetBulkBar.classList.add("hidden");
    }
  }

  // Custom Virtual Scrollbar pointer drag + click-to-jump (guaranteed >= 60px thumb, zero jump!)
  if (el.assetScrollbar && el.assetScrollThumb) {
    const applyThumbDrag = (clientY) => {
      if (!libThumbDrag) return;
      const trackRect = el.assetScrollbar.getBoundingClientRect();
      const thumbH = el.assetScrollThumb.offsetHeight || LIB_MIN_THUMB_H;
      const maxThumbTop = Math.max(1, trackRect.height - thumbH);
      const maxScroll = Math.max(0, el.assetGrid.scrollHeight - el.assetGrid.clientHeight);
      const thumbTop = Math.max(0, Math.min(maxThumbTop, clientY - trackRect.top - libThumbDrag.grabOffsetY));
      el.assetGrid.scrollTop = Math.round((thumbTop / maxThumbTop) * maxScroll);
      updateAssetScrollbar();
    };
    el.assetScrollbar.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      const thumbRect = el.assetScrollThumb.getBoundingClientRect();
      const onThumb = e.clientY >= thumbRect.top && e.clientY <= thumbRect.bottom;
      const grabOffsetY = onThumb ? (e.clientY - thumbRect.top) : (thumbRect.height / 2);
      libThumbDrag = { pointerId: e.pointerId, grabOffsetY };
      el.assetScrollbar.classList.add("dragging", "sb-active");
      if (el.assetScrollTip) el.assetScrollTip.classList.remove("hidden");
      try { el.assetScrollbar.setPointerCapture(e.pointerId); } catch (_) {}
      applyThumbDrag(e.clientY);
    });
    el.assetScrollbar.addEventListener("pointermove", (e) => {
      if (!libThumbDrag) return;
      e.preventDefault();
      applyThumbDrag(e.clientY);
    });
    const finishThumbDrag = (e) => {
      if (!libThumbDrag) return;
      const pid = libThumbDrag.pointerId;
      libThumbDrag = null;
      el.assetScrollbar.classList.remove("dragging");
      if (el.assetScrollTip) el.assetScrollTip.classList.add("hidden");
      try { el.assetScrollbar.releasePointerCapture(pid); } catch (_) {}
      scheduleVisibleAssetPages(0);
      flushPendingBoardSync();
    };
    el.assetScrollbar.addEventListener("pointerup", finishThumbDrag);
    el.assetScrollbar.addEventListener("pointercancel", finishThumbDrag);
  }

  // =========================================================================
  // VERTICAL RIGHT-CLICK CONTEXT MENU FOR EVERYTHING (#6!)
  // (No auto-popup toolbar on normal select — clean canvas for dragging!)
  // =========================================================================
  function hideContextMenu() { el.contextMenu.classList.add("hidden"); }

  function placeContextMenu(x, y) {
    const menu = el.contextMenu;
    menu.classList.remove("hidden");
    const mw = menu.offsetWidth || 240;
    const mh = menu.offsetHeight || 260;
    menu.style.left = `${Math.max(10, Math.min(window.innerWidth - mw - 12, x))}px`;
    menu.style.top = `${Math.max(10, Math.min(window.innerHeight - mh - 12, y))}px`;
  }

  function showContextMenuForTarget(x, y, target) {
    const menu = el.contextMenu;
    menu.innerHTML = "";

    const addHead = (text) => {
      const h = document.createElement("div");
      h.className = "ctx-head";
      h.textContent = text;
      menu.appendChild(h);
    };
    const addSep = () => {
      const s = document.createElement("div");
      s.className = "ctx-sep";
      menu.appendChild(s);
    };
    const addBtn = (ico, label, fn, { active = false, danger = false, hint = "", cls = "" } = {}) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `ctx-btn ${active ? "active" : ""} ${danger ? "danger" : ""} ${cls}`;
      b.innerHTML = `${ico}<span>${escapeHtml(label)}</span>${hint ? `<kbd class="ctx-hint">${hint}</kbd>` : ""}`;
      b.onclick = () => { hideContextMenu(); fn(); };
      menu.appendChild(b);
    };

    // Like / dislike: two small thumb buttons side by side. Pressing the active one again removes the mark.
    const addFeedbackButtons = (ids) => {
      const its = state.board.items.filter((k) => ids.includes(k.id));
      const all = (v) => its.length > 0 && its.every((k) => fbOf(k) === v);
      const row = document.createElement("div");
      row.className = "ctx-fb-pair";
      const mk = (ico, title, value, cls) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = `ctx-fb-btn2 ${cls}${all(value) ? " active" : ""}`;
        b.title = title;
        b.setAttribute("aria-label", title);
        b.innerHTML = ico;
        b.onclick = () => { hideContextMenu(); toggleFeedback(ids, value); };
        row.appendChild(b);
      };
      mk(ICO.thumbUp, "Beğen (J)", "approve", "up");
      mk(ICO.thumbDown, "Beğenme (K)", "reject", "down");
      menu.appendChild(row);
    };

    // Sideways flyout submenu with hover bridge + grace timer so moving mouse sideways never drops it (#2)
    const addMoveSubmenu = (itemIds) => {
      const wrap = document.createElement("div");
      wrap.className = "ctx-submenu-anchor";
      const trig = document.createElement("button");
      trig.type = "button";
      trig.className = "ctx-btn ctx-submenu-trigger";
      trig.innerHTML = `<span class="ctx-submenu-trigger-left">${ICO.folder}<span>Çerçeveye Taşı</span></span>${ICO.chevR}`;
      trig.onclick = (ev) => { ev.stopPropagation(); wrap.classList.toggle("open"); };

      const sub = document.createElement("div");
      sub.className = "ctx-submenu";
      if (x + 480 > window.innerWidth) sub.classList.add("open-left");

      const scroll = document.createElement("div");
      scroll.className = "ctx-submenu-scroll";
      attachHoverScrollbar(scroll);

      if (!state.board.frames.length) {
        const emp = document.createElement("div");
        emp.className = "muted";
        emp.style.padding = "8px 10px";
        emp.textContent = "Çerçeve yok";
        scroll.appendChild(emp);
      } else {
        for (const f of state.board.frames) {
          const cnt = state.board.items.filter((k) => itemInsideFrame(k, f)).length;
          const fb = document.createElement("button");
          fb.type = "button";
          fb.className = "ctx-btn";
          fb.innerHTML = `
            <span class="ctx-sub-dot" style="background:${f.color || "#4ea8de"}"></span>
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1">${escapeHtml(f.title)}</span>
            <span class="item-count" style="margin-left:6px;font-size:11px;color:var(--text-dim)">${cnt}</span>
          `;
          fb.onclick = (ev) => {
            ev.stopPropagation();
            hideContextMenu();
            moveItemsToFrame(itemIds, f.id);
          };
          scroll.appendChild(fb);
        }
      }
      sub.appendChild(scroll);

      let closeTimer = null;
      const openSub = () => { clearTimeout(closeTimer); wrap.classList.add("open"); };
      const scheduleClose = () => {
        clearTimeout(closeTimer);
        closeTimer = setTimeout(() => wrap.classList.remove("open"), 200);
      };
      wrap.addEventListener("mouseenter", openSub);
      wrap.addEventListener("mouseleave", scheduleClose);
      sub.addEventListener("mouseenter", openSub);
      sub.addEventListener("mouseleave", scheduleClose);

      wrap.appendChild(trig);
      wrap.appendChild(sub);
      menu.appendChild(wrap);
    };

    const itemEl = target.closest && target.closest(".canvas-item");
    const noteEl = target.closest && target.closest(".canvas-note");
    const frameHeadEl = target.closest && target.closest(".frame-floating-head");
    const frameEl = target.closest && target.closest(".canvas-frame");

    // A) Image(s) Right-Click
    if (itemEl) {
      const id = itemEl.dataset.itemId;
      if (!state.selectedItemIds.has(id)) {
        clearSelection();
        state.selectedItemIds.add(id);
        updateSelectionDomClasses();
      }

      // A1) Multi-select Images
      if (state.selectedItemIds.size > 1) {
        addHead(`${state.selectedItemIds.size} Görsel Seçili`);
        addFeedbackButtons(Array.from(state.selectedItemIds));
        addSep();
        addMoveSubmenu(Array.from(state.selectedItemIds));
        addBtn(ICO.grid, "Diz (Boyutları Koru)", () => packSelectedItems());
        addSep();
        addBtn(ICO.matchW, "Genişlik Eşitle", () => normalizeSelectedSize("w"));
        addBtn(ICO.matchH, "Yükseklik Eşitle", () => normalizeSelectedSize("h"));
        addBtn(ICO.alignL, "Sola Hizala", () => alignSelected("left"));
        addBtn(ICO.alignT, "Üste Hizala", () => alignSelected("top"));
        addSep();
        addBtn(ICO.trash, "Panodan Kaldır", () => confirmDeleteSelected(), { danger: true });
        placeContextMenu(x, y);
        return;
      }

      // A2) Single Image
      const it = state.board.items.find((k) => k.id === id);
      const asset = it && state.assetsById[it.asset_id];
      if (!it || !asset) return;

      addFeedbackButtons([it.id]);
      addSep();
      addMoveSubmenu([it.id]);
      addBtn(it.is_primary ? ICO.starFill : ICO.star, it.is_primary ? "Ana Referansı Kaldır" : "Ana Referans Yap", () => {
        it.is_primary = !it.is_primary; renderItems(); renderBoardStats(); scheduleSave("Ana referans güncellendi");
      }, { active: it.is_primary });
      addBtn(ICO.edit, "Not Ekle / Düzenle", () => openImageNoteModal(it.id));

      addSep();

      // Layer (Z) Numeric Stepper
      const zRow = document.createElement("div");
      zRow.className = "ctx-row";
      const curZ = Number.isFinite(it.z) ? it.z : 1;
      zRow.innerHTML = `
        <span class="ctx-lbl">Katman (Layer)</span>
        <div class="layer-stepper">
          <button id="ctxZDec" class="icon-btn-sm" type="button" style="background:var(--surface-2)">−</button>
          <input id="ctxZInp" type="number" value="${curZ}" />
          <button id="ctxZInc" class="icon-btn-sm" type="button" style="background:var(--surface-2)">＋</button>
          <div style="flex:1"></div>
          <button id="ctxZBack" class="btn-xs btn-subtle" type="button">Arka</button>
          <button id="ctxZFront" class="btn-xs btn-subtle" type="button">Ön</button>
        </div>
      `;
      zRow.onclick = (ev) => ev.stopPropagation();
      menu.appendChild(zRow);

      const setLayer = (val) => {
        const nv = parseInt(val, 10);
        if (!Number.isFinite(nv)) return;
        it.z = nv;
        zRow.querySelector("#ctxZInp").value = nv;
        renderItems();
        scheduleSave(`Katman -> ${nv}`);
      };
      zRow.querySelector("#ctxZDec").onclick = () => setLayer((it.z || 0) - 1);
      zRow.querySelector("#ctxZInc").onclick = () => setLayer((it.z || 0) + 1);
      zRow.querySelector("#ctxZInp").onchange = (ev) => setLayer(ev.target.value);
      zRow.querySelector("#ctxZBack").onclick = () => setLayer(Math.min(0, minZ() - 1));
      zRow.querySelector("#ctxZFront").onclick = () => setLayer(maxZ() + 1);

      // Opacity Slider
      const opRow = document.createElement("div");
      opRow.className = "ctx-row";
      opRow.innerHTML = `
        <span class="ctx-lbl">Opaklık (<span id="ctxOpVal">${Math.round((it.opacity ?? 1) * 100)}</span>%)</span>
        <input id="ctxOpSlider" type="range" min="0.15" max="1" step="0.05" value="${it.opacity ?? 1}" />
      `;
      opRow.onclick = (ev) => ev.stopPropagation();
      opRow.querySelector("#ctxOpSlider").oninput = (ev) => {
        it.opacity = parseFloat(ev.target.value);
        opRow.querySelector("#ctxOpVal").textContent = Math.round(it.opacity * 100);
        renderItems();
        scheduleSave("Opaklık güncellendi");
      };
      menu.appendChild(opRow);

      addSep();
      addBtn(ICO.gray, "Gri Ton", () => { it.grayscale = !it.grayscale; renderItems(); scheduleSave("Görsel filtresi"); }, { active: it.grayscale });
      addBtn(ICO.flip, "Yatay Çevir", () => { it.flip_x = !it.flip_x; renderItems(); scheduleSave("Görsel çevrildi"); }, { active: it.flip_x });
      addBtn(ICO.zoom, "Tam Ekran İncele", () => openLightboxForCanvasItem(it.id));
      if (asset.source_url) {
        addBtn(ICO.ext, "Kaynak Bağlantı", () => openExternalUrl(asset.source_url));
      }
      addSep();
      addBtn(ICO.trash, "Panodan Kaldır", () => confirmDeleteSelected(), { danger: true });
      placeContextMenu(x, y);
      return;
    }

    // B) Sticky Note Right-Click (Unified Palette + Confirm Picker! #5)
    if (noteEl) {
      const nid = noteEl.dataset.noteId;
      const n = state.board.notes.find((k) => k.id === nid);
      if (!n) return;
      clearSelection();
      state.selectedNoteId = nid;
      updateSelectionDomClasses();

      addHead("Yapışkan Not");
      const cRow = document.createElement("div");
      cRow.className = "ctx-row";
      cRow.onclick = (ev) => ev.stopPropagation();
      menu.appendChild(cRow);

      renderColorPalette(cRow, n.color || SHARED_COLORS[0], (hex) => {
        n.color = hex;
        renderNotes();
        scheduleSave("Not rengi değişti");
      });

      addSep();
      addBtn(ICO.edit, "Metni Düzenle", () => startInlineNoteEdit(n.id));
      addBtn(ICO.trash, "Notu Sil", () => confirmDeleteSelected(), { danger: true });
      placeContextMenu(x, y);
      return;
    }

    // C) Frame Right-Click (ANYWHERE inside the frame or on its header! #1)
    if (frameHeadEl || frameEl) {
      const fid = (frameHeadEl && frameHeadEl.dataset.frameDrag) || frameEl.dataset.frameId;
      const f = state.board.frames.find((k) => k.id === fid);
      if (!f) return;
      clearSelection();
      state.selectedFrameId = fid;
      updateSelectionDomClasses();

      const wPos = screenToWorld(x, y);
      addHead(f.title);
      addBtn(ICO.edit, "Ayarlar / Düzenle", () => openFrameModal(f.id));
      addBtn(ICO.grid, "İçindekileri Diz", () => packFrame(f.id));
      addBtn(ICO.png, "PNG İndir", () => exportPng(f.id));
      addBtn(ICO.fit, "Çerçeveye Odaklan", () => focusFrame(f.id));
      addSep();
      addBtn(ICO.trash, "Çerçeveyi Sil", () => confirmDeleteSelected(), { danger: true });
      placeContextMenu(x, y);
      return;
    }

    const arrEl = target.closest && (target.closest(".arrow-hit") || target.closest(".arrow-label-group"));
    if (arrEl) {
      const aid = arrEl.dataset.arrowId;
      const arr = state.board.arrows.find((a) => a.id === aid);
      if (arr) {
        addHead("Bağlantı Oku");
        const curStyle = arr.style || "curve";
        addBtn(ICO.edit, "Eğri (Varsayılan)", () => { arr.style = "curve"; renderArrows(); scheduleSave("Ok stili: eğri"); }, { active: curStyle === "curve" });
        addBtn(ICO.edit, "Kırıklı (Dirsek)", () => { arr.style = "elbow"; renderArrows(); scheduleSave("Ok stili: kırıklı"); }, { active: curStyle === "elbow" });
        addBtn(ICO.edit, "Düz Çizgi", () => { arr.style = "straight"; renderArrows(); scheduleSave("Ok stili: düz"); }, { active: curStyle === "straight" });
        addSep();
        addBtn(ICO.trash, "Oku Sil", () => {
          state.board.arrows = state.board.arrows.filter((a) => a.id !== aid);
          renderArrows();
          scheduleSave("Ok silindi");
        }, { danger: true });
        placeContextMenu(x, y);
        return;
      }
    }

    // D) Empty Canvas Right-Click
    const wPos = screenToWorld(x, y);
    addBtn(ICO.plus, "Buraya Çerçeve Ekle", () => addFrameAt(wPos.x, wPos.y));
    addBtn(ICO.edit, "Buraya Not Ekle", () => addNoteAt(wPos.x, wPos.y));
    addSep();
    addBtn(ICO.fit, "Tüm Panoyu Sığdır", () => fitAll());
    placeContextMenu(x, y);
  }

  // --- IMAGE NOTE MODAL (Auto-saves on close/Esc/backdrop! #1) ---
  function openImageNoteModal(itemId) {
    const it = state.board.items.find((x) => x.id === itemId);
    if (!it) return;
    state.imageNoteModalItemId = itemId;
    el.inmTextarea.value = it.note || "";
    el.imageNoteModal.classList.remove("hidden");
    setTimeout(() => el.inmTextarea.focus(), 30);
  }
  function closeAndSaveImageNoteModal() {
    if (el.imageNoteModal.classList.contains("hidden")) return;
    const it = state.board.items.find((x) => x.id === state.imageNoteModalItemId);
    el.imageNoteModal.classList.add("hidden");
    if (!it) return;
    const next = el.inmTextarea.value.trim();
    if ((it.note || "") !== next) {
      it.note = next;
      renderItems();
      scheduleSave("Görsel notu güncellendi", true);
    }
  }
  el.inmSaveBtn.onclick = () => closeAndSaveImageNoteModal();

  // --- FRAME SETTINGS MODAL (Live updates + Auto-saves on close/Esc/backdrop! #1) ---
  let frameModalDirty = false;
  function openFrameModal(frameId) {
    const f = state.board.frames.find((x) => x.id === frameId);
    if (!f) return;
    state.frameModalId = f.id;
    state.frameModalColor = f.color || SHARED_COLORS[0];
    frameModalDirty = false;
    el.fmTitleInput.value = f.title || "";
    el.fmSubInput.value = f.subtitle || "";
    const alpha = f.bg_opacity != null ? f.bg_opacity : 0;
    el.fmBgOpacityInput.value = String(alpha);
    el.fmBgOpacityVal.textContent = String(Math.round(alpha * 100));
    renderColorPalette(el.fmColorGrid, state.frameModalColor, (hex) => {
      state.frameModalColor = hex;
      f.color = hex;
      frameModalDirty = true;
      renderFrames();
      renderFrameJumpList();
    });
    el.frameModal.classList.remove("hidden");
    setTimeout(() => el.fmTitleInput.focus(), 30);
  }

  el.fmTitleInput.oninput = () => {
    const f = state.board.frames.find((x) => x.id === state.frameModalId);
    if (!f) return;
    f.title = el.fmTitleInput.value.trim() || f.title;
    frameModalDirty = true;
    renderFrames();
    renderFrameJumpList();
  };
  el.fmSubInput.oninput = () => {
    const f = state.board.frames.find((x) => x.id === state.frameModalId);
    if (!f) return;
    f.subtitle = el.fmSubInput.value.trim();
    frameModalDirty = true;
    renderFrames();
  };
  el.fmBgOpacityInput.oninput = () => {
    const val = parseFloat(el.fmBgOpacityInput.value);
    el.fmBgOpacityVal.textContent = String(Math.round(val * 100));
    const f = state.board.frames.find((x) => x.id === state.frameModalId);
    if (!f) return;
    f.bg_opacity = val;
    frameModalDirty = true;
    renderFrames();
  };

  function closeAndSaveFrameModal() {
    if (el.frameModal.classList.contains("hidden")) return;
    const f = state.board.frames.find((x) => x.id === state.frameModalId);
    el.frameModal.classList.add("hidden");
    if (!f) return;
    const nextTitle = el.fmTitleInput.value.trim() || f.title;
    const nextSub = el.fmSubInput.value.trim();
    const nextOp = parseFloat(el.fmBgOpacityInput.value);
    if (frameModalDirty || f.title !== nextTitle || (f.subtitle || "") !== nextSub || f.color !== state.frameModalColor || (f.bg_opacity ?? 0) !== nextOp) {
      f.title = nextTitle;
      f.subtitle = nextSub;
      f.color = state.frameModalColor;
      f.bg_opacity = nextOp;
      frameModalDirty = false;
      renderAll();
      scheduleSave(`Çerçeve güncellendi: ${f.title}`, true);
    }
  }
  el.fmSaveBtn.onclick = () => closeAndSaveFrameModal();
  el.fmDeleteBtn.onclick = async () => {
    const f = state.board.frames.find((x) => x.id === state.frameModalId);
    if (!f) return;
    // No confirmation, same as the context menu: Ctrl+Z restores it.
    el.frameModal.classList.add("hidden");
    state.board.frames = state.board.frames.filter((x) => x.id !== f.id);
    state.board.arrows = state.board.arrows.filter((a) => a.from !== f.id && a.to !== f.id);
    clearSelection();
    renderAll();
    scheduleSave(`Çerçeve silindi: ${f.title}`, true);
  };

  // --- EXPORT FOLDERS: NATIVE WINDOWS / BROWSER FOLDER PICKER (#4) ---
  function openExportFoldersModal() {
    closeTopPopovers();
    if (state.exportDirHandle) {
      el.exportDirInput.value = `📁 ${state.exportDirHandle.name}`;
    } else {
      const saved = localStorage.getItem("refboard_export_dir") || state.defaultExportDir || "";
      el.exportDirInput.value = saved;
    }
    el.exportFolderModal.classList.remove("hidden");
  }

  el.exportDirInput.addEventListener("input", () => {
    // If user types a manual path, switch back from handle to path string
    state.exportDirHandle = null;
  });

  window.__refboardOnFolderPicked = (chosen) => {
    if (chosen) {
      state.exportDirHandle = null;
      el.exportDirInput.value = chosen;
      localStorage.setItem("refboard_export_dir", chosen);
    }
  };

  el.btnBrowseExportDir.onclick = async () => {
    // 1) Native C# WebView2 host (RefBoard.exe): opens directly in current folder, ZERO browser warnings!
    if (window.chrome && window.chrome.webview && typeof window.chrome.webview.postMessage === "function") {
      window.chrome.webview.postMessage("pick_folder:" + el.exportDirInput.value.trim());
      return;
    }
    // 2) pywebview fallback
    if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.pick_folder === "function") {
      try {
        const chosen = await window.pywebview.api.pick_folder(el.exportDirInput.value.trim());
        if (chosen) window.__refboardOnFolderPicked(chosen);
      } catch (err) {
        toast(err.message || "Klasör seçilemedi", "error");
      }
      return;
    }
    // 3) Standard browser fallback (Edge/Chrome/Brave)
    if (typeof window.showDirectoryPicker === "function") {
      try {
        const opts = { id: "refboard-export", mode: "readwrite" };
        if (state.exportDirHandle) opts.startIn = state.exportDirHandle;
        const handle = await window.showDirectoryPicker(opts);
        state.exportDirHandle = handle;
        el.exportDirInput.value = `📁 ${handle.name}`;
      } catch (err) {
        if (err && err.name !== "AbortError") toast(err.message, "error");
      }
      return;
    }
    // Fallback for browsers without showDirectoryPicker
    el.btnBrowseExportDir.disabled = true;
    try {
      const res = await api("/api/pick-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ initial_dir: el.exportDirInput.value.trim() }),
      });
      if (res.path) {
        state.exportDirHandle = null;
        el.exportDirInput.value = res.path;
        localStorage.setItem("refboard_export_dir", res.path);
      }
    } catch (err) {
      toast(err.message, "error");
    } finally {
      el.btnBrowseExportDir.disabled = false;
    }
  };

  async function writeExportBundleToHandle(rootHandle, bundle) {
    const projDir = await rootHandle.getDirectoryHandle(bundle.root_folder, { create: true });
    for (const f of bundle.files || []) {
      const parts = f.path.split("/").filter(Boolean);
      const fileName = parts.pop();
      let dir = projDir;
      for (const seg of parts) dir = await dir.getDirectoryHandle(seg, { create: true });
      const fh = await dir.getFileHandle(fileName, { create: true });
      const writable = await fh.createWritable();
      if (f.text != null) {
        await writable.write(f.text);
      } else if (f.url) {
        const resp = await fetch(f.url);
        const blob = await resp.blob();
        await writable.write(blob);
      }
      await writable.close();
    }
  }

  el.btnConfirmExportFolders.onclick = async () => {
    if (!state.activeProjectId) return;
    el.exportFolderModal.classList.add("hidden");
    if (state.isDirty) await saveBoardNow();
    toast("Klasörler oluşturuluyor…", "info", 3000);
    try {
      if (state.exportDirHandle) {
        const bundle = await api(`/api/projects/${state.activeProjectId}/export/bundle`);
        await writeExportBundleToHandle(state.exportDirHandle, bundle);
        toast(`Dışa aktarıldı: ${state.exportDirHandle.name}\\${bundle.root_folder}`, "success", 5000);
        return;
      }
      const targetDir = el.exportDirInput.value.trim();
      if (targetDir) localStorage.setItem("refboard_export_dir", targetDir);
      const res = await api(`/api/projects/${state.activeProjectId}/export/folders`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_dir: targetDir }),
      });
      toast(`Dışa aktarıldı: ${res.export_path}`, "success", 5000);
    } catch (err) {
      toast(err.message, "error");
    }
  };

  // --- HISTORY & BACKUPS MODAL (#8: Clean Cool Blue, Clear Action Buttons!) ---
  async function openHistoryModal() {
    closeTopPopovers();
    el.historyModal.classList.remove("hidden");
    el.tabHistory.classList.add("active");
    el.tabBackups.classList.remove("active");
    el.historyList.classList.remove("hidden");
    el.backupsList.classList.add("hidden");
    await refreshHistoryAndBackups();
  }

  async function refreshHistoryAndBackups() {
    if (!state.activeProjectId) return;
    const [hRes, bRes] = await Promise.all([
      api(`/api/projects/${state.activeProjectId}/history?limit=40`),
      api(`/api/projects/${state.activeProjectId}/backups`),
    ]);

    el.historyList.innerHTML = "";
    const entries = (hRes.entries || []).slice().reverse();
    if (!entries.length) {
      el.historyList.innerHTML = `<div class="muted" style="padding:20px;text-align:center">Henüz kayıtlı işlem yok.</div>`;
    } else {
      for (const e of entries) {
        const row = document.createElement("div");
        row.className = `hist-row ${e.is_current ? "current" : ""}`;
        const tStr = (e.ts || "").replace("T", " ").slice(0, 19);
        row.innerHTML = `
          <div class="hist-info">
            <div class="hist-title">${escapeHtml(e.summary || e.action)}</div>
            <div class="hist-meta">
              <span class="actor-badge ${e.actor !== "user" && e.actor !== "system" ? "agent" : ""}">${escapeHtml(actorName(e.actor))}</span>
              <span>#${e.index} · ${tStr}</span>
            </div>
          </div>
          ${e.is_current
            ? `<span class="hist-active-pill">Aktif</span>`
            : `<button class="hist-action-btn" type="button">Geri Dön</button>`}
        `;
        const btn = row.querySelector("button");
        if (btn) {
          btn.onclick = async () => {
            const r = await api(`/api/projects/${state.activeProjectId}/history/${e.index}/restore`, { method: "POST" });
            state.board = r.board;
            markServerBoard(r.rev);
            clearSelection();
            renderAll();
            await refreshHistoryAndBackups();
            toast(`#${e.index} durumuna dönüldü`, "success");
          };
        }
        el.historyList.appendChild(row);
      }
    }

    el.backupsList.innerHTML = "";
    const bks = bRes.backups || [];
    if (!bks.length) {
      el.backupsList.innerHTML = `<div class="muted" style="padding:20px;text-align:center">Henüz yedek alınmamış.</div>`;
    } else {
      for (const b of bks) {
        const row = document.createElement("div");
        row.className = "hist-row";
        row.innerHTML = `
          <div class="hist-info">
            <div class="hist-title">${escapeHtml(b.label)}</div>
            <div class="hist-meta">
              <span class="actor-badge ${b.actor !== "user" ? "agent" : ""}">${escapeHtml(actorName(b.actor))}</span>
              <span>${b.item_count} görsel · ${(b.ts || "").replace("T", " ").slice(0, 19)}</span>
            </div>
          </div>
          <button class="hist-action-btn" type="button">Geri Yükle</button>
        `;
        row.querySelector("button").onclick = async () => {
          const ok = await showConfirm({
            title: "Yedeği Geri Yükle",
            message: `"${b.label}" yedeğine dönmek istediğine emin misin? (Mevcut halin geçmişte saklanır.)`,
            okText: "Geri Yükle",
            danger: false,
          });
          if (!ok) return;
          const r = await api(`/api/projects/${state.activeProjectId}/backups/${b.id}/restore`, { method: "POST" });
          state.board = r.board;
          markServerBoard(r.rev);
          clearSelection();
          renderAll();
          el.historyModal.classList.add("hidden");
          toast("Yedek geri yüklendi", "success");
        };
        el.backupsList.appendChild(row);
      }
    }
  }

  el.tabHistory.onclick = () => {
    el.tabHistory.classList.add("active"); el.tabBackups.classList.remove("active");
    el.historyList.classList.remove("hidden"); el.backupsList.classList.add("hidden");
  };
  el.tabBackups.onclick = () => {
    el.tabBackups.classList.add("active"); el.tabHistory.classList.remove("active");
    el.backupsList.classList.remove("hidden"); el.historyList.classList.add("hidden");
  };
  el.btnCreateBackup.onclick = async () => {
    if (state.isDirty) await saveBoardNow();
    const label = el.backupLabelInput.value.trim();
    await api(`/api/projects/${state.activeProjectId}/backups`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label, actor: "user" }),
    });
    el.backupLabelInput.value = "";
    await refreshHistoryAndBackups();
    el.tabBackups.click();
    toast("Yedek alındı", "success");
  };

  // --- BOARD OPERATIONS ---
  function clearSelection() {
    state.selectedItemIds.clear();
    state.selectedNoteIds.clear();
    state.selectedFrameIds.clear();
    state.selectedFrameId = null;
    state.selectedNoteId = null;
    scheduleSelectionSync();
  }

  function placeAssetOnBoard(asset, wx, wy, selectNew = true) {
    takeAssets([asset]);
    const targetW = 280;
    const ratio = asset.width && asset.height ? asset.height / asset.width : 1;
    const w = targetW;
    const h = Math.max(80, Math.min(520, Math.round(targetW * ratio)));
    const item = {
      id: uid("itm"), asset_id: asset.id,
      x: Math.round(wx - w / 2), y: Math.round(wy - h / 2), w, h,
      z: maxZ() + 1, is_primary: false, grayscale: false, flip_x: false, opacity: 1, note: "",
    };
    state.board.items.push(item);
    if (selectNew) { clearSelection(); state.selectedItemIds.add(item.id); }
    renderAll();
    scheduleSave("Görsel eklendi");
    return item;
  }

  function placeAssetsGrid(assets, startX, startY, cols = 6) {
    if (!assets.length) return;
    takeAssets(assets);
    const cellW = 260, gap = 22;
    let x = startX, y = startY, rowMaxH = 0, col = 0;
    clearSelection();
    for (const a of assets) {
      const ratio = a.width && a.height ? a.height / a.width : 1;
      const w = cellW, h = Math.max(90, Math.min(440, Math.round(cellW * ratio)));
      const it = {
        id: uid("itm"), asset_id: a.id, x: Math.round(x), y: Math.round(y), w, h, z: maxZ() + 1,
        is_primary: false, grayscale: false, flip_x: false, opacity: 1, note: "",
      };
      state.board.items.push(it);
      state.selectedItemIds.add(it.id);
      rowMaxH = Math.max(rowMaxH, h);
      col++;
      if (col >= cols) { col = 0; x = startX; y += rowMaxH + gap + 24; rowMaxH = 0; }
      else x += cellW + gap;
    }
    renderAll();
    scheduleSave(`${assets.length} görsel eklendi`);
  }

  function packItemsInBox(items, originX, originY, maxRowWidth, gap = 20) {
    if (!items.length) return { height: 0, width: 0 };
    items.sort((a, b) => (a.is_primary === b.is_primary ? 0 : a.is_primary ? -1 : 1) || (a.y - b.y) || (a.x - b.x));
    let x = originX, y = originY, rowMaxH = 0, rowHasCaption = false, usedMaxW = 0, inRow = 0;
    for (const it of items) {
      const w = Math.max(40, Math.round(it.w));
      const h = Math.max(40, Math.round(it.h));
      if (inRow > 0 && x + w > originX + maxRowWidth + 4) {
        x = originX;
        y += rowMaxH + gap + (rowHasCaption ? 30 : 0);
        rowMaxH = 0; rowHasCaption = false; inRow = 0;
      }
      it.x = Math.round(x);
      it.y = Math.round(y);
      x += w + gap;
      usedMaxW = Math.max(usedMaxW, x - originX - gap);
      rowMaxH = Math.max(rowMaxH, h);
      if (it.note && it.note.trim()) rowHasCaption = true;
      inRow++;
    }
    return { height: y + rowMaxH + (rowHasCaption ? 30 : 0) - originY, width: usedMaxW };
  }

  function packFrame(frameId) {
    const f = state.board.frames.find((x) => x.id === frameId);
    if (!f) return;
    const inside = state.board.items.filter((it) => itemInsideFrame(it, f));
    if (!inside.length) { toast("Bu çerçevede görsel yok.", "info"); return; }
    const padX = 24, topOffset = f.subtitle ? 56 : 24;
    const res = packItemsInBox(inside, f.x + padX, f.y + topOffset, Math.max(260, f.w - padX * 2), 20);
    if (topOffset + res.height + 36 > f.h) f.h = Math.round(topOffset + res.height + 42);
    if (res.width + padX * 2 > f.w) f.w = Math.round(res.width + padX * 2);
    renderAll();
    scheduleSave(`Çerçeve dizildi: ${f.title}`);
    toast(`${f.title} düzenlendi`, "success", 1600);
  }

  function packSelectedItems() {
    if (state.selectedItemIds.size < 2) {
      if (state.selectedFrameId) packFrame(state.selectedFrameId);
      else toast("Dizmek için en az 2 görsel veya 1 çerçeve seç.", "info");
      return;
    }
    const items = state.board.items.filter((x) => state.selectedItemIds.has(x.id));
    const minX = Math.min(...items.map((x) => x.x));
    const minY = Math.min(...items.map((x) => x.y));
    const avgW = items.reduce((s, x) => s + x.w, 0) / items.length;
    const cols = Math.min(5, Math.max(2, Math.ceil(Math.sqrt(items.length))));
    packItemsInBox(items, minX, minY, cols * (avgW + 20), 20);
    renderAll();
    scheduleSave("Seçili görseller dizildi");
  }

  function moveItemsToFrame(itemIds, frameId) {
    const f = state.board.frames.find((x) => x.id === frameId);
    if (!f || !itemIds.length) return;
    for (const id of itemIds) {
      const it = state.board.items.find((x) => x.id === id);
      if (it) { it.x = f.x + 32; it.y = f.y + 64; }
    }
    packFrame(frameId);
    focusFrame(frameId);
  }

  function normalizeSelectedSize(axis) {
    const items = state.board.items.filter((x) => state.selectedItemIds.has(x.id));
    if (items.length < 2) return;
    const avg = items.reduce((acc, it) => acc + it[axis], 0) / items.length;
    for (const it of items) {
      const ratio = it.h / it.w;
      if (axis === "w") { it.w = Math.round(avg); it.h = Math.round(avg * ratio); }
      else { it.h = Math.round(avg); it.w = Math.round(avg / ratio); }
    }
    renderAll();
    scheduleSave("Boyutlar eşitlendi");
  }

  function alignSelected(mode) {
    const items = state.board.items.filter((x) => state.selectedItemIds.has(x.id));
    if (items.length < 2) return;
    const gap = 18;
    if (mode === "left") {
      // Align left edge AND distribute vertically without overlap (#3)
      const minX = Math.min(...items.map((x) => x.x));
      let curY = Math.min(...items.map((x) => x.y));
      items.sort((a, b) => (a.y - b.y) || (a.x - b.x));
      for (const it of items) {
        it.x = Math.round(minX);
        it.y = Math.round(curY);
        curY += Math.round(it.h) + gap + (it.note && it.note.trim() ? 28 : 0);
      }
    } else if (mode === "top") {
      // Align top edge AND distribute horizontally without overlap (#3)
      let curX = Math.min(...items.map((x) => x.x));
      const minY = Math.min(...items.map((x) => x.y));
      items.sort((a, b) => (a.x - b.x) || (a.y - b.y));
      for (const it of items) {
        it.x = Math.round(curX);
        it.y = Math.round(minY);
        curX += Math.round(it.w) + gap;
      }
    }
    renderAll();
    scheduleSave("Görseller hizalandı");
  }

  function confirmDeleteSelected() {
    const itemCnt = state.selectedItemIds.size;
    const noteIds = new Set(state.selectedNoteIds);
    if (state.selectedNoteId) noteIds.add(state.selectedNoteId);
    const frameIds = new Set(state.selectedFrameIds);
    if (state.selectedFrameId) frameIds.add(state.selectedFrameId);
    const noteCnt = noteIds.size;
    const frameCnt = frameIds.size;
    if (!(itemCnt + noteCnt + frameCnt)) return;

    const parts = [];
    if (itemCnt) parts.push(`${itemCnt} görsel`);
    if (noteCnt) parts.push(`${noteCnt} not`);
    if (frameCnt) parts.push(`${frameCnt} çerçeve`);

    if (itemCnt) state.board.items = state.board.items.filter((x) => !state.selectedItemIds.has(x.id));
    if (noteCnt) state.board.notes = state.board.notes.filter((x) => !noteIds.has(x.id));
    if (frameCnt) {
      state.board.frames = state.board.frames.filter((x) => !frameIds.has(x.id));
      state.board.arrows = state.board.arrows.filter((a) => !frameIds.has(a.from) && !frameIds.has(a.to));
    }
    clearSelection();
    renderAll();
    scheduleSave(`Silindi: ${parts.join(", ")}`, true);
    toast(`Silindi: ${parts.join(", ")}`, "info", 1800);
  }

  function fitBounds(minX, minY, maxX, maxY, pad = 70) {
    const rect = el.viewport.getBoundingClientRect();
    const leftSafe = el.leftDrawerWrap.classList.contains("collapsed") ? 40 : getDrawerWidth() + 30;
    const availW = Math.max(200, rect.width - leftSafe - pad);
    const availH = Math.max(200, rect.height - 160);
    const w = Math.max(100, maxX - minX);
    const h = Math.max(100, maxY - minY);
    const zoom = Math.min(1.5, Math.max(0.08, Math.min(availW / w, availH / h)));
    state.board.viewport.zoom = zoom;
    state.board.viewport.x = Math.round(leftSafe + availW / 2 - (minX + w / 2) * zoom);
    state.board.viewport.y = Math.round(78 + availH / 2 - (minY + h / 2) * zoom);
    applyViewportTransform();
    syncBoardMedia();
  }

  function fitAll() {
    const objs = [...state.board.frames, ...state.board.items, ...state.board.notes];
    if (!objs.length) { state.board.viewport = { x: 320, y: 100, zoom: 0.7 }; applyViewportTransform(); return; }
    const minX = Math.min(...objs.map((o) => o.x));
    const minY = Math.min(...objs.map((o) => o.y - 50));
    const maxX = Math.max(...objs.map((o) => o.x + o.w));
    const maxY = Math.max(...objs.map((o) => o.y + o.h));
    fitBounds(minX, minY, maxX, maxY, 55);
  }

  function focusFrame(frameId) {
    const f = state.board.frames.find((x) => x.id === frameId);
    if (!f) return;
    fitBounds(f.x, f.y - 54, f.x + f.w, f.y + f.h, 75);
  }

  // --- STICKY NOTE INLINE EDITING (Crisp vector contenteditable, no color box, draggable border! #2) ---
  function finishInlineNoteEdit() {
    if (!state.editingNoteId) return;
    const noteEl = el.notesLayer.querySelector(`[data-note-id="${state.editingNoteId}"]`);
    const content = noteEl && noteEl.querySelector(".note-content");
    const n = state.board.notes.find((x) => x.id === state.editingNoteId);
    if (content && n) {
      const newText = (content.innerText || "").replace(/\r\n/g, "\n").replace(/\n$/, "");
      const changed = n.text !== newText;
      n.text = newText;
      state.editingNoteId = null;
      renderNotes();
      if (changed) scheduleSave("Not güncellendi");
    } else {
      state.editingNoteId = null;
      renderNotes();
    }
    flushPendingBoardSync();
  }

  function startInlineNoteEdit(nid) {
    if (state.editingNoteId === nid) return;
    finishInlineNoteEdit();
    const n = state.board.notes.find((x) => x.id === nid);
    const noteEl = el.notesLayer.querySelector(`[data-note-id="${nid}"]`);
    if (!n || !noteEl) return;
    const content = noteEl.querySelector(".note-content");
    if (!content) return;
    state.editingNoteId = nid;
    noteEl.classList.add("editing");
    content.contentEditable = "true";
    content.spellcheck = false;
    content.textContent = n.text || "";
    content.onpaste = (ev) => {
      ev.preventDefault();
      const txt = (ev.clipboardData || window.clipboardData).getData("text/plain");
      document.execCommand("insertText", false, txt);
    };
    content.focus();
    // Place caret at end
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(content);
    range.collapse(false);
    sel.removeAllRanges();
    sel.addRange(range);
  }

  function updateSelectionDomClasses() {
    el.itemsLayer.querySelectorAll(".canvas-item").forEach((d) => {
      d.classList.toggle("selected", state.selectedItemIds.has(d.dataset.itemId));
    });
    el.framesLayer.querySelectorAll(".canvas-frame").forEach((d) => {
      const fid = d.dataset.frameId;
      d.classList.toggle("selected", state.selectedFrameId === fid || state.selectedFrameIds.has(fid));
    });
    el.notesLayer.querySelectorAll(".canvas-note").forEach((d) => {
      const nid = d.dataset.noteId;
      d.classList.toggle("selected", state.selectedNoteId === nid || state.selectedNoteIds.has(nid));
    });
    scheduleSelectionSync();
  }

  // Capture-phase click outside context menu ALWAYS closes it (even on stopPropagation buttons! #2)
  window.addEventListener("mousedown", (e) => {
    if (!el.contextMenu.classList.contains("hidden") && !e.target.closest("#contextMenu")) {
      hideContextMenu();
    }
    if (!state.editingNoteId) return;
    const noteCard = e.target.closest && e.target.closest(".canvas-note");
    if (!noteCard || noteCard.dataset.noteId !== state.editingNoteId) {
      finishInlineNoteEdit();
    }
  }, true);

  // Alt held while resizing: the grabbed corner stays fixed and the opposite corner moves
  // (default: the opposite corner stays fixed).
  function anchorToGrabbedCorner(res, orig, handle) {
    if (handle.includes("e")) res.x = Math.round(orig.x + orig.w - res.w);
    if (handle.includes("w")) res.x = orig.x;
    if (handle.includes("s")) res.y = Math.round(orig.y + orig.h - res.h);
    if (handle.includes("n")) res.y = orig.y;
    return res;
  }

  function computeResize(orig, handle, dx, dy, e, minW, minH) {
    const res = computeAspectResize(orig, handle, dx, dy, e.shiftKey, minW, minH);
    return e.altKey ? anchorToGrabbedCorner(res, orig, handle) : res;
  }

  function computeAspectResize(orig, handle, dx, dy, freeForm, minW, minH) {
    const aspect = orig.h / orig.w;
    let nw = orig.w, nh = orig.h, nx = orig.x, ny = orig.y;
    if (handle.includes("e")) nw = Math.max(minW, orig.w + dx);
    if (handle.includes("w")) { nw = Math.max(minW, orig.w - dx); nx = orig.x + (orig.w - nw); }
    if (freeForm) {
      if (handle.includes("s")) nh = Math.max(minH, orig.h + dy);
      if (handle.includes("n")) { nh = Math.max(minH, orig.h - dy); ny = orig.y + (orig.h - nh); }
    } else {
      nh = Math.max(minH, Math.round(nw * aspect));
      if (nh === minH && nw * aspect < minH) {
        nw = Math.max(minW, Math.round(minH / aspect));
        if (handle.includes("w")) nx = orig.x + (orig.w - nw);
      }
      if (handle.includes("n")) ny = orig.y + (orig.h - nh);
    }
    return { x: Math.round(nx), y: Math.round(ny), w: Math.round(nw), h: Math.round(nh) };
  }

  // --- CANVAS INTERACTION ---
  let dragOp = null;
  let dragFrame = 0, dragEvent = null;

  function dragNode(layer, key, id) {
    return layer.querySelector(`[data-${key}-id="${CSS.escape(id)}"]`);
  }

  function positionCanvasNode(dom, box, resize = false) {
    if (!dom) return;
    dom.style.left = `${box.x}px`;
    dom.style.top = `${box.y}px`;
    if (resize) { dom.style.width = `${box.w}px`; dom.style.height = `${box.h}px`; }
  }

  el.viewport.addEventListener("wheel", (e) => {
    e.preventDefault();
    if (dragOp?.type === "pan" && dragOp.button === 1 && !(e.buttons & 4)) {
      cancelPan();
    }
    if (e.buttons & 4) {
      if (dragOp?.type === "pan") flushDragMove();
      return;
    }
    if (dragOp?.type === "pan") flushDragMove();
    const rect = el.viewport.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const vp = state.board.viewport;
    const oldZoom = vp.zoom;
    const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
    const newZoom = Math.min(8.0, Math.max(0.07, oldZoom * factor));
    vp.x = mx - ((mx - vp.x) / oldZoom) * newZoom;
    vp.y = my - ((my - vp.y) / oldZoom) * newZoom;
    vp.zoom = newZoom;
    if (dragOp?.type === "pan") dragOp.moved = true;
    noteCanvasMotion();
    queueViewportTransform();
  }, { passive: false });

  // Prevent native browser context menu everywhere (including sticky notes while editing! #1)
  document.addEventListener("contextmenu", (e) => {
    if (e.target.closest("input, textarea")) return;
    e.preventDefault();
  });

  el.viewport.addEventListener("mousedown", async (e) => {
    hideContextMenu();
    closeTopPopovers();
    if (!e.target.closest("[contenteditable='true'], input, textarea, select")) {
      el.viewport.focus();
      // Stop the browser from starting a text-selection / native drag under our own
      // mouse-driven drag — that is what flashed the 🚫 cursor near some edges.
      e.preventDefault();
      const sel = window.getSelection && window.getSelection();
      if (sel && sel.rangeCount) sel.removeAllRanges();
    }

    // Keep the original pan when the left button clicks a zoom control.
    if (dragOp?.type === "pan") return;

    // Pan: middle, right, or Space + left
    if (e.button === 1 || e.button === 2 || (e.button === 0 && state.spaceDown)) {
      dragOp = {
        type: "pan", button: e.button,
        startX: e.clientX, startY: e.clientY,
        lastX: e.clientX, lastY: e.clientY,
        pixelRatio: window.devicePixelRatio, eventPixelRatio: window.devicePixelRatio,
        moved: false, target: e.target,
      };
      el.viewport.classList.add("panning");
      return;
    }

    if (e.button !== 0) return;

    // Miro Magnetic Connector Port Drag (#3!)
    const portEl = e.target.closest(".connect-port");
    if (portEl) {
      const fromId = portEl.dataset.frameId;
      const f = state.board.frames.find((x) => x.id === fromId);
      if (!f) return;
      const ports = getFramePorts(f);
      const p = ports[portEl.dataset.port] || ports.e;
      const curW = screenToWorld(e.clientX, e.clientY);
      state.connecting = { fromId, startX: p.x, startY: p.y, curX: curW.x, curY: curW.y, hoverTargetId: null, hoverPort: null };
      el.viewport.classList.add("connecting-arrows");
      dragOp = { type: "connect-arrow" };
      renderFrames();
      renderArrows();
      return;
    }

    // Arrow click -> Edit label or delete
    const arrowHit = e.target.closest("[data-arrow-id]");
    if (arrowHit) {
      const aid = arrowHit.dataset.arrowId;
      const arr = state.board.arrows.find((x) => x.id === aid);
      if (!arr) return;
      const res = await showPrompt({
        title: "Bağlantı Etiketi",
        value: arr.label || "",
        placeholder: "Örn: merdiven, gümüş kapı…",
        okText: "Kaydet",
        extraDeleteText: "Bağlantıyı Sil",
      });
      if (res.action === "delete") {
        state.board.arrows = state.board.arrows.filter((x) => x.id !== aid);
        renderArrows();
        scheduleSave("Bağlantı silindi", true);
      } else if (res.action === "ok") {
        arr.label = res.value.trim();
        renderArrows();
        scheduleSave("Bağlantı güncellendi", true);
      }
      return;
    }

    // Frame 3-dot button -> opens centered Frame Settings Modal
    const moreBtn = e.target.closest("[data-frame-more]");
    if (moreBtn) {
      const fid = moreBtn.dataset.frameMore;
      clearSelection();
      state.selectedFrameId = fid;
      renderAll();
      openFrameModal(fid);
      return;
    }

    // Resize Handles (Images, Notes, Frames — aspect-locked by default, Shift = free!)
    const irh = e.target.closest("[data-item-resize]");
    if (irh) {
      const it = state.board.items.find((x) => x.id === irh.dataset.itemId);
      if (!it) return;
      dragOp = { type: "resize-item", handle: irh.dataset.itemResize, item: it, dom: irh.closest(".canvas-item"), startW: screenToWorld(e.clientX, e.clientY), orig: { x: it.x, y: it.y, w: it.w, h: it.h } };
      return;
    }
    const nrh = e.target.closest("[data-note-resize]");
    if (nrh) {
      const n = state.board.notes.find((x) => x.id === nrh.dataset.noteId);
      if (!n) return;
      dragOp = { type: "resize-note", handle: nrh.dataset.noteResize, note: n, dom: nrh.closest(".canvas-note"), startW: screenToWorld(e.clientX, e.clientY), orig: { x: n.x, y: n.y, w: n.w, h: n.h } };
      return;
    }
    const frh = e.target.closest("[data-frame-resize]");
    if (frh) {
      const f = state.board.frames.find((x) => x.id === frh.dataset.frameId);
      if (!f) return;
      const childItems = state.board.items
        .filter((it) => itemInsideFrame(it, f))
        .map((it) => ({ it, dom: dragNode(el.itemsLayer, "item", it.id), x: it.x, y: it.y, w: it.w, h: it.h }));
      const childNotes = state.board.notes
        .filter((n) => itemInsideFrame(n, f))
        .map((n) => ({ n, dom: dragNode(el.notesLayer, "note", n.id), x: n.x, y: n.y, w: n.w, h: n.h }));
      dragOp = {
        type: "resize-frame",
        handle: frh.dataset.frameResize,
        frame: f,
        dom: frh.closest(".canvas-frame"),
        startW: screenToWorld(e.clientX, e.clientY),
        orig: { x: f.x, y: f.y, w: f.w, h: f.h },
        childItems,
        childNotes,
      };
      return;
    }

    function buildSelectionDragOp(clientX, clientY) {
      const selFrameIds = new Set(state.selectedFrameIds);
      if (state.selectedFrameId) selFrameIds.add(state.selectedFrameId);
      const selFrames = state.board.frames.filter((f) => selFrameIds.has(f.id));

      const itemIds = new Set(state.selectedItemIds);
      const noteIds = new Set(state.selectedNoteIds);
      if (state.selectedNoteId) noteIds.add(state.selectedNoteId);

      // Include children of any selected frames (without duplicates)
      for (const f of selFrames) {
        for (const it of state.board.items) if (itemInsideFrame(it, f)) itemIds.add(it.id);
        for (const n of state.board.notes) if (itemInsideFrame(n, f)) noteIds.add(n.id);
      }

      const frames = selFrames.map((f) => ({ box: f, dom: dragNode(el.framesLayer, "frame", f.id), x: f.x, y: f.y }));
      const items = state.board.items.filter((it) => itemIds.has(it.id)).map((it) => ({ box: it, dom: dragNode(el.itemsLayer, "item", it.id), x: it.x, y: it.y }));
      const notes = state.board.notes.filter((n) => noteIds.has(n.id)).map((n) => ({ box: n, dom: dragNode(el.notesLayer, "note", n.id), x: n.x, y: n.y }));
      return {
        type: "move-selection",
        startW: screenToWorld(clientX, clientY),
        moved: false,
        nodes: [...frames, ...items, ...notes],
        hasFrames: frames.length > 0,
      };
    }

    // Canvas Item Drag (supports Shift/Ctrl multi-select alongside notes & frames! #1)
    const itemEl = e.target.closest(".canvas-item");
    if (itemEl) {
      const id = itemEl.dataset.itemId;
      if (e.shiftKey || e.ctrlKey || e.metaKey) {
        if (state.selectedItemIds.has(id)) state.selectedItemIds.delete(id);
        else state.selectedItemIds.add(id);
      } else if (!state.selectedItemIds.has(id)) {
        clearSelection();
        state.selectedItemIds.add(id);
      }
      updateSelectionDomClasses();
      dragOp = buildSelectionDragOp(e.clientX, e.clientY);
      return;
    }

    // Note Drag (supports Shift/Ctrl multi-select + dragging outer border while editing! #1 & #2)
    const noteEl = e.target.closest(".canvas-note");
    if (noteEl) {
      const nid = noteEl.dataset.noteId;
      if (state.editingNoteId === nid && e.target.closest(".note-content")) return;
      const n = state.board.notes.find((x) => x.id === nid);
      if (!n) return;
      if (e.shiftKey || e.ctrlKey || e.metaKey) {
        if (state.selectedNoteId) { state.selectedNoteIds.add(state.selectedNoteId); state.selectedNoteId = null; }
        if (state.selectedNoteIds.has(nid)) state.selectedNoteIds.delete(nid);
        else state.selectedNoteIds.add(nid);
      } else if (!state.selectedNoteIds.has(nid) && state.selectedNoteId !== nid) {
        clearSelection();
        state.selectedNoteId = nid;
        state.selectedNoteIds.add(nid);
      }
      updateSelectionDomClasses();
      dragOp = buildSelectionDragOp(e.clientX, e.clientY);
      return;
    }

    // Frame Floating Header Drag (supports Shift/Ctrl multi-select alongside items & notes! #1)
    const fHdr = e.target.closest("[data-frame-drag]");
    if (fHdr) {
      const fid = fHdr.dataset.frameDrag;
      const f = state.board.frames.find((x) => x.id === fid);
      if (!f) return;
      if (e.shiftKey || e.ctrlKey || e.metaKey) {
        if (state.selectedFrameId) { state.selectedFrameIds.add(state.selectedFrameId); state.selectedFrameId = null; }
        if (state.selectedFrameIds.has(fid)) state.selectedFrameIds.delete(fid);
        else state.selectedFrameIds.add(fid);
      } else if (!state.selectedFrameIds.has(fid) && state.selectedFrameId !== fid) {
        clearSelection();
        state.selectedFrameId = fid;
        state.selectedFrameIds.add(fid);
      }
      updateSelectionDomClasses();
      dragOp = buildSelectionDragOp(e.clientX, e.clientY);
      return;
    }

    // Empty canvas -> Marquee
    if (!e.shiftKey) clearSelection();
    updateSelectionDomClasses();
    dragOp = { type: "marquee", startX: e.clientX, startY: e.clientY, startW: screenToWorld(e.clientX, e.clientY) };
  });

  window.addEventListener("mousemove", (e) => {
    state.lastMouseClient = { x: e.clientX, y: e.clientY };
    if (!dragOp && !drawerResizeOp) return;
    if (dragOp?.type === "pan") {
      const mask = [1, 4, 2][dragOp.button];
      if (!(e.buttons & mask)) {
        cancelPan();
        return;
      }
      dragOp.eventPixelRatio = window.devicePixelRatio;
    }
    dragEvent = e;
    if (!dragFrame) dragFrame = requestAnimationFrame(flushDragMove);
  });

  function flushDragMove() {
    if (dragFrame) cancelAnimationFrame(dragFrame);
    dragFrame = 0;
    const e = dragEvent;
    dragEvent = null;
    if (!e) return;
    // Sidebar width resize (#10)
    if (drawerResizeOp) {
      setDrawerWidth(drawerResizeOp.startW + (e.clientX - drawerResizeOp.startX));
      return;
    }
    if (!dragOp) return;
    noteCanvasMotion();

    if (dragOp.type === "pan") {
      const op = dragOp;
      // A page zoom changes client coordinates. Start the next delta in that coordinate space.
      if (op.pixelRatio !== op.eventPixelRatio) {
        op.pixelRatio = op.eventPixelRatio;
        op.startX = op.lastX = e.clientX;
        op.startY = op.lastY = e.clientY;
        return;
      }
      if (Math.hypot(e.clientX - op.startX, e.clientY - op.startY) > 4) op.moved = true;
      state.board.viewport.x += e.clientX - op.lastX;
      state.board.viewport.y += e.clientY - op.lastY;
      op.lastX = e.clientX;
      op.lastY = e.clientY;
      applyViewportTransform();
      return;
    }

    const curW = screenToWorld(e.clientX, e.clientY);

    // FIX #3: Magnetic port snapping to nearest port on ANY OTHER frame (never self!)
    if (dragOp.type === "connect-arrow" && state.connecting) {
      const snapRadius = 150 / Math.max(0.25, state.board.viewport.zoom);
      let bestFrame = null;
      let bestPortName = null;
      let bestPt = null;
      let bestDist = Infinity;

      for (const f of state.board.frames) {
        if (f.id === state.connecting.fromId) continue; // Never snap/connect to self!
        const ports = getFramePorts(f);
        const insideFrame = curW.x >= f.x - 40 && curW.x <= f.x + f.w + 40 && curW.y >= f.y - 40 && curW.y <= f.y + f.h + 40;
        for (const [pname, pt] of Object.entries(ports)) {
          const dist = Math.hypot(curW.x - pt.x, curW.y - pt.y);
          if ((dist <= snapRadius || insideFrame) && dist < bestDist) {
            bestDist = dist;
            bestFrame = f;
            bestPortName = pname;
            bestPt = pt;
          }
        }
      }

      const prevTarget = state.connecting.hoverTargetId;
      const prevPort = state.connecting.hoverPort;
      if (bestFrame && bestPt) {
        state.connecting.hoverTargetId = bestFrame.id;
        state.connecting.hoverPort = bestPortName;
        // Magnetically lock arrow endpoint directly onto the target port!
        state.connecting.curX = bestPt.x;
        state.connecting.curY = bestPt.y;
      } else {
        state.connecting.hoverTargetId = null;
        state.connecting.hoverPort = null;
        state.connecting.curX = curW.x;
        state.connecting.curY = curW.y;
      }

      if (prevTarget !== state.connecting.hoverTargetId || prevPort !== state.connecting.hoverPort) {
        renderFrames();
      }
      renderArrows();
      return;
    }

    const dx = curW.x - dragOp.startW.x, dy = curW.y - dragOp.startW.y;

    if (dragOp.type === "move-selection") {
      if (!dragOp.moved && Math.hypot(dx, dy) > 2) dragOp.moved = true;
      if (!dragOp.moved) return;
      for (const node of dragOp.nodes) {
        node.box.x = Math.round(node.x + dx);
        node.box.y = Math.round(node.y + dy);
        if (node.dom) node.dom.style.transform = `translate(${node.box.x - node.x}px, ${node.box.y - node.y}px)`;
      }
      if (dragOp.hasFrames) renderArrows();
      return;
    }

    if (dragOp.type === "resize-item") {
      const res = computeResize(dragOp.orig, dragOp.handle, dx, dy, e, 50, 50);
      Object.assign(dragOp.item, res);
      positionCanvasNode(dragOp.dom, res, true);
      return;
    }

    if (dragOp.type === "resize-frame") {
      const res = computeResize(dragOp.orig, dragOp.handle, dx, dy, e, 180, 140);
      Object.assign(dragOp.frame, res);
      // Scale contents proportionally with the frame (hold Alt to resize only the frame border)
      if (!e.altKey && dragOp.orig.w > 0 && dragOp.orig.h > 0) {
        const sx = res.w / dragOp.orig.w;
        const sy = res.h / dragOp.orig.h;
        const s = Math.min(sx, sy);
        for (const c of dragOp.childItems || []) {
          c.it.x = Math.round(res.x + (c.x - dragOp.orig.x) * sx);
          c.it.y = Math.round(res.y + (c.y - dragOp.orig.y) * sy);
          c.it.w = Math.max(32, Math.round(c.w * s));
          c.it.h = Math.max(32, Math.round(c.h * s));
          positionCanvasNode(c.dom, c.it, true);
        }
        for (const c of dragOp.childNotes || []) {
          c.n.x = Math.round(res.x + (c.x - dragOp.orig.x) * sx);
          c.n.y = Math.round(res.y + (c.y - dragOp.orig.y) * sy);
          c.n.w = Math.max(80, Math.round(c.w * s));
          c.n.h = Math.max(50, Math.round(c.h * s));
          positionCanvasNode(c.dom, c.n, true);
        }
      }
      positionCanvasNode(dragOp.dom, res, true);
      renderArrows();
      return;
    }

    if (dragOp.type === "resize-note") {
      const res = computeResize(dragOp.orig, dragOp.handle, dx, dy, e, 140, 90);
      Object.assign(dragOp.note, res);
      positionCanvasNode(dragOp.dom, res, true);
      return;
    }

    if (dragOp.type === "move-frame") {
      if (!dragOp.moved && Math.hypot(dx, dy) > 2) dragOp.moved = true;
      if (!dragOp.moved) return;
      dragOp.frame.x = Math.round(dragOp.origX + dx);
      dragOp.frame.y = Math.round(dragOp.origY + dy);
      for (const c of dragOp.childItems) { c.it.x = Math.round(c.x + dx); c.it.y = Math.round(c.y + dy); }
      for (const c of dragOp.childNotes) { c.n.x = Math.round(c.x + dx); c.n.y = Math.round(c.y + dy); }
      renderFrames(); renderItems(); renderNotes(); renderArrows();
      return;
    }

    if (dragOp.type === "move-note") {
      if (!dragOp.moved && Math.hypot(dx, dy) > 2) dragOp.moved = true;
      if (!dragOp.moved) return;
      dragOp.note.x = Math.round(dragOp.origX + dx);
      dragOp.note.y = Math.round(dragOp.origY + dy);
      const dom = el.notesLayer.querySelector(`[data-note-id="${dragOp.note.id}"]`);
      if (dom) {
        dom.style.left = `${dragOp.note.x}px`;
        dom.style.top = `${dragOp.note.y}px`;
      }
      return;
    }

    if (dragOp.type === "marquee") {
      const left = Math.min(dragOp.startX, e.clientX), top = Math.min(dragOp.startY, e.clientY);
      const width = Math.abs(e.clientX - dragOp.startX), height = Math.abs(e.clientY - dragOp.startY);
      el.marqueeBox.classList.remove("hidden");
      el.marqueeBox.style.left = `${left}px`; el.marqueeBox.style.top = `${top}px`;
      el.marqueeBox.style.width = `${width}px`; el.marqueeBox.style.height = `${height}px`;

      const w1 = screenToWorld(left, top), w2 = screenToWorld(left + width, top + height);
      state.selectedItemIds.clear();
      state.selectedNoteIds.clear();
      state.selectedFrameIds.clear();
      state.selectedFrameId = null;
      state.selectedNoteId = null;
      for (const it of state.board.items) {
        if (it.x + it.w >= w1.x && it.x <= w2.x && it.y + it.h >= w1.y && it.y <= w2.y) {
          state.selectedItemIds.add(it.id);
        }
      }
      for (const n of state.board.notes) {
        if (n.x + n.w >= w1.x && n.x <= w2.x && n.y + n.h >= w1.y && n.y <= w2.y) {
          state.selectedNoteIds.add(n.id);
        }
      }
      for (const f of state.board.frames) {
        if (f.x + f.w >= w1.x && f.x <= w2.x && f.y + f.h >= w1.y && f.y <= w2.y) {
          state.selectedFrameIds.add(f.id);
        }
      }
      updateSelectionDomClasses();
    }
  }

  window.addEventListener("mouseup", (e) => {
    flushDragMove();
    if (drawerResizeOp) {
      endDrawerResize();
      return;
    }
    if (!dragOp) return;
    if (dragOp.type === "pan" && e.button !== dragOp.button) return;
    const op = dragOp;
    dragOp = null;
    el.viewport.classList.remove("panning");
    scheduleCanvasIdle();
    if (!canvasMoving) flushPendingBoardSync();

    if (op.type === "connect-arrow") {
      const conn = state.connecting;
      state.connecting = null;
      el.viewport.classList.remove("connecting-arrows");
      if (conn && conn.hoverTargetId && conn.hoverTargetId !== conn.fromId) {
        const exists = state.board.arrows.some((a) => a.from === conn.fromId && a.to === conn.hoverTargetId);
        if (!exists) {
          state.board.arrows.push({ id: uid("arr"), from: conn.fromId, to: conn.hoverTargetId, label: "" });
          scheduleSave("Çerçeveler bağlandı", true);
          toast("Bağlantı oluşturuldu (etiket için oka tıkla)", "success", 2200);
        }
      }
      renderFrames(); renderArrows();
      return;
    }

    if (op.type === "pan") {
      // Right-click without drag -> Vertical stacked Context Menu for whatever was clicked! (#6!)
      if (op.button === 2 && !op.moved) {
        showContextMenuForTarget(e.clientX, e.clientY, op.target);
      }
      return;
    }

    if (op.type === "marquee") {
      el.marqueeBox.classList.add("hidden");
      return;
    }

    if (op.moved || op.type.startsWith("resize")) {
      if (op.type === "move-selection") {
        for (const node of op.nodes) {
          positionCanvasNode(node.dom, node.box);
          if (node.dom) node.dom.style.transform = "";
        }
      }
      if (op.hasFrames || op.type === "resize-frame") { renderFrames(); renderFrameJumpList(); }
      let what = "Boyut değişti";
      if (op.type === "resize-item") what = "Görsel yeniden boyutlandı";
      else if (op.type === "resize-note") what = "Not yeniden boyutlandı";
      else if (op.type === "resize-frame") what = "Çerçeve yeniden boyutlandı";
      else if (op.type === "move-selection") {
        const parts = [];
        if (state.selectedItemIds.size) parts.push(`${state.selectedItemIds.size} görsel`);
        const nn = state.selectedNoteIds.size + (state.selectedNoteId ? 1 : 0);
        if (nn) parts.push(`${nn} not`);
        const nf = state.selectedFrameIds.size + (state.selectedFrameId ? 1 : 0);
        if (nf) parts.push(`${nf} çerçeve`);
        what = parts.length ? `${parts.join(", ")} taşındı` : "Taşındı";
      }
      scheduleSave(what);
    }
  });

  function cancelPan() {
    if (dragOp?.type !== "pan") return;
    flushDragMove();
    dragOp = null;
    el.viewport.classList.remove("panning");
    scheduleCanvasIdle();
  }
  window.addEventListener("blur", () => {
    cancelPan();
    endDrawerResize();
  });

  let resizeSettleTimer = null;
  window.addEventListener("resize", () => {
    syncVirtualAssetLayout(false);
    clearTimeout(resizeSettleTimer);
    resizeSettleTimer = setTimeout(() => {
      if (canvasMoving) return;
      scheduleSrcUpgrade();
      syncBoardMedia();
      if (state.board.items.length > CULL_MIN) scheduleCull();
    }, 180);
  });

  el.viewport.addEventListener("dblclick", (e) => {
    const itemEl = e.target.closest(".canvas-item");
    if (itemEl) { openLightboxForCanvasItem(itemEl.dataset.itemId); return; }
    const noteEl = e.target.closest(".canvas-note");
    if (noteEl) { startInlineNoteEdit(noteEl.dataset.noteId); }
  });

  window.addEventListener("click", (e) => {
    if (!e.target.closest("#contextMenu")) hideContextMenu();
    if (!e.target.closest(".popover-anchor")) closeTopPopovers();
  });

  // Auto-hide scrollbars on all panels: visible while hovering/scrolling panel, hides 650ms after leaving (#1)
  const sbTimers = new WeakMap();
  function attachHoverScrollbar(node) {
    if (!node) return;
    const show = () => {
      clearTimeout(sbTimers.get(node));
      node.classList.add("sb-active");
    };
    const hideLater = () => {
      clearTimeout(sbTimers.get(node));
      sbTimers.set(node, setTimeout(() => node.classList.remove("sb-active"), 650));
    };
    node.addEventListener("mouseenter", show);
    node.addEventListener("mouseleave", hideLater);
    node.addEventListener("scroll", () => { show(); if (!node.matches(":hover")) hideLater(); }, { passive: true });
  }
  [el.projectList, el.frameJumpList, el.historyList, el.backupsList].forEach(attachHoverScrollbar);
  // Show BOTH vertical asset-grid scrollbar and horizontal category-row scrollbar whenever cursor is anywhere inside Kütüphane panel
  const leftSidebarEl = $("leftSidebar");
  if (leftSidebarEl) {
    let libSbTimer = null;
    const showLibSb = () => {
      clearTimeout(libSbTimer);
      if (el.assetScrollbar) el.assetScrollbar.classList.add("sb-active");
      if (el.assetFilterRow) el.assetFilterRow.classList.add("sb-active");
    };
    const hideLibSb = () => {
      clearTimeout(libSbTimer);
      libSbTimer = setTimeout(() => {
        if (!libThumbDrag && el.assetScrollbar) el.assetScrollbar.classList.remove("sb-active");
        if (el.assetFilterRow) el.assetFilterRow.classList.remove("sb-active");
      }, 650);
    };
    leftSidebarEl.addEventListener("mouseenter", showLibSb);
    leftSidebarEl.addEventListener("mouseleave", hideLibSb);
    el.assetGrid.addEventListener("scroll", () => { showLibSb(); if (!leftSidebarEl.matches(":hover")) hideLibSb(); }, { passive: true });
    if (el.assetFilterRow) {
      el.assetFilterRow.addEventListener("scroll", () => { showLibSb(); if (!leftSidebarEl.matches(":hover")) hideLibSb(); }, { passive: true });
    }
  }

  // Only library cards may start a native HTML drag. Anything else (selected text, images,
  // SVG) would otherwise hijack a canvas drag and show the 🚫 cursor.
  document.addEventListener("dragstart", (e) => {
    const t = e.target && e.target.nodeType === 1 ? e.target : e.target && e.target.parentElement;
    if (!t || !t.closest(".asset-card")) e.preventDefault();
  });

  // Prevent forbidden (🚫) cursor anywhere in window while dragging from Asset Library (#2)
  document.addEventListener("dragover", (e) => {
    if (!state.draggingAssetPreview) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    el.dropGhost.classList.remove("hidden");
    updateDropGhost(e);
  });

  // --- DRAG & DROP + REAL-SIZE & MULTI-STACK IMAGE PREVIEW (#8 & #9) ---
  let dragDepth = 0;
  function updateDropGhost(e) {
    const p = state.draggingAssetPreview;
    if (!p) {
      el.dropGhost.classList.add("hidden");
      return;
    }
    const z = state.board.viewport.zoom;
    const isMulti = p.count > 1;
    el.dropGhost.classList.toggle("multi", isMulti);

    if (isMulti) {
      const key = `m:${p.count}:${p.thumbs.join("|")}`;
      if (el.dropGhost.dataset.key !== key || !el.dropGhost.innerHTML) {
        el.dropGhost.dataset.key = key;
        const cards = p.thumbs.slice().reverse().map((src, idx, arr) => {
          const depth = arr.length - 1 - idx;
          const ox = depth * 7;
          const oy = depth * -6;
          const rot = depth === 0 ? 0 : (depth % 2 === 1 ? -4 : 4) * depth;
          return `<div class="drop-ghost-stack-card" style="transform:translate(${ox}px,${oy}px) rotate(${rot}deg)"><img src="${src}" alt="" /></div>`;
        }).join("");
        el.dropGhost.innerHTML = `<div class="drop-ghost-stack">${cards}<span class="drop-ghost-count">${p.count}</span></div>`;
      }
      const sw = Math.max(88, Math.min(180, Math.round(p.w * z)));
      const sh = Math.max(88, Math.min(180, Math.round(p.h * z)));
      el.dropGhost.style.width = `${sw}px`;
      el.dropGhost.style.height = `${sh}px`;
    } else {
      const gw = Math.max(24, Math.round(p.w * z));
      const gh = Math.max(24, Math.round(p.h * z));
      if (el.dropGhost.dataset.key !== p.src || !el.dropGhost.innerHTML) {
        el.dropGhost.dataset.key = p.src;
        el.dropGhost.innerHTML = `<img src="${p.src}" alt="" />`;
      }
      el.dropGhost.style.width = `${gw}px`;
      el.dropGhost.style.height = `${gh}px`;
    }
    el.dropGhost.style.left = `${e.clientX}px`;
    el.dropGhost.style.top = `${e.clientY}px`;
  }

  el.viewport.addEventListener("dragenter", (e) => {
    e.preventDefault();
    dragDepth++;
    const isInternal = e.dataTransfer.types.includes("application/x-refboard-assets") && !!state.draggingAssetPreview;
    if (isInternal) {
      el.dropGhost.classList.remove("hidden");
      updateDropGhost(e);
    } else {
      // External OS drag: never show blue dashed box; Windows already renders its own drag card
      el.dropBanner.classList.remove("hidden");
      el.dropGhost.classList.add("hidden");
    }
  });
  el.viewport.addEventListener("dragover", (e) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    if (state.draggingAssetPreview) {
      el.dropGhost.classList.remove("hidden");
      updateDropGhost(e);
    } else {
      el.dropGhost.classList.add("hidden");
    }
  });
  el.viewport.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) {
      el.dropBanner.classList.add("hidden");
      el.dropGhost.classList.add("hidden");
    }
  });
  el.viewport.addEventListener("drop", async (e) => {
    e.preventDefault();
    dragDepth = 0;
    state.draggingAssetPreview = null;
    document.body.classList.remove("asset-dragging");  // the card may be re-rendered before its dragend
    el.dropBanner.classList.add("hidden");
    el.dropGhost.classList.add("hidden");
    el.dropGhost.innerHTML = "";
    delete el.dropGhost.dataset.key;
    const wPos = screenToWorld(e.clientX, e.clientY);

    const assetPayload = e.dataTransfer.getData("application/x-refboard-assets");
    if (assetPayload) {
      try {
        const ids = JSON.parse(assetPayload);
        const list = ids.map((id) => state.assetsById[id]).filter(Boolean);
        if (list.length === 1) placeAssetOnBoard(list[0], wPos.x, wPos.y);
        else if (list.length > 1) placeAssetsGrid(list, wPos.x, wPos.y, Math.min(4, list.length));
        // Clear library multi-selection bar once dragged & dropped onto board (#9)
        if (state.selectedAssetIds.size > 0) {
          state.selectedAssetIds.clear();
          state.lastSelectedAssetId = null;
          state.lastSelectedAssetIdx = null;
          refreshAssetGridState();
        }
      } catch (_) {}
      return;
    }

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0 || (e.dataTransfer.items && e.dataTransfer.items.length > 0)) {
      const handled = await handleExternalDrop(e.dataTransfer, wPos);
      if (handled) return;
    }

    let droppedUrl = (e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "").trim().split("\n")[0];
    if (!droppedUrl || !/^https?:\/\//i.test(droppedUrl)) {
      const htmlData = e.dataTransfer.getData("text/html") || "";
      const pinMatch = htmlData.match(/https?:\/\/[^"'\s<>]*pinterest\.[^"'\s<>]+\/pin\/\d+[^"'\s<>]*/i);
      const imgMatch = htmlData.match(/https?:\/\/i\.pinimg\.com\/[^"'\s<>]+/i);
      const anyImg = htmlData.match(/<img[^>]+src=["']([^"']+)["']/i);
      droppedUrl = (pinMatch && pinMatch[0]) || (imgMatch && imgMatch[0]) || (anyImg && anyImg[1]) || "";
    }
    if (droppedUrl && /^https?:\/\//i.test(droppedUrl)) {
      await handleQuickUrlImport(droppedUrl, wPos);
    }
  });

  // --- DROP ON THE LIBRARY PANEL: add to the library only, nothing is placed on the board ---
  const libPanel = $("leftSidebar");
  let libDepth = 0;
  const isExternalDrag = (e) => !state.draggingAssetPreview &&
    !e.dataTransfer.types.includes("application/x-refboard-assets");
  libPanel.addEventListener("dragenter", (e) => {
    if (!isExternalDrag(e)) return;
    e.preventDefault();
    libDepth++;
    libPanel.classList.add("lib-drop");
  });
  libPanel.addEventListener("dragover", (e) => {
    if (!isExternalDrag(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  });
  libPanel.addEventListener("dragleave", () => {
    libDepth = Math.max(0, libDepth - 1);
    if (!libDepth) libPanel.classList.remove("lib-drop");
  });
  libPanel.addEventListener("drop", async (e) => {
    if (!isExternalDrag(e)) return;
    e.preventDefault();
    libDepth = 0;
    libPanel.classList.remove("lib-drop");
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0 || (e.dataTransfer.items && e.dataTransfer.items.length > 0)) {
      const handled = await handleExternalDrop(e.dataTransfer, null);
      if (handled) return;
    }
    let url = (e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "").trim().split("\n")[0];
    if (!/^https?:\/\//i.test(url)) {
      const html = e.dataTransfer.getData("text/html") || "";
      const m = html.match(/https?:\/\/[^"'\s<>]*pinterest\.[^"'\s<>]+\/pin\/\d+[^"'\s<>]*/i) ||
                html.match(/https?:\/\/i\.pinimg\.com\/[^"'\s<>]+/i);
      const img = html.match(/<img[^>]+src=["']([^"']+)["']/i);
      url = (m && m[0]) || (img && img[1]) || "";
    }
    if (/^https?:\/\//i.test(url)) await handleQuickUrlImport(url, null);
  });

  // --- BOARD CLIPBOARD: Ctrl+C / Ctrl+X / Ctrl+V (#1) ---
  function copySelectionToClipboard(cut = false) {
    const selFrameIds = new Set(state.selectedFrameIds);
    if (state.selectedFrameId) selFrameIds.add(state.selectedFrameId);
    const selFrames = state.board.frames.filter((f) => selFrameIds.has(f.id));

    const itemIds = new Set(state.selectedItemIds);
    const noteIds = new Set(state.selectedNoteIds);
    if (state.selectedNoteId) noteIds.add(state.selectedNoteId);

    for (const f of selFrames) {
      for (const it of state.board.items) if (itemInsideFrame(it, f)) itemIds.add(it.id);
      for (const n of state.board.notes) if (itemInsideFrame(n, f)) noteIds.add(n.id);
    }

    const items = state.board.items.filter((it) => itemIds.has(it.id)).map((x) => ({ ...x }));
    const notes = state.board.notes.filter((n) => noteIds.has(n.id)).map((x) => ({ ...x }));
    const frames = selFrames.map((x) => ({ ...x }));
    const arrows = state.board.arrows
      .filter((a) => selFrameIds.has(a.from) && selFrameIds.has(a.to))
      .map((x) => ({ ...x }));

    const total = items.length + notes.length + frames.length;
    if (!total) return false;

    state.clipboard = { items, notes, frames, arrows };
    try { if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText("").catch(() => {}); } catch (_) {}

    if (cut) {
      if (itemIds.size) state.board.items = state.board.items.filter((x) => !itemIds.has(x.id));
      if (noteIds.size) state.board.notes = state.board.notes.filter((x) => !noteIds.has(x.id));
      if (selFrameIds.size) {
        state.board.frames = state.board.frames.filter((x) => !selFrameIds.has(x.id));
        state.board.arrows = state.board.arrows.filter((a) => !selFrameIds.has(a.from) && !selFrameIds.has(a.to));
      }
      clearSelection();
      renderAll();
      scheduleSave(`${total} öğe kesildi`, true);
      toast(`${total} öğe kesildi`, "info", 1400);
    } else {
      toast(`${total} öğe kopyalandı`, "info", 1400);
    }
    return true;
  }

  function pasteBoardClipboard() {
    if (!state.clipboard) return false;
    const { items, notes, frames, arrows } = state.clipboard;
    const allObjs = [...frames, ...items, ...notes];
    if (!allObjs.length) return false;

    // Paste centered right at the current mouse cursor position (#1)
    const minX = Math.min(...allObjs.map((o) => o.x));
    const minY = Math.min(...allObjs.map((o) => o.y));
    const maxX = Math.max(...allObjs.map((o) => o.x + o.w));
    const maxY = Math.max(...allObjs.map((o) => o.y + o.h));
    const srcCx = (minX + maxX) / 2;
    const srcCy = (minY + maxY) / 2;

    const targetW = state.lastMouseClient
      ? screenToWorld(state.lastMouseClient.x, state.lastMouseClient.y)
      : viewportCenterWorld();
    const dx = targetW.x - srcCx;
    const dy = targetW.y - srcCy;

    const frameIdMap = {};
    clearSelection();
    let curMaxZ = maxZ();

    for (const f of frames) {
      const nid = uid("frame");
      frameIdMap[f.id] = nid;
      const nf = { ...f, id: nid, x: Math.round(f.x + dx), y: Math.round(f.y + dy) };
      state.board.frames.push(nf);
      state.selectedFrameIds.add(nid);
      if (frames.length === 1 && !items.length && !notes.length) state.selectedFrameId = nid;
    }
    for (const a of arrows) {
      if (frameIdMap[a.from] && frameIdMap[a.to]) {
        state.board.arrows.push({ ...a, id: uid("arr"), from: frameIdMap[a.from], to: frameIdMap[a.to] });
      }
    }
    for (const it of items) {
      curMaxZ += 1;
      const nid = uid("itm");
      const nit = { ...it, id: nid, x: Math.round(it.x + dx), y: Math.round(it.y + dy), z: curMaxZ };
      state.board.items.push(nit);
      state.selectedItemIds.add(nid);
    }
    for (const n of notes) {
      const nid = uid("note");
      const nn = { ...n, id: nid, x: Math.round(n.x + dx), y: Math.round(n.y + dy) };
      state.board.notes.push(nn);
      state.selectedNoteIds.add(nid);
      if (notes.length === 1 && !items.length && !frames.length) state.selectedNoteId = nid;
    }

    renderAll();
    const total = items.length + notes.length + frames.length;
    scheduleSave(`${total} öğe yapıştırıldı`, true);
    toast(`${total} öğe yapıştırıldı`, "success", 1400);
    return true;
  }

  window.addEventListener("paste", async (e) => {
    const activeEl = document.activeElement;
    const tag = (activeEl && activeEl.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || (activeEl && activeEl.isContentEditable)) return;
    const cd = e.clipboardData;
    if (cd && cd.files && cd.files.length > 0) {
      e.preventDefault();
      await uploadLocalFiles(cd.files, viewportCenterWorld());
      return;
    }
    const text = (cd && cd.getData("text/plain") || "").trim();
    if (/^https?:\/\//i.test(text)) {
      e.preventDefault();
      await handleQuickUrlImport(text, viewportCenterWorld());
      return;
    }
    if (state.clipboard) {
      e.preventDefault();
      pasteBoardClipboard();
    }
  });

  async function readEntryFiles(entry, topFolder = "", relPrefix = "") {
    if (!entry) return [];
    if (entry.isFile) {
      const file = await new Promise((resolve) => entry.file(resolve, () => resolve(null)));
      if (!file) return [];
      const relPath = relPrefix ? `${relPrefix}/${file.name}` : file.name;
      return [{ file, collection: topFolder, relPath }];
    }
    if (entry.isDirectory) {
      const rootFolder = topFolder || entry.name;
      const nextPrefix = relPrefix ? `${relPrefix}/${entry.name}` : entry.name;
      const reader = entry.createReader();
      const all = [];
      while (true) {
        const batch = await new Promise((resolve) => reader.readEntries(resolve, () => resolve([])));
        if (!batch || !batch.length) break;
        for (const ch of batch) {
          const sub = await readEntryFiles(ch, rootFolder, nextPrefix);
          for (const item of sub) all.push(item);
        }
      }
      return all;
    }
    return [];
  }

  async function importProjectFromFormData(fd) {
    const prev = await fetch("/api/projects/import?preview=true", { method: "POST", body: fd });
    const pJson = await prev.json().catch(() => ({}));
    if (!prev.ok) throw new Error(pJson.detail || "Proje paketi okunamadı");
    const ok = await showConfirm({
      title: "Proje Paketini Aç",
      message: `"${pJson.project_name}" projesi (${pJson.item_count} görsel, ${pJson.frame_count} çerçeve) eklensin mi?`,
      okText: "Projeyi Ekle",
      danger: false,
    });
    if (!ok) return false;
    toast(`"${pJson.project_name}" içe aktarılıyor…`, "info", 4000);
    const res = await fetch("/api/projects/import", { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Proje içe aktarılamadı");
    await loadAssets();
    await loadProjects(data.project.id);
    requestAnimationFrame(() => fitAll());
    toast(`Proje eklendi: ${data.project.name} (+${data.added_assets} yeni görsel)`, "success", 3800);
    return true;
  }

  async function handleExternalDrop(dataTransfer, wPos = null) {
    const items = dataTransfer.items ? Array.from(dataTransfer.items) : [];
    const entries = items.map((it) => (it.webkitGetAsEntry ? it.webkitGetAsEntry() : null)).filter(Boolean);
    let collected = [];
    if (entries.length) {
      for (const ent of entries) {
        const list = await readEntryFiles(ent, "", "");
        for (const x of list) collected.push(x);
      }
    } else if (dataTransfer.files && dataTransfer.files.length) {
      collected = Array.from(dataTransfer.files).map((f) => ({
        file: f,
        collection: f.webkitRelativePath ? f.webkitRelativePath.split("/")[0] : "",
        relPath: f.webkitRelativePath || f.name,
      }));
    }
    if (!collected.length) return false;

    const zipEntry = collected.find((x) => /\.(zip|refboard)$/i.test(x.file.name));
    if (zipEntry && collected.length === 1) {
      try {
        const fd = new FormData();
        fd.append("file", zipEntry.file);
        await importProjectFromFormData(fd);
      } catch (err) { toast(err.message, "error", 4500); }
      return true;
    }

    const hasManifest = collected.some((x) => /(^|\/)refboard\.json$/i.test(x.relPath));
    if (hasManifest) {
      try {
        const fd = new FormData();
        const paths = [];
        for (const x of collected) {
          fd.append("files", x.file, x.file.name);
          paths.push(x.relPath);
        }
        fd.append("paths", JSON.stringify(paths));
        await importProjectFromFormData(fd);
      } catch (err) { toast(err.message, "error", 4500); }
      return true;
    }

    await uploadLocalFiles(collected, wPos);
    return true;
  }

  async function uploadLocalFiles(fileList, wPos = null) {
    const fd = new FormData();
    const cols = [];
    let count = 0;
    for (const entry of fileList) {
      const f = entry && entry.file ? entry.file : entry;
      if (!f || !f.name) continue;
      const col = (entry && entry.collection) || (f.webkitRelativePath ? f.webkitRelativePath.split("/")[0] : "");
      if ((f.type && (f.type.startsWith("image/") || /^video\/(mp4|webm|quicktime)$/.test(f.type))) || /\.(png|jpe?g|webp|gif|mp4|m4v|mov|webm)$/i.test(f.name)) {
        fd.append("files", f, f.name);
        cols.push(col || "");
        count++;
      }
    }
    if (!count) { toast("Yalnızca görsel (png, jpg, webp, gif) ya da kısa video (mp4, webm) dosyaları yüklenebilir.", "error"); return; }
    if (cols.some(Boolean)) fd.append("collections_json", JSON.stringify(cols));
    toast(`${count} görsel yükleniyor…`, "info", 1600);
    try {
      const res = await api("/api/assets/upload", { method: "POST", body: fd });
      await loadAssets();
      const assets = (res.uploaded || []).map((u) => u.asset);
      if (wPos && assets.length === 1) placeAssetOnBoard(assets[0], wPos.x, wPos.y);
      else if (wPos && assets.length > 1) placeAssetsGrid(assets, wPos.x, wPos.y, Math.min(5, assets.length));
      toast(wPos ? `${assets.length} görsel eklendi` : `${assets.length} görsel kütüphaneye eklendi`, "success");
    } catch (err) { toast(`Yükleme hatası: ${err.message}`, "error"); }
  }

  async function handleQuickUrlImport(url, wPos) {
    toast("İçe aktarılıyor…", "info", 2000);
    try {
      const res = await api("/api/assets/import-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      if (res.kind === "board") { openImportModal(url); pollImportJob(res.job_id, false); return; }
      await loadAssets();
      if (res.asset) {
        if (wPos) placeAssetOnBoard(res.asset, wPos.x, wPos.y);
        toast(wPos ? `Eklendi: ${res.asset.title}` : `Kütüphaneye eklendi: ${res.asset.title}`, "success");
      }
    } catch (err) { toast(err.message, "error", 4000); }
  }

  // --- IMPORT MODAL ---
  function openImportModal(prefillUrl = "") {
    closeTopPopovers();
    el.importModal.classList.remove("hidden");
    if (prefillUrl) el.importUrlInput.value = prefillUrl;
    el.importProgressWrap.classList.add("hidden");
    el.btnStartImport.disabled = false;
    updateImportUrlHint();
    setTimeout(() => el.importUrlInput.focus(), 40);
  }

  function updateImportUrlHint() {
    const u = el.importUrlInput.value.trim();
    if (!u) { el.importUrlType.textContent = ""; return; }
    if (/pinterest\.[^/]+\/pin\/\d+/i.test(u) || /pin\.it\//i.test(u)) el.importUrlType.textContent = "Tekil Pinterest pini algılandı";
    else if (/pinterest\.[^/]+\/[^/]+\/[^/]+/i.test(u)) el.importUrlType.textContent = "Pinterest panosu algılandı (tüm pinler indirilecek)";
    else if (/^https?:\/\//i.test(u)) el.importUrlType.textContent = "Görsel bağlantısı olarak indirilecek";
    else el.importUrlType.textContent = "";
  }
  el.importUrlInput.addEventListener("input", updateImportUrlHint);

  el.btnStartImport.addEventListener("click", async () => {
    const url = el.importUrlInput.value.trim();
    if (!url) { toast("Lütfen bir URL yapıştır.", "error"); return; }
    const placeOnBoard = el.importPlaceOnBoard.checked;

    el.btnStartImport.disabled = true;
    el.importProgressWrap.classList.remove("hidden");
    el.importProgressFill.style.width = "12%";
    el.importProgressText.textContent = "Kontrol ediliyor…";

    try {
      const res = await api("/api/assets/import-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      if (res.kind === "board") { pollImportJob(res.job_id, placeOnBoard); }
      else {
        el.importProgressFill.style.width = "100%";
        el.importProgressText.textContent = `İndirildi: ${res.asset.title}`;
        await loadAssets();
        if (placeOnBoard && res.asset) { const c = viewportCenterWorld(); placeAssetOnBoard(res.asset, c.x, c.y); }
        toast(`Eklendi: ${res.asset.title}`, "success");
        el.btnStartImport.disabled = false;
        el.importUrlInput.value = "";
        setTimeout(() => el.importModal.classList.add("hidden"), 600);
      }
    } catch (err) {
      el.importProgressText.textContent = `Hata: ${err.message}`;
      el.btnStartImport.disabled = false;
      toast(err.message, "error", 4000);
    }
  });

  function pollImportJob(jobId, placeOnBoard) {
    el.importProgressWrap.classList.remove("hidden");
    el.btnStartImport.disabled = true;
    const timer = setInterval(async () => {
      try {
        const job = await api(`/api/import/jobs/${jobId}`);
        const pct = job.total > 0 ? Math.min(100, Math.round((job.done / job.total) * 100)) : 15;
        el.importProgressFill.style.width = `${pct}%`;
        el.importProgressText.textContent = job.message || "İndiriliyor…";
        if (job.status === "completed") {
          clearInterval(timer);
          el.importProgressFill.style.width = "100%";
          el.btnStartImport.disabled = false;
          await loadAssets();
          if (placeOnBoard && job.assets && job.assets.length) {
            const maxY = state.board.frames.length ? Math.max(...state.board.frames.map((f) => f.y + f.h)) + 120 : 0;
            placeAssetsGrid(job.assets, 0, maxY, 8);
          }
          toast(job.message, "success", 4200);
        } else if (job.status === "error") {
          clearInterval(timer);
          el.btnStartImport.disabled = false;
          toast(job.message, "error", 4200);
        }
      } catch (err) {
        clearInterval(timer);
        el.btnStartImport.disabled = false;
        toast(err.message, "error");
      }
    }, 550);
  }

  async function deleteAssetFromLibrary(assetId) {
    const ok = await showConfirm({
      title: "Görseli Sil",
      message: "Bu görseli kütüphaneden kalıcı olarak silmek istediğine emin misin?",
      okText: "Sil",
    });
    if (!ok) return;
    try {
      await api(`/api/assets/${assetId}?except_project=${encodeURIComponent(state.activeProjectId || "")}`, { method: "DELETE" });
      state.selectedAssetIds.delete(assetId);
      state.board.items = state.board.items.filter((it) => it.asset_id !== assetId);
      await loadAssets();
      renderAll();
      scheduleSave("Görsel kütüphaneden silindi", true);
      toast("Görsel silindi", "info");
    } catch (err) { toast(err.message, "error"); }
  }

  // --- LIGHTBOX ---
  const lightboxImages = new Map();
  let lightboxKey = null, lightboxWarmTimer = null, lightboxFramesKey = null;

  function lightboxOpen() {
    return !el.lightboxModal.classList.contains("hidden");
  }

  function prepareLightboxImage(url, priority) {
    const cached = lightboxImages.get(url);
    if (cached) {
      if (priority === "high") cached.img.fetchPriority = priority;
      return cached;
    }
    const img = new Image();
    img.fetchPriority = priority;
    img.src = url;
    const slot = { img, ready: false, decoded: null };
    slot.decoded = img.decode().then(() => (slot.ready = true), () => false);
    lightboxImages.set(url, slot);
    return slot;
  }

  function warmLightboxNeighbors() {
    clearTimeout(lightboxWarmTimer);
    const count = state.lightboxList.length;
    const current = state.assetsById[state.lightboxList[state.lightboxIdx]?.assetId];
    const keep = new Set([current?.thumb_url, current?.url]);
    const previews = new Set(), originals = new Set();
    for (let d = 1; d <= Math.min(5, count - 1); d++) {
      for (const offset of [-d, d]) {
        const entry = state.lightboxList[(state.lightboxIdx + offset + count) % count];
        const next = entry && state.assetsById[entry.assetId];
        if (!next || next === current) continue;
        if (next.thumb_url) previews.add(next.thumb_url);
        // Only the immediate stills get decoded at full size. GIFs and videos wait for selection.
        if (d === 1 && !next.animated && next.kind !== "video" && next.width * next.height <= 10_000_000) originals.add(next.url);
      }
    }
    for (const url of [...previews, ...originals]) keep.add(url);
    for (const [url, slot] of lightboxImages) {
      if (!keep.has(url)) {
        if (!slot.ready) slot.img.removeAttribute("src");
        lightboxImages.delete(url);
      }
    }
    lightboxWarmTimer = setTimeout(() => {
      if (!lightboxOpen()) return;
      for (const url of previews) prepareLightboxImage(url, "low");
      for (const url of originals) prepareLightboxImage(url, "low");
    }, 90);
  }

  function sizeLightboxMedia() {
    const a = state.assetsById[state.lightboxList[state.lightboxIdx]?.assetId];
    if (!a || !lightboxOpen()) return;
    const box = el.lbImage.parentElement;
    const w = a.width || 520, h = a.height || 520;
    const scale = Math.max(0, Math.min(1, (box.clientWidth - 36) / w, (box.clientHeight - 36) / h));
    box.style.setProperty("--lb-width", `${Math.round(w * scale)}px`);
    box.style.setProperty("--lb-height", `${Math.round(h * scale)}px`);
  }
  window.addEventListener("resize", sizeLightboxMedia);

  function renderLightboxMedia(asset) {
    const key = asset.url;
    if (key === lightboxKey) return;
    lightboxKey = key;
    sizeLightboxMedia();
    stopLightboxVideo();
    el.lbImage.classList.remove("hidden");
    el.lbImage.removeAttribute("src");
    el.lbImage.alt = asset.title || "";

    if (asset.kind === "video") {
      if (asset.thumb_url) el.lbImage.src = asset.thumb_url;
      el.lbVideo.poster = asset.thumb_url || "";
      el.lbVideo.onloadeddata = () => {
        if (lightboxKey !== key || !lightboxOpen()) return;
        el.lbImage.classList.add("hidden");
        el.lbVideo.classList.remove("hidden");
      };
      el.lbVideo.src = key;
      el.lbVideo.muted = true;
      el.lbVideo.play().catch(() => {});
    } else {
      const full = prepareLightboxImage(key, "high");
      if (full.ready) el.lbImage.src = key;
      else {
        if (asset.thumb_url) el.lbImage.src = asset.thumb_url;
        full.decoded.then((ready) => {
          if (ready && lightboxOpen() && lightboxKey === key) el.lbImage.src = key;
        });
      }
    }
    warmLightboxNeighbors();
  }

  function openLightboxForCanvasItem(itemId) {
    const list = state.board.items.map((it) => ({ assetId: it.asset_id, itemId: it.id }));
    const idx = list.findIndex((x) => x.itemId === itemId);
    if (idx < 0) return;
    state.lightboxList = list; state.lightboxIdx = idx;
    el.lightboxModal.classList.remove("hidden");
    syncBoardMedia();
    renderLightbox();
  }

  function openLightboxForAssets(assetList, idx) {
    state.lightboxList = assetList.map((a) => ({ assetId: a.id, itemId: null }));
    state.lightboxIdx = Math.max(0, idx);
    el.lightboxModal.classList.remove("hidden");
    syncBoardMedia();
    renderLightbox();
  }

  function renderLightbox() {
    const entry = state.lightboxList[state.lightboxIdx];
    if (!entry) return;
    const asset = state.assetsById[entry.assetId];
    if (!asset) return;
    const item = entry.itemId ? state.board.items.find((x) => x.id === entry.itemId) : null;

    el.lbTitle.textContent = `${asset.title} (${state.lightboxIdx + 1}/${state.lightboxList.length})`;
    renderLightboxMedia(asset);
    const dur = asset.kind === "video" && asset.duration ? ` · ${Math.floor(asset.duration / 60)}:${String(Math.round(asset.duration % 60)).padStart(2, "0")}` : "";
    el.lbMeta.textContent = `${asset.width}×${asset.height}px${dur}`;

    const fbNow = item ? fbOf(item) : "";
    el.lbLikeBtn.style.display = el.lbDislikeBtn.style.display = item ? "" : "none";
    el.lbLikeBtn.classList.toggle("on", fbNow === "approve");
    el.lbDislikeBtn.classList.toggle("on", fbNow === "reject");

    if (asset.source_url) {
      el.lbSourceLink.href = asset.source_url;
      el.lbSourceLink.onclick = (ev) => { ev.preventDefault(); openExternalUrl(asset.source_url); };
      el.lbSourceLink.classList.remove("hidden");
    } else {
      el.lbSourceLink.onclick = null;
      el.lbSourceLink.classList.add("hidden");
    }

    el.lbPrimaryBtn.classList.toggle("pill-blue", !!(item && item.is_primary));
    el.lbPrimaryBtn.style.display = item ? "" : "none";

    el.lbNoteInput.value = item ? (item.note || "") : (asset.title || "");
    const framesKey = JSON.stringify([!!item, state.board.frames.map(({ id, title }) => [id, title])]);
    if (framesKey !== lightboxFramesKey) {
      lightboxFramesKey = framesKey;
      const options = [new Option(item ? "Çerçeveye Taşı…" : "Çerçeveye Ekle…", "")];
      for (const f of state.board.frames) options.push(new Option(f.title, f.id));
      el.lbMoveFrameSelect.replaceChildren(...options);
    }
  }

  el.lbPrevBtn.onclick = () => {
    if (!state.lightboxList.length) return;
    state.lightboxIdx = (state.lightboxIdx - 1 + state.lightboxList.length) % state.lightboxList.length;
    renderLightbox();
  };
  el.lbNextBtn.onclick = () => {
    if (!state.lightboxList.length) return;
    state.lightboxIdx = (state.lightboxIdx + 1) % state.lightboxList.length;
    renderLightbox();
  };
  function stopLightboxVideo() {
    if (!el.lbVideo) return;
    el.lbVideo.onloadeddata = null;
    el.lbVideo.pause();
    el.lbVideo.classList.add("hidden");
    if (el.lbVideo.getAttribute("src")) { el.lbVideo.removeAttribute("src"); el.lbVideo.load(); }
  }
  function closeLightbox() {
    lightboxKey = null;
    clearTimeout(lightboxWarmTimer);
    for (const slot of lightboxImages.values()) if (!slot.ready) slot.img.removeAttribute("src");
    lightboxImages.clear();
    el.lbImage.removeAttribute("src");
    stopLightboxVideo();
    el.lightboxModal.classList.add("hidden");
    syncBoardMedia();
    scheduleSrcUpgrade();
    scheduleVideoPosters();
  }
  // toggle = true: clicking the active mark again clears it (buttons); keys always set exactly what they say.
  function lightboxSetFeedback(value, toggle) {
    const entry = state.lightboxList[state.lightboxIdx];
    const item = entry && entry.itemId && state.board.items.find((x) => x.id === entry.itemId);
    if (!item) return;
    setFeedback([item.id], toggle && fbOf(item) === value ? "" : value);
    renderLightbox();
  }
  el.lbLikeBtn.onclick = () => lightboxSetFeedback("approve", true);
  el.lbDislikeBtn.onclick = () => lightboxSetFeedback("reject", true);
  el.lbCloseBtn.onclick = () => closeLightbox();
  el.lightboxModal.addEventListener("click", (e) => { if (e.target === el.lightboxModal) closeLightbox(); });
  el.lbPrimaryBtn.onclick = () => {
    const entry = state.lightboxList[state.lightboxIdx];
    const item = entry && entry.itemId && state.board.items.find((x) => x.id === entry.itemId);
    if (!item) return;
    item.is_primary = !item.is_primary;
    renderItems(); renderBoardStats(); renderLightbox();
    scheduleSave("Ana referans güncellendi");
  };
  el.lbNoteInput.oninput = () => {
    const entry = state.lightboxList[state.lightboxIdx];
    if (!entry || !entry.itemId) return;
    const item = state.board.items.find((x) => x.id === entry.itemId);
    if (item) { item.note = el.lbNoteInput.value; renderItems(); scheduleSave("Not güncellendi"); }
  };
  el.lbMoveFrameSelect.onchange = () => {
    const fid = el.lbMoveFrameSelect.value;
    if (!fid) return;
    const entry = state.lightboxList[state.lightboxIdx];
    if (!entry) return;
    if (entry.itemId) moveItemsToFrame([entry.itemId], fid);
    else {
      const asset = state.assetsById[entry.assetId];
      const f = state.board.frames.find((x) => x.id === fid);
      if (asset && f) {
        const it = placeAssetOnBoard(asset, f.x + 160, f.y + 180, false);
        packFrame(fid);
        entry.itemId = it.id;
      }
    }
    el.lbMoveFrameSelect.value = "";
    renderLightbox();
  };

  // --- CREATE FRAME / NOTE & EXPORTS ---
  async function addFrameAt(wx, wy) {
    const res = await showPrompt({ title: "Yeni Çerçeve", value: "Yeni Çerçeve", placeholder: "Çerçeve adı…", okText: "Ekle" });
    if (res.action !== "ok" || !res.value.trim()) return;
    const f = {
      id: uid("frame"), title: res.value.trim(), subtitle: "",
      x: Math.round(wx - 450), y: Math.round(wy - 300), w: 920, h: 640,
      color: SHARED_COLORS[state.board.frames.length % SHARED_COLORS.length],
      bg_opacity: 0,
    };
    state.board.frames.push(f);
    clearSelection(); state.selectedFrameId = f.id;
    renderAll();
    scheduleSave(`Çerçeve eklendi: ${f.title}`, true);
  }

  function addNoteAt(wx, wy) {
    const n = {
      id: uid("note"), x: Math.round(wx - 140), y: Math.round(wy - 80), w: 280, h: 170,
      color: SHARED_COLORS[state.board.notes.length % SHARED_COLORS.length], text: "",
    };
    state.board.notes.push(n);
    clearSelection(); state.selectedNoteId = n.id;
    renderAll();
    scheduleSave("Not eklendi", true);
    startInlineNoteEdit(n.id);
  }

  async function exportPng(frameId = null) {
    if (!state.activeProjectId) return;
    if (state.isDirty) await saveBoardNow();
    const qs = frameId ? `?frame_id=${encodeURIComponent(frameId)}` : "";
    toast("PNG hazırlanıyor…", "info", 4000);
    try {
      const res = await fetch(`/api/projects/${state.activeProjectId}/export/png${qs}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const match = cd.match(/filename="([^"]+)"/);
      const fname = (match && match[1]) || `${state.activeProjectId}_${frameId || "tam_pano"}.png`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`PNG indirildi: ${fname}`, "success", 2800);
    } catch (err) {
      toast(`PNG indirilemedi: ${err.message}`, "error");
    }
  }

  // --- PROJECT MODAL ---
  // Create mode: name/description/template + "Oluştur". Edit mode (pencil in the project
  // menu): every change is saved automatically while typing — no save button.
  let projectModalMode = "create";
  let editingProjectId = null;
  let projectSaveTimer = null;
  let projectSaveSeq = 0;

  function autoGrowDesc() {
    const t = el.projectDescInput;
    t.style.height = "auto";
    t.style.height = `${Math.min(t.scrollHeight + 2, window.innerHeight * 0.5)}px`;
  }

  function setProjectSaveStatus(text, cls = "") {
    el.projectSaveStatus.textContent = text;
    el.projectSaveStatus.className = `save-status ${cls}`;
  }

  function projectMetaText(p) {
    const parts = [`${p.item_count || 0} görsel`, `${p.frame_count || 0} çerçeve`];
    const d = p.created_at ? new Date(p.created_at) : null;
    if (d && !isNaN(d)) parts.push(`oluşturma ${d.toLocaleDateString("tr-TR", { day: "numeric", month: "short", year: "numeric" })}`);
    return parts.join(" · ");
  }

  function openProjectModal(mode, projectId = null) {
    closeTopPopovers();
    clearTimeout(projectSaveTimer);
    projectSaveTimer = null;
    projectModalMode = mode;
    const isEdit = mode !== "create";
    el.projectModal.classList.toggle("edit-mode", isEdit);
    el.btnSaveProjectModal.classList.remove("hidden");
    el.projectTemplateField.classList.toggle("hidden", isEdit);
    setProjectSaveStatus("");
    if (!isEdit) {
      editingProjectId = null;
      el.projectModalTitle.textContent = "Yeni Proje";
      el.projectModalMeta.textContent = "";
      el.projectNameInput.value = ""; el.projectDescInput.value = "";
      el.btnDeleteProject.classList.add("hidden");
      el.btnSaveProjectModal.textContent = "Oluştur";
    } else {
      const p = state.projects.find((x) => x.id === (projectId || state.activeProjectId));
      if (!p) return;
      editingProjectId = p.id;
      el.projectModalTitle.textContent = "Proje Ayarları";
      el.projectModalMeta.textContent = projectMetaText(p);
      el.projectNameInput.value = p.name; el.projectDescInput.value = p.description || "";
      const onlyOne = state.projects.length <= 1;
      el.btnDeleteProject.classList.remove("hidden");
      el.btnDeleteProject.disabled = onlyOne;
      el.btnDeleteProject.title = onlyOne ? "En az bir proje kalmalıdır" : "Bu projeyi ve panosunu sil";
      el.btnSaveProjectModal.textContent = "Kaydet";
      setProjectSaveStatus("Değişiklikler otomatik kaydedilir");
    }
    el.projectModal.classList.remove("hidden");
    autoGrowDesc();
    if (!isEdit) setTimeout(() => el.projectNameInput.focus(), 40);
  }

  async function flushProjectSave() {
    clearTimeout(projectSaveTimer);
    projectSaveTimer = null;
    if (projectModalMode !== "edit" || !editingProjectId) return;
    const p = state.projects.find((x) => x.id === editingProjectId);
    if (!p) return;
    const name = el.projectNameInput.value.trim();
    const description = el.projectDescInput.value.trim();
    if (!name) { setProjectSaveStatus("Proje adı boş olamaz", "err"); return; }
    if (p.name === name && (p.description || "") === description) { setProjectSaveStatus("✓ Kaydedildi", "ok"); return; }
    const seq = ++projectSaveSeq;
    setProjectSaveStatus("Kaydediliyor…");
    try {
      await api(`/api/projects/${p.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, description }),
      });
      p.name = name; p.description = description;
      renderProjectList();
      if (seq === projectSaveSeq) setProjectSaveStatus("✓ Kaydedildi", "ok");
    } catch (err) {
      if (seq === projectSaveSeq) setProjectSaveStatus(`Kaydedilemedi: ${err.message}`, "err");
    }
  }

  for (const input of [el.projectNameInput, el.projectDescInput]) {
    input.addEventListener("input", () => {
      if (input === el.projectDescInput) autoGrowDesc();
      if (projectModalMode !== "edit") return;
      setProjectSaveStatus("Kaydediliyor…");
      clearTimeout(projectSaveTimer);
      projectSaveTimer = setTimeout(flushProjectSave, 450);
    });
    input.addEventListener("blur", () => { if (projectSaveTimer) flushProjectSave(); });
  }
  el.projectNameInput.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (projectModalMode === "create") el.btnSaveProjectModal.click();
    else el.projectDescInput.focus();
  });

  el.btnSaveProjectModal.onclick = async () => {
    if (projectModalMode === "edit") {
      await flushProjectSave();
      el.projectModal.classList.add("hidden");
      return;
    }
    const name = el.projectNameInput.value.trim();
    const description = el.projectDescInput.value.trim();
    if (!name) { toast("Proje adı boş olamaz.", "error"); el.projectNameInput.focus(); return; }
    try {
      const res = await api("/api/projects", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, description, template: el.projectTemplateSelect.value }),
      });
      el.projectModal.classList.add("hidden");
      await loadProjects(res.project.id);
      requestAnimationFrame(() => fitAll());
      toast(`Proje oluşturuldu: ${name}`, "success");
    } catch (err) { toast(err.message, "error"); }
  };

  el.btnDeleteProject.onclick = async () => {
    const p = state.projects.find((x) => x.id === editingProjectId);
    if (!p || state.projects.length <= 1) return;
    const itemCnt = p.item_count || 0;
    const res = await showConfirm({
      title: "Projeyi Sil",
      message: `"${p.name}" projesi ve panodaki ${itemCnt} görsel yerleşimi silinsin mi?`,
      okText: "Projeyi Sil",
      danger: true,
      checkboxLabel: "Bu projede kullanılan görselleri kütüphaneden ve diskten de tamamen sil (başka projede kullanılmayanlar)",
      checkboxChecked: false,
    });
    if (!res.ok) return;
    try {
      clearTimeout(projectSaveTimer); projectSaveTimer = null;
      const delRes = await api(`/api/projects/${p.id}?delete_assets=${res.checked ? "true" : "false"}`, { method: "DELETE" });
      el.projectModal.classList.add("hidden");
      if (state.activeProjectId === p.id) state.activeProjectId = null;
      if (res.checked) await loadAssets();
      await loadProjects();
      const extra = delRes.deleted_assets ? ` (${delRes.deleted_assets} görsel de silindi)` : "";
      toast(`Proje silindi${extra}`, "info");
    } catch (err) { toast(err.message, "error"); }
  };

  // ---- Updates (installed copies): the server downloads in the background, the launcher installs.
  let appVersion = "";
  let updateToastShown = false;
  let lastUpdate = null;
  let updateFastTimer = null;
  async function refreshUpdate() {
    clearTimeout(updateFastTimer);
    updateFastTimer = null;
    let u;
    try { u = await api("/api/update/status"); } catch (_) { return; }
    lastUpdate = u;
    appVersion = u.version || "";
    const ready = Boolean(u.installed && u.state === "ready" && u.pending_version);
    $("aboutMenuDot").classList.toggle("hidden", !ready);
    if (!$("aboutModal").classList.contains("hidden")) renderAbout(u);
    if (u.just_updated && !updateToastShown) {
      updateToastShown = true;
      if (u.just_updated.result === "ok") toast(`RefBoard ${u.just_updated.version} sürümüne güncellendi`, "success", 4000);
      else toast(`Güncelleme kurulamadı, önceki sürümle devam ediliyor: ${u.just_updated.error || ""}`, "error", 7000);
    }
    const pill = $("updatePill");
    pill.classList.toggle("hidden", !ready);
    if (ready) $("updatePillText").textContent = `Güncelleme hazır: ${u.pending_version}`;
    if (u.installed && (u.state === "idle" || u.state === "checking" || u.state === "downloading")) {
      updateFastTimer = setTimeout(refreshUpdate, 2500);
    }
  }
  $("updatePill").addEventListener("click", () => {
    if (window.chrome && window.chrome.webview) window.chrome.webview.postMessage("apply_update");
    else toast("RefBoard'u kapatıp açınca güncelleme kurulur", "info", 4000);
  });
  // The server can outlive the window (Studio or an agent started it), so its own start-up check may be
  // hours old: opening the window or "Hakkında" looks again when the last look is not fresh.
  async function refreshUpdateNow(maxAgeS) {
    await refreshUpdate();
    const u = lastUpdate;
    if (!u || !u.installed || u.state === "checking" || u.state === "downloading") return;
    if (!u.checked_at || Date.now() / 1000 - u.checked_at < maxAgeS) return; // 0: the server's first check is on its way
    try { await api("/api/update/check", { method: "POST" }); } catch (_) { return; }
    await refreshUpdate();
  }
  refreshUpdateNow(10 * 60);
  setInterval(refreshUpdate, 5 * 60 * 1000);

  // ---- About window: version, update state, where things live ----
  function renderAbout(u) {
    $("aboutVersion").textContent = u.installed ? u.version : `${u.version} · kaynak klasör`;
    $("btnAboutMove").classList.toggle("hidden", !(u.installed && window.chrome && window.chrome.webview));
    $("aboutHome").textContent = u.home || "";
    $("aboutServer").textContent = location.origin;
    const btn = $("btnAboutUpdate");
    btn.classList.remove("pill-blue", "pill-outline", "is-uptodate");
    let label = "Güncel", act = "none", disabled = true, cls = "pill-outline";
    if (!u.installed) {
      btn.classList.add("hidden");
      return;
    }
    btn.classList.remove("hidden");
    const ready = Boolean(u.state === "ready" && u.pending_version);
    if (ready) {
      label = "Güncelle"; act = "apply"; disabled = false; cls = "pill-blue";
      btn.title = `Yeni sürüm (${u.pending_version}) indirildi. Kurup yeniden başlatmak için tıkla.`;
    } else if (u.state === "downloading") {
      label = `İndiriliyor %${Math.round((u.progress || 0) * 100)}`; act = "none"; disabled = true;
      btn.title = "";
    } else if (u.state === "checking") {
      label = "Denetleniyor…"; act = "none"; disabled = true;
      btn.title = "";
    } else if (u.state === "error") {
      label = "Tekrar dene"; act = "check"; disabled = false;
      btn.title = u.error || "Denetlenemedi";
    } else {
      label = "Güncel"; act = "none"; disabled = true; cls = "is-uptodate";
      btn.title = "Her açılışta ve 6 saatte bir otomatik denetlenir";
    }
    btn.classList.add(cls);
    btn.textContent = label;
    btn.dataset.act = act;
    btn.disabled = disabled;
  }
  let aboutPoll = null;
  function openAboutModal() {
    closeTopPopovers();
    $("aboutModal").classList.remove("hidden");
    if (lastUpdate) renderAbout(lastUpdate);
    refreshUpdateNow(60);
    clearInterval(aboutPoll);
    aboutPoll = setInterval(() => {
      if ($("aboutModal").classList.contains("hidden")) { clearInterval(aboutPoll); return; }
      refreshUpdate();
    }, 1500);
  }
  $("btnOpenAboutModal").onclick = () => openAboutModal();
  // Moving needs the app closed: the desktop window asks for the folder, closes, moves and reopens RefBoard.
  $("btnAboutMove").onclick = () => window.chrome?.webview?.postMessage("move_install");
  $("btnAboutUpdate").onclick = async () => {
    const btn = $("btnAboutUpdate");
    if (btn.dataset.act === "apply") { $("updatePill").click(); return; }
    if (btn.dataset.act !== "check") return;
    btn.disabled = true;
    try { renderAbout(await api("/api/update/check", { method: "POST" })); } catch (err) { toast(err.message, "error"); }
  };

  // Event-driven selection sync: notifies the server only when selection actually changes (zero idle timer).
  let lastSelSig = "";
  let selSyncTimer = null;
  function scheduleSelectionSync() {
    if (!state.activeProjectId) return;
    const ids = [...state.selectedItemIds, ...state.selectedNoteIds, ...state.selectedFrameIds];
    if (state.selectedFrameId) ids.push(state.selectedFrameId);
    if (state.selectedNoteId) ids.push(state.selectedNoteId);
    const uniq = [...new Set(ids)];
    const sig = `${state.activeProjectId}|${uniq.join(",")}`;
    if (sig === lastSelSig) return;
    clearTimeout(selSyncTimer);
    selSyncTimer = setTimeout(() => {
      selSyncTimer = null;
      if (!state.activeProjectId) return;
      const curIds = [...state.selectedItemIds, ...state.selectedNoteIds, ...state.selectedFrameIds];
      if (state.selectedFrameId) curIds.push(state.selectedFrameId);
      if (state.selectedNoteId) curIds.push(state.selectedNoteId);
      const curUniq = [...new Set(curIds)];
      const curSig = `${state.activeProjectId}|${curUniq.join(",")}`;
      if (curSig === lastSelSig) return;
      lastSelSig = curSig;
      api(`/api/projects/${state.activeProjectId}/selection`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: curUniq }),
      }).catch(() => { lastSelSig = ""; });
    }, 150);
  }

  // --- AGENT CONNECTION PANEL ---
  function agoText(iso) {
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "az önce";
    if (s < 3600) return `${Math.round(s / 60)} dk önce`;
    if (s < 86400) return `${Math.round(s / 3600)} sa önce`;
    return `${Math.round(s / 86400)} gün önce`;
  }
  function agentLevel(st) {
    const ags = st.agents || [];
    if (ags.some((x) => x.live)) return "live";
    const t = ags.map((x) => new Date(x.ts).getTime()).filter((x) => !isNaN(x));
    if (!t.length) return "none";
    return (Date.now() - Math.max(...t)) / 1000 < 1800 ? "recent" : "none";
  }
  async function refreshAgentDot() {
    try {
      const st = await api("/api/agent/status");
      el.agentMenuDot.className = `agent-dot ${agentLevel(st) === "live" ? "live" : "off"}`;
      for (const ag of st.agents || []) ACTOR_NAMES[ag.id] = ag.name;  // the server's list is the one source
      return st;
    } catch (_) { return null; }
  }
  let agentPoll = null;
  let lastAgentListSig = "";
  let lastAgentPromptText = "";
  let lastAgentSkillSig = "";
  function hasSelectionIn(root) {
    const sel = window.getSelection && window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return false;
    const node = sel.anchorNode;
    return !!(node && root && root.contains(node));
  }
  async function renderAgentModal() {
    const st = await refreshAgentDot();
    if (!st) return;
    const projName = (id) => (state.projects.find((p) => p.id === id) || {}).name || id;
    const userSelecting = hasSelectionIn(el.agentModal);

    // 1. Activity per agent (only re-render when content actually changes).
    const ags = st.agents || [];
    const listSig = JSON.stringify(ags.map((ag) => {
      const held = (st.locks || []).filter((l) => l.actor === ag.id).map((l) => `${l.project_id}:${projName(l.project_id)}`);
      return [ag.id, ag.name, !!ag.live, ag.live ? "live" : agoText(ag.ts), held];
    }));
    if (listSig !== lastAgentListSig && !userSelecting) {
      lastAgentListSig = listSig;
      const list = $("agentList");
      list.innerHTML = "";
      if (!ags.length) {
        list.innerHTML = `<div class="agent-row agent-row-empty"><span class="agent-dot"></span><span class="agent-row-main muted">Henüz bir ajan kullanılmadı</span></div>`;
      }
      for (const ag of ags) {
        const row = document.createElement("div");
        row.className = "agent-row";
        const held = (st.locks || []).filter((l) => l.actor === ag.id);
        const detail = held.length ? `🔒 ${held.map((l) => projName(l.project_id)).join(", ")}` : "";
        row.innerHTML = `
          <span class="agent-dot ${ag.live ? "live" : ""}"></span>
          <span class="agent-row-main"><b>${escapeHtml(ag.name)}</b>
            <span class="agent-when">${ag.live ? "şu an çalışıyor" : agoText(ag.ts)}</span></span>
          ${detail ? `<span class="agent-row-detail" title="${escapeHtml(detail)}">${escapeHtml(detail)}</span>` : ""}`;
        const btns = document.createElement("span");
        btns.className = "lock-btns";
        for (const l of held) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "skill-act lock-release";
          btn.title = `${ag.name} bu projeyi çalışırken (son komutundan sonra 1 dk) kendine ayırıyor; bu sürede başka bir ajan burada değişiklik yapamaz. Kilidi şimdi açmak için tıkla.`;
          btn.textContent = held.length > 1 ? `Kilidi aç: ${projName(l.project_id)}` : "Kilidi aç";
          btn.onclick = async () => {
            btn.disabled = true;
            try {
              await api(`/api/projects/${encodeURIComponent(l.project_id)}/agent-lock/release`, { method: "POST" });
              lastAgentListSig = "";
              renderAgentModal();
            } catch (err) { btn.disabled = false; toast(err.message, "error"); }
          };
          btns.appendChild(btn);
        }
        if (held.length) row.appendChild(btns);
        list.appendChild(row);
      }
    }

    // 2. Paste text (only touch DOM when changed so text selection is never cleared).
    const nextPrompt =
      `We'll use RefBoard. If you already have the refboard-studio skill, use it; otherwise read and follow:\n"${st.guide_path}"`;
    if (nextPrompt !== lastAgentPromptText) {
      lastAgentPromptText = nextPrompt;
      $("agentPromptText").textContent = nextPrompt;
    }

    // 3. Skill badges (only re-render when changed).
    const skillSig = JSON.stringify(st.skills || {});
    if (skillSig !== lastAgentSkillSig && !userSelecting) {
      lastAgentSkillSig = skillSig;
      const line = $("agentSkillLine");
      line.innerHTML = `<span class="agent-skill-label" title="RefBoard bu bilgisayardaki ajanları kendisi bulur, onlara RefBoard skill'ini kurar ve güncel tutar. Bu ajanlara “RefBoard'da …” demen yeterli; yukarıdaki metni yapıştırmaya gerek kalmaz.">Otomatik kurulu:</span>`;
      for (const [key, sk] of Object.entries(st.skills || {})) {
        if (sk.state === "absent") continue;
        const chip = document.createElement("span");
        chip.className = `skill-chip ${sk.state}`;
        const name = sk.label || key;
        if (sk.state === "ok") { chip.textContent = name; chip.title = sk.path; }
        else { chip.textContent = name; chip.title = `Skill yazılamadı: ${sk.error || sk.path}`; }
        line.appendChild(chip);
      }
    }
  }
  function openAgentModal() {
    closeTopPopovers();
    el.agentModal.classList.remove("hidden");
    renderAgentModal();
    clearInterval(agentPoll);
    agentPoll = setInterval(() => {
      if (el.agentModal.classList.contains("hidden")) { clearInterval(agentPoll); return; }
      renderAgentModal();
    }, 3000);
  }
  el.btnOpenAgentModal.onclick = () => openAgentModal();
  for (const b of el.agentModal.querySelectorAll(".copy-icon")) {
    const icon = b.innerHTML;
    b.onclick = async () => {
      const txt = $(b.dataset.copy).textContent;
      try {
        await navigator.clipboard.writeText(txt);
        b.classList.add("done");
        b.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
        b.title = "Kopyalandı";
        setTimeout(() => { b.classList.remove("done"); b.innerHTML = icon; b.title = "Kopyala"; }, 1600);
      } catch (_) {
        const r = document.createRange(); r.selectNodeContents($(b.dataset.copy));
        const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
        toast("Seçildi — Ctrl+C ile kopyala", "info", 1800);
      }
    };
  }

  // --- WIRING ---
  el.btnProjectSwitcher.onclick = (e) => {
    e.stopPropagation();
    const open = el.projectPopover.classList.contains("hidden");
    closeTopPopovers();
    if (open) el.projectPopover.classList.remove("hidden");
  };
  el.btnFrameJump.onclick = (e) => {
    e.stopPropagation();
    const open = el.frameJumpPopover.classList.contains("hidden");
    closeTopPopovers();
    if (open) el.frameJumpPopover.classList.remove("hidden");
  };
  el.btnExportMenu.onclick = (e) => {
    e.stopPropagation();
    openExportFoldersModal();
  };
  el.btnBoardMenu.onclick = (e) => {
    e.stopPropagation();
    const open = el.boardMenuPopover.classList.contains("hidden");
    closeTopPopovers();
    if (open) { renderBoardStats(); refreshAgentDot(); el.boardMenuPopover.classList.remove("hidden"); }
  };

  el.btnNewProject.onclick = () => openProjectModal("create");
  window.__refboardOnProjectPicked = async (chosenPath) => {
    if (!chosenPath) return;
    try {
      const pJson = await api("/api/projects/import-local", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: chosenPath, preview: true }),
      });
      const ok = await showConfirm({
        title: "Proje Paketini Aç",
        message: `"${pJson.project_name}" projesi (${pJson.item_count} görsel, ${pJson.frame_count} çerçeve) eklensin mi?`,
        okText: "Projeyi Ekle",
        danger: false,
      });
      if (!ok) return;
      toast(`"${pJson.project_name}" içe aktarılıyor…`, "info", 4000);
      const data = await api("/api/projects/import-local", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: chosenPath, preview: false }),
      });
      await loadAssets();
      await loadProjects(data.project.id);
      requestAnimationFrame(() => fitAll());
      toast(`Proje eklendi: ${data.project.name} (+${data.added_assets} yeni görsel)`, "success", 3800);
    } catch (err) {
      toast(err.message || "Seçilen dosya/klasör geçerli bir RefBoard projesi değil.", "error", 4500);
    }
  };
  if (el.btnImportProjectMenu) {
    el.btnImportProjectMenu.onclick = (e) => {
      e.stopPropagation();
      closeTopPopovers();
      if (window.chrome && window.chrome.webview && typeof window.chrome.webview.postMessage === "function") {
        window.chrome.webview.postMessage("pick_project");
        return;
      }
      el.projectZipInput.click();
    };
  }
  if (el.projectZipInput) {
    el.projectZipInput.onchange = async () => {
      const f = el.projectZipInput.files && el.projectZipInput.files[0];
      el.projectZipInput.value = "";
      if (!f) return;
      try {
        const fd = new FormData();
        fd.append("file", f);
        await importProjectFromFormData(fd);
      } catch (err) { toast(err.message, "error", 4500); }
    };
  }
  el.btnOpenImport.onclick = () => openImportModal();
  el.btnOpenHistoryModal.onclick = () => openHistoryModal();
  el.btnExportFullPng.onclick = () => { el.exportFolderModal.classList.add("hidden"); exportPng(null); };
  el.btnToggleTheme.onclick = () => {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(cur === "dark" ? "light" : "dark", true);
  };

  el.btnCollapseLeft.onclick = () => setDrawerCollapsed(true);
  el.btnReopenLeft.onclick = () => setDrawerCollapsed(false);

  window.__refboardOnMediaPicked = async (chosenPaths) => {
    const list = Array.isArray(chosenPaths) ? chosenPaths.filter(Boolean) : (chosenPaths ? [chosenPaths] : []);
    if (!list.length) return;
    const place = el.importPlaceOnBoard && el.importPlaceOnBoard.checked;
    el.importModal.classList.add("hidden");
    toast("Görseller yükleniyor…", "info", 2200);
    try {
      const res = await api("/api/assets/import-local", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paths: list }),
      });
      await loadAssets();
      const assets = (res.uploaded || []).map((u) => u.asset);
      if (place && assets.length === 1) {
        const c = viewportCenterWorld();
        placeAssetOnBoard(assets[0], c.x, c.y);
      } else if (place && assets.length > 1) {
        const c = viewportCenterWorld();
        placeAssetsGrid(assets, c.x - 360, c.y - 180, Math.min(5, assets.length));
      }
      toast(place ? `${assets.length} görsel eklendi` : `${assets.length} görsel kütüphaneye eklendi`, "success");
    } catch (err) {
      toast(err.message || "Seçilen dosya/klasör yüklenemedi.", "error", 4500);
    }
  };
  if (el.btnPickLocalMedia) {
    el.btnPickLocalMedia.onclick = () => {
      if (window.chrome && window.chrome.webview && typeof window.chrome.webview.postMessage === "function") {
        window.chrome.webview.postMessage("pick_media");
        return;
      }
      el.fileUploadInput.click();
    };
  }
  el.fileUploadInput.onchange = async () => {
    if (el.fileUploadInput.files.length) {
      const place = el.importPlaceOnBoard && el.importPlaceOnBoard.checked;
      el.importModal.classList.add("hidden");
      await uploadLocalFiles(el.fileUploadInput.files, place ? viewportCenterWorld() : null);
      el.fileUploadInput.value = "";
    }
  };
  el.btnAddFrame.onclick = () => { const c = viewportCenterWorld(); addFrameAt(c.x, c.y); };
  el.btnAddNote.onclick = () => { const c = viewportCenterWorld(); addNoteAt(c.x, c.y); };
  el.btnPackSel.onclick = () => packSelectedItems();
  if (el.btnGrayscaleAll) el.btnGrayscaleAll.onclick = () => toggleGrayscaleAll();
  el.btnUndo.onclick = () => undo();
  el.btnRedo.onclick = () => redo();
  el.btnFitAll.onclick = () => fitAll();
  function setZoomCentered(targetZoom) {
    if (dragOp?.type === "pan") flushDragMove();
    const clamped = Math.max(0.07, Math.min(8.0, targetZoom));
    const rect = el.viewport.getBoundingClientRect();
    const cx = rect.width / 2, cy = rect.height / 2;
    const vp = state.board.viewport;
    vp.x = cx - ((cx - vp.x) / vp.zoom) * clamped;
    vp.y = cy - ((cy - vp.y) / vp.zoom) * clamped;
    vp.zoom = clamped;
    applyViewportTransform();
    syncBoardMedia();
  }

  el.btnZoomIn.onclick = () => setZoomCentered(state.board.viewport.zoom * 1.25);
  el.btnZoomOut.onclick = () => setZoomCentered(state.board.viewport.zoom / 1.25);
  // Click on zoom percentage to type a custom value (7% - 800%) (#3)
  el.btnZoomReset.onclick = () => {
    if (el.btnZoomReset.querySelector("input")) return;
    const curPct = Math.round(state.board.viewport.zoom * 100);
    const inp = document.createElement("input");
    inp.type = "number";
    inp.min = "7";
    inp.max = "800";
    inp.value = String(curPct);
    inp.className = "zoom-pct-input";
    el.zoomLabel.classList.add("hidden");
    el.btnZoomReset.appendChild(inp);
    inp.focus();
    inp.select();

    let finished = false;
    const finish = (apply) => {
      if (finished) return;
      finished = true;
      if (apply) {
        const parsed = parseFloat(inp.value);
        if (Number.isFinite(parsed)) {
          const clampedPct = Math.max(7, Math.min(800, Math.round(parsed)));
          if (clampedPct !== curPct) {
            setZoomCentered(clampedPct / 100);
          }
        }
      }
      inp.remove();
      el.zoomLabel.classList.remove("hidden");
    };
    inp.onkeydown = (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); finish(true); }
      else if (ev.key === "Escape") { ev.preventDefault(); finish(false); }
    };
    inp.onblur = () => finish(true);
  };

  el.assetSearch.oninput = () => { state.assetSearch = el.assetSearch.value; restartAssetList(250); };
  el.btnPlaceSelectedAssets.onclick = () => {
    const list = Array.from(state.selectedAssetIds).map((id) => state.assetsById[id]).filter(Boolean);
    if (!list.length) return;
    const c = viewportCenterWorld();
    placeAssetsGrid(list, c.x - 400, c.y - 200, Math.min(5, list.length));
    state.selectedAssetIds.clear();
    refreshAssetGridState();
  };
  if (el.btnDeleteSelectedAssets) {
    el.btnDeleteSelectedAssets.onclick = async () => {
      const ids = Array.from(state.selectedAssetIds).filter((id) => !!state.assetsById[id]);
      if (!ids.length) return;
      const ok = await showConfirm({
        title: "Seçili Görselleri Sil",
        message: `Seçili ${ids.length} görseli kütüphaneden ve diskten (orijinal ve küçük resim) kalıcı olarak silmek istediğine emin misin?`,
        okText: "Sil",
      });
      if (!ok) return;
      let deleted = 0;
      let skipped = 0;
      const deletedSet = new Set();
      for (const id of ids) {
        try {
          await api(`/api/assets/${encodeURIComponent(id)}?delete_file=true&except_project=${encodeURIComponent(state.activeProjectId || "")}`, { method: "DELETE" });
          deleted++;
          deletedSet.add(id);
          state.selectedAssetIds.delete(id);
        } catch (_) {
          skipped++;
        }
      }
      if (deletedSet.size) {
        const before = state.board.items.length;
        state.board.items = state.board.items.filter((it) => !deletedSet.has(it.asset_id));
        await loadAssets();
        renderAll();
        if (state.board.items.length !== before) {
          scheduleSave(`${deleted} görsel kütüphaneden silindi`, true);
        }
      }
      if (deleted && skipped) {
        toast(`${deleted} görsel silindi, ${skipped} görsel başka projede kullanıldığı için korundu`, "info", 4200);
      } else if (deleted) {
        toast(`${deleted} görsel kalıcı olarak silindi`, "success");
      } else if (skipped) {
        toast(`Seçili görseller başka projelerde kullanıldığı için silinemedi`, "error", 4200);
      }
    };
  }
  el.btnClearAssetSel.onclick = () => {
    state.selectedAssetIds.clear();
    state.lastSelectedAssetId = null;
    state.lastSelectedAssetIdx = null;
    refreshAssetGridState();
  };

  async function closeAndSaveProjectModalIfEdit() {
    if (el.projectModal.classList.contains("hidden")) return;
    el.projectModal.classList.add("hidden");
    if (projectModalMode === "edit") await flushProjectSave();
  }

  function closeModalById(id) {
    if (id === "frameModal") { closeAndSaveFrameModal(); return; }
    if (id === "imageNoteModal") { closeAndSaveImageNoteModal(); return; }
    if (id === "projectModal") { closeAndSaveProjectModalIfEdit(); return; }
    if (id === "dialogModal") { el.dialogCloseX.click(); return; }
    const m = $(id);
    if (m) m.classList.add("hidden");
  }

  document.querySelectorAll(".modal-close").forEach((b) => {
    b.onclick = () => closeModalById(b.dataset.close);
  });

  // Click outside any modal card closes it AND auto-saves settings (#1 & #6)
  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("mousedown", (e) => {
      if (e.target !== backdrop) return;
      closeModalById(backdrop.id);
    });
  });

  // --- KEYBOARD SHORTCUTS (Including Ctrl+S interception! #1) ---
  window.addEventListener("keydown", (e) => {
    if (e.key === "F11") {
      e.preventDefault();
      if (window.chrome && window.chrome.webview) {
        window.chrome.webview.postMessage("toggle_fullscreen");
      } else {
        if (!document.fullscreenElement) document.documentElement.requestFullscreen?.().catch(() => {});
        else document.exitFullscreen?.().catch(() => {});
      }
      return;
    }
    // FIX #1: Always block browser's Save Webpage dialog on Ctrl+S!
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      if (state.isDirty) saveBoardNow("Manuel kayıt");
      return;
    }

    const activeEl = document.activeElement;
    const tag = (activeEl && activeEl.tagName) || "";
    const inText = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!(activeEl && activeEl.isContentEditable);

    if (!el.lightboxModal.classList.contains("hidden")) {
      if (e.key === "Escape") closeLightbox();
      else if (!inText && e.key === "ArrowLeft") { e.preventDefault(); el.lbPrevBtn.click(); }
      else if (!inText && e.key === "ArrowRight") { e.preventDefault(); el.lbNextBtn.click(); }
      else if (!inText && !e.ctrlKey && !e.metaKey && !e.altKey && ["j", "k"].includes(e.key.toLowerCase())) {
        e.preventDefault();
        lightboxSetFeedback(e.key.toLowerCase() === "j" ? "approve" : "reject", true);
      }
      return;
    }

    if (e.key === "Escape") {
      finishInlineNoteEdit();
      closeAndSaveFrameModal();
      closeAndSaveImageNoteModal();
      closeAndSaveProjectModalIfEdit();
      el.importModal.classList.add("hidden");
      el.exportFolderModal.classList.add("hidden");
      el.historyModal.classList.add("hidden");
      closeTopPopovers();
      hideContextMenu();
      return;
    }

    if (inText) return;

    if (e.code === "Space") {
      e.preventDefault();
      state.spaceDown = true;
      el.viewport.classList.add("space-pan");
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) redo(); else undo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      redo();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
      e.preventDefault();
      state.selectedItemIds = new Set(state.board.items.map((x) => x.id));
      state.selectedNoteIds = new Set(state.board.notes.map((x) => x.id));
      state.selectedFrameIds = new Set(state.board.frames.map((x) => x.id));
      state.selectedFrameId = null;
      state.selectedNoteId = null;
      updateSelectionDomClasses();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
      if (copySelectionToClipboard(false)) e.preventDefault();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "x") {
      if (copySelectionToClipboard(true)) e.preventDefault();
      return;
    }

    if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      confirmDeleteSelected();
    } else if (e.key.toLowerCase() === "f") {
      e.preventDefault();
      fitAll();
    } else if (e.key.toLowerCase() === "p") {
      e.preventDefault();
      packSelectedItems();
    } else if (e.key.toLowerCase() === "g") {
      e.preventDefault();
      toggleGrayscaleAll();
    } else if (e.key === "0") {
      setZoomCentered(1);
    } else if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key.toLowerCase() === "j") {
      e.preventDefault();
      toggleFeedbackOnSelection("approve");
    } else if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      toggleFeedbackOnSelection("reject");
    } else if (e.key === "Tab") {
      e.preventDefault();
      setDrawerCollapsed(!el.leftDrawerWrap.classList.contains("collapsed"));
    }
  });

  window.addEventListener("keyup", (e) => {
    if (e.code === "Space") {
      state.spaceDown = false;
      el.viewport.classList.remove("space-pan");
    }
  });

  async function init() {
    try {
      // Load active board + health first so the canvas opens immediately; load the sidebar library in background.
      await Promise.all([loadHealth(), loadProjects()]);
      fitAll();
    } finally {
      if (el.bootSplash) el.bootSplash.classList.add("done");
      try { performance.mark("rb-init-done"); } catch (_) {}
    }
    loadAssets().catch(() => {});
    connectEvents();
  }
  init();
})();
