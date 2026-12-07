/* Hello 3DNeko Studio — Frontend Bootstrap Entry (Incremental Module Migration) */

import { StudioAPI } from './core/api.js';
import {
  $,
  StudioApp,
  badgeCls,
  emitSSE,
  escHtml,
  fmtMs,
  getAgent,
  getStage,
  onRender,
  renderAll,
  runHelloPing,
  runMcpPing,
  runProbe,
  t,
  ticketBadgeCls,
  toast,
  toggleLang,
  toggleTheme,
  ui,
} from './core/store.js';
import { playHelloNekoSplash } from './modules/splash.js';
import { initOnboarding } from './modules/onboarding.js';
import { initTopbar } from './modules/topbar.js';
import { initLeftRail } from './modules/left_rail.js';
import { initTurnaround } from './modules/turnaround.js';
import { initModeling } from './modules/modeling.js';
import { initNodeGraph } from './modules/node_graph.js';
import { initViewport, startViewportLoop } from './modules/viewport.js';

// Legacy v0.2 plugins (migrated into frontend/js/modules/ in next commit)
import '/static/glossary.js';
import '/static/monitor.js';

initOnboarding();
initTopbar();
initLeftRail();
initTurnaround();
initModeling();
initNodeGraph();
initViewport();

// Temporary remaining Right Rail renderer (extracted in next commit)
onRender((S, st) => {
  const ag = getAgent();
  const activeModel = (S.active_models && S.active_models[ag.id]) || '';
  const statusNames = t('statusNames');

  // Right Rail
  document.querySelectorAll('.tab').forEach((b) => b.classList.toggle('active', b.dataset.rtab === ui.rightTab));
  $('rpanel-dispatch').classList.toggle('hidden', ui.rightTab !== 'dispatch');
  $('rpanel-gate').classList.toggle('hidden', ui.rightTab !== 'gate');
  $('rpanel-stream').classList.toggle('hidden', ui.rightTab !== 'stream');
  $('rpanel-glossary').classList.toggle('hidden', ui.rightTab !== 'glossary');

  const sbadge = $('stage-status-badge');
  sbadge.textContent = statusNames[st.status] || st.status_text;
  sbadge.className = `badge ${badgeCls(st.status)}`;

  const metricGlossaryMap = {
    'Mesh Faces': 'Quad Topology',
    'Quad Ratio': 'Quad Topology',
    'Non-Manifold': 'Non-Manifold',
    'Render Engine': 'Path Tracing',
    'Texel Density': 'Texel Density',
  };
  $('metrics-grid').innerHTML = st.metrics.map((m) => `
    <div class="metric-cell">
      <div class="between" style="gap:4px">
        <div class="metric-label">${escHtml(m.label)}</div>
        ${metricGlossaryMap[m.label] ? `<button type="button" data-mglos="${escHtml(metricGlossaryMap[m.label])}" class="btn" style="padding:0 5px;font-size:10px;line-height:1.4" title="查看术语说明">?</button>` : ''}
      </div>
      <div class="metric-val mono ${m.ok ? 'ok-text' : 'err-text'}">${escHtml(m.val)}</div>
      <div class="metric-ref mono">${escHtml(m.ref)}</div>
    </div>
  `).join('');
  $('metrics-grid').querySelectorAll('[data-mglos]').forEach((b) => {
    b.addEventListener('click', () => window.StudioApp?.openGlossary?.(b.dataset.mglos || ''));
  });

  const tkStatuses = t('ticketStatuses');
  $('tickets-count').textContent = `${st.tickets.length}`;
  $('tickets-list').innerHTML = st.tickets.length
    ? st.tickets.map((tk) => {
        const tkSt = tk.status || 'open';
        const stLabel = (tkStatuses && Object.prototype.hasOwnProperty.call(tkStatuses, tkSt)) ? tkStatuses[tkSt] : tkSt;
        const resText = String(tk.resolution == null ? '' : tk.resolution).trim();
        const doneStyle = tkSt === 'resolved' ? ';opacity:0.78' : '';
        return `
        <div class="ticket-item ${tk.id === ui.focusedTicketId ? 'focused' : ''}">
          <div class="between">
            <label class="row" style="cursor:pointer;min-width:0">
              <input type="checkbox" data-tchk="${escHtml(tk.id)}" ${tk.checked ? 'checked' : ''} />
              <span class="mono" style="font-size:12px;font-weight:600;overflow:hidden;text-overflow:ellipsis">${escHtml(tk.id)} · ${escHtml(tk.part)}</span>
              <span class="badge ${ticketBadgeCls(tkSt)}" style="font-size:11px;padding:1px 6px">${escHtml(stLabel)}</span>
            </label>
            <div class="row" style="gap:6px">
              <button type="button" data-tfoc="${escHtml(tk.id)}" class="btn" style="padding:2px 7px">${t('locate')}</button>
              <button type="button" data-tdel="${escHtml(tk.id)}" class="btn" style="padding:2px 7px">${t('del')}</button>
            </div>
          </div>
          <div style="font-size:12px;color:var(--fg)${doneStyle}">${escHtml(tk.note)}</div>
          ${resText ? `<div style="font-size:11px;color:var(--success);margin-top:2px">${escHtml(t('ticketResolutionPrefix'))}${escHtml(resText)}</div>` : ''}
          <div class="mono muted-text" style="font-size:12px${doneStyle}">${escHtml(tk.pose)} · (${escHtml(tk.x)}%, ${escHtml(tk.y)}%)</div>
        </div>
      `;
      }).join('')
    : `<div style="font-size:12px;color:var(--fg-secondary);padding:10px;border:1px dashed var(--border);border-radius:8px">${t('noTickets')}</div>`;

  $('tickets-list').querySelectorAll('[data-tchk]').forEach((cb) => {
    cb.addEventListener('change', () => StudioAPI.updateTicket(st.id, cb.dataset.tchk, { checked: cb.checked }));
  });
  $('tickets-list').querySelectorAll('[data-tfoc]').forEach((b) => {
    b.addEventListener('click', () => {
      const tk = st.tickets.find((x) => x.id === b.dataset.tfoc);
      if (!tk) return;
      ui.focusedTicketId = tk.id;
      ui.showPins = true;
      ui.targetYaw = tk.yaw || 0;
      ui.targetPitch = tk.pitch || 10;
      if (['front', 'three_quarter', 'back'].includes(tk.pose)) ui.liveAngle = tk.pose;
      renderAll();
    });
  });
  $('tickets-list').querySelectorAll('[data-tdel]').forEach((b) => {
    b.addEventListener('click', () => StudioAPI.deleteTicket(st.id, b.dataset.tdel));
  });

  const running = (S.active_jobs || []).find((j) => j.status === 'running');
  const cancelBtn = $('btn-cancel-job');
  const runPill = $('running-job-pill');
  if (running) {
    cancelBtn.classList.remove('hidden'); cancelBtn.dataset.jid = running.id;
    runPill.classList.remove('hidden'); runPill.textContent = running.id;
  } else {
    cancelBtn.classList.add('hidden'); runPill.classList.add('hidden');
  }

  const mTag = activeModel ? ` [${activeModel}]` : '';
  $('dispatch-btn-label').textContent = `${t('dispatchPrefix')} ${ag.name}${mTag}`;

  const allOk = st.gate_checks.every((g) => g.ok);
  const gtag = $('gate-tag');
  gtag.textContent = allOk ? t('gateReady') : t('gatePending');
  gtag.className = `badge ${allOk ? 'badge-ok' : 'badge-warn'}`;
  $('gate-list').innerHTML = st.gate_checks.map((g, idx) => `
    <label class="ticket-item" style="flex-direction:row;align-items:flex-start;cursor:pointer">
      <input type="checkbox" data-gidx="${idx}" ${g.ok ? 'checked' : ''} style="margin-top:3px" />
      <span style="font-size:12px;color:var(--fg)">${escHtml(g.text)}</span>
    </label>
  `).join('');
  $('gate-list').querySelectorAll('[data-gidx]').forEach((cb) => {
    cb.addEventListener('change', () => StudioAPI.updateGate({ stage_id: st.id, check_index: Number(cb.dataset.gidx), check_val: cb.checked }));
  });

  $('stream-count').textContent = S.logs.length ? `(${S.logs.length})` : '';
  $('stream-list').innerHTML = S.logs.map((row) => `
    <div class="log-item">
      <div class="between muted-text" style="margin-bottom:2px"><span>[${escHtml(row.tag)}]</span><span>${escHtml(row.ts)}</span></div>
      <div style="color:var(--fg)">${escHtml(row.msg)}</div>
    </div>
  `).join('');
});

