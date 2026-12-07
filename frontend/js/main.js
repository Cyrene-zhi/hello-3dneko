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

// Legacy v0.2 plugins (migrated into frontend/js/modules/ in upcoming commits)
import '/static/glossary.js';
import '/static/monitor.js';
import '/static/turnaround.js';
import '/static/modeling.js';
import '/static/node_graph.js';

function buildOnboardingPrompt(S) {
  const chk = S.onboarding_checks || {};
  const bl = S.blender || {};
  const ag = getAgent();
  if (ui.lang === 'en') {
    return [
      'If you are an AI Agent, please complete the deployment of this Hello 3DNeko Studio:',
      `- Studio URL: ${window.location.origin}  |  MCP Endpoint: ${window.location.origin}/mcp`,
      `- Check 1 [Headless Blender]: ${chk.blender_ok ? `PASS (v${bl.version}, ${bl.cycles_device})` : 'INCOMPLETE — ensure Blender 4.x/5.x is installed and HELLO_3DNEKO_BLENDER_EXE is exported, then call POST /api/blender/probe.'}`,
      `- Check 2 [Agent / MCP Handshake]: ${chk.agent_ok ? `PASS (${S.last_handshake.agent_name}, ${fmtMs(S.last_handshake.latency_ms)})` : 'INCOMPLETE — select an installed CLI (codex/claude/gemini) or connect via MCP (python run_pipeline.py studio-mcp), then verify POST /api/agents/ping.'}`,
      `- Active Agent: ${ag.name} (${ag.protocol})  |  Selected Model: ${(S.active_models && S.active_models[ag.id]) || 'default'}`,
      'Once both checks return PASS, the Studio unlocks automatically.',
    ].join('\n');
  }
  return [
    '如果你是 AI Agent，请协助用户完成此 Hello 3DNeko Studio 的本地部署与联调：',
    `- Studio 地址：${window.location.origin}  |  MCP 端点：${window.location.origin}/mcp`,
    `- 检验 1 [无头 Blender]：${chk.blender_ok ? `已通过（v${bl.version} · ${bl.cycles_device}）` : '未通过 — 请确认本机已安装 Blender 4.x/5.x 并设置环境变量 HELLO_3DNEKO_BLENDER_EXE，然后调用 POST /api/blender/probe 验证。'}`,
    `- 检验 2 [Agent / MCP 握手]：${chk.agent_ok ? `已通过（${S.last_handshake.agent_name} · ${fmtMs(S.last_handshake.latency_ms)}）` : '未通过 — 请确认已安装可用 CLI（codex / claude / gemini）或通过 MCP 接入（python run_pipeline.py studio-mcp），并完成 POST /api/agents/ping 握手。'}`,
    `- 当前选中 Agent：${ag.name}（${ag.protocol}） |  当前模型：${(S.active_models && S.active_models[ag.id]) || '默认配置'}`,
    '两项检验全部亮绿灯后，点击「进入工作台」即可解锁使用。',
  ].join('\n');
}

function resolveModelMeta(modelId) {
  const id = String(modelId || '').toLowerCase();
  if (!id) return { num: '00', sym: 'Auto', rgb: '90, 148, 248', fam: 'Default' };
  const verMatch = id.match(/(\d+(?:[.-]\d+)?)/);
  const ver = verMatch ? verMatch[1].replace('-', '.') : 'ID';
  if (id.includes('hydrogen')) return { num: '01', sym: 'H', rgb: '56, 189, 248', fam: 'Gemini 4' };
  if (id.includes('carbon')) return { num: '06', sym: 'C', rgb: '90, 148, 248', fam: 'Gemini 4' };
  if (id.includes('neon')) return { num: '10', sym: 'Ne', rgb: '236, 126, 82', fam: 'Gemini 4' };
  if (id.includes('argon')) return { num: '18', sym: 'Ar', rgb: '150, 116, 246', fam: 'Gemini 4' };
  if (id.includes('flash') && id.includes('gemini')) return { num: ver, sym: 'Fl', rgb: '56, 189, 248', fam: 'Gemini Flash' };
  if (id.includes('sol')) return { num: ver, sym: 'Sol', rgb: '56, 189, 248', fam: 'GPT-6' };
  if (id.includes('astra')) return { num: ver, sym: 'Ast', rgb: '90, 148, 248', fam: 'GPT-6' };
  if (id.includes('terra')) return { num: ver, sym: 'Ter', rgb: '236, 126, 82', fam: 'GPT-6' };
  if (id.includes('luna')) return { num: ver, sym: 'Lun', rgb: '150, 116, 246', fam: 'GPT-6' };
  if (id.includes('opus')) return { num: ver, sym: 'Op', rgb: '224, 138, 91', fam: 'Claude' };
  if (id.includes('sonnet')) return { num: ver, sym: 'So', rgb: '236, 126, 82', fam: 'Claude' };
  if (id.includes('haiku')) return { num: ver, sym: 'Ha', rgb: '56, 189, 248', fam: 'Claude' };
  if (id.includes('fable')) return { num: ver, sym: 'Fa', rgb: '150, 116, 246', fam: 'Claude' };
  if (id.includes('deepseek')) return { num: ver, sym: 'DS', rgb: '52, 211, 153', fam: 'DeepSeek' };
  return { num: ver, sym: id.slice(0, 3).toUpperCase(), rgb: '150, 116, 246', fam: 'Custom' };
}

