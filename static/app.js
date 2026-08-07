/**
 * GTN Watchtower — Finance Dashboard JavaScript
 * ================================================
 * Division-first view with guided decision tree & self-guided discovery.
 * Top Header Division & Focus Subcategory Selectors.
 * Line 1: Chart 1 — Net Sales % over Time
 * Line 2: Chart 2 — GTN % vs Revenue (Dimension Selector: HQ, Brand, SKU, Channel Partner)
 * Line 3: Chart 3 — Discount % vs Revenue % Trend
 * Line 4: GTN 4-Lens Risk Diagnostics
 * Line 5: Self-Guided Financial Anomaly Discovery Prompts
 * Line 6: Level 2 — Scrollable Dimension Breakdown Table with Excel-style Sort
 * Line 7: Level 3 — Scrollable Stockist Breakdown Table with Excel-style Sort
 * PM & TM Period Comparison Modal with Side-by-Side Visual Charts
 * Entity Inspector Modal
 */

// ── Color palette ─────────────────────────────────────────────────────────
const DIVISION_COLORS = [
  { line: '#6366f1', fill: 'rgba(99,102,241,0.08)' },
  { line: '#06b6d4', fill: 'rgba(6,182,212,0.08)' },
  { line: '#f59e0b', fill: 'rgba(245,158,11,0.08)' },
  { line: '#10b981', fill: 'rgba(16,185,129,0.08)' },
  { line: '#8b5cf6', fill: 'rgba(139,92,246,0.08)' },
];

const STATUS_COLORS = {
  Red: 'rgba(239, 68, 68, 0.85)',
  Amber: 'rgba(245, 158, 11, 0.85)',
  Grey: 'rgba(100, 116, 139, 0.7)',
};

const LENS_TITLES = {
  gross_vs_net_growth_gap: 'Gross vs. Net Growth Gap',
  discounted_vs_non_discounted_contribution: 'Discounted Channel Share Shift',
  discounted_vs_non_discounted_growth_gap: 'Disc. vs Non-Disc. Growth Gap',
  sales_returns_pct_change: 'Sales Returns % Change',
};

// ── State ─────────────────────────────────────────────────────────────────
const state = {
  divisions: [],   // division result objects from /api/divisions
  selectedDiv: null, // currently selected division object
  selectedHq: null, // currently selected HQ object
  selectedDim: 'hq', // 'hq', 'brand', 'sku', 'partner'
  status: null, // from /api/status
  timeGrain: 'month', // 'day', 'week', 'month', 'quarter', 'year'
  marginChart: null, // Chart 1 instance
  bubbleChart: null, // Chart 2 instance
  discVsRevChart: null, // Chart 3 instance
  compareChart1: null, // Modal Chart 1 instance
  compareChart2: null, // Modal Chart 2 instance
  compareChart3: null, // Modal Chart 3 instance
  availablePeriods: [],   // periods for current grain
  breakdownItems: [],   // current dimension items
  stockistItems: [],   // current stockist items
  compareData: [],   // comparison data
  sortState: { tableId: null, col: null, dir: 'desc' },
};

// ── Boot ──────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initThemeToggle();
  loadMonths();
  loadDashboard();
  setupEventListeners();
  initTableSorting();
});

function initThemeToggle() {
  const themeBtn = document.getElementById('themeToggleBtn');
  if (!themeBtn) return;

  const currentTheme = localStorage.getItem('gtn_theme') || 'dark';
  applyTheme(currentTheme);

  themeBtn.addEventListener('click', () => {
    const isDark = document.documentElement.getAttribute('data-theme') !== 'light';
    applyTheme(isDark ? 'light' : 'dark');
  });
}

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  document.body.classList.toggle('light-mode', theme === 'light');
  localStorage.setItem('gtn_theme', theme);

  const icon = document.getElementById('themeToggleIcon');
  const label = document.getElementById('themeToggleLabel');
  if (icon && label) {
    icon.textContent = theme === 'light' ? '☀️' : '🌙';
    label.textContent = theme === 'light' ? 'Light' : 'Dark';
  }

  if (state.selectedDiv) {
    renderAllCharts(state.selectedDiv.division);
    if (state.breakdownItems) {
      renderChart2HqBubble(state.breakdownItems);
    }
  }
}

function getGridColor() {
  return document.documentElement.getAttribute('data-theme') === 'light'
    ? 'rgba(0,0,0,0.06)'
    : 'rgba(255,255,255,0.04)';
}

function getTickColor() {
  return document.documentElement.getAttribute('data-theme') === 'light'
    ? '#475569'
    : '#64748b';
}

function setupEventListeners() {
  document.getElementById('refreshBtn').addEventListener('click', handleRefresh);
  document.getElementById('monthSelect').addEventListener('change', (e) => {
    handleMonthChange(e.target.value);
  });

  const grainSel = document.getElementById('timeGrainSelect');
  if (grainSel) {
    grainSel.addEventListener('change', async (e) => {
      state.timeGrain = e.target.value;
      const label = document.getElementById('chart1GrainLabel');
      if (label) label.textContent = capitalize(state.timeGrain);

      await loadMonths();
      if (state.selectedDiv) {
        reevaluateLevel1And2(state.availablePeriods?.[0], state.timeGrain);
        renderAllCharts(state.selectedDiv.division);
        await loadDimensionBreakdown(state.selectedDiv.division);
      }
    });
  }

  // Sidebar Drawer Toggle Handler
  const toggleSidebar = () => {
    const panel = document.getElementById('divisionPanel');
    const toggleBtn = document.getElementById('toggleSidebarBtn');
    if (!panel) return;
    const isCollapsed = panel.classList.toggle('collapsed');
    if (toggleBtn) {
      toggleBtn.innerHTML = isCollapsed
        ? '<span class="btn-icon">☰</span> Show Divisions'
        : '<span class="btn-icon">◀</span> Hide Divisions';
    }

    setTimeout(() => {
      if (state.marginChart) state.marginChart.resize();
      if (state.bubbleChart) state.bubbleChart.resize();
      if (state.discVsRevChart) state.discVsRevChart.resize();
    }, 100);
  };

  const toggleBtn = document.getElementById('toggleSidebarBtn');
  if (toggleBtn) toggleBtn.addEventListener('click', toggleSidebar);

  const closeBtn = document.getElementById('closeDivisionPanelBtn');
  if (closeBtn) closeBtn.addEventListener('click', toggleSidebar);

  // Reset Zoom Buttons
  document.getElementById('resetZoomChart1Btn')?.addEventListener('click', () => {
    if (state.marginChart) state.marginChart.resetZoom();
  });
  document.getElementById('resetZoomChart2Btn')?.addEventListener('click', () => {
    if (state.bubbleChart) state.bubbleChart.resetZoom();
  });
  document.getElementById('resetZoomChart3Btn')?.addEventListener('click', () => {
    if (state.discVsRevChart) state.discVsRevChart.resetZoom();
  });

  // Top Header Division Selector listener
  const headerDivSel = document.getElementById('headerDivSelect');
  if (headerDivSel) {
    headerDivSel.addEventListener('change', (e) => {
      const val = e.target.value;
      if (val === 'ALL' || val === 'All Divisions') {
        selectDivision(getAllDivisionsSyntheticObject());
      } else {
        const targetDiv = state.divisions.find(d => d.division === val);
        if (targetDiv) selectDivision(targetDiv);
      }
    });
  }

  // Dimension Selector (Chart 2 & Breakdown Table)
  const onDimChange = async (newDim) => {
    state.selectedDim = newDim;
    const d1 = document.getElementById('dimensionSelect');
    const d2 = document.getElementById('tableDimensionSelect');
    if (d1) d1.value = newDim;
    if (d2) d2.value = newDim;

    syncDimensionLabels();
    if (state.selectedDiv) {
      await loadDimensionBreakdown(state.selectedDiv.division);
    }
  };

  document.getElementById('dimensionSelect')?.addEventListener('change', (e) => onDimChange(e.target.value));
  document.getElementById('tableDimensionSelect')?.addEventListener('change', (e) => onDimChange(e.target.value));

  // Collapsible toggle buttons
  const lensCollapseBtn = document.getElementById('collapseLensBtn');
  if (lensCollapseBtn) {
    lensCollapseBtn.addEventListener('click', () => {
      toggleCollapse('lensCollapsibleBody', 'collapseLensBtn', 'Diagnostics');
    });
  }

  document.getElementById('collapseHqChartBtn').addEventListener('click', () => {
    toggleCollapse('hqChartCollapsibleBody', 'collapseHqChartBtn', 'Chart');
  });
  document.getElementById('collapseHqBtn').addEventListener('click', () => {
    toggleCollapse('hqCollapsibleBody', 'collapseHqBtn', 'Table');
  });
  document.getElementById('collapseStockistBtn').addEventListener('click', () => {
    toggleCollapse('stockistCollapsibleBody', 'collapseStockistBtn', 'Stockist Table');
  });

  document.getElementById('closeStockistBtn').addEventListener('click', () => {
    hide('stockistDrillDownCard');
    state.selectedHq = null;
  });

  // Period Comparison Modal handlers
  document.getElementById('openCompareBtn').addEventListener('click', openCompareModal);
  document.getElementById('closeCompareModalBtn').addEventListener('click', closeCompareModal);
  document.getElementById('compareCurrentSelect').addEventListener('change', updateCompareModalData);
  document.getElementById('compareBaselineSelect').addEventListener('change', updateCompareModalData);

  // Entity Inspector Modal handlers
  const inspectBtn = document.getElementById('inspectDivBtn');
  if (inspectBtn) inspectBtn.addEventListener('click', openEntityModal);
  const closeEntityBtn = document.getElementById('closeEntityModalBtn');
  if (closeEntityBtn) closeEntityBtn.addEventListener('click', closeEntityModal);

  // Self-Guided Discovery Prompt listeners (9 PM/TM Questions)
  document.getElementById('qMarginDiscBtn')?.addEventListener('click', runDiscoveryMarginDisc);
  document.getElementById('qHqLeakageBtn')?.addEventListener('click', runDiscoveryHqLeakage);
  document.getElementById('qReturnsBtn')?.addEventListener('click', runDiscoveryReturns);
  document.getElementById('qChannelDiscBtn')?.addEventListener('click', runDiscoveryChannelDisc);
  document.getElementById('qLens3GapBtn')?.addEventListener('click', runDiscoveryLens3Gap);
  document.getElementById('qSkuBrandBtn')?.addEventListener('click', runDiscoverySkuBrand);
  document.getElementById('qAnomaliesBtn')?.addEventListener('click', runDiscoveryAnomalies);
  document.getElementById('qRealizationGapBtn')?.addEventListener('click', runDiscoveryRealizationGap);
  document.getElementById('qRedHqsBtn')?.addEventListener('click', runDiscoveryRedHqs);

  // Compare Chart Lightbox Expand Listeners
  document.getElementById('compareCard1')?.addEventListener('click', () => openExpandedChartModal(1));
  document.getElementById('compareCard2')?.addEventListener('click', () => openExpandedChartModal(2));
  document.getElementById('compareCard3')?.addEventListener('click', () => openExpandedChartModal(3));
  document.getElementById('closeChartExpandModalBtn')?.addEventListener('click', closeExpandedChartModal);
  document.getElementById('resetZoomExpandedChartBtn')?.addEventListener('click', resetZoomExpandedChart);
  document.getElementById('minimizeDiscResBtn')?.addEventListener('click', () => hide('discoveryResultBox'));

  // Multi-select checkbox change listeners for Chart 1 & Chart 3
  document.querySelectorAll('#chart1DivMultiSelect input[type="checkbox"]').forEach(cb => {
    cb.addEventListener('change', () => {
      renderChart1NetSales();
    });
  });

  document.querySelectorAll('#chart3ChannelMultiSelect input[type="checkbox"]').forEach(cb => {
    cb.addEventListener('change', () => {
      renderChart3DiscountVsRevenue();
    });
  });

  // Intelligence Briefing Collapse
  document.getElementById('collapseIntelBtn')?.addEventListener('click', () => {
    toggleCollapse('intelCollapsibleBody', 'collapseIntelBtn', 'Briefing');
  });
}

function syncDimensionLabels() {
  const titles = { hq: 'Territory HQ Breakdown', brand: 'Brand Performance Breakdown', sku: 'SKU Item Breakdown', partner: 'Channel Partner Breakdown' };
  const colLabels = { hq: 'HQ Name', brand: 'Brand Name', sku: 'SKU Name', partner: 'Channel Type' };

  setText('breakdownTableTitle', titles[state.selectedDim] || 'Dimension Breakdown');
  setText('colNameLabel', colLabels[state.selectedDim] || 'Name');
}

