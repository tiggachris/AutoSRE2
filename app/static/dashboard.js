(() => {
  const state = {
    view: "overview",
    metric: "cpu",
    severity: "ALL",
    search: "",
    autoRefresh: false,
    timerId: null,
    snapshot: null,
  };

  const els = {
    pageTitle: document.getElementById("page-title"),
    overallPill: document.getElementById("overall-pill"),
    findingLine: document.getElementById("finding-line"),
    checkedStamp: document.getElementById("checked-stamp"),
    autoRefreshBtn: document.getElementById("auto-refresh-btn"),
    runCheckBtn: document.getElementById("run-check-btn"),
    retryBtn: document.getElementById("retry-btn"),
    fetchError: document.getElementById("fetch-error"),
    fetchErrorText: document.getElementById("fetch-error-text"),
    viewOverview: document.getElementById("view-overview"),
    viewIncidents: document.getElementById("view-incidents"),
    kpiServices: document.getElementById("kpi-services"),
    kpiContainers: document.getElementById("kpi-containers"),
    kpiLatency: document.getElementById("kpi-latency"),
    kpiDbState: document.getElementById("kpi-db-state"),
    kpiCpu: document.getElementById("kpi-cpu"),
    kpiRam: document.getElementById("kpi-ram"),
    kpiIncidents: document.getElementById("kpi-incidents"),
    kpiIncidentBreakdown: document.getElementById("kpi-incident-breakdown"),
    probeChartWrap: document.getElementById("probe-chart-wrap"),
    resourceMeters: document.getElementById("resource-meters"),
    targetsCount: document.getElementById("targets-count"),
    targetsTbody: document.getElementById("targets-tbody"),
    overviewIncidentsBody: document.getElementById("overview-incidents-body"),
    viewAllIncidentsBtn: document.getElementById("view-all-incidents-btn"),
    agentsSummaryMeta: document.getElementById("agents-summary-meta"),
    agentsDryRunBtn: document.getElementById("agents-dryrun-btn"),
    agentsHealBtn: document.getElementById("agents-heal-btn"),
    agentsRunFeedback: document.getElementById("agents-run-feedback"),
    diagIssuePill: document.getElementById("diag-issue-pill"),
    diagSummary: document.getElementById("diag-summary"),
    diagRootCause: document.getElementById("diag-root-cause"),
    diagAction: document.getElementById("diag-action"),
    remStatusPill: document.getElementById("rem-status-pill"),
    remSummary: document.getElementById("rem-summary"),
    remAllowlist: document.getElementById("rem-allowlist"),
    remStats: document.getElementById("rem-stats"),
    agentsRecentWrap: document.getElementById("agents-recent-wrap"),
    incidentSearch: document.getElementById("incident-search"),
    incidentListCount: document.getElementById("incident-list-count"),
    fullIncidentsBody: document.getElementById("full-incidents-body"),
  };

  function esc(val) {
    return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[ch]);
  }

  function pillClass(status) {
    const norm = String(status || "").toLowerCase();
    if (norm === "healthy" || norm === "running" || norm === "info") return "pos";
    if (norm === "unhealthy" || norm === "exited" || norm === "dead" || norm === "critical") return "neg";
    if (norm === "warning" || norm === "restarting" || norm === "degraded") return "warn";
    return "";
  }

  function setView(viewName) {
    state.view = viewName === "incidents" ? "incidents" : "overview";
    const isOverview = state.view === "overview";
    els.viewOverview.hidden = !isOverview;
    els.viewIncidents.hidden = isOverview;
    els.pageTitle.textContent = isOverview ? "Service Health Overview" : "Incident History";
    document.querySelectorAll(".rail-item[data-view]").forEach((btn) => {
      if (btn.dataset.view === state.view) {
        btn.setAttribute("aria-current", "page");
      } else {
        btn.removeAttribute("aria-current");
      }
    });
    if (isOverview && state.snapshot) {
      renderProbeChart(state.snapshot);
    }
  }

  function renderHeader(snap) {
    const isHealthy = snap.overall_status === "healthy";
    els.overallPill.className = `pill ${isHealthy ? "pos" : "warn"}`;
    els.overallPill.textContent = isHealthy ? "Healthy" : "Degraded";
    els.findingLine.textContent = snap.finding;
    els.checkedStamp.textContent = `Updated ${snap.checked_label} · DB ${snap.app.db_host}:${snap.app.db_port}/${snap.app.db_name}`;
  }

  function renderKpis(snap) {
    const s = snap.summary;
    els.kpiServices.innerHTML = `${s.healthy_services}<span class="unit">/ ${s.total_services}</span>`;
    els.kpiContainers.textContent = `${s.running_containers} / ${s.total_containers} containers running`;
    els.kpiContainers.className = `kpi-sub ${s.running_containers === s.total_containers ? "pos" : ""}`;

    const dbSvc = snap.services.find((item) => item.name === "postgresql");
    if (dbSvc && dbSvc.healthy && dbSvc.latency_ms != null) {
      els.kpiLatency.innerHTML = `${Number(dbSvc.latency_ms).toFixed(1)}<span class="unit">ms</span>`;
      els.kpiDbState.textContent = "Connected · SELECT 1 OK";
      els.kpiDbState.className = "kpi-sub pos";
    } else {
      els.kpiLatency.textContent = "—";
      els.kpiDbState.textContent = "Disconnected";
      els.kpiDbState.className = "kpi-sub neg";
    }

    const res = snap.resources;
    els.kpiCpu.innerHTML = `${Number(res.cpu.percent).toFixed(1)}<span class="unit">%</span>`;
    els.kpiRam.textContent = `RAM ${Number(res.memory.percent).toFixed(1)}% (${Number(res.memory.used_gb).toFixed(1)} / ${Number(res.memory.total_gb).toFixed(1)} GB)`;
    els.kpiRam.className = `kpi-sub ${res.cpu.warning || res.memory.warning ? "warn" : ""}`;

    els.kpiIncidents.textContent = String(s.total_incidents);
    els.kpiIncidentBreakdown.textContent = `${s.critical_incidents} critical · ${s.warning_incidents} warning`;
    els.kpiIncidentBreakdown.className = `kpi-sub ${s.critical_incidents > 0 ? "neg" : ""}`;
  }

  function renderProbeChart(snap) {
    const history = snap.probe_history || [];
    const wrap = els.probeChartWrap;

    if (history.length < 2 || !window.Charts) {
      const latest = history[history.length - 1];
      const latText = latest && latest.db_latency_ms != null ? `${Number(latest.db_latency_ms).toFixed(1)} ms` : "—";
      const cpuText = latest ? `${Number(latest.cpu_percent).toFixed(1)}%` : `${Number(snap.resources.cpu.percent).toFixed(1)}%`;
      wrap.innerHTML = `
        <div class="chart-single-state">
          <div class="single-metrics">
            <div>
              <div class="single-metric-label">Latest sample</div>
              <div class="single-metric-val mono">${esc(latest ? latest.label : snap.checked_label)}</div>
            </div>
            <div>
              <div class="single-metric-label">Host CPU</div>
              <div class="single-metric-val mono">${esc(cpuText)}</div>
            </div>
            <div>
              <div class="single-metric-label">PostgreSQL latency</div>
              <div class="single-metric-val mono">${esc(latText)}</div>
            </div>
          </div>
          <div class="panel-meta">Click "Run health check" or enable auto-refresh to accumulate multi-point time series.</div>
        </div>
      `;
      return;
    }

    const labels = history.map((pt) => pt.label);
    if (state.metric === "cpu") {
      Charts.line(wrap, {
        labels,
        series: [{ name: "CPU %", values: history.map((pt) => pt.cpu_percent) }],
        height: 186,
        yTicks: [0, 25, 50, 75, 100],
        tickFormat: (v) => `${v}%`,
        format: (v) => `${Number(v).toFixed(1)}%`,
        reference: { value: snap.resources.cpu.threshold, label: `Warn ${snap.resources.cpu.threshold}%` },
        endLabel: true,
      });
      return;
    }

    const latencies = history.map((pt) => pt.db_latency_ms);
    if (latencies.every((v) => v == null)) {
      wrap.innerHTML = `
        <div class="empty-box">
          PostgreSQL is disconnected across all ${history.length} session probes. Latency samples will plot once database connectivity recovers.
        </div>
      `;
      return;
    }

    Charts.line(wrap, {
      labels,
      series: [{ name: "DB latency", values: latencies }],
      height: 186,
      min: 0,
      format: (v) => `${Number(v).toFixed(1)} ms`,
      tickFormat: (v) => `${Math.round(v)} ms`,
      endLabel: true,
    });
  }

  function renderResources(snap) {
    const r = snap.resources;
    const rows = [
      {
        name: "CPU utilization",
        percent: r.cpu.percent,
        threshold: r.cpu.threshold,
        warning: r.cpu.warning,
        detail: `Threshold ${r.cpu.threshold}%`,
      },
      {
        name: "Memory (RAM)",
        percent: r.memory.percent,
        threshold: r.memory.threshold,
        warning: r.memory.warning,
        detail: `${Number(r.memory.used_gb).toFixed(2)} / ${Number(r.memory.total_gb).toFixed(2)} GB`,
      },
      {
        name: "Disk usage",
        percent: r.disk.percent,
        threshold: r.disk.threshold,
        warning: r.disk.warning,
        detail: `${Number(r.disk.used_gb).toFixed(1)} / ${Number(r.disk.total_gb).toFixed(1)} GB`,
      },
    ];

    els.resourceMeters.innerHTML = rows.map((row) => {
      const clamped = Math.max(0, Math.min(100, Number(row.percent) || 0));
      return `
        <div>
          <div class="meter-head">
            <span class="meter-name">${esc(row.name)}</span>
            <span class="meter-val mono">${clamped.toFixed(1)}%</span>
          </div>
          <div class="meter-track" role="progressbar" aria-valuenow="${clamped.toFixed(1)}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(row.name)}">
            <div class="meter-fill ${row.warning ? "warn" : ""}" style="width:${clamped}%"></div>
          </div>
          <div class="meter-foot">
            <span>${esc(row.detail)}</span>
            <span>${row.warning ? "Warning" : "Within limit"}</span>
          </div>
        </div>
      `;
    }).join("");
  }

  function renderTargetsTable(snap) {
    const rows = [];
    for (const svc of snap.services) {
      const metric = svc.latency_ms != null ? `${Number(svc.latency_ms).toFixed(1)} ms` : "—";
      rows.push({
        target: svc.label,
        kind: "Service",
        endpoint: svc.endpoint,
        metric,
        status: svc.status,
        diagnostics: svc.error || "Responding normally",
      });
    }
    for (const cnt of snap.containers) {
      const stateLabel = cnt.status === "docker_unavailable" ? "unavailable" : cnt.status;
      rows.push({
        target: cnt.name,
        kind: "Container",
        endpoint: `docker:${cnt.name}`,
        metric: `${cnt.restart_count} restarts`,
        status: stateLabel,
        diagnostics: cnt.error || `State: ${cnt.state}`,
      });
    }

    els.targetsCount.textContent = `${rows.length} targets`;
    els.targetsTbody.innerHTML = rows.map((row) => `
      <tr>
        <td><span class="cell-main">${esc(row.target)}</span></td>
        <td>${esc(row.kind)}</td>
        <td><span class="cell-sub">${esc(row.endpoint)}</span></td>
        <td class="n">${esc(row.metric)}</td>
        <td><span class="pill ${pillClass(row.status)}">${esc(row.status)}</span></td>
        <td><div class="detail-truncate" title="${esc(row.diagnostics)}">${esc(row.diagnostics)}</div></td>
      </tr>
    `).join("");
  }

  function renderIncidentRows(records, emptyMessage) {
    if (!records.length) {
      return `<div class="empty-box">${esc(emptyMessage)}</div>`;
    }
    return `
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>Service</th>
              <th>Event</th>
              <th>Severity</th>
              <th>Description</th>
            </tr>
          </thead>
          <tbody>
            ${records.map((rec) => `
              <tr>
                <td class="mono nowrap">${esc(String(rec.timestamp || "").replace("T", " ").slice(0, 19))}</td>
                <td class="nowrap"><span class="cell-main">${esc(rec.affected_service)}</span></td>
                <td class="nowrap"><span class="cell-sub">${esc(rec.event_type)}</span></td>
                <td class="nowrap"><span class="pill ${pillClass(rec.severity)}">${esc(rec.severity)}</span></td>
                <td><div class="incident-desc">${esc(rec.description)}</div></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderIncidents(snap) {
    const all = snap.incidents || [];
    const preview = all.slice(0, 5);
    els.viewAllIncidentsBtn.textContent = `View all (${all.length})`;
    els.overviewIncidentsBody.innerHTML = renderIncidentRows(
      preview,
      "No incidents recorded in logs/incident_history.json yet. Run run_monitor.py or failure_injector.py to capture service transitions."
    );

    const q = state.search.trim().toLowerCase();
    const filtered = all.filter((rec) => {
      if (state.severity !== "ALL" && String(rec.severity || "").toUpperCase() !== state.severity) {
        return false;
      }
      if (!q) return true;
      return [rec.affected_service, rec.event_type, rec.description, rec.severity]
        .some((v) => String(v || "").toLowerCase().includes(q));
    });

    els.incidentListCount.textContent = `${filtered.length} ${filtered.length === 1 ? "incident" : "incidents"}`;
    els.fullIncidentsBody.innerHTML = renderIncidentRows(
      filtered,
      all.length
        ? "No incidents match the active severity tab or search query."
        : "No incidents recorded in logs/incident_history.json yet."
    );
  }

  function renderAgentsPanel(snap) {
    const agents = snap.agents;
    if (!agents) return;

    const diag = agents.live_diagnosis || {};
    const counts = agents.counts || {};
    const guardrails = agents.guardrails || {};
    const lastRem = agents.last_remediation;
    const recent = agents.recent_actions || [];

    els.agentsSummaryMeta.textContent =
      `${counts.diagnoses || 0} diagnoses · ${counts.remediations_succeeded || 0} auto-heals`;

    const diagSeverity = String(diag.severity || "INFO").toLowerCase();
    els.diagIssuePill.className = `pill ${pillClass(diagSeverity)}`;
    els.diagIssuePill.textContent = diag.issue_type || "HEALTHY";
    els.diagSummary.textContent = diag.summary || "No diagnosis summary available.";
    els.diagRootCause.textContent = diag.root_cause_service || "none";
    els.diagAction.textContent = diag.recommended_action || "none";

    if (lastRem) {
      const remEv = String(lastRem.event_type || "");
      const remCls = remEv === "REMEDIATION_SUCCEEDED"
        ? "pos"
        : (remEv === "REMEDIATION_FAILED" ? "neg" : "warn");
      els.remStatusPill.className = `pill ${remCls}`;
      els.remStatusPill.textContent = remEv.replace("REMEDIATION_", "");
      els.remSummary.textContent = lastRem.description || "Remediation recorded.";
    } else {
      els.remStatusPill.className = "pill";
      els.remStatusPill.textContent = "Standby";
      els.remSummary.textContent = "No remediation action triggered in incident history yet.";
    }

    const targets = (guardrails.allowed_targets || ["postgres", "flask"]).join(", ");
    els.remAllowlist.textContent = `${targets} (max ${guardrails.max_retries || 3} retries, ${guardrails.cooldown_seconds || 10}s cooldown)`;
    els.remStats.textContent =
      `${counts.remediations_succeeded || 0} succeeded · ${counts.remediations_failed || 0} failed · ${counts.remediations_skipped || 0} skipped`;

    if (recent.length) {
      els.agentsRecentWrap.innerHTML = renderIncidentRows(recent.slice(0, 3), "");
    } else {
      els.agentsRecentWrap.innerHTML =
        `<div class="empty-box">No agent events logged in logs/incident_history.json yet. Run run_agents.py or click "Dry-run triage".</div>`;
    }
  }

  function renderAll(snap) {
    state.snapshot = snap;
    els.fetchError.hidden = true;
    renderHeader(snap);
    renderKpis(snap);
    renderProbeChart(snap);
    renderResources(snap);
    renderTargetsTable(snap);
    renderAgentsPanel(snap);
    renderIncidents(snap);
  }

  async function fetchSnapshot(endpoint, method = "GET") {
    els.runCheckBtn.disabled = true;
    els.runCheckBtn.textContent = method === "POST" ? "Probing…" : "Loading…";
    try {
      const resp = await fetch(endpoint, { method });
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const data = await resp.json();
      renderAll(data);
    } catch (err) {
      els.fetchErrorText.textContent = `Could not refresh telemetry (${err.message}).`;
      els.fetchError.hidden = false;
    } finally {
      els.runCheckBtn.disabled = false;
      els.runCheckBtn.textContent = "Run health check";
    }
  }

  function toggleAutoRefresh() {
    state.autoRefresh = !state.autoRefresh;
    els.autoRefreshBtn.setAttribute("aria-pressed", String(state.autoRefresh));
    els.autoRefreshBtn.textContent = state.autoRefresh ? "Auto-refresh: 10s" : "Auto-refresh: off";
    if (state.timerId) {
      clearInterval(state.timerId);
      state.timerId = null;
    }
    if (state.autoRefresh) {
      state.timerId = setInterval(() => fetchSnapshot("/api/check", "POST"), 10000);
    }
  }

  async function runAgentsOnDemand(dryRun) {
    els.agentsDryRunBtn.disabled = true;
    els.agentsHealBtn.disabled = true;
    els.agentsDryRunBtn.textContent = dryRun ? "Running dry-run…" : "Dry-run triage";
    els.agentsHealBtn.textContent = dryRun ? "Run auto-heal" : "Auto-healing…";
    try {
      const resp = await fetch(`/api/agents/run?dry_run=${dryRun ? "true" : "false"}`, { method: "POST" });
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const data = await resp.json();
      if (data.snapshot) {
        renderAll(data.snapshot);
      }
      const diag = data.diagnosis || {};
      const rem = data.remediation;
      let msg = `Diagnosis [${diag.issue_type || "HEALTHY"}]: ${diag.summary || ""}`;
      let cls = diag.issue_type === "HEALTHY" ? "pos" : "warn";
      if (rem) {
        msg += ` | Remediation: ${rem.message}`;
        cls = rem.verified_healthy ? "pos" : (rem.dry_run ? "warn" : (rem.success ? "pos" : "neg"));
      }
      els.agentsRunFeedback.className = `agent-feedback ${cls}`;
      els.agentsRunFeedback.textContent = msg;
      els.agentsRunFeedback.hidden = false;
    } catch (err) {
      els.agentsRunFeedback.className = "agent-feedback neg";
      els.agentsRunFeedback.textContent = `Could not run agents (${err.message}).`;
      els.agentsRunFeedback.hidden = false;
    } finally {
      els.agentsDryRunBtn.disabled = false;
      els.agentsHealBtn.disabled = false;
      els.agentsDryRunBtn.textContent = "Dry-run triage";
      els.agentsHealBtn.textContent = "Run auto-heal";
    }
  }

  document.querySelectorAll(".rail-item[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });

  els.viewAllIncidentsBtn.addEventListener("click", () => setView("incidents"));
  els.runCheckBtn.addEventListener("click", () => fetchSnapshot("/api/check", "POST"));
  els.retryBtn.addEventListener("click", () => fetchSnapshot("/api/overview", "GET"));
  els.autoRefreshBtn.addEventListener("click", toggleAutoRefresh);
  els.agentsDryRunBtn.addEventListener("click", () => runAgentsOnDemand(true));
  els.agentsHealBtn.addEventListener("click", () => runAgentsOnDemand(false));

  document.querySelectorAll(".tab-btn[data-metric]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.metric = btn.dataset.metric;
      document.querySelectorAll(".tab-btn[data-metric]").forEach((t) => {
        t.setAttribute("aria-selected", String(t === btn));
      });
      if (state.snapshot) renderProbeChart(state.snapshot);
    });
  });

  document.querySelectorAll(".sev-tab[data-sev]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.severity = btn.dataset.sev;
      document.querySelectorAll(".sev-tab[data-sev]").forEach((t) => {
        t.setAttribute("aria-selected", String(t === btn));
      });
      if (state.snapshot) renderIncidents(state.snapshot);
    });
  });

  els.incidentSearch.addEventListener("input", (ev) => {
    state.search = ev.target.value;
    if (state.snapshot) renderIncidents(state.snapshot);
  });

  fetchSnapshot("/api/overview", "GET");
})();