const EFFORT_LEVELS = [
  { id: '', zh: '自动', en: 'Auto' },
  { id: 'low', zh: '低思考', en: 'Low' },
  { id: 'medium', zh: '中思考', en: 'Medium' },
  { id: 'high', zh: '高思考', en: 'High' },
  { id: 'xhigh', zh: '极高', en: 'Max' },
];

function effortLabel(val) {
  const found = EFFORT_LEVELS.find((e) => e.id === (val || '')) || EFFORT_LEVELS[0];
  return ui.lang === 'en' ? found.en : found.zh;
}

function renderPrismModelPicker(mountEl, ag, activeModel, activeEffort) {
  if (!mountEl || !ag) return;
  const meta = resolveModelMeta(activeModel);
  const probed = Array.isArray(ag.probed_models) ? ag.probed_models.filter(Boolean) : [];
  const probedSet = new Set(probed);
  const rawModels = (Array.isArray(ag.models) ? ag.models : []).filter(Boolean);
  const deduped = [];
  for (const m of ['', ...probed, ...rawModels]) {
    if (!deduped.includes(m)) deduped.push(m);
  }
  if (activeModel && !deduped.includes(activeModel)) deduped.push(activeModel);
  const shown = deduped.slice(0, 14);

  const effIdx = Math.max(0, EFFORT_LEVELS.findIndex((e) => e.id === (activeEffort || '')));
  const effTitle = ui.lang === 'en' ? 'Thinking Effort' : '思考强度';
  const modelTitle = ui.lang === 'en' ? 'Model' : '模型选择';
  const customPh = ui.lang === 'en' ? 'Custom model ID...' : '自定义模型 ID...';
  const probeLbl = t('probeModelsBtn');
  const structKey = `${ag.id}|${ui.lang}|${shown.join(',')}`;

  if (mountEl.dataset.structKey === structKey && mountEl.querySelector('.effort-slider')) {
    const panel = mountEl.querySelector('.prism-panel');
    if (panel) panel.style.setProperty('--prism-rgb', meta.rgb);
    const activeNameEl = mountEl.querySelector('.prism-active-name');
    if (activeNameEl) activeNameEl.textContent = activeModel || t('modelDefault');
    const activeEffPill = mountEl.querySelector('.prism-active-eff');
    if (activeEffPill) activeEffPill.textContent = `${effTitle}: ${effortLabel(activeEffort)}`;
    mountEl.querySelectorAll('[data-pm]').forEach((b) => {
      b.classList.toggle('is-selected', (b.dataset.pm || '') === (activeModel || ''));
    });
    const sl = mountEl.querySelector('.effort-slider');
    if (sl && document.activeElement !== sl) sl.value = String(effIdx);
    const vb = mountEl.querySelector('.effort-val-badge');
    if (vb) vb.textContent = effortLabel(activeEffort);
    mountEl.querySelectorAll('.effort-tick-btn').forEach((tb, idx) => tb.classList.toggle('is-active', idx === effIdx));
    return;
  }
  mountEl.dataset.structKey = structKey;

  mountEl.innerHTML = `
    <div class="prism-panel" style="--prism-rgb:${meta.rgb};">
      <div class="prism-top-row">
        <div class="row" style="gap:6px;min-width:0">
          <span class="frame-tag">${modelTitle}</span>
          <span class="mono prism-active-name" style="font-size:12px;font-weight:700;color:var(--fg)">${escHtml(activeModel || t('modelDefault'))}</span>
          <span class="badge mono prism-active-eff" style="font-size:10px;padding:1px 6px">${escHtml(effTitle)}: ${escHtml(effortLabel(activeEffort))}</span>
        </div>
        <div class="row" style="gap:6px">
          <div class="prism-custom-inline">
            <input type="text" class="input mono prism-custom-input" placeholder="${customPh}" />
            <button type="button" class="btn prism-custom-apply" style="padding:4px 8px;font-size:11px">${ui.lang === 'en' ? 'Apply' : '应用'}</button>
          </div>
          <button type="button" class="btn prism-probe-btn" style="padding:4px 8px;font-size:11px" title="${probeLbl}">
            <svg class="ic ic-sm ic-rot" viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/></svg>
            <span>${ui.lang === 'en' ? 'Probe' : '刷新'}</span>
          </button>
        </div>
      </div>

      <div class="model-strip-row">
        <div class="model-strip">
          ${shown.map((m) => {
            const tm = resolveModelMeta(m);
            const sel = (m === (activeModel || ''));
            const isProbed = m && probedSet.has(m);
            const label = m || (ui.lang === 'en' ? 'Default (Local)' : '本地默认');
            return `
              <button type="button" data-pm="${escHtml(m)}" class="model-chip ${sel ? 'is-selected' : ''}" style="--tile-rgb:${tm.rgb};" title="${escHtml(label)}">
                <span class="model-chip-dot"></span>
                <span>${escHtml(label)}</span>
                ${isProbed ? '<span class="prism-probed-dot" title="Detected on host"></span>' : ''}
              </button>
            `;
          }).join('')}
        </div>
      </div>

      <div class="effort-inline">
        <span class="frame-tag">${effTitle}</span>
        <div class="effort-slider-col">
          <input type="range" class="effort-slider" min="0" max="${EFFORT_LEVELS.length - 1}" step="1" value="${effIdx}" aria-label="${effTitle}" />
          <div class="effort-ticks">
            ${EFFORT_LEVELS.map((lv, i) => `
              <button type="button" data-pe="${lv.id}" class="effort-tick-btn ${i === effIdx ? 'is-active' : ''}">${ui.lang === 'en' ? lv.en : lv.zh}</button>
            `).join('')}
          </div>
        </div>
        <span class="badge mono effort-val-badge" style="font-size:11px;min-width:56px;justify-content:center">${escHtml(effortLabel(activeEffort))}</span>
      </div>
    </div>
  `;

  mountEl.querySelectorAll('[data-pm]').forEach((b) => {
    b.addEventListener('click', () => StudioAPI.setPreferences({ agent_id: ag.id, model: b.dataset.pm }));
  });
  const slider = mountEl.querySelector('.effort-slider');
  const valBadge = mountEl.querySelector('.effort-val-badge');
  if (slider) {
    slider.addEventListener('input', () => {
      const lv = EFFORT_LEVELS[Number(slider.value)] || EFFORT_LEVELS[0];
      if (valBadge) valBadge.textContent = ui.lang === 'en' ? lv.en : lv.zh;
      mountEl.querySelectorAll('.effort-tick-btn').forEach((tb, idx) => tb.classList.toggle('is-active', idx === Number(slider.value)));
    });
    slider.addEventListener('change', () => {
      const lv = EFFORT_LEVELS[Number(slider.value)] || EFFORT_LEVELS[0];
      StudioAPI.setPreferences({ agent_id: ag.id, effort: lv.id });
    });
  }
  mountEl.querySelectorAll('[data-pe]').forEach((b) => {
    b.addEventListener('click', () => StudioAPI.setPreferences({ agent_id: ag.id, effort: b.dataset.pe }));
  });
  const cInput = mountEl.querySelector('.prism-custom-input');
  const applyCustom = () => {
    const val = cInput.value.trim();
    if (!val) return;
    StudioAPI.setPreferences({ agent_id: ag.id, model: val });
  };
  mountEl.querySelector('.prism-custom-apply').addEventListener('click', applyCustom);
  cInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') applyCustom(); });
  mountEl.querySelector('.prism-probe-btn').addEventListener('click', async () => {
    try {
      const res = await StudioAPI.probeModels();
      ui.serverState = res.state;
      renderAll();
      const total = Object.values(res.probed || {}).reduce((acc, arr) => acc + (arr ? arr.length : 0), 0);
      toast(ui.lang === 'en' ? `Probed ${total} local models` : `已探针发现 ${total} 个本机配置模型`);
    } catch (e) { toast(e.message, true); }
  });
}