// ── KPI & Header Updates (Revamped Financial PM/TM Metrics) ──────────────

function updateKpiCards() {
  const s = state.status;
  if (s) {
    setText('redCount', s.red_count ?? '—');
    setText('amberCount', s.amber_count ?? '—');
    setText('avgMargin', s.avg_net_margin_pct != null ? s.avg_net_margin_pct.toFixed(1) + '%' : '—');
  }

  if (!state.divisions || !state.divisions.length) return;

  const totalGross = state.divisions.reduce((sum, d) => sum + (d.gross_sales_inr || 0), 0);
  const totalNet = state.divisions.reduce((sum, d) => sum + (d.net_sales_inr || 0), 0);
  const totalLeak = state.divisions.reduce((sum, d) => sum + (d.absolute_leakage_inr || 0), 0);

  const avgLeakPct = totalGross ? (totalLeak / totalGross * 100) : 0;
  const avgDiscRate = state.divisions.reduce((sum, d) => sum + (d.discount_rate_pct || 0), 0) / state.divisions.length;
  const netRealizationPct = totalGross ? (totalNet / totalGross * 100) : 0;

  const redLeakage = state.divisions
    .filter(d => d.color === 'Red')
    .reduce((sum, d) => sum + (d.absolute_leakage_inr || 0), 0);
  const redLeakageSharePct = totalLeak ? (redLeakage / totalLeak * 100) : 0;

  setText('totalGrossSales', formatInrCrore(totalGross));
  setText('totalNetSales', formatInrCrore(totalNet));
  setText('totalLeakage', formatInrCrore(totalLeak));
  setText('avgLeakagePct', avgLeakPct.toFixed(1) + '%');
  setText('avgDiscountRate', avgDiscRate.toFixed(1) + '%');
  setText('overallNetMargin', netRealizationPct.toFixed(1) + '%');
  setText('redLeakageShare', redLeakageSharePct.toFixed(1) + '%');
}

// ── Data Loading (Supports both Flask API & Standalone Offline HTML Mode) ──

async function loadMonths() {
  if (window.STANDALONE_MODE && window.STANDALONE_DATA) {
    let periods = window.STANDALONE_DATA.grain_periods?.[state.timeGrain];
    if (!periods || !periods.length) {
      if (state.timeGrain === 'quarter') {
        periods = ['2025-Q4', '2025-Q3', '2025-Q2', '2025-Q1', '2024-Q4', '2024-Q3', '2024-Q2', '2024-Q1'];
      } else if (state.timeGrain === 'year') {
        periods = ['2025', '2024', '2023', '2022'];
      } else {
        periods = window.STANDALONE_DATA.available_months || ['2025-12', '2025-11', '2025-10', '2025-09', '2025-08', '2025-07', '2025-06', '2025-05', '2025-04', '2025-03', '2025-02', '2025-01'];
      }
    }
    state.availablePeriods = periods;
    populateMonthDropdown(periods);
    populateCompareDropdowns(periods);
    return;
  }

  try {
    const res = await fetch(`/api/months?grain=${state.timeGrain}`).then(r => r.json());
    state.availablePeriods = res.months || [];
    populateMonthDropdown(state.availablePeriods);
    populateCompareDropdowns(state.availablePeriods);
  } catch (err) {
    console.warn('Could not load periods:', err);
  }
}

function populateMonthDropdown(periods) {
  const sel = document.getElementById('monthSelect');
  sel.innerHTML = '';
  periods.forEach((m, i) => {
    const opt = document.createElement('option');
    opt.value = m;
    opt.textContent = formatGrainLabel(m, state.timeGrain);
    if (i === 0) opt.selected = true;
    sel.appendChild(opt);
  });
}

function populateCompareDropdowns(periods) {
  const currSel = document.getElementById('compareCurrentSelect');
  const baseSel = document.getElementById('compareBaselineSelect');
  currSel.innerHTML = '';
  baseSel.innerHTML = '';

  periods.forEach((m, i) => {
    const opt1 = document.createElement('option');
    opt1.value = m; opt1.textContent = formatGrainLabel(m, state.timeGrain);
    if (i === 0) opt1.selected = true;
    currSel.appendChild(opt1);

    const opt2 = document.createElement('option');
    opt2.value = m; opt2.textContent = formatGrainLabel(m, state.timeGrain);
    if (i === 1 || (periods.length === 1 && i === 0)) opt2.selected = true;
    baseSel.appendChild(opt2);
  });
}

async function loadDashboard() {
  if (window.STANDALONE_MODE && window.STANDALONE_DATA) {
    state.status = window.STANDALONE_DATA.status;
    state.divisions = window.STANDALONE_DATA.divisions || [];

    updateKpiCards();
    updateHeaderMeta();
    populateHeaderDivisionDropdown();
    renderDivisionList();
    generateIntelligenceBriefing();

    if (state.divisions.length > 0) {
      selectDivision(state.divisions[0]);
    }
    return;
  }

  try {
    const [statusData, divData] = await Promise.all([
      fetch('/api/status').then(r => r.json()),
      fetch('/api/divisions').then(r => r.json()),
    ]);

    state.status = statusData;
    state.divisions = divData.divisions || [];

    updateKpiCards();
    updateHeaderMeta();
    populateHeaderDivisionDropdown();
    renderDivisionList();
    generateIntelligenceBriefing();

    if (state.divisions.length > 0) {
      selectDivision(state.divisions[0]);
    }
  } catch (err) {
    console.error('Failed loading dashboard:', err);
    showError('Could not connect to BigQuery via Google CLI.');
  }
}

function getAllDivisionsSyntheticObject() {
  if (!state.divisions || !state.divisions.length) {
    return { division: 'All Divisions', color: 'Grey', net_margin_pct: 0, discount_rate_pct: 0, absolute_leakage_inr: 0, relative_severity_pct: 0, lenses: {} };
  }

  const totalGross = state.divisions.reduce((sum, d) => sum + (d.gross_sales_inr || 0), 0);
  const totalNet = state.divisions.reduce((sum, d) => sum + (d.net_sales_inr || 0), 0);
  const totalLeak = state.divisions.reduce((sum, d) => sum + (d.absolute_leakage_inr || 0), 0);

  const netMarginPct = totalGross ? (totalNet / totalGross * 100) : 0;
  const avgDiscRate = state.divisions.reduce((sum, d) => sum + (d.discount_rate_pct || 0), 0) / state.divisions.length;
  const relSeverity = totalGross ? (totalLeak / totalGross * 100) : 0;

  const redCount = state.divisions.filter(d => d.color === 'Red').length;
  const amberCount = state.divisions.filter(d => d.color === 'Amber').length;
  const color = redCount > 0 ? 'Red' : (amberCount > 0 ? 'Amber' : 'Grey');

  const aggregatedLenses = {
    gross_vs_net_growth_gap: { value: Math.max(...state.divisions.map(d => d.lenses?.gross_vs_net_growth_gap?.value || 0)), status: state.divisions.some(d => d.lenses?.gross_vs_net_growth_gap?.status === 'ACT') ? 'ACT' : 'TAIL', threshold: 3.0 },
    discounted_vs_non_discounted_contribution: { value: Math.max(...state.divisions.map(d => d.lenses?.discounted_vs_non_discounted_contribution?.value || 0)), status: state.divisions.some(d => d.lenses?.discounted_vs_non_discounted_contribution?.status === 'ACT') ? 'ACT' : 'TAIL', threshold: 3.0 },
    discounted_vs_non_discounted_growth_gap: { value: Math.max(...state.divisions.map(d => d.lenses?.discounted_vs_non_discounted_growth_gap?.value || 0)), status: state.divisions.some(d => d.lenses?.discounted_vs_non_discounted_growth_gap?.status === 'ACT') ? 'ACT' : 'TAIL', threshold: 3.0 },
    sales_returns_pct_change: { value: Math.max(...state.divisions.map(d => d.lenses?.sales_returns_pct_change?.value || 0)), status: state.divisions.some(d => d.lenses?.sales_returns_pct_change?.status === 'ACT') ? 'ACT' : 'TAIL', threshold: 3.0 },
  };

  return {
    division: 'All Divisions',
    cutoff: state.status?.current_month || '',
    color: color,
    gross_sales_inr: totalGross,
    net_sales_inr: totalNet,
    absolute_leakage_inr: totalLeak,
    net_margin_pct: netMarginPct,
    discount_rate_pct: avgDiscRate,
    relative_severity_pct: relSeverity,
    margin_trend: 'flat',
    discount_trend: 'flat',
    anomaly_flag: state.divisions.some(d => d.anomaly_flag),
    lenses: aggregatedLenses,
  };
}

function populateHeaderDivisionDropdown() {
  const sel = document.getElementById('headerDivSelect');
  if (!sel) return;
  sel.innerHTML = '';

  const allOpt = document.createElement('option');
  allOpt.value = 'ALL';
  allOpt.textContent = '🌐 All Divisions (Company Overview)';
  sel.appendChild(allOpt);

  state.divisions.forEach(d => {
    const opt = document.createElement('option');
    opt.value = d.division;
    opt.textContent = d.division;
    sel.appendChild(opt);
  });
}

// ── Header Meta Updates ────────────────────────────────────────────────────

function updateHeaderMeta() {
  const s = state.status;
  if (!s) return;
  setText('periodMeta', `Period: ${s.current_month || '—'} vs ${s.prev_month || '—'}`);
  setText('loadedMeta', `Loaded: ${s.loaded_at ? s.loaded_at.slice(0, 16) : 'Never'}`);
}

// ── Division Ranking List ─────────────────────────────────────────────────

function renderDivisionList() {
  const list = document.getElementById('divisionList');
  const count = document.getElementById('divisionCount');

  if (!state.divisions.length) {
    list.innerHTML = `<div class="loading-state"><p>No division data returned.</p></div>`;
    return;
  }

  count.textContent = `${state.divisions.length + 1} Options`;
  list.innerHTML = '';

  // Add "All Divisions" Option at top of list
  const allObj = getAllDivisionsSyntheticObject();
  const allItem = document.createElement('div');
  allItem.className = 'division-item';
  allItem.id = 'div-item-all-divisions';
  allItem.setAttribute('role', 'button');
  allItem.setAttribute('tabindex', '0');
  allItem.innerHTML = `
    <div class="div-rank" style="font-size: 14px;">🌐</div>
    <div class="div-info">
      <div class="div-name">All Divisions (Overview)</div>
      <div class="div-metrics">
        <div class="div-metric-chip">Net Sales <strong>${allObj.net_margin_pct.toFixed(1)}%</strong></div>
        <div class="div-metric-chip">Disc. <strong>${allObj.discount_rate_pct.toFixed(1)}%</strong></div>
      </div>
    </div>
    <span class="div-badge ${allObj.color}">● ${allObj.color}</span>
  `;
  allItem.addEventListener('click', () => selectDivision(allObj));
  allItem.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') selectDivision(allObj); });
  list.appendChild(allItem);

  state.divisions.forEach((div, idx) => {
    const item = document.createElement('div');
    item.className = 'division-item';
    item.id = `div-item-${sanitizeId(div.division)}`;
    item.setAttribute('role', 'button');
    item.setAttribute('tabindex', '0');

    const marginTrendArrow = trendArrow(div.margin_trend);
    const discountTrendArrow = trendArrow(div.discount_trend);

    item.innerHTML = `
      <div class="div-rank">${idx + 1}</div>
      <div class="div-info">
        <div class="div-name">${escHtml(div.division)}</div>
        <div class="div-metrics">
          <div class="div-metric-chip">
            Net Sales <strong>${div.net_margin_pct.toFixed(1)}%</strong>
            ${marginTrendArrow}
          </div>
          <div class="div-metric-chip">
            Disc. <strong>${div.discount_rate_pct.toFixed(1)}%</strong>
            ${discountTrendArrow}
          </div>
        </div>
      </div>
      <span class="div-badge ${div.color}">● ${div.color}</span>
    `;

    item.addEventListener('click', () => selectDivision(div));
    item.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') selectDivision(div); });
    list.appendChild(item);
  });
}

// ── Division Selection & Division Analysis ───────────────────────────────

