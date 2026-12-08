/* Hello 3DNeko Studio — Center Stage, Blender Live Preview, 3D Canvas & Visual Pin System Module */

import { StudioAPI } from '../core/api.js';
import {
  $,
  StudioApp,
  escHtml,
  getStage,
  onRender,
  renderAll,
  t,
  toast,
  ui,
} from '../core/store.js';
import { triggerBlenderRender } from './left_rail.js';

export function renderPins() {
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
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        ui.focusedTicketId = b.dataset.pinid;
        renderAll();
      });
    });
  };
  drawInto($('live-pins-layer'));
  drawInto($('v3d-pins-layer'));
  drawInto($('ta-pins-layer'));
}

export function openPinComposer(x, y, pose) {
  ui.pendingPin = { x, y, pose };
  $('pin-coord-text').textContent = `${pose} · (${x}%, ${y}%)`;
  $('pin-composer').classList.remove('hidden');
  renderPins();
  $('pin-note').focus();
}

function render3DChrome() {
  const poses = ui.lang === 'en'
    ? [['rest', 'Rest'], ['arms_up', 'Arms Up'], ['twist', 'Twist'], ['back', 'Back']]
    : [['rest', '静止'], ['arms_up', '举手'], ['twist', '转身'], ['back', '背面']];
  const poseEl = $('pose-pills');
  if (poseEl) {
    poseEl.innerHTML = poses.map(([id, label]) => `<button type="button" data-p="${id}" class="btn ${ui.pose === id ? 'btn-active' : ''}">${label}</button>`).join('');
    poseEl.querySelectorAll('[data-p]').forEach((b) => {
      b.addEventListener('click', () => {
        ui.pose = b.dataset.p;
        ui.targetYaw = ui.pose === 'back' ? 200 : (ui.pose === 'arms_up' ? -16 : 20);
        render3DChrome();
      });
    });
  }

  const shaders = ui.lang === 'en'
    ? [['toon', 'Toon'], ['wire', 'Quad Wire'], ['heat', 'Heatmap']]
    : [['toon', '赛璐璐'], ['wire', '四边面线框'], ['heat', '穿插热区']];
  const shaderEl = $('shader-pills');
  if (shaderEl) {
    shaderEl.innerHTML = shaders.map(([id, label]) => `<button type="button" data-s="${id}" class="btn ${ui.shader === id ? 'btn-active' : ''}">${label}</button>`).join('');
    shaderEl.querySelectorAll('[data-s]').forEach((b) => {
      b.addEventListener('click', () => { ui.shader = b.dataset.s; render3DChrome(); });
    });
  }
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
  ctx.strokeStyle = 'rgba(148,163,184,0.22)';
  ctx.lineWidth = 1;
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
    ctx.beginPath();
    ctx.moveTo(f.pv[0].x, f.pv[0].y);
    ctx.lineTo(f.pv[1].x, f.pv[1].y);
    ctx.lineTo(f.pv[2].x, f.pv[2].y);
    ctx.lineTo(f.pv[3].x, f.pv[3].y);
    ctx.closePath();
    if (ui.shader === 'wire') {
      ctx.fillStyle = 'rgba(91,105,245,0.08)';
      ctx.fill();
      ctx.strokeStyle = '#6d7af7';
      ctx.lineWidth = 0.85;
      ctx.stroke();
    } else if (ui.shader === 'heat') {
      ctx.fillStyle = `rgb(${Math.round(50 + f.heat * 195)},${Math.round(180 - f.heat * 110)},${Math.round(150 - f.heat * 100)})`;
      ctx.fill();
      ctx.strokeStyle = 'rgba(0,0,0,0.22)';
      ctx.stroke();
    } else {
      ctx.fillStyle = `rgb(${f.col[0]},${f.col[1]},${f.col[2]})`;
      ctx.fill();
      ctx.strokeStyle = 'rgba(15,23,42,0.18)';
      ctx.stroke();
    }
  }
}

export function startViewportLoop() {
  const tick = () => {
    ui.time += 0.02;
    draw3D();
    requestAnimationFrame(tick);
  };
  tick();
}

