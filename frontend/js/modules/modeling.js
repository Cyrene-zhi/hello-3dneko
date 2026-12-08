/* Hello 3DNeko Studio — Open AI 3D Modeling API Console Module */

import { StudioAPI } from '../core/api.js';
import { $, StudioApp, getStage, onRender, toast, ui } from '../core/store.js';

const state = {
  boundImages: [],
};

function renderModeling(S, st) {
  if (!S || !st) return;
  const card = $('left-modeling-card');
  if (!card) return;
  const isEn = ui.lang === 'en';

  const showCard = st.kind === 'model_3d' || state.boundImages.length > 0;
  card.classList.toggle('hidden', !showCard);

  const providers = Array.isArray(S.modeling_providers) ? S.modeling_providers : [];
  const provSel = $('mod-provider');
  const provStatus = $('mod-provider-badge');
  if (provSel && provStatus) {
    const activeId = provSel.value || 'rodin_cli';
    const found = providers.find((p) => p.id === activeId);
    if (found) {
      provStatus.textContent = found.available
        ? (isEn ? `Ready (${found.executable_label})` : `就绪 (${found.executable_label})`)
        : (isEn ? `Unconfigured (${found.executable_label})` : `未配置 (${found.executable_label})`);
      provStatus.className = `badge mono ${found.available ? 'badge-ok' : 'badge-warn'}`;
    }
  }

  const bindSummary = $('mod-images-summary');
  if (bindSummary) {
    let count = state.boundImages.length;
    if (!count && S.stages) {
      const anyBundle = Object.values(S.stages).find((x) => x.turnaround_bundle && Array.isArray(x.turnaround_bundle.views));
      if (anyBundle) count = anyBundle.turnaround_bundle.views.length;
    }
    bindSummary.textContent = count > 0
      ? (isEn ? `${count} turnaround slice(s) bound` : `已自动关联 ${count} 张三视图切片`)
      : (isEn ? 'No 2D slices bound yet (text-only or upload in 2D tab)' : '尚未绑定切片（可先在 2D 工坊切片，或纯文字预演）');
  }
}

export function loadTurnaroundIntoModeling(paths, brief) {
  state.boundImages = Array.isArray(paths) ? paths.filter(Boolean) : [];
  const promptEl = $('mod-prompt');
  if (promptEl && brief && !promptEl.value.trim()) {
    promptEl.value = brief;
  }
  $('left-modeling-card')?.classList.remove('hidden');
  StudioApp.setMode('blender_live');
  toast(ui.lang === 'en' ? `Loaded ${state.boundImages.length} slices into AI 3D console` : `已带入 ${state.boundImages.length} 张切片到 AI 3D 建模台`);
  renderModeling(ui.serverState, getStage());
}

export function initModeling() {
  $('mod-provider')?.addEventListener('change', () => renderModeling(ui.serverState, getStage()));

  $('btn-mod-submit')?.addEventListener('click', async () => {
    const st = getStage();
    const dryRun = ($('mod-mode')?.value || 'dry_run') !== 'live';
    try {
      const res = await StudioAPI.startModelingJob({
        stage_id: st ? st.id : undefined,
        provider: $('mod-provider')?.value || 'rodin_cli',
        action: $('mod-action')?.value || 'generate',
        images: state.boundImages,
        prompt: ($('mod-prompt')?.value || '').trim(),
        dry_run: dryRun,
        sync: false,
      });
      StudioApp.switchRightTab('stream');
      if (res.status === 'dry_run') {
        toast(ui.lang === 'en' ? `Dry-run OK (${res.images.length} images)` : `预演通过（含 ${res.images.length} 张图，零扣费）`);
      } else {
        toast(ui.lang === 'en' ? `Submitted 3D job ${res.external_id}` : `已提交 3D 建模并落盘 ID：${res.external_id}`);
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  StudioApp.loadTurnaroundIntoModeling = loadTurnaroundIntoModeling;
  onRender(renderModeling);
}