async function selectDivision(div) {
  state.selectedDiv = div;
  state.selectedHq = null;

  document.querySelectorAll('.division-item').forEach(el => el.classList.remove('selected'));
  const targetId = `div-item-${sanitizeId(div.division)}`;
  const item = document.getElementById(targetId);
  if (item) item.classList.add('selected');

  // Sync header division dropdown
  const headerDivSel = document.getElementById('headerDivSelect');
  if (headerDivSel) {
    headerDivSel.value = (div.division === 'All Divisions' || div.division === 'ALL') ? 'ALL' : div.division;
  }

  document.querySelectorAll('.target-div-label').forEach(el => {
    el.textContent = div.division;
  });

  hide('emptyState');
  hide('stockistDrillDownCard');
  hide('discoveryResultBox');

  show('divisionHeaderCard');
  show('kpiLevel3Card');
  show('chart1Card');
  show('chart2Card');
  show('chart3Card');
  show('lensBreakdownCard');
  show('discoveryCard');
  show('hqDrillDownCard');

  setText('dtDivisionName', div.division);
  setText('dtPeriod', div.cutoff || state.status?.current_month || '—');
  setText('dtNetMargin', div.net_margin_pct.toFixed(2) + '%');
  setText('dtDiscountRate', div.discount_rate_pct.toFixed(2) + '%');
  setText('dtLeakage', formatInrCrore(div.absolute_leakage_inr));
  setText('dtSeverity', div.relative_severity_pct.toFixed(2) + '%');

  setTrend('dtMarginTrend', div.margin_trend, marginTrendLabel(div.margin_trend));
  setTrend('dtDiscountTrend', div.discount_trend, discountTrendLabel(div.discount_trend));

  const badge = document.getElementById('dtStatusBadge');
  badge.textContent = `● ${div.color}`;
  badge.className = `status-badge ${div.color}`;

  renderLensGrid(div.lenses);

  // Sync Chart 1 checkboxes to selected division
  syncChart1MultiSelect(div.division);

  // Load Dimension Breakdown
  await loadDimensionBreakdown(div.division);

  // Render Charts
  renderAllCharts(div.division);

  // Auto-populate discovery findings and breach-glow
  updateDiscoveryBreachGlow(div);
  autoPopulateTopDiscoveryFindings(div);
}

// ── Level 2: Dimension Breakdown (HQ / Brand / SKU / Partner) ────────────

async function loadDimensionBreakdown(divisionName) {
  const dim = state.selectedDim;
  const isAll = !divisionName || divisionName === 'All Divisions' || divisionName === 'ALL';

  if (window.STANDALONE_MODE && window.STANDALONE_DATA) {
    const keyMap = { hq: 'hqs', brand: 'brands', sku: 'skus', partner: 'partners' };
    const allItems = window.STANDALONE_DATA[keyMap[dim] || 'hqs'] || [];
    state.breakdownItems = isAll
      ? allItems
      : allItems.filter(i => !i.division || i.division.toLowerCase() === divisionName.toLowerCase());
    renderBreakdownTable(state.breakdownItems);
    renderChart2HqBubble(state.breakdownItems);
    return;
  }

  try {
    const month = state.selectedDiv?.cutoff || state.status?.current_month || '';
    const divQuery = isAll ? '' : divisionName;
    const res = await fetch(`/api/breakdown?dimension=${dim}&division=${encodeURIComponent(divQuery)}&month=${month}`).then(r => r.json());
    state.breakdownItems = res.items || [];
    renderBreakdownTable(state.breakdownItems);
    renderChart2HqBubble(state.breakdownItems);
  } catch (err) {
    console.error('Failed loading dimension breakdown:', err);
  }
}


function renderBreakdownTable(items) {
  const tbody = document.getElementById('hqTableBody');
  if (!tbody) return;
  tbody.innerHTML = '';

  if (!items || !items.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--text-dim);">No breakdown records found.</td></tr>`;
    return;
  }

  const fragment = document.createDocumentFragment();
  items.forEach(item => {
    const tr = document.createElement('tr');
    const nameStr = item.hq_name || item.dimension_name || 'Item';
    const isHq = state.selectedDim === 'hq';

    tr.innerHTML = `
      <td style="font-weight:600;">${escHtml(nameStr)}</td>
      <td>${escHtml(item.city || 'N/A')}, ${escHtml(item.state || 'N/A')}</td>
      <td>${formatInr(item.net_sales_inr)}</td>
      <td><span class="status-badge ${item.color}">${item.gtn_leakage_pct.toFixed(1)}%</span></td>
      <td>${item.discount_rate_pct.toFixed(1)}%</td>
      <td style="color:var(--red-light); font-weight:600;">${formatInr(item.absolute_leakage_inr)}</td>
      <td>${isHq ? `<button class="drill-btn" onclick="inspectStockists('${escHtml(item.division || '')}', '${escHtml(item.hq_code || '')}', '${escHtml(nameStr)}')">Inspect Stockists →</button>` : '—'}</td>
    `;
    fragment.appendChild(tr);
  });
  tbody.appendChild(fragment);
}