function playHelloNekoSplash(force = false) {
  if (!force && sessionStorage.getItem('hello_3dneko_splashed') === '1') return;
  sessionStorage.setItem('hello_3dneko_splashed', '1');
  const el = $('splash-screen');
  if (!el) return;
  el.classList.remove('hidden', 'leaving');
  el.querySelectorAll('.splash-wordmark, .splash-sub, .splash-skip').forEach((node) => {
    node.style.animation = 'none';
    void node.offsetWidth;
    node.style.animation = '';
  });
  clearTimeout(playHelloNekoSplash._t1);
  clearTimeout(playHelloNekoSplash._t2);
  const dismiss = () => {
    clearTimeout(playHelloNekoSplash._t1);
    el.classList.add('leaving');
    playHelloNekoSplash._t2 = setTimeout(() => el.classList.add('hidden'), 520);
  };
  el.onclick = dismiss;
  playHelloNekoSplash._t1 = setTimeout(dismiss, 1650);
}

function renderPins() {
  const st = getStage();
  if (!st) return;
  const drawInto = (container) => {
    if (!container) return;
    if (!ui.showPins) { container.innerHTML = ''; return; }
    let html = st.tickets.map((tk, idx) => `
      <div style="position:absolute;left:${escHtml(tk.x)}%;top:${escHtml(tk.y)}%;transform:translate(-50%,-50%)">
        ${tk.id === ui.focusedTicketId ? '<span class="pin-ripple" style="position:absolute;left:50%;top:50%;width:26px;height:26px;border-radius:999px;border:2px solid var(--primary);pointer-events:none"></span>' : ''}
        <button type="button" data-pinid="${escHtml(tk.id)}" class="pin-dot-btn ${tk.id === ui.focusedTicketId ? 'focused' : ''}" title="${escHtml(tk.part)}: ${escHtml(tk.note)}">${idx + 1}</button>
      </div>
    `).join('');
    if (ui.pendingPin) {
      html += `<div style="position:absolute;left:${ui.pendingPin.x}%;top:${ui.pendingPin.y}%;transform:translate(-50%,-50%);width:26px;height:26px;border-radius:999px;background:var(--primary);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;border:2px solid var(--bg)">+</div>`;
    }
    container.innerHTML = html;
    container.querySelectorAll('[data-pinid]').forEach((b) => {
      b.addEventListener('click', (e) => { e.stopPropagation(); ui.focusedTicketId = b.dataset.pinid; renderAll(); });
    });
  };
  drawInto($('live-pins-layer'));
  drawInto($('v3d-pins-layer'));
  drawInto($('ta-pins-layer'));
}

