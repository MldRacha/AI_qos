const API_BASE_URL = window.location.protocol === "file:" ? "http://localhost:8000/api" : "/api";
const API_BASE_CANDIDATES = API_BASE_URL.startsWith("http")
    ? [API_BASE_URL, "/api"]
    : [API_BASE_URL, "http://localhost:8000/api"];
const SOCKET_URL = window.location.protocol === "file:"
    ? "ws://localhost:8000/ws/metrics"
    : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws/metrics`;
const SOCKET_CANDIDATES = SOCKET_URL.includes("localhost:8000")
    ? [SOCKET_URL]
    : [SOCKET_URL, "ws://localhost:8000/ws/metrics"];
const REFRESH_MS = 30000;

const state = {
    currentTab: "overview",
    refreshTimer: null,
    lastUpdate: null,
    charts: {},
    currentMetrics: null,
    history: [],
    agents: [],
    anomalies: [],
    alerts: [],
    optimizations: [],
    forecast: null,
    systemStatus: null,
    alertFilter: "all",
    seenAnomalyIds: new Set(),
    socket: null,
    socketReconnectTimer: null,
    socketUrlIndex: 0,
    apiBase: API_BASE_CANDIDATES[0],
    bootstrapComplete: false,
    metricsAgentId: "",
    metricsHistoryHours: 24,
};

function isMetricsPage() {
    return state.currentTab === "metrics" || window.location.pathname.endsWith("/metrics.html");
}

function getMetricsContext() {
    const agentSelect = document.getElementById("metrics-agent-filter");
    const windowSelect = document.getElementById("metrics-window-filter");

    const agentId = isMetricsPage() ? ((agentSelect?.value || state.metricsAgentId || "").trim()) : "";
    const historyHours = isMetricsPage() ? Number(windowSelect?.value || state.metricsHistoryHours || 24) : 24;
    return {
        agentId,
        historyHours,
        interval: historyHours >= 168 ? "1h" : "5m",
    };
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
        initializeDashboard();
    });
} else {
    initializeDashboard();
}

function initializeDashboard() {
    console.log("Initializing Dashboard...");
    
    // Check authentication first - must be async
    (async () => {
        try {
            if (window.authManager) {
                const authenticated = await window.authManager.initialize();
                if (!authenticated) return;
            }

            initializeCharts();
            bindControls();
            detectAndHighlightTab();
            updateClocks();
            setInterval(updateClocks, 1000);
            
            // Initial data fetch
            await syncDashboardData(true);
            
            // Start real-time updates
            startAutoRefresh();
            startMetricsSocket();
            
            console.log("Dashboard initialized successfully");
        } catch (err) {
            console.error("Critical error during dashboard initialization:", err);
            setConnectionState("error");
        }
    })();
}

function detectAndHighlightTab() {
    const path = window.location.pathname;
    const page = path.split("/").pop() || "dashboard.html";
    
    const tabMap = {
        "dashboard.html": "overview",
        "metrics.html": "metrics",
        "agents.html": "agents",
        "anomalies.html": "anomalies",
        "predictions.html": "predictions",
        "alerts.html": "alerts",
        "optimizations.html": "optimizations",
        "history.html": "history"
    };
    
    const currentTab = tabMap[page] || "overview";
    state.currentTab = currentTab;
    
    // Highlight active button in nav
    document.querySelectorAll(".tab-btn").forEach(btn => {
        const isCurrent = btn.getAttribute("href")?.includes(page) || 
                         (page === "dashboard.html" && btn.getAttribute("href")?.includes("overview"));
        btn.classList.toggle("tab-active", isCurrent);
    });
}

function bindControls() {
    const search = document.getElementById("agent-search");
    const filter = document.getElementById("agent-filter");
    const metricsAgentFilter = document.getElementById("metrics-agent-filter");
    const metricsWindowFilter = document.getElementById("metrics-window-filter");

    if (search) {
        search.addEventListener("input", () => renderAgents(state.agents));
    }

    if (filter) {
        filter.addEventListener("change", () => renderAgents(state.agents));
    }

    if (metricsAgentFilter) {
        metricsAgentFilter.addEventListener("change", async () => {
            state.metricsAgentId = metricsAgentFilter.value || "";
            await syncDashboardData(true);
        });
    }

    if (metricsWindowFilter) {
        metricsWindowFilter.addEventListener("change", async () => {
            state.metricsHistoryHours = Number(metricsWindowFilter.value || 24);
            await syncDashboardData(true);
        });
    }
}

function initializeCharts() {
    createChart("performance-chart", "performance", [
        chartDataset("Latence", "#60a5fa"),
        chartDataset("Jitter", "#f59e0b"),
        chartDataset("Packet Loss", "#ef4444"),
        chartDataset("Bandwidth", "#22c55e"),
    ]);

    createChart("resource-chart", "resource", [
        chartDataset("CPU", "#34d399"),
        chartDataset("RAM", "#a78bfa"),
        chartDataset("Disk", "#f97316"),
        chartDataset("Network I/O", "#38bdf8"),
    ]);

    createChart("forecast-chart", "forecast", [
        chartDataset("Latence actuelle", "#60a5fa"),
        chartDataset("Latence predite", "#ef4444", { spanGaps: true, borderDash: [8, 6] }),
    ]);

    createChart("predictions-chart", "predictions", [
        chartDataset("Latence actuelle", "#60a5fa"),
        chartDataset("Latence predite", "#ef4444", { spanGaps: true, borderDash: [8, 6] }),
    ]);

    createChart("metrics-latency-chart", "metricsLatencyRealtime", [
        chartDataset("Latence", "#60a5fa", { fill: true }),
    ]);

    createChart("metrics-bandwidth-chart", "metricsBandwidthRealtime", [
        chartDataset("Bande passante", "#22c55e", { fill: true }),
    ]);

    createChart("metrics-cpu-chart", "metricsCpuRealtime", [
        chartDataset("CPU", "#f97316", { fill: true }),
    ]);

    createChart("metrics-ram-chart", "metricsRamRealtime", [
        chartDataset("RAM", "#a78bfa", { fill: true }),
    ]);

    createChart("metrics-forecast-comparison-chart", "metricsForecastComparison", [
        chartDataset("Latence actuelle", "#60a5fa"),
        chartDataset("Latence predite", "#f97316", { spanGaps: true, borderDash: [8, 6] }),
    ]);
}

function createChart(elementId, key, datasets) {
    if (typeof Chart === "undefined") {
        return;
    }

    const canvas = document.getElementById(elementId);
    if (!canvas) {
        return;
    }

    state.charts[key] = new Chart(canvas.getContext("2d"), {
        type: "line",
        data: { labels: [], datasets },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { intersect: false, mode: "index" },
            scales: {
                x: {
                    ticks: { color: "#94a3b8" },
                    grid: { color: "rgba(148, 163, 184, 0.08)" },
                },
                y: {
                    beginAtZero: true,
                    ticks: { color: "#94a3b8" },
                    grid: { color: "rgba(148, 163, 184, 0.08)" },
                },
            },
            plugins: {
                legend: { labels: { color: "#e2e8f0" } },
            },
        },
    });
}

function chartDataset(label, color, extras = {}) {
    return {
        label,
        data: [],
        borderColor: color,
        backgroundColor: `${color}22`,
        borderWidth: 2,
        tension: 0.35,
        fill: false,
        pointRadius: 0,
        pointHoverRadius: 3,
        spanGaps: true,
        ...extras,
    };
}

async function syncDashboardData(force = false) {
    try {
        const now = Date.now();
        if (!force && state.bootstrapComplete && now - (state.lastRefreshTime || 0) < 2000) {
            return; // Throttle refreshes
        }
        state.lastRefreshTime = now;
        setConnectionState("loading");
        const metricsContext = getMetricsContext();
        const querySuffix = metricsContext.agentId ? `?agent_id=${encodeURIComponent(metricsContext.agentId)}` : "";
        const historyPath = `/metrics/history?hours=${metricsContext.historyHours}&interval=${metricsContext.interval}${metricsContext.agentId ? `&agent_id=${encodeURIComponent(metricsContext.agentId)}` : ""}`;

        // Parallel API calls
        const [
            metrics,
            agents,
            alerts,
            forecast,
            anomalies,
            optimizations,
            systemStatus,
            history
        ] = await Promise.all([
            fetchMetricSnapshot(metricsContext.agentId).catch(() => null),
            fetchJson("/agents").catch(() => null),
            fetchJson(`/alerts${querySuffix}`).catch(() => null),
            fetchJson(`/dashboard/qos-forecast${querySuffix}`).catch(() => null),
            fetchJson(`/anomalies${querySuffix}`).catch(() => null),
            fetchJson(`/optimizations${querySuffix}`).catch(() => null),
            fetchJson("/system/status").catch(() => null),
            fetchJson(historyPath).catch(() => null)
        ]);

        // Update state with fetched data
        if (metrics) {
            state.currentMetrics = metrics;
        }

        if (agents) {
            state.agents = agents;
            renderMetricsFilters(agents);
            renderAgents(agents);
        }

        if (alerts) {
            state.alerts = alerts;
            renderAlerts(alerts);
        }

        if (forecast) {
            state.forecast = forecast;
            renderForecast(forecast);
        }

        if (anomalies) {
            state.anomalies = anomalies;
            renderAnomalies(anomalies);
        }

        if (optimizations) {
            state.optimizations = optimizations;
            renderOptimizations(optimizations);
        }

        if (systemStatus) {
            state.systemStatus = systemStatus;
        }
        renderSystemStatus();

        if (history && history.data) {
            state.history = history.data.map(row => normalizeHistoryRow(row));
        }

        const hasAnyData = Boolean(metrics || agents?.length || alerts?.length || anomalies?.length || optimizations?.length || systemStatus);

        // Global UI Update
        updateMetricCards();
        updateCharts();
        renderHistory();
        renderMetricsPage();
        handleRealtimeAnomalies();
        setConnectionState(hasAnyData ? "ok" : "error");

        state.bootstrapComplete = true;
        state.lastUpdate = new Date();

    } catch (error) {
        console.error("Error refreshing dashboard:", error);
        setConnectionState("error");
        showNotification("Error refreshing data", "Please check your connection", "error");
    }
}

async function fetchCurrentMetrics() {
    const rows = await safeFetch("/metrics", []);
    if (Array.isArray(rows) && rows.length) {
        return normalizeMetric(rows[0]);
    }

    const latest = await safeFetch("/metrics/latest", null);
    return normalizeMetric(latest || {});
}

async function fetchMetricSnapshot(agentId = "") {
    if (!agentId) {
        const latest = await fetchJson("/metrics/latest");
        return normalizeMetric(latest);
    }

    const rows = await fetchJson(`/metrics?agent_id=${encodeURIComponent(agentId)}&limit=1`);
    if (Array.isArray(rows) && rows.length) {
        return normalizeMetric(rows[0]);
    }

    const fallbackAgent = state.agents.find((agent) => agent.agent_id === agentId);
    if (fallbackAgent) {
        return normalizeMetric({
            latency: fallbackAgent.latency,
            jitter: fallbackAgent.jitter,
            packet_loss: fallbackAgent.packet_loss,
            bandwidth: fallbackAgent.bandwidth,
            cpu_usage: fallbackAgent.cpu_usage,
            ram_usage: fallbackAgent.ram_usage,
            timestamp: fallbackAgent.last_seen || new Date().toISOString(),
        });
    }

    const latest = await fetchJson("/metrics/latest");
    return normalizeMetric(latest);
}

async function safeFetch(path, fallback) {
    try {
        return await fetchJson(path);
    } catch (error) {
        console.error(`Fetch failed for ${path}`, error);
        return fallback;
    }
}

async function fetchJson(path, options = {}) {
    console.log(`Fetching: ${path}`);
    const headers = {
        "Content-Type": "application/json",
        ...(window.authManager?.getAuthHeader?.() || {}),
        ...(options.headers || {}),
    };

    const bases = [
        state.apiBase,
        ...API_BASE_CANDIDATES.filter((base) => base !== state.apiBase),
    ];

    let lastError;
    for (const base of bases) {
        const controller = new AbortController();
        const id = setTimeout(() => controller.abort(), 10000);
        try {
            const response = await fetch(`${base}${path}`, {
                ...options,
                headers,
                signal: controller.signal,
            });
            clearTimeout(id);
            console.log(`Response for ${path} from ${base}: ${response.status}`);

            if (response.status === 401 && window.authManager) {
                window.authManager.logout();
                throw new Error("Unauthorized");
            }

            if (!response.ok) {
                const contentType = response.headers.get("content-type");
                if (contentType && contentType.includes("application/json")) {
                    const err = await response.json();
                    throw new Error(err.detail || `HTTP ${response.status}`);
                }
                throw new Error(`HTTP ${response.status}`);
            }

            state.apiBase = base;
            return await response.json();
        } catch (error) {
            clearTimeout(id);
            lastError = error;
        }
    }

    throw lastError;
}

function renderDashboard() {
    updateMetricCards();
    renderSystemStatus();
    renderMetricsFilters(state.agents);
    renderAgents(state.agents);
    renderAnomalies(state.anomalies);
    renderForecast(state.forecast);
    renderAlerts(state.alerts);
    renderOptimizations(state.optimizations);
    renderHistory();
    updateCharts();
    renderMetricsPage();
}

function updateMetricCards() {
    const metrics = state.currentMetrics || normalizeMetric({});
    const networkStatus = evaluateNetworkStatus(metrics, state.anomalies, state.alerts);
    const qosScore = computeMetricsQosScore(metrics, state.forecast, state.alerts, state.anomalies);

    setText("overview-latency", formatMetric(metrics.latency, "ms"));
    setText("overview-bandwidth", formatMetric(metrics.bandwidth, "Mbps"));
    setText("overview-packetloss", formatMetric(metrics.packetLoss, "%"));
    setText("overview-cpu", formatMetric(metrics.cpu, "%"));
    setText("overview-ram", formatMetric(metrics.ram, "%"));
    setText("overview-anomalies", String(state.anomalies.length));
    setText("overview-prediction", formatMetric(state.forecast?.forecast?.latency_ms, "ms"));
    setText("overview-alerts", String(state.alerts.length));
    setText("overview-optimizations", String(state.optimizations.length));

    setText("metrics-latency", formatMetric(metrics.latency, "ms"));
    setText("metrics-jitter", formatMetric(metrics.jitter, "ms"));
    setText("metrics-packetloss", formatMetric(metrics.packetLoss, "%"));
    setText("metrics-bandwidth", formatMetric(metrics.bandwidth, "Mbps"));
    setText("metrics-cpu", formatMetric(metrics.cpu, "%"));
    setText("metrics-ram", formatMetric(metrics.ram, "%"));
    setText("metrics-disk", formatMetric(metrics.disk, "%"));
    setText("metrics-networkio", formatMetric(metrics.networkIo, "Mbps"));
    setText("metrics-qos-score", `${Math.round(qosScore)}`);
    setText("metrics-qos-label", networkStatus.label);
    setText("metrics-future-latency", formatMetric(state.forecast?.forecast?.latency_ms, "ms"));
    setText("metrics-future-gap", formatForecastGap(metrics.latency, state.forecast?.forecast?.latency_ms));
    setText("metrics-forecast-confidence", `Confiance ${formatConfidence(state.forecast?.confidence)}`);
    setText("metrics-alert-count", String(state.alerts.length));
    setText("metrics-alert-summary", summarizeMetricAlerts(state.alerts));
    setText("metrics-history-label", `Fenetre ${formatHistoryWindowLabel(getMetricsContext().historyHours)}`);
    setText("metrics-scope-label", resolveMetricsScopeLabel());

    updateMetricStatusRow("latency", metrics.latency, getMetricTrend("latency"), classifyMetricState("latency", metrics.latency));
    updateMetricStatusRow("jitter", metrics.jitter, getMetricTrend("jitter"), classifyMetricState("jitter", metrics.jitter));
    updateMetricStatusRow("packetloss", metrics.packetLoss, getMetricTrend("packetLoss"), classifyMetricState("packetLoss", metrics.packetLoss));
    updateMetricStatusRow("bandwidth", metrics.bandwidth, getMetricTrend("bandwidth"), classifyMetricState("bandwidth", metrics.bandwidth));
    updateMetricStatusRow("cpu", metrics.cpu, getMetricTrend("cpu"), classifyMetricState("cpu", metrics.cpu));
    updateMetricStatusRow("ram", metrics.ram, getMetricTrend("ram"), classifyMetricState("ram", metrics.ram));

    setStatusText("overview-network-status", networkStatus.label, networkStatus.level);
    setText("overview-network-status-detail", networkStatus.detail);
}

function renderSystemStatus() {
    const status = state.systemStatus || buildFallbackSystemStatus();
    setText("system-api-status", `API: ${String(status.api || status.api_status || "online").toUpperCase()}`);
    setText("system-ai-status", `AI Model: ${String(status.ai_model || status.ai_model_status || "running")}`);
    setText("system-agents-status", `Agents: ${status.agents_active ?? 0} active`);
    setText("system-db-status", `DB: ${(status.database || "sqlite").toUpperCase()}`);
}

function renderMetricsFilters(agents) {
    const agentSelect = document.getElementById("metrics-agent-filter");
    const windowSelect = document.getElementById("metrics-window-filter");
    if (!agentSelect) {
        return;
    }

    const currentValue = state.metricsAgentId || agentSelect.value || "";
    const options = [
        `<option value="">Tous les agents</option>`,
        ...(agents || []).map((agent) => `<option value="${escapeAttribute(agent.agent_id)}">${escapeHtml(agent.name || agent.agent_id)} · ${escapeHtml(agent.location || "N/A")}</option>`),
    ];

    agentSelect.innerHTML = options.join("");
    agentSelect.value = currentValue;

    if (windowSelect) {
        windowSelect.value = String(state.metricsHistoryHours || 24);
    }
}

function renderMetricsPage() {
    if (!isMetricsPage()) {
        return;
    }

    renderMetricsSmartAnalysis();
    renderMetricsAlertsPanel();
    renderMetricsHealthBreakdown();
    renderMetricsHistoryTable();
}

function renderAgents(agents) {
    const tbody = document.getElementById("agents-table");
    if (!tbody) {
        return;
    }

    const searchValue = (document.getElementById("agent-search")?.value || "").trim().toLowerCase();
    const filterValue = (document.getElementById("agent-filter")?.value || "").trim().toLowerCase();
    const locationFilter = (document.getElementById("agent-location-filter")?.value || "").trim().toLowerCase();
    
    const filtered = (agents || []).filter((agent) => {
        const haystack = `${agent.name || ""} ${agent.agent_id || ""} ${agent.ip_address || ""} ${agent.location || ""}`.toLowerCase();
        const status = String(agent.status || "").toLowerCase();
        const location = String(agent.location || "").toLowerCase();
        
        return (!searchValue || haystack.includes(searchValue)) && 
               (!filterValue || status === filterValue) &&
               (!locationFilter || location === locationFilter);
    });

    renderAgentMap(filtered);

    if (!filtered.length) {
        tbody.innerHTML = `<tr><td colspan="15" class="empty-state">Aucun agent a afficher</td></tr>`;
        return;
    }

    tbody.innerHTML = filtered.map((agent) => {
        const healthScore = agent.health_score ?? 100;
        const scoreColor = healthScore > 90 ? "text-green-400" : (healthScore > 70 ? "text-amber-400" : "text-red-400");
        const lastSeenStr = formatTime(agent.last_seen);
        const anomalySeverity = severityBucket(agent.lstm_anomaly_severity || "info");
        const anomalyColor = anomalySeverity === "critical" ? "text-red-300" : (anomalySeverity === "warning" ? "text-amber-300" : "text-emerald-300");
        const predictionValue = Number(agent.predicted_latency_ms || 0);
        const predictionColor = predictionValue >= 100 ? "text-red-300" : (predictionValue >= 75 ? "text-amber-300" : "text-sky-300");
        
        return `
        <tr class="hover:bg-white/5 transition-colors cursor-pointer" onclick="showAgentDetails('${agent.agent_id}')">
            <td class="font-semibold">
                <div class="flex flex-col gap-1">
                    <span>${escapeHtml(agent.name || agent.agent_id)}</span>
                    <span class="text-[10px] text-slate-500 font-normal uppercase tracking-wider">${escapeHtml(agent.location || "N/A")} · ${escapeHtml(agent.site_type || "site edge")}</span>
                </div>
            </td>
            <td>
                <div class="flex flex-col gap-1">
                    <span class="text-slate-200">${escapeHtml(agent.region || "N/A")}</span>
                    <span class="text-[10px] font-mono text-slate-500">${escapeHtml(agent.ip_address || "N/A")}</span>
                </div>
            </td>
            <td>
                <div class="flex flex-col gap-1">
                    ${renderStatusPill(agent.status)}
                    <span class="text-[10px] text-slate-500">${escapeHtml(agent.fault_label || agent.network_profile || "")}</span>
                </div>
            </td>
            <td class="text-slate-200">${formatMetric(agent.latency, "ms")}</td>
            <td class="text-slate-200">${formatMetric(agent.bandwidth, "Mbps")}</td>
            <td class="text-slate-200">${formatMetric(agent.packet_loss, "%")}</td>
            <td class="text-slate-200">${formatMetric(agent.jitter, "ms")}</td>
            <td class="text-slate-200">${formatMetric(agent.cpu_usage ?? agent.cpu, "%")}</td>
            <td class="text-slate-200">${formatMetric(agent.ram_usage ?? agent.ram, "%")}</td>
            <td class="font-bold ${scoreColor}">${health_score_to_label(healthScore)}</td>
            <td>
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold ${anomalyColor}">${escapeHtml(agent.lstm_anomaly_label || "LSTM stable")}</span>
                    <span class="text-[10px] text-slate-500">${agent.anomalies_24h || 0} evenement(s)</span>
                </div>
            </td>
            <td>
                <div class="flex flex-col gap-1">
                    <span class="font-semibold ${predictionColor}">${formatMetric(agent.predicted_latency_ms, "ms")}</span>
                    <span class="text-[10px] text-slate-500">conf. ${formatConfidence(agent.prediction_confidence)}</span>
                </div>
            </td>
            <td>
                <div class="flex flex-col gap-1 text-[11px]">
                    <span class="text-red-300">${agent.active_alerts || 0} alertes</span>
                    <span class="text-amber-300">${agent.anomalies_24h || 0} anomalies</span>
                    <span class="text-emerald-300">${agent.pending_optimizations || 0} optimisations</span>
                </div>
            </td>
            <td class="text-slate-400 text-xs">${lastSeenStr}</td>
            <td>
                <div class="flex flex-wrap gap-1" onclick="event.stopPropagation()">
                    <button data-permission="manage_system" onclick="handleAgentAction('${agent.agent_id}', 'restart')" class="rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-[11px] font-semibold text-slate-200 transition hover:bg-white/10">
                        <i class="fas fa-rotate-right mr-1"></i>Restart
                    </button>
                    <button data-permission="manage_system" onclick="handleAgentAction('${agent.agent_id}', '${agent.is_enabled ? "disable" : "enable"}')" class="rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-[11px] font-semibold ${agent.is_enabled ? "text-red-300" : "text-emerald-300"} transition hover:bg-white/10">
                        <i class="fas ${agent.is_enabled ? "fa-ban" : "fa-play"} mr-1"></i>${agent.is_enabled ? "Disable" : "Enable"}
                    </button>
                    <button data-permission="view_logs" onclick="handleAgentAction('${agent.agent_id}', 'logs')" class="rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-[11px] font-semibold text-slate-200 transition hover:bg-white/10">
                        <i class="fas fa-file-lines mr-1"></i>Logs
                    </button>
                    <button onclick="showAgentDetails('${agent.agent_id}')" class="rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-[11px] font-semibold text-sky-300 transition hover:bg-white/10">
                        <i class="fas fa-circle-info mr-1"></i>Details
                    </button>
                    <button data-permission="manage_system" onclick="handleAgentAction('${agent.agent_id}', 'simulate-outage')" class="rounded-lg border border-red-500/20 bg-red-500/10 px-2 py-1 text-[11px] font-semibold text-red-300 transition hover:bg-red-500/20">
                        <i class="fas fa-bolt mr-1"></i>Panne
                    </button>
                </div>
            </td>
        </tr>
    `;
    }).join("");
    window.applyPermissionChecks?.();
}

function health_score_to_label(score) {
    if (score > 90) return `${score}% · Bon`;
    if (score > 70) return `${score}% · Stable`;
    return `${score}% · Risque`;
}

async function handleAgentAction(agentId, action) {
    const confirmMap = {
        'restart': 'Redemarrer l\'agent ?',
        'disable': 'Desactiver l\'agent ?',
        'enable': 'Activer l\'agent ?',
        'simulate-outage': 'Simuler une panne regionale intelligente sur cet agent ?',
        'logs': null
    };

    if (confirmMap[action] && !confirm(confirmMap[action])) return;

    if (action === 'logs') {
        showAgentLogs(agentId);
        return;
    }

    try {
        const response = await fetchJson(`/agents/${agentId}/${action}`, { method: 'POST' });
        showNotification("Controle agent", response.message || "Action effectuee", "success");
        await syncDashboardData(true);
    } catch (error) {
        showNotification("Controle agent", error.message || "Action impossible", "error");
    }
}

async function showAgentLogs(agentId) {
    try {
        const data = await fetchJson(`/agents/${agentId}/logs`);
        const logs = Array.isArray(data) ? data : (data.logs || []);
        const logsHtml = logs.map(log => `
            <div class="mb-2 border-b border-white/5 pb-2 last:border-0">
                <div class="flex justify-between text-[10px] text-slate-500 mb-1">
                    <span>${formatDateTime(log.created_at || log.timestamp)}</span>
                    <span class="${String(log.level).toUpperCase() === 'ERROR' ? 'text-red-400' : (String(log.level).toUpperCase() === 'WARNING' ? 'text-amber-400' : 'text-blue-400')}">${escapeHtml(String(log.level || 'INFO').toUpperCase())}</span>
                </div>
                <div class="text-xs font-mono text-slate-300">${escapeHtml(log.message)}</div>
            </div>
        `).join("") || `<div class="text-slate-500">Aucun log disponible pour cet agent.</div>`;
        document.getElementById('logs-modal-content').innerHTML = logsHtml;
        document.getElementById('logs-modal-title').textContent = `Logs: ${agentId}`;
        document.getElementById('logs-modal').classList.remove('hidden');
    } catch (error) {
        showNotification("Logs", "Impossible de recuperer les logs", "error");
    }
}

async function showAgentDetails(agentId) {
    try {
        const currentAgent = state.agents.find((agent) => agent.agent_id === agentId);
        if (!currentAgent) return;

        const details = await fetchJson(`/agents/${agentId}/details`).catch(() => buildFallbackAgentDetails(currentAgent));
        const agent = details.agent || currentAgent;
        const related = details.related || {};

        setText('detail-agent-name', agent.name || agent.agent_id);
        setText('detail-agent-id', agent.agent_id);
        document.getElementById('detail-agent-status').innerHTML = renderStatusPill(agent.status);
        setText('detail-agent-score', health_score_to_label(agent.health_score || 100));
        setText('detail-agent-anomalies', String(agent.anomalies_24h || 0));
        setText('detail-agent-alerts', String(agent.active_alerts || 0));
        setText('detail-agent-prediction', `${formatMetric(agent.predicted_latency_ms, "ms")} (${formatConfidence(agent.prediction_confidence)})`);
        setText('detail-agent-optimizations', String(agent.pending_optimizations || 0));
        setText('detail-agent-location', agent.location || 'Unknown');
        setText('detail-agent-region', agent.region || 'N/A');
        setText('detail-agent-ip', agent.ip_address || 'N/A');
        setText('detail-agent-site-type', agent.site_type || 'Edge');
        setText('detail-agent-backhaul', agent.backhaul || 'N/A');
        setText('detail-agent-hub', agent.hub_name || details.regional_context?.hub_name || 'N/A');
        setText('detail-agent-version', agent.version || 'N/A');
        setText('detail-agent-uptime', formatUptime(agent.uptime));
        setText('detail-agent-profile', agent.network_profile || details.regional_context?.network_profile || '--');

        renderDetailAdminActions(agent);
        renderAgentNeighborList(details.neighbors || []);
        renderAgentRelatedLists(related);
        document.getElementById('agent-details-modal').classList.remove('hidden');
        renderAgentDetailCharts(agent, details.history || buildFallbackAgentHistory(agent));
        window.applyPermissionChecks?.();
    } catch (error) {
        console.error("Error showing agent details:", error);
    }
}

function renderDetailAdminActions(agent) {
    const container = document.getElementById('detail-agent-admin-actions');
    if (!container) return;

    container.innerHTML = `
        <button data-permission="manage_system" onclick="handleAgentAction('${escapeAttribute(agent.agent_id)}', 'restart')" class="rounded-xl border border-white/10 bg-white/5 px-4 py-2 text-sm font-semibold text-slate-100 transition hover:bg-white/10">
            <i class="fas fa-rotate-right mr-2"></i>Restart agent
        </button>
        <button data-permission="manage_system" onclick="handleAgentAction('${escapeAttribute(agent.agent_id)}', '${agent.is_enabled ? "disable" : "enable"}')" class="rounded-xl border border-white/10 bg-white/5 px-4 py-2 text-sm font-semibold ${agent.is_enabled ? "text-red-300" : "text-emerald-300"} transition hover:bg-white/10">
            <i class="fas ${agent.is_enabled ? "fa-ban" : "fa-play"} mr-2"></i>${agent.is_enabled ? "Disable agent" : "Enable agent"}
        </button>
        <button data-permission="view_logs" onclick="showAgentLogs('${escapeAttribute(agent.agent_id)}')" class="rounded-xl border border-white/10 bg-white/5 px-4 py-2 text-sm font-semibold text-slate-100 transition hover:bg-white/10">
            <i class="fas fa-file-lines mr-2"></i>Voir logs
        </button>
        <button onclick="showAgentDetails('${escapeAttribute(agent.agent_id)}')" class="rounded-xl border border-sky-500/20 bg-sky-500/10 px-4 py-2 text-sm font-semibold text-sky-300 transition hover:bg-sky-500/20">
            <i class="fas fa-circle-info mr-2"></i>Voir details
        </button>
        <button data-permission="manage_system" onclick="handleAgentAction('${escapeAttribute(agent.agent_id)}', 'simulate-outage')" class="rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-2 text-sm font-semibold text-red-300 transition hover:bg-red-500/20">
            <i class="fas fa-bolt mr-2"></i>Simuler panne
        </button>
    `;
}

function renderAgentMap(agents) {
    const container = document.getElementById('network-map-container');
    if (!container) return;

    const topologyPanel = document.getElementById('agent-topology-panel');
    const opsPanel = document.getElementById('agent-ops-panel');
    const regionsPanel = document.getElementById('agent-regions-panel');

    if (!agents.length) {
        container.innerHTML = `<div class="text-xs text-slate-500">Aucun agent disponible</div>`;
        if (topologyPanel) topologyPanel.innerHTML = `<div class="empty-state">Aucune topologie a afficher</div>`;
        if (opsPanel) opsPanel.innerHTML = `<div class="empty-state">Aucune operation disponible</div>`;
        if (regionsPanel) regionsPanel.innerHTML = `<div class="empty-state">Aucune region disponible</div>`;
        return;
    }

    const groupedRegions = groupAgentsByRegion(agents);
    container.innerHTML = Object.entries(groupedRegions).map(([region, items]) => `
        <div class="flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-xs">
            <span class="h-2 w-2 rounded-full ${regionStatusClass(items)}"></span>
            <span class="font-medium">${escapeHtml(region)}</span>
            <span class="text-slate-500">${items.length} agent(s)</span>
        </div>
    `).join("");

    if (topologyPanel) topologyPanel.innerHTML = renderTopologyPanel(agents);
    if (opsPanel) opsPanel.innerHTML = renderOpsPanel(agents);
    if (regionsPanel) regionsPanel.innerHTML = renderRegionsPanel(groupedRegions);
}

function renderAgentNeighborList(neighbors) {
    const container = document.getElementById('detail-agent-neighbors');
    if (!container) return;
    if (!neighbors.length) {
        container.innerHTML = `<div class="empty-state">Aucun voisin reseau notable</div>`;
        return;
    }
    container.innerHTML = neighbors.map((neighbor) => `
        <button onclick="showAgentDetails('${escapeAttribute(neighbor.agent_id)}')" class="flex w-full items-center justify-between rounded-2xl border border-white/5 bg-slate-950/50 px-4 py-3 text-left transition hover:bg-white/5">
            <div>
                <p class="font-semibold text-slate-100">${escapeHtml(neighbor.name || neighbor.agent_id)}</p>
                <p class="mt-1 text-[11px] uppercase tracking-[0.2em] text-slate-500">${escapeHtml(neighbor.location || "N/A")} · ${escapeHtml(neighbor.role || "edge")}</p>
            </div>
            <div class="text-right">
                <p class="text-xs text-slate-300">${formatMetric(neighbor.latency_ms, "ms")}</p>
                <p class="mt-1 text-[11px] text-slate-500">${health_score_to_label(neighbor.health_score || 0)}</p>
            </div>
        </button>
    `).join("");
}

function renderAgentRelatedLists(related) {
    renderDetailList('detail-agent-alert-list', related.alerts || [], (item) => `
        <article class="rounded-2xl border border-white/5 bg-slate-950/50 p-4">
            <div class="mb-2">${renderSeverityPill(item.severity)}</div>
            <p class="font-semibold">${escapeHtml(item.title || "Alerte")}</p>
            <p class="mt-2 text-xs text-slate-400">${escapeHtml(item.description || "Aucune description")}</p>
        </article>
    `, 'Aucune alerte active');
    renderDetailList('detail-agent-anomaly-list', related.anomalies || [], (item) => `
        <article class="rounded-2xl border border-white/5 bg-slate-950/50 p-4">
            <div class="mb-2">${renderSeverityPill(item.severity)}</div>
            <p class="font-semibold">${escapeHtml(item.type || "LSTM stable")}</p>
            <p class="mt-2 text-xs text-slate-400">${escapeHtml(item.description || "Aucune derive detectee")}</p>
            <p class="mt-2 text-[11px] text-slate-500">Confiance ${formatConfidence(item.confidence)}</p>
        </article>
    `, 'Aucune anomalie LSTM');
    renderDetailList('detail-agent-optimization-list', related.optimizations || [], (item) => `
        <article class="rounded-2xl border border-white/5 bg-slate-950/50 p-4">
            <div class="mb-2">${renderPriorityPill(item.priority)}</div>
            <p class="font-semibold">${escapeHtml(item.title || "Optimisation")}</p>
            <p class="mt-2 text-xs text-slate-400">${escapeHtml(item.description || "Aucune optimisation proposee")}</p>
        </article>
    `, 'Aucune optimisation en attente');
}

function renderDetailList(containerId, items, renderer, emptyText) {
    const container = document.getElementById(containerId);
    if (!container) return;
    container.innerHTML = items.length ? items.map(renderer).join("") : `<div class="empty-state">${escapeHtml(emptyText)}</div>`;
}

function renderAgentDetailCharts(agent, history) {
    if (typeof Chart === "undefined") return;

    const latencyCanvas = document.getElementById('detail-agent-latency-chart');
    const capacityCanvas = document.getElementById('detail-agent-capacity-chart');
    if (!latencyCanvas || !capacityCanvas) return;

    state.charts.agentDetailLatency?.destroy?.();
    state.charts.agentDetailCapacity?.destroy?.();

    const labels = history.map((point) => formatTime(point.timestamp));
    const latencySeries = history.map((point) => point.latency);
    const predictionSeries = history.map((point) => point.predicted_latency_ms);
    const bandwidthSeries = history.map((point) => point.bandwidth);
    const lossSeries = history.map((point) => point.packet_loss);
    const healthSeries = history.map((point) => point.health_score);

    state.charts.agentDetailLatency = new Chart(latencyCanvas.getContext('2d'), {
        type: 'line',
        data: {
            labels,
            datasets: [
                { label: 'Latence reelle', data: latencySeries, borderColor: '#60a5fa', backgroundColor: '#60a5fa22', borderWidth: 2, pointRadius: 0, tension: 0.35 },
                { label: 'Latence predite', data: predictionSeries, borderColor: '#f97316', backgroundColor: '#f9731622', borderWidth: 2, pointRadius: 0, tension: 0.35, borderDash: [8, 5] },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { labels: { color: '#e2e8f0' } } },
            scales: {
                x: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.08)' } },
                y: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.08)' } },
            },
        },
    });

    state.charts.agentDetailCapacity = new Chart(capacityCanvas.getContext('2d'), {
        type: 'line',
        data: {
            labels,
            datasets: [
                { label: 'Bande passante', data: bandwidthSeries, borderColor: '#22c55e', backgroundColor: '#22c55e22', borderWidth: 2, pointRadius: 0, tension: 0.35, yAxisID: 'y' },
                { label: 'Packet loss', data: lossSeries, borderColor: '#ef4444', backgroundColor: '#ef444422', borderWidth: 2, pointRadius: 0, tension: 0.35, yAxisID: 'y1' },
                { label: 'Health score', data: healthSeries, borderColor: '#a855f7', backgroundColor: '#a855f722', borderWidth: 2, pointRadius: 0, tension: 0.35, yAxisID: 'y1' },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { labels: { color: '#e2e8f0' } } },
            scales: {
                x: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.08)' } },
                y: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.08)' } },
                y1: { position: 'right', ticks: { color: '#94a3b8' }, grid: { drawOnChartArea: false } },
            },
        },
    });
}

function renderTopologyPanel(agents) {
    const lines = agents.map((agent) => {
        const hub = resolveBackboneTarget(agent, agents);
        if (!hub || hub.agent_id === agent.agent_id) return '';
        const linkLatency = agent.latency && hub.latency ? ((Number(agent.latency) + Number(hub.latency)) / 2).toFixed(1) : '--';
        const lineColor = Number(agent.health_score || 0) >= 85 ? '#34d399' : (Number(agent.health_score || 0) >= 60 ? '#f59e0b' : '#ef4444');
        return `<line x1="${agent.coords?.x || 50}" y1="${agent.coords?.y || 50}" x2="${hub.coords?.x || 50}" y2="${hub.coords?.y || 50}" stroke="${lineColor}" stroke-width="0.6" stroke-opacity="0.65"></line>
                <text x="${((agent.coords?.x || 50) + (hub.coords?.x || 50)) / 2}" y="${((agent.coords?.y || 50) + (hub.coords?.y || 50)) / 2}" fill="${lineColor}" font-size="2.2">${linkLatency}ms</text>`;
    }).join("");

    const nodes = agents.map((agent) => {
        const score = Number(agent.health_score || 0);
        const tone = score >= 85 ? 'border-emerald-400/40 text-emerald-300' : (score >= 60 ? 'border-amber-400/40 text-amber-300' : 'border-red-400/40 text-red-300');
        return `
            <button onclick="showAgentDetails('${escapeAttribute(agent.agent_id)}')" class="absolute min-w-[110px] -translate-x-1/2 -translate-y-1/2 rounded-2xl border ${tone} bg-slate-950/85 px-3 py-2 text-left shadow-xl transition hover:scale-[1.02]" style="left:${agent.coords?.x || 50}%; top:${agent.coords?.y || 50}%;">
                <div class="flex items-center gap-2">
                    <span class="h-2.5 w-2.5 rounded-full ${regionStatusClass([agent])}"></span>
                    <span class="text-[11px] font-bold uppercase tracking-[0.18em]">${escapeHtml(agent.location || agent.agent_id)}</span>
                </div>
                <p class="mt-2 text-xs text-slate-200">${formatMetric(agent.latency, "ms")} | ${health_score_to_label(score)}</p>
            </button>
        `;
    }).join("");

    return `
        <div class="flex items-start justify-between gap-3">
            <div>
                <p class="text-xs uppercase tracking-[0.25em] text-slate-500">Backbone national</p>
                <h3 class="mt-2 text-lg font-semibold">Carte operationnelle Algerie Telecom</h3>
                <p class="mt-1 text-sm text-slate-400">15 a 20 agents distribues, relies par hub regional et prediction QoS.</p>
            </div>
            <div class="rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-right text-sm">
                <p class="text-slate-500">Agents visibles</p>
                <p class="text-xl font-bold text-white">${agents.length}</p>
            </div>
        </div>
        <div class="relative mt-5 h-[380px] overflow-hidden rounded-3xl border border-white/5 bg-[radial-gradient(circle_at_top,#1e293b,transparent_52%),linear-gradient(180deg,rgba(15,23,42,0.95),rgba(2,6,23,0.98))]">
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" class="absolute inset-0 h-full w-full opacity-80">${lines}</svg>
            ${nodes}
            <div class="absolute bottom-4 left-4 rounded-2xl border border-white/10 bg-slate-950/80 px-4 py-3 text-xs text-slate-300">
                <p class="font-semibold text-white">Lecture rapide</p>
                <p class="mt-1">Vert: sain | Ambre: degrade | Rouge: critique</p>
            </div>
        </div>
    `;
}

function renderOpsPanel(agents) {
    const online = agents.filter((agent) => agent.status === 'online').length;
    const warning = agents.filter((agent) => agent.status === 'warning').length;
    const offline = agents.filter((agent) => agent.status === 'offline').length;
    const alerts = agents.reduce((sum, agent) => sum + Number(agent.active_alerts || 0), 0);
    const anomalies = agents.reduce((sum, agent) => sum + Number(agent.anomalies_24h || 0), 0);
    const optimizations = agents.reduce((sum, agent) => sum + Number(agent.pending_optimizations || 0), 0);
    const averageHealth = Math.round(agents.reduce((sum, agent) => sum + Number(agent.health_score || 0), 0) / Math.max(agents.length, 1));
    const worstAgent = [...agents].sort((left, right) => Number(left.health_score || 0) - Number(right.health_score || 0))[0];

    return `
        <p class="text-xs uppercase tracking-[0.25em] text-slate-500">Operations admin</p>
        <div class="mt-4 grid grid-cols-2 gap-3">
            <div class="rounded-2xl border border-white/5 bg-slate-950/60 p-4"><p class="text-xs text-slate-500">Online</p><p class="mt-1 text-2xl font-bold text-emerald-300">${online}</p></div>
            <div class="rounded-2xl border border-white/5 bg-slate-950/60 p-4"><p class="text-xs text-slate-500">Warning</p><p class="mt-1 text-2xl font-bold text-amber-300">${warning}</p></div>
            <div class="rounded-2xl border border-white/5 bg-slate-950/60 p-4"><p class="text-xs text-slate-500">Offline</p><p class="mt-1 text-2xl font-bold text-red-300">${offline}</p></div>
            <div class="rounded-2xl border border-white/5 bg-slate-950/60 p-4"><p class="text-xs text-slate-500">Health moyen</p><p class="mt-1 text-2xl font-bold text-white">${averageHealth}%</p></div>
        </div>
        <div class="mt-4 rounded-2xl border border-white/5 bg-slate-950/60 p-4 text-sm">
            <p class="text-slate-500">Correlation IA</p>
            <div class="mt-3 grid grid-cols-3 gap-3 text-center">
                <div><p class="text-lg font-bold text-red-300">${alerts}</p><p class="text-[11px] text-slate-500">alertes</p></div>
                <div><p class="text-lg font-bold text-amber-300">${anomalies}</p><p class="text-[11px] text-slate-500">anomalies</p></div>
                <div><p class="text-lg font-bold text-emerald-300">${optimizations}</p><p class="text-[11px] text-slate-500">optimisations</p></div>
            </div>
            <p class="mt-4 text-xs text-slate-400">Point a surveiller: <span class="font-semibold text-slate-200">${escapeHtml(worstAgent?.name || 'N/A')}</span> | ${health_score_to_label(worstAgent?.health_score || 0)}</p>
        </div>
    `;
}

function renderRegionsPanel(groupedRegions) {
    return `
        <p class="text-xs uppercase tracking-[0.25em] text-slate-500">Regions</p>
        <div class="mt-4 space-y-3">
            ${Object.entries(groupedRegions).map(([region, items]) => {
                const avgLatency = average(items.map((agent) => agent.latency));
                const avgBandwidth = average(items.map((agent) => agent.bandwidth));
                const avgHealth = Math.round(average(items.map((agent) => agent.health_score)));
                return `
                    <div class="rounded-2xl border border-white/5 bg-slate-950/60 p-4">
                        <div class="flex items-center justify-between gap-3">
                            <p class="font-semibold text-slate-100">${escapeHtml(region)}</p>
                            <span class="text-xs text-slate-500">${items.length} agent(s)</span>
                        </div>
                        <div class="mt-3 grid grid-cols-3 gap-3 text-xs">
                            <div><p class="text-slate-500">Latence</p><p class="mt-1 font-semibold text-slate-200">${formatMetric(avgLatency, "ms")}</p></div>
                            <div><p class="text-slate-500">Bande</p><p class="mt-1 font-semibold text-slate-200">${formatMetric(avgBandwidth, "Mbps")}</p></div>
                            <div><p class="text-slate-500">Health</p><p class="mt-1 font-semibold text-slate-200">${avgHealth}%</p></div>
                        </div>
                    </div>
                `;
            }).join("")}
        </div>
    `;
}

function groupAgentsByRegion(agents) {
    return agents.reduce((groups, agent) => {
        const key = agent.region || 'Non classe';
        if (!groups[key]) groups[key] = [];
        groups[key].push(agent);
        return groups;
    }, {});
}

function resolveBackboneTarget(agent, agents) {
    const regionalCore = agents.find((candidate) => candidate.region === agent.region && candidate.topology_role === 'core' && candidate.agent_id !== agent.agent_id);
    if (regionalCore) return regionalCore;
    return agents.find((candidate) => candidate.location === 'Alger' && candidate.topology_role === 'core') || agents[0];
}

function regionStatusClass(agents) {
    const hasOffline = agents.some((agent) => agent.status === 'offline');
    const hasWarning = agents.some((agent) => agent.status === 'warning');
    if (hasOffline) return 'bg-red-500';
    if (hasWarning) return 'bg-amber-500';
    return 'bg-emerald-500';
}

function buildFallbackAgentDetails(agent) {
    const alerts = (state.alerts || []).filter((item) => String(item.agent_id || item.agentId || '') === agent.agent_id).slice(0, 3);
    const anomalies = (state.anomalies || []).filter((item) => String(item.agent_id || item.agentId || '') === agent.agent_id).slice(0, 3);
    const optimizations = (state.optimizations || []).filter((item) => String(item.agent_id || item.agentId || '') === agent.agent_id).slice(0, 3);
    const neighbors = (state.agents || []).filter((item) => item.region === agent.region && item.agent_id !== agent.agent_id).slice(0, 4).map((item) => ({
        agent_id: item.agent_id,
        name: item.name,
        location: item.location,
        role: item.topology_role,
        status: item.status,
        latency_ms: item.latency,
        health_score: item.health_score,
    }));

    return {
        agent,
        history: buildFallbackAgentHistory(agent),
        related: { alerts, anomalies, optimizations, predictions: [] },
        neighbors,
        regional_context: { hub_name: agent.hub_name, backhaul: agent.backhaul, network_profile: agent.network_profile, site_type: agent.site_type },
    };
}

function buildFallbackAgentHistory(agent) {
    const history = [];
    const now = Date.now();
    const seed = hashText(agent.agent_id || '');
    const baseLatency = Number(agent.latency || 20);
    const baseBandwidth = Number(agent.bandwidth || 100);
    const baseLoss = Number(agent.packet_loss || 0.2);
    const baseHealth = Number(agent.health_score || 80);
    const predicted = Number(agent.predicted_latency_ms || baseLatency + 6);

    for (let index = 15; index >= 0; index -= 1) {
        const phase = Math.sin((seed + index) * 0.42);
        const latency = Math.max(8, roundValue(baseLatency - phase * 5 + (15 - index) * 0.35));
        history.push({
            timestamp: new Date(now - index * 30 * 60 * 1000).toISOString(),
            latency,
            packet_loss: roundValue(Math.max(0.05, baseLoss + Math.abs(phase) * 0.18)),
            bandwidth: roundValue(Math.max(20, baseBandwidth + phase * 8 - (15 - index) * 0.5)),
            jitter: roundValue(Math.max(1.5, Number(agent.jitter || 4) + Math.abs(phase) * 1.4)),
            health_score: Math.max(10, Math.min(99, Math.round(baseHealth - Math.abs(phase) * 6))),
            predicted_latency_ms: roundValue(predicted + phase * 3),
        });
    }

    return history;
}

function formatUptime(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return '--';
    const total = Math.max(0, Math.round(Number(seconds)));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    return `${hours}h ${minutes}m`;
}

function average(values) {
    const filtered = values.filter((value) => value !== null && value !== undefined && !Number.isNaN(Number(value))).map(Number);
    if (!filtered.length) return 0;
    return roundValue(filtered.reduce((sum, value) => sum + value, 0) / filtered.length);
}

function hashText(value) {
    return String(value || '').split('').reduce((sum, char, index) => sum + char.charCodeAt(0) * (index + 1), 0);
}

function health_score_to_label(score) {
    if (score > 90) return `${score}% | Bon`;
    if (score > 70) return `${score}% | Stable`;
    return `${score}% | Risque`;
}

async function registerAgent() {
    const name = document.getElementById('reg-agent-name')?.value;
    const agent_id = document.getElementById('reg-agent-id')?.value;
    const location = document.getElementById('reg-agent-location')?.value;
    const ip = document.getElementById('reg-agent-ip')?.value;
    const description = document.getElementById('reg-agent-desc')?.value;

    if (!agent_id) {
        showNotification("Registration", "Agent ID is required", "error");
        return;
    }

    try {
        await fetchJson('/agents/register', {
            method: 'POST',
            body: JSON.stringify({ agent_id, name, location, ip_address: ip, description })
        });
        showNotification("Registration", "Agent registered successfully", "success");
        document.getElementById('add-agent-modal').classList.add('hidden');
        await syncDashboardData(true);
    } catch (error) {
        showNotification("Registration", error.message || "Failed to register", "error");
    }
}

function renderAnomalies(anomalies) {
    const tbody = document.getElementById("anomalies-table");
    if (!tbody) {
        return;
    }

    if (!Array.isArray(anomalies) || !anomalies.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="empty-state">Aucune anomalie detectee</td></tr>`;
        return;
    }

    tbody.innerHTML = anomalies.map((anomaly) => `
        <tr>
            <td>${formatTime(anomaly.createdAt || anomaly.detectedAt)}</td>
            <td>${escapeHtml(anomaly.type || anomaly.metric_type || "Anomaly")}</td>
            <td>${formatMetric(anomaly.actualValue ?? anomaly.actual_value, inferUnit(anomaly.type || anomaly.metric_type))}</td>
            <td>${renderSeverityPill(anomaly.severity)}</td>
        </tr>
    `).join("");
}

