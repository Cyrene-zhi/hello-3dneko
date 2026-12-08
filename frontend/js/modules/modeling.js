/* Hello 3DNeko Studio — Multi-Vendor AI 3D Modeling API Console + BYOK Key Vault */

import { StudioAPI } from '../core/api.js';
import { $, StudioApp, escHtml, getStage, onRender, toast, ui } from '../core/store.js';

const ACTION_LABELS = {
  hunyuan3d: [
    { id: 'generate', zh: 'Pro 3D (多视图/单图)', en: 'Pro 3D (Multi-View)' },
    { id: 'rapid', zh: 'Rapid 3D (极速)', en: 'Rapid 3D (Fast)' },
  ],
  tripo3d: [
    { id: 'generate', zh: 'v3 多视图 / 单图 / 文生', en: 'v3 Multiview / Image / Text' },
  ],
  meshy: [
    { id: 'generate', zh: 'v2 多图 / 单图 / 文生', en: 'v2 Multi-Image / Text' },
  ],
  rodin_cli: [
    { id: 'generate', zh: 'Generate (整模)', en: 'Generate (Full)' },
    { id: 'bang', zh: 'BANG (拆件)', en: 'BANG (Split Parts)' },
    { id: 'rigging', zh: 'Rigging (绑骨)', en: 'Rigging (Auto-Rig)' },
  ],
  generic_http: [
    { id: 'generate', zh: 'Generate (通用 HTTP)', en: 'Generate (HTTP API)' },
  ],
};

const CREDENTIAL_SCHEMAS = {
  hunyuan3d: [
    { key: 'TENCENTCLOUD_SECRET_ID', secret: true, zh: 'SecretId（腾讯云）', en: 'SecretId (Tencent Cloud)', ph: 'AKID...' },
    { key: 'TENCENTCLOUD_SECRET_KEY', secret: true, zh: 'SecretKey（腾讯云）', en: 'SecretKey (Tencent Cloud)', ph: 'SecretKey...' },
    { key: 'HUNYUAN3D_REGION', secret: false, zh: '地域 Region（默认 ap-guangzhou）', en: 'Region (default ap-guangzhou)', ph: 'ap-guangzhou' },
    { key: 'HUNYUAN3D_ENDPOINT', secret: false, zh: '自定义接口域名（可选）', en: 'Custom Endpoint (optional)', ph: 'ai3d.tencentcloudapi.com' },
  ],
  tripo3d: [
    { key: 'TRIPO3D_API_KEY', secret: true, zh: 'Tripo3D API Key', en: 'Tripo3D API Key', ph: 'tsk_...' },
    { key: 'TRIPO3D_MODEL', secret: false, zh: '模型版本（默认 v3.1-20260211）', en: 'Model Version (default v3.1-20260211)', ph: 'v3.1-20260211' },
  ],
  meshy: [
    { key: 'MESHY_API_KEY', secret: true, zh: 'Meshy API Key', en: 'Meshy API Key', ph: 'msy_...' },
    { key: 'MESHY_AI_MODEL', secret: false, zh: '模型版本（默认 latest）', en: 'AI Model (default latest)', ph: 'latest' },
  ],
  rodin_cli: [
    { key: 'HELLO_3DNEKO_HYPER3D_CMD', secret: false, zh: 'Hyper3D CLI 命令或路径', en: 'Hyper3D CLI Command / Path', ph: 'hyper3d.cmd' },
  ],
  generic_http: [
    { key: 'HELLO_3DNEKO_3D_SUBMIT_URL', secret: false, zh: '提交任务 Submit URL', en: 'Submit URL', ph: 'http://127.0.0.1:8080/generate' },
    { key: 'HELLO_3DNEKO_3D_POLL_URL', secret: false, zh: '轮询状态 Poll URL（含 {id}）', en: 'Poll URL Template (with {id})', ph: 'http://127.0.0.1:8080/status/{id}' },
    { key: 'HELLO_3DNEKO_3D_API_KEY', secret: true, zh: 'Bearer Token（可选）', en: 'Bearer Token (optional)', ph: 'Bearer token...' },
  ],
};

const state = {
  boundImages: [],
  lastProviderLangKey: '',
  lastActionKey: '',
  keyPanelOpen: false,
  keyFormRenderKey: '',
};