function render3DChrome() {
  const poses = ui.lang === 'en'
    ? [['rest', 'Rest'], ['arms_up', 'Arms Up'], ['twist', 'Twist'], ['back', 'Back']]
    : [['rest', '静止'], ['arms_up', '举手'], ['twist', '转身'], ['back', '背面']];
  $('pose-pills').innerHTML = poses.map(([id, label]) => `<button type="button" data-p="${id}" class="btn ${ui.pose === id ? 'btn-active' : ''}">${label}</button>`).join('');
  $('pose-pills').querySelectorAll('[data-p]').forEach((b) => {
    b.addEventListener('click', () => {
      ui.pose = b.dataset.p;
      ui.targetYaw = ui.pose === 'back' ? 200 : (ui.pose === 'arms_up' ? -16 : 20);
      render3DChrome();
    });
  });

  const shaders = ui.lang === 'en'
    ? [['toon', 'Toon'], ['wire', 'Quad Wire'], ['heat', 'Heatmap']]
    : [['toon', '赛璐璐'], ['wire', '四边面线框'], ['heat', '穿插热区']];
  $('shader-pills').innerHTML = shaders.map(([id, label]) => `<button type="button" data-s="${id}" class="btn ${ui.shader === id ? 'btn-active' : ''}">${label}</button>`).join('');
  $('shader-pills').querySelectorAll('[data-s]').forEach((b) => {
    b.addEventListener('click', () => { ui.shader = b.dataset.s; render3DChrome(); });
  });
}

function project3D(p, yawR, pitchR, cx, cy, sc) {
  const cyw = Math.cos(yawR), syw = Math.sin(yawR), cp = Math.cos(pitchR), sp = Math.sin(pitchR);
  const x1 = p[0] * cyw - p[2] * syw, z1 = p[0] * syw + p[2] * cyw;
  const y2 = p[1] * cp - z1 * sp, z2 = p[1] * sp + z1 * cp;
  const f = (sc * 2.5) / Math.max(0.6, 3.1 - z2);
  return { x: cx + x1 * f, y: cy - y2 * f, z: z2 };
}

function draw3D() {
  if (ui.mode !== 'viewport3d' || !ui.serverState || !ui.serverState.onboarding_completed) return;
  const canvas = $('v3d-canvas');
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  if (rect.width < 10 || rect.height < 10) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(rect.width * dpr) || canvas.height !== Math.round(rect.height * dpr)) {
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);
  ui.yaw += (ui.targetYaw - ui.yaw) * 0.14;
  ui.pitch += (ui.targetPitch - ui.pitch) * 0.14;
  $('hud-cam').textContent = `Orbit: ${Math.round(((ui.yaw % 360) + 360) % 360)}° / ${Math.round(ui.pitch)}° · Zoom: ${ui.zoom.toFixed(2)}×`;

  const cx = rect.width * 0.5, cy = rect.height * 0.54;
  const sc = Math.min(rect.width, rect.height) * 0.39 * ui.zoom;
  const yr = (ui.yaw * Math.PI) / 180, pr = (ui.pitch * Math.PI) / 180;
  ctx.strokeStyle = 'rgba(148,163,184,0.22)'; ctx.lineWidth = 1;
  for (let i = -3; i <= 3; i++) {
    const a = project3D([i * 0.25, -0.78, -0.75], yr, pr, cx, cy, sc);
    const b = project3D([i * 0.25, -0.78, 0.75], yr, pr, cx, cy, sc);
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
    const c = project3D([-0.75, -0.78, i * 0.25], yr, pr, cx, cy, sc);
    const d = project3D([0.75, -0.78, i * 0.25], yr, pr, cx, cy, sc);
    ctx.beginPath(); ctx.moveTo(c.x, c.y); ctx.lineTo(d.x, d.y); ctx.stroke();
  }
  const quads = [];
  const addLathe = (prof, col, heatVal) => {
    const segs = 18, rings = [];
    for (const [y, rx, rz, pl] of prof) {
      const ring = [];
      for (let s = 0; s < segs; s++) {
        const a = (s / segs) * Math.PI * 2;
        const w = pl ? 1 + pl * Math.sin(a * 8) : 1;
        ring.push([Math.sin(a) * rx * w, y, Math.cos(a) * rz * w]);
      }
      rings.push(ring);
    }
    for (let r = 0; r < rings.length - 1; r++) {
      for (let s = 0; s < segs; s++) {
        const s2 = (s + 1) % segs;
        quads.push({ v: [rings[r][s], rings[r][s2], rings[r + 1][s2], rings[r + 1][s]], col, heat: heatVal });
      }
    }
  };
  addLathe([[0.94, 0.05, 0.05], [0.85, 0.14, 0.15], [0.72, 0.10, 0.11]], [235, 222, 218], 0.1);
  addLathe([[0.64, 0.14, 0.11], [0.24, 0.13, 0.11], [-0.46, 0.40, 0.33, 0.12]], [154, 134, 214], 0.25);
  addLathe([[0.38, 0.17, 0.14], [0.14, 0.18, 0.15]], [102, 96, 206], 0.55);
  addLathe([[0.66, 0.25, 0.21], [-0.26, 0.43, 0.35, 0.05]], [222, 226, 240], 0.85);
  const projected = quads.map((q) => {
    const pv = q.v.map((p) => project3D(p, yr, pr, cx, cy, sc));
    return { pv, z: (pv[0].z + pv[1].z + pv[2].z + pv[3].z) * 0.25, col: q.col, heat: q.heat };
  }).sort((a, b) => a.z - b.z);
  for (const f of projected) {
    ctx.beginPath(); ctx.moveTo(f.pv[0].x, f.pv[0].y); ctx.lineTo(f.pv[1].x, f.pv[1].y); ctx.lineTo(f.pv[2].x, f.pv[2].y); ctx.lineTo(f.pv[3].x, f.pv[3].y); ctx.closePath();
    if (ui.shader === 'wire') { ctx.fillStyle = 'rgba(91,105,245,0.08)'; ctx.fill(); ctx.strokeStyle = '#6d7af7'; ctx.lineWidth = 0.85; ctx.stroke(); }
    else if (ui.shader === 'heat') { ctx.fillStyle = `rgb(${Math.round(50 + f.heat * 195)},${Math.round(180 - f.heat * 110)},${Math.round(150 - f.heat * 100)})`; ctx.fill(); ctx.strokeStyle = 'rgba(0,0,0,0.22)'; ctx.stroke(); }
    else { ctx.fillStyle = `rgb(${f.col[0]},${f.col[1]},${f.col[2]})`; ctx.fill(); ctx.strokeStyle = 'rgba(15,23,42,0.18)'; ctx.stroke(); }
  }
}