function renderForecast(forecast) {
    const safeForecast = forecast || buildFallbackForecast(state.currentMetrics);
    setText("prediction-now", formatMetric(safeForecast.current?.latency, "ms"));
    setText("prediction-next", formatMetric(safeForecast.forecast?.latency_ms, "ms"));
    setText("prediction-confidence", formatConfidence(safeForecast.confidence));
    setText("prediction-health", String(safeForecast.health_status || "--"));
    setText("overview-prediction-confidence", formatConfidence(safeForecast.confidence));
    setText("overview-health-status", String(safeForecast.health_status || "--"));

    const issues = Array.isArray(safeForecast.issues) ? safeForecast.issues : [];
    const issuesContainer = document.getElementById("predictions-issues");
    if (issuesContainer) {
        issuesContainer.innerHTML = issues.length ? issues.map((issue) => `
            <article class="rounded-2xl border border-slate-800 bg-slate-950/60 p-4">
                <div class="mb-2">${renderSeverityPill(issue.severity || "warning")}</div>
                <p class="font-semibold">${escapeHtml(issue.type || "QoS issue")}</p>
                <p class="mt-2 text-sm text-slate-300">${escapeHtml(issue.description || issue.recommended_action || "No details")}</p>
            </article>
        `).join("") : `<div class="empty-state">Aucune degradation predite</div>`;
    }
}

