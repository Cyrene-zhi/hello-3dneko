/* Hello 3DNeko Studio — Unified Job & MCP Live Monitor Module */

import { StudioAPI } from '../core/api.js';
import { $, StudioApp, escHtml, onRender, onSSE, toast, ui } from '../core/store.js';

const state = {
  filter: 'all', // all | mcp | logs
};

function statusBadge(st) {
  if (['completed', 'delivered', 'ok'].includes(st)) return 'badge-ok';
  if (['running', 'queued', 'queued_mcp', 'interrupted_recoverable', 'blocked'].includes(st)) return 'badge-warn';
  if (['failed', 'error', 'cancelled', 'interrupted'].includes(st)) return 'badge-err';
  return '';
}

function computePercent(job) {
  const p = job.progress || {};
  if (typeof p.percent === 'number' && Number.isFinite(p.percent)) {
    return Math.max(0, Math.min(100, Math.round(p.percent)));
  }
  if (typeof p.max_iters === 'number' && p.max_iters > 0 && typeof p.completed_iters === 'number') {
    return Math.max(5, Math.min(100, Math.round((p.completed_iters / p.max_iters) * 100)));
  }
  if (['completed', 'delivered'].includes(job.status)) return 100;
  if (job.status === 'running') return 40;
  return 0;
}

function renderMonitor(S) {
  if (!S) return;
  const isEn = ui.lang === 'en';
  const jobs = Array.isArray(S.active_jobs) ? [...S.active_jobs].reverse() : [];
  const runningCount = jobs.filter((j) => j.status === 'running').length;
  const hold = Boolean(S.mcp_dispatch_hold);
  const cb = S.circuit_breaker || {};

  // Topbar monitor button badge
  const topBtn = $('btn-open-monitor');
  if (topBtn) {
    const label = isEn ? 'Monitor' : '任务监控';
    const suffix = hold
      ? (isEn ? ' · HOLD' : ' · 已暂停')
      : (runningCount > 0 ? ` (${runningCount})` : '');
    topBtn.textContent = label + suffix;
    topBtn.classList.toggle('btn-active', runningCount > 0 || hold);
  }

  // Hold toggle & circuit breaker bar
  const holdBtn = $('btn-mcp-hold');
  if (holdBtn) {
    holdBtn.textContent = hold
      ? (isEn ? 'MCP Hold: ON (Resume)' : 'MCP 派发已暂停（点击恢复）')
      : (isEn ? 'MCP Hold: OFF' : 'MCP 派发：运行中');
    holdBtn.className = `btn ${hold ? 'btn-danger' : ''}`;
  }

  const cbPill = $('cb-status-pill');
  const cbResetBtn = $('btn-cb-reset');
  if (cbPill) {
    const tripped = Boolean(cb.tripped);
    cbPill.textContent = tripped
      ? (isEn ? `Breaker Tripped (${cb.consecutive_failures || 0})` : `付费熔断中 (${cb.consecutive_failures || 0})`)
      : (isEn ? `API Guard OK (${cb.recent_calls || 0}/${cb.max_calls_in_window || 10})` : `付费护栏正常 (${cb.recent_calls || 0}/${cb.max_calls_in_window || 10})`);
    cbPill.className = `badge mono ${tripped ? 'badge-err' : 'badge-ok'}`;
    if (cbResetBtn) cbResetBtn.classList.toggle('hidden', !tripped);
  }

  // Job cards
  const jobsWrap = $('monitor-jobs-list');
  if (jobsWrap) {
    if (!jobs.length) {
      jobsWrap.innerHTML = `<div style="font-size:12px;color:var(--fg-secondary);padding:10px;border:1px dashed var(--border);border-radius:8px">${isEn ? 'No active or recent jobs yet.' : '暂无进行中或历史任务，触发三视图、AI 3D 建模、Blender 或 MCP 任务后会实时显示在这里。'}</div>`;
    } else {
      jobsWrap.innerHTML = jobs.slice(0, 8).map((job) => {
        const pct = computePercent(job);
        const phase = (job.progress && (job.progress.detail || job.progress.phase)) || job.status;
        const canCancel = job.status === 'running';
        const canResume = job.status === 'interrupted_recoverable' && job.external_id;
        const outAsset = job.output_asset || (job.result && job.result.primary_asset) || '';
        return `
          <div class="ticket-item" style="gap:5px">
            <div class="between" style="gap:6px">
              <div class="row" style="gap:5px;min-width:0;flex-wrap:wrap">
                <span class="mono" style="font-size:11px;font-weight:700">${escHtml(job.id)}</span>
                <span class="badge" style="font-size:10px;padding:1px 5px">${escHtml(job.provider || job.kind)}</span>
                <span class="badge" style="font-size:10px;padding:1px 5px">${escHtml(job.source || 'ui')}</span>
              </div>
              <span class="badge ${statusBadge(job.status)}" style="font-size:10px;padding:1px 6px">${escHtml(job.status)}</span>
            </div>
            <div style="height:5px;background:var(--border);border-radius:999px;overflow:hidden">
              <div style="width:${pct}%;height:100%;background:var(--primary);transition:width 0.25s ease"></div>
            </div>
            <div class="between" style="font-size:11px;color:var(--fg-secondary)">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(phase)}</span>
              <span class="mono">${pct}%</span>
            </div>
            ${job.external_id ? `<div class="mono muted-text" style="font-size:10px">ID: ${escHtml(job.external_id)}</div>` : ''}
            ${job.error ? `<div style="font-size:11px;color:var(--error);word-break:break-word">${escHtml(job.error)}</div>` : ''}
            <div class="row" style="justify-content:flex-end;gap:5px">
              ${canCancel ? `<button type="button" data-mcancel="${escHtml(job.id)}" class="btn btn-danger" style="padding:2px 7px;font-size:11px">${isEn ? 'Cancel' : '中止'}</button>` : ''}
              ${canResume ? `<button type="button" data-mresume="${escHtml(job.id)}" class="btn btn-primary" style="padding:2px 7px;font-size:11px">${isEn ? 'Resume Poll' : '恢复拉取'}</button>` : ''}
              ${outAsset ? `<button type="button" data-mbind="${escHtml(outAsset)}" data-mstage="${escHtml(job.stage_id || '')}" class="btn" style="padding:2px 7px;font-size:11px">${isEn ? 'Load Asset' : '载入舞台'}</button>` : ''}
            </div>
          </div>
        `;
      }).join('');

      jobsWrap.querySelectorAll('[data-mcancel]').forEach((b) => {
        b.addEventListener('click', () => StudioAPI.cancelJob(b.dataset.mcancel).catch((e) => toast(e.message, true)));
      });
      jobsWrap.querySelectorAll('[data-mresume]').forEach((b) => {
        b.addEventListener('click', () => StudioAPI.resumeModelingJob(b.dataset.mresume).then(() => toast(isEn ? 'Resumed polling' : '已恢复轮询')).catch((e) => toast(e.message, true)));
      });
      jobsWrap.querySelectorAll('[data-mbind]').forEach((b) => {
        b.addEventListener('click', () => {
          const input = $('bl-input-path');
          if (input) input.value = b.dataset.mbind || '';
          toast(isEn ? 'Asset path loaded into stage input' : '产物路径已填入舞台模型输入框');
        });
      });
    }
  }

  // MCP activity & SSE logs timeline
  const mcpItems = Array.isArray(S.mcp_activity) ? S.mcp_activity : [];

  document.querySelectorAll('[data-mflt]').forEach((b) => {
    b.classList.toggle('btn-active', b.dataset.mflt === state.filter);
  });

  const mcpWrap = $('monitor-mcp-list');
  if (mcpWrap) {
    const showMcp = state.filter === 'all' || state.filter === 'mcp';
    mcpWrap.classList.toggle('hidden', !showMcp);
    if (showMcp) {
      mcpWrap.innerHTML = mcpItems.length
        ? mcpItems.slice(0, 20).map((ev) => `
            <div class="log-item">
              <div class="between" style="margin-bottom:2px;gap:6px">
                <span class="mono" style="font-weight:600;color:var(--primary)">MCP · ${escHtml(ev.tool_name)}</span>
                <div class="row" style="gap:4px">
                  <span class="badge ${statusBadge(ev.status)}" style="font-size:10px;padding:0 5px">${escHtml(ev.status)}</span>
                  <span class="muted-text mono" style="font-size:10px">${ev.duration_ms}ms · ${escHtml(ev.ts)}</span>
                </div>
              </div>
              ${ev.linked_job_id ? `<div class="mono" style="font-size:10px;color:var(--fg-secondary)">Job: ${escHtml(ev.linked_job_id)}</div>` : ''}
              <div style="font-size:11px;color:var(--fg-secondary);word-break:break-word">${escHtml(ev.result_summary || ev.args_summary || '')}</div>
            </div>
          `).join('')
        : `<div style="font-size:11px;color:var(--fg-secondary);padding:8px;border:1px dashed var(--border);border-radius:8px">${isEn ? 'No MCP tool calls recorded yet.' : '暂无外部 MCP 工具调用记录。'}</div>`;
    }
  }

  const streamWrap = $('stream-list');
  if (streamWrap) {
    streamWrap.classList.toggle('hidden', state.filter === 'mcp');
  }
}