function loop() {
  ui.time += 0.02;
  draw3D();
  requestAnimationFrame(loop);
}

function openPinComposer(x, y, pose) {
  ui.pendingPin = { x, y, pose };
  $('pin-coord-text').textContent = `${pose} · (${x}%, ${y}%)`;
  $('pin-composer').classList.remove('hidden');
  renderPins();
  $('pin-note').focus();
}
StudioApp.openPinComposer = openPinComposer;

// Temporary combined renderer (split into per-module files in upcoming commits)
onRender((S, st) => {
  const ag = getAgent();
  const chk = S.onboarding_checks || { blender_ok: false, agent_ok: false, ready: false };
  const activeModel = (S.active_models && S.active_models[ag.id]) || '';
  const activeEffort = (S.active_efforts && S.active_efforts[ag.id]) || '';

  // Onboarding
  const passCount = (chk.blender_ok ? 1 : 0) + (chk.agent_ok ? 1 : 0);
  $('ob-gate-summary').textContent = `${passCount} / 2 ${ui.lang === 'en' ? 'Passed' : '通过'}`;
  $('ob-gate-summary').className = `badge mono ${chk.ready ? 'badge-ok' : 'badge-warn'}`;
  $('ob-agent-instructions').textContent = buildOnboardingPrompt(S);

  const bl = S.blender || {};
  $('ob-card-blender').classList.toggle('ok', chk.blender_ok);
  $('ob-chk1-badge').textContent = chk.blender_ok ? t('obPassed') : t('obUnchecked');
  $('ob-chk1-badge').className = `badge ${chk.blender_ok ? 'badge-ok' : 'badge-warn'}`;
  $('ob-bl-exe').textContent = bl.executable_label || '-';
  const blVerDisplay = bl.probed
    ? `v${bl.version} · ${bl.cycles_device}`
    : (bl.version === 'pending_probe' ? t('blPendingProbe') : (bl.version || '-'));
  $('ob-bl-ver').textContent = blVerDisplay;

  $('ob-card-agent').classList.toggle('ok', chk.agent_ok);
  const hs = S.last_handshake;
  $('ob-chk2-badge').textContent = chk.agent_ok ? `${t('obPassed')} · ${fmtMs(hs.latency_ms)}` : t('obNotHandshaked');
  $('ob-chk2-badge').className = `badge mono ${chk.agent_ok ? 'badge-ok' : 'badge-warn'}`;

  $('ob-agent-select').innerHTML = S.agents.map((a) => `
    <option value="${a.id}">${a.name} (${a.available ? t('avail') : t('unavail')})</option>
  `).join('');
  $('ob-agent-select').value = ag.id;
  renderPrismModelPicker($('ob-prism-mount'), ag, activeModel, activeEffort);

  if (hs) {
    $('ob-hs-reply').classList.remove('hidden');
    $('ob-hs-reply').textContent = `[${hs.agent_name} · ${fmtMs(hs.latency_ms)}] ${hs.reply}`;
  } else {
    $('ob-hs-reply').classList.add('hidden');
  }

  $('ob-btn-enter').disabled = !chk.ready;
  $('ob-btn-enter-text').textContent = chk.ready ? t('obEnterReady') : t('obEnterLocked');
  $('ob-lock-hint').textContent = chk.ready ? t('obLockHintReady') : t('obLockHintLocked');

  // Topbar & Agent Drawer
  const blBadge = $('top-blender-badge');
  blBadge.textContent = bl.available
    ? `Blender: ${bl.probed ? 'v' + bl.version + ' · ' + bl.cycles_device : bl.executable_label}`
    : 'Blender Missing';
  blBadge.className = `badge ${bl.available ? 'badge-ok' : 'badge-err'}`;
  $('bl-exe').textContent = bl.executable_label || '-';
  $('bl-ver').textContent = bl.version === 'pending_probe' ? t('blPendingProbe') : (bl.version || '-');
  $('bl-dev').textContent = bl.cycles_device || '-';

  const stNames = t('stageNames');
  const statusNames = t('statusNames');

  const stepperEl = $('stage-stepper');
  const stageList = Object.values(S.stages);
  const stepKey = stageList.map((s) => `${s.id}:${s.short}`).join('|');
  if (stepperEl.dataset.stepKey !== stepKey) {
    stepperEl.dataset.stepKey = stepKey;
    stepperEl.innerHTML = stageList.map((s) => `
      <button type="button" data-st="${s.id}" class="step-btn ${s.id === S.active_stage ? 'active' : ''}">
        <span class="mono">${s.short}</span>
      </button>
    `).join('');
    stepperEl.querySelectorAll('[data-st]').forEach((b) => {
      b.addEventListener('click', () => StudioAPI.selectStage(b.dataset.st));
    });
  } else {
    stepperEl.querySelectorAll('[data-st]').forEach((b) => {
      b.classList.toggle('active', b.dataset.st === S.active_stage);
    });
  }

  $('dock-active-name').textContent = ag.name;
  $('dock-model-pill').textContent = activeModel || 'default';
  $('dock-effort-pill').textContent = effortLabel(activeEffort);
  const dState = $('dock-active-state');
  dState.textContent = ag.available ? (ag.kind === 'mcp' ? t('mcpOnline') : t('ready')) : t('notInstalled');
  dState.className = `badge ${ag.available ? 'badge-ok' : 'badge-warn'}`;

  renderPrismModelPicker($('dr-prism-mount'), ag, activeModel, activeEffort);

  const pill = $('handshake-pill');
  const rbar = $('handshake-reply-bar');
  if (hs) {
    const msStr = fmtMs(hs.latency_ms);
    pill.textContent = `${hs.ok ? t('hsOk') : t('hsFail')} · ${msStr}`;
    pill.className = `badge mono ${hs.ok ? 'badge-ok' : 'badge-err'}`;
    rbar.classList.remove('hidden');
    $('handshake-reply-who').textContent = `[${hs.agent_name}]`;
    $('handshake-reply-text').textContent = hs.reply || '';
    $('handshake-reply-ms').textContent = msStr;
    $('handshake-reply-ms').className = `badge mono ${hs.ok ? 'badge-ok' : 'badge-err'}`;
  } else {
    pill.textContent = t('hsPending');
    pill.className = 'badge mono';
    rbar.classList.add('hidden');
  }

  $('agent-cards').innerHTML = S.agents.map((a) => `
    <div data-ag="${escHtml(a.id)}" role="button" tabindex="0" class="agent-card ${a.id === S.active_agent ? 'selected' : ''}" title="${escHtml(a.protocol + ' · ' + a.desc)}">
      <span class="agent-dot ${a.available ? 'ok' : ''}"></span>
      <span class="agent-card-name">${escHtml(a.name)}</span>
      <span class="mono muted-text" style="font-size:10px">${escHtml(a.resolved_label || a.endpoint || a.protocol)}</span>
      ${!a.builtin ? `<button type="button" data-del-ag="${escHtml(a.id)}" class="btn" style="padding:1px 5px;font-size:10px">${t('del')}</button>` : ''}
    </div>
  `).join('');
  $('agent-cards').querySelectorAll('.agent-card').forEach((card) => {
    card.addEventListener('click', (e) => {
      if (e.target.closest('[data-del-ag]')) return;
      StudioAPI.selectAgent(card.dataset.ag);
    });
  });
  $('agent-cards').querySelectorAll('[data-del-ag]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      StudioAPI.deleteCustomAgent(btn.dataset.delAg);
    });
  });

  // Left Rail
  const stCountEl = $('left-stages-count');
  if (stCountEl) stCountEl.textContent = String(Object.keys(S.stages).length);
  $('left-stages').innerHTML = Object.values(S.stages).map((s) => {
    const dotCls = (s.status === 'passed' || s.status === 'done') ? 'ok' : (s.status === 'blocked' || s.status === 'review' ? 'warn' : 'idle');
    const stTxt = statusNames[s.status] || s.status_text;
    const stLabel = (stNames && stNames[s.id]) ? stNames[s.id] : (s.label || '');
    return `
    <button type="button" data-lst="${s.id}" class="stage-row-btn ${s.id === S.active_stage ? 'active' : ''}">
      <span class="stage-row-left">
        <span class="stage-dot ${dotCls}"></span>
        <span class="stage-row-code mono">${escHtml(s.short)}</span>
        ${stLabel ? `<span class="stage-row-label">${escHtml(stLabel)}</span>` : ''}
      </span>
      <span class="stage-row-status ${dotCls}">${escHtml(stTxt)}</span>
    </button>`;
  }).join('');
  $('left-stages').querySelectorAll('[data-lst]').forEach((b) => {
    b.addEventListener('click', () => StudioAPI.selectStage(b.dataset.lst));
  });

  $('left-snap-tag').textContent = st.short;
  $('left-snaps').innerHTML = st.snapshots.length
    ? st.snapshots.map((sn) => `
      <div class="list-item ${sn.active ? 'active' : ''}" style="cursor:default">
        <div class="between" style="width:100%">
          <span class="mono" style="font-size:12px;overflow:hidden;text-overflow:ellipsis">${escHtml(sn.name)}</span>
          ${sn.active ? `<span class="badge badge-ok">${t('current')}</span>` : ''}
        </div>
        <span style="font-size:12px;color:var(--fg-secondary)">${escHtml(sn.meta)}</span>
      </div>
    `).join('')
    : `<div class="left-empty-hint">${S.lang === 'en' ? 'No snapshots yet — saved after render or approval' : '暂无快照 · 实拍或验收后自动存档'}</div>`;

  // Center Viewport
  document.querySelectorAll('.mode-btn').forEach((b) => b.classList.toggle('btn-primary', b.dataset.mode === ui.mode));
  $('panel-blender-live').classList.toggle('hidden', ui.mode !== 'blender_live');
  $('panel-viewport3d').classList.toggle('hidden', ui.mode !== 'viewport3d');
  $('btn-pin-mode').classList.toggle('btn-active', ui.pinMode);
  $('pin-mode-label').textContent = ui.pinMode ? t('pinOn') : t('pinOff');
  $('btn-pins-vis').textContent = ui.showPins ? t('hidePins') : t('showPins');

  const lr = st.latest_render;
  if (lr && lr.urls) {
    $('live-empty').classList.add('hidden');
    const img = $('live-img');
    img.classList.remove('hidden');
    img.src = lr.urls[ui.liveAngle] || lr.urls.front || '';
    const sum = lr.summary || {};
    $('live-render-meta').textContent = `${lr.source} · ${sum.face_count || 0} faces (${sum.quad_pct || 0}% Quads) · Blender ${lr.blender_version} (${lr.cycles_device}) · ${lr.elapsed_seconds}s`;
  } else {
    $('live-empty').classList.remove('hidden');
    $('live-img').classList.add('hidden');
    $('live-render-meta').textContent = t('noRenderYet');
  }
  document.querySelectorAll('.ang-btn').forEach((b) => b.classList.toggle('btn-active', b.dataset.ang === ui.liveAngle));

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

  renderPins();
  render3DChrome();
});

