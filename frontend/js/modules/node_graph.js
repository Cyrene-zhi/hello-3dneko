/* Hello 3DNeko Studio — Free Interactive Modular Node & Port Graph Workbench (Zero-CDN) */

import { StudioAPI } from '../core/api.js';
import { StudioApp as app, onRender } from '../core/store.js';

const PORT_KIND_COLORS = {
    any: '#94a3b8',
    prompt: '#a78bfa',
    image: '#38bdf8',
    mesh: '#f59e0b',
    json: '#34d399',
    control: '#ec4899',
  };

  const DEFAULT_POSITIONS = {
    n_brief: { x: 24, y: 24 },
    n_turnaround: { x: 326, y: 24 },
    n_modeling: { x: 628, y: 24 },
    n_blender: { x: 24, y: 318 },
    n_mcp_pins: { x: 326, y: 318 },
    n_gate: { x: 628, y: 318 },
  };

  const DEFAULT_PORTS = {
    n_brief: {
      inputs: [],
      outputs: [{ id: 'out_prompt', label: 'Prompt', kind: 'prompt', custom: false }],
    },
    n_turnaround: {
      inputs: [{ id: 'in_prompt', label: 'Prompt', kind: 'prompt', custom: false }],
      outputs: [{ id: 'out_views', label: '3×Views', kind: 'image', custom: false }],
    },
    n_modeling: {
      inputs: [{ id: 'in_views', label: '3×Views', kind: 'image', custom: false }],
      outputs: [{ id: 'out_glb', label: 'Raw GLB', kind: 'mesh', custom: false }],
    },
    n_blender: {
      inputs: [
        { id: 'in_glb', label: 'Raw GLB', kind: 'mesh', custom: false },
        { id: 'in_fix', label: 'Fix Loop', kind: 'control', custom: false },
      ],
      outputs: [
        { id: 'out_renders', label: 'Renders', kind: 'image', custom: false },
        { id: 'out_mesh', label: 'Clean Mesh', kind: 'mesh', custom: false },
      ],
    },
    n_mcp_pins: {
      inputs: [{ id: 'in_renders', label: 'Renders', kind: 'image', custom: false }],
      outputs: [
        { id: 'out_fix', label: 'Fix Loop', kind: 'control', custom: false },
        { id: 'out_tickets', label: 'Tickets', kind: 'json', custom: false },
      ],
    },
    n_gate: {
      inputs: [
        { id: 'in_mesh', label: 'Clean Mesh', kind: 'mesh', custom: false },
        { id: 'in_tickets', label: 'Tickets', kind: 'json', custom: false },
      ],
      outputs: [{ id: 'out_delivery', label: 'Delivery', kind: 'mesh', custom: false }],
    },
  };

  const DEFAULT_EDGES = [
    { id: 'e1', from: 'n_brief', fromPort: 'out_prompt', to: 'n_turnaround', toPort: 'in_prompt', label: 'Prompt', loop: false, custom: false },
    { id: 'e2', from: 'n_turnaround', fromPort: 'out_views', to: 'n_modeling', toPort: 'in_views', label: '3×Views', loop: false, custom: false },
    { id: 'e3', from: 'n_modeling', fromPort: 'out_glb', to: 'n_blender', toPort: 'in_glb', label: 'Raw GLB', loop: false, custom: false },
    { id: 'e4', from: 'n_blender', fromPort: 'out_renders', to: 'n_mcp_pins', toPort: 'in_renders', label: 'Renders', loop: false, custom: false },
    { id: 'e5', from: 'n_mcp_pins', fromPort: 'out_fix', to: 'n_blender', toPort: 'in_fix', label: 'Fix Loop', loop: true, custom: false },
    { id: 'e6', from: 'n_blender', fromPort: 'out_mesh', to: 'n_gate', toPort: 'in_mesh', label: 'Clean Mesh', loop: false, custom: false },
    { id: 'e7', from: 'n_mcp_pins', fromPort: 'out_tickets', to: 'n_gate', toPort: 'in_tickets', label: 'Tickets', loop: false, custom: false },
  ];

  const NODE_TEMPLATES = {
    image_2d: {
      title: '2D 风格参考 / 生图',
      title_en: '2D Ref / Image Gen',
      category: 'image_2d',
      accent: '#38bdf8',
      endpoint: 'ComfyUI / Image API',
      inLabel: 'Prompt',
      inKind: 'prompt',
      outLabel: 'Image',
      outKind: 'image',
    },
    ai_3d: {
      title: '外部 AI 3D 接口',
      title_en: 'External AI 3D API',
      category: 'ai_3d',
      accent: '#f59e0b',
      endpoint: 'Tripo / Meshy / Rodin HTTP',
      inLabel: 'Ref Image',
      inKind: 'image',
      outLabel: '3D Mesh',
      outKind: 'mesh',
    },
    blender: {
      title: 'Blender 自定义加工',
      title_en: 'Custom Blender Worker',
      category: 'blender',
      accent: '#5b69f5',
      endpoint: 'blender --background --python',
      inLabel: 'Input Mesh',
      inKind: 'mesh',
      outLabel: 'Baked GLB',
      outKind: 'mesh',
    },
    mcp: {
      title: 'MCP / Agent 协同节点',
      title_en: 'MCP / Agent Bridge',
      category: 'mcp',
      accent: '#ec4899',
      endpoint: 'MCP JSON-RPC Tool',
      inLabel: 'Context',
      inKind: 'json',
      outLabel: 'Action',
      outKind: 'control',
    },
    webhook: {
      title: 'Webhook / 外部接入',
      title_en: 'Webhook / External Hook',
      category: 'webhook',
      accent: '#34d399',
      endpoint: 'https://api.example.com/hook',
      inLabel: 'Payload',
      inKind: 'json',
      outLabel: 'Response',
      outKind: 'json',
    },
    custom: {
      title: '自定义处理节点',
      title_en: 'Custom Node',
      category: 'custom',
      accent: '#a78bfa',
      endpoint: '',
      inLabel: 'Input',
      inKind: 'any',
      outLabel: 'Output',
      outKind: 'any',
    },
  };

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  const state = {
    positions: clone(DEFAULT_POSITIONS),
    customNodes: [],
    nodePorts: clone(DEFAULT_PORTS),
    edges: clone(DEFAULT_EDGES),
    edgesCustomized: false,
    hydratedLayout: false,
    hasAutoFitted: false,
    selectedId: 'n_turnaround',
    selectedEdgeId: null,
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
    // Linking supports both drag-to-connect and click-to-connect from either side
    linking: null, // { nodeId, portId, dir: 'out'|'in', kind, label, isDrag, startClientX, startClientY, moved }
    hoverDropPort: null, // { nodeId, portId, dir }
    pointerWorldX: 0,
    pointerWorldY: 0,
    // Popover form state
    editingNodeId: null,
    selectedColor: '#38bdf8',
    selectedTpl: 'custom',
    portTargetNodeId: null,
    portDir: 'in',
    portKind: 'any',
  };

  let _latestModels = [];

  function el(id) {
    return document.getElementById(id);
  }

  function getNodePorts(nodeId) {
    if (!state.nodePorts[nodeId]) {
      const def = DEFAULT_PORTS[nodeId];
      state.nodePorts[nodeId] = def
        ? clone(def)
        : {
            inputs: [{ id: 'in_0', label: 'Input', kind: 'any', custom: true }],
            outputs: [{ id: 'out_0', label: 'Output', kind: 'any', custom: true }],
          };
    }
    return state.nodePorts[nodeId];
  }

  function findPortMeta(nodeId, portId, dir) {
    const pconf = getNodePorts(nodeId);
    const list = dir === 'out' ? pconf.outputs : pconf.inputs;
    return list.find((p) => p.id === portId) || list[0] || null;
  }

  function persistLayout() {
    StudioAPI.saveGraphLayout({
      nodes: state.positions,
      custom_nodes: state.customNodes,
      node_ports: state.nodePorts,
      edges: state.edges,
      edges_customized: state.edgesCustomized,
      custom_edges: state.edges.filter((e) => e.custom).map((e) => ({
        from: e.from,
        fromPort: e.fromPort,
        to: e.to,
        toPort: e.toPort,
      })),
    }).catch(() => {});
  }

  function hydrateFromServer(S) {
    if (state.hydratedLayout || !S || !S.graph_layout) return;
    const gl = S.graph_layout;

    if (gl.nodes && typeof gl.nodes === 'object') {
      Object.entries(gl.nodes).forEach(([id, saved]) => {
        if (saved && typeof saved.x === 'number' && typeof saved.y === 'number') {
          state.positions[id] = { x: saved.x, y: saved.y };
        }
      });
    }

    if (Array.isArray(gl.custom_nodes)) {
      state.customNodes = gl.custom_nodes
        .filter((n) => n && n.id)
        .map((n) => ({
          id: String(n.id),
          code: String(n.code || 'C'),
          title: String(n.title || 'Custom Node'),
          category: String(n.category || 'custom'),
          accent: String(n.accent || '#38bdf8'),
          endpoint: String(n.endpoint || ''),
          note: String(n.note || ''),
        }));
    }

    if (gl.node_ports && typeof gl.node_ports === 'object') {
      Object.entries(gl.node_ports).forEach(([nid, pconf]) => {
        if (pconf && typeof pconf === 'object') {
          state.nodePorts[nid] = {
            inputs: Array.isArray(pconf.inputs) ? clone(pconf.inputs) : [],
            outputs: Array.isArray(pconf.outputs) ? clone(pconf.outputs) : [],
          };
        }
      });
    }

    if (gl.edges_customized === true && Array.isArray(gl.edges)) {
      state.edgesCustomized = true;
      state.edges = gl.edges
        .filter((e) => e && e.from && e.to && e.from !== e.to)
        .map((e, i) => ({
          id: e.id || `e_${i}_${e.from}_${e.to}`,
          from: e.from,
          fromPort: e.fromPort || 'out_0',
          to: e.to,
          toPort: e.toPort || 'in_0',
          label: e.label || '',
          loop: Boolean(e.loop),
          custom: e.custom !== false,
        }));
    } else if (Array.isArray(gl.edges) && gl.edges.length > 0) {
      state.edges = gl.edges.map((e, i) => ({
        id: e.id || `e_${i}_${e.from}_${e.to}`,
        from: e.from,
        fromPort: e.fromPort || 'out_0',
        to: e.to,
        toPort: e.toPort || 'in_0',
        label: e.label || '',
        loop: Boolean(e.loop),
        custom: Boolean(e.custom),
      }));
    } else if (Array.isArray(gl.custom_edges) && gl.custom_edges.length > 0) {
      // Legacy fallback upgrade
      const legacy = gl.custom_edges
        .filter((e) => e && e.from && e.to && e.from !== e.to)
        .map((e, i) => {
          const srcP = getNodePorts(e.from).outputs[0]?.id || 'out_0';
          const dstP = getNodePorts(e.to).inputs[0]?.id || 'in_0';
          return {
            id: `ce_${i}_${e.from}_${e.to}`,
            from: e.from,
            fromPort: e.fromPort || srcP,
            to: e.to,
            toPort: e.toPort || dstP,
            label: '',
            loop: false,
            custom: true,
          };
        });
      state.edges = [...clone(DEFAULT_EDGES), ...legacy];
    }

    state.hydratedLayout = true;
    setTimeout(fitCanvas, 60);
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

    const builtins = [
      {
        id: 'n_brief',
        code: 'N1',
        accent: '#a78bfa',
        title: isEn ? 'Brief & 125+ Glossary' : '简报与 125+ 术语库',
        status: briefVal ? 'done' : 'idle',
        statusText: briefVal ? (isEn ? 'Ready' : '已填写') : (isEn ? 'Draft' : '待输入'),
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
        status: st && (st.status === 'passed' || st.status === 'done') ? 'done' : (checks.length && passedChecks === checks.length ? 'review' : 'idle'),
        statusText: st && (st.status === 'passed' || st.status === 'done') ? (isEn ? 'Locked' : '已锁定') : `${passedChecks}/${checks.length}`,
        thumb: '',
        rows: [
          [isEn ? 'Stage' : '当前阶段', `${st.short}${(() => { const enMap = { s0_2d: '2D Turnaround', s1_gen: 'AI 3D Gen', s2_mesh: 'Retopo & Clean', s3_tex: 'UV & Material', s4_qc: 'Rig & Final QC', s1: 'Mesh & Retopo', s2: 'UV & Material', s3: 'Rig & Delivery' }; const lbl = isEn ? (enMap[st.id] || st.label) : st.label; return lbl ? ' · ' + lbl : ''; })()}`],
          [isEn ? 'Snapshots' : '回滚快照', `${(st.snapshots || []).length}`],
        ],
        actions: [
          { label: isEn ? 'Approve' : '验收锁定', act: 'approve_gate', primary: true },
          { label: isEn ? 'Open Gate' : '看审核门', act: 'open_gate' },
        ],
      },
    ];

    const customs = state.customNodes.map((cn) => {
      const ports = getNodePorts(cn.id);
      const inLinks = state.edges.filter((e) => e.to === cn.id).length;
      const outLinks = state.edges.filter((e) => e.from === cn.id).length;
      return {
        id: cn.id,
        code: cn.code || 'C',
        accent: cn.accent || '#38bdf8',
        title: cn.title || (isEn ? 'Custom Node' : '自定义节点'),
        status: (inLinks + outLinks) > 0 ? 'done' : 'idle',
        statusText: (inLinks + outLinks) > 0 ? (isEn ? `${inLinks} in / ${outLinks} out` : `${inLinks}入/${outLinks}出`) : (isEn ? 'Custom' : '自定义'),
        isCustom: true,
        endpoint: cn.endpoint || cn.note || '',
        thumb: '',
        rows: [
          [isEn ? 'Ports' : '接入点', `${ports.inputs.length} IN · ${ports.outputs.length} OUT`],
        ],
        actions: [
          { label: isEn ? '+ Port' : '+ 接入点', act: `add_port:${cn.id}` },
          { label: isEn ? 'Edit' : '编辑', act: `edit_node:${cn.id}` },
        ],
      };
    });

    return [...builtins, ...customs].map((n) => ({
      ...n,
      ports: getNodePorts(n.id),
    }));
  }

  function handleNodeAction(act) {
    if (act.startsWith('add_port:')) {
      openPortPopover(act.slice('add_port:'.length), 'in');
      return;
    }
    if (act.startsWith('edit_node:')) {
      openNodePopover(act.slice('edit_node:'.length));
      return;
    }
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

  function applyWorldTransform(smooth) {
    const world = el('ng-world');
    if (world) {
      if (smooth) {
        world.classList.add('is-smooth-pan');
        clearTimeout(world._smoothTimer);
        world._smoothTimer = setTimeout(() => world.classList.remove('is-smooth-pan'), 340);
      } else {
        world.classList.remove('is-smooth-pan');
      }
      world.style.transform = `translate(${state.panX}px, ${state.panY}px) scale(${state.zoom})`;
    }
    const hud = el('ng-zoom-label');
    if (hud) hud.textContent = `${Math.round(state.zoom * 100)}%`;
  }

  function getPortPoint(nodeId, portId, side) {
    const world = el('ng-world');
    if (world) {
      const selector = `.ng-port-dot[data-nid="${CSS.escape(nodeId)}"][data-dir="${side}"][data-pid="${CSS.escape(portId)}"]`;
      let dot = world.querySelector(selector);
      if (!dot) {
        dot = world.querySelector(`.ng-port-dot[data-nid="${CSS.escape(nodeId)}"][data-dir="${side}"]`);
      }
      if (dot) {
        const wRect = world.getBoundingClientRect();
        const dRect = dot.getBoundingClientRect();
        if (wRect.width > 0 && dRect.width > 0) {
          return {
            x: (dRect.left + dRect.width * 0.5 - wRect.left) / state.zoom,
            y: (dRect.top + dRect.height * 0.5 - wRect.top) / state.zoom,
          };
        }
      }
    }
    const pos = state.positions[nodeId] || DEFAULT_POSITIONS[nodeId] || { x: 40, y: 40 };
    const nodeEl = document.querySelector(`.ng-node[data-nid="${CSS.escape(nodeId)}"]`);
    const w = nodeEl ? nodeEl.offsetWidth : 256;
    const h = nodeEl ? nodeEl.offsetHeight : 196;
    return {
      x: side === 'out' ? pos.x + w : pos.x,
      y: pos.y + Math.min(64, h * 0.35),
    };
  }

  function buildEdgeGeometry(p1, p2, isLoop) {
    if (isLoop) {
      const midY = Math.max(p1.y, p2.y) + 96;
      const d = `M ${p1.x} ${p1.y} C ${p1.x + 70} ${midY}, ${p2.x - 70} ${midY}, ${p2.x} ${p2.y}`;
      return {
        d,
        mid: { x: (p1.x + p2.x) * 0.5, y: (p1.y + p2.y) * 0.5 + 72 },
      };
    }
    // Smooth inter-row channel routing when connecting right-side node down to left-side node
    if (p2.x < p1.x - 40 && Math.abs(p2.y - p1.y) > 80) {
      const midY = Math.round((p1.y + p2.y) * 0.5);
      const r = 16;
      const outX = p1.x + 26;
      const inX = p2.x - 26;
      const dirY = p2.y > p1.y ? 1 : -1;
      const d = [
        `M ${p1.x} ${p1.y}`,
        `L ${outX - r} ${p1.y}`,
        `Q ${outX} ${p1.y} ${outX} ${p1.y + dirY * r}`,
        `L ${outX} ${midY - dirY * r}`,
        `Q ${outX} ${midY} ${outX - r} ${midY}`,
        `L ${inX + r} ${midY}`,
        `Q ${inX} ${midY} ${inX} ${midY + dirY * r}`,
        `L ${inX} ${p2.y - dirY * r}`,
        `Q ${inX} ${p2.y} ${inX + r} ${p2.y}`,
        `L ${p2.x} ${p2.y}`,
      ].join(' ');
      return { d, mid: { x: (outX + inX) * 0.5, y: midY } };
    }
    const dx = Math.max(54, Math.abs(p2.x - p1.x) * 0.45);
    const d = `M ${p1.x} ${p1.y} C ${p1.x + dx} ${p1.y}, ${p2.x - dx} ${p2.y}, ${p2.x} ${p2.y}`;
    return {
      d,
      mid: { x: (p1.x + p2.x) * 0.5, y: (p1.y + p2.y) * 0.5 },
    };
  }

  function removeEdge(edgeId) {
    const before = state.edges.length;
    state.edges = state.edges.filter((e) => e.id !== edgeId);
    if (state.edges.length === before) return;
    state.edgesCustomized = true;
    if (state.selectedEdgeId === edgeId) state.selectedEdgeId = null;
    persistLayout();
    renderGraph(app.getState(), app.getStage());
    app.toast(app.getLang() === 'en' ? 'Link disconnected' : '已断开连线');
  }

  function createEdge(fromNode, fromPort, toNode, toPort) {
    if (!fromNode || !toNode || fromNode === toNode) return false;
    const exists = state.edges.some(
      (e) => e.from === fromNode && e.fromPort === fromPort && e.to === toNode && e.toPort === toPort,
    );
    if (exists) {
      app.toast(app.getLang() === 'en' ? 'Link already exists' : '该接入点之间已有连线');
      return false;
    }
    const srcMeta = findPortMeta(fromNode, fromPort, 'out');
    const dstMeta = findPortMeta(toNode, toPort, 'in');
    const label = (srcMeta && srcMeta.label) || (dstMeta && dstMeta.label) || '';
    const isLoop = Boolean(srcMeta && srcMeta.kind === 'control');
    const newEdge = {
      id: `e_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      from: fromNode,
      fromPort,
      to: toNode,
      toPort,
      label,
      loop: isLoop,
      custom: true,
    };
    state.edges.push(newEdge);
    state.edgesCustomized = true;
    state.selectedEdgeId = newEdge.id;
    persistLayout();
    app.toast(app.getLang() === 'en' ? 'Connected ports' : `已连接：${label || '自由连线'}（双击或点 × 可断开）`);
    return true;
  }

  function syncToolbarEdgeButton() {
    const btn = el('btn-ng-del-edge');
    if (btn) {
      btn.classList.toggle('hidden', !state.selectedEdgeId);
    }
  }

  function updateHudStats(models) {
    const hud = el('ng-hud-stats');
    if (!hud) return;
    const totalPorts = models.reduce(
      (acc, n) => acc + (n.ports?.inputs?.length || 0) + (n.ports?.outputs?.length || 0),
      0,
    );
    const isEn = app.getLang() === 'en';
    hud.textContent = isEn
      ? `${models.length} Nodes · ${totalPorts} Ports · ${state.edges.length} Links · Drag ports to wire · BY GuanXuanCS`
      : `${models.length} 节点 · ${totalPorts} 接入点 · ${state.edges.length} 连线 · 拖拽端口自由连线 · BY GuanXuanCS`;
  }

  function renderEdges(models) {
    const svg = el('ng-svg');
    const ctrlLayer = el('ng-edge-controls');
    if (!svg) return;

    const statusById = {};
    const validIds = new Set();
    models.forEach((m) => {
      statusById[m.id] = m.status;
      validIds.add(m.id);
    });

    let html = '';
    let selectedPill = '';

    state.edges.forEach((edge) => {
      if (!validIds.has(edge.from) || !validIds.has(edge.to)) return;
      const p1 = getPortPoint(edge.from, edge.fromPort, 'out');
      const p2 = getPortPoint(edge.to, edge.toPort, 'in');
      const geom = buildEdgeGeometry(p1, p2, Boolean(edge.loop));
      const isSelected = state.selectedEdgeId === edge.id;
      const isHi = state.selectedId === edge.from || state.selectedId === edge.to;
      const isDone = statusById[edge.from] === 'done' && !edge.loop;
      const isFlow = statusById[edge.from] === 'running' || statusById[edge.to] === 'running';
      const srcMeta = findPortMeta(edge.from, edge.fromPort, 'out');
      const edgeColor = (srcMeta && PORT_KIND_COLORS[srcMeta.kind]) || '';

      const cls = ['ng-edge'];
      if (isSelected) cls.push('is-selected');
      else if (isHi) cls.push('is-highlight');
      if (isDone && !isSelected) cls.push('is-done');
      if (edge.loop) cls.push('is-loop');

      const strokeStyle = !isSelected && !isDone && edgeColor ? ` style="stroke:${edgeColor};opacity:0.86"` : '';
      const isEn = app.getLang() === 'en';
      const tip = isEn
        ? (edge.label ? `${edge.label} (Click to select / Double-click to unlink)` : 'Click to select / Double-click to unlink')
        : (edge.label ? `${edge.label}（单击选中 / 双击断开）` : '单击选中 / 双击断开');

      html += `<path class="${cls.join(' ')}" data-visual-eid="${app.escHtml(edge.id)}" d="${geom.d}"${strokeStyle} />`;
      if (isFlow || (isHi && isDone)) {
        html += `<path class="ng-edge-flow" d="${geom.d}" />`;
      }
      html += `<path class="ng-edge-hit" data-eid="${app.escHtml(edge.id)}" d="${geom.d}"><title>${app.escHtml(tip)}</title></path>`;

      if (isSelected) {
        const lbl = edge.label || 'Link';
        selectedPill = `
          <div class="ng-edge-pill" style="left:${Math.round(geom.mid.x)}px;top:${Math.round(geom.mid.y)}px">
            <span>${app.escHtml(lbl)}</span>
            <button type="button" class="ng-edge-pill-del" data-del-eid="${app.escHtml(edge.id)}" title="${isEn ? 'Disconnect link' : '断开连线'}">${isEn ? '✕ Unlink' : '✕ 断开'}</button>
          </div>
        `;
      }
    });

    if (state.linking) {
      const start = getPortPoint(state.linking.nodeId, state.linking.portId, state.linking.dir);
      const end = { x: state.pointerWorldX, y: state.pointerWorldY };
      const geom = state.linking.dir === 'out'
        ? buildEdgeGeometry(start, end, false)
        : buildEdgeGeometry(end, start, false);
      html += `<path class="ng-edge-draft" d="${geom.d}" />`;
    }

    svg.innerHTML = html;

    if (ctrlLayer) {
      ctrlLayer.innerHTML = selectedPill;
      ctrlLayer.querySelectorAll('[data-del-eid]').forEach((btn) => {
        btn.addEventListener('pointerdown', (e) => e.stopPropagation());
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          removeEdge(btn.dataset.delEid);
        });
      });
    }

    svg.querySelectorAll('.ng-edge-hit').forEach((hitEl) => {
      hitEl.addEventListener('pointerenter', () => {
        const vis = svg.querySelector(`[data-visual-eid="${CSS.escape(hitEl.dataset.eid)}"]`);
        if (vis) vis.classList.add('is-hover');
      });
      hitEl.addEventListener('pointerleave', () => {
        const vis = svg.querySelector(`[data-visual-eid="${CSS.escape(hitEl.dataset.eid)}"]`);
        if (vis) vis.classList.remove('is-hover');
      });
      hitEl.addEventListener('pointerdown', (e) => {
        e.stopPropagation();
      });
      hitEl.addEventListener('click', (e) => {
        e.stopPropagation();
        const eid = hitEl.dataset.eid;
        state.selectedEdgeId = state.selectedEdgeId === eid ? null : eid;
        syncToolbarEdgeButton();
        renderEdges(models);
      });
      hitEl.addEventListener('dblclick', (e) => {
        e.stopPropagation();
        removeEdge(hitEl.dataset.eid);
      });
    });

    syncToolbarEdgeButton();
  }

  function highlightPortStates() {
    const layer = el('ng-nodes-layer');
    if (!layer) return;
    layer.querySelectorAll('.ng-port-dot').forEach((dot) => {
      const nid = dot.dataset.nid;
      const pid = dot.dataset.pid;
      const dir = dot.dataset.dir;
      const isSource = Boolean(
        state.linking && state.linking.nodeId === nid && state.linking.portId === pid && state.linking.dir === dir,
      );
      const isCompatible = Boolean(
        state.linking && state.linking.nodeId !== nid && state.linking.dir !== dir,
      );
      const isDropHover = Boolean(
        state.hoverDropPort && state.hoverDropPort.nodeId === nid && state.hoverDropPort.portId === pid && state.hoverDropPort.dir === dir,
      );
      dot.classList.toggle('is-linking', isSource);
      dot.classList.toggle('is-target-ready', isCompatible);
      dot.classList.toggle('is-drop-hover', isDropHover);
    });
  }

  function completeLinkTo(targetNodeId, targetPortId, targetDir) {
    if (!state.linking) return false;
    if (state.linking.nodeId === targetNodeId || state.linking.dir === targetDir) {
      return false;
    }
    const ok = state.linking.dir === 'out'
      ? createEdge(state.linking.nodeId, state.linking.portId, targetNodeId, targetPortId)
      : createEdge(targetNodeId, targetPortId, state.linking.nodeId, state.linking.portId);
    state.linking = null;
    state.hoverDropPort = null;
    renderGraph(app.getState(), app.getStage());
    return ok;
  }

  function removePort(nodeId, portId, dir) {
    const pconf = getNodePorts(nodeId);
    if (dir === 'in') {
      pconf.inputs = pconf.inputs.filter((p) => p.id !== portId);
      state.edges = state.edges.filter((e) => !(e.to === nodeId && e.toPort === portId));
    } else {
      pconf.outputs = pconf.outputs.filter((p) => p.id !== portId);
      state.edges = state.edges.filter((e) => !(e.from === nodeId && e.fromPort === portId));
    }
    state.edgesCustomized = true;
    persistLayout();
    renderGraph(app.getState(), app.getStage());
    app.toast(app.getLang() === 'en' ? 'Removed port' : '已移除接入点');
  }

  function deleteCustomNode(nodeId) {
    const idx = state.customNodes.findIndex((n) => n.id === nodeId);
    if (idx < 0) return;
    state.customNodes.splice(idx, 1);
    delete state.positions[nodeId];
    delete state.nodePorts[nodeId];
    state.edges = state.edges.filter((e) => e.from !== nodeId && e.to !== nodeId);
    state.edgesCustomized = true;
    if (state.selectedId === nodeId) state.selectedId = 'n_turnaround';
    if (state.selectedEdgeId && !state.edges.some((e) => e.id === state.selectedEdgeId)) {
      state.selectedEdgeId = null;
    }
    closePopovers();
    persistLayout();
    renderGraph(app.getState(), app.getStage());
    app.toast(app.getLang() === 'en' ? 'Deleted custom node' : '已删除自定义节点');
  }

  function renderPortListHtml(nodeId, list, dir, esc) {
    const isIn = dir === 'in';
    const isEn = app.getLang() === 'en';
    const items = list.map((p) => {
      const col = PORT_KIND_COLORS[p.kind] || PORT_KIND_COLORS.any;
      const tip = isEn
        ? (isIn ? `Input Port: ${p.label} (drag or click to wire)` : `Output Port: ${p.label} (drag or click to wire)`)
        : (isIn ? `输入接入点：${p.label}（拖拽或点击连线）` : `输出接入点：${p.label}（拖拽或点击拉出连线）`);
      return `
        <div class="ng-port-item ${isIn ? 'ng-port-item-in' : 'ng-port-item-out'}">
          <button type="button" class="ng-port-dot" style="--port-color:${col}"
            data-nid="${esc(nodeId)}" data-pid="${esc(p.id)}" data-dir="${dir}"
            data-kind="${esc(p.kind || 'any')}" data-label="${esc(p.label)}"
            title="${esc(tip)}"></button>
          <span class="ng-port-name" title="${esc(p.label)}">${esc(p.label)}</span>
          <button type="button" class="ng-port-rm" data-rm-port="${esc(nodeId)}|${esc(p.id)}|${dir}" title="${isEn ? 'Remove port' : '删除此接入点'}">×</button>
        </div>
      `;
    }).join('');
    const addLabel = isEn ? (isIn ? '+ In' : '+ Out') : (isIn ? '+ 入' : '+ 出');
    const addTip = isEn ? (isIn ? 'Add input port' : 'Add output port') : (isIn ? '为此节点添加输入接入点' : '为此节点添加输出接入点');
    return `${items}<button type="button" class="ng-port-add-mini" data-quick-port="${esc(nodeId)}|${dir}" title="${addTip}">${addLabel}</button>`;
  }

  function renderGraph(S, st) {
    if (!S || !st) return;
    hydrateFromServer(S);
    const panel = el('panel-nodegraph');
    if (!panel) return;
    const isVisible = app.getMode() === 'nodegraph';
    panel.classList.toggle('hidden', !isVisible);
    if (!isVisible) return;

    // Never tear down DOM mid-drag or mid-wire-pull on SSE ticks
    if (state.draggingNode || (state.linking && state.linking.isDrag)) {
      return;
    }

    const esc = app.escHtml;
    const models = buildNodeModels(S, st);
    _latestModels = models;
    const layer = el('ng-nodes-layer');
    if (!layer) return;

    layer.innerHTML = models.map((n) => {
      const pos = state.positions[n.id] || DEFAULT_POSITIONS[n.id] || { x: 80, y: 80 };
      const cls = ['ng-node'];
      if (state.selectedId === n.id) cls.push('is-selected');
      if (n.status === 'running') cls.push('is-running');
      if (n.status === 'done') cls.push('is-done');
      if (n.isCustom) cls.push('is-custom');
      const badgeCls = n.status === 'done' ? 'badge-ok' : (n.status === 'running' || n.status === 'review' ? 'badge-warn' : '');
      const customHeadTools = n.isCustom
        ? `<button type="button" class="ng-node-icon-btn" data-edit-node="${esc(n.id)}" title="编辑节点">✎</button><button type="button" class="ng-node-icon-btn is-danger" data-del-node="${esc(n.id)}" title="删除节点">✕</button>`
        : `<span class="badge ${badgeCls} mono" style="font-size:10px;padding:1px 6px">${esc(n.statusText)}</span>`;

      return `
        <div class="${cls.join(' ')}" data-nid="${esc(n.id)}" style="left:${pos.x}px;top:${pos.y}px">
          <div class="ng-node-head" data-drag="${esc(n.id)}">
            <div class="row" style="gap:5px;min-width:0;flex:1">
              <span class="ng-node-accent" style="background:${n.accent}"></span>
              <span class="frame-tag" style="padding:0 5px">${esc(n.code)}</span>
              <span class="ng-node-title" title="${esc(n.title)}">${esc(n.title)}</span>
            </div>
            <div class="ng-node-head-tools">${customHeadTools}</div>
          </div>
          <div class="ng-ports-grid">
            <div class="ng-ports-col ng-ports-col-in">
              ${renderPortListHtml(n.id, n.ports.inputs || [], 'in', esc)}
            </div>
            <div class="ng-ports-col ng-ports-col-out">
              ${renderPortListHtml(n.id, n.ports.outputs || [], 'out', esc)}
            </div>
          </div>
          <div class="ng-node-body">
            ${n.thumb ? `<img class="ng-node-thumb" src="${esc(n.thumb)}" alt="${esc(n.title)}" draggable="false" />` : ''}
            ${n.endpoint ? `<div class="ng-node-endpoint" title="${esc(n.endpoint)}">${esc(n.endpoint)}</div>` : ''}
            ${typeof n.progress === 'number' ? `<div style="height:4px;background:var(--border);border-radius:999px;overflow:hidden"><div style="width:${Math.max(0, Math.min(100, n.progress))}%;height:100%;background:var(--primary)"></div></div>` : ''}
            ${n.rows.map(([k, v]) => `<div class="ng-node-kv"><span class="muted-text">${esc(k)}</span><span class="mono" style="color:var(--fg)">${esc(v)}</span></div>`).join('')}
          </div>
          <div class="ng-node-actions">
            ${n.actions.map((a) => `<button type="button" data-nact="${esc(a.act)}" class="btn ${a.primary ? 'btn-primary' : ''}">${esc(a.label)}</button>`).join('')}
          </div>
        </div>
      `;
    }).join('');

    // Node selection
    layer.querySelectorAll('.ng-node').forEach((card) => {
      card.addEventListener('pointerdown', (e) => {
        if (e.target.closest('button')) return;
        state.selectedId = card.dataset.nid;
        state.selectedEdgeId = null;
        layer.querySelectorAll('.ng-node').forEach((c) => c.classList.toggle('is-selected', c.dataset.nid === state.selectedId));
        renderEdges(_latestModels);
      });
    });

    // Node dragging
    layer.querySelectorAll('[data-drag]').forEach((head) => {
      head.addEventListener('pointerdown', (e) => {
        if (e.button !== 0 || e.target.closest('button')) return;
        e.stopPropagation();
        const nid = head.dataset.drag;
        state.selectedId = nid;
        state.selectedEdgeId = null;
        state.draggingNode = nid;
        state.dragStartX = e.clientX;
        state.dragStartY = e.clientY;
        const pos = state.positions[nid] || DEFAULT_POSITIONS[nid] || { x: 40, y: 40 };
        state.nodeStartX = pos.x;
        state.nodeStartY = pos.y;
        layer.querySelectorAll('.ng-node').forEach((c) => c.classList.toggle('is-selected', c.dataset.nid === nid));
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

    // Custom node edit / delete header icons
    layer.querySelectorAll('[data-edit-node]').forEach((btn) => {
      btn.addEventListener('pointerdown', (e) => e.stopPropagation());
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        openNodePopover(btn.dataset.editNode);
      });
    });
    layer.querySelectorAll('[data-del-node]').forEach((btn) => {
      btn.addEventListener('pointerdown', (e) => e.stopPropagation());
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        deleteCustomNode(btn.dataset.delNode);
      });
    });

    // Node card action buttons
    layer.querySelectorAll('[data-nact]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        handleNodeAction(btn.dataset.nact);
      });
    });

    // Quick add port (+ 入 / + 出) directly on node card
    layer.querySelectorAll('[data-quick-port]').forEach((btn) => {
      btn.addEventListener('pointerdown', (e) => e.stopPropagation());
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const [nid, dir] = btn.dataset.quickPort.split('|');
        state.selectedId = nid;
        openPortPopover(nid, dir);
      });
    });

    // Remove individual port (×)
    layer.querySelectorAll('[data-rm-port]').forEach((btn) => {
      btn.addEventListener('pointerdown', (e) => e.stopPropagation());
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const [nid, pid, dir] = btn.dataset.rmPort.split('|');
        removePort(nid, pid, dir);
      });
    });

    // Port dots: supports BOTH Drag-to-Connect AND Click-to-Connect
    layer.querySelectorAll('.ng-port-dot').forEach((dot) => {
      dot.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return;
        e.stopPropagation();
        const nid = dot.dataset.nid;
        const pid = dot.dataset.pid;
        const dir = dot.dataset.dir;

        // If already in click-linking mode and user clicks a compatible target port -> connect immediately!
        if (state.linking && !state.linking.isDrag) {
          if (state.linking.nodeId === nid && state.linking.portId === pid && state.linking.dir === dir) {
            state.linking = null;
            state.hoverDropPort = null;
            highlightPortStates();
            renderEdges(_latestModels);
            return;
          }
          if (state.linking.nodeId !== nid && state.linking.dir !== dir) {
            completeLinkTo(nid, pid, dir);
            return;
          }
        }

        const pt = getPortPoint(nid, pid, dir);
        state.pointerWorldX = pt.x;
        state.pointerWorldY = pt.y;
        state.linking = {
          nodeId: nid,
          portId: pid,
          dir,
          kind: dot.dataset.kind || 'any',
          label: dot.dataset.label || '',
          isDrag: true,
          startClientX: e.clientX,
          startClientY: e.clientY,
          moved: false,
        };
        state.hoverDropPort = null;
        highlightPortStates();
        renderEdges(_latestModels);
      });
    });

    updateHudStats(models);
    applyWorldTransform();
    highlightPortStates();
    if (!state.hasAutoFitted) {
      state.hasAutoFitted = true;
      requestAnimationFrame(() => {
        fitCanvas();
        renderEdges(models);
      });
    } else {
      requestAnimationFrame(() => renderEdges(models));
    }
  }

  /* --- Popovers: Add/Edit Node & Add Port --- */
  function closePopovers() {
    el('ng-pop-node')?.classList.add('hidden');
    el('ng-pop-port')?.classList.add('hidden');
  }

  function nextNodeCode() {
    const used = new Set(['N1', 'N2', 'N3', 'N4', 'N5', 'N6']);
    state.customNodes.forEach((n) => used.add(String(n.code || '').toUpperCase()));
    let num = 7;
    while (used.has(`N${num}`)) num += 1;
    return `N${num}`;
  }

  function applyNodeTemplate(tplKey) {
    const tpl = NODE_TEMPLATES[tplKey] || NODE_TEMPLATES.custom;
    const isEn = app.getLang() === 'en';
    state.selectedTpl = tplKey;
    state.selectedColor = tpl.accent;
    if (!state.editingNodeId) {
      if (el('ng-nf-title')) el('ng-nf-title').value = isEn ? (tpl.title_en || tpl.title) : tpl.title;
      if (el('ng-nf-endpoint')) el('ng-nf-endpoint').value = tpl.endpoint;
      if (el('ng-nf-in')) el('ng-nf-in').value = tpl.inLabel;
      if (el('ng-nf-out')) el('ng-nf-out').value = tpl.outLabel;
    }
    el('ng-tpl-row')?.querySelectorAll('.ng-tpl-chip').forEach((c) => {
      c.classList.toggle('is-active', c.dataset.tpl === tplKey);
    });
    el('ng-nf-colors')?.querySelectorAll('.ng-swatch').forEach((s) => {
      s.classList.toggle('is-active', s.dataset.color === state.selectedColor);
    });
  }

  function openNodePopover(editNodeId) {
    closePopovers();
    const pop = el('ng-pop-node');
    if (!pop) return;
    const isEn = app.getLang() === 'en';
    state.editingNodeId = editNodeId || null;

    const titleEl = el('ng-pop-node-title');
    const submitBtn = el('btn-ng-nf-submit');
    const delBtn = el('btn-ng-nf-delete');
    const initPortsRow = el('ng-nf-init-ports');
    const tplRow = el('ng-tpl-row');

    if (editNodeId) {
      const existing = state.customNodes.find((n) => n.id === editNodeId);
      if (!existing) return;
      if (titleEl) titleEl.textContent = isEn ? `Edit Node · ${existing.code}` : `编辑节点 · ${existing.code}`;
      if (submitBtn) submitBtn.textContent = isEn ? 'Save Changes' : '保存修改';
      delBtn?.classList.remove('hidden');
      initPortsRow?.classList.add('hidden');
      tplRow?.classList.add('hidden');
      el('ng-nf-title').value = existing.title || '';
      el('ng-nf-code').value = existing.code || '';
      el('ng-nf-endpoint').value = existing.endpoint || '';
      state.selectedColor = existing.accent || '#38bdf8';
      el('ng-nf-colors')?.querySelectorAll('.ng-swatch').forEach((s) => {
        s.classList.toggle('is-active', s.dataset.color === state.selectedColor);
      });
    } else {
      if (titleEl) titleEl.textContent = isEn ? 'Add Custom Node' : '新增自由节点';
      if (submitBtn) submitBtn.textContent = isEn ? 'Create Node' : '创建节点';
      delBtn?.classList.add('hidden');
      initPortsRow?.classList.remove('hidden');
      tplRow?.classList.remove('hidden');
      el('ng-nf-code').value = nextNodeCode();
      applyNodeTemplate('ai_3d');
    }

    pop.classList.remove('hidden');
    setTimeout(() => el('ng-nf-title')?.focus(), 20);
  }

  function submitNodePopover() {
    const isEn = app.getLang() === 'en';
    const title = (el('ng-nf-title')?.value || '').trim();
    const code = (el('ng-nf-code')?.value || '').trim() || nextNodeCode();
    const endpoint = (el('ng-nf-endpoint')?.value || '').trim();
    if (!title) {
      app.toast(isEn ? 'Please enter a node name' : '请先填写节点名称', true);
      el('ng-nf-title')?.focus();
      return;
    }

    if (state.editingNodeId) {
      const existing = state.customNodes.find((n) => n.id === state.editingNodeId);
      if (existing) {
        existing.title = title;
        existing.code = code;
        existing.endpoint = endpoint;
        existing.accent = state.selectedColor;
      }
      closePopovers();
      persistLayout();
      renderGraph(app.getState(), app.getStage());
      app.toast(isEn ? `Updated node ${code} · ${title}` : `已更新节点 ${code} · ${title}`);
      return;
    }

    const nid = `nc_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
    const tpl = NODE_TEMPLATES[state.selectedTpl] || NODE_TEMPLATES.custom;
    const inName = (el('ng-nf-in')?.value || '').trim();
    const outName = (el('ng-nf-out')?.value || '').trim();

    // Auto-place cleanly in open space without overlapping existing nodes
    const existingPositions = Object.values(state.positions || {});
    let placeX = 930;
    let placeY = 24;
    if (existingPositions.length > 0) {
      const idx = state.customNodes.length;
      const col = Math.floor(idx / 2);
      const row = idx % 2;
      placeX = 930 + col * 302;
      placeY = row === 0 ? 24 : 318;
      // Nudge if that exact slot is already occupied
      while (existingPositions.some((p) => Math.abs(p.x - placeX) < 120 && Math.abs(p.y - placeY) < 120)) {
        placeY += 72;
        if (placeY > 640) {
          placeY = 24;
          placeX += 302;
        }
      }
    }

    state.customNodes.push({
      id: nid,
      code,
      title,
      category: tpl.category || 'custom',
      accent: state.selectedColor,
      endpoint,
      note: '',
    });
    state.positions[nid] = { x: placeX, y: placeY };
    state.nodePorts[nid] = {
      inputs: inName ? [{ id: `in_${Date.now().toString(36)}`, label: inName, kind: tpl.inKind || 'any', custom: true }] : [],
      outputs: outName ? [{ id: `out_${Date.now().toString(36)}`, label: outName, kind: tpl.outKind || 'any', custom: true }] : [],
    };
    state.selectedId = nid;

    closePopovers();
    persistLayout();
    renderGraph(app.getState(), app.getStage());
    setTimeout(fitCanvas, 40);
    app.toast(isEn ? `Created node ${code} · ${title} (drag ports to link)` : `已创建节点 ${code} · ${title}（拖端口即可连线）`);
  }

  function openPortPopover(nodeId, defaultDir) {
    closePopovers();
    const targetId = nodeId || state.selectedId || 'n_turnaround';
    const targetModel = _latestModels.find((m) => m.id === targetId);
    state.portTargetNodeId = targetId;
    state.portDir = defaultDir === 'out' ? 'out' : 'in';
    state.portKind = 'any';

    const targetBadge = el('ng-pf-target');
    if (targetBadge) {
      targetBadge.textContent = targetModel ? `${targetModel.code} ${targetModel.title}` : targetId;
    }
    el('ng-pf-dir-group')?.querySelectorAll('.ng-dir-btn').forEach((b) => {
      b.classList.toggle('is-active', b.dataset.dir === state.portDir);
    });
    el('ng-pf-kind-group')?.querySelectorAll('.ng-kind-chip').forEach((c) => {
      c.classList.toggle('is-active', c.dataset.kind === state.portKind);
    });
    const labelInput = el('ng-pf-label');
    if (labelInput) labelInput.value = '';

    el('ng-pop-port')?.classList.remove('hidden');
    setTimeout(() => labelInput?.focus(), 20);
  }

  function submitPortPopover() {
    const isEn = app.getLang() === 'en';
    const nid = state.portTargetNodeId || state.selectedId || 'n_turnaround';
    const label = (el('ng-pf-label')?.value || '').trim();
    if (!label) {
      app.toast(isEn ? 'Please enter a port name' : '请输入接入点名称', true);
      el('ng-pf-label')?.focus();
      return;
    }
    const pconf = getNodePorts(nid);
    const pid = `${state.portDir}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
    const portObj = { id: pid, label, kind: state.portKind || 'any', custom: true };
    if (state.portDir === 'out') pconf.outputs.push(portObj);
    else pconf.inputs.push(portObj);

    closePopovers();
    persistLayout();
    renderGraph(app.getState(), app.getStage());
    app.toast(isEn ? `Added ${state.portDir === 'out' ? 'output' : 'input'} port: ${label}` : `已添加${state.portDir === 'out' ? '输出' : '输入'}接入点：${label}`);
  }

  function fitCanvas() {
    const wrap = el('ng-canvas-wrap');
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    if (rect.width < 80 || rect.height < 80) return;

    const ids = _latestModels.length > 0 ? _latestModels.map((m) => m.id) : Object.keys(DEFAULT_POSITIONS);
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    ids.forEach((id) => {
      const p = state.positions[id] || DEFAULT_POSITIONS[id] || { x: 40, y: 40 };
      const card = document.querySelector(`.ng-node[data-nid="${CSS.escape(id)}"]`);
      const w = card ? card.offsetWidth : 256;
      const h = card ? card.offsetHeight : 235;
      minX = Math.min(minX, p.x);
      minY = Math.min(minY, p.y);
      maxX = Math.max(maxX, p.x + w);
      maxY = Math.max(maxY, p.y + h);
    });
    if (!Number.isFinite(minX)) {
      minX = 24;
      minY = 24;
      maxX = 884;
      maxY = 560;
    }
    const contentW = Math.max(300, maxX - minX);
    const contentH = Math.max(240, maxY - minY);
    const scaleX = (rect.width - 56) / contentW;
    const scaleY = (rect.height - 64) / contentH;
    state.zoom = Math.max(0.38, Math.min(1.06, Math.min(scaleX, scaleY)));
    state.panX = Math.round((rect.width - contentW * state.zoom) * 0.5 - minX * state.zoom);
    state.panY = Math.round((rect.height - contentH * state.zoom) * 0.5 - minY * state.zoom);
    applyWorldTransform(true);
  }

  function bindCanvasControls() {
    const wrap = el('ng-canvas-wrap');
    if (!wrap) return;

    wrap.addEventListener('pointerdown', (e) => {
      if (e.target.closest('.ng-node') || e.target.closest('.ng-hud') || e.target.closest('.ng-popover') || e.target.closest('.ng-edge-pill')) return;
      if (state.linking) {
        state.linking = null;
        state.hoverDropPort = null;
        highlightPortStates();
        renderEdges(_latestModels);
        return;
      }
      if (state.selectedEdgeId) {
        state.selectedEdgeId = null;
        renderEdges(_latestModels);
      }
      state.panning = true;
      state.panStartX = e.clientX;
      state.panStartY = e.clientY;
      state.panOriginX = state.panX;
      state.panOriginY = state.panY;
      wrap.classList.add('is-panning');
      wrap.setPointerCapture(e.pointerId);
    });

    window.addEventListener('pointermove', (e) => {
      const rect = wrap.getBoundingClientRect();
      state.pointerWorldX = (e.clientX - rect.left - state.panX) / state.zoom;
      state.pointerWorldY = (e.clientY - rect.top - state.panY) / state.zoom;

      if (state.linking) {
        if (state.linking.isDrag) {
          const dist = Math.hypot(e.clientX - state.linking.startClientX, e.clientY - state.linking.startClientY);
          if (dist > 5) state.linking.moved = true;
        }
        const hit = document.elementFromPoint(e.clientX, e.clientY)?.closest?.('.ng-port-dot');
        if (hit && hit.dataset.nid !== state.linking.nodeId && hit.dataset.dir !== state.linking.dir) {
          state.hoverDropPort = { nodeId: hit.dataset.nid, portId: hit.dataset.pid, dir: hit.dataset.dir };
        } else {
          state.hoverDropPort = null;
        }
        highlightPortStates();
        renderEdges(_latestModels);
      }

      if (!state.panning) return;
      state.panX = Math.round(state.panOriginX + (e.clientX - state.panStartX));
      state.panY = Math.round(state.panOriginY + (e.clientY - state.panStartY));
      applyWorldTransform();
    });

    window.addEventListener('pointerup', (e) => {
      if (state.linking && state.linking.isDrag) {
        const hit = document.elementFromPoint(e.clientX, e.clientY)?.closest?.('.ng-port-dot');
        if (hit && hit.dataset.nid !== state.linking.nodeId && hit.dataset.dir !== state.linking.dir) {
          completeLinkTo(hit.dataset.nid, hit.dataset.pid, hit.dataset.dir);
        } else if (state.linking.moved) {
          // Released a dragged wire on empty space -> cancel cleanly
          state.linking = null;
          state.hoverDropPort = null;
          highlightPortStates();
          renderEdges(_latestModels);
        } else {
          // Short click without drag -> stay in click-to-connect mode!
          state.linking.isDrag = false;
          highlightPortStates();
        }
      }

      if (!state.panning) return;
      state.panning = false;
      wrap.classList.remove('is-panning');
      try { wrap.releasePointerCapture(e.pointerId); } catch {}
    });

    wrap.addEventListener('wheel', (e) => {
      if (e.target.closest('.ng-popover')) return;
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.08 : -0.08;
      state.zoom = Math.max(0.45, Math.min(1.5, +(state.zoom + delta).toFixed(2)));
      applyWorldTransform();
    }, { passive: false });

    // Keyboard shortcuts for fast editing
    window.addEventListener('keydown', (e) => {
      if (app.getMode() !== 'nodegraph') return;
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      const inInput = tag === 'input' || tag === 'textarea' || tag === 'select';
      if (e.key === 'Escape') {
        if (state.linking) {
          state.linking = null;
          state.hoverDropPort = null;
          highlightPortStates();
          renderEdges(_latestModels);
        }
        closePopovers();
        return;
      }
      if (!inInput && (e.key === 'Delete' || e.key === 'Backspace')) {
        if (state.selectedEdgeId) {
          e.preventDefault();
          removeEdge(state.selectedEdgeId);
        } else if (state.selectedId && state.customNodes.some((n) => n.id === state.selectedId)) {
          e.preventDefault();
          deleteCustomNode(state.selectedId);
        }
      }
    });

    // Toolbar buttons
    el('btn-ng-add-node')?.addEventListener('click', () => openNodePopover(null));
    el('btn-ng-add-port')?.addEventListener('click', () => openPortPopover(state.selectedId, 'in'));
    el('btn-ng-del-edge')?.addEventListener('click', () => {
      if (state.selectedEdgeId) removeEdge(state.selectedEdgeId);
    });
    el('btn-ng-fit')?.addEventListener('click', fitCanvas);

    el('btn-ng-reset')?.addEventListener('click', () => {
      state.positions = clone(DEFAULT_POSITIONS);
      state.customNodes = [];
      state.nodePorts = clone(DEFAULT_PORTS);
      state.edges = clone(DEFAULT_EDGES);
      state.edgesCustomized = false;
      state.selectedEdgeId = null;
      state.selectedId = 'n_turnaround';
      state.linking = null;
      state.hoverDropPort = null;
      closePopovers();
      persistLayout();
      renderGraph(app.getState(), app.getStage());
      setTimeout(fitCanvas, 40);
      app.toast(app.getLang() === 'en' ? 'Node graph reset to default' : '节点、接入点与连线已恢复默认配置');
    });

    // Add/Edit Node Popover bindings
    el('btn-ng-pop-node-close')?.addEventListener('click', closePopovers);
    el('btn-ng-nf-submit')?.addEventListener('click', submitNodePopover);
    el('btn-ng-nf-delete')?.addEventListener('click', () => {
      if (state.editingNodeId) deleteCustomNode(state.editingNodeId);
    });
    el('ng-tpl-row')?.querySelectorAll('.ng-tpl-chip').forEach((chip) => {
      chip.addEventListener('click', () => applyNodeTemplate(chip.dataset.tpl));
    });
    el('ng-nf-colors')?.querySelectorAll('.ng-swatch').forEach((sw) => {
      sw.addEventListener('click', () => {
        state.selectedColor = sw.dataset.color;
        el('ng-nf-colors')?.querySelectorAll('.ng-swatch').forEach((x) => {
          x.classList.toggle('is-active', x.dataset.color === state.selectedColor);
        });
      });
    });
    el('ng-nf-title')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitNodePopover();
      }
    });

    // Add Port Popover bindings
    el('btn-ng-pop-port-close')?.addEventListener('click', closePopovers);
    el('btn-ng-pf-submit')?.addEventListener('click', submitPortPopover);
    el('ng-pf-dir-group')?.querySelectorAll('.ng-dir-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.portDir = btn.dataset.dir;
        el('ng-pf-dir-group')?.querySelectorAll('.ng-dir-btn').forEach((b) => {
          b.classList.toggle('is-active', b.dataset.dir === state.portDir);
        });
      });
    });
    el('ng-pf-kind-group')?.querySelectorAll('.ng-kind-chip').forEach((chip) => {
      chip.addEventListener('click', () => {
        state.portKind = chip.dataset.kind;
        el('ng-pf-kind-group')?.querySelectorAll('.ng-kind-chip').forEach((c) => {
          c.classList.toggle('is-active', c.dataset.kind === state.portKind);
        });
      });
    });
    el('ng-pf-label')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        submitPortPopover();
      }
    });
  }

export function initNodeGraph() {
  onRender((S, st) => renderGraph(S, st));
  bindCanvasControls();
  setTimeout(fitCanvas, 90);
}
