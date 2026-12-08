/* Hello 3DNeko Studio — Left Rail Module (Headless Blender, Pipeline Stages & Snapshots) */

import { StudioAPI } from '../core/api.js';
import {
  $,
  escHtml,
  getStage,
  getStageDisplayTitle,
  isCustomStageTitle,
  onRender,
  renderAll,
  runProbe,
  t,
  toast,
  ui,
} from '../core/store.js';

// Keep editor/delete panels mounted across SSE state updates to preserve focus and drafts.
const stageRows = new Map();
let editingStage = null; // '' means adding a new stage
let stageEditorInitial = null;
let deletingStage = null;
let deletingStagePending = false;
let stageDeleteError = '';
let savingStage = false;
let stageDisconnected = false;
let stageConnectionCheck = 0;

function updateStageConnection() {
  const connEl = $('stage-connection');
  if (connEl) {
    connEl.textContent = stageDisconnected ? t('stageOffline') : '';
    connEl.classList.toggle('hidden', !stageDisconnected);
  }
  const saveBtn = $('stage-save');
  const cancelBtn = $('stage-cancel');
  const titleEl = $('stage-title');
  const noteEl = $('stage-note');
  if (saveBtn) saveBtn.disabled = stageDisconnected || savingStage;
  if (cancelBtn) cancelBtn.disabled = savingStage;
  if (titleEl) titleEl.readOnly = savingStage;
  if (noteEl) noteEl.readOnly = savingStage;
}

async function checkStageConnection() {
  const check = ++stageConnectionCheck;
  let disconnected = false;
  if (!navigator.onLine) {
    // Losing internet does not necessarily make the loopback server unreachable.
    try { disconnected = !(await fetch('/api/state', { cache: 'no-store' })).ok; }
    catch { disconnected = true; }
  }
  if (check === stageConnectionCheck) {
    stageDisconnected = disconnected;
    updateStageConnection();
  }
}

function readStageEditor() {
  return { title: $('stage-title')?.value || '', note: $('stage-note')?.value || '' };
}

function trimStageField(value) {
  // Match Python str.strip(), including its four additional control characters.
  return String(value || '').replace(/^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu, '');
}

function showStageError(key) {
  const error = $('stage-error');
  if (error) {
    error.dataset.key = key;
    error.textContent = t(key);
  }
  $(key === 'stageNoteTooLong' ? 'stage-note' : 'stage-title')?.focus();
}

function openStageDelete(id) {
  if (deletingStage !== null || deletingStagePending || editingStage !== null || savingStage || !stageRows.has(id)) return;
  deletingStage = id;
  stageDeleteError = '';
  const confirm = $('stage-delete-confirm');
  if (confirm) {
    stageRows.get(id).row.append(confirm);
    confirm.classList.remove('hidden');
  }
  renderStages(ui.serverState, t('statusNames'));
  $('stage-delete-cancel')?.focus();
}

function closeStageDelete() {
  const id = deletingStage;
  deletingStage = null;
  stageDeleteError = '';
  const confirm = $('stage-delete-confirm');
  if (confirm) {
    confirm.classList.add('hidden');
    $('stage-editor-home')?.append(confirm);
  }
  if (ui.serverState) renderStages(ui.serverState, t('statusNames'));
  (stageRows.get(id)?.remove || stageRows.get(ui.serverState?.active_stage)?.pick)?.focus();
}

function openStageEditor(id) {
  if (deletingStage !== null || deletingStagePending || savingStage) return;
  const stage = ui.serverState?.stages?.[id];
  editingStage = id;
  const editor = $('stage-editor');
  const host = stageRows.get(id)?.row || $('stage-editor-home');
  if (editor && host) host.append(editor);
  if ($('stage-title')) $('stage-title').value = stage ? (stage.title || stage.short) : '';
  if ($('stage-note')) $('stage-note').value = stage?.note || '';
  stageEditorInitial = stage ? readStageEditor() : null;
  if ($('stage-error')) {
    $('stage-error').dataset.key = '';
    $('stage-error').textContent = '';
  }
  editor?.classList.remove('hidden');
  if (ui.serverState) renderStages(ui.serverState, t('statusNames'));
  $('stage-title')?.focus();
  $('stage-title')?.select();
  checkStageConnection();
}

function closeStageEditor() {
  const trigger = stageRows.get(editingStage)?.edit || $('stage-add');
  editingStage = null;
  stageEditorInitial = null;
  const editor = $('stage-editor');
  editor?.classList.add('hidden');
  if (editor) $('stage-editor-home')?.append(editor);
  if (ui.serverState) renderStages(ui.serverState, t('statusNames'));
  trigger?.focus();
}