function syncProviderSelect(providers, isEn) {
  const provSel = $('mod-provider');
  if (!provSel || !providers.length) return;
  const key = `${isEn ? 'en' : 'zh'}:${providers.map((p) => `${p.id}:${p.available ? 1 : 0}`).join('|')}`;
  if (state.lastProviderLangKey === key) return;
  state.lastProviderLangKey = key;
  const prev = provSel.value || providers[0].id;
  provSel.innerHTML = providers.map((p) => {
    const label = isEn ? (p.name_en || p.name || p.id) : (p.name_zh || p.name || p.id);
    const dot = p.available ? '● ' : '';
    return `<option value="${escHtml(p.id)}">${escHtml(dot + label)}</option>`;
  }).join('');
  provSel.value = providers.some((p) => p.id === prev) ? prev : providers[0].id;
}

function syncActionSelect(providerId, isEn) {
  const actSel = $('mod-action');
  if (!actSel) return;
  const opts = ACTION_LABELS[providerId] || ACTION_LABELS.generic_http;
  const key = `${providerId}:${isEn ? 'en' : 'zh'}`;
  if (state.lastActionKey === key) return;
  state.lastActionKey = key;
  const prev = actSel.value || opts[0].id;
  actSel.innerHTML = opts.map((o) => (
    `<option value="${escHtml(o.id)}">${escHtml(isEn ? o.en : o.zh)}</option>`
  )).join('');
  actSel.value = opts.some((o) => o.id === prev) ? prev : opts[0].id;
}

function renderCredentialFields(providerId, credSummary, isEn) {
  const panel = $('mod-key-panel');
  const fieldsWrap = $('mod-key-fields');
  if (!panel || !fieldsWrap) return;
  panel.classList.toggle('hidden', !state.keyPanelOpen);

  const toggleBtn = $('btn-mod-key-toggle');
  if (toggleBtn) {
    toggleBtn.textContent = state.keyPanelOpen
      ? (isEn ? 'Close' : '收起')
      : (isEn ? 'API Key' : '配置密钥');
    toggleBtn.classList.toggle('btn-active', state.keyPanelOpen);
  }
  const noteEl = $('mod-key-note');
  if (noteEl) {
    noteEl.textContent = isEn
      ? 'Saved locally in workspace (.studio_secrets.json) · never echoed in plaintext'
      : '仅保存在本机工作区 .studio_secrets.json，不上传、不回显明文';
  }
  const saveBtn = $('btn-mod-key-save');
  if (saveBtn) saveBtn.textContent = isEn ? 'Save Key' : '保存密钥';
  const cancelBtn = $('btn-mod-key-cancel');
  if (cancelBtn) cancelBtn.textContent = isEn ? 'Close' : '收起';
  const clearBtn = $('btn-mod-key-clear');
  const provCreds = (credSummary && credSummary[providerId]) || {};
  const anySet = Object.values(provCreds).some((item) => item && item.set);
  if (clearBtn) {
    clearBtn.textContent = isEn ? 'Clear' : '清除';
    clearBtn.classList.toggle('hidden', !anySet);
  }

  if (!state.keyPanelOpen) return;

  const schema = CREDENTIAL_SCHEMAS[providerId] || [];
  const renderKey = `${providerId}:${isEn ? 'en' : 'zh'}:${JSON.stringify(provCreds)}`;
  if (state.keyFormRenderKey === renderKey) return;
  state.keyFormRenderKey = renderKey;

  fieldsWrap.innerHTML = schema.map((f) => {
    const info = provCreds[f.key] || {};
    const label = isEn ? f.en : f.zh;
    if (f.secret) {
      const ph = info.set
        ? (isEn ? `Saved (${info.masked}) — leave blank to keep` : `已保存 (${info.masked})，留空保持不变`)
        : f.ph;
      return `
        <label class="ng-field">
          <span>${escHtml(label)}${info.set ? ' <b style="color:var(--success)">✓</b>' : ''}</span>
          <input type="password" autocomplete="off" data-cred-key="${escHtml(f.key)}" class="input mono" placeholder="${escHtml(ph)}" />
        </label>
      `;
    }
    return `
      <label class="ng-field">
        <span>${escHtml(label)}</span>
        <input type="text" data-cred-key="${escHtml(f.key)}" class="input mono" value="${escHtml(info.value || '')}" placeholder="${escHtml(f.ph)}" />
      </label>
    `;
  }).join('');
}

