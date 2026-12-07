/* Hello 3DNeko Studio — Unified Job & MCP Live Monitor Module (Zero-CDN) */
(function () {
  const app = window.StudioApp;
  if (!app) return;

  const state = {
    filter: 'all', // all | mcp | logs
  };

  function el(id) {
    return document.getElementById(id);
  }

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
    const isEn = app.getLang() === 'en';
    const esc = app.escHtml;
    const jobs = Array.isArray(S.active_jobs) ? [...S.active_jobs].reverse() : [];
    const runningCount = jobs.filter((j) => j.status === 'running').length;
    const hold = Boolean(S.mcp_dispatch_hold);
    const cb = S.circuit_breaker || {};

    // Topbar monitor button badge
    const topBtn = el('btn-open-monitor');
    if (topBtn) {
      const label = isEn ? 'Monitor' : '任务监控';
      const suffix = hold
        ? (isEn ? ' · HOLD' : ' · 已暂停')
        : (runningCount > 0 ? ` (${runningCount})` : '');
      topBtn.textContent = label + suffix;
      topBtn.classList.toggle('btn-active', runningCount > 0 || hold);
    }

    // Hold toggle & circuit breaker bar
    const holdBtn = el('btn-mcp-hold');
    if (holdBtn) {
      holdBtn.textContent = hold
        ? (isEn ? 'MCP Hold: ON (Resume)' : 'MCP 派发已暂停（点击恢复）')
        : (isEn ? 'MCP Hold: OFF' : 'MCP 派发：运行中');
      holdBtn.className = `btn ${hold ? 'btn-danger' : ''}`;
    }

    const cbPill = el('cb-status-pill');
    const cbResetBtn = el('btn-cb-reset');
    if (cbPill) {
      const tripped = Boolean(cb.tripped);
      cbPill.textContent = tripped
        ? (isEn ? `Breaker Tripped (${cb.consecutive_failures || 0})` : `付费熔断中 (${cb.consecutive_failures || 0})`)
        : (isEn ? `API Guard OK (${cb.recent_calls || 0}/${cb.max_calls_in_window || 10})` : `付费护栏正常 (${cb.recent_calls || 0}/${cb.max_calls_in_window || 10})`);
      cbPill.className = `badge mono ${tripped ? 'badge-err' : 'badge-ok'}`;
      if (cbResetBtn) cbResetBtn.classList.toggle('hidden', !tripped);
    }

    // Job cards
    const jobsWrap = el('monitor-jobs-list');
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
                  <span class="mono" style="font-size:11px;font-weight:700">${esc(job.id)}</span>
                  <span class="badge" style="font-size:10px;padding:1px 5px">${esc(job.provider || job.kind)}</span>
                  <span class="badge" style="font-size:10px;padding:1px 5px">${esc(job.source || 'ui')}</span>
                </div>
                <span class="badge ${statusBadge(job.status)}" style="font-size:10px;padding:1px 6px">${esc(job.status)}</span>
              </div>
              <div style="height:5px;background:var(--border);border-radius:999px;overflow:hidden">
                <div style="width:${pct}%;height:100%;background:var(--primary);transition:width 0.25s ease"></div>
              </div>
              <div class="between" style="font-size:11px;color:var(--fg-secondary)">
                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(phase)}</span>
                <span class="mono">${pct}%</span>
              </div>
              ${job.external_id ? `<div class="mono muted-text" style="font-size:10px">ID: ${esc(job.external_id)}</div>` : ''}
              ${job.error ? `<div style="font-size:11px;color:var(--danger);word-break:break-word">${esc(job.error)}</div>` : ''}
              <div class="row" style="justify-content:flex-end;gap:5px">
                ${canCancel ? `<button type="button" data-mcancel="${esc(job.id)}" class="btn btn-danger" style="padding:2px 7px;font-size:11px">${isEn ? 'Cancel' : '中止'}</button>` : ''}
                ${canResume ? `<button type="button" data-mresume="${esc(job.id)}" class="btn btn-primary" style="padding:2px 7px;font-size:11px">${isEn ? 'Resume Poll' : '恢复拉取'}</button>` : ''}
                ${outAsset ? `<button type="button" data-mbind="${esc(outAsset)}" data-mstage="${esc(job.stage_id || '')}" class="btn" style="padding:2px 7px;font-size:11px">${isEn ? 'Load Asset' : '载入舞台'}</button>` : ''}
              </div>
            </div>
          `;
        }).join('');

        jobsWrap.querySelectorAll('[data-mcancel]').forEach((b) => {
          b.addEventListener('click', () => app.api(`/api/jobs/${encodeURIComponent(b.dataset.mcancel)}/cancel`, { method: 'POST', body: '{}' }).catch((e) => app.toast(e.message, true)));
        });
        jobsWrap.querySelectorAll('[data-mresume]').forEach((b) => {
          b.addEventListener('click', () => app.api(`/api/modeling/jobs/${encodeURIComponent(b.dataset.mresume)}/resume`, { method: 'POST', body: '{}' }).then(() => app.toast(isEn ? 'Resumed polling' : '已恢复轮询')).catch((e) => app.toast(e.message, true)));
        });
        jobsWrap.querySelectorAll('[data-mbind]').forEach((b) => {
          b.addEventListener('click', () => {
            const input = el('bl-input-path');
            if (input) input.value = b.dataset.mbind || '';
            app.toast(isEn ? 'Asset path loaded into stage input' : '产物路径已填入舞台模型输入框');
          });
        });
      }
    }

    // MCP activity & SSE logs timeline
    const mcpItems = Array.isArray(S.mcp_activity) ? S.mcp_activity : [];
    const logs = Array.isArray(S.logs) ? S.logs : [];

    document.querySelectorAll('[data-mflt]').forEach((b) => {
      b.classList.toggle('btn-active', b.dataset.mflt === state.filter);
    });

    const mcpWrap = el('monitor-mcp-list');
    if (mcpWrap) {
      const showMcp = state.filter === 'all' || state.filter === 'mcp';
      mcpWrap.classList.toggle('hidden', !showMcp);
      if (showMcp) {
        mcpWrap.innerHTML = mcpItems.length
          ? mcpItems.slice(0, 20).map((ev) => `
              <div class="log-item">
                <div class="between" style="margin-bottom:2px;gap:6px">
                  <span class="mono" style="font-weight:600;color:var(--primary)">MCP · ${esc(ev.tool_name)}</span>
                  <div class="row" style="gap:4px">
                    <span class="badge ${statusBadge(ev.status)}" style="font-size:10px;padding:0 5px">${esc(ev.status)}</span>
                    <span class="muted-text mono" style="font-size:10px">${ev.duration_ms}ms · ${esc(ev.ts)}</span>
                  </div>
                </div>
                ${ev.linked_job_id ? `<div class="mono" style="font-size:10px;color:var(--fg-secondary)">Job: ${esc(ev.linked_job_id)}</div>` : ''}
                <div style="font-size:11px;color:var(--fg-secondary);word-break:break-word">${esc(ev.result_summary || ev.args_summary || '')}</div>
              </div>
            `).join('')
          : `<div style="font-size:11px;color:var(--fg-secondary);padding:8px;border:1px dashed var(--border);border-radius:8px">${isEn ? 'No MCP tool calls recorded yet.' : '暂无外部 MCP 工具调用记录。'}</div>`;
      }
    }

    const streamWrap = el('stream-list');
    if (streamWrap) {
      streamWrap.classList.toggle('hidden', state.filter === 'mcp');
    }
  }

  function bindEvents() {
    const topBtn = el('btn-open-monitor');
    if (topBtn) {
      topBtn.addEventListener('click', () => {
        app.switchRightTab('stream');
      });
    }
    const holdBtn = el('btn-mcp-hold');
    if (holdBtn) {
      holdBtn.addEventListener('click', async () => {
        const cur = Boolean(app.getState()?.mcp_dispatch_hold);
        try {
          await app.api('/api/mcp/hold', { method: 'POST', body: JSON.stringify({ hold: !cur }) });
        } catch (e) { app.toast(e.message, true); }
      });
    }
    const cbReset = el('btn-cb-reset');
    if (cbReset) {
      cbReset.addEventListener('click', async () => {
        try {
          await app.api('/api/circuit-breaker/reset', { method: 'POST', body: '{}' });
          app.toast(app.getLang() === 'en' ? 'Circuit breaker reset' : '已复位付费熔断器');
        } catch (e) { app.toast(e.message, true); }
      });
    }
    document.querySelectorAll('[data-mflt]').forEach((b) => {
      b.addEventListener('click', () => {
        state.filter = b.dataset.mflt || 'all';
        renderMonitor(app.getState());
      });
    });

    app.onSSE('mcp_activity', (ev) => {
      const S = app.getState();
      if (!S) return;
      if (!Array.isArray(S.mcp_activity)) S.mcp_activity = [];
      S.mcp_activity.unshift(ev);
      S.mcp_activity = S.mcp_activity.slice(0, 50);
      renderMonitor(S);
    });
    app.onSSE('job', (job) => {
      const S = app.getState();
      if (!S) return;
      if (!Array.isArray(S.active_jobs)) S.active_jobs = [];
      const idx = S.active_jobs.findIndex((j) => j.id === job.id);
      if (idx >= 0) S.active_jobs[idx] = job;
      else S.active_jobs.push(job);
      S.active_jobs = S.active_jobs.slice(-16);
      renderMonitor(S);
    });
  }

  app.onRender((S) => renderMonitor(S));
  bindEvents();
})();