function renderStages(S, statusNames) {
  const stages = Object.values(S.stages);
  const stageLocked = editingStage !== null || deletingStage !== null || deletingStagePending;

  const stCountEl = $('left-stages-count');
  if (stCountEl) stCountEl.textContent = String(stages.length);

  const addBtn = $('stage-add');
  if (addBtn) {
    addBtn.textContent = t('stageAdd');
    addBtn.disabled = stageLocked;
  }
  if ($('stage-title-label')) $('stage-title-label').textContent = t('stageTitle');
  if ($('stage-note-label')) $('stage-note-label').textContent = t('stageNote');
  if ($('stage-save')) $('stage-save').textContent = t('stageSave');
  if ($('stage-cancel')) $('stage-cancel').textContent = t('stageCancel');
  updateStageConnection();
  const error = $('stage-error');
  if (error) error.textContent = error.dataset.key ? t(error.dataset.key) : '';

  const stagesEl = $('left-stages');
  if (stagesEl) {
    for (const s of stages) {
      let elements = stageRows.get(s.id);
      if (!elements) {
        const row = document.createElement('div');
        row.className = 'stage-row-wrap';
        row.innerHTML = `<div class="stage-row"><button type="button" class="stage-row-btn"><span class="stage-row-top"><span class="stage-row-left"><span class="stage-dot"></span><span class="stage-row-code mono"></span><span class="stage-row-label stage-text"></span></span><span class="stage-row-status"></span></span><span class="stage-note stage-text hidden"></span></button><button type="button" class="btn stage-edit"></button><button type="button" class="btn stage-delete"></button></div>`;
        const [pick, edit, remove] = row.querySelectorAll('button');
        pick.dataset.lst = s.id;
        pick.addEventListener('click', () => StudioAPI.selectStage(s.id));
        edit.addEventListener('click', () => openStageEditor(s.id));
        remove.addEventListener('click', () => openStageDelete(s.id));
        const dot = pick.querySelector('.stage-dot');
        const code = pick.querySelector('.stage-row-code');
        const label = pick.querySelector('.stage-row-label');
        const status = pick.querySelector('.stage-row-status');
        const note = pick.querySelector('.stage-note');
        stagesEl.append(row);
        elements = { row, pick, edit, remove, dot, code, label, status, note };
        stageRows.set(s.id, elements);
      }
      const { pick, edit, remove, dot, code, label, status, note } = elements;
      const dotCls = (s.status === 'passed' || s.status === 'done')
        ? 'ok'
        : ((s.status === 'blocked' || s.status === 'review') ? 'warn' : 'idle');
      const customTitle = isCustomStageTitle(s);
      const displayLabel = getStageDisplayTitle(s);
      const rawTitle = s.title || s.short;

      dot.className = `stage-dot ${dotCls}`;
      code.textContent = customTitle ? '' : s.short;
      code.classList.toggle('hidden', customTitle);
      label.textContent = displayLabel;
      const stTxt = (statusNames && statusNames[s.status]) || s.status_text;
      status.className = `stage-row-status ${dotCls}`;
      status.textContent = stTxt;

      note.textContent = s.note || '';
      note.classList.toggle('hidden', !s.note);

      pick.title = s.note ? `${rawTitle}\n${s.note}` : rawTitle;
      pick.classList.toggle('active', s.id === S.active_stage);
      pick.setAttribute('aria-pressed', String(s.id === S.active_stage));

      edit.textContent = t('stageEdit');
      edit.setAttribute('aria-label', `${t('stageEdit')}: ${rawTitle}`);
      edit.disabled = stageLocked;

      remove.textContent = t('stageDelete');
      remove.setAttribute('aria-label', `${t('stageDelete')}: ${rawTitle}`);
      remove.disabled = stageLocked || stages.length <= 1;
      remove.title = stages.length <= 1 ? t('stageDeleteLast') : '';
    }

    for (const [id, entry] of stageRows) {
      if (!Object.hasOwn(S.stages, id)) {
        if (editingStage === id) closeStageEditor();
        if (deletingStage === id) closeStageDelete();
        entry.row.remove();
        stageRows.delete(id);
      }
    }
  }

  const target = deletingStage !== null ? S.stages[deletingStage] : null;
  if (deletingStage !== null && target) {
    const delLabel = $('stage-delete-label');
    const delAccept = $('stage-delete-accept');
    const delCancel = $('stage-delete-cancel');
    const delErr = $('stage-delete-error');
    if (delLabel) delLabel.textContent = `${t('stageDeletePrompt')}: ${target.title || target.short}?`;
    if (delAccept) {
      delAccept.textContent = t('stageDeleteAccept');
      delAccept.disabled = deletingStagePending;
    }
    if (delCancel) {
      delCancel.textContent = t('stageDeleteCancel');
      delCancel.disabled = deletingStagePending;
    }
    if (delErr) delErr.textContent = stageDeleteError ? t(stageDeleteError) : '';
  }
}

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
  const statusNames = t('statusNames');

  $('bl-exe').textContent = bl.executable_label || '-';
  $('bl-ver').textContent = bl.version === 'pending_probe' ? t('blPendingProbe') : (bl.version || '-');
  $('bl-dev').textContent = bl.cycles_device || '-';

  renderStages(S, statusNames);

  const snapTag = $('left-snap-tag');
  if (snapTag) {
    snapTag.textContent = isCustomStageTitle(st) ? (st.title || st.short) : st.short;
    snapTag.title = st.note || st.title || st.short;
    snapTag.classList.add('stage-text');
  }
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

  window.addEventListener('online', checkStageConnection);
  window.addEventListener('offline', checkStageConnection);

  $('stage-add')?.addEventListener('click', () => openStageEditor(''));
  $('stage-cancel')?.addEventListener('click', closeStageEditor);
  $('stage-editor')?.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    if (e.key === 'Escape' && !savingStage) {
      e.preventDefault();
      e.stopPropagation();
      closeStageEditor();
    }
  });
  $('stage-editor')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (editingStage === null || $('stage-save')?.disabled) return;
    const id = editingStage;
    const fields = readStageEditor();
    if (!trimStageField(fields.title)) {
      showStageError('stageTitleRequired');
      return;
    }
    if (stageEditorInitial) {
      // An untouched field may have been updated by another client.
      for (const key of Object.keys(fields)) {
        if (trimStageField(fields[key]) === trimStageField(stageEditorInitial[key])) delete fields[key];
      }
      if (!Object.keys(fields).length) {
        closeStageEditor();
        return;
      }
    }
    savingStage = true;
    updateStageConnection();
    try {
      const stage = id ? await StudioAPI.updateStage(id, fields) : await StudioAPI.createStage(fields);
      if (ui.serverState?.stages && (!id || Object.hasOwn(ui.serverState.stages, id))) {
        ui.serverState.stages[stage.id] = stage;
      }
      closeStageEditor();
      renderAll();
    } catch (err) {
      const key = [
        'stageTitleRequired',
        'stageTitleTooLong',
        'stageNoteTooLong',
        'stageEditInvalid',
        'stageNotFound',
      ].includes(err.message)
        ? err.message
        : 'stageSaveFailed';
      showStageError(key);
    } finally {
      savingStage = false;
      updateStageConnection();
    }
  });

  $('stage-delete-cancel')?.addEventListener('click', closeStageDelete);
  $('stage-delete-confirm')?.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !e.isComposing && !deletingStagePending) {
      e.preventDefault();
      e.stopPropagation();
      closeStageDelete();
    }
  });
  $('stage-delete-accept')?.addEventListener('click', async () => {
    if (deletingStage === null || deletingStagePending) return;
    const id = deletingStage;
    deletingStagePending = true;
    stageDeleteError = '';
    if (ui.serverState) renderStages(ui.serverState, t('statusNames'));
    try {
      const result = await StudioAPI.deleteStage(id);
      if (ui.serverState?.stages) {
        delete ui.serverState.stages[id];
        if (ui.serverState.active_stage === id) {
          ui.serverState.active_stage = Object.hasOwn(ui.serverState.stages, result.active_stage)
            ? result.active_stage
            : Object.keys(ui.serverState.stages)[0];
        }
      }
    } catch (err) {
      stageDeleteError = err.message === 'stageNotFound'
        ? 'stageDeleteNotFound'
        : ['stageDeleteLast', 'stageDeleteBusy', 'stageDeleteHasRecords'].includes(err.message)
          ? err.message
          : 'stageDeleteFailed';
    } finally {
      deletingStagePending = false;
      renderAll();
      if (deletingStage === id) $('stage-delete-accept')?.focus();
    }
  });

  onRender(renderLeftRail);
}
