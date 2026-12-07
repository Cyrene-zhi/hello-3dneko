/* Hello 3DNeko Studio — Topbar, Stage Stepper & BYOA Agent Drawer Module */

import { StudioAPI } from '../core/api.js';
import {
  $,
  escHtml,
  fmtMs,
  getAgent,
  onRender,
  runHelloPing,
  runMcpPing,
  t,
  toast,
  toggleLang,
  toggleTheme,
} from '../core/store.js';
import { effortLabel, renderModelPicker } from './model_picker.js';

function closeAgentDrawer() {
  $('agent-drawer')?.classList.add('hidden');
  $('btn-agent-dock')?.classList.remove('is-open');
  $('btn-agent-dock')?.setAttribute('aria-expanded', 'false');
}

function renderTopbar(S) {
  const ag = getAgent();
  if (!ag) return;
  const bl = S.blender || {};
  const hs = S.last_handshake;
  const activeModel = (S.active_models && S.active_models[ag.id]) || '';
  const activeEffort = (S.active_efforts && S.active_efforts[ag.id]) || '';

  const blBadge = $('top-blender-badge');
  if (blBadge) {
    blBadge.textContent = bl.available
      ? `Blender: ${bl.probed ? 'v' + bl.version + ' · ' + bl.cycles_device : bl.executable_label}`
      : 'Blender Missing';
    blBadge.className = `badge ${bl.available ? 'badge-ok' : 'badge-err'}`;
  }

  // Stage stepper
  const stepperEl = $('stage-stepper');
  const stageList = Object.values(S.stages);
  const stepKey = stageList.map((s) => `${s.id}:${s.short}`).join('|');
  if (stepperEl) {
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
  }

  // Agent Dock summary pills
  $('dock-active-name').textContent = ag.name;
  $('dock-model-pill').textContent = activeModel || 'default';
  $('dock-effort-pill').textContent = effortLabel(activeEffort);
  const dState = $('dock-active-state');
  dState.textContent = ag.available ? (ag.kind === 'mcp' ? t('mcpOnline') : t('ready')) : t('notInstalled');
  dState.className = `badge ${ag.available ? 'badge-ok' : 'badge-warn'}`;

  // Model & Thinking Effort picker inside drawer
  renderModelPicker($('dr-prism-mount'), ag, activeModel, activeEffort);

  // Handshake pill & reply banner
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

  // Agent cards strip
  const cardsEl = $('agent-cards');
  if (cardsEl) {
    cardsEl.innerHTML = S.agents.map((a) => `
      <div data-ag="${escHtml(a.id)}" role="button" tabindex="0" class="agent-card ${a.id === S.active_agent ? 'selected' : ''}" title="${escHtml(a.protocol + ' · ' + a.desc)}">
        <span class="agent-dot ${a.available ? 'ok' : ''}"></span>
        <span class="agent-card-name">${escHtml(a.name)}</span>
        <span class="mono muted-text" style="font-size:10px">${escHtml(a.resolved_label || a.endpoint || a.protocol)}</span>
        ${!a.builtin ? `<button type="button" data-del-ag="${escHtml(a.id)}" class="btn" style="padding:1px 5px;font-size:10px">${t('del')}</button>` : ''}
      </div>
    `).join('');
    cardsEl.querySelectorAll('.agent-card').forEach((card) => {
      card.addEventListener('click', (e) => {
        if (e.target.closest('[data-del-ag]')) return;
        StudioAPI.selectAgent(card.dataset.ag);
      });
    });
    cardsEl.querySelectorAll('[data-del-ag]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        StudioAPI.deleteCustomAgent(btn.dataset.delAg);
      });
    });
  }
}

export function initTopbar() {
  $('btn-theme')?.addEventListener('click', toggleTheme);
  $('btn-lang')?.addEventListener('click', toggleLang);
  $('btn-open-setup')?.addEventListener('click', () => StudioAPI.resetOnboarding());

  $('btn-agent-dock')?.addEventListener('click', () => {
    const d = $('agent-drawer');
    if (!d) return;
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

  $('btn-toggle-add-agent')?.addEventListener('click', () => {
    $('custom-agent-form')?.classList.toggle('hidden');
    $('ca-name')?.focus();
  });
  $('btn-ca-cancel')?.addEventListener('click', () => $('custom-agent-form')?.classList.add('hidden'));
  $('btn-ca-save')?.addEventListener('click', async () => {
    try {
      await StudioAPI.upsertCustomAgent({
        name: $('ca-name').value.trim(),
        kind: $('ca-kind').value,
        command: $('ca-cmd').value.trim(),
        desc: $('ca-desc').value.trim(),
      });
      $('ca-name').value = '';
      $('ca-cmd').value = '';
      $('ca-desc').value = '';
      $('custom-agent-form').classList.add('hidden');
      toast('Saved custom Agent');
    } catch (e) { toast(e.message, true); }
  });

  $('btn-hello-agent')?.addEventListener('click', () => runHelloPing($('btn-hello-agent'), $('btn-hello-text'), 'helloBtn'));
  $('btn-test-mcp')?.addEventListener('click', runMcpPing);

  onRender(renderTopbar);
}