function renderAlerts(alerts) {
    const tbody = document.getElementById("alerts-table");
    if (!tbody) {
        return;
    }

    const safeAlerts = Array.isArray(alerts) ? alerts : [];
    updateAlertCounters(safeAlerts);

    const filtered = safeAlerts.filter((alert) => state.alertFilter === "all" || severityBucket(alert.severity) === state.alertFilter);
    if (!filtered.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="empty-state">Aucune alerte pour ce filtre</td></tr>`;
        return;
    }

    tbody.innerHTML = filtered.map((alert) => `
        <tr>
            <td>${formatTime(alert.created_at || alert.createdAt)}</td>
            <td>
                <p class="font-semibold">${escapeHtml(alert.title || "Alerte")}</p>
                <p class="mt-1 text-sm text-slate-400">${escapeHtml(alert.description || "Aucune description")}</p>
            </td>
            <td>
                <div class="flex flex-col gap-2">
                    ${renderSeverityPill(alert.severity)}
                    <span class="text-xs text-slate-400">${escapeHtml(alert.status || "open")}</span>
                </div>
            </td>
            <td>
                <div class="flex flex-wrap gap-2">
                    <button onclick="acknowledgeAlert('${escapeAttribute(alert.id || "")}')" data-permission="resolve_alerts" class="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold text-white hover:bg-emerald-500">Ack</button>
                    <button onclick="resolveAlert('${escapeAttribute(alert.id || "")}')" data-permission="resolve_alerts" class="rounded-lg bg-blue-600 px-3 py-2 text-sm font-semibold text-white hover:bg-blue-500">Resolve</button>
                </div>
            </td>
        </tr>
    `).join("");

    window.applyPermissionChecks?.();
}

function renderOptimizations(optimizations) {
    const container = document.getElementById("optimizations-container");
    if (!container) {
        return;
    }

    if (!Array.isArray(optimizations) || !optimizations.length) {
        container.innerHTML = `<div class="empty-state">Aucune optimisation en attente</div>`;
        return;
    }

    container.innerHTML = optimizations.map((optimization) => `
        <article class="rounded-2xl border border-slate-800 bg-slate-950/60 p-5">
            <div class="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div>
                    <div class="mb-2">${renderPriorityPill(optimization.priority)}</div>
                    <p class="text-xs uppercase tracking-[0.2em] text-slate-500">Problem</p>
                    <h3 class="mt-2 text-lg font-semibold">${escapeHtml(optimization.title || "High latency")}</h3>
                    <p class="mt-4 text-xs uppercase tracking-[0.2em] text-slate-500">Suggested Optimization</p>
                    <p class="mt-2 text-sm text-slate-300">${escapeHtml(optimization.description || "Increase bandwidth allocation")}</p>
                </div>
                <button onclick="applyOptimization('${escapeAttribute(optimization.id || "")}')" data-permission="apply_optimizations" class="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500">Apply Optimization</button>
            </div>
        </article>
    `).join("");

    window.applyPermissionChecks?.();
}

function renderHistory() {
    renderMetricHistoryTable();
    renderAnomalyHistoryTable();
    renderAlertHistoryTable();
}

function renderMetricHistoryTable() {
    const tbody = document.getElementById("history-metrics-table");
    if (!tbody) {
        return;
    }

    const rows = [...state.history].slice(-12).reverse();
    if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="empty-state">Aucune metrique historisee</td></tr>`;
        return;
    }

    tbody.innerHTML = rows.map((row) => `
        <tr>
            <td>${formatTime(row.timestamp)}</td>
            <td>${formatMetric(row.latency, "ms")}</td>
            <td>${formatMetric(row.bandwidth, "Mbps")}</td>
            <td>${formatMetric(row.packetLoss, "%")}</td>
            <td>${formatMetric(row.cpu, "%")}</td>
            <td>${formatMetric(row.ram, "%")}</td>
        </tr>
    `).join("");
}

