/* shared.js — common header/nav renderer for all pages */
const PAGES = [
  { href: '/dashboard.html',     icon: 'fa-gauge-high',          label: 'Vue globale' },
  { href: '/metrics.html',       icon: 'fa-chart-line',          label: 'Métriques' },
  { href: '/agents.html',        icon: 'fa-server',              label: 'Agents' },
  { href: '/anomalies.html',     icon: 'fa-shield-alt',          label: 'Anomalies' },
  { href: '/predictions.html',   icon: 'fa-brain',               label: 'Prédictions' },
  { href: '/alerts.html',        icon: 'fa-triangle-exclamation',label: 'Alertes' },
  { href: '/optimizations.html', icon: 'fa-sliders',             label: 'Optimisations' },
  { href: '/history.html',       icon: 'fa-clock-rotate-left',   label: 'Historique' },
  { href: '/topology.html',      icon: 'fa-network-wired',       label: 'Topologie' },
];

/* ── API helpers ─────────────────────────────────────────────────────────── */
const API = window.location.protocol === 'file:' ? 'http://localhost:8000' : '';

async function apiFetch(path, opts = {}) {
  try {
    const r = await fetch(API + path, opts);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return await r.json();
  } catch (e) {
    console.warn('API error', path, e.message);
    return null;
  }
}

/* ── Health score calculator ─────────────────────────────────────────────── */
function calcHealthScore(m) {
  const lat  = +(m.latency      || m.latency_ms      || 25);
  const loss = +(m.packet_loss  || m.packet_loss_pct || 0);
  const cpu  = +(m.cpu_usage    || 40);
  const latP  = Math.min(40, Math.max(0, (lat  - 30) * 0.3));
  const lossP = Math.min(40, loss * 8);
  const cpuP  = Math.min(20, Math.max(0, (cpu  - 70) * 0.5));
  return Math.round(Math.max(0, Math.min(100, 100 - latP - lossP - cpuP)));
}

function healthLabel(score) {
  if (score >= 80) return { label: 'Excellent', color: '#10b981' };
  if (score >= 60) return { label: 'Normal',    color: '#3b82f6' };
  if (score >= 40) return { label: 'Dégradé',   color: '#f59e0b' };
  return               { label: 'Critique',  color: '#ef4444' };
}

function statusPill(status) {
  const map = {
    online:   ['Actif',       'status-online'],
    warning:  ['Avertissement','status-warning'],
    offline:  ['Hors ligne',  'status-offline'],
    critical: ['Critique',    'status-critical'],
  };
  const [label, cls] = map[status] || ['Inconnu','status-offline'];
  return `<span class="status-pill ${cls}">${label}</span>`;
}

/* ── Algerian cities with lat/lon ────────────────────────────────────────── */
const DZ_CITIES = [
  { id:'alger',       name:'Alger',       lat:36.74, lon:3.06,   region:'Nord' },
  { id:'oran',        name:'Oran',        lat:35.69, lon:-0.64,  region:'Ouest' },
  { id:'constantine', name:'Constantine', lat:36.36, lon:6.61,   region:'Est' },
  { id:'annaba',      name:'Annaba',      lat:36.90, lon:7.76,   region:'Est' },
  { id:'blida',       name:'Blida',       lat:36.47, lon:2.83,   region:'Nord' },
  { id:'setif',       name:'Sétif',       lat:36.19, lon:5.41,   region:'Est' },
  { id:'tizi_ouzou',  name:'Tizi Ouzou',  lat:36.71, lon:4.04,   region:'Nord' },
  { id:'bejaia',      name:'Béjaïa',      lat:36.75, lon:5.08,   region:'Nord' },
  { id:'batna',       name:'Batna',       lat:35.56, lon:6.17,   region:'Est' },
  { id:'tlemcen',     name:'Tlemcen',     lat:34.88, lon:-1.32,  region:'Ouest' },
  { id:'mostaganem',  name:'Mostaganem',  lat:35.93, lon:0.09,   region:'Ouest' },
  { id:'tiaret',      name:'Tiaret',      lat:35.37, lon:1.32,   region:'Ouest' },
  { id:'biskra',      name:'Biskra',      lat:34.85, lon:5.73,   region:'Sud' },
  { id:'ghardaia',    name:'Ghardaïa',    lat:32.49, lon:3.67,   region:'Sud' },
  { id:'ouargla',     name:'Ouargla',     lat:31.95, lon:5.32,   region:'Sud' },
  { id:'adrar',       name:'Adrar',       lat:27.87, lon:-0.29,  region:'Sahara' },
  { id:'jijel',       name:'Jijel',       lat:36.82, lon:5.77,   region:'Est' },
  { id:'skikda',      name:'Skikda',      lat:36.87, lon:6.90,   region:'Est' },
  { id:'souk_ahras',  name:'Souk Ahras',  lat:36.28, lon:7.95,   region:'Est' },
  { id:'tamanrasset', name:'Tamanrasset', lat:22.78, lon:5.52,   region:'Sahara' },
];
