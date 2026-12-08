/* Hello 3DNeko Studio — 2D Turnaround Workbench & Workflow Preset Module */

import { StudioAPI } from '../core/api.js';
import {
  $,
  StudioApp,
  escHtml,
  getStage,
  onRender,
  onSSE,
  toast,
  ui,
} from '../core/store.js';

const state = {
  selectedView: 'source', // source | front | side | back
  lastStageId: null,
};

function renderTurnaround(S, st) {
  if (!S || !st) return;
  const isEn = ui.lang === 'en';

  // Keep FLOW Node Graph steady when switching stages; only auto-switch if coming from another non-graph view
  if (state.lastStageId !== st.id) {
    const prevStage = state.lastStageId;
    state.lastStageId = st.id;
    if (prevStage !== null && st.kind === 'concept_2d' && ui.mode !== 'nodegraph' && ui.mode !== 'turnaround2d') {
      StudioApp.setMode('turnaround2d');
      return;
    }
  }

  // Workflow preset toggle pills
  const presetClassic = $('btn-preset-classic');
  const presetLife = $('btn-preset-lifecycle');
  if (presetClassic && presetLife) {
    presetClassic.classList.toggle('btn-active', S.workflow_preset !== 'lifecycle_5');
    presetLife.classList.toggle('btn-active', S.workflow_preset === 'lifecycle_5');
  }

  // Show/hide 2D left card based on mode/stage
  const taCard = $('left-turnaround-card');
  if (taCard) {
    const showTa = ui.mode === 'turnaround2d' || st.kind === 'concept_2d';
    taCard.classList.toggle('hidden', !showTa);
  }

  // Show inline BYOK Image API key panel when BYOK Image API channel is selected
  const chSel = $('ta-channel');
  const taKeyPanel = $('ta-key-panel');
  if (chSel && taKeyPanel) {
    const showKey = chSel.value === 'openai_compat';
    taKeyPanel.classList.toggle('hidden', !showKey);
    const imgCred = (S.credentials_summary && S.credentials_summary.image_2d) || {};
    const keyInfo = imgCred.HELLO_3DNEKO_IMAGE_API_KEY || {};
    const baseInfo = imgCred.HELLO_3DNEKO_IMAGE_API_BASE || {};
    const badge = $('ta-key-badge');
    if (badge) {
      badge.textContent = keyInfo.set ? (isEn ? `Key ${keyInfo.masked}` : `已配 ${keyInfo.masked}`) : (isEn ? 'Set Key' : '待配密钥');
      badge.className = `badge mono ${keyInfo.set ? 'badge-ok' : 'badge-warn'}`;
    }
    const titleEl = $('t-ta-key-title');
    if (titleEl) titleEl.textContent = isEn ? 'Image API Key (Local Only)' : '图像 API 密钥（仅存本机）';
    const baseEl = $('ta-api-base');
    if (baseEl && !baseEl.dataset.touched && baseInfo.value && !baseEl.value) {
      baseEl.value = baseInfo.value;
    }
    if (baseEl) baseEl.placeholder = isEn ? 'Base URL (OpenAI-compatible endpoint, blank = default)' : 'Base URL（OpenAI 兼容地址，留空走默认）';
    const keyEl = $('ta-api-key');
    if (keyEl) {
      keyEl.placeholder = keyInfo.set
        ? (isEn ? `Saved (${keyInfo.masked}) — leave blank to keep` : `已保存 (${keyInfo.masked})，留空保持不变`)
        : (isEn ? 'Paste Image API Key (sk-...)' : '粘贴图像 API Key (sk-...)');
    }
    const clrBtn = $('btn-ta-key-clear');
    if (clrBtn) {
      clrBtn.textContent = isEn ? 'Clear' : '清除';
      clrBtn.classList.toggle('hidden', !keyInfo.set && !baseInfo.set);
    }
    const saveBtn = $('btn-ta-key-save');
    if (saveBtn) saveBtn.textContent = isEn ? 'Save Key' : '保存密钥';
  }

  const panel = $('panel-turnaround2d');
  if (!panel) return;
  panel.classList.toggle('hidden', ui.mode !== 'turnaround2d');

  const bundle = st.turnaround_bundle;
  const emptyEl = $('ta-empty');
  const galleryEl = $('ta-gallery');
  const checksEl = $('ta-checks-bar');
  const send3dBtn = $('btn-ta-send-3d');

  if (!bundle) {
    if (emptyEl) emptyEl.classList.remove('hidden');
    if (galleryEl) galleryEl.classList.add('hidden');
    if (checksEl) {
      checksEl.innerHTML = `<span class="sec-text" style="font-size:12px">${isEn ? 'Upload a turnaround PNG or generate via Agent / API to auto-slice & preflight.' : '上传三视图 PNG 或通过 Agent / API 生成，自动切片并检查纯白底与头脚对齐。'}</span>`;
    }
    if (send3dBtn) send3dBtn.classList.add('hidden');
    return;
  }

  if (emptyEl) emptyEl.classList.add('hidden');
  if (galleryEl) galleryEl.classList.remove('hidden');

  const pref = bundle.preflight || {};
  const checks = Array.isArray(pref.checks) ? pref.checks : [];
  if (checksEl) {
    checksEl.innerHTML = checks.map((c) => (
      `<span class="badge ${c.ok ? 'badge-ok' : 'badge-warn'} mono" style="font-size:11px">${escHtml(c.label)}: ${escHtml(c.val)}</span>`
    )).join(' ');
  }

  if (send3dBtn) {
    const hasViews = Array.isArray(bundle.views) && bundle.views.length > 0;
    send3dBtn.classList.toggle('hidden', !hasViews);
    send3dBtn.textContent = isEn ? 'Send Slices to AI 3D →' : '送入 AI 3D 建模 →';
  }

  const mainImg = $('ta-main-img');
  const views = Array.isArray(bundle.views) ? bundle.views : [];
  let activeUrl = bundle.source_url || '';
  if (state.selectedView !== 'source') {
    const found = views.find((v) => v.role === state.selectedView);
    if (found) activeUrl = found.url;
  }
  if (mainImg && activeUrl) {
    mainImg.src = activeUrl;
  }

  const strip = $('ta-slices-strip');
  if (strip) {
    const items = [{ role: 'source', label: isEn ? 'Source Sheet' : '三视图原图', url: bundle.source_url }];
    views.forEach((v) => {
      const lbl = v.role === 'front' ? (isEn ? 'Front 1024' : '正面 1024')
        : v.role === 'side' ? (isEn ? 'Side 1024' : '侧面 1024')
          : v.role === 'back' ? (isEn ? 'Back 1024' : '背面 1024') : v.name;
      items.push({ role: v.role, label: lbl, url: v.url });
    });
    strip.innerHTML = items.map((it) => `
      <button type="button" data-taview="${escHtml(it.role)}" class="btn ${state.selectedView === it.role ? 'btn-active' : ''}" style="padding:4px 8px;display:flex;align-items:center;gap:6px">
        <img src="${escHtml(it.url)}" alt="${escHtml(it.label)}" style="width:28px;height:28px;object-fit:contain;background:#fff;border-radius:4px;border:1px solid var(--border)" />
        <span style="font-size:11px">${escHtml(it.label)}</span>
      </button>
    `).join('');
    strip.querySelectorAll('[data-taview]').forEach((b) => {
      b.addEventListener('click', () => {
        state.selectedView = b.dataset.taview || 'source';
        renderTurnaround(ui.serverState, getStage());
      });
    });
  }
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Failed to read local image'));
    reader.readAsDataURL(file);
  });
}