function renderAnomalyHistoryTable() {
    const tbody = document.getElementById("history-anomalies-table");
    if (!tbody) {
        return;
    }

    const rows = [...state.anomalies].slice(0, 12);
    if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="empty-state">Aucune anomalie historisee</td></tr>`;
        return;
    }

    tbody.innerHTML = rows.map((row) => `
        <tr>
            <td>${formatTime(row.createdAt || row.detectedAt)}</td>
            <td>${escapeHtml(row.type || row.metric_type || "Anomaly")}</td>
            <td>${formatMetric(row.actualValue ?? row.actual_value, inferUnit(row.type || row.metric_type))}</td>
            <td>${renderSeverityPill(row.severity)}</td>
        </tr>
    `).join("");
}

function renderAlertHistoryTable() {
    const tbody = document.getElementById("history-alerts-table");
    if (!tbody) {
        return;
    }

    const rows = [...state.alerts].slice(0, 12);
    if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="empty-state">Aucune alerte historisee</td></tr>`;
        return;
    }

    tbody.innerHTML = rows.map((row) => `
        <tr>
            <td>${formatTime(row.created_at || row.createdAt)}</td>
            <td>${escapeHtml(row.title || "Alert")}</td>
            <td>${escapeHtml(row.status || "open")}</td>
            <td>${escapeHtml(row.source || "system")}</td>
        </tr>
    `).join("");
}

