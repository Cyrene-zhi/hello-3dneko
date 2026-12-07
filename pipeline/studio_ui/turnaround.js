/* Hello 3DNeko Studio — 2D Turnaround Workbench & Workflow Preset Module (Zero-CDN) */
(function () {
  const app = window.StudioApp;
  if (!app) return;

  const state = {
    selectedView: 'source', // source | front | side | back
    lastStageId: null,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function renderTurnaround(S, st) {
    if (!S || !st) return;
    const isEn = app.getLang() === 'en';
    const esc = app.escHtml;

    // Keep FLOW Node Graph steady when switching stages; only auto-switch if coming from another non-graph view
    if (state.lastStageId !== st.id) {
      const prevStage = state.lastStageId;
      state.lastStageId = st.id;
      if (prevStage !== null && st.kind === 'concept_2d' && app.getMode() !== 'nodegraph' && app.getMode() !== 'turnaround2d') {
        app.setMode('turnaround2d');
        return;
      }
    }

    // Workflow preset toggle pills
    const presetClassic = el('btn-preset-classic');
    const presetLife = el('btn-preset-lifecycle');
    if (presetClassic && presetLife) {
      presetClassic.classList.toggle('btn-active', S.workflow_preset !== 'lifecycle_5');
      presetLife.classList.toggle('btn-active', S.workflow_preset === 'lifecycle_5');
    }

    // Show/hide 2D left card vs Blender card softly based on mode/stage
    const taCard = el('left-turnaround-card');
    if (taCard) {
      const showTa = app.getMode() === 'turnaround2d' || st.kind === 'concept_2d';
      taCard.classList.toggle('hidden', !showTa);
    }

    const panel = el('panel-turnaround2d');
    if (!panel) return;
    panel.classList.toggle('hidden', app.getMode() !== 'turnaround2d');

    const bundle = st.turnaround_bundle;
    const emptyEl = el('ta-empty');
    const galleryEl = el('ta-gallery');
    const checksEl = el('ta-checks-bar');
    const send3dBtn = el('btn-ta-send-3d');

    if (!bundle) {
      if (emptyEl) emptyEl.classList.remove('hidden');
      if (galleryEl) galleryEl.classList.add('hidden');
      if (checksEl) checksEl.innerHTML = `<span class="sec-text" style="font-size:12px">${isEn ? 'Upload a turnaround PNG or generate via Agent / API to auto-slice & preflight.' : '上传三视图 PNG 或通过 Agent / API 生成，自动切片并检查纯白底与头脚对齐。'}</span>`;
      if (send3dBtn) send3dBtn.classList.add('hidden');
      return;
    }

    if (emptyEl) emptyEl.classList.add('hidden');
    if (galleryEl) galleryEl.classList.remove('hidden');

    const pref = bundle.preflight || {};
    const checks = Array.isArray(pref.checks) ? pref.checks : [];
    if (checksEl) {
      checksEl.innerHTML = checks.map((c) => (
        `<span class="badge ${c.ok ? 'badge-ok' : 'badge-warn'} mono" style="font-size:11px">${esc(c.label)}: ${esc(c.val)}</span>`
      )).join(' ');
    }

    if (send3dBtn) {
      const hasViews = Array.isArray(bundle.views) && bundle.views.length > 0;
      send3dBtn.classList.toggle('hidden', !hasViews);
      send3dBtn.textContent = isEn ? 'Send Slices to AI 3D →' : '送入 AI 3D 建模 →';
    }

    const mainImg = el('ta-main-img');
    const views = Array.isArray(bundle.views) ? bundle.views : [];
    let activeUrl = bundle.source_url || '';
    if (state.selectedView !== 'source') {
      const found = views.find((v) => v.role === state.selectedView);
      if (found) activeUrl = found.url;
    }
    if (mainImg && activeUrl) {
      mainImg.src = activeUrl;
    }

    const strip = el('ta-slices-strip');
    if (strip) {
      const items = [{ role: 'source', label: isEn ? 'Source Sheet' : '三视图原图', url: bundle.source_url }];
      views.forEach((v) => {
        const lbl = v.role === 'front' ? (isEn ? 'Front 1024' : '正面 1024')
          : v.role === 'side' ? (isEn ? 'Side 1024' : '侧面 1024')
            : v.role === 'back' ? (isEn ? 'Back 1024' : '背面 1024') : v.name;
        items.push({ role: v.role, label: lbl, url: v.url });
      });
      strip.innerHTML = items.map((it) => `
        <button type="button" data-taview="${esc(it.role)}" class="btn ${state.selectedView === it.role ? 'btn-active' : ''}" style="padding:4px 8px;display:flex;align-items:center;gap:6px">
          <img src="${esc(it.url)}" alt="${esc(it.label)}" style="width:28px;height:28px;object-fit:contain;background:#fff;border-radius:4px;border:1px solid var(--border)" />
          <span style="font-size:11px">${esc(it.label)}</span>
        </button>
      `).join('');
      strip.querySelectorAll('[data-taview]').forEach((b) => {
        b.addEventListener('click', () => {
          state.selectedView = b.dataset.taview || 'source';
          renderTurnaround(app.getState(), app.getStage());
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

  function bindEvents() {
    const pClassic = el('btn-preset-classic');
    const pLife = el('btn-preset-lifecycle');
    if (pClassic) {
      pClassic.addEventListener('click', () => app.api('/api/workflow/preset', { method: 'POST', body: JSON.stringify({ preset: 'classic_3' }) }).catch((e) => app.toast(e.message, true)));
    }
    if (pLife) {
      pLife.addEventListener('click', () => app.api('/api/workflow/preset', { method: 'POST', body: JSON.stringify({ preset: 'lifecycle_5' }) }).catch((e) => app.toast(e.message, true)));
    }

    const fileInput = el('ta-file-input');
    const uploadBtn = el('btn-ta-upload');
    if (uploadBtn && fileInput) {
      uploadBtn.addEventListener('click', () => fileInput.click());
      fileInput.addEventListener('change', async () => {
        const file = fileInput.files && fileInput.files[0];
        if (!file) return;
        try {
          const dataUrl = await readFileAsDataUrl(file);
          const st = app.getStage();
          await app.api('/api/turnaround/ingest', {
            method: 'POST',
            body: JSON.stringify({
              stage_id: st ? st.id : undefined,
              image_data_url: dataUrl,
              brief: (el('ta-brief')?.value || '').trim(),
              pose_preset: el('ta-pose')?.value || 'apose_40',
              source_kind: 'browser_upload',
            }),
          });
          state.selectedView = 'source';
          app.setMode('turnaround2d');
          app.toast(app.getLang() === 'en' ? 'Turnaround sliced & preflight checked' : '三视图已完成切片与体检');
        } catch (err) {
          app.toast(err.message, true);
        } finally {
          fileInput.value = '';
        }
      });
    }

    const ingestPathBtn = el('btn-ta-ingest-path');
    if (ingestPathBtn) {
      ingestPathBtn.addEventListener('click', async () => {
        const p = (el('ta-local-path')?.value || '').trim();
        if (!p) { app.toast(app.getLang() === 'en' ? 'Enter a local PNG path or upload a file' : '请填入本地图片路径或直接点上传图片', true); return; }
        try {
          const st = app.getStage();
          await app.api('/api/turnaround/ingest', {
            method: 'POST',
            body: JSON.stringify({
              stage_id: st ? st.id : undefined,
              image_path: p,
              brief: (el('ta-brief')?.value || '').trim(),
              pose_preset: el('ta-pose')?.value || 'apose_40',
              source_kind: 'local_path',
            }),
          });
          state.selectedView = 'source';
          app.setMode('turnaround2d');
          app.toast(app.getLang() === 'en' ? 'Turnaround loaded & sliced' : '已载入并自动切出三视图');
        } catch (err) {
          app.toast(err.message, true);
        }
      });
    }

    const copyPromptBtn = el('btn-ta-copy-prompt');
    if (copyPromptBtn) {
      copyPromptBtn.addEventListener('click', async () => {
        const brief = (el('ta-brief')?.value || '').trim();
        if (!brief) { el('ta-brief')?.focus(); app.toast(app.getLang() === 'en' ? 'Please enter a design brief first' : '先写一句角色或道具描述呀', true); return; }
        try {
          const res = await app.api('/api/turnaround/prompt', {
            method: 'POST',
            body: JSON.stringify({ brief, pose_preset: el('ta-pose')?.value || 'apose_40' }),
          });
          await navigator.clipboard.writeText(res.prompt || '');
          app.toast(app.getLang() === 'en' ? 'Turnaround prompt copied' : '专业三视图提示词已复制');
        } catch (err) {
          app.toast(err.message, true);
        }
      });
    }

    const genBtn = el('btn-ta-generate');
    if (genBtn) {
      genBtn.addEventListener('click', async () => {
        const brief = (el('ta-brief')?.value || '').trim();
        if (!brief) { el('ta-brief')?.focus(); app.toast(app.getLang() === 'en' ? 'Please enter a design brief first' : '先写一句角色或道具描述呀', true); return; }
        const channel = el('ta-channel')?.value || 'agent';
        const mode = document.querySelector('input[name="dmode"]:checked')?.value || 'dry_run';
        try {
          const st = app.getStage();
          const res = await app.api('/api/turnaround/generate', {
            method: 'POST',
            body: JSON.stringify({
              stage_id: st ? st.id : undefined,
              brief,
              pose_preset: el('ta-pose')?.value || 'apose_40',
              channel,
              mode,
            }),
          });
          app.switchRightTab('stream');
          const isEn = app.getLang() === 'en';
          app.toast(res.bundle ? (isEn ? 'Turnaround generated & sliced' : '三视图生成并切片完成') : (isEn ? `Triggered ${channel} (${mode})` : `已触发 ${channel} (${mode})`));
        } catch (err) {
          app.toast(err.message, true);
        }
      });
    }

    // Pin placement directly on 2D turnaround canvas
    const taStageBox = el('ta-stage-box');
    if (taStageBox) {
      taStageBox.addEventListener('click', (e) => {
        if (!document.getElementById('btn-pin-mode')?.classList.contains('btn-active')) return;
        if (e.target.closest('button')) return;
        const r = taStageBox.getBoundingClientRect();
        const x = Math.round(((e.clientX - r.left) / r.width) * 100);
        const y = Math.round(((e.clientY - r.top) / r.height) * 100);
        app.openPinComposer(x, y, `2d_${state.selectedView}`);
      });
    }

    const send3dBtn = el('btn-ta-send-3d');
    if (send3dBtn) {
      send3dBtn.addEventListener('click', async () => {
        const S = app.getState();
        const st = app.getStage();
        const bundle = st && st.turnaround_bundle;
        if (!bundle || !Array.isArray(bundle.views) || !bundle.views.length) return;
        const paths = bundle.views.map((v) => v.path);
        if (S && S.stages && S.stages.s1_gen) {
          await app.api('/api/stage/select', { method: 'POST', body: JSON.stringify({ stage_id: 's1_gen' }) });
        }
        window.StudioApp?.loadTurnaroundIntoModeling?.(paths, bundle.brief || '');
      });
    }

    app.onSSE('turnaround_ready', () => {
      app.setMode('turnaround2d');
    });
  }

  app.onRender((S, st) => renderTurnaround(S, st));
  bindEvents();
})();
