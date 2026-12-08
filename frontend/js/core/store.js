/* Hello 3DNeko Studio — Centralized UI State, Render/SSE Bus & Shared Helpers */

import { api, StudioAPI } from './api.js';
import { applyStaticI18n, translate } from './i18n.js';

export const $ = (id) => document.getElementById(id);

export const ui = {
  serverState: null,
  lang: 'zh',
  mode: 'nodegraph',
  liveAngle: 'front',
  rightTab: 'dispatch',
  pinMode: false,
  showPins: true,
  pendingPin: null,
  focusedTicketId: null,
  pose: 'back',
  shader: 'toon',
  yaw: 205,
  pitch: 10,
  targetYaw: 205,
  targetPitch: 10,
  zoom: 1.0,
  dragging: false,
  lastX: 0,
  lastY: 0,
  dragMoved: false,
  time: 0,
  lastRenderedStage: null,
};

const PRESET_DEFAULT_TITLES = {
  s1: 'S1',
  s2: 'S2',
  s3: 'S3',
  s0_2d: '2D 三视图定型',
  s1_gen: 'AI 3D 建模生成',
  s2_mesh: '几何重拓扑与清理',
  s3_tex: 'UV 烘焙与高清精修',
  s4_qc: '绑骨物理与导出终验',
};

export function isCustomStageTitle(stage) {
  if (!stage) return false;
  const title = String(stage.title || '').trim();
  if (!title) return false;
  const def = PRESET_DEFAULT_TITLES[stage.id];
  if (!def) return true;
  return title !== def;
}

export function getStageDisplayTitle(stage) {
  if (!stage) return '';
  if (isCustomStageTitle(stage)) return stage.title || stage.short || stage.id;
  const stNames = t('stageNames');
  if (stNames && Object.prototype.hasOwnProperty.call(stNames, stage.id) && stNames[stage.id]) {
    return stNames[stage.id];
  }
  return stage.title || stage.short || stage.id;
}

export const t = (key) => translate(ui.lang, key);

export function getStage() {
  return ui.serverState ? ui.serverState.stages[ui.serverState.active_stage] : null;
}

export function getAgent() {
  if (!ui.serverState) return null;
  return ui.serverState.agents.find((a) => a.id === ui.serverState.active_agent) || ui.serverState.agents[0];
}

export function escHtml(str) {
  return String(str == null ? '' : str).replace(/[&<>"']/g, (ch) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
  ));
}

export function badgeCls(status) {
  if (status === 'passed') return 'badge-ok';
  if (status === 'blocked') return 'badge-err';
  if (status === 'pending') return 'badge-warn';
  return '';
}

export function ticketBadgeCls(status) {
  if (status === 'resolved') return 'badge-ok';
  if (status === 'in_progress') return 'badge-warn';
  return '';
}

export function fmtMs(ms) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s (${Math.round(ms)} ms)` : `${ms} ms`;
}

export function toast(msg, isErr = false) {
  const el = $('toast');
  if (!el) return;
  el.textContent = msg;
  el.className = `badge ${isErr ? 'badge-err' : 'badge-ok'}`;
  el.style.justifyContent = 'center';
  el.style.padding = '6px 10px';
  el.style.borderRadius = '8px';
  el.classList.remove('hidden');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add('hidden'), 3400);
}

export function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'dark';
  document.documentElement.setAttribute('data-theme', cur === 'dark' ? 'light' : 'dark');
}

export async function toggleLang() {
  const next = ui.lang === 'zh' ? 'en' : 'zh';
  await StudioAPI.setPreferences({ lang: next });
}

export async function runProbe(btn, textEl) {
  btn.disabled = true;
  if (textEl) textEl.textContent = t('obProbing');
  else btn.textContent = '...';
  try {
    const res = await StudioAPI.probeBlender();
    toast(`Blender v${res.version} (${res.cycles_device})`);
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
    if (textEl) textEl.textContent = t('obProbeBtn');
    else btn.textContent = t('blProbe');
  }
}

export async function runHelloPing(btn, textEl, idleKey) {
  const ag = getAgent();
  btn.disabled = true;
  textEl.textContent = t('obTesting');
  try {
    const res = await StudioAPI.pingAgent({ agent_id: ag.id, message: t('helloPrompt') });
    toast(res.ok ? `${res.agent_name}: ${fmtMs(res.latency_ms)}` : res.reply, !res.ok);
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
    textEl.textContent = t(idleKey);
  }
}

export async function runMcpPing() {
  const res = await StudioAPI.pingAgent({ agent_id: 'mcp_bridge' });
  toast(`${res.agent_name} · ${fmtMs(res.latency_ms)}`);
}

// Render & SSE listener registries
const _renderListeners = [];
const _sseListeners = {};
let _lastFocusedInput = null;

document.addEventListener('focusin', (e) => {
  if (e.target && ['INPUT', 'TEXTAREA'].includes(e.target.tagName) && e.target.id !== 'glossary-search') {
    _lastFocusedInput = e.target;
  }
});

export function onRender(fn) {
  _renderListeners.push(fn);
}

export function onSSE(eventName, fn) {
  if (!_sseListeners[eventName]) _sseListeners[eventName] = [];
  _sseListeners[eventName].push(fn);
}

export function emitSSE(eventName, payload) {
  (_sseListeners[eventName] || []).forEach((fn) => {
    try { fn(payload); } catch (err) { console.error('[Studio SSE]', eventName, err); }
  });
}

export function renderAll() {
  const S = ui.serverState;
  if (!S) return;
  if (ui.lastRenderedStage && !Object.hasOwn(S.stages, ui.lastRenderedStage)) {
    ui.pendingPin = null;
    ui.focusedTicketId = null;
    if ($('pin-note')) $('pin-note').value = '';
    $('pin-composer')?.classList.add('hidden');
  }
  ui.lastRenderedStage = S.active_stage;
  ui.lang = S.lang === 'en' ? 'en' : 'zh';
  applyStaticI18n(ui.lang);

  const showGate = !S.onboarding_completed;
  $('onboarding-view')?.classList.toggle('hidden', !showGate);
  $('studio-view')?.classList.toggle('hidden', showGate);

  const st = getStage();
  for (const fn of _renderListeners) {
    try { fn(S, st); } catch (err) { console.error('[Studio render]', err); }
  }
}

export function getInsertTarget() {
  const pinBox = $('pin-composer');
  if (pinBox && !pinBox.classList.contains('hidden')) return $('pin-note');
  const tBrief = $('ta-brief');
  if (tBrief && !tBrief.closest('.hidden')) return tBrief;
  if (_lastFocusedInput && document.body.contains(_lastFocusedInput) && !_lastFocusedInput.closest('.hidden')) {
    return _lastFocusedInput;
  }
  return $('dispatch-note');
}

// Global compatibility bridge (for modular widgets & DevTools inspection)
export const StudioApp = {
  api,
  StudioAPI,
  toast,
  escHtml,
  t,
  getState: () => ui.serverState,
  getStage,
  getAgent,
  getLang: () => ui.lang,
  getRightTab: () => ui.rightTab,
  getMode: () => ui.mode,
  setMode: (mode) => { ui.mode = mode; renderAll(); },
  switchRightTab: (tab) => { ui.rightTab = tab; renderAll(); },
  refresh: () => renderAll(),
  openPinComposer: () => {},
  getInsertTarget,
  _renderListeners,
  onRender,
  onSSE,
  _emitSSE: emitSSE,
};

window.StudioApp = StudioApp;
