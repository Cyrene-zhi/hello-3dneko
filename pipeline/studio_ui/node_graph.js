/* Hello 3DNeko Studio — Interactive Modular Node Graph Workbench (Zero-CDN) */
(function () {
  const app = window.StudioApp;
  if (!app) return;

  const DEFAULT_POSITIONS = {
    n_brief: { x: 28, y: 28 },
    n_turnaround: { x: 316, y: 28 },
    n_modeling: { x: 604, y: 28 },
    n_blender: { x: 28, y: 286 },
    n_mcp_pins: { x: 316, y: 286 },
    n_gate: { x: 604, y: 286 },
  };

  const DEFAULT_EDGES = [
    { id: 'e1', from: 'n_brief', to: 'n_turnaround', label: 'Prompt' },
    { id: 'e2', from: 'n_turnaround', to: 'n_modeling', label: '3x Views' },
    { id: 'e3', from: 'n_modeling', to: 'n_blender', label: 'Raw GLB' },
    { id: 'e4', from: 'n_blender', to: 'n_mcp_pins', label: 'Renders' },
    { id: 'e5', from: 'n_mcp_pins', to: 'n_blender', label: 'Fix Loop', loop: true },
    { id: 'e6', from: 'n_blender', to: 'n_gate', label: 'Clean Mesh' },
    { id: 'e7', from: 'n_mcp_pins', to: 'n_gate', label: 'Tickets' },
  ];

  const state = {
    positions: JSON.parse(JSON.stringify(DEFAULT_POSITIONS)),
    customEdges: [],
    hydratedLayout: false,
    selectedId: 'n_turnaround',
    zoom: 1,
    panX: 0,
    panY: 0,
    draggingNode: null,
    dragStartX: 0,
    dragStartY: 0,
    nodeStartX: 0,
    nodeStartY: 0,
    panning: false,
    panStartX: 0,
    panStartY: 0,
    panOriginX: 0,
    panOriginY: 0,
    linkingFrom: null,
    pointerWorldX: 0,
    pointerWorldY: 0,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function persistLayout() {
    app.api('/api/graph/layout', {
      method: 'POST',
      body: JSON.stringify({
        nodes: state.positions,
        custom_edges: state.customEdges,
      }),
    }).catch(() => {});
  }

  function hydrateFromServer(S) {
    if (state.hydratedLayout || !S || !S.graph_layout) return;
    const gl = S.graph_layout;
    if (gl.nodes && typeof gl.nodes === 'object') {
      Object.keys(DEFAULT_POSITIONS).forEach((id) => {
        const saved = gl.nodes[id];
        if (saved && typeof saved.x === 'number' && typeof saved.y === 'number') {
          state.positions[id] = { x: saved.x, y: saved.y };
        }
      });
    }
    if (Array.isArray(gl.custom_edges)) {
      state.customEdges = gl.custom_edges
        .filter((e) => e && e.from && e.to && e.from !== e.to)
        .map((e, i) => ({ id: `ce_${i}_${e.from}_${e.to}`, from: e.from, to: e.to, custom: true }));
    }
    state.hydratedLayout = true;
  }

  function findTurnaroundBundle(S, st) {
    if (st && st.turnaround_bundle) return st.turnaround_bundle;
    if (!S || !S.stages) return null;
    for (const s of Object.values(S.stages)) {
      if (s && s.turnaround_bundle) return s.turnaround_bundle;
    }
    return null;
  }

  function findLatestJob(S, category) {
    const jobs = Array.isArray(S?.active_jobs) ? S.active_jobs : [];
    for (let i = jobs.length - 1; i >= 0; i -= 1) {
      if (jobs[i].category === category) return jobs[i];
    }
    return null;
  }

  function buildNodeModels(S, st) {
    const isEn = app.getLang() === 'en';
    const bundle = findTurnaroundBundle(S, st);
    const modJob = findLatestJob(S, 'ai_3d_api');
    const blJob = findLatestJob(S, 'blender_geom');
    const lr = st ? st.latest_render : null;
    const sum = (lr && lr.summary) || {};
    const tickets = (st && Array.isArray(st.tickets)) ? st.tickets : [];
    const openTickets = tickets.filter((t) => (t.status || 'open') !== 'resolved').length;
    const checks = (st && Array.isArray(st.gate_checks)) ? st.gate_checks : [];
    const passedChecks = checks.filter((c) => c.ok).length;
    const briefVal = (el('ta-brief')?.value || '').trim() || (bundle && bundle.brief) || '';
    const activeAg = (S.agents || []).find((a) => a.id === S.active_agent);
    const hold = Boolean(S.mcp_dispatch_hold);

    return [
      {
        id: 'n_brief',
        code: 'N1',
        accent: '#a78bfa',
        title: isEn ? 'Brief & 125+ Glossary' : '简报与 125+ 术语库',
        status: briefVal ? 'done' : 'idle',
        statusText: briefVal ? (isEn ? 'Ready' : '已填写') : (isEn ? 'Draft' : '待输入'),
        hasIn: false,
        hasOut: true,
        outLabel: 'Prompt',
        thumb: '',
        rows: [
          [isEn ? 'Glossary' : '内置词库', '125 terms'],
          [isEn ? 'Brief' : '当前简报', briefVal ? briefVal.slice(0, 18) + (briefVal.length > 18 ? '…' : '') : (isEn ? 'Empty' : '未填写')],
        ],
        actions: [
          { label: isEn ? 'Glossary (K)' : '查术语 (K)', act: 'open_glossary', primary: true },
          { label: isEn ? 'Edit Brief' : '写简报', act: 'open_2d' },
        ],
      },
      {
        id: 'n_turnaround',
        code: 'N2',
        accent: '#38bdf8',
        title: isEn ? '2D Turnaround Studio' : '2D 三视图制造工坊',
        status: bundle ? (bundle.ready_for_3d ? 'done' : 'review') : 'idle',
        statusText: bundle ? (bundle.ready_for_3d ? (isEn ? '3D Ready' : '体检通过') : (isEn ? 'Review' : '待核验')) : (isEn ? 'Pending' : '待上传'),
        hasIn: true,
        hasOut: true,
        inLabel: 'Prompt',
        outLabel: '3×1024',
        thumb: bundle ? (bundle.overview_url || bundle.source_url || '') : '',
        rows: [
          [isEn ? 'Views' : '切片数量', bundle ? `${(bundle.views || []).length} / 3` : '0 / 3'],
          [isEn ? 'White BG' : '白底纯度', bundle && bundle.preflight ? `${Math.round(bundle.preflight.white_bg_ratio * 100)}%` : '-'],
        ],
        actions: [
          { label: isEn ? 'Upload / Slice' : '上传切图', act: 'upload_2d', primary: true },
          { label: isEn ? 'Open 2D' : '打开 2D', act: 'open_2d' },
        ],
      },
      {
        id: 'n_modeling',
        code: 'N3',
        accent: '#f59e0b',
        title: isEn ? 'AI 3D Modeling API' : 'AI 3D 建模接口',
        status: modJob ? (modJob.status === 'running' ? 'running' : (modJob.status === 'completed' ? 'done' : 'review')) : 'idle',
        statusText: modJob ? modJob.status : (isEn ? 'Standby' : '待命'),
        hasIn: true,
        hasOut: true,
        inLabel: 'Views',
        outLabel: 'GLB',
        thumb: '',
        progress: modJob && modJob.progress ? modJob.progress.percent : null,
        rows: [
          [isEn ? 'Provider' : '模型通道', (modJob && modJob.provider) || (el('mod-provider')?.value || 'rodin_cli')],
          ['External ID', (modJob && modJob.external_id) ? modJob.external_id.slice(0, 14) : '-'],
        ],
        actions: [
          { label: isEn ? 'Run / Dry-Run' : '预演/生成 3D', act: 'run_3d', primary: true },
          { label: isEn ? 'Monitor' : '看进度', act: 'open_monitor' },
        ],
      },
      {
        id: 'n_blender',
        code: 'N4',
        accent: '#5b69f5',
        title: isEn ? 'Headless Blender & Retopo' : '无头 Blender 实拍与拓扑',
        status: (blJob && blJob.status === 'running') ? 'running' : (lr ? 'done' : 'idle'),
        statusText: (blJob && blJob.status === 'running') ? (isEn ? 'Running' : '渲染中') : (lr ? (isEn ? 'Rendered' : '已实拍') : (S.blender?.available ? (isEn ? 'Ready' : '就绪') : (isEn ? 'Missing' : '未配置'))),
        hasIn: true,
        hasOut: true,
        inLabel: 'GLB',
        outLabel: 'Mesh',
        thumb: (lr && lr.urls && lr.urls.front) ? lr.urls.front : '',
        rows: [
          [isEn ? 'Faces / Quad' : '面数 / 四边', lr ? `${sum.face_count || 0} · ${sum.quad_pct || 0}%` : '-'],
          ['Cycles', S.blender?.cycles_device || 'AUTO'],
        ],
        actions: [
          { label: isEn ? 'Live Render' : '无头实拍', act: 'run_blender', primary: true },
          { label: isEn ? 'Inspect' : '看实拍图', act: 'open_live' },
        ],
      },
      {
        id: 'n_mcp_pins',
        code: 'N5',
        accent: '#ec4899',
        title: isEn ? 'Visual Pins & MCP Agent' : '视觉打点与 MCP 协同',
        status: hold ? 'running' : (openTickets > 0 ? 'review' : (tickets.length > 0 ? 'done' : 'idle')),
        statusText: hold ? 'HOLD' : (openTickets > 0 ? `${openTickets} open` : (isEn ? 'Synced' : '已同步')),
        hasIn: true,
        hasOut: true,
        inLabel: 'Renders',
        outLabel: 'Tickets',
        thumb: '',
        rows: [
          [isEn ? 'Active Agent' : '当前引擎', activeAg ? activeAg.name : S.active_agent],
          [isEn ? 'Pin Tickets' : '图钉工单', `${tickets.length} (${openTickets} open)`],
        ],
        actions: [
          { label: isEn ? 'Pin Mode (P)' : '去打图钉', act: 'open_pin', primary: true },
          { label: isEn ? 'MCP Stream' : 'MCP 监控', act: 'open_monitor' },
        ],
      },
      {
        id: 'n_gate',
        code: 'N6',
        accent: '#34d399',
        title: isEn ? 'Approval Gate & Delivery' : '人工审核门与锁定交付',
        status: st && st.status === 'done' ? 'done' : (checks.length && passedChecks === checks.length ? 'review' : 'idle'),
        statusText: st && st.status === 'done' ? (isEn ? 'Locked' : '已锁定') : `${passedChecks}/${checks.length}`,
        hasIn: true,
        hasOut: false,
        inLabel: 'QC',
        thumb: '',
        rows: [
          [isEn ? 'Stage' : '当前阶段', `${st.short}${st.label ? ' · ' + st.label : ''}`],
          [isEn ? 'Snapshots' : '回滚快照', `${(st.snapshots || []).length}`],
        ],
        actions: [
          { label: isEn ? 'Approve' : '验收锁定', act: 'approve_gate', primary: true },
          { label: isEn ? 'Open Gate' : '看审核门', act: 'open_gate' },
        ],
      },
    ];
  }

  function handleNodeAction(act) {
    if (act === 'open_glossary') {
      app.openGlossary?.('');
    } else if (act === 'open_2d') {
      app.setMode('turnaround2d');
      setTimeout(() => el('ta-brief')?.focus(), 40);
    } else if (act === 'upload_2d') {
      app.setMode('turnaround2d');
      el('ta-file-input')?.click();
    } else if (act === 'run_3d') {
      const card = el('left-modeling-card');
      if (card) card.classList.remove('hidden');
      el('btn-mod-submit')?.click();
    } else if (act === 'run_blender') {
      el('btn-blender-render')?.click();
    } else if (act === 'open_live') {
      app.setMode('blender_live');
    } else if (act === 'open_pin') {
      const st = app.getStage();
      if (st && st.kind === 'concept_2d') app.setMode('turnaround2d');
      else app.setMode('blender_live');
      const pinBtn = el('btn-pin-mode');
      if (pinBtn && !pinBtn.classList.contains('btn-active')) pinBtn.click();
    } else if (act === 'open_monitor') {
      app.switchRightTab('stream');
    } else if (act === 'open_gate') {
      app.switchRightTab('gate');
    } else if (act === 'approve_gate') {
      el('btn-gate-approve')?.click();
      app.switchRightTab('gate');
    }
  }

  function applyWorldTransform() {
    const world = el('ng-world');
    if (world) {
      world.style.transform = `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom})`;
    }
    const hud = el('ng-zoom-label');
    if (hud) hud.textContent = `${Math.round(state.zoom * 100)}%`;
  }

  function getPortPoint(nodeId, side) {
    const pos = state.positions[nodeId] || DEFAULT_POSITIONS[nodeId] || { x: 40, y: 40 };
    const nodeEl = document.querySelector(`.ng-node[data-nid="${nodeId}"]`);
    const w = nodeEl ? nodeEl.offsetWidth : 244;
    const h = nodeEl ? nodeEl.offsetHeight : 185;
    return {
      x: side === 'out' ? pos.x + w : pos.x,
      y: pos.y + h * 0.5,
    };
  }

  function bezierPath(p1, p2, isLoop) {
    if (isLoop) {
      const midY = Math.max(p1.y, p2.y) + 96;
      return `M ${p1.x} ${p1.y} C ${p1.x + 70} ${midY}, ${p2.x - 70} ${midY}, ${p2.x} ${p2.y}`;
    }
    // Smooth inter-row channel routing when connecting right-side node down to left-side node
    if (p2.x < p1.x - 40 && Math.abs(p2.y - p1.y) > 80) {
      const midY = Math.round((p1.y + p2.y) * 0.5);
      const r = 18;
      const outX = p1.x + 26;
      const inX = p2.x - 26;
      return [
        `M ${p1.x} ${p1.y}`,
        `L ${outX - r} ${p1.y}`,
        `Q ${outX} ${p1.y} ${outX} ${p1.y + r}`,
        `L ${outX} ${midY - r}`,
        `Q ${outX} ${midY} ${outX - r} ${midY}`,
        `L ${inX + r} ${midY}`,
        `Q ${inX} ${midY} ${inX} ${midY + r}`,
        `L ${inX} ${p2.y - r}`,
        `Q ${inX} ${p2.y} ${inX + r} ${p2.y}`,
        `L ${p2.x} ${p2.y}`,
      ].join(' ');
    }
    const dx = Math.max(58, Math.abs(p2.x - p1.x) * 0.45);
    return `M ${p1.x} ${p1.y} C ${p1.x + dx} ${p1.y}, ${p2.x - dx} ${p2.y}, ${p2.x} ${p2.y}`;
  }

  function renderEdges(models) {
    const svg = el('ng-svg');
    if (!svg) return;
    const statusById = {};
    models.forEach((m) => { statusById[m.id] = m.status; });
    const allEdges = [...DEFAULT_EDGES, ...state.customEdges];
    let html = '';

    allEdges.forEach((edge) => {
      const p1 = getPortPoint(edge.from, 'out');
      const p2 = getPortPoint(edge.to, 'in');
      const d = bezierPath(p1, p2, Boolean(edge.loop));
      const isHi = state.selectedId === edge.from || state.selectedId === edge.to;
      const isDone = statusById[edge.from] === 'done' && !edge.loop;
      const isFlow = statusById[edge.from] === 'running' || statusById[edge.to] === 'running';
      const cls = ['ng-edge'];
      if (isHi) cls.push('is-highlight');
      if (isDone) cls.push('is-done');
      if (edge.loop) cls.push('is-loop');
      html += `<path class="${cls.join(' ')}" data-eid="${app.escHtml(edge.id)}" data-custom="${edge.custom ? '1' : '0'}" d="${d}"><title>${app.escHtml(edge.custom ? '双击删除自定义连线' : (edge.label || ''))}</title></path>`;
      if (isFlow || (isHi && isDone)) {
        html += `<path class="ng-edge-flow" d="${d}" />`;
      }
    });

    if (state.linkingFrom) {
      const start = getPortPoint(state.linkingFrom, 'out');
      const end = { x: state.pointerWorldX, y: state.pointerWorldY };
      html += `<path class="ng-edge-draft" d="${bezierPath(start, end, false)}" />`;
    }

    svg.innerHTML = html;
    svg.querySelectorAll('.ng-edge[data-custom="1"]').forEach((pathEl) => {
      pathEl.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        const eid = pathEl.getAttribute('data-eid');
        state.customEdges = state.customEdges.filter((x) => x.id !== eid);
        persistLayout();
        renderEdges(models);
        app.toast(app.getLang() === 'en' ? 'Removed custom link' : '已移除自定义连线');
      });
    });
  }

  let _latestModels = [];

  function renderGraph(S, st) {
    if (!S || !st) return;
    hydrateFromServer(S);
    const panel = el('panel-nodegraph');
    if (!panel) return;
    const isVisible = app.getMode() === 'nodegraph';
    panel.classList.toggle('hidden', !isVisible);
    if (!isVisible) return;

    const esc = app.escHtml;
    const models = buildNodeModels(S, st);
    _latestModels = models;
    const layer = el('ng-nodes-layer');
    if (!layer) return;

    layer.innerHTML = models.map((n) => {
      const pos = state.positions[n.id] || DEFAULT_POSITIONS[n.id];
      const cls = ['ng-node'];
      if (state.selectedId === n.id) cls.push('is-selected');
      if (n.status === 'running') cls.push('is-running');
      if (n.status === 'done') cls.push('is-done');
      const badgeCls = n.status === 'done' ? 'badge-ok' : (n.status === 'running' || n.status === 'review' ? 'badge-warn' : '');
      return `
        <div class="${cls.join(' ')}" data-nid="${esc(n.id)}" style="left:${pos.x}px;top:${pos.y}px">
          ${n.hasIn ? `<button type="button" class="ng-port ng-port-in" data-port-in="${esc(n.id)}" title="输入端口: ${esc(n.inLabel || 'In')}"></button>` : ''}
          ${n.hasOut ? `<button type="button" class="ng-port ng-port-out ${state.linkingFrom === n.id ? 'is-linking' : ''}" data-port-out="${esc(n.id)}" title="点击拉出连线: ${esc(n.outLabel || 'Out')}"></button>` : ''}
          <div class="ng-node-head" data-drag="${esc(n.id)}">
            <div class="row" style="gap:6px;min-width:0">
              <span class="ng-node-accent" style="background:${n.accent}"></span>
              <span class="frame-tag" style="padding:0 5px">${esc(n.code)}</span>
              <span class="ng-node-title">${esc(n.title)}</span>
            </div>
            <span class="badge ${badgeCls} mono" style="font-size:10px;padding:1px 6px">${esc(n.statusText)}</span>
          </div>
          <div class="ng-node-body">
            ${n.thumb ? `<img class="ng-node-thumb" src="${esc(n.thumb)}" alt="${esc(n.title)}" draggable="false" />` : ''}
            ${typeof n.progress === 'number' ? `<div style="height:4px;background:var(--border);border-radius:999px;overflow:hidden"><div style="width:${Math.max(0, Math.min(100, n.progress))}%;height:100%;background:var(--primary)"></div></div>` : ''}
            ${n.rows.map(([k, v]) => `<div class="ng-node-kv"><span class="muted-text">${esc(k)}</span><span class="mono" style="color:var(--fg)">${esc(v)}</span></div>`).join('')}
          </div>
          <div class="ng-node-actions">
            ${n.actions.map((a) => `<button type="button" data-nact="${esc(a.act)}" class="btn ${a.primary ? 'btn-primary' : ''}">${esc(a.label)}</button>`).join('')}
          </div>
        </div>
      `;
    }).join('');

    layer.querySelectorAll('.ng-node').forEach((card) => {
      card.addEventListener('pointerdown', (e) => {
        if (e.target.closest('button')) return;
        state.selectedId = card.dataset.nid;
        layer.querySelectorAll('.ng-node').forEach((c) => c.classList.toggle('is-selected', c.dataset.nid === state.selectedId));
        renderEdges(_latestModels);
      });
    });

    layer.querySelectorAll('[data-drag]').forEach((head) => {
      head.addEventListener('pointerdown', (e) => {
        if (e.button !== 0 || e.target.closest('button')) return;
        e.stopPropagation();
        const nid = head.dataset.drag;
        state.selectedId = nid;
        state.draggingNode = nid;
        state.dragStartX = e.clientX;
        state.dragStartY = e.clientY;
        const pos = state.positions[nid] || DEFAULT_POSITIONS[nid];
        state.nodeStartX = pos.x;
        state.nodeStartY = pos.y;
        head.setPointerCapture(e.pointerId);
      });
      head.addEventListener('pointermove', (e) => {
        if (state.draggingNode !== head.dataset.drag) return;
        const dx = (e.clientX - state.dragStartX) / state.zoom;
        const dy = (e.clientY - state.dragStartY) / state.zoom;
        const nx = Math.round(state.nodeStartX + dx);
        const ny = Math.round(state.nodeStartY + dy);
        state.positions[state.draggingNode] = { x: nx, y: ny };
        const card = head.closest('.ng-node');
        if (card) {
          card.style.left = `${nx}px`;
          card.style.top = `${ny}px`;
        }
        renderEdges(_latestModels);
      });
      head.addEventListener('pointerup', (e) => {
        if (state.draggingNode !== head.dataset.drag) return;
        state.draggingNode = null;
        try { head.releasePointerCapture(e.pointerId); } catch {}
        persistLayout();
      });
    });

    layer.querySelectorAll('[data-nact]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        handleNodeAction(btn.dataset.nact);
      });
    });

    layer.querySelectorAll('[data-port-out]').forEach((port) => {
      port.addEventListener('click', (e) => {
        e.stopPropagation();
        const nid = port.dataset.portOut;
        state.linkingFrom = state.linkingFrom === nid ? null : nid;
        const p = getPortPoint(nid, 'out');
        state.pointerWorldX = p.x + 60;
        state.pointerWorldY = p.y;
        renderGraph(app.getState(), app.getStage());
      });
    });

    layer.querySelectorAll('[data-port-in]').forEach((port) => {
      port.addEventListener('click', (e) => {
        e.stopPropagation();
        const targetId = port.dataset.portIn;
        if (!state.linkingFrom || state.linkingFrom === targetId) {
          state.linkingFrom = null;
          renderEdges(_latestModels);
          return;
        }
        const exists = [...DEFAULT_EDGES, ...state.customEdges].some(
          (ed) => ed.from === state.linkingFrom && ed.to === targetId,
        );
        if (!exists) {
          state.customEdges.push({
            id: `ce_${Date.now()}_${state.linkingFrom}_${targetId}`,
            from: state.linkingFrom,
            to: targetId,
            custom: true,
          });
          persistLayout();
          app.toast(app.getLang() === 'en' ? 'Connected node link' : '已添加节点连线（双击可删除）');
        }
        state.linkingFrom = null;
        renderGraph(app.getState(), app.getStage());
      });
    });

    applyWorldTransform();
    requestAnimationFrame(() => renderEdges(models));
  }

  function fitCanvas() {
    const wrap = el('ng-canvas-wrap');
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    const scaleX = (rect.width - 32) / 890;
    const scaleY = (rect.height - 32) / 530;
    state.zoom = Math.max(0.62, Math.min(1.08, Math.min(scaleX, scaleY)));
    state.panX = Math.max(8, Math.round((rect.width - 876 * state.zoom) * 0.5));
    state.panY = Math.max(8, Math.round((rect.height - 510 * state.zoom) * 0.5));
    applyWorldTransform();
  }

  function bindCanvasControls() {
    const wrap = el('ng-canvas-wrap');
    if (!wrap) return;

    wrap.addEventListener('pointerdown', (e) => {
      if (e.target.closest('.ng-node') || e.target.closest('.ng-hud')) return;
      if (state.linkingFrom) {
        state.linkingFrom = null;
        renderEdges(_latestModels);
        return;
      }
      state.panning = true;
      state.panStartX = e.clientX;
      state.panStartY = e.clientY;
      state.panOriginX = state.panX;
      state.panOriginY = state.panY;
      wrap.classList.add('is-panning');
      wrap.setPointerCapture(e.pointerId);
    });

    wrap.addEventListener('pointermove', (e) => {
      const rect = wrap.getBoundingClientRect();
      state.pointerWorldX = (e.clientX - rect.left - state.panX) / state.zoom;
      state.pointerWorldY = (e.clientY - rect.top - state.panY) / state.zoom;
      if (state.linkingFrom) {
        renderEdges(_latestModels);
      }
      if (!state.panning) return;
      state.panX = Math.round(state.panOriginX + (e.clientX - state.panStartX));
      state.panY = Math.round(state.panOriginY + (e.clientY - state.panStartY));
      applyWorldTransform();
    });

    wrap.addEventListener('pointerup', (e) => {
      if (!state.panning) return;
      state.panning = false;
      wrap.classList.remove('is-panning');
      try { wrap.releasePointerCapture(e.pointerId); } catch {}
    });

    wrap.addEventListener('wheel', (e) => {
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.08 : -0.08;
      state.zoom = Math.max(0.55, Math.min(1.45, +(state.zoom + delta).toFixed(2)));
      applyWorldTransform();
    }, { passive: false });

    const fitBtn = el('btn-ng-fit');
    if (fitBtn) fitBtn.addEventListener('click', fitCanvas);

    const resetBtn = el('btn-ng-reset');
    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        state.positions = JSON.parse(JSON.stringify(DEFAULT_POSITIONS));
        state.customEdges = [];
        state.linkingFrom = null;
        persistLayout();
        fitCanvas();
        renderGraph(app.getState(), app.getStage());
        app.toast(app.getLang() === 'en' ? 'Node layout reset' : '节点布局已恢复默认排布');
      });
    }
  }

  app.onRender((S, st) => renderGraph(S, st));
  bindCanvasControls();
  setTimeout(fitCanvas, 80);
})();