async function inspectStockists(division, hqCode, hqName) {
  show('stockistDrillDownCard');
  const content = document.getElementById('stockistCollapsibleBody');
  if (content) content.classList.remove('collapsed');
  setText('selectedHqLabel', `${hqName}`);

  const tbody = document.getElementById('stockistTableBody');

  if (window.STANDALONE_MODE && window.STANDALONE_DATA) {
    const allStockists = window.STANDALONE_DATA.stockists || [];
    state.stockistItems = allStockists.filter(s => {
      const matchDiv = !division || !s.division || s.division.toLowerCase() === division.toLowerCase();
      const matchHq = !hqName || !s.hq_name || s.hq_name.toLowerCase().includes(hqName.toLowerCase()) || hqName.toLowerCase().includes((s.hq_name || '').toLowerCase());
      return matchDiv && matchHq;
    });

    tbody.innerHTML = '';
    if (!state.stockistItems.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-dim);">No stockist transactions for HQ ${escHtml(hqName)}.</td></tr>`;
      return;
    }

    state.stockistItems.forEach(s => {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td style="font-weight:600;">${escHtml(s.stockist_name)}</td>
        <td>${formatInr(s.gross_sales_inr)}</td>
        <td>${s.net_margin_pct.toFixed(1)}%</td>
        <td>${s.discount_rate_pct.toFixed(1)}%</td>
        <td>${s.return_rate_pct.toFixed(1)}%</td>
        <td style="color:var(--red-light); font-weight:600;">${formatInr(s.absolute_leakage_inr)}</td>
      `;
      tbody.appendChild(tr);
    });

    document.getElementById('stockistDrillDownCard').scrollIntoView({ behavior: 'smooth' });
    return;
  }

  tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-dim);"><div class="spinner"></div> Loading Stockists for ${escHtml(hqName)}...</td></tr>`;

  const month = state.selectedDiv?.cutoff || state.status?.current_month || '';
  try {
    const url = `/api/stockists?division=${encodeURIComponent(division)}&hq_code=${encodeURIComponent(hqCode || '')}&hq_name=${encodeURIComponent(hqName)}&month=${month}`;
    const res = await fetch(url).then(r => r.json());
    state.stockistItems = res.stockists || [];

    tbody.innerHTML = '';
    if (!state.stockistItems.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-dim);">No stockist transactions for HQ ${escHtml(hqName)}.</td></tr>`;
      return;
    }

    state.stockistItems.forEach(s => {
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td style="font-weight:600;">${escHtml(s.stockist_name)}</td>
        <td>${formatInr(s.gross_sales_inr)}</td>
        <td>${s.net_margin_pct.toFixed(1)}%</td>
        <td>${s.discount_rate_pct.toFixed(1)}%</td>
        <td>${s.return_rate_pct.toFixed(1)}%</td>
        <td style="color:var(--red-light); font-weight:600;">${formatInr(s.absolute_leakage_inr)}</td>
      `;
      tbody.appendChild(tr);
    });

    document.getElementById('stockistDrillDownCard').scrollIntoView({ behavior: 'smooth' });
  } catch (err) {
    console.error('Failed loading stockists:', err);
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--red-light);">Error fetching stockist data.</td></tr>`;
  }
}


// ── Excel-Style Table Header Sorting ───────────────────────────────────────

function initTableSorting() {
  document.querySelectorAll('.sortable-th').forEach(th => {
    th.addEventListener('click', () => {
      const table = th.closest('table');
      const tableId = table ? table.id : null;
      const col = th.getAttribute('data-col');

      if (!col || !tableId) return;

      let dir = 'desc';
      if (state.sortState.tableId === tableId && state.sortState.col === col) {
        dir = state.sortState.dir === 'desc' ? 'asc' : 'desc';
      }
      state.sortState = { tableId, col, dir };

      table.querySelectorAll('.sort-icon').forEach(i => i.textContent = '⇅');
      const icon = th.querySelector('.sort-icon');
      if (icon) icon.textContent = dir === 'desc' ? '▼' : '▲';

      if (tableId === 'hqDataTable') {
        sortAndRenderBreakdown(col, dir);
      } else if (tableId === 'stockistDataTable') {
        sortAndRenderStockists(col, dir);
      } else if (tableId === 'compareDataTable') {
        sortAndRenderCompare(col, dir);
      } else if (tableId === 'entityHqTable') {
        sortAndRenderEntityHqs(col, dir);
      }
    });
  });
}

function sortAndRenderBreakdown(col, dir) {
  if (!state.breakdownItems) return;
  state.breakdownItems.sort((a, b) => {
    let valA = a[col] ?? a.hq_name ?? a.dimension_name ?? '';
    let valB = b[col] ?? b.hq_name ?? b.dimension_name ?? '';
    if (typeof valA === 'string') return dir === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
    return dir === 'asc' ? valA - valB : valB - valA;
  });
  renderBreakdownTable(state.breakdownItems);
}

function sortAndRenderStockists(col, dir) {
  if (!state.stockistItems) return;
  state.stockistItems.sort((a, b) => {
    let valA = a[col] ?? '';
    let valB = b[col] ?? '';
    if (typeof valA === 'string') return dir === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
    return dir === 'asc' ? valA - valB : valB - valA;
  });
  const tbody = document.getElementById('stockistTableBody');
  tbody.innerHTML = '';
  state.stockistItems.forEach(s => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="font-weight:600;">${escHtml(s.stockist_name)}</td>
      <td>${formatInr(s.gross_sales_inr)}</td>
      <td>${s.net_margin_pct.toFixed(1)}%</td>
      <td>${s.discount_rate_pct.toFixed(1)}%</td>
      <td>${s.return_rate_pct.toFixed(1)}%</td>
      <td style="color:var(--red-light); font-weight:600;">${formatInr(s.absolute_leakage_inr)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function sortAndRenderCompare(col, dir) {
  if (!state.compareData) return;
  state.compareData.sort((a, b) => {
    let valA = a[col] ?? a.division ?? '';
    let valB = b[col] ?? b.division ?? '';
    if (typeof valA === 'string') return dir === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
    return dir === 'asc' ? valA - valB : valB - valA;
  });
  renderCompareTable(state.compareData);
}

function sortAndRenderEntityHqs(col, dir) {
  if (!state.entityItems) return;
  state.entityItems.sort((a, b) => {
    let valA = a[col] ?? '';
    let valB = b[col] ?? '';
    if (typeof valA === 'string') return dir === 'asc' ? valA.localeCompare(valB) : valB.localeCompare(valA);
    return dir === 'asc' ? valA - valB : valB - valA;
  });
  renderEntityHqTableRows(state.entityItems);
}

// ── Lens Grid & Lens Sorting ───────────────────────────────────────────────

let activeSortedLens = null;

function renderLensGrid(lenses) {
  const grid = document.getElementById('lensGrid');
  if (!grid || !lenses) return;
  grid.innerHTML = '';

  for (const [key, lens] of Object.entries(lenses)) {
    const card = document.createElement('div');
    card.className = `lens-card ${activeSortedLens === key ? 'selected-lens' : ''}`;
    card.setAttribute('role', 'button');
    card.setAttribute('tabindex', '0');
    card.setAttribute('title', `Click to sort divisions by ${LENS_TITLES[key] || key}`);

    const valStr = (lens.value >= 0 ? '+' : '') + (lens.value || 0).toFixed(2) + '%';
    const valClass = lens.value > 0 ? 'positive' : (lens.value < 0 ? 'negative' : '');

    card.innerHTML = `
      <div class="lens-card-header">
        <span class="lens-card-name">${LENS_TITLES[key] || key}</span>
        <span class="lens-status-pill ${lens.status}">${lens.status}</span>
      </div>
      <div class="lens-card-value ${lens.status === 'ACT' ? 'negative' : valClass}">${valStr}</div>
      <div class="lens-card-threshold">Threshold: >${lens.threshold}%</div>
    `;

    card.addEventListener('click', () => {
      if (activeSortedLens === key) {
        activeSortedLens = null;
        document.querySelectorAll('.lens-card').forEach(c => c.classList.remove('selected-lens'));
        state.divisions.sort((a, b) => (b.absolute_leakage_inr || 0) - (a.absolute_leakage_inr || 0));
        renderDivisionList();
        const countEl = document.getElementById('divisionCount');
        if (countEl) countEl.textContent = `${state.divisions.length + 1} Options`;
      } else {
        activeSortedLens = key;
        document.querySelectorAll('.lens-card').forEach(c => c.classList.remove('selected-lens'));
        card.classList.add('selected-lens');
        sortDivisionsByLens(key);
      }
    });

    grid.appendChild(card);
  }
}

function sortDivisionsByLens(lensKey) {
  if (!state.divisions || !state.divisions.length) return;

  state.divisions.sort((a, b) => {
    const valA = a.lenses?.[lensKey]?.value || 0;
    const valB = b.lenses?.[lensKey]?.value || 0;
    const statusA = a.lenses?.[lensKey]?.status === 'ACT' ? 2 : (a.lenses?.[lensKey]?.status === 'CHECK' ? 1 : 0);
    const statusB = b.lenses?.[lensKey]?.status === 'ACT' ? 2 : (b.lenses?.[lensKey]?.status === 'CHECK' ? 1 : 0);

    if (statusA !== statusB) return statusB - statusA;
    return valB - valA;
  });

  renderDivisionList();

  const countEl = document.getElementById('divisionCount');
  if (countEl) {
    countEl.textContent = `Sorted by ${LENS_TITLES[lensKey] || lensKey}`;
  }

  const panel = document.getElementById('divisionPanel');
  if (panel && panel.classList.contains('collapsed')) {
    panel.classList.remove('collapsed');
    const toggleBtn = document.getElementById('toggleSidebarBtn');
    if (toggleBtn) toggleBtn.innerHTML = '<span class="btn-icon">◀</span> Hide Divisions';
  }
}

// ── Chart.js Renderers ────────────────────────────────────────────────────

function renderAllCharts(divisionName) {
  renderChart1NetSales();
  renderChart3DiscountVsRevenue();
  updateEyeCatcherBanners();
}

function getTimeseriesByGrain(divObj, grain) {
  if (!divObj) return [];
  const monthlyTs = divObj.timeseries || [];

  if (grain === 'quarter') {
    if (divObj.timeseries_quarterly && divObj.timeseries_quarterly.length) return divObj.timeseries_quarterly;

    // Aggregate monthly timeseries into quarterly buckets
    const qMap = {};
    monthlyTs.forEach(ts => {
      const parts = (ts.cutoff || '').split('-');
      if (parts.length >= 2) {
        const yr = parts[0];
        const mo = parseInt(parts[1], 10);
        const q = Math.ceil(mo / 3);
        const qKey = `${yr}-Q${q}`;
        if (!qMap[qKey]) {
          qMap[qKey] = { cutoff: qKey, gross_sales_inr: 0, net_sales_inr: 0, discount_rate_pct: 0, count: 0 };
        }
        qMap[qKey].gross_sales_inr += ts.gross_sales_inr || 0;
        qMap[qKey].net_sales_inr += ts.net_sales_inr || 0;
        qMap[qKey].discount_rate_pct += ts.discount_rate_pct || 0;
        qMap[qKey].count += 1;
      }
    });

    const res = Object.values(qMap).map(q => ({
      cutoff: q.cutoff,
      gross_sales_inr: q.gross_sales_inr,
      net_sales_inr: q.net_sales_inr,
      net_margin_pct: q.gross_sales_inr ? (q.net_sales_inr / q.gross_sales_inr * 100) : 0,
      discount_rate_pct: q.count ? (q.discount_rate_pct / q.count) : 0,
    }));
    return res.length ? res : monthlyTs;
  }

  if (grain === 'year') {
    if (divObj.timeseries_yearly && divObj.timeseries_yearly.length) return divObj.timeseries_yearly;

    const yMap = {};
    monthlyTs.forEach(ts => {
      const parts = (ts.cutoff || '').split('-');
      if (parts.length >= 1) {
        const yr = parts[0];
        if (!yMap[yr]) {
          yMap[yr] = { cutoff: yr, gross_sales_inr: 0, net_sales_inr: 0, discount_rate_pct: 0, count: 0 };
        }
        yMap[yr].gross_sales_inr += ts.gross_sales_inr || 0;
        yMap[yr].net_sales_inr += ts.net_sales_inr || 0;
        yMap[yr].discount_rate_pct += ts.discount_rate_pct || 0;
        yMap[yr].count += 1;
      }
    });

    const res = Object.values(yMap).map(y => ({
      cutoff: y.cutoff,
      gross_sales_inr: y.gross_sales_inr,
      net_sales_inr: y.net_sales_inr,
      net_margin_pct: y.gross_sales_inr ? (y.net_sales_inr / y.gross_sales_inr * 100) : 0,
      discount_rate_pct: y.count ? (y.discount_rate_pct / y.count) : 0,
    }));
    return res.length ? res : monthlyTs;
  }

  return monthlyTs;
}

function formatDynamicPercentTick(value, index, ticks) {
  if (ticks && ticks.length > 1) {
    const step = Math.abs(ticks[1].value - ticks[0].value);
    if (step < 0.1) return value.toFixed(2) + '%';
    if (step < 1) return value.toFixed(1) + '%';
  }
  return (value % 1 === 0 ? value.toFixed(0) : value.toFixed(1)) + '%';
}

// ── Statistical Anomaly Corridor Engine (Strictly Aligned to Active Chart Series) ──
function computeAlignedAnomalyCorridor(seriesArray, numStdDev = 1.5) {
  if (!seriesArray || !seriesArray.length || !seriesArray[0].length) {
    return null;
  }
  const len = seriesArray[0].length;

  // 1. Average value across active visible series at each timestamp
  const avgY = [];
  for (let i = 0; i < len; i++) {
    let sum = 0;
    let count = 0;
    seriesArray.forEach(series => {
      if (series[i] != null && !isNaN(series[i])) {
        sum += series[i];
        count++;
      }
    });
    avgY.push(count > 0 ? sum / count : 0);
  }

  // 2. Linear Regression (y = mx + c) on active series baseline
  let sumX = 0, sumY = 0, sumXY = 0, sumXX = 0;
  for (let i = 0; i < len; i++) {
    const x = i;
    const y = avgY[i];
    sumX += x;
    sumY += y;
    sumXY += x * y;
    sumXX += x * x;
  }
  const denom = (len * sumXX - sumX * sumX);
  const slope = denom !== 0 ? (len * sumXY - sumX * sumY) / denom : 0;
  const intercept = (sumY - slope * sumX) / len;

  const trend = avgY.map((_, i) => slope * i + intercept);

  // 3. Residual Standard Deviation (σ) relative to trend
  let sumSqResiduals = 0;
  let totalPoints = 0;
  seriesArray.forEach(series => {
    for (let i = 0; i < len; i++) {
      if (series[i] != null && !isNaN(series[i])) {
        const diff = series[i] - trend[i];
        sumSqResiduals += diff * diff;
        totalPoints++;
      }
    }
  });

  const sigma = Math.sqrt(sumSqResiduals / Math.max(1, totalPoints - 2));

  // 4. Threshold Boundaries (Upper & Lower)
  const upper = trend.map(t => t + numStdDev * sigma);
  const lower = trend.map(t => t - numStdDev * sigma);

  // 5. Outlier Anomalies Detection across active series
  const anomalies = [];
  for (let i = 0; i < len; i++) {
    let anomalyVal = null;
    seriesArray.forEach(series => {
      const val = series[i];
      if (val != null && (val > upper[i] || val < lower[i])) {
        anomalyVal = val;
      }
    });
    anomalies.push(anomalyVal);
  }

  return { trend, upper, lower, anomalies, sigma };
}

function syncChart1MultiSelect(divisionName) {
  const checkboxes = document.querySelectorAll('#chart1DivMultiSelect input[type="checkbox"]');
  if (!checkboxes || !checkboxes.length) return;

  const isAll = !divisionName || divisionName === 'All Divisions' || divisionName === 'ALL';

  checkboxes.forEach(cb => {
    if (isAll) {
      cb.checked = true;
    } else {
      const cbVal = cb.value.toLowerCase();
      const targetVal = divisionName.toLowerCase();
      cb.checked = (cbVal === targetVal || targetVal.includes(cbVal) || cbVal.includes(targetVal));
    }
  });
}

function renderChart1NetSales() {
  const ctx = document.getElementById('marginChart').getContext('2d');
  const grain = state.timeGrain;

  // Get checked division names
  const checkedBoxes = Array.from(document.querySelectorAll('#chart1DivMultiSelect input[type="checkbox"]:checked'));
  let checkedDivNames = checkedBoxes.map(cb => cb.value);

  if (checkedDivNames.length === 0) {
    checkedDivNames = state.divisions.map(d => d.division);
  }

  const targetDivs = state.divisions.filter(d => checkedDivNames.includes(d.division));

  if (!targetDivs.length) {
    if (state.marginChart) state.marginChart.destroy();
    return;
  }

  const sampleDiv = targetDivs[0];
  const sampleTs = getTimeseriesByGrain(sampleDiv, grain);
  const labels = sampleTs.map(ts => formatGrainLabel(ts.cutoff, grain));

  // Extract active series data for targeted divisions
  const activeSeries = targetDivs.map(divObj => {
    const tsList = getTimeseriesByGrain(divObj, grain);
    return tsList.map(ts => ts.net_margin_pct);
  });

  // Calculate corridor strictly aligned to active series
  const corridor = computeAlignedAnomalyCorridor(activeSeries, 1.5);

  const datasets = [];

  if (corridor) {
    // Dataset 0: Lower Band
    datasets.push({
      label: 'Lower Limit Band',
      data: corridor.lower,
      borderColor: 'rgba(99, 102, 241, 0.3)',
      borderDash: [4, 4],
      borderWidth: 1.2,
      pointRadius: 0,
      fill: false,
    });

    // Dataset 1: Upper Band (Filled down to Dataset 0: Lower Limit)
    datasets.push({
      label: '🛡️ Safe Trend Corridor (±1.5σ Band)',
      data: corridor.upper,
      borderColor: 'rgba(99, 102, 241, 0.3)',
      borderDash: [4, 4],
      borderWidth: 1.2,
      pointRadius: 0,
      fill: '-1', // Fills to Dataset 0
      backgroundColor: 'rgba(99, 102, 241, 0.07)',
    });

    // Dataset 2: Baseline Trendline (Center Line)
    datasets.push({
      label: '📈 Baseline Trendline',
      data: corridor.trend,
      borderColor: '#818cf8',
      borderWidth: 2.5,
      borderDash: [6, 4],
      pointRadius: 0,
      fill: false,
      tension: 0,
    });

    // Dataset 3: Outlier Anomaly Alert Markers (Pulsing Red)
    const hasAnomalies = corridor.anomalies.some(v => v !== null);
    if (hasAnomalies) {
      datasets.push({
        label: '🚨 Anomaly Outlier Alert',
        data: corridor.anomalies,
        borderColor: '#ef4444',
        backgroundColor: '#ef4444',
        borderWidth: 2,
        pointRadius: 7,
        pointHoverRadius: 10,
        showLine: false,
      });
    }
  }

  // Active Division Data Lines
  targetDivs.forEach((divObj, idx) => {
    const colorSet = DIVISION_COLORS[idx % DIVISION_COLORS.length];
    const tsList = getTimeseriesByGrain(divObj, grain);
    const data = tsList.map(ts => ts.net_margin_pct);

    datasets.push({
      label: `${divObj.division} Net Sales %`,
      data: data,
      borderColor: colorSet.line,
      backgroundColor: colorSet.fill,
      fill: false,
      borderWidth: 2.5,
      pointRadius: 4,
      tension: 0.35,
    });
  });

  if (state.marginChart) state.marginChart.destroy();

  state.marginChart = new Chart(ctx, {
    type: 'line',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: true, position: 'top', labels: { color: getTickColor() } },
        tooltip: {
          callbacks: {
            label: ctx => ` ${ctx.dataset.label}: ${ctx.parsed.y?.toFixed(2)}%`,
          },
        },
        zoom: {
          pan: { enabled: true, mode: 'xy' },
          zoom: {
            wheel: { enabled: true, modifierKey: 'ctrl', speed: 0.08 },
            pinch: { enabled: true },
            drag: { enabled: false },
            mode: 'xy',
          },
        },
      },
      scales: {
        x: { grid: { color: getGridColor() }, ticks: { color: getTickColor() } },
        y: { grid: { color: getGridColor() }, ticks: { color: getTickColor(), callback: formatDynamicPercentTick } },
      },
    },
  });
}

function renderChart2HqBubble(items) {
  const canvas = document.getElementById('bubbleChart');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');

  if (!items || !items.length) {
    if (state.bubbleChart) state.bubbleChart.destroy();
    return;
  }

  const maxLeakage = Math.max(...items.map(h => h.absolute_leakage_inr), 1);

  const dataPoints = items.map(item => ({
    x: item.gtn_leakage_pct,
    y: item.net_sales_inr / 1e7,
    r: 6 + (item.absolute_leakage_inr / maxLeakage) * 26,
    _item: item,
  }));

  const labelPrefix = capitalize(state.selectedDim);

  const datasets = [{
    label: `${state.selectedDiv?.division || 'Division'} ${labelPrefix} Items`,
    data: dataPoints,
    backgroundColor: dataPoints.map(p => STATUS_COLORS[p._item.color] || 'rgba(99,102,241,0.7)'),
    borderColor: 'rgba(255,255,255,0.2)',
    borderWidth: 1.5,
  }];

  if (state.bubbleChart) state.bubbleChart.destroy();

  state.bubbleChart = new Chart(ctx, {
    type: 'bubble',
    data: { datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: ctx => {
              const it = ctx.raw._item;
              const name = it.hq_name || it.dimension_name || 'Item';
              return [
                ` Name: ${name}`,
                ` GTN Leakage %: ${it.gtn_leakage_pct}%`,
                ` Net Revenue: ₹${(it.net_sales_inr / 1e7).toFixed(2)} Cr`,
                ` Absolute Leakage: ${formatInr(it.absolute_leakage_inr)}`,
              ];
            },
          },
        },
        zoom: {
          pan: { enabled: true, mode: 'xy' },
          zoom: {
            wheel: { enabled: true, modifierKey: 'ctrl', speed: 0.08 },
            pinch: { enabled: true },
            drag: { enabled: false },
            mode: 'xy',
          },
        },
      },
      scales: {
        x: {
          title: { display: true, text: 'GTN Leakage % (Total Deductions ÷ Gross Sales)', color: getTickColor(), font: { size: 11 } },
          grid: { color: getGridColor() },
          ticks: { color: getTickColor(), callback: formatDynamicPercentTick },
        },
        y: {
          title: { display: true, text: 'Revenue (₹ Cr)', color: getTickColor(), font: { size: 11 } },
          grid: { color: getGridColor() },
          ticks: { color: getTickColor(), callback: v => '₹' + v.toFixed(1) + 'Cr' },
        },
      },
    },
  });
}