// Event bindings
$('ob-btn-replay').addEventListener('click', () => playHelloNekoSplash(true));
$('ob-btn-theme').addEventListener('click', toggleTheme);
$('btn-theme').addEventListener('click', toggleTheme);
$('ob-btn-lang').addEventListener('click', toggleLang);
$('btn-lang').addEventListener('click', toggleLang);

$('ob-btn-copy-guide').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText($('ob-agent-instructions').textContent); } catch {}
  $('ob-copy-guide-text').textContent = t('obCopied');
  setTimeout(() => { $('ob-copy-guide-text').textContent = t('obCopyGuide'); }, 1800);
});
$('ob-btn-probe').addEventListener('click', () => runProbe($('ob-btn-probe'), $('ob-btn-probe-text')));
$('ob-agent-select').addEventListener('change', (e) => StudioAPI.selectAgent(e.target.value));
$('ob-btn-hello').addEventListener('click', () => runHelloPing($('ob-btn-hello'), $('ob-btn-hello-text'), 'obHelloBtn'));
$('ob-btn-mcp').addEventListener('click', runMcpPing);
$('ob-btn-enter').addEventListener('click', async () => {
  try { await StudioAPI.completeOnboarding(); } catch (e) { alert(e.message); }
});
$('btn-open-setup').addEventListener('click', () => StudioAPI.resetOnboarding());

