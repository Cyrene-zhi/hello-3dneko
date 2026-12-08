/* Hello 3DNeko Studio — Left Rail Module (Headless Blender, Pipeline Stages & Snapshots) */

import { StudioAPI } from '../core/api.js';
import {
  $,
  escHtml,
  getStage,
  onRender,
  renderAll,
  runProbe,
  t,
  toast,
  ui,
} from '../core/store.js';

export async function triggerBlenderRender() {
  const st = getStage();
  if (!st) return;
  const renderBtn = $('btn-blender-render');
  const renderTxt = $('bl-render-text');
  if (renderBtn) renderBtn.disabled = true;
  if (renderTxt) renderTxt.textContent = t('blRendering');
  ui.rightTab = 'stream';
  renderAll();
  try {
    await StudioAPI.renderBlender({
      stage_id: st.id,
      input_path: $('bl-input-path')?.value.trim() || '',
      res: Number($('bl-res')?.value || 512),
      samples: Number($('bl-spp')?.value || 12),
      sync: false,
    });
  } catch (e) {
    toast(e.message, true);
    if (renderBtn) renderBtn.disabled = false;
    if (renderTxt) renderTxt.textContent = t('blRenderBtn');
  }
}

function renderLeftRail(S, st) {
  if (!S || !st) return;
  const bl = S.blender || {};
  const stNames = t('stageNames');
  const statusNames = t('statusNames');

  $('bl-exe').textContent = bl.executable_label || '-';
  $('bl-ver').textContent = bl.version === 'pending_probe' ? t('blPendingProbe') : (bl.version || '-');
  $('bl-dev').textContent = bl.cycles_device || '-';

  const stCountEl = $('left-stages-count');
  if (stCountEl) stCountEl.textContent = String(Object.keys(S.stages).length);

  const stagesEl = $('left-stages');
  if (stagesEl) {
    stagesEl.innerHTML = Object.values(S.stages).map((s) => {
      const dotCls = (s.status === 'passed' || s.status === 'done')
        ? 'ok'
        : ((s.status === 'blocked' || s.status === 'review') ? 'warn' : 'idle');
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
    stagesEl.querySelectorAll('[data-lst]').forEach((b) => {
      b.addEventListener('click', () => StudioAPI.selectStage(b.dataset.lst));
    });
  }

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
}

export function initLeftRail() {
  $('btn-blender-probe')?.addEventListener('click', () => runProbe($('btn-blender-probe'), null));
  $('btn-blender-render')?.addEventListener('click', triggerBlenderRender);
  onRender(renderLeftRail);
}