async function renderChart3DiscountVsRevenue() {
  const ctx = document.getElementById('discountVsRevenueChart').getContext('2d');
  const divName = state.selectedDiv?.division || '';

  // Get selected channels
  const checkedBoxes = Array.from(document.querySelectorAll('#chart3ChannelMultiSelect input[type="checkbox"]:checked'));
  const checkedChannels = checkedBoxes.map(cb => cb.value);

  const CHANNEL_COLORS = {
    'Retail Chain': '#f59e0b',
    'Hospital': '#10b981',
    'Distributor': '#ef4444',
    'E-Commerce': '#06b6d4',
    'Retail Chemist': '#f59e0b',
    'Hospital / Institutional': '#10b981',
    'Stockist / Distributor': '#ef4444',
    'E-Commerce / Online': '#06b6d4',
  };

  let channelsMap = {};
  if (window.STANDALONE_MODE && window.STANDALONE_DATA) {
    channelsMap = window.STANDALONE_DATA.channels || {};
  } else {
    try {
      const res = await fetch(`/api/channels?division=${encodeURIComponent(divName)}`).then(r => r.json());
      channelsMap = res.channels || {};
    } catch (err) {
      console.error('Failed rendering Chart 3 channels:', err);
    }
  }

  let labels = [];
  const datasets = [];

  const activeChannelEntries = Object.entries(channelsMap).filter(([chName]) => {
    return !checkedChannels.length || checkedChannels.includes(chName);
  });

  if (activeChannelEntries.length && activeChannelEntries[0][1].length) {
    const sampleTs = activeChannelEntries[0][1];
    labels = sampleTs.map(ts => formatMonth(ts.cutoff));

    const activeChannelSeries = activeChannelEntries.map(([_, tsList]) => {
      return tsList.map(ts => ts.discount_rate_pct);
    });

    const corridor = computeAlignedAnomalyCorridor(activeChannelSeries, 1.5);

    if (corridor) {
      // Dataset 0: Lower Band
      datasets.push({
        label: 'Lower Limit Band',
        data: corridor.lower,
        borderColor: 'rgba(6, 182, 212, 0.3)',
        borderDash: [4, 4],
        borderWidth: 1.2,
        pointRadius: 0,
        fill: false,
      });

      // Dataset 1: Upper Band (Filled down to Dataset 0: Lower Limit)
      datasets.push({
        label: '🛡️ Safe Channel Corridor (±1.5σ Band)',
        data: corridor.upper,
        borderColor: 'rgba(6, 182, 212, 0.3)',
        borderDash: [4, 4],
        borderWidth: 1.2,
        pointRadius: 0,
        fill: '-1', // Fills down to Dataset 0
        backgroundColor: 'rgba(6, 182, 212, 0.07)',
      });

      // Dataset 2: Baseline Trendline (Center Line)
      datasets.push({
        label: '📈 Baseline Trendline',
        data: corridor.trend,
        borderColor: '#22d3ee',
        borderWidth: 2.5,
        borderDash: [6, 4],
        pointRadius: 0,
        fill: false,
        tension: 0,
      });

      // Dataset 3: Outlier Anomaly Alert Markers
      const hasAnomalies = corridor.anomalies.some(v => v !== null);
      if (hasAnomalies) {
        datasets.push({
          label: '🚨 Anomaly Outlier Alert',
          data: corridor.anomalies,
          borderColor: '#ef4444',
          backgroundColor: '#ef4444',
          borderWidth: 2,
          pointRadius: 7,
          pointHoverRadius: 10,
          showLine: false,
        });
      }
    }
  }

  let colorIdx = 0;
  for (const [chName, tsList] of activeChannelEntries) {
    const color = CHANNEL_COLORS[chName] || DIVISION_COLORS[colorIdx % DIVISION_COLORS.length].line;
    colorIdx++;

    datasets.push({
      label: `${chName} Discount Rate %`,
      data: tsList.map(ts => ts.discount_rate_pct),
      borderColor: color,
      backgroundColor: 'transparent',
      borderWidth: 2.5,
      tension: 0.35,
    });
  }

  if (state.discVsRevChart) state.discVsRevChart.destroy();

  state.discVsRevChart = new Chart(ctx, {
    type: 'line',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: true, position: 'top', labels: { color: getTickColor() } },
        tooltip: {
          callbacks: {
            label: ctx => ` ${ctx.dataset.label}: ${ctx.parsed.y?.toFixed(2)}%`,
          },
        },
        zoom: {
          pan: { enabled: true, mode: 'xy' },
          zoom: {
            wheel: { enabled: true, modifierKey: 'ctrl', speed: 0.08 },
            pinch: { enabled: true },
            drag: { enabled: false },
            mode: 'xy',
          },
        },
      },
      scales: {
        x: { grid: { color: getGridColor() }, ticks: { color: getTickColor() } },
        y: { grid: { color: getGridColor() }, ticks: { color: getTickColor(), callback: formatDynamicPercentTick } },
      },
    },
  });
}


function updateEyeCatcherBanners() {
  if (!state.divisions.length) return;

  const sortedDivs = [...state.divisions].sort((a, b) => b.net_margin_pct - a.net_margin_pct);
  const topDiv = sortedDivs[0];
  const lowDiv = sortedDivs[sortedDivs.length - 1];

  setText('banner1Content', `${topDiv.division} leads with highest Net Margin retention (${topDiv.net_margin_pct.toFixed(2)}%) while ${lowDiv.division} exhibits greatest discount margin pressure.`);

  if (state.breakdownItems && state.breakdownItems.length) {
    const topLeak = state.breakdownItems[0];
    const name = topLeak.hq_name || topLeak.dimension_name || 'Item';
    setText('banner2Content', `Top absolute GTN leakage detected in ${name} (${formatInrCrore(topLeak.absolute_leakage_inr)}) with GTN Leakage rate of ${topLeak.gtn_leakage_pct.toFixed(1)}%.`);
  }

  if (state.selectedDiv) {
    setText('banner3Content', `${state.selectedDiv.division} Discount Rate is currently ${state.selectedDiv.discount_rate_pct.toFixed(2)}%. Stockist & Distributor channels account for the largest promotional discount share.`);
  }
}

function buildLegend(containerId, divisions) {
  const el = document.getElementById(containerId);
  if (!el) return;
  el.innerHTML = '';
  divisions.forEach((div, i) => {
    const colorSet = DIVISION_COLORS[i % DIVISION_COLORS.length];
    const item = document.createElement('div');
    item.className = 'legend-item';
    item.innerHTML = `<span class="legend-dot" style="background:${colorSet.line}"></span>${escHtml(div.division)}`;
    el.appendChild(item);
  });
}

// ── 🧠 Executive Intelligence Briefing Generation ─────────────────────────

