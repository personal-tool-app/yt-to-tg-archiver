function archiverApp() {
  const copy = JSON.parse(document.getElementById("ui-copy").textContent);
  const init = JSON.parse(document.getElementById("initial-state").textContent);
  const numFmt = new Intl.NumberFormat("vi-VN");
  const decFmt = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  let refreshTimer = null, lastSavedY = 0, lastLiveAnnounceAt = 0;

  const mkProg = (j) => ({
    percent: j ? j.progress_percent || 0 : 0, bytes_done: 0,
    bytes_total: j ? j.file_size_bytes || j.estimated_size_bytes || null : null,
    speed_bps: j ? j.speed_bps : null, eta_sec: j ? j.eta_sec : null,
  });

  return {
    copy, worker: init.worker, activeJob: init.active_job, nextJob: init.next_job,
    stats: init.stats, system: init.system, cookies: init.cookies,
    minFreeBytes: init.min_free_disk_bytes || 0, progress: mkProg(init.active_job),
    activeThumbFailed: false, liveProgressAnnouncement: "", sseDisconnected: false, mobileMenu: false,
    enqueueInput: "", channelTabs: ["videos", "shorts", "streams"], enqueuing: false,
    sourceStatusText: "", activeSourceId: null, filterStatus: "", searchQuery: "", offset: 0,
    toasts: [], detailOpen: false, drawerOpen: false, selectedCookieFile: null,
    selectedCookieName: "", uploadingCookies: false, lastFocusEl: null, floodWaitRemaining: 0,
    confirmModal: { open: false, title: "", body: "", confirmLabel: "", onConfirm: null },

    init() {
      this.formatTimes();
      this.connectSse();
      setInterval(() => { if (this.floodWaitRemaining > 0) this.floodWaitRemaining -= 1; }, 1000);
    },
    connectSse() {
      const es = new EventSource("/api/events");
      let opened = false;
      es.onopen = () => { opened = true; this.sseDisconnected = false; };
      es.onerror = () => { if (opened) this.sseDisconnected = true; };
      const on = (evt, fn) => es.addEventListener(evt, (e) => fn(JSON.parse(e.data)));
      on("hello", (d) => {
        this.sseDisconnected = false; this.worker = d.worker; this.activeJob = d.active_job;
        if ("next_job" in d) this.nextJob = d.next_job;
        this.stats = d.stats; this.system = d.system;
        if (d.active_job) this.progress = mkProg(d.active_job);
        this.syncFloodWait();
      });
      on("progress", (d) => {
        if (!this.activeJob || this.activeJob.id !== d.job_id) return;
        this.progress = { percent: d.percent || 0, bytes_done: d.bytes_done || 0, bytes_total: d.bytes_total || null, speed_bps: d.speed_bps, eta_sec: d.eta_sec };
        const now = Date.now();
        if (now - lastLiveAnnounceAt >= 5000) { lastLiveAnnounceAt = now; this.liveProgressAnnouncement = Math.round(this.progress.percent) + "%"; }
      });
      on("job_update", (d) => {
        if (d.status === "downloading" || d.status === "uploading") {
          const prevId = this.activeJob ? this.activeJob.id : null, prevSt = this.activeJob ? this.activeJob.status : null;
          this.activeJob = Object.assign({}, prevId === d.job_id ? this.activeJob : {}, d, { id: d.job_id });
          if (prevId !== d.job_id || prevSt !== d.status) {
            if (prevId !== d.job_id) this.activeThumbFailed = false;
            this.progress = mkProg({ file_size_bytes: d.file_size_bytes || null });
          }
        } else if (this.activeJob && this.activeJob.id === d.job_id) { this.activeJob = null; this.progress = mkProg(null); }
        this.syncFloodWait(); this.scheduleRefresh();
      });
      on("worker", (d) => { this.worker = d; this.syncFloodWait(); });
      on("stats", (d) => { this.stats = d; this.scheduleRefresh(); });
      on("system", (d) => { this.system = d; });
      on("source_update", (d) => {
        if (this.activeSourceId && this.activeSourceId !== d.id) return;
        this.sourceStatusText = d.status === "resolving" ? this.copy.strings.source_resolving.replace("{n}", numFmt.format(d.total_found || 0)) : "";
        if (d.status !== "resolving") this.activeSourceId = null;
        this.scheduleRefresh();
      });
    },
    scheduleRefresh() {
      if (refreshTimer) clearTimeout(refreshTimer);
      refreshTimer = setTimeout(() => this.scheduleRefreshNow(), 500);
    },
    scheduleRefreshNow() {
      lastSavedY = window.scrollY;
      if (window.htmx) { htmx.trigger("#stats", "refresh"); htmx.trigger("#jobs-table", "refresh"); }
    },
    restoreScroll() { window.scrollTo({ top: lastSavedY, behavior: "auto" }); },
    syncFloodWait() {
      const wu = (this.activeJob && this.activeJob.wait_until) || this.worker.wait_until;
      const pd = (this.activeJob && this.activeJob.phase_detail) || this.worker.phase_detail;
      this.floodWaitRemaining = pd === "flood_wait" && wu ? Math.max(0, Math.ceil((Date.parse(wu) - Date.now()) / 1000)) : 0;
    },
    workerStateLabel() { return this.copy.worker_state_label[this.worker.state] || this.worker.state; },
    isLowDisk() { return (this.system.disk_free_bytes || 0) < this.minFreeBytes; },
    diskLabel() {
      const tpl = this.isLowDisk() ? this.copy.strings.disk_low : this.copy.strings.disk_normal;
      return tpl.replace("{free}", this.formatBytes(this.system.disk_free_bytes || 0));
    },
    diskUsedPct() {
      const tot = this.system.disk_total_bytes || 0, free = this.system.disk_free_bytes || 0;
      return tot > 0 ? Math.min(100, Math.max(0, Math.round(((tot - free) / tot) * 100))) : 0;
    },
    activeBanner() {
      const pr = this.worker.pause_reason;
      const kind = (this.worker.paused && pr && pr !== "USER") ? pr : (this.isLowDisk() ? "LOW_DISK_WARN" : null);
      if (!kind) return null;
      const tpl = this.copy.pause_reason_copy[kind === "LOW_DISK_WARN" ? "LOW_DISK" : kind];
      if (!tpl) return null;
      return {
        kind, title: kind === "LOW_DISK_WARN" ? this.diskLabel() : tpl.title,
        body: tpl.body.replace("{free}", this.formatBytes(this.system.disk_free_bytes || 0))
          .replace("{min}", this.formatBytes(this.minFreeBytes))
          .replace("{n}", String(this.worker.consecutive_yt_blocks || 3)),
        action: kind === "LOW_DISK_WARN" ? "" : tpl.action,
      };
    },
    runBannerAction(kind) {
      if (["YOUTUBE_BLOCKED", "COOKIES_EXPIRED"].includes(kind)) this.openDrawer();
      else if (kind !== "LOW_DISK_WARN") this.resumeWorker();
    },
    activeSubtitle() {
      if (!this.activeJob) return "";
      return [this.activeJob.channel_title, this.activeJob.duration_sec ? "dài " + this.formatDuration(this.activeJob.duration_sec) : ""].filter(Boolean).join(", ");
    },
    activeStepTitle() {
      if (!this.activeJob) return "";
      const prefix = this.activeJob.status === "uploading" ? this.copy.strings.step_2_prefix : this.copy.strings.step_1_prefix;
      const pd = this.activeJob.phase_detail;
      if (pd === "flood_wait") return prefix + this.copy.phase_label.flood_wait.replace("{n}", String(this.floodWaitRemaining));
      if (pd && this.copy.phase_label[pd]) return prefix + this.copy.phase_label[pd];
      return prefix + (this.copy.status_label[this.activeJob.status] || "");
    },
    activeBytesText() {
      if (!this.activeJob || !this.progress.bytes_total) return "";
      return `${this.formatBytes(this.progress.bytes_done || 0)} / ${this.formatBytes(this.progress.bytes_total)}`;
    },
    activeProgressText() {
      if (!this.activeJob) return "";
      const pd = this.activeJob.phase_detail;
      if (pd === "flood_wait") return this.copy.phase_label.flood_wait.replace("{n}", String(this.floodWaitRemaining));
      if (pd && this.copy.phase_label[pd]) return this.copy.phase_label[pd];
      const parts = [];
      if (this.progress.speed_bps) parts.push(decFmt.format(this.progress.speed_bps / 1048576) + " MB/s");
      if (this.progress.eta_sec !== null && this.progress.eta_sec !== undefined) {
        parts.push(this.progress.eta_sec < 10 ? this.copy.strings.eta_soon : this.copy.strings.eta_prefix + this.formatDuration(this.progress.eta_sec));
      }
      return parts.join(", ") || this.copy.status_label[this.activeJob.status] || "";
    },
    idleSubtitle() {
      if (this.nextJob && (this.nextJob.title || this.nextJob.youtube_video_id)) {
        return this.copy.strings.active_next_prefix + (this.nextJob.title || ("Video " + this.nextJob.youtube_video_id));
      }
      return this.copy.strings.active_queue_empty;
    },
    async api(url, opts = {}) {
      const res = await fetch(url, opts);
      const data = (res.headers.get("content-type") || "").includes("application/json") ? await res.json() : null;
      if (!res.ok) throw { status: res.status, data };
      return data;
    },
    addToast(text, isError = false) {
      const id = Date.now() + Math.random();
      this.toasts.push({ id, text, isError });
      if (this.toasts.length > 3) this.toasts.shift();
      if (!isError) setTimeout(() => this.dismissToast(id), 5000);
    },
    dismissToast(id) { this.toasts = this.toasts.filter((t) => t.id !== id); },
    async submitEnqueue() {
      if (this.enqueuing || !this.enqueueInput.trim()) return;
      this.enqueuing = true;
      try {
        const res = await this.api("/api/jobs/enqueue", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ input: this.enqueueInput, channel_tabs: this.channelTabs }),
        });
        this.enqueueInput = "";
        const v = res.videos, tc = this.copy.toast_copy;
        if (v.added > 0 && v.duplicates > 0) this.addToast(tc.enqueue_added_with_dups.replace("{n}", numFmt.format(v.added)).replace("{dup}", numFmt.format(v.duplicates)));
        else if (v.added > 0) this.addToast(tc.enqueue_added.replace("{n}", numFmt.format(v.added)));
        else if (v.duplicates > 0) this.addToast(tc.enqueue_only_dups.replace("{dup}", numFmt.format(v.duplicates)));
        if (res.sources && res.sources.length > 0) { this.activeSourceId = res.sources[0].id; this.addToast(tc.enqueue_sources.replace("{n}", String(res.sources.length))); }
        if (res.invalid_lines && res.invalid_lines.length > 0) {
          const shown = res.invalid_lines.slice(0, 3).join(", ");
          const extra = res.invalid_lines.length > 3 ? ` và ${res.invalid_lines.length - 3} dòng khác` : "";
          this.addToast(tc.enqueue_invalid_lines.replace("{n}", String(res.invalid_lines.length)).replace("{lines}", shown + extra), true);
        }
        this.scheduleRefresh();
      } catch (err) {
        const code = err.data && err.data.error && err.data.error.code;
        this.addToast(code === "NO_VALID_URL" ? this.copy.toast_copy.enqueue_invalid : this.copy.toast_copy.action_err, true);
      } finally { this.enqueuing = false; }
    },
    async togglePause() { if (this.worker.paused) await this.resumeWorker(); else await this.pauseWorker(); },
    async pauseWorker() {
      try { this.worker = await this.api("/api/worker/pause", { method: "POST" }); this.addToast(this.worker.state === "pausing" ? this.copy.toast_copy.pause_ok : this.copy.toast_copy.pause_now_ok); }
      catch { this.addToast(this.copy.toast_copy.action_err, true); }
    },
    async resumeWorker() {
      try { this.worker = await this.api("/api/worker/resume", { method: "POST" }); this.addToast(this.copy.toast_copy.resume_ok); }
      catch (err) { const c = err.data && err.data.error && err.data.error.code; this.addToast(c === "LOW_DISK" ? this.copy.toast_copy.resume_low_disk : this.copy.toast_copy.action_err, true); }
    },
    async cancelVideo(id) {
      try { await this.api(`/api/jobs/${id}/cancel`, { method: "POST" }); this.addToast(this.copy.toast_copy.cancel_ok); }
      catch { this.addToast(this.copy.toast_copy.cancel_err, true); }
    },
    async retryOne(id) {
      try { await this.api(`/api/jobs/${id}/retry`, { method: "POST" }); this.addToast(this.copy.toast_copy.retry_ok); this.scheduleRefresh(); }
      catch { this.addToast(this.copy.toast_copy.retry_err, true); }
    },
    async retryAllFailed() {
      try { const r = await this.api("/api/jobs/retry-failed", { method: "POST" }); this.addToast(this.copy.toast_copy.retry_all_ok.replace("{n}", numFmt.format(r.retried || 0))); this.scheduleRefresh(); }
      catch { this.addToast(this.copy.toast_copy.action_err, true); }
    },
    openConfirm(title, body, confirmLabel, onConfirm, triggerEl) {
      this.lastFocusEl = triggerEl || document.activeElement;
      this.confirmModal = { open: true, title, body, confirmLabel, onConfirm };
      this.$nextTick(() => this.$refs.confirmCancelBtn && this.$refs.confirmCancelBtn.focus());
    },
    confirmDeleteOne(id, triggerEl) {
      this.openConfirm(this.copy.strings.confirm_delete_one_title, this.copy.strings.confirm_delete_one_body, this.copy.strings.confirm_delete_btn, async () => {
        try { await this.api(`/api/jobs/${id}`, { method: "DELETE" }); this.addToast(this.copy.toast_copy.delete_ok); this.scheduleRefresh(); }
        catch (err) { const c = err.data && err.data.error && err.data.error.code; this.addToast(c === "JOB_ACTIVE" ? this.copy.toast_copy.delete_err_active : this.copy.toast_copy.action_err, true); }
      }, triggerEl);
    },
    confirmDeleteDone(count) {
      this.openConfirm(this.copy.strings.confirm_delete_done_title.replace("{n}", numFmt.format(count)), this.copy.strings.confirm_delete_done_body, this.copy.strings.confirm_delete_btn, async () => {
        try { const r = await this.api("/api/jobs?status=done", { method: "DELETE" }); this.addToast(this.copy.toast_copy.delete_bulk_ok.replace("{n}", numFmt.format(r.deleted || 0))); this.scheduleRefresh(); }
        catch { this.addToast(this.copy.toast_copy.action_err, true); }
      });
    },
    closeConfirm() { this.confirmModal.open = false; if (this.lastFocusEl) this.lastFocusEl.focus(); },
    async runConfirm() { const fn = this.confirmModal.onConfirm; this.confirmModal.open = false; if (fn) await fn(); if (this.lastFocusEl) this.lastFocusEl.focus(); },
    setFilter(st) { this.filterStatus = st; this.offset = 0; this.$nextTick(() => this.scheduleRefreshNow()); },
    goPage(nextOffset) { this.offset = nextOffset; this.$nextTick(() => this.scheduleRefreshNow()); },
    openDetail(id, triggerEl) {
      this.lastFocusEl = triggerEl || document.activeElement; this.detailOpen = true;
      if (window.htmx) htmx.ajax("GET", `/ui/jobs/${id}`, "#detail-modal-body");
      this.$nextTick(() => this.$refs.detailDialog && this.$refs.detailDialog.focus());
    },
    closeDetail() { this.detailOpen = false; if (this.lastFocusEl) this.lastFocusEl.focus(); },
    openDrawer(triggerEl) {
      this.lastFocusEl = triggerEl || document.activeElement; this.drawerOpen = true;
      this.$nextTick(() => this.$refs.drawerPanel && this.$refs.drawerPanel.focus());
    },
    closeDrawer() { this.drawerOpen = false; if (this.lastFocusEl) this.lastFocusEl.focus(); },
    handleEscape() {
      if (this.confirmModal.open) this.closeConfirm();
      else if (this.detailOpen) this.closeDetail();
      else if (this.drawerOpen) this.closeDrawer();
      else if (this.mobileMenu) this.mobileMenu = false;
    },
    trapFocus(ev, container) {
      if (!container) return;
      const items = [...container.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),textarea:not([disabled]),summary,[tabindex]:not([tabindex="-1"])')];
      if (!items.length) return;
      items[(items.indexOf(document.activeElement) + (ev.shiftKey ? -1 : 1) + items.length) % items.length].focus();
    },
    cookiesStatusText() {
      if (!this.cookies.exists) return this.copy.strings.cookies_missing;
      if (this.cookies.expired) return this.copy.strings.cookies_expired;
      return this.copy.strings.cookies_present.replace("{n}", numFmt.format(this.cookies.youtube_cookie_count || 0));
    },
    onCookieFileChange(ev) { const f = ev.target.files && ev.target.files[0]; this.selectedCookieFile = f || null; this.selectedCookieName = f ? f.name : ""; },
    async uploadCookies() {
      if (!this.selectedCookieFile) return;
      this.uploadingCookies = true;
      try {
        const fd = new FormData(); fd.append("file", this.selectedCookieFile);
        this.cookies = await this.api("/api/settings/cookies", { method: "PUT", body: fd });
        this.selectedCookieFile = null; this.selectedCookieName = ""; this.addToast(this.copy.toast_copy.cookies_ok);
      } catch { this.addToast(this.copy.toast_copy.cookies_err, true); }
      finally { this.uploadingCookies = false; }
    },
    confirmDeleteCookies() {
      this.openConfirm(this.copy.strings.confirm_delete_cookies_title, this.copy.strings.confirm_delete_cookies_body, this.copy.strings.confirm_delete_cookies_btn, async () => {
        try {
          await this.api("/api/settings/cookies", { method: "DELETE" });
          this.cookies = { exists: false, size_bytes: 0, updated_at: null, youtube_cookie_count: 0, earliest_expiry: null, expired: false };
          this.addToast(this.copy.toast_copy.cookies_deleted);
        } catch { this.addToast(this.copy.toast_copy.action_err, true); }
      });
    },
    formatBytes(bytes) { return bytes >= 1073741824 ? decFmt.format(bytes / 1073741824) + " GB" : numFmt.format(Math.round(bytes / 1048576)) + " MB"; },
    formatDuration(secs) {
      const s = Math.max(0, Math.round(secs));
      if (s < 60) return `${s} giây`;
      const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), rem = s % 60;
      if (h > 0) return m > 0 ? `${h} giờ ${m} phút` : `${h} giờ`;
      return rem > 0 && s < 300 ? `${m} phút ${rem} giây` : `${m} phút`;
    },
    formatDateOnly(iso) { return iso ? new Date(iso).toLocaleDateString("vi-VN") : ""; },
    formatDateTime(iso) {
      if (!iso) return "";
      const d = new Date(iso), hm = d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", hour12: false });
      return d.toDateString() === new Date().toDateString() ? `${hm} hôm nay` : `${hm} ${d.toLocaleDateString("vi-VN")}`;
    },
    formatTimes() {
      document.querySelectorAll("time[data-iso]").forEach((el) => {
        const iso = el.getAttribute("data-iso");
        if (iso) { el.textContent = this.formatDateTime(iso); el.title = new Date(iso).toLocaleString("vi-VN"); }
      });
    },
  };
}
document.addEventListener("alpine:init", () => { Alpine.data("archiverApp", archiverApp); });