function renderViewport(S, st) {
  if (!S || !st) return;

  document.querySelectorAll('.mode-btn').forEach((b) => b.classList.toggle('btn-primary', b.dataset.mode === ui.mode));
  $('panel-blender-live')?.classList.toggle('hidden', ui.mode !== 'blender_live');
  $('panel-viewport3d')?.classList.toggle('hidden', ui.mode !== 'viewport3d');
  $('btn-pin-mode')?.classList.toggle('btn-active', ui.pinMode);
  if ($('pin-mode-label')) $('pin-mode-label').textContent = ui.pinMode ? t('pinOn') : t('pinOff');
  if ($('btn-pins-vis')) $('btn-pins-vis').textContent = ui.showPins ? t('hidePins') : t('showPins');

  const lr = st.latest_render;
  if (lr && lr.urls) {
    $('live-empty')?.classList.add('hidden');
    const img = $('live-img');
    if (img) {
      img.classList.remove('hidden');
      img.src = lr.urls[ui.liveAngle] || lr.urls.front || '';
    }
    const sum = lr.summary || {};
    $('live-render-meta').textContent = `${lr.source} · ${sum.face_count || 0} faces (${sum.quad_pct || 0}% Quads) · Blender ${lr.blender_version} (${lr.cycles_device}) · ${lr.elapsed_seconds}s`;
  } else {
    $('live-empty')?.classList.remove('hidden');
    $('live-img')?.classList.add('hidden');
    $('live-render-meta').textContent = t('noRenderYet');
  }
  document.querySelectorAll('.ang-btn').forEach((b) => b.classList.toggle('btn-active', b.dataset.ang === ui.liveAngle));

  renderPins();
  render3DChrome();
}

export function initViewport() {
  StudioApp.openPinComposer = openPinComposer;

  $('btn-quick-render')?.addEventListener('click', triggerBlenderRender);
  document.querySelectorAll('.mode-btn').forEach((b) => b.addEventListener('click', () => { ui.mode = b.dataset.mode; renderAll(); }));
  document.querySelectorAll('.ang-btn').forEach((b) => b.addEventListener('click', () => { ui.liveAngle = b.dataset.ang; renderAll(); }));

  $('btn-pin-mode')?.addEventListener('click', () => {
    ui.pinMode = !ui.pinMode;
    if (!ui.pinMode) {
      ui.pendingPin = null;
      $('pin-composer')?.classList.add('hidden');
    }
    renderAll();
  });
  $('btn-pins-vis')?.addEventListener('click', () => { ui.showPins = !ui.showPins; renderAll(); });

  $('live-stage-box')?.addEventListener('click', (e) => {
    if (!ui.pinMode || e.target.closest('button')) return;
    const r = e.currentTarget.getBoundingClientRect();
    openPinComposer(
      Math.round(((e.clientX - r.left) / r.width) * 100),
      Math.round(((e.clientY - r.top) / r.height) * 100),
      ui.liveAngle,
    );
  });

  const v3c = $('v3d-canvas');
  if (v3c) {
    v3c.addEventListener('pointerdown', (e) => {
      ui.dragging = true;
      ui.dragMoved = false;
      ui.lastX = e.clientX;
      ui.lastY = e.clientY;
      v3c.setPointerCapture(e.pointerId);
    });
    v3c.addEventListener('pointermove', (e) => {
      if (!ui.dragging) return;
      const dx = e.clientX - ui.lastX;
      const dy = e.clientY - ui.lastY;
      if (Math.hypot(dx, dy) > 4) ui.dragMoved = true;
      ui.targetYaw += dx * 0.55;
      ui.targetPitch = Math.max(-45, Math.min(55, ui.targetPitch + dy * 0.35));
      ui.lastX = e.clientX;
      ui.lastY = e.clientY;
    });
    v3c.addEventListener('pointerup', (e) => {
      ui.dragging = false;
      if (ui.pinMode && !ui.dragMoved) {
        const r = v3c.getBoundingClientRect();
        openPinComposer(
          Math.round(((e.clientX - r.left) / r.width) * 100),
          Math.round(((e.clientY - r.top) / r.height) * 100),
          ui.pose,
        );
      }
    });
    v3c.addEventListener('wheel', (e) => {
      e.preventDefault();
      ui.zoom = Math.max(0.65, Math.min(1.85, ui.zoom - e.deltaY * 0.0008));
    }, { passive: false });
  }

  $('btn-pin-cancel')?.addEventListener('click', () => {
    ui.pendingPin = null;
    $('pin-composer')?.classList.add('hidden');
    renderPins();
  });

  $('btn-pin-save')?.addEventListener('click', async () => {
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
      ui.pendingPin = null;
      $('pin-note').value = '';
      $('pin-composer').classList.add('hidden');
    } catch (e) { toast(e.message, true); }
  });

  window.addEventListener('keydown', (e) => {
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName || '')) return;
    if (e.key === 'p' || e.key === 'P') $('btn-pin-mode')?.click();
    if (e.key === 'Escape') {
      ui.pendingPin = null;
      $('pin-composer')?.classList.add('hidden');
      renderPins();
    }
  });

  onRender(renderViewport);
}