function updateCharts() {
    const historyLabels = state.history.map((row) => formatTime(row.timestamp));

    updateChart("performance", historyLabels, [
        state.history.map((row) => row.latency ?? 0),
        state.history.map((row) => row.jitter ?? 0),
        state.history.map((row) => row.packetLoss ?? 0),
        state.history.map((row) => row.bandwidth ?? 0),
    ]);

    updateChart("resource", historyLabels, [
        state.history.map((row) => row.cpu ?? 0),
        state.history.map((row) => row.ram ?? 0),
        state.history.map((row) => row.disk ?? 0),
        state.history.map((row) => row.networkIo ?? 0),
    ]);

    const labels = state.forecast?.chart?.labels?.map((value) => formatTime(value)) || [];
    const currentSeries = state.forecast?.chart?.current_latency || [];
    const predictedSeries = state.forecast?.chart?.predicted_latency || [];
    updateChart("forecast", labels, [currentSeries, predictedSeries]);
    updateChart("predictions", labels, [currentSeries, predictedSeries]);
    updateChart("metricsLatencyRealtime", historyLabels, [state.history.map((row) => row.latency ?? 0)]);
    updateChart("metricsBandwidthRealtime", historyLabels, [state.history.map((row) => row.bandwidth ?? 0)]);
    updateChart("metricsCpuRealtime", historyLabels, [state.history.map((row) => row.cpu ?? 0)]);
    updateChart("metricsRamRealtime", historyLabels, [state.history.map((row) => row.ram ?? 0)]);
    updateChart("metricsForecastComparison", labels, [currentSeries, predictedSeries]);
}