// Event bindings
document.querySelectorAll('.tab').forEach((b) => b.addEventListener('click', () => { ui.rightTab = b.dataset.rtab; renderAll(); }));

$('btn-dispatch').addEventListener('click', async () => {
  const mode = document.querySelector('input[name="dmode"]:checked').value;
  try {
    const res = await StudioAPI.dispatchToAgent({
      stage_id: getStage().id,
      agent_id: getAgent().id,
      instruction: $('dispatch-note').value.trim(),
      mode,
    });
    ui.rightTab = 'stream'; renderAll();
    if (res.error) toast(res.error, true); else toast(`${res.job.status}`);
  } catch (e) { toast(e.message, true); }
});

$('btn-copy-pack').addEventListener('click', async () => {
  try {
    const res = await StudioAPI.dispatchToAgent({
      stage_id: getStage().id,
      agent_id: 'manual_pack',
      instruction: $('dispatch-note').value.trim(),
      mode: 'dry_run',
    });
    await navigator.clipboard.writeText(res.prompt || '');
    $('copy-ic-slot').innerHTML = '<svg class="ic ic-sm ic-check ok-text" viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5"/></svg>';
    $('copy-label').textContent = t('copied');
    setTimeout(() => {
      $('copy-ic-slot').innerHTML = '<svg class="ic ic-sm ic-copy" viewBox="0 0 24 24"><rect class="cf" width="14" height="14" x="8" y="8" rx="2"/><path class="cb" d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>';
      $('copy-label').textContent = t('copyPack');
    }, 1800);
  } catch (e) { toast(e.message, true); }
});

$('btn-cancel-job').addEventListener('click', () => {
  const jid = $('btn-cancel-job').dataset.jid;
  if (jid) StudioAPI.cancelJob(jid);
});

$('btn-gate-approve').addEventListener('click', () => StudioAPI.updateGate({ stage_id: getStage().id, decision: 'approve' }));
$('btn-gate-reject').addEventListener('click', () => StudioAPI.updateGate({ stage_id: getStage().id, decision: 'reject' }));
$('btn-gate-rollback').addEventListener('click', () => StudioAPI.updateGate({ stage_id: getStage().id, decision: 'rollback' }));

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
      const runningRender = (ui.serverState.active_jobs || []).some((j) => j.kind === 'blender_preview' && j.status === 'running');
      $('btn-blender-render').disabled = runningRender;
      $('bl-render-text').textContent = runningRender ? t('blRendering') : t('blRenderBtn');
      renderAll();
    },
    render_complete: () => { ui.mode = 'blender_live'; renderAll(); },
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

(async function boot() {
  playHelloNekoSplash(false);
  ui.serverState = await StudioAPI.getState();
  renderAll();
  connectEvents();
  startViewportLoop();
})();
