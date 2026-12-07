/* Hello 3DNeko Studio — First-Run Onboarding Deployment Gate Module */

import { StudioAPI } from '../core/api.js';
import {
  $,
  fmtMs,
  getAgent,
  onRender,
  runHelloPing,
  runMcpPing,
  runProbe,
  t,
  toggleLang,
  toggleTheme,
  ui,
} from '../core/store.js';
import { renderModelPicker } from './model_picker.js';
import { playHelloNekoSplash } from './splash.js';

function buildOnboardingPrompt(S) {
  const chk = S.onboarding_checks || {};
  const bl = S.blender || {};
  const ag = getAgent();
  if (ui.lang === 'en') {
    return [
      'If you are an AI Agent, please complete the deployment of this Hello 3DNeko Studio:',
      `- Studio URL: ${window.location.origin}  |  MCP Endpoint: ${window.location.origin}/mcp`,
      `- Check 1 [Headless Blender]: ${chk.blender_ok ? `PASS (v${bl.version}, ${bl.cycles_device})` : 'INCOMPLETE — ensure Blender 4.x/5.x is installed and HELLO_3DNEKO_BLENDER_EXE is exported, then call POST /api/blender/probe.'}`,
      `- Check 2 [Agent / MCP Handshake]: ${chk.agent_ok ? `PASS (${S.last_handshake.agent_name}, ${fmtMs(S.last_handshake.latency_ms)})` : 'INCOMPLETE — select an installed CLI (codex/claude/gemini) or connect via MCP (python run_pipeline.py studio-mcp), then verify POST /api/agents/ping.'}`,
      `- Active Agent: ${ag.name} (${ag.protocol})  |  Selected Model: ${(S.active_models && S.active_models[ag.id]) || 'default'}`,
      'Once both checks return PASS, the Studio unlocks automatically.',
    ].join('\n');
  }
  return [
    '如果你是 AI Agent，请协助用户完成此 Hello 3DNeko Studio 的本地部署与联调：',
    `- Studio 地址：${window.location.origin}  |  MCP 端点：${window.location.origin}/mcp`,
    `- 检验 1 [无头 Blender]：${chk.blender_ok ? `已通过（v${bl.version} · ${bl.cycles_device}）` : '未通过 — 请确认本机已安装 Blender 4.x/5.x 并设置环境变量 HELLO_3DNEKO_BLENDER_EXE，然后调用 POST /api/blender/probe 验证。'}`,
    `- 检验 2 [Agent / MCP 握手]：${chk.agent_ok ? `已通过（${S.last_handshake.agent_name} · ${fmtMs(S.last_handshake.latency_ms)}）` : '未通过 — 请确认已安装可用 CLI（codex / claude / gemini）或通过 MCP 接入（python run_pipeline.py studio-mcp），并完成 POST /api/agents/ping 握手。'}`,
    `- 当前选中 Agent：${ag.name}（${ag.protocol}） |  当前模型：${(S.active_models && S.active_models[ag.id]) || '默认配置'}`,
    '两项检验全部亮绿灯后，点击「进入工作台」即可解锁使用。',
  ].join('\n');
}

function renderOnboarding(S) {
  const ag = getAgent();
  if (!ag) return;
  const chk = S.onboarding_checks || { blender_ok: false, agent_ok: false, ready: false };
  const activeModel = (S.active_models && S.active_models[ag.id]) || '';
  const activeEffort = (S.active_efforts && S.active_efforts[ag.id]) || '';

  const passCount = (chk.blender_ok ? 1 : 0) + (chk.agent_ok ? 1 : 0);
  $('ob-gate-summary').textContent = `${passCount} / 2 ${ui.lang === 'en' ? 'Passed' : '通过'}`;
  $('ob-gate-summary').className = `badge mono ${chk.ready ? 'badge-ok' : 'badge-warn'}`;
  $('ob-agent-instructions').textContent = buildOnboardingPrompt(S);

  const bl = S.blender || {};
  $('ob-card-blender').classList.toggle('ok', chk.blender_ok);
  $('ob-chk1-badge').textContent = chk.blender_ok ? t('obPassed') : t('obUnchecked');
  $('ob-chk1-badge').className = `badge ${chk.blender_ok ? 'badge-ok' : 'badge-warn'}`;
  $('ob-bl-exe').textContent = bl.executable_label || '-';
  const blVerDisplay = bl.probed
    ? `v${bl.version} · ${bl.cycles_device}`
    : (bl.version === 'pending_probe' ? t('blPendingProbe') : (bl.version || '-'));
  $('ob-bl-ver').textContent = blVerDisplay;

  $('ob-card-agent').classList.toggle('ok', chk.agent_ok);
  const hs = S.last_handshake;
  $('ob-chk2-badge').textContent = chk.agent_ok ? `${t('obPassed')} · ${fmtMs(hs.latency_ms)}` : t('obNotHandshaked');
  $('ob-chk2-badge').className = `badge mono ${chk.agent_ok ? 'badge-ok' : 'badge-warn'}`;

  $('ob-agent-select').innerHTML = S.agents.map((a) => `
    <option value="${a.id}">${a.name} (${a.available ? t('avail') : t('unavail')})</option>
  `).join('');
  $('ob-agent-select').value = ag.id;
  renderModelPicker($('ob-prism-mount'), ag, activeModel, activeEffort);

  if (hs) {
    $('ob-hs-reply').classList.remove('hidden');
    $('ob-hs-reply').textContent = `[${hs.agent_name} · ${fmtMs(hs.latency_ms)}] ${hs.reply}`;
  } else {
    $('ob-hs-reply').classList.add('hidden');
  }

  $('ob-btn-enter').disabled = !chk.ready;
  $('ob-btn-enter-text').textContent = chk.ready ? t('obEnterReady') : t('obEnterLocked');
  $('ob-lock-hint').textContent = chk.ready ? t('obLockHintReady') : t('obLockHintLocked');
}

export function initOnboarding() {
  $('ob-btn-replay')?.addEventListener('click', () => playHelloNekoSplash(true));
  $('ob-btn-theme')?.addEventListener('click', toggleTheme);
  $('ob-btn-lang')?.addEventListener('click', toggleLang);

  $('ob-btn-copy-guide')?.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('ob-agent-instructions').textContent); } catch {}
    $('ob-copy-guide-text').textContent = t('obCopied');
    setTimeout(() => { $('ob-copy-guide-text').textContent = t('obCopyGuide'); }, 1800);
  });
  $('ob-btn-probe')?.addEventListener('click', () => runProbe($('ob-btn-probe'), $('ob-btn-probe-text')));
  $('ob-agent-select')?.addEventListener('change', (e) => StudioAPI.selectAgent(e.target.value));
  $('ob-btn-hello')?.addEventListener('click', () => runHelloPing($('ob-btn-hello'), $('ob-btn-hello-text'), 'obHelloBtn'));
  $('ob-btn-mcp')?.addEventListener('click', runMcpPing);
  $('ob-btn-enter')?.addEventListener('click', async () => {
    try { await StudioAPI.completeOnboarding(); } catch (e) { alert(e.message); }
  });

  onRender(renderOnboarding);
}