const closeAgentDrawer = () => {
  $('agent-drawer').classList.add('hidden');
  $('btn-agent-dock').classList.remove('is-open');
  $('btn-agent-dock').setAttribute('aria-expanded', 'false');
};
$('btn-agent-dock').addEventListener('click', () => {
  const d = $('agent-drawer');
  const open = d.classList.toggle('hidden') === false;
  $('btn-agent-dock').classList.toggle('is-open', open);
  $('btn-agent-dock').setAttribute('aria-expanded', String(open));
});
$('btn-close-agent-drawer')?.addEventListener('click', closeAgentDrawer);
document.addEventListener('click', (e) => {
  const d = $('agent-drawer');
  if (!d || d.classList.contains('hidden')) return;
  if (e.target.closest('#agent-drawer') || e.target.closest('#btn-agent-dock')) return;
  closeAgentDrawer();
});

$('btn-toggle-add-agent').addEventListener('click', () => { $('custom-agent-form').classList.toggle('hidden'); $('ca-name').focus(); });
$('btn-ca-cancel').addEventListener('click', () => $('custom-agent-form').classList.add('hidden'));
$('btn-ca-save').addEventListener('click', async () => {
  try {
    await StudioAPI.upsertCustomAgent({
      name: $('ca-name').value.trim(),
      kind: $('ca-kind').value,
      command: $('ca-cmd').value.trim(),
      desc: $('ca-desc').value.trim(),
    });
    $('ca-name').value = ''; $('ca-cmd').value = ''; $('ca-desc').value = '';
    $('custom-agent-form').classList.add('hidden');
    toast('Saved custom Agent');
  } catch (e) { toast(e.message, true); }
});