function updateChart(key, labels, series) {
    const chart = state.charts[key];
    if (!chart) {
        return;
    }

    chart.data.labels = labels;
    chart.data.datasets.forEach((dataset, index) => {
        dataset.data = series[index] || [];
    });
    chart.update();
}

function computeMetricsQosScore(metrics, forecast, alerts, anomalies) {
    const forecastScore = Number(forecast?.network_health_score);
    if (!Number.isNaN(forecastScore) && forecastScore > 0) {
        const alertPenalty = Math.min(10, (alerts?.length || 0) * 2);
        const anomalyPenalty = Math.min(8, (anomalies?.length || 0) * 2);
        return Math.max(0, Math.min(100, forecastScore - alertPenalty - anomalyPenalty));
    }

    const latency = Number(metrics?.latency || 0);
    const packetLoss = Number(metrics?.packetLoss || 0);
    const bandwidth = Number(metrics?.bandwidth || 0);
    const cpu = Number(metrics?.cpu || 0);
    const ram = Number(metrics?.ram || 0);
    let score = 100;
    score -= Math.max(0, latency - 20) * 0.45;
    score -= packetLoss * 12;
    score -= Math.max(0, 100 - bandwidth) * 0.18;
    score -= Math.max(0, cpu - 70) * 0.35;
    score -= Math.max(0, ram - 75) * 0.28;
    score -= (alerts?.length || 0) * 2;
    score -= (anomalies?.length || 0) * 2;
    return Math.max(0, Math.min(100, roundValue(score)));
}

function getMetricTrend(key) {
    const values = state.history
        .map((row) => Number(row?.[key]))
        .filter((value) => !Number.isNaN(value));

    if (values.length < 2) {
        return { direction: "stable", label: "Stable", detail: "variation faible" };
    }

    const latest = values[values.length - 1];
    const previous = values[values.length - 2];
    const delta = latest - previous;
    const threshold = Math.max(0.5, Math.abs(previous) * 0.05);

    if (delta > threshold) {
        return { direction: "up", label: "Hausse", detail: formatTrendDelta(delta) };
    }
    if (delta < -threshold) {
        return { direction: "down", label: "Baisse", detail: formatTrendDelta(delta) };
    }
    return { direction: "stable", label: "Stable", detail: "variation faible" };
}

function formatTrendDelta(delta) {
    const absolute = Math.abs(delta);
    return `${delta > 0 ? "+" : "-"}${Number.isInteger(absolute) ? absolute : absolute.toFixed(2)}`;
}

function classifyMetricState(metricKey, value) {
    const numeric = Number(value || 0);
    if (metricKey === "latency") {
        if (numeric >= 120) return { level: "critical", label: "Critical" };
        if (numeric >= 70) return { level: "warning", label: "Warning" };
        return { level: "normal", label: "Normal" };
    }
    if (metricKey === "jitter") {
        if (numeric >= 20) return { level: "critical", label: "Critical" };
        if (numeric >= 8) return { level: "warning", label: "Warning" };
        return { level: "normal", label: "Normal" };
    }
    if (metricKey === "packetLoss") {
        if (numeric >= 3) return { level: "critical", label: "Critical" };
        if (numeric >= 1) return { level: "warning", label: "Warning" };
        return { level: "normal", label: "Normal" };
    }
    if (metricKey === "bandwidth") {
        if (numeric <= 45) return { level: "critical", label: "Critical" };
        if (numeric <= 85) return { level: "warning", label: "Warning" };
        return { level: "normal", label: "Normal" };
    }
    if (metricKey === "cpu" || metricKey === "ram") {
        if (numeric >= 90) return { level: "critical", label: "Critical" };
        if (numeric >= 75) return { level: "warning", label: "Warning" };
        return { level: "normal", label: "Normal" };
    }
    return { level: "normal", label: "Normal" };
}

function updateMetricStatusRow(prefix, value, trend, stateInfo) {
    const trendEl = document.getElementById(`metrics-${prefix}-trend`);
    const stateEl = document.getElementById(`metrics-${prefix}-state`);
    if (trendEl) {
        const trendTone = trend.direction === "up" ? "bg-sky-500/15 text-sky-300" : (trend.direction === "down" ? "bg-emerald-500/15 text-emerald-300" : "bg-white/5 text-slate-300");
        trendEl.className = `pill ${trendTone}`;
        trendEl.textContent = `${trend.label} · ${trend.detail}`;
    }
    if (stateEl) {
        const tone = stateInfo.level === "critical"
            ? "bg-red-500/15 text-red-300"
            : (stateInfo.level === "warning" ? "bg-amber-500/15 text-amber-300" : "bg-emerald-500/15 text-emerald-300");
        stateEl.className = `pill ${tone}`;
        stateEl.textContent = stateInfo.label;
    }
}

function renderMetricsSmartAnalysis() {
    const analysisEl = document.getElementById("metrics-smart-analysis");
    const globalTrendEl = document.getElementById("metrics-global-trend");
    const globalTrendDetailEl = document.getElementById("metrics-global-trend-detail");
    const anomalyBadgeEl = document.getElementById("metrics-anomaly-badge");
    if (!analysisEl) {
        return;
    }

    const metrics = state.currentMetrics || normalizeMetric({});
    const qosScore = computeMetricsQosScore(metrics, state.forecast, state.alerts, state.anomalies);
    const latencyTrend = getMetricTrend("latency");
    const cpuTrend = getMetricTrend("cpu");
    const bandwidthTrend = getMetricTrend("bandwidth");
    const predictedLatency = Number(state.forecast?.forecast?.latency_ms || metrics.latency || 0);
    const selectedAgent = state.agents.find((agent) => agent.agent_id === getMetricsContext().agentId);
    const scopeLabel = selectedAgent ? `${selectedAgent.name || selectedAgent.agent_id} (${selectedAgent.location || "N/A"})` : "l'ensemble du reseau";
    const globalState = qosScore >= 85 ? { label: "Normal", tone: "bg-emerald-500/15 text-emerald-300" }
        : (qosScore >= 65 ? { label: "Warning", tone: "bg-amber-500/15 text-amber-300" }
            : { label: "Critical", tone: "bg-red-500/15 text-red-300" });

    analysisEl.textContent = buildMetricsNarrative(scopeLabel, metrics, predictedLatency, qosScore, latencyTrend, cpuTrend, bandwidthTrend, state.alerts, state.anomalies);

    if (globalTrendEl) {
        globalTrendEl.textContent = latencyTrend.direction === "up" ? "Hausse de latence" : (latencyTrend.direction === "down" ? "Baisse de latence" : "Latence stable");
    }
    if (globalTrendDetailEl) {
        globalTrendDetailEl.textContent = `CPU ${cpuTrend.label.toLowerCase()} | Bande ${bandwidthTrend.label.toLowerCase()} | ${state.history.length} points charges`;
    }
    if (anomalyBadgeEl) {
        anomalyBadgeEl.className = `pill ${globalState.tone}`;
        anomalyBadgeEl.textContent = globalState.label;
    }
}

function buildMetricsNarrative(scopeLabel, metrics, predictedLatency, qosScore, latencyTrend, cpuTrend, bandwidthTrend, alerts, anomalies) {
    const alertCount = alerts?.length || 0;
    const anomalyCount = anomalies?.length || 0;
    const delta = predictedLatency - Number(metrics.latency || 0);
    const forecastSentence = Math.abs(delta) < 2
        ? `La prediction LSTM reste proche du niveau actuel (${formatMetric(predictedLatency, "ms")}).`
        : (delta > 0
            ? `Le modele LSTM anticipe une degradation vers ${formatMetric(predictedLatency, "ms")} (${formatTrendDelta(delta)} ms).`
            : `Le modele LSTM anticipe une amelioration vers ${formatMetric(predictedLatency, "ms")} (${formatTrendDelta(delta)} ms).`);
    return `Sur ${scopeLabel}, le score global QoS est de ${Math.round(qosScore)}/100. La latence est ${latencyTrend.label.toLowerCase()}, le CPU est ${cpuTrend.label.toLowerCase()} et la bande passante est ${bandwidthTrend.label.toLowerCase()}. ${forecastSentence} ${alertCount} alerte(s) metrique(s) et ${anomalyCount} anomalie(s) influencent actuellement la sante du service.`;
}

function renderMetricsAlertsPanel() {
    const container = document.getElementById("metrics-alerts-panel");
    if (!container) {
        return;
    }

    const alerts = (state.forecast?.recent_alerts || state.alerts || []).slice(0, 5);
    if (!alerts.length) {
        container.innerHTML = `<div class="empty-state">Aucune alerte liee aux metriques</div>`;
        return;
    }

    container.innerHTML = alerts.map((alert) => `
        <article class="rounded-2xl border border-white/5 bg-slate-950/50 p-4">
            <div class="mb-2">${renderSeverityPill(alert.severity)}</div>
            <p class="font-semibold">${escapeHtml(alert.title || "Alerte metrique")}</p>
            <p class="mt-2 text-xs text-slate-400">${formatDateTime(alert.created_at || alert.createdAt)}</p>
        </article>
    `).join("");
}

function renderMetricsHealthBreakdown() {
    const container = document.getElementById("metrics-health-breakdown");
    if (!container) {
        return;
    }

    const metrics = state.currentMetrics || normalizeMetric({});
    const rows = [
        { label: "Latence observee", value: formatMetric(metrics.latency, "ms"), state: classifyMetricState("latency", metrics.latency) },
        { label: "Packet loss", value: formatMetric(metrics.packetLoss, "%"), state: classifyMetricState("packetLoss", metrics.packetLoss) },
        { label: "Bande passante", value: formatMetric(metrics.bandwidth, "Mbps"), state: classifyMetricState("bandwidth", metrics.bandwidth) },
        { label: "CPU/RAM", value: `${formatMetric(metrics.cpu, "%")} / ${formatMetric(metrics.ram, "%")}`, state: classifyMetricState("cpu", Math.max(Number(metrics.cpu || 0), Number(metrics.ram || 0))) },
    ];

    container.innerHTML = rows.map((row) => `
        <div class="flex items-center justify-between rounded-2xl border border-white/5 bg-slate-950/50 px-4 py-3">
            <div>
                <p class="font-semibold text-slate-100">${escapeHtml(row.label)}</p>
                <p class="mt-1 text-xs text-slate-400">${escapeHtml(row.state.label)}</p>
            </div>
            <span class="text-sm font-mono text-slate-200">${escapeHtml(row.value)}</span>
        </div>
    `).join("");
}