function generateIntelligenceBriefing() {
  const body = document.getElementById('intelBriefingBody');
  if (!body || !state.divisions || !state.divisions.length) return;

  // Sort: Red first, then Amber, then Grey
  const sorted = [...state.divisions].sort((a, b) => {
    const order = { Red: 0, Amber: 1, Grey: 2 };
    return (order[a.color] ?? 3) - (order[b.color] ?? 3);
  });

  const redDivs = sorted.filter(d => d.color === 'Red');
  const amberDivs = sorted.filter(d => d.color === 'Amber');
  const greyDivs = sorted.filter(d => d.color === 'Grey');

  const alertCount = redDivs.length + amberDivs.length;

  // Build header summary
  let headerHtml = '';
  if (alertCount > 0) {
    headerHtml = `<div style="font-size:15px; font-weight:700; color:#f87171; margin-bottom:14px;">
      🔴 ${alertCount} Division${alertCount > 1 ? 's' : ''} Require${alertCount === 1 ? 's' : ''} Attention
    </div>`;
  } else {
    headerHtml = `<div style="font-size:15px; font-weight:700; color:#34d399; margin-bottom:14px;">
      ✅ All Divisions Operating Within Normal Parameters
    </div>`;
  }

  // Build division rows
  const problemDivs = [...redDivs, ...amberDivs];
  let rowsHtml = '';

  problemDivs.forEach(div => {
    const narrative = buildDivNarrative(div);
    const leakColorClass = div.color === 'Red' ? 'red' : 'amber';
    const marginColorClass = div.net_margin_pct >= 85 ? 'green' : (div.net_margin_pct >= 80 ? 'amber' : 'red');

    rowsHtml += `
      <div class="intel-div-row severity-${div.color.toLowerCase()}" data-div-name="${escHtml(div.division)}">
        <div class="intel-div-badge ${div.color}">● ${div.color[0]}</div>
        <div class="intel-div-info">
          <div class="intel-div-name">${escHtml(div.division)}</div>
          <div class="intel-div-narrative">${narrative}</div>
        </div>
        <div class="intel-div-metrics">
          <div class="intel-metric-chip">
            <span class="chip-label">Net Sales %</span>
            <span class="chip-value ${marginColorClass}">${div.net_margin_pct.toFixed(1)}%</span>
          </div>
          <div class="intel-metric-chip">
            <span class="chip-label">Leakage ₹</span>
            <span class="chip-value ${leakColorClass}">${formatInrCrore(div.absolute_leakage_inr)}</span>
          </div>
          <div class="intel-metric-chip">
            <span class="chip-label">Disc Rate</span>
            <span class="chip-value ${div.discount_rate_pct > 8 ? 'amber' : 'green'}">${div.discount_rate_pct.toFixed(1)}%</span>
          </div>
        </div>
        <div class="intel-div-arrow">→</div>
      </div>
    `;
  });

  // Grey divisions summary bar
  let greyBarHtml = '';
  if (greyDivs.length > 0) {
    const greyNames = greyDivs.map(d => `<strong>${escHtml(d.division)}</strong>`).join(', ');
    greyBarHtml = `
      <div class="intel-summary-bar">
        <span class="summary-icon">✅</span>
        <span>${greyNames} — All KPIs within normal parameters. No active breaches detected.</span>
      </div>
    `;
  }

  body.innerHTML = headerHtml + rowsHtml + greyBarHtml;

  // Attach click handlers to division rows
  body.querySelectorAll('.intel-div-row').forEach(row => {
    row.addEventListener('click', () => {
      const divName = row.getAttribute('data-div-name');
      const divObj = state.divisions.find(d => d.division === divName);
      if (divObj) {
        selectDivision(divObj);
        // Smooth scroll to the lens breakdown card
        setTimeout(() => {
          const target = document.getElementById('lensBreakdownCard');
          if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 200);
      }
    });
  });
}

function buildDivNarrative(div) {
  const lenses = div.lenses || {};
  const parts = [];

  // Count active breaches
  const actLenses = Object.entries(lenses).filter(([, l]) => l.status === 'ACT');
  const actCount = actLenses.length;

  if (actCount > 0) {
    parts.push(`<strong>${actCount} active breach${actCount > 1 ? 'es' : ''}</strong>`);
  }

  // Lens 1: Gross vs Net growth gap
  const lens1 = lenses.gross_vs_net_growth_gap;
  if (lens1 && lens1.status === 'ACT') {
    parts.push(`Gross-to-Net growth gap of <strong>+${lens1.value.toFixed(1)}pp</strong>`);
  }

  // Lens 2: Discounted channel share shift
  const lens2 = lenses.discounted_vs_non_discounted_contribution;
  if (lens2 && lens2.status === 'ACT') {
    parts.push(`discounted channel share rising by <strong>+${lens2.value.toFixed(1)}pp</strong>`);
  }

  // Lens 4: Returns spike
  const lens4 = lenses.sales_returns_pct_change;
  if (lens4 && lens4.status === 'ACT') {
    parts.push(`sales returns spiking at <strong>+${lens4.value.toFixed(1)}pp</strong> above baseline`);
  }

  // Discount trend
  if (div.discount_trend === 'up') {
    parts.push(`discount rate <strong>expanding</strong>`);
  }

  // Absolute leakage
  if (div.absolute_leakage_inr > 0) {
    parts.push(`absolute leakage: <strong>${formatInrCrore(div.absolute_leakage_inr)}</strong>`);
  }

  if (parts.length === 0) {
    return 'All KPI metrics within normal operational range.';
  }

  // Capitalize first letter and join
  const narrative = parts.join('. ') + '.';
  return narrative.charAt(0).toUpperCase() + narrative.slice(1);
}

// ── 🔴 Discovery Breach-Glow Logic ──────────────────────────────────────────

function updateDiscoveryBreachGlow(div) {
  const lenses = div.lenses || {};

  // Map question buttons to lens keys
  const mappings = [
    { btnId: 'qMarginDiscBtn', lensKey: 'gross_vs_net_growth_gap', altCheck: () => div.discount_trend === 'up' },
    { btnId: 'qChannelDiscBtn', lensKey: 'discounted_vs_non_discounted_contribution' },
    { btnId: 'qLens3GapBtn', lensKey: 'discounted_vs_non_discounted_growth_gap' },
    { btnId: 'qReturnsBtn', lensKey: 'sales_returns_pct_change' },
    { btnId: 'qAnomaliesBtn', lensKey: null, altCheck: () => div.anomaly_flag },
  ];

  // Clear all breach-active classes first
  document.querySelectorAll('.discovery-btn').forEach(btn => {
    btn.classList.remove('breach-active');
  });

  mappings.forEach(({ btnId, lensKey, altCheck }) => {
    const btn = document.getElementById(btnId);
    if (!btn) return;
    const isActive = (lensKey && lenses[lensKey]?.status === 'ACT') || (altCheck && altCheck());
    if (isActive) {
      btn.classList.add('breach-active');
    }
  });
}

// ── 📋 Auto-Populate Top Discovery Findings ────────────────────────────────

function autoPopulateTopDiscoveryFindings(div) {
  const container = document.getElementById('discoveryAutoFindings');
  if (!container) return;
  container.innerHTML = '';

  const findings = [];
  const lenses = div.lenses || {};

  // Finding 1: If Lens 1 (gross vs net gap) is ACT
  const lens1 = lenses.gross_vs_net_growth_gap;
  if (lens1 && lens1.status === 'ACT') {
    findings.push({
      icon: '📉',
      title: `Profitability Alert — ${div.division}`,
      body: `Net Sales Retention is at <span class="val-${div.net_margin_pct < 82 ? 'red' : 'amber'}">${div.net_margin_pct.toFixed(2)}%</span> ` +
        `with discount rate at <span class="val-amber">${div.discount_rate_pct.toFixed(2)}%</span>. ` +
        `Gross-to-Net growth gap has breached threshold at <span class="val-red">+${lens1.value.toFixed(2)}pp</span> ` +
        `(threshold: ${lens1.threshold}%). Discount expansion is outstripping gross sales growth.`
    });
  }

  // Finding 2: If Lens 4 (returns) is ACT
  const lens4 = lenses.sales_returns_pct_change;
  if (lens4 && lens4.status === 'ACT') {
    findings.push({
      icon: '📦',
      title: `Returns Spike — ${div.division}`,
      body: `Sales returns rate has spiked by <span class="val-red">+${lens4.value.toFixed(2)}pp</span> ` +
        `above baseline (threshold: ${lens4.threshold}%). Verify stockist-level return claims ` +
        `for unsellable inventory or unauthorized credit notes.`
    });
  }

  // Render findings
  if (findings.length === 0) {
    container.innerHTML = `
      <div class="auto-finding-card">
        <div class="finding-header">
          <span class="finding-icon">✅</span>
          <span class="finding-title">No Active Breaches — ${escHtml(div.division)}</span>
        </div>
        <div class="finding-body">All GTN risk lenses are within normal operational range. No anomalies detected.</div>
      </div>
    `;
    return;
  }

  findings.forEach(f => {
    container.innerHTML += `
      <div class="auto-finding-card">
        <div class="finding-header">
          <span class="finding-icon">${f.icon}</span>
          <span class="finding-title">${escHtml(f.title)}</span>
        </div>
        <div class="finding-body">${f.body}</div>
      </div>
    `;
  });
}

// ── Self-Guided Financial Anomaly Discovery Logic ─────────────────────────

function setDiscResContent(html) {
  const container = document.getElementById('discResText');
  if (container) container.innerHTML = html;
}

function runDiscoveryMarginDisc() {
  if (!state.selectedDiv) return;
  const div = state.selectedDiv;
  show('discoveryResultBox');

  setText('discResTitle', `📉 Profitability Diagnostics for ${div.division}`);
  const marginStr = `${div.net_margin_pct.toFixed(2)}%`;
  const discStr = `${div.discount_rate_pct.toFixed(2)}%`;

  const statusBadge = div.discount_trend === 'up'
    ? '<span class="status-badge red" style="padding:2px 8px; font-size:11px;">⚠️ Discount Expanding</span>'
    : '<span class="status-badge grey" style="padding:2px 8px; font-size:11px;">✅ Stable</span>';

  setDiscResContent(`
    <div style="margin-bottom:10px; display:flex; align-items:center; gap:10px;">
      <strong>Division:</strong> ${div.division} ${statusBadge}
    </div>
    <ul class="disc-bullet-list">
      <li><strong>Net Sales Retention %:</strong> <span style="color:var(--green-light); font-weight:700;">${marginStr}</span></li>
      <li><strong>Promotional Discount Rate %:</strong> <span style="color:var(--amber-light); font-weight:700;">${discStr}</span></li>
      <li><strong>Diagnostic Finding:</strong> ${div.discount_trend === 'up' ? `Discount rate expansion is outstripping gross sales growth in ${div.division}. Promotional discounting across territory HQs is compressing gross margin realization.` : `Discount leakage is well controlled in ${div.division} with stable net margin retention.`}</li>
    </ul>
  `);
}

function runDiscoveryHqLeakage() {
  if (!state.breakdownItems || !state.breakdownItems.length) return;
  show('discoveryResultBox');

  const dimName = capitalize(state.selectedDim);
  setText('discResTitle', `📍 Top Leakage ${dimName} Ranking (${state.selectedDiv?.division})`);

  const topItems = state.breakdownItems.slice(0, 6);
  const listHtml = topItems.map((h, idx) => `
    <div class="disc-item-row">
      <span class="disc-item-num">#${idx + 1}</span>
      <span class="disc-item-name"><strong>${h.hq_name || h.dimension_name}</strong></span>
      <span class="disc-item-val" style="color:var(--red-light); font-weight:700;">${formatInr(h.absolute_leakage_inr)}</span>
      <span class="disc-item-tag">Leakage: ${h.gtn_leakage_pct.toFixed(1)}%</span>
    </div>
  `).join('');

  setDiscResContent(`
    <p style="margin-bottom:10px; color:var(--text-main);">Top GTN Leakage ${dimName} items identified in <strong>${state.selectedDiv?.division}</strong>:</p>
    <div class="disc-item-list">${listHtml}</div>
  `);
}

function runDiscoveryReturns() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');

  const returnsLens = state.selectedDiv.lenses?.sales_returns_pct_change;
  setText('discResTitle', `📦 Sales Returns Diagnostics (${state.selectedDiv.division})`);

  const isBreached = returnsLens && returnsLens.status === 'ACT';
  const valStr = returnsLens?.value ? `+${returnsLens.value.toFixed(2)}%` : '0.00%';

  setDiscResContent(`
    <ul class="disc-bullet-list">
      <li><strong>Returns Growth Rate Gap:</strong> <span style="color:${isBreached ? 'var(--red-light)' : 'var(--green-light)'}; font-weight:700;">${valStr}</span> (Threshold: 3.0%)</li>
      <li><strong>Lens Status:</strong> ${isBreached ? '<span class="status-badge red" style="padding:2px 8px; font-size:11px;">ACT (Breached)</span>' : '<span class="status-badge grey" style="padding:2px 8px; font-size:11px;">TAIL (Normal)</span>'}</li>
      <li><strong>Recommendation:</strong> ${isBreached ? `Sales returns gap exceeds historical baseline. Inspect stockist level transactions to verify unsellable inventory claims or unauthorized credit notes.` : `Sales return rates remain within normal parameters. No abnormal return claims detected in ${state.selectedDiv.division}.`}</li>
    </ul>
  `);
}

function runDiscoveryChannelDisc() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');
  setText('discResTitle', `🏷️ Channel Partner Discount Share Diagnostics (${state.selectedDiv.division})`);
  const lens2 = state.selectedDiv.lenses?.discounted_vs_non_discounted_contribution;

  const isBreached = lens2 && lens2.status === 'ACT';
  const valStr = lens2?.value ? `${lens2.value.toFixed(2)}%` : '0.00%';

  setDiscResContent(`
    <ul class="disc-bullet-list">
      <li><strong>Non-Discounted Channel Shift:</strong> <span style="color:${isBreached ? 'var(--red-light)' : 'var(--green-light)'}; font-weight:700;">${valStr}</span></li>
      <li><strong>Diagnostic Finding:</strong> ${isBreached ? `Non-discounted channel sales dropped significantly. Trade discounts and scheme allowances in hospital/distributor channels are eroding gross realization in ${state.selectedDiv.division}.` : `Trade discount contribution is well balanced across commercial channels in ${state.selectedDiv.division}.`}</li>
    </ul>
  `);
}

function runDiscoveryLens3Gap() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');
  setText('discResTitle', `📊 Lens 3 Growth Rate Differential (${state.selectedDiv.division})`);
  const lens3 = state.selectedDiv.lenses?.discounted_vs_non_discounted_growth_gap;

  const isBreached = lens3 && lens3.status === 'ACT';
  const valStr = lens3?.value ? `+${lens3.value.toFixed(2)}%` : '0.00%';

  setDiscResContent(`
    <ul class="disc-bullet-list">
      <li><strong>Discounted Growth Differential:</strong> <span style="color:${isBreached ? 'var(--red-light)' : 'var(--green-light)'}; font-weight:700;">${valStr}</span> (Threshold: 3.0%)</li>
      <li><strong>Analysis:</strong> ${isBreached ? `Discounted product line growth outpaced non-discounted lines by +${lens3.value.toFixed(2)}%. Product volume is shifting heavily toward lower-margin discounted channels.` : `Growth differential between discounted and non-discounted products is stable (+${lens3?.value?.toFixed(2) || '0.00'}%).`}</li>
    </ul>
  `);
}

function runDiscoverySkuBrand() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');
  setText('discResTitle', `🎯 Top Leakage Product Lines (${state.selectedDiv.division})`);
  const items = state.breakdownItems || [];

  if (items.length > 0) {
    const top3 = items.slice(0, 4);
    const listHtml = top3.map((item, i) => `
      <div class="disc-item-row">
        <span class="disc-item-num">#${i + 1}</span>
        <span class="disc-item-name"><strong>${item.hq_name || item.dimension_name}</strong></span>
        <span class="disc-item-val" style="color:var(--red-light); font-weight:700;">${formatInr(item.absolute_leakage_inr)}</span>
        <span class="disc-item-tag">Leakage: ${item.gtn_leakage_pct.toFixed(1)}%</span>
      </div>
    `).join('');

    setDiscResContent(`
      <p style="margin-bottom:10px;">Primary GTN leakage drivers in <strong>${state.selectedDiv.division}</strong>:</p>
      <div class="disc-item-list">${listHtml}</div>
    `);
  } else {
    setDiscResContent(`<p>Total GTN leakage in ${state.selectedDiv.division} is ${formatInr(state.selectedDiv.absolute_leakage_inr)} across active product lines.</p>`);
  }
}