export function initMonitor() {
  $('btn-open-monitor')?.addEventListener('click', () => StudioApp.switchRightTab('stream'));

  $('btn-mcp-hold')?.addEventListener('click', async () => {
    const cur = Boolean(ui.serverState?.mcp_dispatch_hold);
    try { await StudioAPI.setMcpHold(!cur); } catch (e) { toast(e.message, true); }
  });

  $('btn-cb-reset')?.addEventListener('click', async () => {
    try {
      await StudioAPI.resetCircuitBreaker();
      toast(ui.lang === 'en' ? 'Circuit breaker reset' : '已复位付费熔断器');
    } catch (e) { toast(e.message, true); }
  });

  document.querySelectorAll('[data-mflt]').forEach((b) => {
    b.addEventListener('click', () => {
      state.filter = b.dataset.mflt || 'all';
      renderMonitor(ui.serverState);
    });
  });

  onSSE('mcp_activity', (ev) => {
    const S = ui.serverState;
    if (!S || !ev) return;
    if (!Array.isArray(S.mcp_activity)) S.mcp_activity = [];
    S.mcp_activity.unshift(ev);
    S.mcp_activity = S.mcp_activity.slice(0, 50);
    renderMonitor(S);
  });

  onSSE('job', (job) => {
    const S = ui.serverState;
    if (!S || !job) return;
    if (!Array.isArray(S.active_jobs)) S.active_jobs = [];
    const idx = S.active_jobs.findIndex((j) => j.id === job.id);
    if (idx >= 0) S.active_jobs[idx] = job;
    else S.active_jobs.push(job);
    S.active_jobs = S.active_jobs.slice(-16);
    renderMonitor(S);
  });

  onRender((S) => renderMonitor(S));
}