function renderMetricsHistoryTable() {
    const tbody = document.getElementById("metrics-history-table");
    if (!tbody) {
        return;
    }

    const rows = [...state.history].slice(-12).reverse();
    if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-state">Aucune metrique historisee</td></tr>`;
        return;
    }

    const predictedSeries = state.forecast?.chart?.predicted_latency || [];
    const currentSeries = state.forecast?.chart?.current_latency || [];
    tbody.innerHTML = rows.map((row, index) => {
        const mirrorIndex = Math.max(0, predictedSeries.length - 1 - index);
        const predicted = predictedSeries[mirrorIndex] ?? currentSeries[mirrorIndex] ?? row.latency;
        const trend = getRowTrend(rows, index);
        return `
            <tr>
                <td>${formatDateTime(row.timestamp)}</td>
                <td>${formatMetric(row.latency, "ms")}</td>
                <td>${formatMetric(predicted, "ms")}</td>
                <td>${formatMetric(row.bandwidth, "Mbps")}</td>
                <td>${formatMetric(row.cpu, "%")}</td>
                <td>${formatMetric(row.ram, "%")}</td>
                <td>${trend}</td>
            </tr>
        `;
    }).join("");
}

function getRowTrend(rows, index) {
    const current = rows[index];
    const previous = rows[index + 1];
    if (!previous) {
        return `<span class="pill bg-white/5 text-slate-300">Stable</span>`;
    }
    const delta = Number(current.latency || 0) - Number(previous.latency || 0);
    if (delta > 1) {
        return `<span class="pill bg-red-500/15 text-red-300">Hausse ${formatTrendDelta(delta)}</span>`;
    }
    if (delta < -1) {
        return `<span class="pill bg-emerald-500/15 text-emerald-300">Baisse ${formatTrendDelta(delta)}</span>`;
    }
    return `<span class="pill bg-white/5 text-slate-300">Stable</span>`;
}

function formatForecastGap(currentLatency, futureLatency) {
    const current = Number(currentLatency || 0);
    const future = Number(futureLatency || 0);
    if (!future && !current) return "--";
    const delta = future - current;
    if (Math.abs(delta) < 1) return "ecart stable";
    return delta > 0 ? `derive +${delta.toFixed(1)} ms` : `gain ${delta.toFixed(1)} ms`;
}

function summarizeMetricAlerts(alerts) {
    if (!alerts?.length) {
        return "Aucune alerte active";
    }
    const critical = alerts.filter((alert) => severityBucket(alert.severity) === "critical").length;
    if (critical) {
        return `${critical} critique(s) ouverte(s)`;
    }
    return `${alerts.length} alerte(s) en surveillance`;
}

function resolveMetricsScopeLabel() {
    const selectedAgent = state.agents.find((agent) => agent.agent_id === getMetricsContext().agentId);
    if (!selectedAgent) {
        return "Vue globale du reseau";
    }
    return `${selectedAgent.name || selectedAgent.agent_id} · ${selectedAgent.location || "N/A"}`;
}

function formatHistoryWindowLabel(hours) {
    if (Number(hours) >= 168) {
        return "7 jours";
    }
    return "24h";
}

function renderMetricsFilters(agents) {
    const agentSelect = document.getElementById("metrics-agent-filter");
    const windowSelect = document.getElementById("metrics-window-filter");
    if (!agentSelect) {
        return;
    }

    const currentValue = state.metricsAgentId || agentSelect.value || "";
    const options = [`<option value="">Tous les agents</option>`];
    (agents || []).forEach((agent) => {
        options.push(
            `<option value="${escapeAttribute(agent.agent_id)}">${escapeHtml(agent.name || agent.agent_id)} | ${escapeHtml(agent.location || "N/A")}</option>`
        );
    });

    agentSelect.innerHTML = options.join("");
    agentSelect.value = currentValue;

    if (windowSelect) {
        windowSelect.value = String(state.metricsHistoryHours || 24);
    }
}

function updateMetricStatusRow(prefix, value, trend, stateInfo) {
    const trendEl = document.getElementById(`metrics-${prefix}-trend`);
    const stateEl = document.getElementById(`metrics-${prefix}-state`);
    if (trendEl) {
        const trendTone = trend.direction === "up" ? "bg-sky-500/15 text-sky-300" : (trend.direction === "down" ? "bg-emerald-500/15 text-emerald-300" : "bg-white/5 text-slate-300");
        trendEl.className = `pill ${trendTone}`;
        trendEl.textContent = `${trend.label} | ${trend.detail}`;
    }
    if (stateEl) {
        const tone = stateInfo.level === "critical"
            ? "bg-red-500/15 text-red-300"
            : (stateInfo.level === "warning" ? "bg-amber-500/15 text-amber-300" : "bg-emerald-500/15 text-emerald-300");
        stateEl.className = `pill ${tone}`;
        stateEl.textContent = stateInfo.label;
    }
}

function resolveMetricsScopeLabel() {
    const selectedAgent = state.agents.find((agent) => agent.agent_id === getMetricsContext().agentId);
    if (!selectedAgent) {
        return "Vue globale du reseau";
    }
    return `${selectedAgent.name || selectedAgent.agent_id} | ${selectedAgent.location || "N/A"}`;
}

function evaluateNetworkStatus(metrics, anomalies, alerts) {
    const latency = Number(metrics?.latency || 0);
    const packetLoss = Number(metrics?.packetLoss || 0);
    const anomalyCount = Array.isArray(anomalies) ? anomalies.length : 0;
    const criticalAlerts = (alerts || []).filter((alert) => severityBucket(alert.severity) === "critical").length;

    if (latency >= 150 || packetLoss >= 3 || anomalyCount >= 3 || criticalAlerts > 0) {
        return { label: "Critique", level: "critical", detail: "latence, perte ou anomalies hors seuil" };
    }
    if (latency >= 80 || packetLoss >= 1 || anomalyCount >= 1) {
        return { label: "Degrade", level: "warning", detail: "surveillance renforcee recommandee" };
    }
    return { label: "Normal", level: "normal", detail: "reseau stable sur les derniers echantillons" };
}

function normalizeMetric(raw) {
    return {
        latency: pickNumber(raw?.latency, 0),
        jitter: pickNumber(raw?.jitter, 0),
        packetLoss: pickNumber(raw?.packet_loss, raw?.packetLoss, 0),
        bandwidth: pickNumber(raw?.bandwidth, raw?.throughput, 0),
        cpu: pickNumber(raw?.cpu_usage, raw?.cpu, 0),
        ram: pickNumber(raw?.ram_usage, raw?.ram, 0),
        disk: pickNumber(raw?.disk_usage, raw?.disk, pickNumber(raw?.ram_usage, raw?.ram, 0)),
        networkIo: pickNumber(raw?.network_io, raw?.networkIo, raw?.throughput, 0),
        activeConnections: pickNumber(raw?.active_connections, 0),
        timestamp: raw?.timestamp || new Date().toISOString(),
    };
}

function normalizeHistoryRow(row) {
    return {
        timestamp: row.timestamp || new Date().toISOString(),
        latency: pickNumber(row.latency_avg, row.latency, 0),
        jitter: pickNumber(row.jitter_avg, row.jitter, 0),
        packetLoss: pickNumber(row.packet_loss_avg, row.packet_loss, 0),
        bandwidth: pickNumber(row.bandwidth_avg, row.throughput_avg, row.bandwidth, 0),
        cpu: pickNumber(row.cpu_usage_avg, row.cpu, 0),
        ram: pickNumber(row.ram_usage_avg, row.ram, 0),
        disk: pickNumber(row.disk_usage_avg, row.disk, row.ram_usage_avg, 0),
        networkIo: pickNumber(row.network_io_avg, row.network_io, row.throughput_avg, 0),
    };
}

function buildFallbackForecast(metrics) {
    const current = metrics || normalizeMetric({});
    const currentLatency = Number(current.latency || 0);
    const predicted = roundValue(currentLatency * 1.12 + 4);
    const now = new Date();
    const labels = [];
    const currentLatencySeries = [];

    for (let index = 0; index < 12; index += 1) {
        const point = new Date(now.getTime() - (11 - index) * 5 * 60 * 1000);
        labels.push(point.toISOString());
        currentLatencySeries.push(roundValue(Math.max(5, currentLatency - 4 + index * 0.45)));
    }

    return {
        current: { latency: currentLatency },
        forecast: { latency_ms: predicted, packet_loss_pct: current.packetLoss, throughput_mbps: current.bandwidth, jitter_ms: current.jitter },
        confidence: 0.58,
        health_status: predicted >= 80 ? "degraded" : "good",
        issues: [],
        chart: {
            labels: [...labels, new Date(now.getTime() + 5 * 60 * 1000).toISOString()],
            current_latency: [...currentLatencySeries, null],
            predicted_latency: [...Array(Math.max(currentLatencySeries.length - 1, 0)).fill(null), currentLatency, predicted],
        },
    };
}

function buildFallbackSystemStatus() {
    return {
        api: "online",
        ai_model: "running",
        agents_active: 18,
        database: "sqlite",
    };
}

function handleRealtimeAnomalies() {
    const nextIds = new Set();
    let latestNewAnomaly = null;

    if (!Array.isArray(state.anomalies)) return;

    state.anomalies.forEach((anomaly) => {
        const id = String(anomaly.id || anomaly.createdAt || anomaly.detectedAt || "");
        if (!id) {
            return;
        }
        nextIds.add(id);
        if (state.bootstrapComplete && !state.seenAnomalyIds.has(id)) {
            latestNewAnomaly = anomaly;
        }
    });

    state.seenAnomalyIds = nextIds;

    if (latestNewAnomaly) {
        const metricLabel = latestNewAnomaly.type || latestNewAnomaly.metric_type || "Anomaly";
        showNotification("Anomalie detectee", `${metricLabel} - ${formatMetric(latestNewAnomaly.actualValue ?? latestNewAnomaly.actual_value, inferUnit(metricLabel))}`, "warning");
    }
}

function handleRealTimeMetrics(data) {
    if (!data) return;

    // Convert to array if single object
    const samples = Array.isArray(data) ? data : [data];
    if (!samples.length) return;

    const context = getMetricsContext();
    const relevantSamples = isMetricsPage()
        ? (context.agentId
            ? samples.filter((sample) => sample.agent_id === context.agentId)
            : samples.slice(0, 1))
        : samples;

    if (!relevantSamples.length) {
        return;
    }

    const latest = relevantSamples[0];
    state.currentMetrics = normalizeMetric(latest);

    relevantSamples.slice().reverse().forEach((sample) => {
        const row = normalizeHistoryRow(sample);
        state.history.push(row);
    });

    // Limit history size to 100 samples
    if (state.history.length > 100) {
        state.history = state.history.slice(-100);
    }

    // Update local date/time for last refresh
    state.lastUpdate = new Date();

    // Refresh display components
    updateMetricCards();
    updateCharts();
    renderHistory();
    renderMetricsPage();
    handleRealtimeAnomalies();
}

function startAutoRefresh() {
    if (state.refreshTimer) {
        clearInterval(state.refreshTimer);
    }
    state.refreshTimer = setInterval(() => {
        if (!state.socket || state.socket.readyState !== WebSocket.OPEN) {
            syncDashboardData(false);
        }
    }, REFRESH_MS);
}

function startMetricsSocket() {
    if (state.socket) {
        state.socket.close();
    }

    try {
        const socketUrl = SOCKET_CANDIDATES[state.socketUrlIndex] || SOCKET_URL;
        state.socket = new WebSocket(socketUrl);

        state.socket.onopen = () => {
            console.log("WebSocket connected. High performance streaming enabled.");
            setConnectionState("ok");
            clearTimeout(state.socketReconnectTimer);
        };

        state.socket.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                if (data.type === "metrics_update") {
                    handleRealTimeMetrics(data.data);
                }
            } catch (e) {
                console.error("Error parsing WebSocket message:", e);
            }
        };

        state.socket.onclose = () => {
            setConnectionState("error");
            state.socketUrlIndex = (state.socketUrlIndex + 1) % SOCKET_CANDIDATES.length;
            state.socketReconnectTimer = setTimeout(() => {
                startMetricsSocket();
            }, 10000);
        };

        state.socket.onerror = (error) => {
            console.error("WebSocket error:", error);
            setConnectionState("error");
            state.socketUrlIndex = (state.socketUrlIndex + 1) % SOCKET_CANDIDATES.length;
        };

    } catch (e) {
        console.error("Failed to create WebSocket:", e);
        setTimeout(startMetricsSocket, 30000);
    }
}