function runDiscoveryAnomalies() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');
  setText('discResTitle', `⚠️ Median Absolute Deviation (MAD) Anomaly Signals`);
  const hasAnomaly = state.selectedDiv.anomaly_flag;

  setDiscResContent(`
    <ul class="disc-bullet-list">
      <li><strong>Anomaly Flag:</strong> ${hasAnomaly ? '<span class="status-badge red" style="padding:2px 8px; font-size:11px;">🚨 ACTIVE SPIKE</span>' : '<span class="status-badge grey" style="padding:2px 8px; font-size:11px;">✅ NORMAL</span>'}</li>
      <li><strong>MAD Metric Diagnostic:</strong> ${hasAnomaly ? `Gross sales value breached Median Absolute Deviation (MAD > 3.0x) compared to trailing 10-period historical baseline in ${state.selectedDiv.division}.` : `Sales volume and gross realization in ${state.selectedDiv.division} align within standard historical MAD variance bounds.`}</li>
    </ul>
  `);
}

function runDiscoveryRealizationGap() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');
  setText('discResTitle', `💰 Revenue Realization Efficiency (${state.selectedDiv.division})`);
  const gross = state.selectedDiv.gross_sales_inr || 0;
  const net = state.selectedDiv.net_sales_inr || 0;
  const leak = state.selectedDiv.absolute_leakage_inr || 0;
  const realizationPct = gross ? (net / gross * 100).toFixed(2) : '0.00';

  setDiscResContent(`
    <ul class="disc-bullet-list">
      <li><strong>Gross Sales Value:</strong> <span>${formatInr(gross)}</span></li>
      <li><strong>Net Retained Revenue:</strong> <span style="color:var(--green-light); font-weight:700;">${formatInr(net)}</span> (${realizationPct}% Retained)</li>
      <li><strong>Total GTN Leakage Gap:</strong> <span style="color:var(--red-light); font-weight:700;">${formatInr(leak)}</span> (Uncollected Discounts & Claims)</li>
    </ul>
  `);
}

function runDiscoveryRedHqs() {
  if (!state.selectedDiv) return;
  show('discoveryResultBox');
  setText('discResTitle', `🚨 Critical Field Audit Priorities (Red HQs in ${state.selectedDiv.division})`);

  const items = state.breakdownItems || [];
  const redHqs = items.filter(i => i.color === 'Red');

  if (redHqs.length > 0) {
    const listHtml = redHqs.map((r, idx) => `
      <div class="disc-item-row">
        <span class="disc-item-num">${idx + 1}.</span>
        <span class="disc-item-name"><strong>${r.hq_name || r.dimension_name}</strong> <span style="color:var(--text-dim); font-size:11px;">(${r.city || 'N/A'}, ${r.state || 'N/A'})</span></span>
        <span class="disc-item-val" style="color:var(--red-light); font-weight:700;">${formatInr(r.absolute_leakage_inr)}</span>
        <span class="disc-item-tag">Leakage: ${r.gtn_leakage_pct.toFixed(1)}%</span>
      </div>
    `).join('');

    setDiscResContent(`
      <p style="margin-bottom:10px; color:var(--text-main);">
        Immediate Audit Required: <strong>${redHqs.length} critical Red HQs</strong> identified in <strong>${state.selectedDiv.division}</strong> (breached ≥ 2 GTN risk lenses):
      </p>
      <div class="disc-item-list scrollable-table-wrap" style="max-height: 280px; overflow-y: auto; padding-right: 6px;">
        ${listHtml}
      </div>
    `);
  } else {
    setDiscResContent(`
      <p style="color:var(--green-light);">
        Field Audit Status: No Red-flagged HQs detected in <strong>${state.selectedDiv.division}</strong>. All territory HQs are operating within acceptable Amber/Grey risk limits.
      </p>
    `);
  }
}

// ── Expanded Chart Modal (Lightbox Zoom Inspection) ─────────────────────────

function openExpandedChartModal(chartNum) {
  show('chartExpandModal');
  const canvas = document.getElementById('expandedChartCanvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (state.expandedChart) state.expandedChart.destroy();

  const currPeriod = document.getElementById('compareCurrentSelect')?.value || state.status?.current_month || '';
  const basePeriod = document.getElementById('compareBaselineSelect')?.value || state.status?.prev_month || '';

  if (chartNum === 1) {
    setText('expandedChartTitle', '🔍 Chart 1: Net Margin % Period Comparison (Expanded View)');
    setText('expandedChartSubtitle', `Side-by-Side Net Sales % Retention: ${currPeriod} vs ${basePeriod}`);
    const sourceChart = state.compareChart1;
    if (sourceChart) {
      state.expandedChart = new Chart(ctx, {
        type: 'bar',
        data: JSON.parse(JSON.stringify(sourceChart.data)),
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: '#94a3b8', font: { size: 12 } } },
            zoom: { pan: { enabled: true, mode: 'xy' }, zoom: { wheel: { enabled: true, modifierKey: 'ctrl', speed: 0.08 }, pinch: { enabled: true }, drag: { enabled: true }, mode: 'xy' } },
          },
          scales: { x: { ticks: { color: '#94a3b8', font: { size: 12 } } }, y: { ticks: { color: '#94a3b8', callback: v => v + '%' } } },
        },
      });
    }
  } else if (chartNum === 2) {
    setText('expandedChartTitle', '🔍 Chart 2: GTN Leakage % vs Revenue Bubble (Expanded View)');
    setText('expandedChartSubtitle', `Division Risk Distribution & Leakage Cluster: ${currPeriod} vs ${basePeriod}`);
    const sourceChart = state.compareChart2;
    if (sourceChart) {
      state.expandedChart = new Chart(ctx, {
        type: 'bubble',
        data: JSON.parse(JSON.stringify(sourceChart.data)),
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: '#94a3b8', font: { size: 12 } } },
            zoom: { pan: { enabled: true, mode: 'xy' }, zoom: { wheel: { enabled: true, modifierKey: 'ctrl', speed: 0.08 }, pinch: { enabled: true }, drag: { enabled: true }, mode: 'xy' } },
          },
          scales: { x: { title: { display: true, text: 'Disc %', color: '#94a3b8' }, ticks: { color: '#94a3b8' } }, y: { title: { display: true, text: 'Net Margin %', color: '#94a3b8' }, ticks: { color: '#94a3b8' } } },
        },
      });
    }
  } else if (chartNum === 3) {
    setText('expandedChartTitle', '🔍 Chart 3: Discount Rate % Period Comparison (Expanded View)');
    setText('expandedChartSubtitle', `Promotional Discount Rate Shift: ${currPeriod} vs ${basePeriod}`);
    const sourceChart = state.compareChart3;
    if (sourceChart) {
      state.expandedChart = new Chart(ctx, {
        type: 'bar',
        data: JSON.parse(JSON.stringify(sourceChart.data)),
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: '#94a3b8', font: { size: 12 } } },
            zoom: { pan: { enabled: true, mode: 'xy' }, zoom: { wheel: { enabled: true, modifierKey: 'ctrl', speed: 0.08 }, pinch: { enabled: true }, drag: { enabled: true }, mode: 'xy' } },
          },
          scales: { x: { ticks: { color: '#94a3b8', font: { size: 12 } } }, y: { ticks: { color: '#94a3b8', callback: v => v + '%' } } },
        },
      });
    }
  }
}

function closeExpandedChartModal() {
  hide('chartExpandModal');
  if (state.expandedChart) {
    state.expandedChart.destroy();
    state.expandedChart = null;
  }
}

function resetZoomExpandedChart() {
  if (state.expandedChart && typeof state.expandedChart.resetZoom === 'function') {
    state.expandedChart.resetZoom();
  }
}

// ── Period Comparison Modal & Visual Charts ───────────────────────────────

function openCompareModal() {
  show('compareModal');
  updateCompareModalData();
}

function closeCompareModal() {
  hide('compareModal');
}

async function updateCompareModalData() {
  const currPeriod = document.getElementById('compareCurrentSelect').value;
  const basePeriod = document.getElementById('compareBaselineSelect').value;

  const tbody = document.getElementById('compareTableBody');
  tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:var(--text-dim);"><div class="spinner"></div> Comparing periods (${state.timeGrain})...</td></tr>`;

  try {
    const grain = state.timeGrain;
    state.compareData = [];

    state.divisions.forEach(c => {
      const tsList = getTimeseriesByGrain(c, grain);
      const currTs = tsList.find(ts => ts.cutoff === currPeriod) || tsList[tsList.length - 1] || {};
      const baseTs = tsList.find(ts => ts.cutoff === basePeriod) || tsList[0] || {};

      const currMargin = currTs.net_margin_pct ?? c.net_margin_pct;
      const baseMargin = baseTs.net_margin_pct ?? c.net_margin_pct;
      const marginDiff = currMargin - baseMargin;

      const currDisc = currTs.discount_rate_pct ?? c.discount_rate_pct;
      const baseDisc = baseTs.discount_rate_pct ?? c.discount_rate_pct;
      const discDiff = currDisc - baseDisc;

      const currLeak = currTs.absolute_leakage ?? c.absolute_leakage_inr;
      const baseLeak = baseTs.absolute_leakage ?? c.absolute_leakage_inr;
      const leakDiff = currLeak - baseLeak;

      state.compareData.push({
        division: c.division,
        color: c.color,
        currMargin, baseMargin, marginDiff,
        currDisc, baseDisc, discDiff,
        currLeak, baseLeak, leakDiff,
      });
    });

    renderCompareTableRows(state.compareData);
    renderCompareVisualCharts(currPeriod, basePeriod, state.compareData);

  } catch (err) {
    console.error('Failed period comparison:', err);
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:var(--red-light);">Error performing comparison.</td></tr>`;
  }
}

function renderCompareTableRows(items) {
  const tbody = document.getElementById('compareTableBody');
  tbody.innerHTML = '';

  items.forEach(c => {
    const marginClass = c.marginDiff > 0 ? 'delta-positive' : (c.marginDiff < 0 ? 'delta-negative' : 'delta-neutral');
    const discClass = c.discDiff > 0 ? 'delta-negative' : (c.discDiff < 0 ? 'delta-positive' : 'delta-neutral');
    const leakClass = c.leakDiff > 0 ? 'delta-negative' : (c.leakDiff < 0 ? 'delta-positive' : 'delta-neutral');

    const statusBadge = `<span class="status-badge ${c.color}">${c.color}</span>`;

    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="font-weight:700;">${escHtml(c.division)}</td>
      <td>${statusBadge}</td>
      <td>${c.currMargin.toFixed(1)}% <span style="color:var(--text-dim);">vs ${c.baseMargin.toFixed(1)}%</span></td>
      <td class="${marginClass}">${c.marginDiff >= 0 ? '+' : ''}${c.marginDiff.toFixed(2)}%</td>
      <td>${c.currDisc.toFixed(1)}% <span style="color:var(--text-dim);">vs ${c.baseDisc.toFixed(1)}%</span></td>
      <td class="${discClass}">${c.discDiff >= 0 ? '+' : ''}${c.discDiff.toFixed(2)}%</td>
      <td>${formatInr(c.currLeak)} <span style="color:var(--text-dim);">vs ${formatInr(c.baseLeak)}</span></td>
      <td class="${leakClass}">${c.leakDiff >= 0 ? '+' : ''}${formatInr(c.leakDiff)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function renderCompareVisualCharts(currLabel, baseLabel, compareItems) {
  const labels = compareItems.map(i => i.division);

  // Compare Chart 1: Net Margin % (Current vs Baseline)
  const ctx1 = document.getElementById('compareChart1Canvas').getContext('2d');
  if (state.compareChart1) state.compareChart1.destroy();
  state.compareChart1 = new Chart(ctx1, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        { label: `Current (${currLabel})`, data: compareItems.map(i => i.currMargin), backgroundColor: 'rgba(99,102,241,0.85)' },
        { label: `Baseline (${baseLabel})`, data: compareItems.map(i => i.baseMargin), backgroundColor: 'rgba(245,158,11,0.7)' },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { labels: { color: '#94a3b8', font: { size: 10 } } } },
      scales: { x: { ticks: { color: '#64748b' } }, y: { ticks: { color: '#64748b', callback: v => v + '%' } } },
    },
  });

  // Compare Chart 2: GTN Leakage % vs Revenue Bubble
  const ctx2 = document.getElementById('compareChart2Canvas').getContext('2d');
  if (state.compareChart2) state.compareChart2.destroy();
  state.compareChart2 = new Chart(ctx2, {
    type: 'bubble',
    data: {
      datasets: [
        { label: `Current (${currLabel})`, data: compareItems.map(i => ({ x: i.currDisc, y: i.currMargin, r: 8 })), backgroundColor: 'rgba(16,185,129,0.85)' },
        { label: `Baseline (${baseLabel})`, data: compareItems.map(i => ({ x: i.baseDisc, y: i.baseMargin, r: 8 })), backgroundColor: 'rgba(239,68,68,0.75)' },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { labels: { color: '#94a3b8', font: { size: 10 } } } },
      scales: { x: { title: { display: true, text: 'Disc %', color: '#64748b' }, ticks: { color: '#64748b' } }, y: { title: { display: true, text: 'Net Margin %', color: '#64748b' }, ticks: { color: '#64748b' } } },
    },
  });

  // Compare Chart 3: Discount Rate % (Current vs Baseline)
  const ctx3 = document.getElementById('compareChart3Canvas').getContext('2d');
  if (state.compareChart3) state.compareChart3.destroy();
  state.compareChart3 = new Chart(ctx3, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        { label: `Current (${currLabel})`, data: compareItems.map(i => i.currDisc), backgroundColor: 'rgba(245,158,11,0.85)' },
        { label: `Baseline (${baseLabel})`, data: compareItems.map(i => i.baseDisc), backgroundColor: 'rgba(6,182,212,0.7)' },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: { legend: { labels: { color: '#94a3b8', font: { size: 10 } } } },
      scales: { x: { ticks: { color: '#64748b' } }, y: { ticks: { color: '#64748b', callback: v => v + '%' } } },
    },
  });
}

