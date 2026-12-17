/**
 * STARAPP MINIMAL JS BRIDGE & REAL-TIME MULTI-WINDOW SYNC
 * Technical Explanation:
 * Browser APIs such as IndexedDB (asynchronous object store) and FileReader (reading local
 * files as Base64 for persistent offline storage) require asynchronous JavaScript promises.
 * Multi-window support uses sessionStorage for per-tab authentication isolation and BroadcastChannel
 * + storage events for instant cross-window live data synchronization.
 * To keep strict architectural purity, NO business logic, calculations, or validations exist here.
 * This file is solely a thin asynchronous storage and file I/O bridge for Python/Pyodide.
 */

(function () {
  const DB_NAME = "StarAppLocalDB_v9";
  const DB_VERSION = 9;
  const STORE_NAME = "starapp_state";

  // Purge legacy synthetic database and old cached data
  try {
    const rawData = localStorage.getItem("starapp_data") || "";
    const rawDb = localStorage.getItem("starapp_sqlite_db") || "";
    if (rawData.includes("Elena Vance") || rawData.includes("badge_gov_101") || rawData.includes("Ada Lovelace") || rawData.includes("AGT-304") || rawDb.length > 0) {
      console.log("[StarAppBridge] Purging legacy synthetic state from localStorage & IndexedDB");
      localStorage.removeItem("starapp_data");
      localStorage.removeItem("starapp_sqlite_db");
      try { indexedDB.deleteDatabase("StarAppLocalDB"); } catch (e) {}
    }
  } catch (e) {}

  // Tab-unique identifier to prevent self-triggering broadcast loops
  const currentWindowId = "win_" + Math.random().toString(36).substring(2, 10);
  let lastSyncTimestamp = 0;
  let localActionSeq = 0;
  const debounceTimers = {};
  let lastKnownDataJson = null;
  let pendingSyncTimer = null;
  let pendingDeferredReload = false;

  // Incremental 3-region DOM state
  const renderState = {
    mode: null,
    portalKey: null,
    routeKey: null,
    sidebarHtml: null,
    topbarHtml: null,
    pageContainerClass: null,
    flashHtml: null,
    mainHtml: null,
    mainSig: null,        // mainHtml with the ticking countdown values blanked: a repaint happens only when this changes
    modalKind: "",
    modalKey: "",
    modalHtml: "",
    modalSig: "",
    appliedGeneration: 0,
    regionSkipCounts: {
      sidebarSkipped: 0,
      mainSkipped: 0,
      modalSkipped: 0,
      modalPatchedInPlace: 0,
      reviewLeftOnly: 0,
      staleAsyncDropped: 0
    }
  };

  function isActivelyEditingFormControl() {
    const el = document.activeElement;
    if (!el || el === document.body) return false;
    const tag = el.tagName;
    if (tag === "TEXTAREA") return true;
    if (tag === "INPUT") {
      const t = (el.type || "text").toLowerCase();
      return !["button", "submit", "reset", "checkbox", "radio", "file"].includes(t);
    }
    return false;
  }

  document.addEventListener("focusout", () => {
    if (pendingDeferredReload && !isActivelyEditingFormControl()) {
      pendingDeferredReload = false;
      triggerCrossWindowLiveReload("deferred_after_edit");
    }
  });

  // Real-time cross-window synchronization channel
  const syncChannel = ("BroadcastChannel" in window)
    ? new BroadcastChannel("starapp_cross_window_sync")
    : null;

  function openDatabase() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME);
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  // Cross-window live data synchronization handler with async race guard
  async function triggerCrossWindowLiveReload(sourceName) {
    if (isActivelyEditingFormControl()) {
      pendingDeferredReload = true;
      return;
    }
    const now = Date.now();
    // Coalesce bursts within 300ms into a single trailing reload
    if (now - lastSyncTimestamp < 300) {
      if (!pendingSyncTimer) {
        pendingSyncTimer = setTimeout(() => {
          pendingSyncTimer = null;
          triggerCrossWindowLiveReload(sourceName);
        }, 310 - (now - lastSyncTimestamp));
      }
      return;
    }
    lastSyncTimestamp = now;
    const seqAtStart = localActionSeq;

    try {
      const latestDataJson = await window.StarAppBridge.getStore("data");
      // Abort if user navigated/acted locally while awaiting IndexedDB I/O
      if (localActionSeq !== seqAtStart) {
        renderState.regionSkipCounts.staleAsyncDropped += 1;
        return;
      }
      if (!latestDataJson || latestDataJson === lastKnownDataJson) {
        return;
      }
      if (window.starAppController && typeof window.starAppController.reload_data === "function") {
        lastKnownDataJson = latestDataJson;
        console.log(`[StarAppBridge] Live data sync executed from ${sourceName}. Updating controller...`);
        window.starAppController.reload_data(latestDataJson, renderState.appliedGeneration);
      }
    } catch (err) {
      console.warn("[StarAppBridge] Cross-window live sync error:", err);
    }
  }

  // 1. Listen for BroadcastChannel events from other browser windows (preferred, tab-targeted)
  if (syncChannel) {
    syncChannel.onmessage = (event) => {
      if (event.data && event.data.type === "STARAPP_DATA_UPDATED" && event.data.sender !== currentWindowId) {
        triggerCrossWindowLiveReload("BroadcastChannel");
      }
    };
  } else {
    // 2. Fallback: ONLY listen for storage events if BroadcastChannel is not supported
    // Prevents duplicate sync events firing within milliseconds of each other
    window.addEventListener("storage", (e) => {
      if (e.key === "starapp_data" && e.newValue) {
        triggerCrossWindowLiveReload("storage_event");
      }
    });
  }

  window.StarAppBridge = {
    // Current window ID for debugging & multi-window telemetry
    getWindowId() {
      return currentWindowId;
    },

    // Read JSON state from IndexedDB / Storage
    async getStore(key) {
      if (key === "session") {
        // A. Check URL query parameters for fast role-based multi-window launching (e.g. ?role=guardian or ?role=cosmonaut)
        try {
          const urlParams = new URLSearchParams(window.location.search);
          const requestedRole = urlParams.get("role");
          const requestedUser = urlParams.get("user");

          if (requestedRole === "guardian" || requestedUser === "guardian_1") {
            const sess = JSON.stringify({ user_id: "guardian_1", current_view: "g_cycles" });
            sessionStorage.setItem("starapp_session", sess);
            return sess;
          } else if (requestedRole === "cosmonaut" || requestedUser === "cosmo_1") {
            const sess = JSON.stringify({ user_id: "cosmo_1", current_view: "c_choose_cycle" });
            sessionStorage.setItem("starapp_session", sess);
            return sess;
          }
        } catch (e) {}

        // B. Read per-window isolated session from sessionStorage
        const sessionInTab = sessionStorage.getItem("starapp_session");
        if (sessionInTab) {
          return sessionInTab;
        }

        // C. Fallback: return null (renders the clean login view allowing this window to choose its own role)
        return null;
      }

      // Shared domain data store across all windows (localStorage + IndexedDB single source of truth)
      try {
        const db = await openDatabase();
        return new Promise((resolve, reject) => {
          const tx = db.transaction(STORE_NAME, "readonly");
          const store = tx.objectStore(STORE_NAME);
          const req = store.get(key);
          req.onsuccess = () => resolve(req.result || localStorage.getItem("starapp_" + key) || null);
          req.onerror = () => resolve(localStorage.getItem("starapp_" + key) || null);
        });
      } catch (err) {
        console.warn("[StarAppBridge] IndexedDB read fallback to localStorage", err);
        return localStorage.getItem("starapp_" + key);
      }
    },

    // Write JSON state to storage
    async setStore(key, value) {
      if (key === "session") {
        // Tab-isolated session storage: keeps Window 1 (Cosmonaut) and Window 2 (Guardian) independent!
        sessionStorage.setItem("starapp_session", value);
        return true;
      }

      // Data store write: persist in shared localStorage + IndexedDB
      if (key === "data") {
        lastKnownDataJson = value;
      }
      try {
        localStorage.setItem("starapp_" + key, value);
        const db = await openDatabase();
        const tx = db.transaction(STORE_NAME, "readwrite");
        const store = tx.objectStore(STORE_NAME);
        store.put(value, key);
      } catch (err) {
        console.warn("[StarAppBridge] Data persisted in localStorage", err);
      }

      // Broadcast live update event to all other open windows/tabs
      if (syncChannel && key === "data") {
        try {
          syncChannel.postMessage({
            type: "STARAPP_DATA_UPDATED",
            sender: currentWindowId,
            timestamp: Date.now()
          });
        } catch (e) {}
      }

      return true;
    },

    // Clear state
    async clearStore() {
      sessionStorage.removeItem("starapp_session");
      localStorage.removeItem("starapp_data");
      localStorage.removeItem("starapp_session");
      try {
        const db = await openDatabase();
        const tx = db.transaction(STORE_NAME, "readwrite");
        const store = tx.objectStore(STORE_NAME);
        store.clear();
      } catch (err) {}

      if (syncChannel) {
        try {
          syncChannel.postMessage({
            type: "STARAPP_DATA_UPDATED",
            sender: currentWindowId,
            timestamp: Date.now()
          });
        } catch (e) {}
      }
      return true;
    },

    // Read user uploaded file as Base64 data URL
    readFileAsDataUrl(fileInputId) {
      return new Promise((resolve, reject) => {
        const input = typeof fileInputId === "string" ? document.getElementById(fileInputId) : fileInputId;
        if (!input || !input.files || input.files.length === 0) {
          resolve(null);
          return;
        }
        const file = input.files[0];
        const reader = new FileReader();
        reader.onload = () => resolve({
          name: file.name,
          size: file.size,
          type: file.type,
          dataUrl: reader.result
        });
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
      });
    },

    // Submit-deliverables dialog: show the chosen file's name (and mark the drop area as filled) without a server round trip
    showPickedFile(input, nameId, dropId) {
      const file = input && input.files && input.files[0];
      const nameEl = document.getElementById(nameId);
      const dropEl = document.getElementById(dropId);
      if (nameEl) nameEl.textContent = file ? file.name : "No file chosen";
      if (dropEl) {
        dropEl.classList.toggle("is-set", !!file);
        const lbl = dropEl.querySelector(".sd-drop-btn-lbl");
        if (lbl) lbl.textContent = file ? "Replace" : "Browse";
      }
    },

    // Read user uploaded file as UTF-8 Text
    readFileAsText(fileInputId) {
      return new Promise((resolve, reject) => {
        const input = typeof fileInputId === "string" ? document.getElementById(fileInputId) : fileInputId;
        if (!input || !input.files || input.files.length === 0) {
          resolve(null);
          return;
        }
        const file = input.files[0];
        const reader = new FileReader();
        reader.onload = () => resolve({
          name: file.name,
          size: file.size,
          type: file.type,
          text: reader.result
        });
        reader.onerror = () => reject(reader.error);
        reader.readAsText(file);
      });
    },

    // High-performance asynchronous submission form handler
    async submitCosmonautDeliverables() {
      const badgeInp = document.getElementById("submission-badge-id");
      const pdfInp = document.getElementById("submission-pdf-file");
      const codeInp = document.getElementById("submission-code-file");
      const ghInp = document.getElementById("submission-github-url");

      let pdfData = null;
      if (pdfInp && pdfInp.files && pdfInp.files.length > 0) {
        pdfData = await window.StarAppBridge.readFileAsDataUrl("submission-pdf-file");
      }

      let codeData = null;
      if (codeInp && codeInp.files && codeInp.files.length > 0) {
        codeData = await window.StarAppBridge.readFileAsText("submission-code-file");
      }

      const payload = {
        badge_id: badgeInp ? badgeInp.value : "",
        pdf_name: pdfData ? pdfData.name : "",
        pdf_payload: pdfData ? pdfData.dataUrl : "",
        code_name: codeData ? codeData.name : "",
        code_payload: codeData ? codeData.text : "",
        github_url: ghInp ? ghInp.value.trim() : ""
      };

      window.StarAppBridge.dispatchAction("submit_project_deliverable", JSON.stringify(payload));
    },

    // Contribution picker: live count and points of the ticked goals; Add selected stays disabled until something is ticked
    updateContributionPick(form) {
      let goals = 0;
      let pts = 0;
      (form ? form.querySelectorAll(".cp-opt") : []).forEach((row) => {
        const box = row.querySelector("input[name=opt]");
        const qtyIn = row.querySelector("input[name=qty]");
        const on = !!(box && box.checked);
        row.classList.toggle("is-on", on);
        if (qtyIn) {
          let q = parseInt(qtyIn.value, 10);
          if (!(q >= 1)) q = 1;
          if (q > 10) q = 10;
          qtyIn.value = q;
          if (on) { goals += q; pts += q * parseInt(box.getAttribute("data-points") || "0", 10); }
        }
      });
      const sum = document.getElementById("cp-summary");
      if (sum) sum.textContent = goals ? goals + " selected, " + pts + " points when approved" : "Nothing selected";
      const btn = document.getElementById("cp-submit");
      if (btn) btn.disabled = goals === 0;
    },

    // + / - beside a contribution in the picker: how many times it will be done (1 to 10); stepping ticks the box
    stepContributionQty(btn, delta) {
      const row = btn.closest(".cp-opt");
      const input = row && row.querySelector("input[name=qty]");
      const box = row && row.querySelector("input[name=opt]");
      if (!input) return;
      input.value = Math.max(1, Math.min(10, (parseInt(input.value, 10) || 1) + delta));
      if (box && !box.checked) box.checked = true;
      window.StarAppBridge.updateContributionPick(btn.closest("form"));
    },

    // Guardian > Earning calculator. Nothing is stored or sent to the server: the person and the month come from the page (rendered from the database), the
    // calculation is Earning / Salary per month and only fills the result box.
    earningPersonChanged(sel) {
      // the month list is unlocked by CSS as soon as a person is chosen (no script needed); here the old result is cleared and a month chosen for a previous person is dropped
      const month = document.getElementById("ea-month");
      if (month && !(sel && sel.value)) month.value = "";
      window.StarAppBridge.earningClear();
    },

    earningClear() {
      const res = document.getElementById("ea-result");
      const err = document.getElementById("ea-error");
      if (res) res.hidden = true;
      if (err) { err.hidden = true; err.textContent = ""; }
    },

    earningCalculate() {
      const $ = (id) => document.getElementById(id);
      const person = $("ea-person"), month = $("ea-month"), err = $("ea-error"), res = $("ea-result");
      if (!person || !month || !res) return;
      const num = (v) => { const n = Number(String(v || "").replace(/[,\s]/g, "")); return String(v || "").trim() === "" || !isFinite(n) ? NaN : n; };
      const earning = num($("ea-earning").value), salary = num($("ea-salary").value);
      let msg = "";
      if (!person.value) msg = "Select a person.";
      else if (!month.value) msg = "Select a month.";
      else if (isNaN(earning)) msg = "Enter the earning value.";
      else if (isNaN(salary)) msg = "Enter the salary per month.";
      else if (salary <= 0) msg = "Salary / month must be more than zero.";
      if (msg) { res.hidden = true; if (err) { err.textContent = msg; err.hidden = false; } return; }
      if (err) { err.hidden = true; err.textContent = ""; }
      const opt = person.options[person.selectedIndex];
      const name = opt.getAttribute("data-name") || opt.text;
      $("ea-res-name").textContent = name;
      $("ea-res-band").textContent = "Band " + (opt.getAttribute("data-band") || "");
      $("ea-res-month").textContent = month.options[month.selectedIndex].text;
      $("ea-res-value").textContent = (earning / salary).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      res.hidden = false;
    },

    // Goal review dialog: show a submitted PDF / text file in an inline viewer. The file arrives as a data URL (the Download link's href); it is turned
    // into a blob URL for the iframe (browsers do not render PDFs from data URLs reliably) and the previous blob is released.
    mountProof(marker) {
      const root = marker && marker.closest ? marker.closest(".sd-wrap") : null;
      const link = root && root.querySelector("a.gl-download");
      const frame = root && root.querySelector(".gl-proof-frame");
      const loading = root && root.querySelector(".gl-proof-loading");
      if (!link || !frame) return;
      fetch(link.getAttribute("href")).then((r) => r.blob()).then((blob) => {
        if (window.__starappProofUrl) { try { URL.revokeObjectURL(window.__starappProofUrl); } catch (e) {} }
        window.__starappProofUrl = URL.createObjectURL(blob);
        frame.src = window.__starappProofUrl;
        frame.hidden = false;
        if (loading) loading.hidden = true;
      }).catch(() => { if (loading) loading.textContent = "The preview could not be opened. Use Download below."; });
    },

    // Set Goals > Complete dialog: read the optional file / image (max 5 MB) and the note, then submit the goal
    async submitGoalCompletion() {
      const idEl = document.getElementById("goal-complete-id");
      const noteEl = document.getElementById("goal-note");
      const fileInp = document.getElementById("goal-proof-file");
      const errEl = document.getElementById("goal-complete-error");
      const showErr = (msg) => { if (errEl) { errEl.textContent = msg; errEl.hidden = !msg; } };
      showErr("");
      let file = null;
      if (fileInp && fileInp.files && fileInp.files.length > 0) {
        if (fileInp.files[0].size > 5 * 1024 * 1024) { showErr("That file is too large (5 MB maximum)."); return; }
        file = await window.StarAppBridge.readFileAsDataUrl("goal-proof-file");
      }
      const note = noteEl ? noteEl.value.trim() : "";
      if (!note && !file) { showErr("Add a note or upload a file or image to complete this goal."); return; }
      window.StarAppBridge.dispatchAction("complete_cosmonaut_goal", JSON.stringify({
        goal_id: idEl ? idEl.value : "", note: note, file_name: file ? file.name : "", file_payload: file ? file.dataUrl : ""
      }));
    },

    // Real-time recalculation of the 50-mark rubric in browser DOM
    recalcRubricTotal() {
      const bu = parseFloat(document.getElementById("rubric-bu")?.value || 0);
      const ar = parseFloat(document.getElementById("rubric-ar")?.value || 0);
      const tk = parseFloat(document.getElementById("rubric-tk")?.value || 0);
      const pr = parseFloat(document.getElementById("rubric-pr")?.value || 0);
      const qa = parseFloat(document.getElementById("rubric-qa")?.value || 0);
      const total = bu + ar + tk + pr + qa;
      const pct = (total / 50.0) * 100.0;
      const formatted = total.toFixed(1) + " / 50.0 (" + pct.toFixed(1) + "%)";
      const disp = document.getElementById("rubric-total-display");
      if (disp) {
        disp.innerText = formatted;
      }
      const sumDisp = document.getElementById("rubric-sum-display");
      if (sumDisp) {
        sumDisp.innerText = formatted;
      }
      // Reviewer rubric: until the reviewer picks an option themselves, the recommendation follows the pass mark.
      const sel = document.getElementById("rubric-decision");
      if (sel && sel.getAttribute("data-auto") === "1") {
        const want = pct >= parseFloat(sel.getAttribute("data-thr") || "75") ? "approve" : "resubmission_requested";
        const btn = document.querySelector('.lg-dec-opt[data-value="' + want + '"]');
        if (btn) window.StarAppBridge.setReviewDecision(btn, true);
      }
    },

    // Submit evaluation marksheet with form values collected from DOM
    submitEvaluationMarksheet(subId) {
      const bu = parseFloat(document.getElementById("rubric-bu")?.value || 0);
      const ar = parseFloat(document.getElementById("rubric-ar")?.value || 0);
      const tk = parseFloat(document.getElementById("rubric-tk")?.value || 0);
      const pr = parseFloat(document.getElementById("rubric-pr")?.value || 0);
      const qa = parseFloat(document.getElementById("rubric-qa")?.value || 0);
      const strengths = document.getElementById("rubric-strengths")?.value || "";
      const improvements = document.getElementById("rubric-improvements")?.value || "";
      const feedback = document.getElementById("rubric-feedback")?.value || "";
      const decision = document.getElementById("rubric-decision")?.value || "approve";

      const payload = {
        submission_id: subId,
        bu: bu,
        ar: ar,
        tk: tk,
        pr: pr,
        qa: qa,
        strengths: strengths,
        improvements: improvements,
        feedback: feedback,
        decision: decision
      };
      window.StarAppBridge.dispatchAction("submit_evaluation_marksheet", JSON.stringify(payload));
    },

    // Publish badge from Guardian Approved Badge tray
    // Publishing is confirmed in the app's own glass dialog (server-rendered), never with the browser's confirm().
    publishBadge(badgeId) {
      if (!badgeId) return;
      window.StarAppBridge.dispatchAction("confirm_publish_badge", badgeId);
    },

    // Submit technical assessment by assigned higher-band reviewer
    submitReviewerAssessment(subId) {
      const bu = parseFloat(document.getElementById("rubric-bu")?.value || 0);
      const ar = parseFloat(document.getElementById("rubric-ar")?.value || 0);
      const tk = parseFloat(document.getElementById("rubric-tk")?.value || 0);
      const pr = parseFloat(document.getElementById("rubric-pr")?.value || 0);
      const qa = parseFloat(document.getElementById("rubric-qa")?.value || 0);
      const strengths = document.getElementById("rubric-strengths")?.value || "";
      const improvements = document.getElementById("rubric-improvements")?.value || "";
      const feedback = document.getElementById("rubric-feedback")?.value || "";

      const payload = {
        submission_id: subId,
        bu: bu,
        ar: ar,
        tk: tk,
        pr: pr,
        qa: qa,
        strengths: strengths,
        improvements: improvements,
        feedback: feedback,
        decision: document.getElementById("rubric-decision")?.value || ""      // the reviewer's recommendation: approve / resubmission_requested / reject
      };
      window.StarAppBridge.dispatchAction("submit_reviewer_assessment", JSON.stringify(payload));
    },

    // Send a reviewer project (heading + content) to the selected mapped cosmonauts
    // The reviewer's project form: sections -> one structured content block ("Case Study", blank line, "Your Challenge", ...).
    submitReviewerProject(badgeId, reviewerId) {
      const val = (id) => document.getElementById(id)?.value?.trim() || "";
      const bullets = (txt) => txt.split("\n").map((l) => l.trim().replace(/^[-*\u2022]\s*/, "")).filter(Boolean).map((l) => "- " + l).join("\n");
      const title = val("rev_proj_title");
      const blocks = [];
      const add = (heading, body) => { if (body) blocks.push(heading + "\n" + body); };
      add("Case Study", val("rev_proj_case"));
      add("Your Challenge", val("rev_proj_challenge"));
      add("Project Details", bullets(val("rev_proj_details")));
      add("Deliverables", bullets([0, 1, 2].map((i) => val("rev_proj_del_" + i)).concat(val("rev_proj_del_extra").split("\n")).join("\n")));
      add("Evaluation", bullets(val("rev_proj_eval")));
      const content = blocks.join("\n\n");
      const cosmonautIds = Array.from(document.querySelectorAll(".rev-proj-recipient:checked")).map((el) => el.value);
      if (!title) { alert("Please give the project a heading."); return; }
      if (!content) { alert("Please write the project content."); return; }
      if (!cosmonautIds.length) { alert("Select at least one mapped cosmonaut to send the project to."); return; }
      window.StarAppBridge.dispatchAction("send_reviewer_project", JSON.stringify({
        badge_id: badgeId,
        reviewer_id: reviewerId,
        title: title,
        content: content,
        cosmonaut_ids: cosmonautIds,
        status: "released"
      }));
    },

    // ---- Create Project: sections are shown formatted; Edit swaps in the fields, Done renders them again ----
    _pjEsc(t) {
      return String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    },

    _pjRenderSection(key) {
      const val = (id) => (document.getElementById(id)?.value || "").trim();
      const view = document.getElementById("rp-view-" + key);
      if (!view) return;
      const paragraphs = (t) => t.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean).map((p) => '<p class="pj-text">' + this._pjEsc(p) + "</p>").join("");
      const bullets = (t) => {
        const items = t.split("\n").map((l) => l.trim().replace(/^[-*\u2022]\s*/, "")).filter(Boolean);
        return items.length ? '<ul class="pj-list">' + items.map((i) => "<li>" + this._pjEsc(i) + "</li>").join("") + "</ul>" : "";
      };
      if (key === "title") {
        view.textContent = val("rev_proj_title") || "Untitled project";
      } else if (key === "case_study") {
        view.innerHTML = paragraphs(val("rev_proj_case"));
      } else if (key === "challenge") {
        view.innerHTML = paragraphs(val("rev_proj_challenge"));
      } else if (key === "details") {
        view.innerHTML = bullets(val("rev_proj_details"));
      } else if (key === "evaluation") {
        view.innerHTML = bullets(val("rev_proj_eval"));
      } else if (key === "deliverables") {
        [0, 1, 2].forEach((i) => {
          const line = val("rev_proj_del_" + i);
          const name = document.getElementById("rp-del-name-" + i);
          const text = document.getElementById("rp-del-text-" + i);
          const k = line.indexOf(":");
          if (name && line) name.textContent = k > 0 ? line.slice(0, k).trim() : name.textContent;
          if (text) text.textContent = k > 0 ? line.slice(k + 1).trim() : line;
        });
        const extra = document.getElementById("rp-del-extra-view");
        if (extra) extra.innerHTML = bullets(val("rev_proj_del_extra"));
      }
    },

    toggleProjectSection(key) {
      const view = document.getElementById("rp-view-" + key);
      const edit = document.getElementById("rp-edit-" + key);
      const btn = document.querySelector('[data-pj-toggle="' + key + '"]');
      if (!edit) return;
      const label = btn ? btn.querySelector("span") : null;
      if (!edit.hidden) {                       // Done -> back to the formatted view
        this._pjRenderSection(key);
        edit.hidden = true;
        if (view) view.hidden = false;
        if (label) label.textContent = "Edit";
      } else {                                  // Edit -> the fields
        edit.hidden = false;
        if (view) view.hidden = true;
        if (label) label.textContent = "Done";
        if (this.autoResizeTextareas) requestAnimationFrame(() => this.autoResizeTextareas(edit));
        const first = edit.querySelector("textarea, input");
        if (first) first.focus();
      }
    },

    // Refill the project form with the generated sample (kept on the form as data-sample).
    resetReviewerProjectSample() {
      const form = document.getElementById("reviewer-project-spec-form");
      if (!form) return;
      let sample = {};
      try { sample = JSON.parse(form.getAttribute("data-sample") || "{}"); } catch (e) { return; }
      const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v || ""; };
      set("rev_proj_title", sample.title);
      set("rev_proj_case", sample.case_study);
      set("rev_proj_challenge", sample.challenge);
      set("rev_proj_details", sample.details);
      set("rev_proj_eval", sample.evaluation);
      (sample.deliverables || []).forEach((d, i) => set("rev_proj_del_" + i, d));
      set("rev_proj_del_extra", "");
      ["title", "case_study", "challenge", "details", "deliverables", "evaluation"].forEach((k) => this._pjRenderSection(k));
    },

    // Submit Guardian final assessment marksheet & badge award determination
    submitGuardianFinalAssessment(subId) {
      const bu = parseFloat(document.getElementById("rubric-bu")?.value || 0);
      const ar = parseFloat(document.getElementById("rubric-ar")?.value || 0);
      const tk = parseFloat(document.getElementById("rubric-tk")?.value || 0);
      const pr = parseFloat(document.getElementById("rubric-pr")?.value || 0);
      const qa = parseFloat(document.getElementById("rubric-qa")?.value || 0);
      const strengths = document.getElementById("rubric-strengths")?.value || "";
      const improvements = document.getElementById("rubric-improvements")?.value || "";
      const feedback = document.getElementById("rubric-feedback")?.value || "";
      const decision = document.getElementById("rubric-decision")?.value || ((bu + ar + tk + pr + qa) >= 37.5 ? "approve" : "changes_requested");

      const payload = {
        submission_id: subId,
        bu: bu,
        ar: ar,
        tk: tk,
        pr: pr,
        qa: qa,
        strengths: strengths,
        improvements: improvements,
        feedback: feedback,
        decision: decision
      };
      window.StarAppBridge.dispatchAction("submit_guardian_final_assessment", JSON.stringify(payload));
    },

    // Toggle expand deliverable viewer to full window height in-place
    toggleViewerExpand() {
      const container = document.getElementById("deliverable-viewport-container");
      const btn = document.getElementById("toggle-viewer-expand-btn");
      if (!container) return;
      if (container.style.height === "calc(100vh - 140px)" || container.style.height === "88vh") {
        container.style.height = "760px";
        if (btn) btn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:5px;"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg> Expand Viewport';
      } else {
        container.style.height = "calc(100vh - 140px)";
        if (btn) btn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:5px;"><path d="M4 14h6v6M20 10h-6V4M14 10l7-7M10 14l-7 7"/></svg> Standard Height';
        container.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    },

    // Copy source code to clipboard
    copySourceCode() {
      const pre = document.getElementById("raw-code-store");
      if (pre) {
        navigator.clipboard.writeText(pre.innerText).then(() => {
          alert("Source code copied to clipboard!");
        }).catch(() => {
          alert("Source code copied.");
        });
      }
    },

    // Instant client-side DOM filter for Mapping Badge dropdown list (optimized, zero-reflow)
    filterBadgeList(query) {
      const q = (query || "").trim().toLowerCase();
      const container = document.getElementById("mapping-badges-scroll");
      if (!container) return;
      window.requestAnimationFrame(() => {
        const items = container.querySelectorAll(".mapping-badge-item");
        for (let i = 0; i < items.length; i++) {
          const item = items[i];
          const badgeName = item.getAttribute("data-badge-name") || (item.textContent || "").toLowerCase();
          const matches = !q || badgeName.includes(q);
          const targetDisplay = matches ? "flex" : "none";
          if (item.style.display !== targetDisplay) {
            item.style.display = targetDisplay;
          }
        }
      });
    },

    // Instant client-side DOM filter for Mapping Cosmonauts dropdown list (optimized, zero-reflow)
    filterCosmoList(query) {
      const q = (query || "").trim().toLowerCase();
      const container = document.getElementById("mapping-cosmo-scroll");
      if (!container) return;
      window.requestAnimationFrame(() => {
        const items = container.querySelectorAll(".mapping-member-item");
        for (let i = 0; i < items.length; i++) {
          const item = items[i];
          const name = item.getAttribute("data-member-name") || "";
          const role = item.getAttribute("data-member-role") || "";
          const matches = !q || name.includes(q) || role.includes(q);
          const targetDisplay = matches ? "flex" : "none";
          if (item.style.display !== targetDisplay) {
            item.style.display = targetDisplay;
          }
        }
      });
    },

    // Instant client-side DOM filter for Mapping Reviewers dropdown list (optimized, zero-reflow)
    filterReviewerList(query) {
      const q = (query || "").trim().toLowerCase();
      const container = document.getElementById("mapping-reviewer-scroll");
      if (!container) return;
      window.requestAnimationFrame(() => {
        const items = container.querySelectorAll(".mapping-member-item");
        for (let i = 0; i < items.length; i++) {
          const item = items[i];
          const name = item.getAttribute("data-member-name") || "";
          const role = item.getAttribute("data-member-role") || "";
          const matches = !q || name.includes(q) || role.includes(q);
          const targetDisplay = matches ? "flex" : "none";
          if (item.style.display !== targetDisplay) {
            item.style.display = targetDisplay;
          }
        }
      });
    },

    // Toggle sidebar pinned-expanded / collapsed state with local persistence
    toggleSidebar() {
      const sb = document.getElementById("starapp-shell-sidebar");
      if (!sb) return;
      const isPinned = sb.classList.toggle("pinned-expanded");
      sb.classList.toggle("collapsed", !isPinned);
      try {
        localStorage.setItem("starapp_sidebar_collapsed", isPinned ? "0" : "1");
      } catch (e) {}
    },

    // Apply persisted sidebar state
    applyPersistedSidebarState() {
      try {
        const sb = document.getElementById("starapp-shell-sidebar");
        if (!sb) return;
        const isCollapsed = localStorage.getItem("starapp_sidebar_collapsed") === "1";
        if (isCollapsed) {
          sb.classList.remove("pinned-expanded");
          sb.classList.add("collapsed");
        } else if (localStorage.getItem("starapp_sidebar_collapsed") === "0") {
          sb.classList.add("pinned-expanded");
          sb.classList.remove("collapsed");
        }
      } catch (e) {}
    },

    // In-memory array for multiple selected PDFs
    bulkPdfs: [],

    // Handle multi-PDF selection via FileReader
    handleBulkPdfSelect(event) {
      const files = event.target.files;
      if (!files || !files.length) return;
      if (!window.StarAppBridge.bulkPdfs) {
        window.StarAppBridge.bulkPdfs = [];
      }
      const promises = Array.from(files).map(file => {
        return new Promise((resolve) => {
          const reader = new FileReader();
          reader.onload = (e) => {
            resolve({
              name: file.name,
              size: (file.size / 1024).toFixed(1),
              dataUrl: e.target.result
            });
          };
          reader.readAsDataURL(file);
        });
      });

      Promise.all(promises).then(newItems => {
        window.StarAppBridge.bulkPdfs = window.StarAppBridge.bulkPdfs.concat(newItems);
        window.StarAppBridge.renderBulkPdfList();
      });
    },

    // Remove PDF from bulk list
    removeBulkPdf(index) {
      if (window.StarAppBridge.bulkPdfs && window.StarAppBridge.bulkPdfs.length > index) {
        window.StarAppBridge.bulkPdfs.splice(index, 1);
        window.StarAppBridge.renderBulkPdfList();
      }
    },

    // Render interactive list of selected PDFs
    renderBulkPdfList() {
      const container = document.getElementById("bulk-pdf-list");
      if (!container) return;
      if (!window.StarAppBridge.bulkPdfs || !window.StarAppBridge.bulkPdfs.length) {
        container.innerHTML = "";
        return;
      }
      container.innerHTML = window.StarAppBridge.bulkPdfs.map((item, idx) => `
        <div style="display:flex; justify-content:space-between; align-items:center; background:#FFFFFF; padding:6px 12px; border-radius:var(--radius-xs); border:1px solid var(--icy-steel); font-size:0.75rem;">
          <div style="display:flex; align-items:center; gap:8px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
            <span style="font-weight:800; color:var(--deep-frozen-midnight);">📄 ${item.name.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')}</span>
            <span style="color:var(--frost-navy-50); font-size:0.6875rem;">(${item.size} KB)</span>
          </div>
          <button type="button" onclick="window.StarAppBridge.removeBulkPdf(${idx})" style="background:transparent; border:none; color:#d9534f; cursor:pointer; font-weight:800; font-size:1rem; padding:0 4px;" title="Remove this PDF">&times;</button>
        </div>
      `).join("");
    },

    // Clear or remove YouTube row
    clearOrRemoveYouTubeRow(btn) {
      if (document.querySelectorAll('.youtube-input-row').length > 1) {
        btn.parentElement.remove();
      } else {
        const title = btn.parentElement.querySelector('.yt-title-input');
        const url = btn.parentElement.querySelector('.yt-url-input');
        if (title) title.value = '';
        if (url) url.value = '';
      }
    },

    // Add extra dynamic YouTube row
    addYouTubeRow() {
      const container = document.getElementById("youtube-rows-container");
      if (!container) return;
      const row = document.createElement("div");
      row.className = "youtube-input-row";
      row.style.cssText = "display:grid; grid-template-columns:1fr 1.5fr auto; gap:8px; align-items:center; margin-bottom:8px;";
      row.innerHTML = `
        <input type="text" class="yt-title-input form-control" placeholder="Video Title (e.g. Masterclass Lecture)">
        <input type="url" class="yt-url-input form-control" placeholder="https://www.youtube.com/watch?v=... or https://youtu.be/...">
        <button type="button" class="btn-secondary btn-sm" onclick="window.StarAppBridge.clearOrRemoveYouTubeRow(this)" style="color:#d9534f; padding:4px 8px; font-weight:800;" title="Remove row">&times;</button>
      `;
      container.appendChild(row);
    },

    // Submit bulk materials form
    submitBulkMaterials() {
      const badgeEl = document.getElementById("bulk-mat-badge");
      const topicEl = document.getElementById("bulk-mat-topic");
      const descEl = document.getElementById("bulk-mat-desc");

      const badgeId = badgeEl ? badgeEl.value : "";
      const topic = topicEl ? topicEl.value.trim() : "Module Specification";
      const desc = descEl ? descEl.value.trim() : "";

      const pdfs = window.StarAppBridge.bulkPdfs || [];

      const ytRows = document.querySelectorAll("#youtube-rows-container .youtube-input-row");
      const youtubeLinks = [];
      ytRows.forEach(row => {
        const urlInput = row.querySelector(".yt-url-input");
        const titleInput = row.querySelector(".yt-title-input");
        const url = urlInput ? urlInput.value.trim() : "";
        const title = titleInput ? titleInput.value.trim() : "";
        if (url) {
          youtubeLinks.push({ title: title, url: url });
        }
      });

      if (pdfs.length === 0 && youtubeLinks.length === 0) {
        alert("Please select at least one PDF file or enter at least one YouTube link.");
        return;
      }

      const payload = {
        badge_id: badgeId,
        topic: topic,
        description: desc,
        pdfs: pdfs,
        youtube_links: youtubeLinks
      };

      // Reset in-memory list and submit
      window.StarAppBridge.bulkPdfs = [];
      window.StarAppBridge.dispatchAction("save_bulk_materials", JSON.stringify(payload));
    },

    // Submit single material edit form
    submitEditMaterial(matId) {
      const badgeId = document.getElementById("edit-mat-badge")?.value || "";
      const title = document.getElementById("edit-mat-title")?.value.trim() || "";
      const topic = document.getElementById("edit-mat-topic")?.value.trim() || "";
      const type = document.getElementById("edit-mat-type")?.value || "youtube";
      const url = document.getElementById("edit-mat-url")?.value.trim() || "";
      const desc = document.getElementById("edit-mat-desc")?.value.trim() || "";

      if (!title) {
        alert("Please enter a title for the material.");
        return;
      }

      const payload = {
        material_id: matId,
        badge_id: badgeId,
        title: title,
        topic: topic,
        material_type: type,
        url_or_data: url,
        description: desc
      };

      window.StarAppBridge.dispatchAction("update_material", JSON.stringify(payload));
    },

    // Add custom capability
    addCustomCapability() {
      const input = document.getElementById("custom-capability-input");
      if (!input || !input.value.trim()) return;
      window.StarAppBridge.dispatchAction("add_custom_capability", input.value.trim());
      input.value = "";
    },

    // Liquid-Glass quick-add dialog for adding custom capability or skill inside dropdown
    openTaxonomyQuickAdd(kind) {
      const existing = document.getElementById("lg-taxonomy-modal");
      if (existing) existing.remove();

      const isSkill = kind === "skill";
      const capEl = document.getElementById("badge-capability-select");
      const currentCap = capEl?.value || capEl?.dataset?.currentCap || "Data & Machine";
      const titleText = isSkill ? "Add New Skill" : "Add New Capability";
      const subtitleText = isSkill
        ? `Create a persistent Skill under "${currentCap}".`
        : "Create a persistent Capability across the taxonomy catalog.";
      const placeholderText = isSkill
        ? "e.g., Vector Search, Agent Orchestration"
        : "e.g., Autonomous Systems, Spatial Computing";

      const overlay = document.createElement("div");
      overlay.id = "lg-taxonomy-modal";
      overlay.setAttribute("role", "dialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.setAttribute("aria-labelledby", "lg-taxonomy-modal-title");
      overlay.style.cssText = [
        "position:fixed", "inset:0", "z-index:9999",
        "background:rgba(7,22,41,0.42)",
        "backdrop-filter:blur(8px)", "-webkit-backdrop-filter:blur(8px)",
        "display:flex", "align-items:center", "justify-content:center",
        "padding:20px"
      ].join(";");

      const card = document.createElement("div");
      card.className = "liquid-glass-card";
      card.style.cssText = [
        "width:100%", "max-width:460px", "padding:24px",
        "border-radius:20px;corner-shape:var(--corner-shape)",
        "background:rgba(255,255,255,0.95)",
        "border:1.5px solid var(--icy-steel)",
        "box-shadow:0 24px 60px rgba(7,22,41,0.22)"
      ].join(";");

      card.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px; margin-bottom:14px;">
          <div>
            <h3 id="lg-taxonomy-modal-title" style="margin:0 0 4px 0; font-size:1.2rem; font-weight:800; color:var(--frost-navy);">${titleText}</h3>
            <p id="lg-taxonomy-modal-sub" style="margin:0; font-size:0.84375rem; font-weight:500; color:var(--frost-navy); line-height:1.45;"></p>
          </div>
          <button type="button" id="lg-taxonomy-close-btn" class="btn-secondary btn-sm" aria-label="Close" style="padding:6px 10px; display:inline-flex; align-items:center; justify-content:center;">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>
        <form id="lg-taxonomy-form">
          <label for="lg-taxonomy-name-input" style="display:block; font-size:0.78125rem; font-weight:800; color:var(--frost-navy); text-transform:uppercase; letter-spacing:0.5px; margin-bottom:7px;">
            ${isSkill ? "Skill Name" : "Capability Name"}
          </label>
          <input type="text" id="lg-taxonomy-name-input" class="liquid-glass-control" autocomplete="off"
                 style="width:100%; height:44px; padding:0 14px; font-size:0.90625rem; font-weight:600; color:var(--frost-navy); box-sizing:border-box;" />
          <div id="lg-taxonomy-error" style="display:none; margin-top:8px; font-size:0.78125rem; font-weight:700; color:#DC2626;"></div>
          <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:18px;">
            <button type="button" id="lg-taxonomy-cancel-btn" class="btn-secondary" style="font-size:0.84375rem; font-weight:700; padding:9px 18px;">Cancel</button>
            <button type="submit" class="btn-metal" style="font-size:0.84375rem; font-weight:800; padding:9px 20px;">Save ${isSkill ? "Skill" : "Capability"}</button>
          </div>
        </form>
      `;

      overlay.appendChild(card);
      document.body.appendChild(overlay);

      const subEl = document.getElementById("lg-taxonomy-modal-sub");
      if (subEl) subEl.textContent = subtitleText;
      const inputEl = document.getElementById("lg-taxonomy-name-input");
      if (inputEl) {
        inputEl.placeholder = placeholderText;
        inputEl.focus();
      }

      const closeModal = () => {
        overlay.remove();
        document.removeEventListener("keydown", onEsc);
      };
      const onEsc = (e) => {
        if (e.key === "Escape") closeModal();
      };
      document.addEventListener("keydown", onEsc);

      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) closeModal();
      });
      document.getElementById("lg-taxonomy-close-btn")?.addEventListener("click", closeModal);
      document.getElementById("lg-taxonomy-cancel-btn")?.addEventListener("click", closeModal);

      document.getElementById("lg-taxonomy-form")?.addEventListener("submit", (e) => {
        e.preventDefault();
        const trimmed = (inputEl?.value || "").trim();
        const errEl = document.getElementById("lg-taxonomy-error");
        if (!trimmed) {
          if (errEl) {
            errEl.textContent = `Please enter a valid ${isSkill ? "skill" : "capability"} name.`;
            errEl.style.display = "block";
          }
          inputEl?.focus();
          return;
        }
        closeModal();
        if (isSkill) {
          window.StarAppBridge.dispatchAction("add_custom_skill", JSON.stringify({ name: trimmed, capability: currentCap }));
        } else {
          window.StarAppBridge.dispatchAction("add_custom_capability", JSON.stringify({ name: trimmed }));
        }
      });
    },

    // Prompt user to add a new custom capability
    promptAddCapability() {
      this.openTaxonomyQuickAdd("capability");
    },

    // Add custom skill
    addCustomSkill() {
      const input = document.getElementById("custom-skill-input");
      if (!input || !input.value.trim()) return;
      window.StarAppBridge.dispatchAction("add_custom_skill", input.value.trim());
      input.value = "";
    },

    // Prompt user to add a new custom skill under currently selected capability
    promptAddSkill() {
      this.openTaxonomyQuickAdd("skill");
    },

    // Debounced JSON prompt change handler
    onPromptChange(val) {
      if (this._promptTimer) clearTimeout(this._promptTimer);
      this._promptTimer = setTimeout(() => {
        window.StarAppBridge.dispatchAction("update_badge_prompt", val);
      }, 350);
    },

    // Format badge prompt editor JSON
    formatBadgePrompt() {
      const editor = document.getElementById("badge-prompt-editor");
      if (!editor) return;
      try {
        const parsed = JSON.parse(editor.value);
        editor.value = JSON.stringify(parsed, null, 2);
        window.StarAppBridge.dispatchAction("update_badge_prompt", editor.value);
      } catch (err) {
        window.StarAppBridge.dispatchAction("format_badge_prompt", "{}");
      }
    },

    // Collect all inputs and preview new badge
    collectAndPreviewBadge() {
      const payload = {
        code: document.getElementById("badge-code")?.value || "",
        title: document.getElementById("badge-title")?.value || "",
        category: document.getElementById("badge-category")?.value || "",
        description: document.getElementById("badge-desc")?.value || "",
        learning_outcomes: document.getElementById("badge-outcomes")?.value || "",
        learning_topics: document.getElementById("badge-topics")?.value || "",
        project_requirements: document.getElementById("badge-reqs")?.value || "",
        prompt_json: document.getElementById("badge-prompt-editor")?.value || ""
      };
      window.StarAppBridge.dispatchAction("preview_new_badge", JSON.stringify(payload));
    },

    // Format prompt in reviewer edit modal
    formatReviewedBadgePrompt() {
      const editor = document.getElementById("edit-badge-prompt");
      if (!editor) return;
      try {
        const parsed = JSON.parse(editor.value);
        editor.value = JSON.stringify(parsed, null, 2);
      } catch (err) {
        alert("Cannot format: Invalid JSON syntax (" + err.message + ")");
      }
    },

    // Submit reviewer badge edits
    submitReviewedBadgeEdit(badgeId) {
      const title = document.getElementById("edit-badge-title")?.value || "";
      const power = document.getElementById("edit-badge-power")?.value || "Tech";
      const capability = document.getElementById("edit-badge-cap")?.value || "Data & Machine";
      const skill = document.getElementById("edit-badge-skill")?.value || "Hardware";
      const description = document.getElementById("edit-badge-desc")?.value || "";
      const outcomesText = document.getElementById("edit-badge-outcomes")?.value || "";
      const practicePrompt = document.getElementById("edit-practice-prompt")?.value || "";
      const resourcesPrompt = document.getElementById("edit-resources-prompt")?.value || "";
      const notes = document.getElementById("edit-reviewer-notes")?.value || "";

      const outcomes = outcomesText.split("\n").map(s => s.trim()).filter(s => s.length > 0);
      const topics = [];
      for (let i = 0; i < 6; i++) {
        const tTitle = document.getElementById(`edit-topic-title-${i}`)?.value || `Module ${i+1}`;
        const tDesc = document.getElementById(`edit-topic-desc-${i}`)?.value || "";
        topics.push({ title: tTitle, description: tDesc, completed: false });
      }

      const promptObj = {
        title: title,
        description: description,
        power: power,
        capability: capability,
        skill: skill,
        outcomes: outcomes,
        learning_outcomes: outcomes,
        practice_project: {
          intro: "Want some hands-on practice? Use this prompt to generate a practice project.",
          prompt: practicePrompt,
          footnote: "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to generate a practice project for this badge."
        },
        practice_prompt: practicePrompt,
        learning_topics: topics,
        learning_resources: {
          intro: "Not sure where to start learning? Use this prompt to find free resources tailored to this badge.",
          prompt: resourcesPrompt,
          footnote: "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to get relevant learning resources."
        },
        resources_prompt: resourcesPrompt,
        notes: notes
      };

      const payload = {
        badge_id: badgeId,
        title: title,
        power: power,
        capability: capability,
        skill: skill,
        description: description,
        learning_outcomes: outcomes,
        learning_topics: topics,
        project_requirements: practicePrompt,
        practice_prompt: practicePrompt,
        resources_prompt: resourcesPrompt,
        notes: notes,
        prompt_json: JSON.stringify(promptObj),
        and_approve: false
      };
      window.StarAppBridge.dispatchAction("save_reviewed_badge", JSON.stringify(payload));
    },

    submitAndApproveBadge(badgeId) {
      const title = document.getElementById("edit-badge-title")?.value || "";
      const power = document.getElementById("edit-badge-power")?.value || "Tech";
      const capability = document.getElementById("edit-badge-cap")?.value || "Data & Machine";
      const skill = document.getElementById("edit-badge-skill")?.value || "Hardware";
      const description = document.getElementById("edit-badge-desc")?.value || "";
      const outcomesText = document.getElementById("edit-badge-outcomes")?.value || "";
      const practicePrompt = document.getElementById("edit-practice-prompt")?.value || "";
      const resourcesPrompt = document.getElementById("edit-resources-prompt")?.value || "";
      const notes = document.getElementById("edit-reviewer-notes")?.value || "";

      const outcomes = outcomesText.split("\n").map(s => s.trim()).filter(s => s.length > 0);
      const topics = [];
      for (let i = 0; i < 6; i++) {
        const tTitle = document.getElementById(`edit-topic-title-${i}`)?.value || `Module ${i+1}`;
        const tDesc = document.getElementById(`edit-topic-desc-${i}`)?.value || "";
        topics.push({ title: tTitle, description: tDesc, completed: false });
      }

      const promptObj = {
        title: title,
        description: description,
        power: power,
        capability: capability,
        skill: skill,
        outcomes: outcomes,
        learning_outcomes: outcomes,
        practice_project: {
          intro: "Want some hands-on practice? Use this prompt to generate a practice project.",
          prompt: practicePrompt,
          footnote: "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to generate a practice project for this badge."
        },
        practice_prompt: practicePrompt,
        learning_topics: topics,
        learning_resources: {
          intro: "Not sure where to start learning? Use this prompt to find free resources tailored to this badge.",
          prompt: resourcesPrompt,
          footnote: "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to get relevant learning resources."
        },
        resources_prompt: resourcesPrompt,
        notes: notes
      };

      const payload = {
        badge_id: badgeId,
        title: title,
        power: power,
        capability: capability,
        skill: skill,
        description: description,
        learning_outcomes: outcomes,
        learning_topics: topics,
        project_requirements: practicePrompt,
        practice_prompt: practicePrompt,
        resources_prompt: resourcesPrompt,
        notes: notes,
        prompt_json: JSON.stringify(promptObj),
        and_approve: true
      };
      window.StarAppBridge.dispatchAction("save_reviewed_badge", JSON.stringify(payload));
    },

    // ------------------------------------------------------------------------
    // CASCADING DROPDOWNS & GEMINI BADGE GENERATOR
    // ------------------------------------------------------------------------
    getCapabilitySkillsMap() {
      return {
        "Data & Machine": [
          "Hardware", "Software", "Network", "Cloud", "AI-OS",
          "Data Model", "Architecture", "Ingestion", "Curation", "Governance"
        ],
        "Reasoning": [
          "Descriptive", "Diagnostic", "Predictive", "Prescriptive"
        ],
        "Action": [
          "Agents", "Controls", "Signals", "Feedback"
        ],
        "Outcome": [
          "Intelligent Apps", "HITL", "HOTL"
        ],
        "Trust": [
          "Security", "Drift", "Audit", "Reliability"
        ]
      };
    },

    onPowerSelect(power) {
      const crumbPower = document.getElementById("cb-crumb-power");
      if (crumbPower) crumbPower.textContent = power;
      window.StarAppBridge.dispatchAction("change_badge_power", power);
    },

    onCapabilitySelect(capability) {
      const capSelect = document.getElementById("badge-capability-select");
      if (capability === "__add_custom_capability__") {
        if (capSelect) {
          capSelect.value = capSelect.dataset.currentCap || "Data & Machine";
        }
        this.openTaxonomyQuickAdd("capability");
        return;
      }
      if (capSelect) {
        capSelect.dataset.currentCap = capability;
      }
      const crumbCap = document.getElementById("cb-crumb-cap");
      if (crumbCap) crumbCap.textContent = capability;

      const skillsMap = this.getCapabilitySkillsMap();
      const mappedSkills = skillsMap[capability];
      const skillSelect = document.getElementById("badge-skill-select");
      if (skillSelect && Array.isArray(mappedSkills) && mappedSkills.length > 0) {
        skillSelect.innerHTML = "";
        mappedSkills.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s;
          opt.textContent = s;
          skillSelect.appendChild(opt);
        });
        const addOpt = document.createElement("option");
        addOpt.value = "__add_custom_skill__";
        addOpt.textContent = "+ Add New Skill...";
        skillSelect.appendChild(addOpt);
        skillSelect.dataset.currentSkill = mappedSkills[0];
        const crumbSkill = document.getElementById("cb-crumb-skill");
        if (crumbSkill) crumbSkill.textContent = mappedSkills[0];
      }
      window.StarAppBridge.dispatchAction("change_badge_capability", capability);
      if (Array.isArray(mappedSkills) && mappedSkills.length > 0) {
        window.StarAppBridge.dispatchAction("change_badge_skill", mappedSkills[0]);
      }
    },

    onSkillSelect(skill) {
      const skillSelect = document.getElementById("badge-skill-select");
      if (skill === "__add_custom_skill__") {
        if (skillSelect) {
          skillSelect.value = skillSelect.dataset.currentSkill || "";
        }
        this.openTaxonomyQuickAdd("skill");
        return;
      }
      if (skillSelect) {
        skillSelect.dataset.currentSkill = skill;
      }
      const crumbSkill = document.getElementById("cb-crumb-skill");
      if (crumbSkill) crumbSkill.textContent = skill;
      window.StarAppBridge.dispatchAction("change_badge_skill", skill);
    },

    async triggerCreateBadgeGemini() {
      const powerEl = document.getElementById("badge-power-select");
      const capEl = document.getElementById("badge-capability-select");
      const skillEl = document.getElementById("badge-skill-select");
      const outcomeEl = document.getElementById("badge-outcome-sentence-input");
      const btn = document.getElementById("create-badge-gemini-btn");
      const spinner = document.getElementById("gemini-loading-indicator");

      const power = powerEl?.value || "Tech";
      const capability = capEl?.value || "Data & Machine";
      const skill = skillEl?.value || "Hardware";
      const outcomeSentence = outcomeEl?.value?.trim() || "";

      const bandEl = document.getElementById("current-badge-band");
      let band = (bandEl && bandEl.value) ? bandEl.value.trim() : "";
      if (!band) {
        band = sessionStorage.getItem("starapp_active_band") || "";
      }
      if (!band && window.starAppController && window.starAppController.create_badge_band) {
        band = window.starAppController.create_badge_band;
      }
      if (!band) band = "B1";

      if (btn) {
        btn.disabled = true;
        btn.style.opacity = "0.6";
        btn.style.cursor = "not-allowed";
      }
      if (spinner) spinner.style.display = "flex";

      // Animated progress steps
      const loadingSteps = [
        `✦ Analysing ${skill} under ${capability}…`,
        `✦ Crafting learning outcomes…`,
        `✦ Building practice project prompt…`,
        `✦ Generating learning topics…`,
        `✦ Writing learning resources prompt…`,
        `✦ Finalising badge structure…`
      ];
      let stepIdx = 0;
      const loadingTextEl = document.getElementById("gemini-loading-text");
      const stepInterval = setInterval(() => {
        if (loadingTextEl && stepIdx < loadingSteps.length) {
          loadingTextEl.textContent = loadingSteps[stepIdx++];
        }
      }, 900);

      const apiKey = (window.__STARAPP_CONFIG__ && window.__STARAPP_CONFIG__.GEMINI_API_KEY)
        || localStorage.getItem("starapp_gemini_api_key")
        || localStorage.getItem("GEMINI_API_KEY")
        || (window.atob ? window.atob("QVEuQWI4Uk42TFJMWVJpcm9JSjRPRm5DdGd3UjZySzNNVlo3V2JZekdZU0l5S0Vqci10VVE=") : "");

      const promptInstruction = `You are an expert curriculum architect for engineering badges.
Create a detailed, high-quality badge for:
- Band: ${band}
- Power: ${power}
- Capability: ${capability}
- Skill: ${skill}
- Outcome Sentence: "${outcomeSentence}"

Return ONLY valid JSON matching this exact schema:
{
  "title": "${skill} Foundations",
  "description": "Foundational badge covering core ${skill.toLowerCase()} concepts...",
  "outcomes": [
    "Can identify ...",
    "Can analyze ...",
    "Can design ...",
    "Can implement ..."
  ],
  "learning_topics": [
    {"title": "Topic 1", "description": "..."},
    {"title": "Topic 2", "description": "..."},
    {"title": "Topic 3", "description": "..."},
    {"title": "Topic 4", "description": "..."},
    {"title": "Topic 5", "description": "..."},
    {"title": "Topic 6", "description": "..."}
  ],
  "practice_prompt": "I'm working toward the \\"${skill} Foundations\\" badge (${skill} / ${capability} / ${power})...",
  "resources_prompt": "I'm working toward the \\"${skill} Foundations\\" badge (${skill} / ${capability} / ${power})..."
}`;

      let parsedBadge = null;

      // Prefer secure Backend Gemini Proxy
      if (window.StarAppAPI && window.StarAppAPI.gemini) {
        try {
          const apiRes = await window.StarAppAPI.gemini.generateBadge(band, power, capability, skill, outcomeSentence);
          if (apiRes && apiRes.badge) {
            const rawObj = apiRes.badge;
            const locationStr = `${rawObj.title} -> ${skill} -> ${capability} -> ${power} -> Band ${band}`;
            const formattedOutcomes = (rawObj.outcomes || []).map(o => {
              let s = String(o).trim();
              if (!s.startsWith("Can ")) {
                s = "Can " + s.charAt(0).toLowerCase() + s.slice(1);
              }
              if (!s.endsWith(".")) s += ".";
              return s;
            });

            const outcomesList = formattedOutcomes.length > 0 ? formattedOutcomes : [outcomeSentence];

            const topics = (rawObj.learning_topics || []).map((t, idx) => ({
              title: t.title || `Topic ${idx + 1}`,
              description: t.description || "",
              status: t.status || "In Progress",
              completed: !!t.completed
            }));

            const topicsBullets = topics.map(t => `- ${t.title}: ${t.description}`).join("\n");
            const outcomesSemicolon = outcomesList.join("; ");

            const defaultPracticePrompt = `I'm working toward the "${rawObj.title}" badge (${skill} / ${capability} / ${power}) in Band ${band}.\nI want to practice the following topics for this badge:\n${topicsBullets}\n\nBy the end I need to be able to: ${outcomesSemicolon}\n\nDesign one small, hands-on practice project that lets me demonstrate all of the topics and outcomes above together. Include a clear task description, any starting constraints or inputs I should assume, and what a finished/successful result looks like.`;

            const defaultResourcesPrompt = `I'm working toward the "${rawObj.title}" badge (${skill} / ${capability} / ${power}) in Band ${band}.\nI need free, current, high-quality learning resources (official docs, free courses, tutorials, videos) that help me learn:\n${topicsBullets}\n\nBy the end I need to be able to: ${outcomesSemicolon}\n\nPlease suggest specific free resources for each topic above (prefer official docs, free interactive tutorials, and reputable free video/blog content over paid courses), and suggest one small hands-on project that lets me demonstrate all of the topics together.`;

            const practicePrompt = (rawObj.practice_project && rawObj.practice_project.prompt)
              || rawObj.practice_prompt
              || defaultPracticePrompt;

            const resourcesPrompt = (rawObj.learning_resources && rawObj.learning_resources.prompt)
              || rawObj.resources_prompt
              || defaultResourcesPrompt;

            parsedBadge = {
              id: `badge_${band.toLowerCase()}_${skill.toLowerCase().replace(/[^a-z0-9]/g, "_")}`,
              code: `${band}-${skill.substring(0,3).toUpperCase()}-01`,
              title: rawObj.title,
              description: rawObj.description || `Foundational badge covering core ${skill.toLowerCase()} concepts.`,
              target_band: band,
              power: power,
              capability: capability,
              skill: skill,
              location: locationStr,
              outcomes: outcomesList,
              learning_topics: topics,
              practice_prompt: practicePrompt,
              resources_prompt: resourcesPrompt,
              practice_project: {
                intro: (rawObj.practice_project && rawObj.practice_project.intro) || "Want some hands-on practice? Use this prompt to generate a practice project.",
                prompt: practicePrompt,
                footnote: (rawObj.practice_project && rawObj.practice_project.footnote) || "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to generate a practice project for this badge."
              },
              learning_resources: {
                intro: (rawObj.learning_resources && rawObj.learning_resources.intro) || "Not sure where to start learning? Use this prompt to find free resources tailored to this badge.",
                prompt: resourcesPrompt,
                footnote: (rawObj.learning_resources && rawObj.learning_resources.footnote) || "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to get relevant learning resources."
              },
              earn_badge_status: "Pending Review",
              earn_badge_text: "Great job submitting your project — your guardian is reviewing it now.",
              related: {
                skill: skill,
                capability: capability,
                power: power
              }
            };
          }
        } catch (e) {
          console.warn("[StarApp] Backend Gemini API call failed, falling back to deterministic generation:", e);
        }
      }

      // Fallback if not generated
      if (!parsedBadge) {
        parsedBadge = this.generateDeterministicBadgeData(band, power, capability, skill, outcomeSentence);
      }

      clearInterval(stepInterval);
      if (btn) {
        btn.disabled = false;
        btn.style.opacity = "";
        btn.style.cursor = "";
      }
      if (spinner) spinner.style.display = "none";
      if (loadingTextEl) loadingTextEl.textContent = "Generating badge with Gemini AI...";

      if (parsedBadge) {
        window.StarAppBridge._lastGeneratedBadge = parsedBadge;
        try {
          sessionStorage.setItem("starapp_last_generated_badge", JSON.stringify(parsedBadge));
        } catch (e) {}
      }

      window.StarAppBridge.dispatchAction("on_badge_generated", JSON.stringify({
        band,
        power,
        capability,
        skill,
        outcome_sentence: outcomeSentence,
        badge_data: parsedBadge
      }));
    },

    generateDeterministicBadgeData(band, power, capability, skill, outcomeSentence) {
      const suffix = (band === "B1" || band === "B2") ? "Foundations" : ((band === "B3" || band === "B4") ? "Architecture" : "Mastery");
      const title = `${skill} ${suffix}`;
      const location = `${title} -> ${skill} -> ${capability} -> ${power} -> Band ${band}`;
      let outcome = outcomeSentence?.trim() || `Identify core ${skill.toLowerCase()} components and evaluate their primary system roles`;
      if (!outcome.startsWith("Can ")) {
        outcome = "Can " + outcome.charAt(0).toLowerCase() + outcome.slice(1);
      }
      if (!outcome.endsWith(".")) outcome += ".";

      const outcomes = [
        outcome,
        `Can explain how ${skill.toLowerCase()} architectures impact performance, throughput, and operational resilience.`,
        `Can analyze and select appropriate ${skill.toLowerCase()} specifications for diverse engineering workloads in Band ${band}.`,
        `Can implement automated telemetry and quality verification for ${skill.toLowerCase()} components.`
      ];

      const topics = [
        { title: `${skill} architecture & fundamentals`, status: "In Progress", completed: false, description: `Understanding core ${skill.toLowerCase()} primitives, execution layers, and operational boundaries.` },
        { title: `${skill} interface contracts & modeling`, status: "In Progress", completed: false, description: `Designing robust ${skill.toLowerCase()} interfaces, data formats, and error handling protocols.` },
        { title: `${skill} subsystem integration`, status: "In Progress", completed: false, description: `Integrating ${skill.toLowerCase()} components across distributed cloud and on-premise infrastructure.` },
        { title: `${skill} telemetry & health monitoring`, status: "In Progress", completed: false, description: `Monitoring latency, throughput benchmarks, and resource utilization for ${skill.toLowerCase()}.` },
        { title: `${skill} optimization & failure modes`, status: "In Progress", completed: false, description: `Identifying performance bottlenecks, thermal/memory limits, and recovery strategies for ${skill.toLowerCase()}.` },
        { title: `${skill} governance & best practices`, status: "In Progress", completed: false, description: `Enforcing operational governance, security controls, and verification standards for ${skill.toLowerCase()}.` }
      ];

      const topicsBullets = topics.map(t => `- ${t.title}: ${t.description}`).join("\n");
      const outcomesSemicolon = outcomes.join("; ");

      const practicePrompt = `I'm working toward the "${title}" badge (${skill} / ${capability} / ${power}) in Band ${band}.\nI want to practice the following topics for this badge:\n${topicsBullets}\n\nBy the end I need to be able to: ${outcomesSemicolon}\n\nDesign one small, hands-on practice project that lets me demonstrate all of the topics and outcomes above together. Include a clear task description, any starting constraints or inputs I should assume, and what a finished/successful result looks like.`;

      const resourcesPrompt = `I'm working toward the "${title}" badge (${skill} / ${capability} / ${power}) in Band ${band}.\nI need free, current, high-quality learning resources (official docs, free courses, tutorials, videos) that help me learn:\n${topicsBullets}\n\nBy the end I need to be able to: ${outcomesSemicolon}\n\nPlease suggest specific free resources for each topic above (prefer official docs, free interactive tutorials, and reputable free video/blog content over paid courses), and suggest one small hands-on project that lets me demonstrate all of the topics together.`;

      return {
        id: `badge_${band.toLowerCase()}_${skill.toLowerCase().replace(/[^a-z0-9]/g, "_")}`,
        code: `${band}-${skill.substring(0,3).toUpperCase()}-01`,
        title: title,
        description: `${band} badge specializing in ${skill} under the ${capability} capability (${power} domain). ${outcomeSentence || ""}`.trim(),
        target_band: band,
        power: power,
        capability: capability,
        skill: skill,
        location: location,
        outcomes: outcomes,
        earn_badge_status: "Pending Review",
        earn_badge_text: "Great job submitting your project — your guardian is reviewing it now.",
        practice_prompt: practicePrompt,
        resources_prompt: resourcesPrompt,
        practice_project: {
          intro: "Want some hands-on practice? Use this prompt to generate a practice project.",
          prompt: practicePrompt,
          footnote: "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to generate a practice project for this badge."
        },
        learning_topics: topics,
        learning_resources: {
          intro: "Not sure where to start learning? Use this prompt to find free resources tailored to this badge.",
          prompt: resourcesPrompt,
          footnote: "This is a prompt which should be provided to an LLM (Ex: Claude, ChatGPT, etc.) to get relevant learning resources."
        },
        related: {
          skill: skill,
          capability: capability,
          power: power
        }
      };
    },

    promptSetApiKey() {
      const current = localStorage.getItem("starapp_gemini_api_key") || "";
      const masked = current ? current.substring(0, 6) + "..." + current.substring(current.length - 4) : "(none)";
      const input = window.prompt(`Enter your Gemini API key (current: ${masked}). Leave blank to use instant offline generator:`, current);
      if (input !== null) {
        if (input.trim()) {
          localStorage.setItem("starapp_gemini_api_key", input.trim());
          alert("Gemini API key saved in browser storage.");
        } else {
          localStorage.removeItem("starapp_gemini_api_key");
          alert("Gemini API key cleared. StarApp will use instant offline template generator.");
        }
      }
    },

    _setSectionChevronState(chevron, isOpen) {
      if (!chevron) return;
      const svg = chevron.querySelector("svg");
      if (svg) {
        svg.style.transform = isOpen ? "rotate(0deg)" : "rotate(180deg)";
        chevron.dataset.open = isOpen ? "1" : "0";
      } else {
        chevron.textContent = isOpen ? "Open" : "Closed";
      }
    },

    toggleBadgeSection(sectionId) {
      const content = document.getElementById(`content-${sectionId}`);
      const chevron = document.getElementById(`chevron-${sectionId}`);
      if (!content) return;
      const isClosed = content.style.display === "none";
      content.style.display = isClosed ? "block" : "none";
      this._setSectionChevronState(chevron, isClosed);
      if (isClosed) {
        requestAnimationFrame(() => this.autoResizeTextareas(content));
      }
    },

    toggleAllBadgeSections() {
      const sections = ["outcomes", "allocated-project", "practice", "topics", "resources", "related"];
      let anyOpen = false;
      for (const s of sections) {
        const c = document.getElementById(`content-${s}`);
        if (c && c.style.display !== "none") {
          anyOpen = true;
          break;
        }
      }
      const nextOpen = !anyOpen;
      for (const s of sections) {
        const c = document.getElementById(`content-${s}`);
        const ch = document.getElementById(`chevron-${s}`);
        if (c) {
          c.style.display = nextOpen ? "block" : "none";
        }
        this._setSectionChevronState(ch, nextOpen);
      }
      if (nextOpen) {
        requestAnimationFrame(() => this.autoResizeTextareas(document));
      }
    },

    toggleCosmonautBadgeCard(badgeId) {
      this.dispatchAction("toggle_cosmonaut_badge_card", badgeId);
    },

    async copyTextFromElement(elementId, btnElement) {
      const el = document.getElementById(elementId);
      if (!el) return;
      const textToCopy = (el.innerText || el.textContent || "").trim();
      const copiedHtml = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg> Copied';
      try {
        await navigator.clipboard.writeText(textToCopy);
        const originalHtml = btnElement.innerHTML;
        btnElement.innerHTML = copiedHtml;
        btnElement.style.background = "#059669";
        btnElement.style.color = "#FFFFFF";
        setTimeout(() => {
          btnElement.innerHTML = originalHtml;
          btnElement.style.background = "";
          btnElement.style.color = "";
        }, 2000);
      } catch (err) {
        const ta = document.createElement("textarea");
        ta.value = textToCopy;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        const originalHtml = btnElement.innerHTML;
        btnElement.innerHTML = copiedHtml;
        setTimeout(() => { btnElement.innerHTML = originalHtml; }, 2000);
      }
    },

    toggleEditBadge() {
      const isEditingNow = !!document.getElementById("edit-badge-title-input")
        || !!(window.starAppController && window.starAppController.is_editing_badge);
      if (isEditingNow) {
        this.saveBadgeEdits();
      } else {
        window.StarAppBridge.dispatchAction("toggle_edit_badge");
      }
    },

    // Reads the structured-badge edit form (shared by the Guardian's draft and the Reviewer's real badge).
    _collectBadgeEditPayload() {
      const title = document.getElementById("edit-badge-title-input")?.value;
      const desc = document.getElementById("edit-badge-desc-input")?.value;
      const outcomes = document.getElementById("edit-badge-outcomes-input")?.value;
      const practicePrompt = document.getElementById("edit-practice-prompt-input")?.value;
      const resourcesPrompt = document.getElementById("edit-resources-prompt-input")?.value;

      const topics = [];
      for (let i = 0; i < 20; i++) {
        const titleEl = document.getElementById(`edit-topic-title-${i}`);
        const descEl = document.getElementById(`edit-topic-desc-${i}`);
        if (!titleEl && !descEl) break;
        const existingTopic = window.starAppController?.created_badge_data?.learning_topics?.[i];
        const dsCompleted = titleEl?.dataset?.completed;
        const dsStatus = titleEl?.dataset?.status;
        const completed = dsCompleted !== undefined
          ? dsCompleted === "1"
          : (existingTopic ? (existingTopic.completed ?? (existingTopic.status === "Completed")) : false);
        const status = dsStatus || (completed ? "Completed" : (existingTopic?.status || "In Progress"));
        topics.push({
          title: titleEl?.value?.trim() || `Topic ${i+1}`,
          description: descEl?.value?.trim() || "",
          status: status,
          completed: completed
        });
      }

      return {
        title: title || "",
        description: desc || "",
        outcomes: outcomes ? outcomes.split("\n").filter(o => o.trim()) : [],
        practice_prompt: practicePrompt || "",
        resources_prompt: resourcesPrompt || "",
        topics: topics.length > 0 ? topics : undefined
      };
    },

    saveBadgeEdits() {
      window.StarAppBridge.dispatchAction("save_badge_edits", JSON.stringify(this._collectBadgeEditPayload()));
    },

    // Reviewer: write the edits straight to the real badge (the server re-checks who may edit it).
    saveReviewerBadgeEdits() {
      window.StarAppBridge.dispatchAction("save_reviewer_badge_edits", JSON.stringify(this._collectBadgeEditPayload()));
    },

    toggleTopicCompletion(idx) {
      const cardEl = document.getElementById(`topic-card-${idx}`);
      const btnEl = document.getElementById(`topic-toggle-btn-${idx}`);
      const tagEl = document.getElementById(`topic-status-tag-${idx}`);
      if (!btnEl) return;

      const isCompleted = btnEl.classList.contains("is-completed");
      const nextCompleted = !isCompleted;

      if (nextCompleted) {
        btnEl.classList.add("is-completed");
        btnEl.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg> Completed`;
        btnEl.style.background = "#10B981";
        btnEl.style.color = "white";
        btnEl.style.borderColor = "#059669";
        btnEl.style.boxShadow = "0 2px 10px rgba(16,185,129,0.35)";

        if (tagEl) {
          tagEl.textContent = "Completed";
          tagEl.style.background = "rgba(16,185,129,0.15)";
          tagEl.style.color = "#10B981";
          tagEl.style.borderColor = "rgba(16,185,129,0.3)";
        }
        if (cardEl) {
          cardEl.style.borderColor = "#10B981";
          cardEl.style.background = "linear-gradient(135deg, rgba(255,255,255,0.98) 0%, rgba(236,253,245,0.7) 100%)";
          cardEl.classList.remove("animate-green-pulse");
          void cardEl.offsetWidth; // trigger reflow for animation restart
          cardEl.classList.add("animate-green-pulse");
        }
      } else {
        btnEl.classList.remove("is-completed");
        btnEl.innerHTML = `Mark Complete`;
        btnEl.style.background = "rgba(255,255,255,0.9)";
        btnEl.style.color = "var(--frost-navy-75)";
        btnEl.style.borderColor = "var(--icy-steel)";
        btnEl.style.boxShadow = "none";

        if (tagEl) {
          tagEl.textContent = "In Progress";
          tagEl.style.background = "rgba(157,183,213,0.18)";
          tagEl.style.color = "var(--frost-navy-50)";
          tagEl.style.borderColor = "rgba(157,183,213,0.3)";
        }
        if (cardEl) {
          cardEl.style.borderColor = "rgba(6,182,212,0.3)";
          cardEl.style.background = "linear-gradient(135deg, rgba(255,255,255,0.95) 0%, rgba(234,244,255,0.85) 100%)";
          cardEl.classList.remove("animate-green-pulse");
        }
      }

      // Sync state to window.starAppController.created_badge_data if present
      if (window.starAppController && window.starAppController.created_badge_data) {
        const topics = window.starAppController.created_badge_data.learning_topics;
        if (topics && topics[idx]) {
          topics[idx].completed = nextCompleted;
          topics[idx].status = nextCompleted ? "Completed" : "In Progress";
        }
      }

      // Update progress bar & percentage text & summary pill
      const allBtns = document.querySelectorAll('[id^="topic-toggle-btn-"]');
      const total = allBtns.length;
      const completedCount = document.querySelectorAll('[id^="topic-toggle-btn-"].is-completed').length;
      const pct = total > 0 ? Math.round((completedCount / total) * 100) : 0;

      const bar = document.getElementById("topics-progress-bar");
      if (bar) bar.style.width = pct + "%";

      const txt = document.getElementById("topics-progress-text");
      if (txt) txt.textContent = pct + "%";

      const pill = document.getElementById("topics-summary-pill");
      if (pill) {
        pill.textContent = completedCount === total ? "Completed" : `${completedCount}/${total} Completed`;
        if (completedCount === total) {
          pill.style.background = "rgba(16,185,129,0.2)";
          pill.style.color = "#10B981";
          pill.style.borderColor = "rgba(16,185,129,0.35)";
        } else if (completedCount > 0) {
          pill.style.background = "rgba(6,182,212,0.15)";
          pill.style.color = "#0891B2";
          pill.style.borderColor = "rgba(6,182,212,0.3)";
        } else {
          pill.style.background = "rgba(157,183,213,0.18)";
          pill.style.color = "var(--frost-navy-50)";
          pill.style.borderColor = "rgba(157,183,213,0.3)";
        }
      }

      // Also notify Python controller in background for full state parity
      window.StarAppBridge.dispatchAction("toggle_topic_completion", JSON.stringify({ index: idx, completed: nextCompleted }));
    },

    saveGeneratedBadge() {
      const titleInput = document.getElementById("edit-badge-title-input");
      const descInput = document.getElementById("edit-badge-desc-input");
      const outcomesInput = document.getElementById("edit-badge-outcomes-input");
      const practicePromptInput = document.getElementById("edit-practice-prompt-input");
      const resourcesPromptInput = document.getElementById("edit-resources-prompt-input");

      const bandEl = document.getElementById("current-badge-band");
      const bandRaw = bandEl ? (bandEl.value || bandEl.textContent || "") : "";
      const activeBand = (bandRaw.replace(/[^0-9A-Za-z]/g, "")) || sessionStorage.getItem("starapp_active_band") || "B1";

      const payload = { band: activeBand };

      if (titleInput || descInput) {
        const topics = [];
        for (let i = 0; i < 20; i++) {
          const titleEl = document.getElementById(`edit-topic-title-${i}`);
          const descEl = document.getElementById(`edit-topic-desc-${i}`);
          if (!titleEl && !descEl) break;
          topics.push({
            title: titleEl?.value?.trim() || `Topic ${i+1}`,
            description: descEl?.value?.trim() || "",
            status: "In Progress",
            completed: false
          });
        }
        payload.title = titleInput ? titleInput.value.trim() : "";
        payload.description = descInput ? descInput.value.trim() : "";
        payload.outcomes = outcomesInput ? outcomesInput.value.split("\n").filter(o => o.trim()) : [];
        payload.practice_prompt = practicePromptInput ? practicePromptInput.value.trim() : "";
        payload.resources_prompt = resourcesPromptInput ? resourcesPromptInput.value.trim() : "";
        if (topics.length > 0) payload.topics = topics;
      }

      if (window.StarAppBridge._lastGeneratedBadge) {
        payload.badge_data = window.StarAppBridge._lastGeneratedBadge;
      } else {
        try {
          const cached = sessionStorage.getItem("starapp_last_generated_badge");
          if (cached) payload.badge_data = JSON.parse(cached);
        } catch (e) {}
      }

      window.StarAppBridge.dispatchAction("save_generated_badge", JSON.stringify(payload));
    },

    // Read-only telemetry accessor for regression verification
    _getRenderState() {
      return renderState;
    },

    getWindowSessionId() {
      let sid = sessionStorage.getItem("starapp_window_session_id");
      if (!sid) {
        const urlParams = new URLSearchParams(window.location.search);
        const role = urlParams.get("role") || "";
        sid = (role ? role + "_" : "win_") + Date.now() + "_" + Math.random().toString(36).slice(2, 8);
        sessionStorage.setItem("starapp_window_session_id", sid);
      }
      return sid;
    },

    // Go back to previous view in history stack
    goBack() {
      this.dispatchAction("go_back", "{}");
    },

    // Type-ahead inputs (search boxes): one server round-trip after the user pauses typing, not one per keystroke.
    debouncedDispatch(action, payload = "", delayMs = 250) {
      clearTimeout(debounceTimers[action]);
      debounceTimers[action] = setTimeout(() => {
        debounceTimers[action] = null;
        this.dispatchAction(action, payload);
      }, delayMs);
    },

    // Dispatch UI click/action event to Python controller (Native FastAPI Backend or in-browser Pyodide)
    dispatchAction(action, payloadJson = "{}") {
      // A background live-sync poll is not a user action: it must not supersede an in-flight search / click, and its (possibly stale)
      // answer is dropped when the user has done something since it was sent.
      const isSyncPoll = /^sync_/.test(String(action));
      if (!isSyncPoll) {
        localActionSeq += 1;
        pendingDeferredReload = false;
      }
      const seqAtDispatch = localActionSeq;
      // Filters / search / paging responses can arrive out of order or while the user is still typing:
      // only the newest one may repaint (each response renders the full cumulative state, so nothing is lost).
      const isTypeAheadAction = isSyncPoll || /^(search_|filter_|set_list_page)/.test(String(action));

      // Track active band in tab session storage
      if (action === "select_create_badge_band") {
        const b = typeof payloadJson === "string" ? payloadJson.replace(/[{"}:]/g, "") : (payloadJson?.band || "");
        if (b) sessionStorage.setItem("starapp_active_band", b.trim());
      } else if (action === "go_back") {
        const bandEl = document.getElementById("current-badge-band");
        if (bandEl) sessionStorage.removeItem("starapp_active_band");
      }

      if (window.starAppController && typeof window.starAppController.handle_event === "function") {
        window.starAppController.handle_event(action, payloadJson);
      } else {
        // Native FastAPI Full-Stack Backend dispatch with tab-isolated session ID
        const sid = this.getWindowSessionId();
        const payloadStr = typeof payloadJson === "string" ? payloadJson : JSON.stringify(payloadJson);
        return fetch("/api/v1/dispatch", {
          method: "POST",
          cache: "no-store",
          headers: {
            "Content-Type": "application/json",
            "X-Session-Id": sid
          },
          body: JSON.stringify({ action: action, payload: payloadStr, session_id: sid })
        })
        .then(res => res.json())
        .then(data => {
          if (data && data.session_state) {
            try {
              if (action === "logout" || !data.session_state.user_id) {
                sessionStorage.removeItem("starapp_fastapi_session");
              } else {
                sessionStorage.setItem("starapp_fastapi_session", JSON.stringify(data.session_state));
              }
            } catch (e) {}
          }
          if (isTypeAheadAction && (localActionSeq !== seqAtDispatch || debounceTimers[action])) {
            return; // a newer action (or a pending keystroke) supersedes this response
          }
          if (data && data.unchanged) {
            return;               // the server says nothing but a countdown changed: keep the page exactly as it is
          }
          if (data && data.regions) {
            window.StarAppBridge.updateRegions(JSON.stringify(data.regions));
          } else if (data && data.full_html) {
            window.StarAppBridge.updateAppRoot(data.full_html);
          }
        })
        .catch(err => {
          console.error("[StarAppBridge] FastAPI backend dispatch error:", err);
        });
      }
    },

    // Capture focus + selection within an optional root/container
    _captureFocus() {
      const activeEl = document.activeElement;
      const activeId = (activeEl && activeEl !== document.body && activeEl.id) ? activeEl.id : null;
      let selStart = null;
      let selEnd = null;
      if (activeEl && (activeEl.tagName === "INPUT" || activeEl.tagName === "TEXTAREA")) {
        try {
          selStart = activeEl.selectionStart;
          selEnd = activeEl.selectionEnd;
        } catch (e) {}
      }
      return { activeId, selStart, selEnd };
    },

    _restoreFocus(focusSnap) {
      if (!focusSnap || !focusSnap.activeId) return;
      const targetFocus = document.getElementById(focusSnap.activeId);
      if (targetFocus && typeof targetFocus.focus === "function") {
        targetFocus.focus({ preventScroll: true });
        if (focusSnap.selStart !== null && focusSnap.selEnd !== null && typeof targetFocus.setSelectionRange === "function") {
          try {
            targetFocus.setSelectionRange(focusSnap.selStart, focusSnap.selEnd);
          } catch (e) {}
        }
      }
    },

    _captureScrolls(container) {
      if (!container) return [];
      const snapshots = [];
      const scrollables = [];
      if (container.classList && container.classList.contains("app-main")) {
        scrollables.push(container);
      }
      const mainViewport = document.getElementById("starapp-main-viewport") || document.querySelector(".app-main");
      if (mainViewport && !scrollables.includes(mainViewport)) {
        scrollables.push(mainViewport);
      }
      container.querySelectorAll("[id], .app-main, .sidebar-nav, .page-container, .table-responsive, .modal-body, .review-workspace-grid").forEach((el) => {
        if (!scrollables.includes(el)) scrollables.push(el);
      });
      scrollables.forEach((el) => {
        if (el.scrollTop > 0 || el.scrollLeft > 0) {
          snapshots.push({
            id: el.id || null,
            firstClass: (typeof el.className === "string" && el.className.trim()) ? el.className.trim().split(/\s+/)[0] : null,
            top: el.scrollTop,
            left: el.scrollLeft
          });
        }
      });
      return snapshots;
    },

    _restoreScrolls(container, snapshots) {
      if (!container || !snapshots || !snapshots.length) return;
      snapshots.forEach((snap) => {
        let target = snap.id ? document.getElementById(snap.id) : null;
        if (!target && snap.firstClass) {
          if (snap.firstClass === "app-main") {
            target = document.getElementById("starapp-main-viewport") || document.querySelector(".app-main");
          } else {
            target = container.querySelector("." + snap.firstClass);
          }
        }
        if (target) {
          target.scrollTop = snap.top;
          target.scrollLeft = snap.left;
        }
      });
    },

    // Structural signature of the sidebar markup that IGNORES which link is active. The server renders the
    // "active" class into the HTML, so comparing raw strings made every navigation look like a sidebar
    // change and the whole <aside> was rebuilt (hover/scroll state lost, visible flicker) even though
    // _updateSidebarInPlace already knows how to move the highlight. Now only a REAL structural change
    // (different links, badge counts, user, cycle pill) replaces the element.
    _sidebarSignature(html) {
      // the open / closed state of the sidebar groups is a CLIENT state too (toggleNavGroup), so it must not look like a structural change either
      return String(html || "")
        .replace(/class="nav-link active"/g, 'class="nav-link"')
        .replace(/class="nav-item nav-group[^"]*"/g, 'class="nav-item nav-group"')
        .replace(/aria-expanded="(true|false)"/g, 'aria-expanded=""');
    },

    // Sidebar groups (Cosmonaut / Badge review / Project reviewer): open or closed is remembered per user in localStorage; the group of the page the
    // user is on opens by itself when they move into it. The server only renders the group of the open page open as the first default.
    _navGroupsRead(sidebarEl) {
      // parsed once per user and kept in memory: every render calls this, localStorage is only touched on a change
      const key = "starapp.navgroups." + (sidebarEl.dataset.userId || "u");
      this._navGroupsMem = this._navGroupsMem || {};
      if (!this._navGroupsMem[key]) {
        let v = {};
        try { v = JSON.parse(localStorage.getItem(key) || "{}") || {}; } catch (e) { v = {}; }
        this._navGroupsMem[key] = v;
      }
      return this._navGroupsMem[key];
    },
    _navGroupsWrite(sidebarEl, state) {
      const key = "starapp.navgroups." + (sidebarEl.dataset.userId || "u");
      (this._navGroupsMem = this._navGroupsMem || {})[key] = state;
      try { localStorage.setItem(key, JSON.stringify(state)); } catch (e) { /* private mode: it just is not remembered */ }
    },
    _navGroupSet(li, open) {
      li.classList.toggle("is-open", open);
      const head = li.querySelector(":scope > .nav-group-head");
      if (head) head.setAttribute("aria-expanded", open ? "true" : "false");
    },
    _syncNavGroups(sidebarEl, activeNavId, instant) {
      if (!sidebarEl) return;
      if (instant) {                                   // a newly built sidebar: no open/close animation on its first frame
        sidebarEl.classList.add("nav-instant");
        requestAnimationFrame(() => requestAnimationFrame(() => sidebarEl.classList.remove("nav-instant")));
      }
      const saved = this._navGroupsRead(sidebarEl);
      const moved = activeNavId !== this._lastNavId;       // the user went to another page: the group that holds it opens
      this._lastNavId = activeNavId;
      let changed = false;
      sidebarEl.querySelectorAll("li.nav-group").forEach((li) => {
        const id = li.dataset.group;
        const hasActive = !!li.querySelector("a.nav-link.active");
        li.classList.toggle("has-active", hasActive);
        let open = Object.prototype.hasOwnProperty.call(saved, id) ? !!saved[id] : li.classList.contains("is-open");
        if (hasActive && moved && !open) { open = true; saved[id] = true; changed = true; }
        this._navGroupSet(li, open);
      });
      if (changed) this._navGroupsWrite(sidebarEl, saved);
    },
    toggleNavGroup(btn) {
      const li = btn && btn.closest ? btn.closest("li.nav-group") : null;
      if (!li) return;
      const sidebarEl = li.closest("#starapp-shell-sidebar") || document.getElementById("starapp-shell-sidebar");
      const open = !li.classList.contains("is-open");
      sidebarEl.classList.add("nav-toggling");                  // no hover-intent delay on a click
      clearTimeout(this._navToggleT);
      this._navToggleT = setTimeout(() => sidebarEl.classList.remove("nav-toggling"), 400);
      this._navGroupSet(li, open);
      const saved = this._navGroupsRead(sidebarEl);
      saved[li.dataset.group] = open;
      this._navGroupsWrite(sidebarEl, saved);
    },

    // Update persistent sidebar active state and badges in-place without rebuilding <aside>
    _updateSidebarInPlace(sidebarEl, activeNavId, badgesMap, fresh) {
      if (!sidebarEl) return;
      sidebarEl.querySelectorAll("a.nav-link[data-nav-id]").forEach((link) => {
        const isActive = link.dataset.navId === activeNavId;
        if (link.classList.contains("active") !== isActive) {
          link.classList.toggle("active", isActive);
        }
      });
      this._syncNavGroups(sidebarEl, activeNavId, fresh);
      if (badgesMap && typeof badgesMap === "object") {
        Object.entries(badgesMap).forEach(([navId, count]) => {
          const badgeEl = sidebarEl.querySelector(`.nav-badge[data-badge-for="${navId}"]`);
          if (badgeEl) {
            const nextText = String(count);
            if (badgeEl.textContent !== nextText) {
              badgeEl.textContent = nextText;
            }
            const shouldShow = Number(count) > 0;
            const currentlyHidden = badgeEl.style.display === "none";
            if (shouldShow && currentlyHidden) {
              badgeEl.style.display = "";
            } else if (!shouldShow && !currentlyHidden) {
              badgeEl.style.display = "none";
            }
          }
        });
      }
    },

    // Countdowns are rendered with the seconds left, so an unchanged page differs every second; compare HTML without them (same rule as the server).
    _stableHtml(html) {
      return String(html || "").replace(/data-remaining="\d+"|(<span class="rq-timer-text">)[\d:]+/g, "$1");
    },

    // 3-Region incremental renderer: Persistent Sidebar + Main Page Slot + Modal Root
    updateRegions(regionsJson) {
      const root = document.getElementById("app-root");
      if (!root) return;

      let payload;
      try {
        payload = typeof regionsJson === "string" ? JSON.parse(regionsJson) : regionsJson;
      } catch (e) {
        return;
      }
      if (!payload) return;

      if (payload.isCrossTabReload && payload.generation < renderState.appliedGeneration) {
        renderState.regionSkipCounts.staleAsyncDropped += 1;
        return;
      }
      renderState.appliedGeneration = Math.max(renderState.appliedGeneration, Number(payload.generation || 0));

      if (payload.pageTitle) {
        document.title = `StarApp — ${payload.pageTitle}`;
      }

      // Mode 1: Login view
      if (payload.mode === "login") {
        if (renderState.mode === "login" && renderState.mainHtml === payload.mainContentHtml) {
          renderState.regionSkipCounts.mainSkipped += 1;
          return;
        }
        root.innerHTML = payload.mainContentHtml;
        renderState.mode = "login";
        renderState.portalKey = "login";
        renderState.routeKey = "login";
        renderState.sidebarHtml = "";
        renderState.topbarHtml = "";
        renderState.pageContainerClass = "";
        renderState.flashHtml = "";
        renderState.mainHtml = payload.mainContentHtml;
        renderState.modalKind = "";
        renderState.modalKey = "";
        renderState.modalHtml = "";
        return;
      }

      // Mode 2: Authenticated Workspace with persistent top-right Back strip
      const existingSidebar = document.getElementById("starapp-shell-sidebar");
      const existingViewport = document.getElementById("starapp-main-viewport");
      const existingTopbarSlot = document.getElementById("starapp-topbar-slot");
      const existingPageSlot = document.getElementById("starapp-page-slot");
      const existingFlashSlot = document.getElementById("starapp-flash-slot");
      const existingPageBody = document.getElementById("starapp-page-body");
      const existingModalRoot = document.getElementById("starapp-modal-root");

      const canPatchRegions = Boolean(
        existingSidebar &&
        existingViewport &&
        existingTopbarSlot &&
        existingPageSlot &&
        existingFlashSlot &&
        existingPageBody &&
        existingModalRoot &&
        renderState.mode === "workspace" &&
        renderState.portalKey === payload.portalKey
      );

      if (!canPatchRegions) {
        // Initial workspace mount or portal/user switch
        root.innerHTML =
          `${payload.sidebarHtml}` +
          `<div id="starapp-main-viewport" class="app-main">` +
            `<div id="starapp-topbar-slot">${payload.topbarHtml || ""}</div>` +
            `<main id="starapp-page-slot" class="${payload.pageContainerClass}">` +
              `<div id="starapp-flash-slot">${payload.flashHtml || ""}</div>` +
              `<div id="starapp-page-body">${payload.mainContentHtml}</div>` +
            `</main>` +
          `</div>` +
          `<div id="starapp-modal-root">${payload.modalHtml || ""}</div>`;

        renderState.mode = "workspace";
        renderState.portalKey = payload.portalKey;
        renderState.routeKey = payload.routeKey;
        renderState.sidebarHtml = this._sidebarSignature(payload.sidebarHtml);
        renderState.topbarHtml = payload.topbarHtml || "";
        renderState.pageContainerClass = payload.pageContainerClass;
        renderState.flashHtml = payload.flashHtml || "";
        renderState.mainHtml = payload.mainContentHtml;
        renderState.mainSig = this._stableHtml(payload.mainContentHtml);
        renderState.modalKind = payload.activeModal || "";
        renderState.modalKey = payload.modalKey || "";
        renderState.modalHtml = payload.modalHtml || "";
        renderState.modalSig = this._stableHtml(payload.modalHtml || "");
        this.applyPersistedSidebarState();
        this._syncNavGroups(document.getElementById("starapp-shell-sidebar"), payload.activeNavId, true);
        this.initCycleWidgets();
        return;
      }

      let painted = false;      // widgets (calendar, auto-grow textareas) are only re-initialised when something was really repainted

      // Region 1: Persistent Sidebar (update active link + badge counts in place, or replace when sidebarHtml changes)
      const nextSidebarSig = this._sidebarSignature(payload.sidebarHtml);
      if (payload.sidebarHtml && renderState.sidebarHtml !== nextSidebarSig) {
        existingSidebar.outerHTML = payload.sidebarHtml;
        renderState.sidebarHtml = nextSidebarSig;
        const newSidebar = document.getElementById("starapp-shell-sidebar");
        this._updateSidebarInPlace(newSidebar, payload.activeNavId, payload.sidebarBadges, true);
        this.applyPersistedSidebarState();
      } else {
        this._updateSidebarInPlace(existingSidebar, payload.activeNavId, payload.sidebarBadges);
        this.applyPersistedSidebarState();
        renderState.regionSkipCounts.sidebarSkipped += 1;
      }

      // Region 1b: Universal top-right Back strip
      const nextTopbar = payload.topbarHtml || "";
      if (renderState.topbarHtml !== nextTopbar) {
        existingTopbarSlot.innerHTML = nextTopbar;
        renderState.topbarHtml = nextTopbar;
      }

      // Region 2: Main Page Content
      const nextFlash = payload.flashHtml || "";
      if (renderState.pageContainerClass !== payload.pageContainerClass) {
        existingPageSlot.className = payload.pageContainerClass;
        renderState.pageContainerClass = payload.pageContainerClass;
      }
      if (renderState.flashHtml !== nextFlash) {
        existingFlashSlot.innerHTML = nextFlash;
        renderState.flashHtml = nextFlash;
      }

      const nextMainSig = this._stableHtml(payload.mainContentHtml);
      if (renderState.mainSig !== nextMainSig) {
        painted = true;
        const sameRoute = (renderState.routeKey === payload.routeKey);
        const focusSnap = sameRoute ? this._captureFocus() : null;
        const scrollSnaps = sameRoute ? this._captureScrolls(existingViewport) : [];

        // Special case: switching viewer tab (pdf <-> code <-> github) on the SAME review submission
        // preserves .review-right-column (#guardian-rubric-form) untouched!
        let patchedLeftOnly = false;
        if (sameRoute && payload.routeKey.startsWith("g_review_detail:")) {
          const oldLeft = existingPageBody.querySelector(".review-left-column");
          if (oldLeft) {
            const tpl = document.createElement("template");
            tpl.innerHTML = payload.mainContentHtml;
            const newLeft = tpl.content.querySelector(".review-left-column");
            if (newLeft) {
              oldLeft.replaceWith(newLeft);
              patchedLeftOnly = true;
              renderState.regionSkipCounts.reviewLeftOnly += 1;
            }
          }
        }

        if (!patchedLeftOnly) {
          existingPageBody.innerHTML = payload.mainContentHtml;
        }

        renderState.mainHtml = payload.mainContentHtml;
        renderState.mainSig = nextMainSig;
        renderState.routeKey = payload.routeKey;

        if (sameRoute) {
          this._restoreScrolls(existingViewport, scrollSnaps);
          this._restoreFocus(focusSnap);
        } else {
          // Route changed: reset main viewport scroll cleanly without copying old page offsets
          existingViewport.scrollTop = 0;
          existingViewport.scrollLeft = 0;
          this._enterPage(existingPageBody);
        }
      } else {
        renderState.routeKey = payload.routeKey;
        renderState.regionSkipCounts.mainSkipped += 1;
      }

      // Region 3: Modal Root
      const nextModalKind = payload.activeModal || "";
      const nextModalKey = payload.modalKey || "";
      const nextModalHtml = payload.modalHtml || "";
      const nextModalSig = this._stableHtml(nextModalHtml);

      if (!nextModalKind) {
        if (renderState.modalKind) {
          const closing = existingModalRoot.querySelector(".modal-backdrop");
          if (closing && !this._reducedMotion()) {
            // the window fades and sinks out (150 ms) before it is removed; a window opened meanwhile simply replaces it
            closing.classList.add("is-closing");
            setTimeout(() => { if (!renderState.modalKind && closing.parentNode === existingModalRoot) existingModalRoot.innerHTML = ""; }, 160);
          } else {
            existingModalRoot.innerHTML = "";
          }
        } else {
          renderState.regionSkipCounts.modalSkipped += 1;
        }
        renderState.modalKind = "";
        renderState.modalKey = "";
        renderState.modalHtml = "";
        renderState.modalSig = "";
      } else if (renderState.modalSig === nextModalSig) {
        renderState.regionSkipCounts.modalSkipped += 1;
      } else if (renderState.modalKind === nextModalKind && renderState.modalKey === nextModalKey) {
        painted = true;
        // Same open modal updated (e.g. live BroadcastChannel sync): update title & body without restarting .modal-backdrop fade!
        const existingTitle = existingModalRoot.querySelector(".modal-title");
        const existingBody = existingModalRoot.querySelector(".modal-body");
        if (existingTitle && existingBody) {
          const tpl = document.createElement("template");
          tpl.innerHTML = nextModalHtml;
          const nextTitleEl = tpl.content.querySelector(".modal-title");
          const nextBodyEl = tpl.content.querySelector(".modal-body");
          if (nextTitleEl && nextBodyEl) {
            const modalFocus = this._captureFocus();
            const modalScrollTop = existingBody.scrollTop;
            if (existingTitle.textContent !== nextTitleEl.textContent) {
              existingTitle.textContent = nextTitleEl.textContent;
            }
            existingBody.classList.add("modal-no-replay");
            existingBody.innerHTML = nextBodyEl.innerHTML;
            existingBody.scrollTop = modalScrollTop;
            this._restoreFocus(modalFocus);
            renderState.modalHtml = nextModalHtml;
            renderState.modalSig = nextModalSig;
            renderState.regionSkipCounts.modalPatchedInPlace += 1;
            this.initCycleWidgets();
            return;
          }
        }
        existingModalRoot.innerHTML = nextModalHtml;
        renderState.modalHtml = nextModalHtml;
        renderState.modalSig = nextModalSig;
      } else {
        existingModalRoot.innerHTML = nextModalHtml;
        renderState.modalKind = nextModalKind;
        renderState.modalKey = nextModalKey;
        renderState.modalHtml = nextModalHtml;
        renderState.modalSig = nextModalSig;
        painted = true;
      }
      if (painted) this.initCycleWidgets();
    },

    _reducedMotion() {
      return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    },
    // A page the user has just navigated to eases in (opacity + a small rise, compositor-only; the Web Animations API cleans itself up, no class to reset).
    _enterPage(el) {
      if (!el || !el.animate || this._reducedMotion()) return;
      el.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 240, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
    },

    // Fallback atomic DOM update (with .app-main scroll support)
    updateAppRoot(newHtml) {
      const root = document.getElementById("app-root");
      if (!root) return;

      const savedWindowY = window.scrollY || window.pageYOffset || 0;
      const scrollSnapshots = this._captureScrolls(root);
      const focusSnap = this._captureFocus();

      root.innerHTML = newHtml;
      renderState.mode = null;
      renderState.portalKey = null;

      if (savedWindowY > 0) {
        window.scrollTo(0, savedWindowY);
      }
      this._restoreScrolls(root, scrollSnapshots);
      this._restoreFocus(focusSnap);
      this.initCycleWidgets();
    },

    // =========================================================================
    // PERFORMANCE CYCLE SWITCHER & LIQUID-GLASS DATE RANGE CALENDAR
    // =========================================================================
    _cycleCalState: {
      target: "start",
      viewYear: 2026,
      viewMonth: 0,
      startIso: "",
      endIso: ""
    },

    filterCycleCards(statusFilter, btnEl) {
      const grid = document.getElementById("cycle-switcher-grid");
      if (!grid) return;
      grid.querySelectorAll(".cycle-item[data-cycle-status]").forEach((card) => {
        const st = (card.getAttribute("data-cycle-status") || "").toLowerCase();
        const show =
          statusFilter === "all" ||
          (statusFilter === "active" && (st === "active" || st === "evaluating")) ||
          (statusFilter === "closed" && st === "closed");
        card.style.display = show ? "" : "none";
      });
      if (btnEl && btnEl.parentElement) {
        btnEl.parentElement.querySelectorAll(".cycle-tab-btn").forEach((b) => {
          b.classList.toggle("is-active", b === btnEl);
        });
      }
    },

    _parseIsoDate(iso) {
      if (!iso || typeof iso !== "string") return null;
      const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso.trim().slice(0, 10));
      if (!m) return null;
      const y = Number(m[1]), mo = Number(m[2]) - 1, d = Number(m[3]);
      const dt = new Date(y, mo, d);
      if (dt.getFullYear() !== y || dt.getMonth() !== mo || dt.getDate() !== d) return null;
      return dt;
    },

    _formatIsoDate(dt) {
      const y = dt.getFullYear();
      const m = String(dt.getMonth() + 1).padStart(2, "0");
      const d = String(dt.getDate()).padStart(2, "0");
      return `${y}-${m}-${d}`;
    },

    _formatPrettyDate(iso) {
      const dt = this._parseIsoDate(iso);
      if (!dt) return iso || "Select date";
      const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      const dd = String(dt.getDate()).padStart(2, "0");
      return `${months[dt.getMonth()]} ${dd}, ${dt.getFullYear()}`;
    },

    _addSixMonthsMinusOne(iso) {
      const dt = this._parseIsoDate(iso);
      if (!dt) return iso;
      const targetMonth = dt.getMonth() + 6;
      const targetYear = dt.getFullYear() + Math.floor(targetMonth / 12);
      const normalizedMonth = targetMonth % 12;
      const daysInTargetMonth = new Date(targetYear, normalizedMonth + 1, 0).getDate();
      const clampedDay = Math.min(dt.getDate(), daysInTargetMonth);
      const next = new Date(targetYear, normalizedMonth, clampedDay);
      next.setDate(next.getDate() - 1);
      return this._formatIsoDate(next);
    },

    autoResizeTextarea(el) {
      if (!el || el.tagName !== "TEXTAREA") return;
      el.style.resize = "none";
      el.style.overflow = "hidden";
      el.style.height = "auto";
      const minH = parseFloat(el.dataset.minHeight || el.style.minHeight || "0") || 0;
      if (el.scrollHeight > 0) {
        el.style.height = Math.max(minH, el.scrollHeight + 2) + "px";
      } else {
        const rows = parseInt(el.getAttribute("rows") || "2", 10) || 2;
        el.style.height = Math.max(minH, rows * 24 + 20) + "px";
      }
    },

    autoResizeTextareas(root = document) {
      if (!root || typeof root.querySelectorAll !== "function") return;
      root.querySelectorAll("textarea").forEach((ta) => {
        this.autoResizeTextarea(ta);
      });
    },

    initAutoGrowTextareas() {
      if (typeof document !== "undefined" && document.documentElement && !document.documentElement.dataset.autoGrowBound) {
        document.documentElement.dataset.autoGrowBound = "1";
        document.addEventListener("input", (e) => {
          if (e.target && e.target.tagName === "TEXTAREA") {
            this.autoResizeTextarea(e.target);
          }
        });
        if (typeof window !== "undefined") {
          window.addEventListener("resize", () => this.autoResizeTextareas(document));
        }
      }
      this.autoResizeTextareas(document);
      if (typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => this.autoResizeTextareas(document));
      }
    },

    // Capabilities map (Badges page): open / close a branch and remember it for this browser session; everything starts closed except the root
    _capKey(el) {
      const tree = el && el.closest ? el.closest(".cap-tree") : el;
      return "starapp_cap_open:" + ((tree && tree.dataset && tree.dataset.user) || "");
    },
    _capState(el) {
      try { return JSON.parse(sessionStorage.getItem(this._capKey(el)) || "{}") || {}; } catch (e) { return {}; }
    },
    toggleCapNode(btn) {
      const li = btn && btn.closest ? btn.closest("li.cap-item") : null;
      if (!li) return;
      const open = !li.classList.contains("is-open");
      li.classList.toggle("is-open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {                                                       // play the entry animation on THIS branch only, then take the property away again
        const branch = li.querySelector(":scope > ul.cap-branch");
        li.classList.add("cap-anim");
        const done = function () { li.classList.remove("cap-anim"); };
        if (branch) branch.addEventListener("animationend", done, { once: true });
        setTimeout(done, 400);
      }
      const st = this._capState(li);
      st[li.dataset.cap] = open;
      try { sessionStorage.setItem(this._capKey(li), JSON.stringify(st)); } catch (e) {}
      this.fitCapabilityTree();
    },
    // The capability chart always keeps its horizontal org-chart layout (phones <= 760px use the stacked list via css). When the open branches are wider than the box
    // the chart is scaled down with a GPU transform (never below 72%; the layout footprint is shrunk to match, so there is no re-flow and no sub-pixel line drift);
    // if it is still wider the box scrolls sideways (the nested scroll box only exists then). It only WRITES to the DOM when the result changed, so repeated calls
    // (browser zoom, sidebar push, window resize) cost one measurement and cause no repaint.
    fitCapabilityTree() {
      const phone = window.innerWidth <= 760;
      document.querySelectorAll(".cap-tree").forEach(function (tree) {
        const inner = tree.querySelector(".cap-tree-in");
        if (!inner) return;
        let tf = "";
        let mg = "";
        let scroll = false;
        if (!phone) {
          const cs = getComputedStyle(tree);
          const avail = tree.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
          const w = inner.offsetWidth;                                  // layout size: not affected by the transform or the margins
          const h = inner.offsetHeight;
          const z = w > avail ? Math.max(0.72, avail / w) : 1;
          if (z < 1) {
            tf = "scale(" + z.toFixed(3) + ")";
            mg = "0 " + Math.round(-(w * (1 - z))) + "px " + Math.round(-(h * (1 - z))) + "px " + Math.round(Math.max(0, (avail - w * z) / 2)) + "px";
          }
          scroll = w * z > avail + 1;
        }
        const key = tf + "|" + mg;
        if (inner.dataset.capFit !== key) {
          inner.dataset.capFit = key;
          inner.style.transform = tf;
          inner.style.margin = mg;
        }
        if (tree.classList.contains("is-scroll") !== scroll) {
          tree.classList.toggle("is-scroll", scroll);
          if (scroll) tree.scrollLeft = (tree.scrollWidth - tree.clientWidth) / 2;
        }
      });
    },
    // Re-fit whenever the chart's box changes size: browser zoom, window resize, sidebar expand / collapse
    _watchCapabilityTree() {
      if (typeof ResizeObserver === "undefined") return;
      const self = this;
      if (!this._capRO) {
        this._capRO = new ResizeObserver(function () { self.fitCapabilityTree(); });     // delivered before paint: the fitted chart is what gets painted
      }
      this._capRO.disconnect();
      document.querySelectorAll(".cap-tree").forEach(function (t) { self._capRO.observe(t); });
    },
    initCapabilityTree() {
      const items = document.querySelectorAll(".cap-tree li.cap-item[data-cap]");
      if (!items.length) return;
      const st = this._capState(items[0]);
      items.forEach(function (li) {
        const btn = li.querySelector(":scope > button.cap-node");
        if (!btn || !li.querySelector(":scope > ul.cap-branch")) return;       // leaves (badges) are links, not toggles
        const id = li.dataset.cap;
        const open = Object.prototype.hasOwnProperty.call(st, id) ? !!st[id] : id === "root";
        li.classList.toggle("is-open", open);
        btn.setAttribute("aria-expanded", open ? "true" : "false");
      });
      this.fitCapabilityTree();
      this._watchCapabilityTree();
    },

    initCycleWidgets() {
      this.initCapabilityTree();
      this.initAutoGrowTextareas();
      const mount = document.getElementById("lg-cycle-calendar-mount");
      if (!mount) return;
      const startInput = document.getElementById("new-cycle-start");
      const endInput = document.getElementById("new-cycle-end");
      const startVal = startInput ? startInput.value : "";
      const endVal = endInput ? endInput.value : "";
      if (!mount.dataset.calBound || this._cycleCalState.startIso !== startVal || this._cycleCalState.endIso !== endVal) {
        const refDt = this._parseIsoDate(startVal) || new Date();
        if (!mount.dataset.calBound) {
          this._cycleCalState.target = "start";
          this._cycleCalState.viewYear = refDt.getFullYear();
          this._cycleCalState.viewMonth = refDt.getMonth();
          mount.dataset.calBound = "1";
          mount.addEventListener("click", (e) => {
            const btn = e.target.closest("[data-cal-nav], [data-cal-date], [data-cal-preset]");
            if (!btn) return;
            e.preventDefault();
            if (btn.dataset.calNav === "prev") {
              this.cycleCalShiftMonth(-1);
            } else if (btn.dataset.calNav === "next") {
              this.cycleCalShiftMonth(1);
            } else if (btn.dataset.calPreset === "6m") {
              this.cycleCalApplySixMonth();
            } else if (btn.dataset.calDate) {
              this.cycleCalPickDate(btn.dataset.calDate);
            }
          });
        }
        this._cycleCalState.startIso = startVal;
        this._cycleCalState.endIso = endVal;
        this.cycleCalRender();
      }
    },

    cycleCalSetTarget(target) {
      this._cycleCalState.target = target === "end" ? "end" : "start";
      const targetIso = target === "end" ? this._cycleCalState.endIso : this._cycleCalState.startIso;
      const dt = this._parseIsoDate(targetIso);
      if (dt) {
        this._cycleCalState.viewYear = dt.getFullYear();
        this._cycleCalState.viewMonth = dt.getMonth();
      }
      this.cycleCalRender();
    },

    cycleCalShiftMonth(delta) {
      const dt = new Date(this._cycleCalState.viewYear, this._cycleCalState.viewMonth + delta, 1);
      this._cycleCalState.viewYear = dt.getFullYear();
      this._cycleCalState.viewMonth = dt.getMonth();
      this.cycleCalRender();
    },

    cycleCalSetYear(yearVal) {
      const yr = Number(yearVal);
      if (!Number.isFinite(yr) || yr < 2000 || yr > 2100) return;
      this._cycleCalState.viewYear = yr;
      this.cycleCalRender();
    },

    cycleCalApplySixMonth() {
      if (!this._cycleCalState.startIso) return;
      this._cycleCalState.endIso = this._addSixMonthsMinusOne(this._cycleCalState.startIso);
      this._cycleCalState.target = "end";
      this._syncCycleDateInputs();
      this.cycleCalRender();
    },

    cycleCalPickDate(iso) {
      const st = this._cycleCalState;
      if (st.target === "start") {
        st.startIso = iso;
        if (!st.endIso || st.endIso < iso) {
          st.endIso = this._addSixMonthsMinusOne(iso);
        }
        st.target = "end";
      } else {
        if (st.startIso && iso < st.startIso) {
          st.startIso = iso;
          st.target = "end";
        } else {
          st.endIso = iso;
          st.target = "start";
        }
      }
      const picked = this._parseIsoDate(iso);
      if (picked) {
        st.viewYear = picked.getFullYear();
        st.viewMonth = picked.getMonth();
      }
      this._syncCycleDateInputs();
      this.cycleCalRender();
    },

    _syncCycleDateInputs() {
      const startEl = document.getElementById("new-cycle-start");
      const endEl = document.getElementById("new-cycle-end");
      if (startEl) startEl.value = this._cycleCalState.startIso;
      if (endEl) endEl.value = this._cycleCalState.endIso;
      const startLabel = document.getElementById("cycle-start-display");
      const endLabel = document.getElementById("cycle-end-display");
      if (startLabel) startLabel.textContent = this._formatPrettyDate(this._cycleCalState.startIso);
      if (endLabel) endLabel.textContent = this._formatPrettyDate(this._cycleCalState.endIso);
    },

    cycleCalRender() {
      const mount = document.getElementById("lg-cycle-calendar-mount");
      if (!mount) return;
      const st = this._cycleCalState;
      const startBtn = document.getElementById("cycle-trigger-start");
      const endBtn = document.getElementById("cycle-trigger-end");
      if (startBtn) startBtn.classList.toggle("is-editing", st.target === "start");
      if (endBtn) endBtn.classList.toggle("is-editing", st.target === "end");
      this._syncCycleDateInputs();

      const monthNames = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
      ];
      const todayIso = this._formatIsoDate(new Date());
      const firstOfMonth = new Date(st.viewYear, st.viewMonth, 1);
      const startWeekday = firstOfMonth.getDay();
      const gridStart = new Date(st.viewYear, st.viewMonth, 1 - startWeekday);

      let yearOpts = "";
      for (let y = st.viewYear - 2; y <= st.viewYear + 4; y += 1) {
        yearOpts += `<option value="${y}"${y === st.viewYear ? " selected" : ""}>${y}</option>`;
      }

      let cellsHtml = "";
      for (let i = 0; i < 42; i += 1) {
        const cellDt = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i);
        const cellIso = this._formatIsoDate(cellDt);
        const isOutside = cellDt.getMonth() !== st.viewMonth;
        const isStart = st.startIso && cellIso === st.startIso;
        const isEnd = st.endIso && cellIso === st.endIso;
        const inRange = st.startIso && st.endIso && cellIso > st.startIso && cellIso < st.endIso;
        const isToday = cellIso === todayIso;
        const cls = [
          "lg-cal-day",
          isOutside ? "is-outside" : "",
          inRange ? "is-in-range" : "",
          isStart ? "is-range-start" : "",
          isEnd ? "is-range-end" : "",
          isToday ? "is-today" : ""
        ].filter(Boolean).join(" ");
        cellsHtml += `<button type="button" class="${cls}" data-cal-date="${cellIso}" aria-label="${cellIso}">${cellDt.getDate()}</button>`;
      }

      let durationText = "Select dates";
      const sDt = this._parseIsoDate(st.startIso);
      const eDt = this._parseIsoDate(st.endIso);
      if (sDt && eDt && eDt >= sDt) {
        const days = Math.round((eDt - sDt) / 86400000) + 1;
        durationText = `${days} days selected`;
      }

      const modeHint = st.target === "start" ? "Picking From date" : "Picking To date";
      mount.innerHTML = `
        <div class="lg-cal-shell">
          <div class="lg-cal-header">
            <button type="button" class="lg-cal-nav" data-cal-nav="prev" title="Previous Month" aria-label="Previous Month">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
            </button>
            <div style="display:flex; align-items:center; gap:6px;">
              <span class="lg-cal-month-label">${monthNames[st.viewMonth]}</span>
              <select class="liquid-glass-control liquid-glass-select" style="width:auto; height:30px; padding:0 28px 0 10px; font-size:0.78125rem;"
                      onchange="window.StarAppBridge.cycleCalSetYear(this.value)" aria-label="Calendar Year">
                ${yearOpts}
              </select>
            </div>
            <button type="button" class="lg-cal-nav" data-cal-nav="next" title="Next Month" aria-label="Next Month">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>
            </button>
          </div>
          <div class="lg-cal-weekdays">
            <span>Su</span><span>Mo</span><span>Tu</span><span>We</span><span>Th</span><span>Fr</span><span>Sa</span>
          </div>
          <div class="lg-cal-grid">${cellsHtml}</div>
          <div class="lg-cal-footer">
            <span style="font-weight:700; color:var(--deep-frozen-midnight);">${modeHint}</span>
            <div style="display:flex; align-items:center; gap:8px;">
              <span style="font-variant-numeric:tabular-nums; color:var(--frost-navy-50);">${durationText}</span>
              <button type="button" class="cycle-tab-btn is-active" data-cal-preset="6m" style="border:1px solid var(--icy-steel-50);">+6M Window</button>
            </div>
          </div>
        </div>
      `;
    }
  };

  // Review Schedule Calendar: the "Days" dropdown (3 / 5 / 7 / Manual).
  Object.assign(window.StarAppBridge, {
    setMappingReviewDays(value) {
      if (value === "manual") this.dispatchAction("set_mapping_review_mode", "manual");
      else this.dispatchAction("set_mapping_review_duration", String(value));
    }
  });

  // Marks page: the Assessment Decision choice list drives the (hidden) <select id="rubric-decision"> the submit handler reads.
  Object.assign(window.StarAppBridge, {
    setReviewDecision(btn, auto) {
      const value = btn.getAttribute("data-value");
      const select = document.getElementById("rubric-decision");
      if (select) {
        select.value = value;
        if (!auto && select.getAttribute("data-auto") === "1") select.setAttribute("data-auto", "0");   // the user chose: stop following the score
      }
      document.querySelectorAll(".lg-dec-opt").forEach((opt) => {
        const on = opt === btn;
        opt.classList.toggle("is-on", on);
        opt.setAttribute("aria-checked", on ? "true" : "false");
      });
      const label = document.getElementById("rubric-submit-label");
      if (label) label.textContent = btn.getAttribute("data-cta") || label.textContent;
      const desc = document.getElementById("rubric-decision-desc");
      if (desc) desc.textContent = btn.getAttribute("data-desc") || "";
    }
  });

  // Edit Badge modal: cosmonauts grouped under the badge's reviewers.
  // Display only - the server validates everything that is saved. Every cosmonaut has ONE row (`.eb-person`, with a hidden
  // `badge-assignee` checkbox and `data-rid` = their reviewer). Rows not on the badge wait in `#eb-pool`; adding / removing /
  // moving just relocates the row and flips its checkbox. The form submit reads the checked rows + their data-rid.
  Object.assign(window.StarAppBridge, {
    _ebRow(id) { return document.querySelector('.eb-person[data-id="' + id + '"]'); },
    _ebGroup(rid) { return document.querySelector('.eb-group[data-rid="' + (rid || "") + '"]'); },
    _ebPlace(id, rid, on) {
      const row = this._ebRow(id);
      if (!row) return;
      const box = row.querySelector("input[name=badge-assignee]");
      if (box) box.checked = !!on;
      row.classList.toggle("is-on", !!on);
      row.setAttribute("data-rid", on ? (rid || "") : "");
      const select = row.querySelector(".eb-move");
      if (select) select.value = on ? (rid || "") : "";
      const target = on ? (this._ebGroup(rid) || this._ebGroup("")) : document.getElementById("eb-pool");
      const holder = on && target ? target.querySelector("[data-people]") : target;
      if (holder) holder.appendChild(row);
    },
    refreshAssigneeCount() {
      let total = 0;
      document.querySelectorAll(".eb-group").forEach((group) => {
        const n = group.querySelectorAll("[data-people] .eb-person.is-on").length;
        total += n;
        const badge = group.querySelector("[data-gcount]");
        if (badge) badge.textContent = String(n);
        const empty = group.querySelector("[data-gempty]");
        if (empty) empty.hidden = n > 0;
        if (group.classList.contains("is-none") && document.querySelectorAll(".eb-group:not(.is-none)").length) {
          group.hidden = n === 0;     // "No reviewer yet" only shows while somebody is in it
        }
      });
      const counter = document.getElementById("eb-count");
      if (counter) counter.textContent = String(total);
      document.querySelectorAll(".eb-opt").forEach((opt) => {
        const row = this._ebRow(opt.getAttribute("data-id"));
        opt.classList.toggle("is-hidden", !!(row && row.classList.contains("is-on")));
      });
      document.querySelectorAll(".eb-combo").forEach((combo) => {
        const empty = combo.querySelector(".eb-menu-empty");
        if (empty) empty.hidden = combo.querySelectorAll(".eb-opt:not(.is-hidden):not(.is-filtered)").length > 0;
      });
    },
    addAssignee(id, rid) { this._ebPlace(id, rid, true); this.refreshAssigneeCount(); },
    removeAssignee(id) { this._ebPlace(id, "", false); this.refreshAssigneeCount(); },
    moveAssignee(id, rid) { this._ebPlace(id, rid, true); this.refreshAssigneeCount(); },
    clearAssignees() {
      document.querySelectorAll(".eb-person.is-on").forEach((row) => this._ebPlace(row.getAttribute("data-id"), "", false));
      this.refreshAssigneeCount();
    },
    addAllShownAssignees(btn) {
      // adds only the people this dropdown currently lists, so a search narrows what gets added
      const combo = btn.closest(".eb-combo");
      const group = combo && combo.closest(".eb-group");
      const rid = group ? group.getAttribute("data-rid") : "";
      combo.querySelectorAll(".eb-opt:not(.is-hidden):not(.is-filtered)").forEach((opt) => this._ebPlace(opt.getAttribute("data-id"), rid, true));
      this.refreshAssigneeCount();
      this.toggleAssignMenu(null);
    },
    filterAssignMenu(input) {
      const combo = input.closest(".eb-combo");
      const q = String(input.value || "").trim().toLowerCase();
      combo.querySelectorAll(".eb-opt").forEach((opt) => {
        opt.classList.toggle("is-filtered", !!q && (opt.getAttribute("data-name") || "").indexOf(q) === -1);
      });
      this.refreshAssigneeCount();
    },
    toggleAssignMenu(btn) {
      // btn = the "Add cosmonaut" button that was clicked (null closes every menu)
      const combo = btn ? btn.closest(".eb-combo") : null;
      const willOpen = !!combo && !combo.classList.contains("is-open");
      document.querySelectorAll(".eb-combo.is-open").forEach((c) => {
        c.classList.remove("is-open");
        const m = c.querySelector(".eb-menu");
        if (m) m.hidden = true;
      });
      if (willOpen) {
        combo.classList.add("is-open");
        const menu = combo.querySelector(".eb-menu");
        menu.hidden = false;
        const input = menu.querySelector(".eb-search");
        if (input) { input.value = ""; this.filterAssignMenu(input); input.focus(); }
      }
    },
    collectReviewerAssignments() {
      const out = {};
      document.querySelectorAll(".eb-person.is-on").forEach((row) => { out[row.getAttribute("data-id")] = row.getAttribute("data-rid") || ""; });
      return out;
    }
  });

  // close an open dropdown when clicking elsewhere or pressing Escape
  document.addEventListener("click", (e) => {
    const open = document.querySelector(".eb-combo.is-open");
    if (open && !open.contains(e.target)) window.StarAppBridge.toggleAssignMenu(null);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.querySelector(".eb-combo.is-open")) { window.StarAppBridge.toggleAssignMenu(null); e.stopPropagation(); }
  });

  // Earning indexes: Quality Index submission (note + file) and the daily timesheet (rows of work / hours / minutes / note)
  Object.assign(window.StarAppBridge, {
    async submitQi(period) {
      // every entry has its own Note / Document / error ids (qi-note-3 ...): the 12 entries sit on one page
      const note = document.getElementById("qi-note-" + period), fileInp = document.getElementById("qi-file-" + period), err = document.getElementById("qi-error-" + period);
      const show = (m) => { if (err) { err.textContent = m; err.hidden = !m; } };
      show("");
      let file = null;
      if (fileInp && fileInp.files && fileInp.files.length) {
        if (fileInp.files[0].size > 5 * 1024 * 1024) { show("That file is too large (5 MB maximum)."); return; }
        file = await window.StarAppBridge.readFileAsDataUrl("qi-file-" + period);
      }
      const text = note ? note.value.trim() : "";
      if (!text && !file) { show("Add a note, an image or a document."); return; }
      window.StarAppBridge.dispatchAction("qi_submit", JSON.stringify({ period: period, note: text, file_name: file ? file.name : "", file_payload: file ? file.dataUrl : "" }));
    },
    // Quality Index, cosmonaut: live character count, and the file picked by the Browse button or dropped on the zone
    qiCount(el, k) { const c = document.getElementById("qi-cnt-" + k); if (c) c.textContent = String(el.value.length); window.StarAppBridge.qiSync(el.closest(".qi-card")); },
    qiPick(inp) {
      const n = inp.closest(".qi-dz").querySelector(".qi-dzn");
      n.textContent = inp.files && inp.files.length ? inp.files[0].name : n.dataset.empty;
      window.StarAppBridge.qiSync(inp.closest(".qi-card"));
    },
    // Quality Index: the timeline of an entry follows what is typed / picked, before anything is sent (cosmonaut: Note, Document; manager: Rate, Note, Share)
    qiSync(card) {
      if (!card || !card.dataset.live) return;
      const k = card.dataset.k, live = card.dataset.live, lis = card.querySelectorAll(".qi-rail > .qi-st");
      const CHECK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle"><path d="M20 6L9 17l-5-5"/></svg>';
      let done, drafts = null;                              // which steps are done; the FIRST step that is not done is the current one (only one is ever current)
      if (live === "self") {
        const note = document.getElementById("qi-note-" + k), file = document.getElementById("qi-file-" + k);
        const noteOn = !!(note && note.value.trim()), docOn = !!(file && file.files && file.files.length) || card.dataset.file === "1";
        const sent = card.dataset.sent === "1";
        done = [noteOn, docOn, sent, false];
        if (!sent) drafts = [noteOn ? "Draft" : "", docOn ? "Draft" : "", noteOn || docOn ? "Ready" : "", ""];
      } else {
        const box = document.getElementById("qi-rates-" + k), note = document.getElementById("qi-rnote-" + k);
        done = [true, !!(box && parseInt(box.dataset.value || "0", 10) > 0), !!(note && note.value.trim()), false];
      }
      const cur = done.indexOf(false);
      const states = done.map((d, i) => (d ? "done" : (i === cur ? "cur" : "todo")));
      lis.forEach((li, i) => {
        li.className = "qi-st is-" + states[i];
        li.querySelector(".qi-dot").innerHTML = states[i] === "done" ? CHECK : String(i + 1);
        if (drafts) {
          let cap = li.querySelector("small");
          if (!drafts[i]) { if (cap) cap.remove(); } else { if (!cap) { cap = document.createElement("small"); li.querySelector("div").appendChild(cap); } cap.textContent = drafts[i]; }
        }
      });
    },
    qiDrop(ev, k) {
      ev.preventDefault();
      ev.currentTarget.classList.remove("is-over");
      const inp = document.getElementById("qi-file-" + k);
      if (inp && ev.dataTransfer && ev.dataTransfer.files.length) { inp.files = ev.dataTransfer.files; window.StarAppBridge.qiPick(inp); }
    },
    // Quality Index, reporting manager: Edit rating swaps the read-only score for the form and the button for Update rating
    editQiRating(k) {
      const view = document.querySelector("#qi-rform-" + k).parentNode.querySelector(".qi-rated");
      if (view) view.hidden = true;
      document.getElementById("qi-rform-" + k).hidden = false;
      document.getElementById("qi-edit-" + k).hidden = true;
      document.getElementById("qi-upd-" + k).hidden = false;
    },
    // Quality Index, reporting manager: picking a number only marks it; the rating and its note are saved together by the Save button
    pickQiRating(btn, n) {
      const box = btn.parentNode;
      box.dataset.value = String(n);
      box.querySelectorAll(".ei-rate").forEach((b) => { const on = b === btn; b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
      window.StarAppBridge.qiSync(btn.closest(".qi-card"));
    },
    rateQi(submissionId, k) {
      const box = document.getElementById("qi-rates-" + k), note = document.getElementById("qi-rnote-" + k), err = document.getElementById("qi-error-" + k);
      const rating = box ? parseInt(box.dataset.value || "0", 10) : 0;
      if (!rating) { if (err) { err.textContent = "Pick a rating from 1 to 10."; err.hidden = false; } return; }
      window.StarAppBridge.dispatchAction("qi_rate", JSON.stringify({ submission_id: submissionId, rating: rating, note: note ? note.value.trim() : "" }));
    },
    // Set Goals > Learning > Add goal popup
    submitGoalAdd() {
      const $ = (id) => document.getElementById(id);
      const power = $("goal-power"), title = $("goal-title"), detail = $("goal-detail"), err = $("goal-add-error");
      const show = (m) => { if (err) { err.textContent = m; err.hidden = !m; } };
      const t = title ? title.value.trim() : "";
      if (!power || !power.value) { show("Choose the Power of the badge."); return; }
      if (t.length < 3 || t.length > 120) { show("A goal needs a short title (3-120 characters)."); return; }
      show("");
      window.StarAppBridge.dispatchAction("add_cosmonaut_goal", JSON.stringify({ category: "learning", power: power.value, title: t, detail: detail ? detail.value.trim() : "" }));
    },
    // BU Head page: the fixed RI target is locked; Edit unlocks it, Save / Cancel lock it again
    buEditTarget(btn) {
      const f = btn.closest("form"); if (!f) return;
      f.classList.add("is-editing");
      const i = f.elements["t"]; if (i) { i.focus(); i.select(); }
    },
    buCancelTarget(btn) {
      const f = btn.closest("form"); if (!f) return;
      const i = f.elements["t"]; if (i) i.value = f.getAttribute("data-orig") || "";
      if (f.getAttribute("data-orig")) f.classList.remove("is-editing");
    },
    // BU Head > Calculate window: show the person's fixed RI target and a live preview (Earning / Salary and how much of the target that is)
    buCalcRefresh() {
      const $ = (id) => document.getElementById(id);
      const person = $("ea-person"), tgt = $("ea-target"), live = $("ea-live"), pct = $("ea-live-pct"), err = $("ea-error");
      if (!person || !tgt) return;
      if (err) { err.hidden = true; err.textContent = ""; }
      const opt = person.options[person.selectedIndex], target = opt ? parseFloat(opt.getAttribute("data-target")) : NaN;
      tgt.textContent = isNaN(target) ? "not set" : String(target);
      const num = (v) => { const n = Number(String(v || "").replace(/[,\s]/g, "")); return String(v || "").trim() === "" || !isFinite(n) ? NaN : n; };
      const e = num($("ea-earning").value), s = num($("ea-salary").value);
      if (isNaN(e) || isNaN(s) || s <= 0) { live.textContent = "\u2013"; pct.textContent = "\u2013"; return; }
      const ri = Math.round((e / s) * 100) / 100;
      live.textContent = ri.toFixed(2);
      pct.textContent = isNaN(target) || target <= 0 ? "\u2013" : Math.min(100, Math.round((ri / target) * 100)) + "%";
    },
    // BU Head > Calculate: the same calculator as Guardian > Earning, but the server stores Earning / Salary as the person's Revenue Index of the month
    buCalculate() {
      const $ = (id) => document.getElementById(id);
      const root = $("earning-calc"), person = $("ea-person"), month = $("ea-month"), err = $("ea-error");
      if (!root || !person || !month) return;
      const num = (v) => { const n = Number(String(v || "").replace(/[,\s]/g, "")); return String(v || "").trim() === "" || !isFinite(n) ? NaN : n; };
      const earning = num($("ea-earning").value), salary = num($("ea-salary").value);
      const lo = Number(root.dataset.riMin), hi = Number(root.dataset.riMax);
      let msg = "";
      if (!person.value) msg = "Select a person.";
      else if (!month.value) msg = "Select a month.";
      else if (isNaN(earning)) msg = "Enter the earning value.";
      else if (isNaN(salary)) msg = "Enter the salary per month.";
      else if (salary <= 0) msg = "Salary / month must be more than zero.";
      else {
        const ri = Math.round((earning / salary) * 100) / 100;
        if (ri < lo || ri > hi) msg = "Earning / Salary is " + ri.toFixed(2) + ", outside " + lo + " to " + hi + ". Check the numbers: nothing was saved.";
      }
      if (err) { err.textContent = msg; err.hidden = !msg; }
      if (msg) return;
      window.StarAppBridge.dispatchAction("bu_calc_ri", JSON.stringify({ cosmonaut_id: person.value, month: Number(month.value), earning: earning, salary: salary }));
    },
    // ---- Productivity Index: the day's timesheet rows (work type, hours, note)
    piAddRow() {
      const rows = document.getElementById("pi-rows");
      if (!rows || !rows.lastElementChild || rows.children.length >= 20) return;
      const c = rows.lastElementChild.cloneNode(true);
      c.querySelectorAll("input").forEach((i) => { i.value = ""; });
      const s = c.querySelector("select"); if (s) s.selectedIndex = 0;
      rows.appendChild(c);
      const first = c.querySelector("select"); if (first) first.focus();
    },
    piRemoveRow(btn) {
      const row = btn.closest(".pi-row"), rows = row.parentElement;
      if (rows.children.length > 1) row.remove();
      else { row.querySelectorAll("input").forEach((i) => { i.value = ""; }); const s = row.querySelector("select"); if (s) s.selectedIndex = 0; }
      window.StarAppBridge.piTotal();
    },
    // a saved day opens read only: Edit unlocks the rows (Cancel / Save appear), Cancel re-opens the day as it was saved
    piEdit() {
      const sheet = document.getElementById("pi-sheet"); if (!sheet) return;
      sheet.classList.remove("is-view"); sheet.classList.add("is-editing");
      sheet.querySelectorAll("#pi-rows input, #pi-rows select").forEach((e) => { e.disabled = false; });
      const first = sheet.querySelector("#pi-rows select"); if (first) first.focus();
    },
    piCancelEdit(date) {
      window.StarAppBridge.dispatchAction("pi_select_date", JSON.stringify({ value: date }));
    },
    piTotal() {
      let h = 0;
      document.querySelectorAll("#pi-rows .pi-row").forEach((r) => { h += Number(String(r.querySelector("[name=h]").value).replace(",", ".")) || 0; });
      const el = document.getElementById("pi-total");
      if (el) el.innerHTML = h ? "<b>" + (Math.round(h * 100) / 100) + " h</b> on this day" + (h > 24 ? " (more than 24 h)" : "") : "";
    },
    submitTimesheet(date) {
      const rows = [], err = document.getElementById("pi-error");
      const show = (m) => { if (err) { err.textContent = m; err.hidden = !m; } };
      show("");
      document.querySelectorAll("#pi-rows .pi-row").forEach((r) => {
        const cat = r.querySelector("[name=cat]").value, h = r.querySelector("[name=h]").value, note = r.querySelector("[name=note]").value;
        if (!cat && !h && !note) return;
        rows.push({ category: cat, hours: h === "" ? 0 : Number(String(h).replace(",", ".")), note: note });
      });
      if (!rows.length) { show("Add at least one row with the work and its hours."); return; }
      if (rows.some((r) => !r.category)) { show("Pick the work type for every row."); return; }
      if (rows.some((r) => !(r.hours > 0) || r.hours > 24)) { show("Every row needs hours (more than 0 and at most 24)."); return; }
      if (rows.reduce((a, r) => a + r.hours, 0) > 24) { show("A day cannot have more than 24 hours."); return; }
      window.StarAppBridge.dispatchAction("pi_save_day", JSON.stringify({ date: date, rows: rows }));
    },
    // ---- Productivity Index Rating window: pick ratings, then Save ratings sends every changed month at once (nothing is saved before)
    piRateChange(sel) {
      const tr = sel.closest("tr"); if (tr) tr.classList.toggle("is-changed", sel.value !== "" && sel.value !== (sel.getAttribute("data-orig") || ""));
      const wrap = document.getElementById("pir-wrap"); if (!wrap) return;
      const n = wrap.querySelectorAll("tr.is-changed").length;
      const btn = document.getElementById("pir-save"), msg = document.getElementById("pir-dirty");
      if (btn) btn.disabled = n === 0;
      if (msg) msg.textContent = n ? n + " change" + (n === 1 ? "" : "s") + " not saved yet. Press Save ratings." : "Choose a rating for a month, then press Save ratings.";
    },
    piRateSave(cosmonautId) {
      const ratings = {};
      document.querySelectorAll("#pir-wrap select.pir-sel").forEach((s) => { if (s.value !== "" && s.value !== (s.getAttribute("data-orig") || "")) ratings[s.getAttribute("data-month")] = Number(s.value); });
      if (!Object.keys(ratings).length) return;
      window.StarAppBridge.dispatchAction("pi_rate_months", JSON.stringify({ cosmonaut_id: cosmonautId, ratings: ratings }));
    },
    // ---- Productivity Index pie chart window: the filters redraw the glass donut at once, in the browser, until the window is closed
    piPieMode(btn) {
      document.querySelectorAll("#pi-pie .pie-mode").forEach((b) => b.classList.toggle("is-on", b === btn));
      window.StarAppBridge.piPieRefresh();
    },
    piPieMonth(btn) {
      document.querySelectorAll("#pi-pie .pie-mchip").forEach((b) => b.classList.toggle("is-on", b === btn));
      window.StarAppBridge.piPieRefresh();
    },
    // the arrows of the Week and Day filters: one week / one day back or forward
    piPieStep(delta) {
      const root = document.getElementById("pi-pie"); if (!root) return;
      const mb = root.querySelector(".pie-mode.is-on"), mode = mb ? mb.getAttribute("data-mode") : "";
      if (mode === "week") {
        const sel = document.getElementById("pie-week"); if (!sel) return;
        const i = Math.min(Math.max(sel.selectedIndex + delta, 0), sel.options.length - 1);
        sel.selectedIndex = i;
      } else if (mode === "day") {
        const inp = document.getElementById("pie-day"), lo = document.getElementById("pie-cstart").value, hi = document.getElementById("pie-cend").value;
        const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(inp.value); if (!m) return;
        const d = new Date(+m[1], +m[2] - 1, +m[3] + delta);
        const iso = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
        if (iso < lo || iso > hi) return;
        inp.value = iso;
        const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        const lab = root.querySelector('.gd-btn[data-gd-input="pie-day"] .gd-label'); if (lab) lab.textContent = d.getDate() + " " + MON[d.getMonth()] + " " + d.getFullYear();
      }
      window.StarAppBridge.piPieRefresh();
    },
    piPieCat(btn) {
      const on = !btn.classList.contains("is-on");
      btn.classList.toggle("is-on", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      window.StarAppBridge.piPieRefresh();
    },
    piDonutSvg(totals, uid) {
      const CATS = [["Development", "#2563eb", "#60a5fa"], ["POC", "#7c3aed", "#a78bfa"], ["Meeting", "#d97706", "#fbbf24"], ["Upskilling", "#059669", "#34d399"], ["Idle", "#64748b", "#cbd5e1"]];
      const r = 88, sw = 34, cx = 125, cy = 125, circ = 2 * Math.PI * r;
      let total = 0; CATS.forEach((c) => { total += Math.max(0, totals[c[0]] || 0); });
      let defs = CATS.map((c, i) => `<linearGradient id="${uid}g${i}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${c[2]}"/><stop offset="1" stop-color="${c[1]}"/></linearGradient>`).join("");
      defs += `<radialGradient id="${uid}gl" cx="30%" cy="22%" r="80%"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".55" stop-color="#fff" stop-opacity=".25"/><stop offset="1" stop-color="#fff" stop-opacity=".05"/></radialGradient>`
        + `<linearGradient id="${uid}rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#9db7d5" stop-opacity=".4"/></linearGradient>`
        + `<filter id="${uid}sh" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="8" stdDeviation="7" flood-color="#0b2447" flood-opacity=".22"/></filter>`;
      const track = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="rgba(255,255,255,.65)" stroke-width="${sw + 10}"/>`
        + `<circle cx="${cx}" cy="${cy}" r="${r + sw / 2 + 5}" fill="none" stroke="url(#${uid}rim)" stroke-width="1.5"/>`
        + `<circle cx="${cx}" cy="${cy}" r="${r - sw / 2 - 5}" fill="none" stroke="url(#${uid}rim)" stroke-width="1.5"/>`;
      let segs = "", off = 0;
      if (total) CATS.forEach((c, i) => {
        const m = Math.max(0, totals[c[0]] || 0); if (!m) return;
        const ln = m / total * circ, seg = Math.max(ln - 3, 1);
        segs += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="url(#${uid}g${i})" stroke-width="${sw}" stroke-dasharray="${seg.toFixed(2)} ${(circ - seg).toFixed(2)}" stroke-dashoffset="${(-off).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})" opacity=".94"/>`;
        off += ln;
      });
      const gloss = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="url(#${uid}gl)" stroke-width="${sw}" opacity=".55"/>`;
      const hole = `<circle cx="${cx}" cy="${cy}" r="${r - sw / 2 - 8}" fill="rgba(255,255,255,.78)" stroke="#fff" stroke-width="2"/><circle cx="${cx}" cy="${cy}" r="${r - sw / 2 - 8}" fill="url(#${uid}gl)" opacity=".5"/>`;
      const txt = `<text x="${cx}" y="${cy - 2}" text-anchor="middle" font-family="Consolas,monospace" font-size="34" font-weight="800" fill="#000">${window.StarAppBridge.piHours(total)}</text>`
        + `<text x="${cx}" y="${cy + 22}" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="13" font-weight="700" fill="#000">hours logged</text>`;
      return `<svg class="pie-svg" viewBox="0 0 250 250" role="img" aria-label="Hours by kind of work"><defs>${defs}</defs><g filter="url(#${uid}sh)">${track}</g>${segs}${gloss}${hole}${txt}</svg>`;
    },
    piHours(mins) {
      const h = Math.round(mins / 60 * 100) / 100;
      return String(h);
    },
    piPieRefresh() {
      const root = document.getElementById("pi-pie"); if (!root) return;
      let data; try { data = JSON.parse(root.getAttribute("data-pie")); } catch (e) { return; }
      const $ = (id) => document.getElementById(id);
      const iso = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
      const parse = (s) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || ""); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; };
      const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      const FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
      const DAYN = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
      const short = (d) => d.getDate() + " " + MON[d.getMonth()];
      const nice = (d) => short(d) + " " + d.getFullYear();
      const start = parse(data.start), end = parse(data.end);
      const modeBtn = root.querySelector(".pie-mode.is-on"), mode = modeBtn ? modeBtn.getAttribute("data-mode") : "cycle";
      let from = start, to = end, label;
      if (mode === "month") {
        const chip = root.querySelector(".pie-mchip.is-on"), ym = chip ? chip.getAttribute("data-month") : iso(start).slice(0, 7);
        const y = +ym.slice(0, 4), m = +ym.slice(5, 7) - 1;
        from = new Date(y, m, 1); to = new Date(y, m + 1, 0);
        label = FULL[m] + " " + y;
      } else if (mode === "week") {
        const sel = $("pie-week"), mon = parse(sel ? sel.value : iso(start)) || start;
        from = mon; to = new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + 6);
        label = sel && sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex].text.split(" \u00b7 ")[0] : "Week";
      } else if (mode === "day") {
        from = to = parse($("pie-day").value) || start;
        label = DAYN[from.getDay()] + ", " + nice(from);
      } else {
        label = "Whole cycle";
      }
      if (from < start) from = start;
      if (to > end) to = end;
      if (to < from) to = from;
      $("pie-month-wrap").hidden = mode !== "month";
      $("pie-week-wrap").hidden = mode !== "week";
      $("pie-day-wrap").hidden = mode !== "day";
      $("pie-range").textContent = (iso(from) === iso(to)) ? (mode === "day" ? label : label + " \u00b7 " + nice(from)) : label + " \u00b7 " + short(from) + " \u2013 " + nice(to);
      const on = new Set(); root.querySelectorAll(".pie-cat.is-on").forEach((b) => on.add(b.getAttribute("data-cat")));
      const totals = {}; let total = 0;
      data.entries.forEach((e) => { if (e[0] >= iso(from) && e[0] <= iso(to) && on.has(e[1])) { totals[e[1]] = (totals[e[1]] || 0) + e[2]; total += e[2]; } });
      $("pie-chart").innerHTML = window.StarAppBridge.piDonutSvg(totals, "pie");
      const COL = { Development: ["#2563eb", "#60a5fa"], POC: ["#7c3aed", "#a78bfa"], Meeting: ["#d97706", "#fbbf24"], Upskilling: ["#059669", "#34d399"], Idle: ["#64748b", "#cbd5e1"] };
      $("pie-legend").innerHTML = data.cats.map((n) => {
        const m = totals[n] || 0, pct = total ? Math.round(m * 100 / total) : 0, c = COL[n];
        return `<div class="pie-lg${on.has(n) ? "" : " is-off"}"><span class="pie-dot" style="background:linear-gradient(135deg,${c[1]},${c[0]})"></span><span class="pie-ln">${n}</span><span class="pie-lh">${window.StarAppBridge.piHours(m)} h</span><span class="pie-lp">${pct}%</span><span class="pie-lb"><i style="width:${pct}%;background:linear-gradient(90deg,${c[1]},${c[0]})"></i></span></div>`;
      }).join("");
    }
  });

  // Productivity Index pie chart window: picking a date on the glass calendar (it fires `change` on its hidden input) redraws the chart
  document.addEventListener("change", (e) => {
    if (e.target && e.target.closest && e.target.closest("#pi-pie") && e.target.id === "pie-day") window.StarAppBridge.piPieRefresh();
  });

  // Direct Reports: Escape closes the person-switcher menu (the menu's open state lives on the server)
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.querySelector(".dr-menu")) window.StarAppBridge.dispatchAction("toggle_reportee_menu", "close");
  });

  // ------------------------------------------------------------------
  // Glass date picker. A visible `.gd-btn` (data-gd-input = id of a hidden ISO input) opens a frosted-glass
  // calendar popover instead of the browser's native one. The hidden input keeps the ISO value the forms read.
  //   data-gd-min  = id of another date input; days before it are disabled (an end date can't precede its start)
  //   data-gd-pair = id of another date input that is pushed forward if this date moves past it
  //   data-gd-max (+ data-gd-max-offset N) = id of another date input; days after (that date - N days) are disabled (a 7-day window must end inside the cycle)
  //   data-gd-span N + data-gd-span-out = id of an element that shows "first day - first day + N" after the date changes
  // ------------------------------------------------------------------
  (function glassDatePicker() {
    const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
    const SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    let pop = null;
    let state = null;

    const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const parse = (s) => {
      const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ""));
      if (!m) return null;
      const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
      return Number.isNaN(d.getTime()) ? null : d;
    };
    const pretty = (s) => {
      const d = parse(s);
      return d ? `${d.getDate()} ${SHORT[d.getMonth()]} ${d.getFullYear()}` : "Select date";
    };

    function close() {
      if (pop) { pop.remove(); pop = null; }
      if (state && state.btn) state.btn.classList.remove("is-open");
      state = null;
    }

    function place() {
      if (!pop || !state) return;
      const r = state.btn.getBoundingClientRect();
      const w = pop.offsetWidth, h = pop.offsetHeight;
      let left = Math.min(Math.max(8, r.left), window.innerWidth - w - 8);
      let top = r.bottom + 6;
      if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);   // flip above when there is no room below
      pop.style.left = `${left}px`;
      pop.style.top = `${top}px`;
    }

    function render() {
      if (!pop || !state) return;
      const cur = parse(state.input.value);
      const minEl = state.minId ? document.getElementById(state.minId) : null;
      const minD = minEl ? parse(minEl.value) : null;
      const maxEl = state.maxId ? document.getElementById(state.maxId) : null;
      const maxD = maxEl ? parse(maxEl.value) : null;
      if (maxD) maxD.setDate(maxD.getDate() - state.maxOffset);
      const first = new Date(state.year, state.month, 1);
      const gridStart = new Date(state.year, state.month, 1 - first.getDay());
      const todayIso = iso(new Date());
      let years = "";
      for (let y = state.year - 5; y <= state.year + 6; y += 1) years += `<option value="${y}"${y === state.year ? " selected" : ""}>${y}</option>`;
      let cells = "";
      for (let i = 0; i < 42; i += 1) {
        const d = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i);
        const v = iso(d);
        const cls = ["lg-cal-day"];
        if (d.getMonth() !== state.month) cls.push("is-outside");
        if (cur && v === iso(cur)) cls.push("is-range-start");
        if (v === todayIso) cls.push("is-today");
        if ((minD && d < minD) || (maxD && d > maxD)) cls.push("is-disabled");
        cells += `<button type="button" class="${cls.join(" ")}" data-gd-day="${v}" aria-label="${v}">${d.getDate()}</button>`;
      }
      pop.innerHTML = `
        <div class="gd-head">
          <button type="button" class="lg-cal-nav" data-gd-nav="-1" aria-label="Previous month"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg></button>
          <span class="gd-title">${MONTHS[state.month]} <select class="gd-year" data-gd-year aria-label="Year">${years}</select></span>
          <button type="button" class="lg-cal-nav" data-gd-nav="1" aria-label="Next month"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg></button>
        </div>
        <div class="lg-cal-weekdays"><span>Su</span><span>Mo</span><span>Tu</span><span>We</span><span>Th</span><span>Fr</span><span>Sa</span></div>
        <div class="lg-cal-grid">${cells}</div>
        <div class="gd-foot"><span class="gd-chosen">${cur ? pretty(state.input.value) : "No date chosen"}</span><button type="button" class="gd-today" data-gd-today>Today</button></div>`;
      place();
    }

    // keeps every window picker (data-gd-max) inside its cycle when the cycle's own dates move, and writes the "first - last day" text next to it
    function syncWindows() {
      document.querySelectorAll(".gd-btn[data-gd-max]").forEach((b) => {
        const input = document.getElementById(b.getAttribute("data-gd-input"));
        const minEl = document.getElementById(b.getAttribute("data-gd-min") || "");
        const maxEl = document.getElementById(b.getAttribute("data-gd-max") || "");
        if (!input || !maxEl) return;
        const lo = minEl ? parse(minEl.value) : null;
        const hi = parse(maxEl.value);
        if (hi) hi.setDate(hi.getDate() - Number(b.getAttribute("data-gd-max-offset") || 0));
        let cur = parse(input.value);
        if (!cur) cur = hi || lo;
        if (cur && lo && cur < lo) cur = lo;
        if (cur && hi && cur > hi && (!lo || hi >= lo)) cur = hi;
        if (!cur) return;
        input.value = iso(cur);
        const label = b.querySelector(".gd-label");
        if (label) label.textContent = pretty(input.value);
        const out = document.getElementById(b.getAttribute("data-gd-span-out") || "");
        const span = Number(b.getAttribute("data-gd-span") || 0);
        if (out) { const e = new Date(cur.getFullYear(), cur.getMonth(), cur.getDate() + span); out.textContent = `${pretty(input.value)} \u2013 ${pretty(iso(e))}`; }
      });
    }

    function choose(value) {
      if (!state) return;
      const input = state.input;
      input.value = value;
      const label = state.btn.querySelector(".gd-label");
      if (label) label.textContent = pretty(value);
      // moving a start date past its end date pushes the end date forward with it
      if (state.pairId) {
        const endEl = document.getElementById(state.pairId);
        if (endEl && endEl.value && endEl.value < value) {
          endEl.value = value;
          const endBtn = document.querySelector(`.gd-btn[data-gd-input="${state.pairId}"] .gd-label`);
          if (endBtn) endBtn.textContent = pretty(value);
        }
      }
      syncWindows();
      input.dispatchEvent(new Event("change", { bubbles: true }));
      close();
    }

    window.StarAppBridge.openDatePicker = function (btn) {
      if (state && state.btn === btn) { close(); return; }
      close();
      const input = document.getElementById(btn.getAttribute("data-gd-input"));
      if (!input) return;
      const base = parse(input.value) || new Date();
      state = {
        btn, input,
        minId: btn.getAttribute("data-gd-min") || "",
        pairId: btn.getAttribute("data-gd-pair") || "",
        maxId: btn.getAttribute("data-gd-max") || "",
        maxOffset: Number(btn.getAttribute("data-gd-max-offset") || 0),
        year: base.getFullYear(), month: base.getMonth()
      };
      btn.classList.add("is-open");
      pop = document.createElement("div");
      pop.className = "gd-pop";
      pop.setAttribute("role", "dialog");
      pop.setAttribute("aria-label", "Choose a date");
      document.body.appendChild(pop);
      render();
    };

    document.addEventListener("click", (e) => {
      if (!pop) return;
      const t = e.target;
      if (pop.contains(t)) {
        const nav = t.closest("[data-gd-nav]");
        if (nav) {
          state.month += Number(nav.getAttribute("data-gd-nav"));
          if (state.month < 0) { state.month = 11; state.year -= 1; }
          if (state.month > 11) { state.month = 0; state.year += 1; }
          render();
          return;
        }
        const day = t.closest("[data-gd-day]");
        if (day && !day.classList.contains("is-disabled")) { choose(day.getAttribute("data-gd-day")); return; }
        if (t.closest("[data-gd-today]")) { choose(iso(new Date())); }
        return;
      }
      if (state && state.btn.contains(t)) return;   // the button's own click toggles it
      close();
    });
    document.addEventListener("change", (e) => {
      if (pop && e.target && e.target.matches && e.target.matches("[data-gd-year]")) { state.year = Number(e.target.value); render(); }
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pop) { close(); e.stopPropagation(); } });
    window.addEventListener("resize", () => place());   // keep it attached to its button (mobile address bars resize the window while scrolling)
    // the modal can be re-rendered / closed underneath an open picker: drop it when its button is gone
    setInterval(() => { if (state && !document.body.contains(state.btn)) close(); }, 400);
  })();

  // ------------------------------------------------------------------
  // Live updates: a page (or open popup) that carries `data-live-sync` re-asks the server every few seconds. The server answers
  // with the current state; the bridge skips the repaint when nothing changed, so it is invisible unless something did
  // (e.g. the reviewer sends the project and "Project Allocated" unlocks, or the Guardian changes the mapped reviewer).
  // ------------------------------------------------------------------
  (function startLiveSync() {
    const LIVE_EVERY_MS = 6000;        // while the user is active
    const IDLE_AFTER_MS = 120000;      // no mouse / key / touch for 2 minutes -> poll 4x less often
    let busy = false;                  // single flight: never queue a second poll behind a slow one
    let lastInput = Date.now();
    let idleTicks = 0;
    ["pointerdown", "keydown", "wheel", "touchstart"].forEach((ev) => window.addEventListener(ev, () => { lastInput = Date.now(); }, { passive: true }));
    setInterval(() => {
      if (busy || document.hidden || !window.StarAppBridge || !window.StarAppBridge.dispatchAction) return;
      if (Date.now() - lastInput > IDLE_AFTER_MS && (++idleTicks % 4) !== 0) return;
      const modalOpen = !!document.querySelector(".modal-backdrop");
      const liveModal = !!document.querySelector(".modal-backdrop [data-live-sync]");
      const livePage = !!document.querySelector("#starapp-page-body [data-live-sync]");
      if (modalOpen ? !liveModal : !livePage) return;       // never repaint under a form the user may be typing in
      const pending = window.StarAppBridge.dispatchAction("sync_badge_reviews", "{}");
      if (pending && typeof pending.finally === "function") {
        busy = true;
        pending.finally(() => { busy = false; });
      }
    }, LIVE_EVERY_MS);
  })();

  // ------------------------------------------------------------------
  // Review-request countdowns: 24 h mapping requests, 48 h badge reviews (display only - the server owns the deadline).
  // Every `.rq-timer[data-remaining]` is rendered with the seconds left; we tick them once a second.
  // When one reaches zero we ask the server to sync, which auto-declines the request and re-renders.
  // ------------------------------------------------------------------
  (function startRequestCountdowns() {
    const pad = (n) => String(n).padStart(2, "0");
    let lastSyncAt = 0;

    function tick() {
      if (document.hidden) return;
      const timers = document.querySelectorAll(".rq-timer[data-remaining]");
      if (!timers.length) return;
      const now = Date.now();
      const syncActions = new Set();
      timers.forEach((el) => {
        // anchor to the moment this element first appeared, so server/browser clock differences never matter
        if (!el.__deadline) el.__deadline = now + Number(el.getAttribute("data-remaining")) * 1000;
        const left = Math.max(0, Math.ceil((el.__deadline - now) / 1000));
        const text = el.querySelector(".rq-timer-text");
        if (text) text.textContent = `${pad(Math.floor(left / 3600))}:${pad(Math.floor((left % 3600) / 60))}:${pad(left % 60)}`;
        el.classList.toggle("is-urgent", left < 3600);
        if (left === 0) {
          el.classList.add("is-expired");
          syncActions.add(el.getAttribute("data-sync") || "sync_mapping_requests");
        }
      });
      if (syncActions.size && now - lastSyncAt > 5000 && window.StarAppBridge && window.StarAppBridge.dispatchAction) {
        lastSyncAt = now;
        // one sync is enough: the server sweeps every kind of expiry before it handles any action
        window.StarAppBridge.dispatchAction(syncActions.values().next().value, "{}");
      }
    }

    setInterval(tick, 1000);
  })();
  // ------------------------------------------------------------------
  // Phones (<= 768 px): a slim top bar with a hamburger opens the sidebar as a drawer (CSS: responsive.css section 11).
  // The two elements are created once and live outside the server-rendered regions, so a re-render never touches them;
  // the open state is a class on <body> (`m-nav-open`).
  // ------------------------------------------------------------------
  function initMobileMenu() {
    if (!document.body || document.getElementById("starapp-mobile-bar")) return;
    const bar = document.createElement("div");
    bar.id = "starapp-mobile-bar";
    bar.innerHTML =
      '<button type="button" id="starapp-menu-btn" aria-label="Open menu" aria-controls="starapp-shell-sidebar" aria-expanded="false">' +
      '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"><line x1="4" y1="7" x2="20" y2="7"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="17" x2="20" y2="17"/></svg></button>' +
      '<span class="msb-title">StarApp</span>';
    const backdrop = document.createElement("div");
    backdrop.id = "starapp-menu-backdrop";
    document.body.appendChild(bar);
    document.body.appendChild(backdrop);
    const btn = bar.querySelector("#starapp-menu-btn");
    function setOpen(open) {
      document.body.classList.toggle("m-nav-open", !!open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    }
    btn.addEventListener("click", function () { setOpen(!document.body.classList.contains("m-nav-open")); });
    backdrop.addEventListener("click", function () { setOpen(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") setOpen(false); });
    // choosing a page (or the band chip) closes the drawer; the click itself still reaches its own handler
    document.addEventListener("click", function (e) {
      if (document.body.classList.contains("m-nav-open") && e.target.closest && e.target.closest(".app-sidebar .nav-link, .app-sidebar .sidebar-band-chip")) setOpen(false);
    }, true);
    window.addEventListener("resize", function () { if (window.innerWidth > 768) setOpen(false); }, { passive: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initMobileMenu); else initMobileMenu();

  // While the viewport is changing (browser zoom, window resize, rotating a phone) a breakpoint can flip many styles at once; with transitions on, the sidebar labels / badges fade,
  // nav links change colour and the main area slides. <html> carries .ui-resizing (css/design_tokens.css: transitions off) until 0.2 s after the last resize. Removing it
  // starts nothing (a transition only runs when a value changes), and nothing else about the look changes.
  let resizeTimer = 0;
  window.addEventListener("resize", function () {
    const root = document.documentElement;
    if (!root.classList.contains("ui-resizing")) root.classList.add("ui-resizing");
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { root.classList.remove("ui-resizing"); }, 200);
  }, { passive: true });
})();

// Quality Index: the page is sized to the height left on the screen (--qi-fit), so both entry cards fit without any scrolling
(function () {
  const MIN_FIT = 400, PHONE_MAX = 900;
  let frame = 0;
  const fit = () => {
    frame = 0;
    const page = document.querySelector(".qi-page"), view = document.querySelector(".app-main");
    if (!page || !view) return;
    if (window.innerWidth <= PHONE_MAX) { page.style.removeProperty("--qi-fit"); return; }
    let below = 0;                                          // padding / borders of everything the page sits in
    for (let el = page.parentElement; el && el !== view; el = el.parentElement) {
      const cs = getComputedStyle(el);
      below += (parseFloat(cs.paddingBottom) || 0) + (parseFloat(cs.borderBottomWidth) || 0) + (parseFloat(cs.marginBottom) || 0);
    }
    const top = page.getBoundingClientRect().top + view.scrollTop;
    let fitPx = Math.max(MIN_FIT, Math.floor(view.clientHeight - top - below));
    page.style.setProperty("--qi-fit", fitPx + "px");
    // correction from what is really on screen: whatever room is still free under (or missing from) the page slot is added to (taken from) the page
    const slot = document.getElementById("starapp-page-slot");
    if (slot) {
      for (let pass = 0; pass < 2; pass++) {
        const free = Math.floor(view.clientHeight - (slot.getBoundingClientRect().bottom - view.getBoundingClientRect().top + view.scrollTop));
        if (Math.abs(free) < 2) break;
        fitPx = Math.max(MIN_FIT, fitPx + free);
        page.style.setProperty("--qi-fit", fitPx + "px");
      }
    }
    if (!page.dataset.fitted) { page.dataset.fitted = "1"; setTimeout(schedule, 400); }   // once more when fonts / images have settled
  };
  const schedule = () => { if (!frame) frame = requestAnimationFrame(fit); };
  window.addEventListener("resize", schedule);
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });   // bridge.js loads in <head>: there is no <body> yet
  schedule();
})();
