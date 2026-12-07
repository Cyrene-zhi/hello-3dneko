/* Hello 3DNeko Studio — Open AI 3D Modeling API Console (Zero-CDN) */
(function () {
  const app = window.StudioApp;
  if (!app) return;

  const state = {
    boundImages: [],
  };

  function el(id) {
    return document.getElementById(id);
  }

  function renderModeling(S, st) {
    if (!S || !st) return;
    const card = el('left-modeling-card');
    if (!card) return;
    const isEn = app.getLang() === 'en';
    const esc = app.escHtml;

    const showCard = st.kind === 'model_3d' || state.boundImages.length > 0;
    card.classList.toggle('hidden', !showCard);

    const providers = Array.isArray(S.modeling_providers) ? S.modeling_providers : [];
    const provSel = el('mod-provider');
    const provStatus = el('mod-provider-badge');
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

    const bindSummary = el('mod-images-summary');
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

  function loadTurnaroundIntoModeling(paths, brief) {
    state.boundImages = Array.isArray(paths) ? paths.filter(Boolean) : [];
    const promptEl = el('mod-prompt');
    if (promptEl && brief && !promptEl.value.trim()) {
      promptEl.value = brief;
    }
    const card = el('left-modeling-card');
    if (card) card.classList.remove('hidden');
    app.setMode('blender_live');
    app.toast(app.getLang() === 'en' ? `Loaded ${state.boundImages.length} slices into AI 3D console` : `已带入 ${state.boundImages.length} 张切片到 AI 3D 建模台`);
    renderModeling(app.getState(), app.getStage());
  }

  function bindEvents() {
    const provSel = el('mod-provider');
    if (provSel) {
      provSel.addEventListener('change', () => renderModeling(app.getState(), app.getStage()));
    }

    const runBtn = el('btn-mod-submit');
    if (runBtn) {
      runBtn.addEventListener('click', async () => {
        const st = app.getStage();
        const dryRun = (el('mod-mode')?.value || 'dry_run') !== 'live';
        try {
          const res = await app.api('/api/modeling/generate', {
            method: 'POST',
            body: JSON.stringify({
              stage_id: st ? st.id : undefined,
              provider: el('mod-provider')?.value || 'rodin_cli',
              action: el('mod-action')?.value || 'generate',
              images: state.boundImages,
              prompt: (el('mod-prompt')?.value || '').trim(),
              dry_run: dryRun,
              sync: false,
            }),
          });
          app.switchRightTab('stream');
          if (res.status === 'dry_run') {
            app.toast(app.getLang() === 'en' ? `Dry-run OK (${res.images.length} images)` : `预演通过（含 ${res.images.length} 张图，零扣费）`);
          } else {
            app.toast(app.getLang() === 'en' ? `Submitted 3D job ${res.external_id}` : `已提交 3D 建模并落盘 ID：${res.external_id}`);
          }
        } catch (err) {
          app.toast(err.message, true);
        }
      });
    }
  }

  app.loadTurnaroundIntoModeling = loadTurnaroundIntoModeling;
  app.onRender((S, st) => renderModeling(S, st));
  bindEvents();
})();