export function initTurnaround() {
  $('btn-preset-classic')?.addEventListener('click', () => {
    StudioAPI.applyWorkflowPreset('classic_3').catch((e) => toast(e.message, true));
  });
  $('btn-preset-lifecycle')?.addEventListener('click', () => {
    StudioAPI.applyWorkflowPreset('lifecycle_5').catch((e) => toast(e.message, true));
  });

  const fileInput = $('ta-file-input');
  const uploadBtn = $('btn-ta-upload');
  if (uploadBtn && fileInput) {
    uploadBtn.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', async () => {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;
      try {
        const dataUrl = await readFileAsDataUrl(file);
        const st = getStage();
        await StudioAPI.ingestTurnaround({
          stage_id: st ? st.id : undefined,
          image_data_url: dataUrl,
          brief: ($('ta-brief')?.value || '').trim(),
          pose_preset: $('ta-pose')?.value || 'apose_40',
          source_kind: 'browser_upload',
        });
        state.selectedView = 'source';
        StudioApp.setMode('turnaround2d');
        toast(ui.lang === 'en' ? 'Turnaround sliced & preflight checked' : '三视图已完成切片与体检');
      } catch (err) {
        toast(err.message, true);
      } finally {
        fileInput.value = '';
      }
    });
  }

  $('btn-ta-ingest-path')?.addEventListener('click', async () => {
    const p = ($('ta-local-path')?.value || '').trim();
    if (!p) {
      toast(ui.lang === 'en' ? 'Enter a local PNG path or upload a file' : '请填入本地图片路径或直接点上传图片', true);
      return;
    }
    try {
      const st = getStage();
      await StudioAPI.ingestTurnaround({
        stage_id: st ? st.id : undefined,
        image_path: p,
        brief: ($('ta-brief')?.value || '').trim(),
        pose_preset: $('ta-pose')?.value || 'apose_40',
        source_kind: 'local_path',
      });
      state.selectedView = 'source';
      StudioApp.setMode('turnaround2d');
      toast(ui.lang === 'en' ? 'Turnaround loaded & sliced' : '已载入并自动切出三视图');
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('btn-ta-copy-prompt')?.addEventListener('click', async () => {
    const brief = ($('ta-brief')?.value || '').trim();
    if (!brief) {
      $('ta-brief')?.focus();
      toast(ui.lang === 'en' ? 'Please enter a design brief first' : '先写一句角色或道具描述呀', true);
      return;
    }
    try {
      const res = await StudioAPI.buildTurnaroundPrompt({
        brief,
        pose_preset: $('ta-pose')?.value || 'apose_40',
      });
      await navigator.clipboard.writeText(res.prompt || '');
      toast(ui.lang === 'en' ? 'Turnaround prompt copied' : '专业三视图提示词已复制');
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('btn-ta-generate')?.addEventListener('click', async () => {
    const brief = ($('ta-brief')?.value || '').trim();
    if (!brief) {
      $('ta-brief')?.focus();
      toast(ui.lang === 'en' ? 'Please enter a design brief first' : '先写一句角色或道具描述呀', true);
      return;
    }
    const channel = $('ta-channel')?.value || 'agent';
    const mode = document.querySelector('input[name="dmode"]:checked')?.value || 'dry_run';
    try {
      const st = getStage();
      const res = await StudioAPI.generateTurnaround({
        stage_id: st ? st.id : undefined,
        brief,
        pose_preset: $('ta-pose')?.value || 'apose_40',
        channel,
        mode,
      });
      StudioApp.switchRightTab('stream');
      const isEn = ui.lang === 'en';
      toast(res.bundle ? (isEn ? 'Turnaround generated & sliced' : '三视图生成并切片完成') : (isEn ? `Triggered ${channel} (${mode})` : `已触发 ${channel} (${mode})`));
    } catch (err) {
      toast(err.message, true);
    }
  });

  // Pin placement directly on 2D turnaround canvas
  const taStageBox = $('ta-stage-box');
  taStageBox?.addEventListener('click', (e) => {
    if (!ui.pinMode || e.target.closest('button')) return;
    const r = taStageBox.getBoundingClientRect();
    const x = Math.round(((e.clientX - r.left) / r.width) * 100);
    const y = Math.round(((e.clientY - r.top) / r.height) * 100);
    StudioApp.openPinComposer(x, y, `2d_${state.selectedView}`);
  });

  $('btn-ta-send-3d')?.addEventListener('click', async () => {
    const S = ui.serverState;
    const st = getStage();
    const bundle = st && st.turnaround_bundle;
    if (!bundle || !Array.isArray(bundle.views) || !bundle.views.length) return;
    const paths = bundle.views.map((v) => v.path);
    if (S && S.stages && S.stages.s1_gen) {
      await StudioAPI.selectStage('s1_gen');
    }
    StudioApp.loadTurnaroundIntoModeling?.(paths, bundle.brief || '');
  });

  $('ta-channel')?.addEventListener('change', () => renderTurnaround(ui.serverState, getStage()));
  $('ta-api-base')?.addEventListener('input', (e) => { e.target.dataset.touched = '1'; });
  $('btn-ta-key-save')?.addEventListener('click', async () => {
    try {
      await StudioAPI.saveCredentials({
        provider: 'image_2d',
        values: {
          HELLO_3DNEKO_IMAGE_API_BASE: ($('ta-api-base')?.value || '').trim(),
          HELLO_3DNEKO_IMAGE_API_KEY: ($('ta-api-key')?.value || '').trim(),
        },
      });
      if ($('ta-api-key')) $('ta-api-key').value = '';
      toast(ui.lang === 'en' ? 'Saved 2D Image API key locally' : '已保存 2D 图像 API 密钥（仅存本机）');
    } catch (err) {
      toast(err.message, true);
    }
  });
  $('btn-ta-key-clear')?.addEventListener('click', async () => {
    try {
      await StudioAPI.saveCredentials({ provider: 'image_2d', clear: true });
      if ($('ta-api-base')) { $('ta-api-base').value = ''; delete $('ta-api-base').dataset.touched; }
      if ($('ta-api-key')) $('ta-api-key').value = '';
      toast(ui.lang === 'en' ? 'Cleared 2D Image API key' : '已清除 2D 图像 API 密钥');
    } catch (err) {
      toast(err.message, true);
    }
  });

  onSSE('turnaround_ready', () => StudioApp.setMode('turnaround2d'));
  onRender(renderTurnaround);
}
