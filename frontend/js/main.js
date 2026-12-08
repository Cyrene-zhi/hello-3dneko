/* Hello 3DNeko Studio — Modular Frontend Entry Point (Zero-CDN ES Modules) */

import { StudioAPI } from './core/api.js';
import { $, emitSSE, renderAll, t, ui } from './core/store.js';

import { initSplash, playHelloNekoSplash } from './modules/splash.js';
import { initOnboarding } from './modules/onboarding.js';
import { initTopbar } from './modules/topbar.js';
import { initLeftRail } from './modules/left_rail.js';
import { initTurnaround } from './modules/turnaround.js';
import { initModeling } from './modules/modeling.js';
import { initNodeGraph } from './modules/node_graph.js';
import { initViewport, startViewportLoop } from './modules/viewport.js';
import { initRightRail } from './modules/right_rail.js';
import { initMonitor } from './modules/monitor.js';
import { initGlossary } from './modules/glossary.js';

function connectEvents() {
  StudioAPI.connectSSE({
    onOpen: () => {
      $('top-sse-badge').textContent = t('sseOnline');
      $('top-sse-badge').className = 'badge badge-ok';
    },
    onError: () => {
      $('top-sse-badge').textContent = t('sseReconn');
      $('top-sse-badge').className = 'badge badge-warn';
    },
    state: (data) => {
      if (!data) return;
      ui.serverState = data;
      const runningRender = (ui.serverState.active_jobs || []).some(
        (j) => j.kind === 'blender_preview' && j.status === 'running',
      );
      const blBtn = $('btn-blender-render');
      const blTxt = $('bl-render-text');
      if (blBtn) blBtn.disabled = runningRender;
      if (blTxt) blTxt.textContent = runningRender ? t('blRendering') : t('blRenderBtn');
      renderAll();
    },
    render_complete: () => {
      ui.mode = 'blender_live';
      renderAll();
    },
    log: (row) => {
      if (!ui.serverState || !row) return;
      ui.serverState.logs.unshift(row);
      ui.serverState.logs = ui.serverState.logs.slice(0, 80);
      renderAll();
    },
    mcp_activity: (payload) => emitSSE('mcp_activity', payload),
    job: (payload) => emitSSE('job', payload),
    turnaround_ready: (payload) => emitSSE('turnaround_ready', payload),
  });
}

async function boot() {
  initSplash();
  initOnboarding();
  initTopbar();
  initLeftRail();
  initTurnaround();
  initModeling();
  initNodeGraph();
  initViewport();
  initRightRail();
  initMonitor();
  initGlossary();

  playHelloNekoSplash(false);
  ui.serverState = await StudioAPI.getState();
  renderAll();
  connectEvents();
  startViewportLoop();
}

boot();
