/* Hello 3DNeko Studio — Shared Compact Model Picker & Thinking Effort Slider Module */

import { StudioAPI } from '../core/api.js';
import { escHtml, renderAll, t, toast, ui } from '../core/store.js';

export const EFFORT_LEVELS = [
  { id: '', zh: '自动', en: 'Auto' },
  { id: 'low', zh: '低思考', en: 'Low' },
  { id: 'medium', zh: '中思考', en: 'Medium' },
  { id: 'high', zh: '高思考', en: 'High' },
  { id: 'xhigh', zh: '极高', en: 'Max' },
];

export function effortLabel(val) {
  const found = EFFORT_LEVELS.find((e) => e.id === (val || '')) || EFFORT_LEVELS[0];
  return ui.lang === 'en' ? found.en : found.zh;
}

export function resolveModelMeta(modelId) {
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

export function renderModelPicker(mountEl, ag, activeModel, activeEffort) {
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

  // In-place fast update preserves slider focus and drag smoothness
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
            const sel = m === (activeModel || '');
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