$('btn-hello-agent').addEventListener('click', () => runHelloPing($('btn-hello-agent'), $('btn-hello-text'), 'helloBtn'));
$('btn-test-mcp').addEventListener('click', runMcpPing);
$('btn-blender-probe').addEventListener('click', () => runProbe($('btn-blender-probe'), null));

async function triggerBlenderRender() {
  const st = getStage();
  if (!st) return;
  $('btn-blender-render').disabled = true;
  $('bl-render-text').textContent = t('blRendering');
  ui.rightTab = 'stream';
  renderAll();
  try {
    await StudioAPI.renderBlender({
      stage_id: st.id,
      input_path: $('bl-input-path').value.trim(),
      res: Number($('bl-res').value),
      samples: Number($('bl-spp').value),
      sync: false,
    });
  } catch (e) {
    toast(e.message, true);
    $('btn-blender-render').disabled = false;
    $('bl-render-text').textContent = t('blRenderBtn');
  }
}
$('btn-blender-render').addEventListener('click', triggerBlenderRender);
$('btn-quick-render').addEventListener('click', triggerBlenderRender);

document.querySelectorAll('.mode-btn').forEach((b) => b.addEventListener('click', () => { ui.mode = b.dataset.mode; renderAll(); }));
document.querySelectorAll('.ang-btn').forEach((b) => b.addEventListener('click', () => { ui.liveAngle = b.dataset.ang; renderAll(); }));
document.querySelectorAll('.tab').forEach((b) => b.addEventListener('click', () => { ui.rightTab = b.dataset.rtab; renderAll(); }));
$('btn-pin-mode').addEventListener('click', () => { ui.pinMode = !ui.pinMode; if (!ui.pinMode) { ui.pendingPin = null; $('pin-composer').classList.add('hidden'); } renderAll(); });
$('btn-pins-vis').addEventListener('click', () => { ui.showPins = !ui.showPins; renderAll(); });

$('live-stage-box').addEventListener('click', (e) => {
  if (!ui.pinMode || e.target.closest('button')) return;
  const r = e.currentTarget.getBoundingClientRect();
  openPinComposer(Math.round(((e.clientX - r.left) / r.width) * 100), Math.round(((e.clientY - r.top) / r.height) * 100), ui.liveAngle);
});
const v3c = $('v3d-canvas');
v3c.addEventListener('pointerdown', (e) => { ui.dragging = true; ui.dragMoved = false; ui.lastX = e.clientX; ui.lastY = e.clientY; v3c.setPointerCapture(e.pointerId); });
v3c.addEventListener('pointermove', (e) => {
  if (!ui.dragging) return;
  const dx = e.clientX - ui.lastX, dy = e.clientY - ui.lastY;
  if (Math.hypot(dx, dy) > 4) ui.dragMoved = true;
  ui.targetYaw += dx * 0.55; ui.targetPitch = Math.max(-45, Math.min(55, ui.targetPitch + dy * 0.35));
  ui.lastX = e.clientX; ui.lastY = e.clientY;
});
v3c.addEventListener('pointerup', (e) => {
  ui.dragging = false;
  if (ui.pinMode && !ui.dragMoved) {
    const r = v3c.getBoundingClientRect();
    openPinComposer(Math.round(((e.clientX - r.left) / r.width) * 100), Math.round(((e.clientY - r.top) / r.height) * 100), ui.pose);
  }
});
v3c.addEventListener('wheel', (e) => { e.preventDefault(); ui.zoom = Math.max(0.65, Math.min(1.85, ui.zoom - e.deltaY * 0.0008)); }, { passive: false });

$('btn-pin-cancel').addEventListener('click', () => { ui.pendingPin = null; $('pin-composer').classList.add('hidden'); renderPins(); });
$('btn-pin-save').addEventListener('click', async () => {
  if (!ui.pendingPin) return;
  const note = $('pin-note').value.trim();
  if (!note) { $('pin-note').focus(); return; }
  try {
    await StudioAPI.createTicket({
      stage_id: getStage().id,
      part: $('pin-part').value,
      pose: ui.pendingPin.pose,
      yaw: Math.round(((ui.yaw % 360) + 360) % 360),
      pitch: Math.round(ui.pitch),
      x: ui.pendingPin.x,
      y: ui.pendingPin.y,
      note,
    });
    ui.pendingPin = null; $('pin-note').value = ''; $('pin-composer').classList.add('hidden');
  } catch (e) { toast(e.message, true); }
});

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

window.addEventListener('keydown', (e) => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
  if (e.key === 'p' || e.key === 'P') $('btn-pin-mode').click();
  if (e.key === 'Escape') { ui.pendingPin = null; $('pin-composer').classList.add('hidden'); renderPins(); }
});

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
  loop();
})();