function scheduleSocketReconnect() {
    clearTimeout(state.socketReconnectTimer);
    state.socketReconnectTimer = setTimeout(() => startMetricsSocket(), 10000);
}

function switchTab(tabName) {
    state.currentTab = tabName;
    document.querySelectorAll(".tab-content").forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${tabName}`));
    document.querySelectorAll(".tab-btn").forEach((button) => button.classList.toggle("tab-active", button.dataset.tab === tabName));
}

function updateClocks() {
    const now = new Date();
    setText("currentTime", now.toLocaleString("fr-FR"));
    setText("last-update", state.lastUpdate ? state.lastUpdate.toLocaleTimeString("fr-FR") : "--:--:--");
}

function setConnectionState(status) {
    const dot = document.getElementById("connection-status");
    const text = document.getElementById("status-text");
    const metricsSocketBadge = document.getElementById("metrics-websocket-status");
    if (!dot || !text) {
        return;
    }

    if (status === "ok") {
        dot.className = "status-dot bg-green-500";
        text.textContent = "Connecte";
        if (metricsSocketBadge) {
            metricsSocketBadge.className = "pill bg-emerald-500/15 text-emerald-300";
            metricsSocketBadge.textContent = "WebSocket live";
        }
        return;
    }
    if (status === "loading") {
        dot.className = "status-dot bg-amber-400";
        text.textContent = "Rafraichissement";
        if (metricsSocketBadge) {
            metricsSocketBadge.className = "pill bg-amber-500/15 text-amber-300";
            metricsSocketBadge.textContent = "WebSocket sync";
        }
        return;
    }
    dot.className = "status-dot bg-red-500";
    text.textContent = "Deconnecte";
    if (metricsSocketBadge) {
        metricsSocketBadge.className = "pill bg-red-500/15 text-red-300";
        metricsSocketBadge.textContent = "WebSocket offline";
    }
}

function filterAlerts(level) {
    state.alertFilter = level;
    renderAlerts(state.alerts);
}

async function acknowledgeAlert(alertId) {
    await mutateAndRefresh(`/alerts/${alertId}/acknowledge`, "PATCH", "Alertes", "Alerte acknowledgee");
}

async function resolveAlert(alertId) {
    await mutateAndRefresh(`/alerts/${alertId}/resolve`, "PATCH", "Alertes", "Alerte resolue");
}

async function applyOptimization(optimizationId) {
    await mutateAndRefresh(`/optimizations/${optimizationId}/apply`, "PATCH", "Optimisations", "Optimisation appliquee");
}

async function mutateAndRefresh(path, method, title, successMessage) {
    try {
        await fetchJson(path, { method });
        showNotification(title, successMessage, "success");
        await syncDashboardData(true);
    } catch (error) {
        console.error(error);
        showNotification(title, "Operation impossible", "error");
    }
}

function toggleNotifications() {
    switchTab("alerts");
}

function exportData(dataset, format) {
    const rows = getExportRows(dataset);
    if (!rows.length) {
        showNotification("Export", "Aucune donnee a exporter", "warning");
        return;
    }

    if (format === "csv") {
        downloadCsv(`${dataset}-${Date.now()}.csv`, rows);
        return;
    }

    printDataset(dataset, rows);
}

function getExportRows(dataset) {
    if (dataset === "metrics") {
        return state.history.map((row) => ({
            time: formatDateTime(row.timestamp),
            latency_ms: row.latency,
            bandwidth_mbps: row.bandwidth,
            packet_loss_pct: row.packetLoss,
            cpu_pct: row.cpu,
            ram_pct: row.ram,
        }));
    }
    if (dataset === "anomalies") {
        return state.anomalies.map((row) => ({
            time: formatDateTime(row.createdAt || row.detectedAt),
            metric: row.type || row.metric_type || "Anomaly",
            value: row.actualValue ?? row.actual_value ?? "",
            severity: row.severity || "warning",
        }));
    }
    return state.alerts.map((row) => ({
        time: formatDateTime(row.created_at || row.createdAt),
        alert: row.title || "Alert",
        status: row.status || "open",
        severity: row.severity || "warning",
        source: row.source || "system",
    }));
}

function downloadCsv(filename, rows) {
    const headers = Object.keys(rows[0]);
    const csv = [
        headers.join(","),
        ...rows.map((row) => headers.map((header) => csvEscape(row[header])).join(",")),
    ].join("\n");

    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
}

function printDataset(dataset, rows) {
    const printable = window.open("", "_blank", "width=900,height=700");
    if (!printable) {
        showNotification("Export", "Fenetre popup bloquee", "warning");
        return;
    }

    const headers = Object.keys(rows[0]);
    printable.document.write(`
        <html>
            <head>
                <title>${escapeHtml(dataset)} export</title>
                <style>
                    body { font-family: Arial, sans-serif; padding: 24px; }
                    h1 { margin-bottom: 16px; }
                    table { width: 100%; border-collapse: collapse; }
                    th, td { border: 1px solid #cbd5e1; padding: 8px; text-align: left; }
                    th { background: #e2e8f0; }
                </style>
            </head>
            <body>
                <h1>${escapeHtml(dataset)} export</h1>
                <table>
                    <thead><tr>${headers.map((header) => `<th>${escapeHtml(header)}</th>`).join("")}</tr></thead>
                    <tbody>${rows.map((row) => `<tr>${headers.map((header) => `<td>${escapeHtml(row[header])}</td>`).join("")}</tr>`).join("")}</tbody>
                </table>
            </body>
        </html>
    `);
    printable.document.close();
    printable.focus();
    printable.print();
}

function showNotification(title, message, type = "info") {
    const container = document.getElementById("notificationContainer");
    const icon = document.getElementById("notificationIcon");
    const titleElement = document.getElementById("notificationTitle");
    const messageElement = document.getElementById("notificationMessage");
    if (!container || !icon || !titleElement || !messageElement) {
        return;
    }

    const iconMap = {
        success: "fa-check-circle text-green-400",
        error: "fa-circle-xmark text-red-400",
        warning: "fa-triangle-exclamation text-amber-400",
        info: "fa-circle-info text-blue-400",
    };

    icon.className = `fas ${iconMap[type] || iconMap.info} mt-1`;
    titleElement.textContent = title;
    messageElement.textContent = message;
    container.classList.remove("hidden");

    clearTimeout(showNotification.timeoutId);
    showNotification.timeoutId = setTimeout(() => hideNotification(), 4000);
}

function hideNotification() {
    document.getElementById("notificationContainer")?.classList.add("hidden");
}

function updateAlertCounters(alerts) {
    const counts = { critical: 0, warning: 0, info: 0 };
    alerts.forEach((alert) => {
        counts[severityBucket(alert.severity)] += 1;
    });
    setText("critical-count", String(counts.critical));
    setText("warning-count", String(counts.warning));
    setText("info-count", String(counts.info));
    setText("notificationBadge", String(alerts.length));
}

function severityBucket(severity) {
    const normalized = String(severity || "").toLowerCase();
    if (normalized === "critical" || normalized === "high") {
        return "critical";
    }
    if (normalized === "warning" || normalized === "medium") {
        return "warning";
    }
    return "info";
}

function renderStatusPill(status) {
    const normalized = String(status || "unknown").toLowerCase();
    if (normalized === "online") {
        return `<span class="pill bg-green-500/20 text-green-300">Actif</span>`;
    }
    if (normalized === "warning") {
        return `<span class="pill bg-amber-500/20 text-amber-300">Degrade</span>`;
    }
    if (normalized === "offline") {
        return `<span class="pill bg-red-500/20 text-red-300">Offline</span>`;
    }
    return `<span class="pill bg-slate-500/20 text-slate-300">${escapeHtml(normalized)}</span>`;
}

function renderSeverityPill(severity) {
    const bucket = severityBucket(severity);
    const label = String(severity || "info");
    if (bucket === "critical") {
        return `<span class="pill bg-red-500/20 text-red-300">${escapeHtml(label)}</span>`;
    }
    if (bucket === "warning") {
        return `<span class="pill bg-amber-500/20 text-amber-300">${escapeHtml(label)}</span>`;
    }
    return `<span class="pill bg-emerald-500/20 text-emerald-300">${escapeHtml(label)}</span>`;
}

function renderPriorityPill(priority) {
    const numeric = Number(priority || 0);
    if (numeric >= 5) {
        return `<span class="pill bg-red-500/20 text-red-300">critical</span>`;
    }
    if (numeric >= 4) {
        return `<span class="pill bg-amber-500/20 text-amber-300">high</span>`;
    }
    if (numeric >= 3) {
        return `<span class="pill bg-blue-500/20 text-blue-300">medium</span>`;
    }
    return `<span class="pill bg-green-500/20 text-green-300">low</span>`;
}

function setStatusText(id, value, level) {
    const element = document.getElementById(id);
    if (!element) {
        return;
    }
    element.textContent = value;
    element.classList.remove("status-normal", "status-warning", "status-critical");
    if (level === "critical") {
        element.classList.add("status-critical");
    } else if (level === "warning") {
        element.classList.add("status-warning");
    } else {
        element.classList.add("status-normal");
    }
}

function setText(id, value) {
    const element = document.getElementById(id);
    if (element) {
        element.textContent = value;
    }
}

function formatMetric(value, unit = "") {
    if (value === null || value === undefined || Number.isNaN(Number(value))) {
        return `--${unit ? ` ${unit}` : ""}`;
    }
    const numeric = Number(value);
    const formatted = Number.isInteger(numeric) ? String(numeric) : numeric.toFixed(2);
    return unit ? `${formatted} ${unit}` : formatted;
}

function formatConfidence(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) {
        return "--";
    }
    return `${Math.round(Number(value) * 100)}%`;
}

function formatDateTime(value) {
    if (!value) {
        return "N/A";
    }
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) {
        return String(value);
    }
    return parsed.toLocaleString("fr-FR");
}

function formatTime(value) {
    if (!value) {
        return "--:--";
    }
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) {
        return String(value);
    }
    return parsed.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

function inferUnit(metricName) {
    const normalized = String(metricName || "").toLowerCase();
    if (normalized.includes("latency") || normalized.includes("jitter")) {
        return "ms";
    }
    if (normalized.includes("loss")) {
        return "%";
    }
    if (normalized.includes("bandwidth") || normalized.includes("throughput")) {
        return "Mbps";
    }
    return "";
}

function csvEscape(value) {
    const text = String(value ?? "");
    return `"${text.replaceAll("\"", "\"\"")}"`;
}

function pickNumber(...values) {
    for (const value of values) {
        if (value !== null && value !== undefined && !Number.isNaN(Number(value))) {
            return Number(value);
        }
    }
    return 0;
}

function roundValue(value) {
    return Math.round(Number(value) * 100) / 100;
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll("\"", "&quot;")
        .replaceAll("'", "&#39;");
}

function escapeAttribute(value) {
    return escapeHtml(value).replaceAll("`", "&#96;");
}

window.triggerManualRefresh = (force = false) => syncDashboardData(force);
window.switchTab = switchTab;
window.filterAlerts = filterAlerts;
window.acknowledgeAlert = acknowledgeAlert;
window.resolveAlert = resolveAlert;
window.applyOptimization = applyOptimization;
window.toggleNotifications = toggleNotifications;
window.exportData = exportData;
window.hideNotification = hideNotification;
window.handleAgentAction = handleAgentAction;
window.showAgentDetails = showAgentDetails;
window.registerAgent = registerAgent;