function renderModeling(S, st) {
  if (!S || !st) return;
  const card = $('left-modeling-card');
  if (!card) return;
  const isEn = ui.lang === 'en';

  const showCard = st.kind === 'model_3d' || state.boundImages.length > 0;
  card.classList.toggle('hidden', !showCard);

  const providers = Array.isArray(S.modeling_providers) ? S.modeling_providers : [];
  syncProviderSelect(providers, isEn);

  const provSel = $('mod-provider');
  const provStatus = $('mod-provider-badge');
  const envHint = $('mod-env-hint');
  const activeId = (provSel && provSel.value) || (providers[0] && providers[0].id) || 'hunyuan3d';
  syncActionSelect(activeId, isEn);

  const credSummary = S.credentials_summary || {};
  const provCreds = credSummary[activeId] || {};
  const maskedBits = Object.values(provCreds)
    .filter((x) => x && x.secret && x.set && x.masked)
    .map((x) => x.masked);

  const found = providers.find((p) => p.id === activeId);
  if (found && provStatus) {
    provStatus.textContent = found.available
      ? (isEn ? 'Ready' : '已就绪')
      : (isEn ? 'Set Key' : '待配密钥');
    provStatus.title = found.executable_label || '';
    provStatus.className = `badge mono ${found.available ? 'badge-ok' : 'badge-warn'}`;
  }
  if (found && envHint) {
    const mv = found.supports_multiview
      ? (isEn ? '3-View Ready' : '支持三视图直出')
      : (isEn ? 'Single Image' : '单图模式');
    if (maskedBits.length) {
      envHint.textContent = `${mv} · ${isEn ? 'Key' : '密钥'} ${maskedBits[0]}`;
    } else if (found.available) {
      envHint.textContent = `${mv} · ${found.executable_label || 'OK'}`;
    } else {
      envHint.textContent = `${mv} · ${isEn ? 'Click API Key to configure' : '点击右侧配置密钥'}`;
    }
    envHint.title = found.env_hint || found.description || '';
  }

  renderCredentialFields(activeId, credSummary, isEn);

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
  $('mod-provider')?.addEventListener('change', () => {
    state.lastActionKey = '';
    state.keyFormRenderKey = '';
    renderModeling(ui.serverState, getStage());
  });

  $('btn-mod-key-toggle')?.addEventListener('click', () => {
    state.keyPanelOpen = !state.keyPanelOpen;
    state.keyFormRenderKey = '';
    renderModeling(ui.serverState, getStage());
    if (state.keyPanelOpen) {
      setTimeout(() => $('mod-key-fields')?.querySelector('input')?.focus(), 20);
    }
  });

  $('btn-mod-key-cancel')?.addEventListener('click', () => {
    state.keyPanelOpen = false;
    renderModeling(ui.serverState, getStage());
  });

  $('btn-mod-key-save')?.addEventListener('click', async () => {
    const provider = $('mod-provider')?.value || 'hunyuan3d';
    const values = {};
    $('mod-key-fields')?.querySelectorAll('[data-cred-key]').forEach((inp) => {
      values[inp.dataset.credKey] = (inp.value || '').trim();
    });
    try {
      await StudioAPI.saveCredentials({ provider, values });
      state.keyPanelOpen = false;
      state.keyFormRenderKey = '';
      state.lastProviderLangKey = '';
      toast(ui.lang === 'en' ? `Saved ${provider} credentials locally` : `已保存 ${provider} 本机密钥配置`);
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('btn-mod-key-clear')?.addEventListener('click', async () => {
    const provider = $('mod-provider')?.value || 'hunyuan3d';
    try {
      await StudioAPI.saveCredentials({ provider, clear: true });
      state.keyFormRenderKey = '';
      state.lastProviderLangKey = '';
      toast(ui.lang === 'en' ? `Cleared ${provider} credentials` : `已清除 ${provider} 本机密钥`);
    } catch (err) {
      toast(err.message, true);
    }
  });

  $('btn-mod-submit')?.addEventListener('click', async () => {
    const st = getStage();
    const dryRun = ($('mod-mode')?.value || 'dry_run') !== 'live';
    const provider = $('mod-provider')?.value || 'hunyuan3d';
    try {
      const res = await StudioAPI.startModelingJob({
        stage_id: st ? st.id : undefined,
        provider,
        action: $('mod-action')?.value || 'generate',
        images: state.boundImages,
        prompt: ($('mod-prompt')?.value || '').trim(),
        dry_run: dryRun,
        sync: false,
      });
      StudioApp.switchRightTab('stream');
      if (res.status === 'dry_run') {
        toast(ui.lang === 'en' ? `${provider} dry-run OK (${res.images.length} images)` : `${provider} 预演通过（含 ${res.images.length} 张图，零扣费）`);
      } else {
        toast(ui.lang === 'en' ? `Submitted ${provider} job ${res.external_id}` : `已提交 ${provider} 建模并落盘 ID：${res.external_id}`);
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  StudioApp.loadTurnaroundIntoModeling = loadTurnaroundIntoModeling;
  onRender(renderModeling);
}