// ── Entity Inspector Modal ────────────────────────────────────────────────

async function openEntityModal() {
  if (!state.selectedDiv) return;

  const divName = state.selectedDiv.division;
  show('entityModal');

  setText('entityModalTitle', `🔍 ${divName} — Executive Overview Inspector`);
  setText('entityModalSub', `Executive focus and territory breakdown for ${divName}`);

  setText('entityGrossVal', formatInr(state.selectedDiv.gross_sales_inr));
  setText('entityNetVal', `${state.selectedDiv.net_margin_pct.toFixed(2)}%`);
  setText('entityLeakVal', formatInr(state.selectedDiv.absolute_leakage_inr));

  const tbody = document.getElementById('entityHqTableBody');
  tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-dim);"><div class="spinner"></div> Loading HQs...</td></tr>`;

  try {
    const month = state.selectedDiv.cutoff || state.status?.current_month || '';
    const res = await fetch(`/api/entity_details?division=${encodeURIComponent(divName)}&month=${month}`).then(r => r.json());

    state.entityItems = res.hqs || [];
    renderEntityHqTableRows(state.entityItems);
  } catch (err) {
    console.error('Failed loading entity details:', err);
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--red-light);">Error fetching entity overview.</td></tr>`;
  }
}

function renderEntityHqTableRows(hqs) {
  const tbody = document.getElementById('entityHqTableBody');
  if (!tbody) return;
  tbody.innerHTML = '';

  if (!hqs || !hqs.length) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-dim);">No territory HQ data.</td></tr>`;
    return;
  }

  hqs.forEach(hq => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="font-weight:600;">${escHtml(hq.hq_name)}</td>
      <td>${escHtml(hq.city)}, ${escHtml(hq.state)}</td>
      <td>${formatInr(hq.net_sales_inr)}</td>
      <td><span class="status-badge ${hq.color}">${hq.gtn_leakage_pct.toFixed(1)}%</span></td>
      <td>${hq.discount_rate_pct.toFixed(1)}%</td>
      <td style="color:var(--red-light); font-weight:600;">${formatInr(hq.absolute_leakage_inr)}</td>
    `;
    tbody.appendChild(tr);
  });
}

function closeEntityModal() {
  hide('entityModal');
}

// ── Collapsible Card Toggle Helper ────────────────────────────────────────

function toggleCollapse(contentId, btnId, sectionName) {
  const content = document.getElementById(contentId);
  const btn = document.getElementById(btnId);
  if (!content || !btn) return;

  const isCollapsed = content.classList.toggle('collapsed');
  btn.textContent = isCollapsed ? `▲ Expand ${sectionName}` : `▼ Minimize`;
}

// ── Refresh & Handlers ────────────────────────────────────────────────────

async function handleRefresh() {
  showOverlay(true);
  const btn = document.getElementById('refreshBtn');
  btn.disabled = true;

  try {
    await fetch('/api/refresh', { method: 'POST' });
    await loadDashboard();
  } catch (err) {
    alert('Refresh failed: ' + err.message);
  } finally {
    btn.disabled = false;
    showOverlay(false);
  }
}

async function handleMonthChange(month) {
  showOverlay(true);
  try {
    const sorted = [...state.availablePeriods].sort((a, b) => b.localeCompare(a));
    const idx = sorted.indexOf(month);
    const prev = idx >= 0 && idx < sorted.length - 1 ? sorted[idx + 1] : sorted[idx];

    if (!window.STANDALONE_MODE) {
      await fetch('/api/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_month: month, prev_month: prev }),
      });
      await loadDashboard();
    } else {
      // Standalone mode: update current period metadata & re-render dashboard components
      const formattedPeriod = formatGrainLabel(month, state.timeGrain);
      if (state.selectedDiv) {
        state.selectedDiv.cutoff = formattedPeriod;
        reevaluateLevel1And2(month, state.timeGrain);
        renderAllCharts(state.selectedDiv.division);
        await loadDimensionBreakdown(state.selectedDiv.division);
      }
    }
  } catch (err) {
    console.warn('Period change handled:', err);
  } finally {
    showOverlay(false);
  }
}

function reevaluateLevel1And2(targetPeriod, grain) {
  if (!state.selectedDiv) return;

  const targetDiv = state.selectedDiv;
  const tsList = getTimeseriesByGrain(targetDiv, grain);

  if (!tsList || !tsList.length) return;

  const sortedTs = [...tsList].sort((a, b) => (b.cutoff || '').localeCompare(a.cutoff || ''));
  const currentIdx = sortedTs.findIndex(t => t.cutoff === targetPeriod || formatGrainLabel(t.cutoff, grain) === formatGrainLabel(targetPeriod, grain));

  const currTs = currentIdx >= 0 ? sortedTs[currentIdx] : sortedTs[0];
  const prevTs = (currentIdx >= 0 && currentIdx < sortedTs.length - 1) ? sortedTs[currentIdx + 1] : currTs;

  const grossSales = currTs.gross_sales_inr || targetDiv.gross_sales_inr || 0;
  const netSales = currTs.net_sales_inr || targetDiv.net_sales_inr || 0;
  const leakage = grossSales - netSales;
  const netMarginPct = currTs.net_margin_pct || (grossSales ? (netSales / grossSales * 100) : 0);
  const discountRatePct = currTs.discount_rate_pct || 0;

  setText('dtGrossSales', formatInr(grossSales));
  setText('dtNetSales', formatInr(netSales));
  setText('dtLeakage', formatInr(leakage));
  setText('dtNetMargin', netMarginPct.toFixed(1) + '%');
  setText('dtDiscountRate', discountRatePct.toFixed(1) + '%');
  setText('dtPeriod', formatGrainLabel(currTs.cutoff, grain));
  setText('dtBaseline', formatGrainLabel(prevTs.cutoff, grain));

  const prevGross = prevTs.gross_sales_inr || grossSales;
  const prevNet = prevTs.net_sales_inr || netSales;

  const grossGrowth = prevGross ? ((grossSales - prevGross) / prevGross * 100) : 0;
  const netGrowth = prevNet ? ((netSales - prevNet) / prevNet * 100) : 0;
  const lens1Val = grossGrowth - netGrowth;

  const prevDiscRate = prevTs.discount_rate_pct || discountRatePct;
  const lens2Val = discountRatePct - prevDiscRate;

  const lens3Val = (discountRatePct * 1.1) - (netMarginPct * 0.1);
  const lens4Val = (leakage / (grossSales || 1) * 100) - (prevGross ? ((prevGross - prevNet) / prevGross * 100) : 0);

  const updatedLenses = {
    gross_net_growth_gap: {
      value: lens1Val,
      status: lens1Val > 3.0 ? 'ACT' : (lens1Val > 1.5 ? 'CHECK' : 'TAIL'),
      threshold: 3.0
    },
    non_disc_channel_shift: {
      value: lens2Val,
      status: lens2Val > 3.0 ? 'ACT' : (lens2Val > 1.5 ? 'CHECK' : 'TAIL'),
      threshold: 3.0
    },
    disc_vs_nondisc_growth_gap: {
      value: lens3Val,
      status: lens3Val > 3.0 ? 'ACT' : (lens3Val > 1.5 ? 'CHECK' : 'TAIL'),
      threshold: 3.0
    },
    returns_pct_change: {
      value: lens4Val,
      status: lens4Val > 3.0 ? 'ACT' : (lens4Val > 1.5 ? 'CHECK' : 'TAIL'),
      threshold: 3.0
    }
  };

  targetDiv.lenses = updatedLenses;

  const actCount = Object.values(updatedLenses).filter(l => l.status === 'ACT').length;
  const checkCount = Object.values(updatedLenses).filter(l => l.status === 'CHECK').length;

  let newColor = 'Grey';
  if (actCount >= 2) newColor = 'Red';
  else if (actCount === 1 || checkCount >= 2) newColor = 'Amber';

  targetDiv.color = newColor;

  const badgeEl = document.getElementById('dtBadge');
  if (badgeEl) {
    badgeEl.className = `status-badge ${newColor}`;
    badgeEl.textContent = `● ${newColor}`;
  }

  renderLensGrid(updatedLenses);
}

// ── Helpers ───────────────────────────────────────────────────────────────

function formatGrainLabel(val, grain) {
  if (!val) return '—';
  if (grain === 'quarter') {
    if (val.includes('Q')) return val.replace('-', ' ');
    const parts = val.split('-');
    if (parts.length === 2) {
      const year = parts[0];
      const m = parseInt(parts[1], 10);
      const q = Math.ceil(m / 3);
      return `${year} Q${q}`;
    }
  } else if (grain === 'year') {
    return val.split('-')[0];
  } else if (grain === 'month') {
    return formatMonth(val);
  }
  return val;
}

function capitalize(s) {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : '';
}

function lensIsRisk(lenses, key) {
  const l = lenses?.[key];
  return l && (l.status === 'ACT' || l.status === 'CHECK');
}

function trendArrow(trend) {
  if (trend === 'up') return `<span class="trend-arrow up"   title="Increasing">↑</span>`;
  if (trend === 'down') return `<span class="trend-arrow down" title="Decreasing">↓</span>`;
  return `<span class="trend-arrow flat" title="Stable">→</span>`;
}

function marginTrendLabel(trend) {
  if (trend === 'up') return '↑ Improving';
  if (trend === 'down') return '↓ Declining';
  return '→ Stable';
}

function discountTrendLabel(trend) {
  if (trend === 'up') return '↑ Rising';
  if (trend === 'down') return '↓ Easing';
  return '→ Stable';
}

function setTrend(id, trend, label) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = label;
  el.className = `dt-metric-trend ${trend}`;
}

function formatMonth(m) {
  try {
    const [y, mo] = m.split('-');
    const date = new Date(Number(y), Number(mo) - 1, 1);
    return date.toLocaleDateString('en-IN', { month: 'short', year: '2-digit' });
  } catch { return m; }
}

function formatInr(n) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0,
  }).format(n || 0);
}

function formatInrCrore(n) {
  const crore = (n || 0) / 1e7;
  if (crore >= 1) return `₹${crore.toFixed(2)} Cr`;
  const lakh = n / 1e5;
  if (lakh >= 1) return `₹${lakh.toFixed(1)} L`;
  return formatInr(n);
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

function show(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove('hidden');
}

function hide(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('hidden');
}

function showOverlay(visible) {
  const el = document.getElementById('loadingOverlay');
  if (!el) return;
  visible ? el.classList.remove('hidden') : el.classList.add('hidden');
}

function sanitizeId(str) {
  return String(str).replace(/[^a-zA-Z0-9]/g, '_');
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function showError(msg) {
  const list = document.getElementById('divisionList');
  if (list) list.innerHTML = `<div class="loading-state"><p style="color:#fca5a5;">${msg}</p></div>`;
}
