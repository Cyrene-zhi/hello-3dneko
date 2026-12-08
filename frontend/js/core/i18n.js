/* Hello 3DNeko Studio — Bilingual ZH/EN Dictionary & Static DOM I18N Sync */

export const I18N = {
  zh: {
    langBtn: 'EN',
    themeBtn: '深 / 浅',
    setupBtn: '部署向导',
    splashSkip: '点击任意处跳过',
    splashSoundBtn: '🔔 开屏音效',
    splashSndTitle: '开屏音效与试听',
    splashSndBell: '🔔 二次元猫铃铛（默认）',
    splashSndKitten: '🐾 奶猫短喵',
    splashSndChirp: '🐱 俏皮上扬喵?',
    splashSndOff: '🔇 静音',
    splashSndUpload: '📁 导入本地音频 (.mp3 / .wav / .ogg)',
    splashSndClear: '移除',
    splashSndTest: '🔊 试听音效',
    splashSndReplay: '▶ 带着音效重播开屏',
    splashSndHint: '默认采用零依赖猫铃铛；可导入任意猫叫或二次元语音本地试听卡点效果（保存于当前浏览器）。',
    splashSndLoaded: '已导入开屏音效',
    splashSndLoadedSession: '已导入开屏音效（仅本次会话有效）',
    obSubtitle: '首次部署检验门禁 · 不成功不给进入下一步',
    obHeadline: '如果你是 AI Agent，请完成此 Studio 的部署',
    obHowTo: '如何使用：请将此页面截图给你的 Agent',
    obCopyGuide: '复制部署指令',
    obCopied: '已复制指令',
    obChk1: '1. 无头 Blender 隔离进程',
    obChk2: '2. 链接 Agent、选择模型并完成握手',
    obUnchecked: '未检验',
    obPassed: '已通过',
    obNotHandshaked: '未握手',
    obBlExe: '可执行文件',
    obBlVer: '版本与 Cycles',
    obProbeBtn: '立即探针校验无头 Blender',
    obProbing: '探针校验中...',
    obAgentLbl: '选择 Agent',
    obModelLbl: '选择模型',
    obHelloBtn: '握手 / 发「你好」实测',
    obTesting: '发送「你好」中...',
    obMcpBtn: '实测 /mcp 握手',
    obLockHintLocked: '两项部署检验全部亮绿灯前，无法进入下一步（不成功不给放行）。',
    obLockHintReady: '两项硬检验全部通过！现在可以进入 Hello 3DNeko Studio。',
    obEnterLocked: '未满足条件 · 请先完成上方 2 项检验',
    obEnterReady: '全部就绪 · 进入 Hello 3DNeko Studio',
    modelDefault: '默认（沿用本地配置）',
    modelCustomOpt: '自定义模型...',
    modelGrpProbed: '本机探针发现',
    modelGrpOfficial: '2026 官方最新',
    probeModelsBtn: '刷新模型探针',
    blPendingProbe: '待探针校验',
    drTitle: '自行选择或新增 Agent（实时探测本机 CLI + 内置 MCP JSON-RPC 2.0）',
    drSub: '点击卡片切换当前推进引擎；支持模型选择、自定义 CLI 与实机延迟握手。',
    drModelLabel: '当前 Agent 模型选择',
    drModelHint: '将自动随 CLI (--model) 与 MCP 载荷透传',
    drSaveModel: '保存模型',
    hsPending: '握手延迟：待测',
    hsOk: '握手成功',
    hsFail: '握手失败',
    helloBtn: '发「你好」实测',
    mcpBtn: '实测 /mcp 握手',
    addAgentBtn: '+ 新增自定义 Agent',
    caTitle: '添加自定义 Agent 通道（持久化到本地工作区）',
    cancel: '取消',
    saveSwitch: '保存并切换',
    avail: '可用',
    unavail: '未检测到',
    ready: '已就绪',
    mcpOnline: 'MCP 在线',
    notInstalled: '未安装',
    del: '删除',
    locate: '定位',
    blPanel: 'Blender 无头实机',
    blProbe: '探针校验',
    blExe: '程序',
    blVer: '版本',
    blDev: 'Cycles',
    blPathLbl: '模型路径（留空则渲染内置网格）',
    blPathPh: '留空 = 内置网格，或填本地 .glb/.blend',
    blRenderBtn: '运行无头 Blender 实拍与检测',
    blRendering: '无头 Blender 渲染中...',
    stages: '管线阶段',
    snaps: '快照回滚点',
    current: '当前',
    modeLive: '无头 Blender 实拍',
    mode3d: '3D 交互视口',
    pinOff: '圈注打点（P）',
    pinOn: '圈注打点：开',
    hidePins: '隐藏图钉',
    showPins: '显示图钉',
    front: '正面',
    q34: '3/4 斜侧',
    back: '背面',
    emptyTitle: '无头 Blender 渲染舞台已就绪',
    emptyDesc: '点击下方按钮将真正跨进程拉起本机无头 Blender（Cycles），渲染三视图并回传拓扑统计，之后可直接在实拍图上打图钉发给 Agent。',
    quickRender: '立即用无头 Blender 渲染演示网格',
    noRenderYet: '尚未触发本次无头渲染 · 点击按钮立刻跨进程拉起 Blender 实拍',
    pinNew: '新建视觉圈注工单（实时同步 MCP）',
    pinPh: '输入给 Agent 的具体修模意见，例如：检查这里法线翻转或穿插',
    saveTicket: '保存工单',
    tabDispatch: '工单与派发',
    tabGate: '审核门',
    tabStream: '实时流',
    tabGlossary: '术语库',
    glossaryBtn: '术语库 (K)',
    glossaryTitle: '图形学与 AI 3D 术语库',
    glossarySearchPh: '搜视觉感受（如：塑料、闪烁、穿模）或中英术语...',
    metrics: '当前阶段遥测',
    tickets: '视觉圈注工单',
    noTickets: '暂无工单。开启「圈注打点」后直接点击渲染图或 3D 视口即可落点建单。',
    extraLbl: '附加指令（随工单发给选定 Agent）',
    extraPh: '可选：补充优先级或约束，例如先修法线再重渲染验证',
    runMode: '执行模式',
    dryRun: '通道校验',
    liveRun: '实机执行',
    dispatchPrefix: '派发给',
    copyPack: '复制任务包',
    copied: '已复制',
    cancelJob: '中止任务',
    gateTitle: '人工视觉审核门',
    gateDesc: '确认无头 Blender 实拍图与数值门禁均满足预期后再签收；否则可打回重修或切换回滚快照。',
    gateReady: '可签收',
    gatePending: '待核验',
    gateApprove: '验收签收并锁定阶段',
    gateReject: '打回重修',
    gateRollback: '回滚快照',
    streamTitle: '无头 Blender & Agent 实时通信流（SSE）',
    sseOnline: 'SSE 实时已连',
    sseReconn: 'SSE 重连中',
    helloPrompt: '你好，请用一句简短中文回复确认已成功连上 Hello 3DNeko Studio。',
    stageNames: {
      s0_2d: '三视图定型', s1_gen: 'AI 3D 生成', s2_mesh: '拓扑与清理', s3_tex: 'UV 与材质', s4_qc: '绑定与终验',
      s1: '几何拓扑', s2: 'UV 与材质', s3: '绑定与交付',
    },
    stageAdd: '+ 新增',
    stageEdit: '编辑',
    stageTitle: '阶段名称',
    stageNote: '备注',
    stageSave: '保存',
    stageCancel: '取消',
    stageTitleRequired: '请输入阶段名称。',
    stageTitleTooLong: '阶段名称最多 40 个字符。',
    stageNoteTooLong: '备注最多 300 个字符。',
    stageEditInvalid: '阶段数据无效。',
    stageNotFound: '找不到这个阶段。',
    stageSaveFailed: '未能保存，请检查本地服务后重试。',
    stageDelete: '删除',
    stageDeletePrompt: '删除阶段',
    stageDeleteAccept: '确认删除',
    stageDeleteCancel: '取消',
    stageDeleteNotFound: '找不到这个阶段。',
    stageDeleteLast: '至少保留一个阶段。',
    stageDeleteBusy: '这个阶段还有未结束的任务，不能删除。',
    stageDeleteHasRecords: '这个阶段已有记录，不能删除。',
    stageDeleteFailed: '未能删除，请检查本地服务后重试。',
    stageOffline: '草稿尚未保存。连接恢复后可保存。',
    statusNames: { passed: '已签收', pending: '待处理', blocked: '待修通', locked: '待解锁' },
    ticketStatuses: { open: '待修', in_progress: '修复中', resolved: '已解决', wont_fix: '无需修改' },
    ticketResolutionPrefix: '修复回执：',
    presetClassic: '3步',
    presetLife: '全流程5步',
    modeGraph: '节点画布',
    mode2d: '2D 三视图工坊',
    taTitle: '2D 三视图制造工坊',
    taUpload: '上传三视图 PNG 自动切片体检',
    taPathPh: '或填本机三视图路径...',
    taLoad: '载入',
    taBriefLbl: '设计简报（点术语库词条可自动插入）',
    taBriefPh: '例：蓝紫渐变发色二次元角色，40度开放 A-Pose，纯白底正交三视图...',
    taPropOpt: '道具正交视图',
    taAgentOpt: '当前 Agent',
    taByokOpt: 'BYOK 图像 API',
    taGenBtn: '生成三视图',
    taCopyBtn: '复制提示词',
    taEmptyTitle: '2D 三视图制造与体检舞台',
    taEmptyDesc: '在左侧直接上传已有三视图 PNG，或写一句角色/道具简报交由 Agent / 图像接口生成；系统会自动切出 3 张 1024px 白底图并检测对齐精度，支持直接打图钉修改。',
    modTitle: 'AI 3D 建模控制台',
    modHttpOpt: '开放 HTTP 3D API',
    modGenOpt: 'Generate (整模)',
    modBangOpt: 'BANG (拆件)',
    modRigOpt: 'Rigging (绑骨)',
    modPromptPh: '可选：补充 3D 建模英文提示词...',
    modDryOpt: '通道预演 (零扣费)',
    modLiveOpt: '实机提交 (幂等锁)',
    modSubmitBtn: '执行 3D 建模',
    ngBarHint: '拖/点端口自由连线 · 双击连线断开 · 随时新增节点与接入点',
    ngAddNode: '+ 新增节点',
    ngAddPort: '+ 接入点',
    ngDelEdge: '断开连线',
    ngFit: '居中适配',
    ngReset: '重置默认',
    ngNfName: '节点名称',
    ngNfNamePh: '例如：风格 LoRA / 外部烘焙服务',
    ngNfCode: '编号',
    ngNfEp: '接入地址 / 节点说明（可选）',
    ngNfEpPh: '例如：http://127.0.0.1:8188 或 MCP 工具名 / 备注',
    ngNfIn: '初始输入接入点 (IN)',
    ngNfInPh: '输入',
    ngNfOut: '初始输出接入点 (OUT)',
    ngNfOutPh: '输出',
    ngNfDel: '删除节点',
    ngPfHead: '添加接入点',
    ngPfIn: '← 输入接入点 (IN)',
    ngPfOut: '输出接入点 (OUT) →',
    ngPfName: '接入点名称',
    ngPfNamePh: '例如：参考图 / 法线贴图 / Webhook',
    ngPfKind: '信号类型（颜色区分）',
    ngPfSubmit: '添加到节点',
    pinChipsLbl: '术语速插:',
    pinMoreTerms: '更多术语...',
    jobsTitle: '进行中 / 最近任务',
    mfltAll: '全部',
    mfltMcp: 'MCP 活动',
    mfltLogs: '系统日志',
    cbReset: '复位',
    runningPill: '运行中',
    comboTitle: '快捷 Prompt 组合（点击直接插入）',
    ngTplLabels: { image_2d: '2D 生图', ai_3d: 'AI 3D 接口', blender: 'Blender 脚本', mcp: 'MCP / Agent', webhook: 'API / Webhook', custom: '自定义空白' },
    ngKindLabels: { any: '通用', prompt: 'Prompt', image: '图像', mesh: '3D模型', json: 'API/JSON', control: '控制流' },
  },
  en: {
    langBtn: '中文',
    themeBtn: 'Dark / Light',
    setupBtn: 'Setup Gate',
    splashSkip: 'Click anywhere to skip',
    splashSoundBtn: '🔔 Splash Sound',
    splashSndTitle: 'Splash Sound & Import',
    splashSndBell: '🔔 Neko Bell (Default)',
    splashSndKitten: '🐾 Short Kitten',
    splashSndChirp: '🐱 Perky Chirp?',
    splashSndOff: '🔇 Mute',
    splashSndUpload: '📁 Import Local Audio (.mp3 / .wav / .ogg)',
    splashSndClear: 'Clear',
    splashSndTest: '🔊 Audition',
    splashSndReplay: '▶ Replay with Sound',
    splashSndHint: 'Defaults to zero-dependency Neko Bell; import any local meow or voice clip to audition synced with the reveal (stored in this browser).',
    splashSndLoaded: 'Imported splash audio',
    splashSndLoadedSession: 'Imported splash audio (session only)',
    obSubtitle: 'First-Run Deployment Gate · All checks must pass before continuing',
    obHeadline: 'If you are an AI Agent, please complete the deployment of this Studio',
    obHowTo: 'How to use: Please screenshot this page and send it to your Agent',
    obCopyGuide: 'Copy Setup Prompt',
    obCopied: 'Copied',
    obChk1: '1. Headless Blender Isolated Worker',
    obChk2: '2. Link Agent, Pick Model & Pass Handshake',
    obUnchecked: 'Pending',
    obPassed: 'Passed',
    obNotHandshaked: 'Not Tested',
    obBlExe: 'Executable',
    obBlVer: 'Version & Cycles',
    obProbeBtn: 'Probe Headless Blender Now',
    obProbing: 'Probing Blender...',
    obAgentLbl: 'Select Agent',
    obModelLbl: 'Select Model',
    obHelloBtn: 'Send "Hello" Handshake',
    obTesting: 'Sending "Hello"...',
    obMcpBtn: 'Test /mcp Handshake',
    obLockHintLocked: 'Both checks must turn green before unlocking the Studio.',
    obLockHintReady: 'All checks passed! You can now enter Hello 3DNeko Studio.',
    obEnterLocked: 'Blocked · Complete both checks above first',
    obEnterReady: 'All Ready · Enter Hello 3DNeko Studio',
    modelDefault: 'Default (local CLI config)',
    modelCustomOpt: 'Custom model...',
    modelGrpProbed: 'Detected on Host',
    modelGrpOfficial: '2026 Official Models',
    probeModelsBtn: 'Probe Models',
    blPendingProbe: 'Pending probe',
    drTitle: 'Agent & Model Switcher',
    drSub: 'Click any card to switch engine; configure model override, custom CLI, and live latency handshake.',
    drModelLabel: 'Active Agent Model',
    drModelHint: 'Automatically passed via CLI (--model) and MCP payload',
    drSaveModel: 'Save Model',
    hsPending: 'Latency: Untested',
    hsOk: 'Handshake OK',
    hsFail: 'Handshake Failed',
    helloBtn: 'Send "Hello" Test',
    mcpBtn: 'Test /mcp',
    addAgentBtn: '+ Custom',
    caTitle: 'Add Custom Agent Channel (Saved to local workspace)',
    cancel: 'Cancel',
    saveSwitch: 'Save & Select',
    avail: 'Available',
    unavail: 'Not Found',
    ready: 'Ready',
    mcpOnline: 'MCP Online',
    notInstalled: 'Missing',
    del: 'Remove',
    locate: 'Locate',
    blPanel: 'Headless Blender',
    blProbe: 'Probe',
    blExe: 'Binary',
    blVer: 'Version',
    blDev: 'Cycles',
    blPathLbl: 'Model path (blank = open demo mesh)',
    blPathPh: 'Blank = demo mesh, or local .glb/.blend path',
    blRenderBtn: 'Run Headless Blender Render & Audit',
    blRendering: 'Rendering in Blender...',
    stages: 'Pipeline Stages',
    snaps: 'Rollback Snapshots',
    current: 'Active',
    modeLive: 'Blender Renders',
    mode3d: '3D Viewport',
    pinOff: 'Pin Mode (P)',
    pinOn: 'Pin Mode: ON',
    hidePins: 'Hide Pins',
    showPins: 'Show Pins',
    front: 'Front',
    q34: '3/4 View',
    back: 'Back',
    emptyTitle: 'Headless Blender Stage Ready',
    emptyDesc: 'Click below to launch headless Blender (Cycles) in an isolated subprocess, render 3 studio views, and inspect mesh topology.',
    quickRender: 'Render Open Demo Mesh with Blender',
    noRenderYet: 'No render yet · Click to run real headless Blender preview',
    pinNew: 'New Visual Pin Ticket (Synced to MCP)',
    pinPh: 'Describe the issue for your Agent, e.g. check hem normals or overlap',
    saveTicket: 'Save Ticket',
    tabDispatch: 'Tickets & Run',
    tabGate: 'Approval Gate',
    tabStream: 'Live Stream',
    tabGlossary: 'Glossary',
    glossaryBtn: 'Glossary (K)',
    glossaryTitle: 'Graphics & AI 3D Glossary',
    glossarySearchPh: 'Search visual cue (e.g. shimmer, sheen, manifold) or EN/CN term...',
    metrics: 'Stage Telemetry',
    tickets: 'Visual Pin Tickets',
    noTickets: 'No tickets yet. Enable Pin Mode and click anywhere on the render or 3D viewport.',
    extraLbl: 'Additional Instruction',
    extraPh: 'Optional constraints or priority notes sent with visual tickets',
    runMode: 'Execution Mode',
    dryRun: 'Dry-Run Check',
    liveRun: 'Live Execute',
    dispatchPrefix: 'Dispatch to',
    copyPack: 'Copy Task Pack',
    copied: 'Copied',
    cancelJob: 'Cancel Job',
    gateTitle: 'Human Visual Approval Gate',
    gateDesc: 'Approve only after verifying headless Blender renders and numeric gates; otherwise reject or roll back.',
    gateReady: 'Ready to Approve',
    gatePending: 'Needs Review',
    gateApprove: 'Approve & Lock Stage',
    gateReject: 'Reject & Rework',
    gateRollback: 'Rollback Snapshot',
    streamTitle: 'Headless Blender & Agent Live Stream (SSE)',
    sseOnline: 'SSE Live',
    sseReconn: 'SSE Reconnecting',
    helloPrompt: 'Hello, please reply in one short sentence confirming you are connected to Hello 3DNeko Studio.',
    stageNames: {
      s0_2d: '2D Turnaround', s1_gen: 'AI 3D Gen', s2_mesh: 'Retopo & Clean', s3_tex: 'UV & Material', s4_qc: 'Rig & Final QC',
      s1: 'Mesh & Retopo', s2: 'UV & Material', s3: 'Rig & Delivery',
    },
    stageAdd: '+ Add',
    stageEdit: 'Edit',
    stageTitle: 'Stage name',
    stageNote: 'Notes',
    stageSave: 'Save',
    stageCancel: 'Cancel',
    stageTitleRequired: 'Enter a stage name.',
    stageTitleTooLong: 'Use at most 40 characters for the name.',
    stageNoteTooLong: 'Use at most 300 characters for notes.',
    stageEditInvalid: 'Invalid stage data.',
    stageNotFound: 'Stage not found.',
    stageSaveFailed: 'Could not save. Check the local server and try again.',
    stageDelete: 'Delete',
    stageDeletePrompt: 'Delete stage',
    stageDeleteAccept: 'Confirm deletion',
    stageDeleteCancel: 'Cancel',
    stageDeleteNotFound: 'Stage not found.',
    stageDeleteLast: 'Keep at least one stage.',
    stageDeleteBusy: 'This stage has unfinished jobs and cannot be deleted.',
    stageDeleteHasRecords: 'This stage has records and cannot be deleted.',
    stageDeleteFailed: 'Could not delete. Check the local server and try again.',
    stageOffline: 'Draft not saved. Reconnect to save.',
    statusNames: { passed: 'Approved', pending: 'Pending', blocked: 'Needs Fix', locked: 'Locked' },
    ticketStatuses: { open: 'Open', in_progress: 'In Progress', resolved: 'Resolved', wont_fix: "Won't Fix" },
    ticketResolutionPrefix: 'Resolution: ',
    presetClassic: '3-Step',
    presetLife: '5-Stage',
    modeGraph: 'Node Graph',
    mode2d: '2D Turnaround',
    taTitle: '2D Turnaround Studio',
    taUpload: 'Upload Turnaround PNG & Auto-Slice',
    taPathPh: 'Or paste local PNG path...',
    taLoad: 'Load',
    taBriefLbl: 'Design Brief (click glossary terms to insert)',
    taBriefPh: 'e.g. Stylized character, 40-deg open A-Pose, orthographic 3-view on pure white background...',
    taPropOpt: 'Prop Ortho Views',
    taAgentOpt: 'Active Agent',
    taByokOpt: 'BYOK Image API',
    taGenBtn: 'Generate Views',
    taCopyBtn: 'Copy Prompt',
    taEmptyTitle: '2D Turnaround & Preflight Stage',
    taEmptyDesc: 'Upload an existing 3-view PNG on the left, or write a short brief for your Agent / Image API. Studio slices 3×1024 white-bg views, checks alignment, and supports visual pins.',
    modTitle: 'AI 3D Modeling Console',
    modHttpOpt: 'Open HTTP 3D API',
    modGenOpt: 'Generate (Full)',
    modBangOpt: 'BANG (Split Parts)',
    modRigOpt: 'Rigging (Auto-Rig)',
    modPromptPh: 'Optional extra 3D modeling prompt...',
    modDryOpt: 'Dry-Run (Free)',
    modLiveOpt: 'Live Submit (Locked)',
    modSubmitBtn: 'Run 3D Modeling',
    ngBarHint: 'Drag/click ports to link · Double-click wire to unlink · Add nodes & ports freely',
    ngAddNode: '+ Add Node',
    ngAddPort: '+ Add Port',
    ngDelEdge: 'Unlink',
    ngFit: 'Fit View',
    ngReset: 'Reset',
    ngNfName: 'Node Name',
    ngNfNamePh: 'e.g. Style LoRA / External Baker',
    ngNfCode: 'Tag',
    ngNfEp: 'Endpoint / Note (optional)',
    ngNfEpPh: 'e.g. http://127.0.0.1:8188 or MCP tool / note',
    ngNfIn: 'Initial Input Port (IN)',
    ngNfInPh: 'Input',
    ngNfOut: 'Initial Output Port (OUT)',
    ngNfOutPh: 'Output',
    ngNfDel: 'Delete Node',
    ngPfHead: 'Add Port',
    ngPfIn: '← Input Port (IN)',
    ngPfOut: 'Output Port (OUT) →',
    ngPfName: 'Port Name',
    ngPfNamePh: 'e.g. Ref Image / Normal Map / Webhook',
    ngPfKind: 'Signal Type (color-coded)',
    ngPfSubmit: 'Add to Node',
    pinChipsLbl: 'Quick Terms:',
    pinMoreTerms: 'More Terms...',
    jobsTitle: 'Active / Recent Jobs',
    mfltAll: 'All',
    mfltMcp: 'MCP',
    mfltLogs: 'Logs',
    cbReset: 'Reset',
    runningPill: 'Running',
    comboTitle: 'Quick Prompt Combos (click to insert)',
    ngTplLabels: { image_2d: '2D Image', ai_3d: 'AI 3D API', blender: 'Blender Script', mcp: 'MCP / Agent', webhook: 'API / Webhook', custom: 'Blank Custom' },
    ngKindLabels: { any: 'Any', prompt: 'Prompt', image: 'Image', mesh: '3D Mesh', json: 'API/JSON', control: 'Control' },
  },
};

export function translate(lang, key) {
  return (I18N[lang] || I18N.zh)[key] || key;
}

export function applyStaticI18n(lang) {
  const t = (key) => translate(lang, key);
  const $ = (id) => document.getElementById(id);
  const setTxt = (id, key) => { const e = $(id); if (e) e.textContent = t(key); };
  const setPh = (id, key) => { const e = $(id); if (e) e.placeholder = t(key); };

  document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
  setTxt('splash-skip-text', 'splashSkip');
  setTxt('ob-btn-splash-sound', 'splashSoundBtn');
  setTxt('splash-snd-title', 'splashSndTitle');
  setTxt('splash-snd-opt-bell', 'splashSndBell');
  setTxt('splash-snd-opt-kitten', 'splashSndKitten');
  setTxt('splash-snd-opt-chirp', 'splashSndChirp');
  setTxt('splash-snd-opt-off', 'splashSndOff');
  setTxt('btn-splash-snd-upload', 'splashSndUpload');
  setTxt('btn-splash-snd-clear', 'splashSndClear');
  setTxt('btn-splash-snd-test', 'splashSndTest');
  setTxt('btn-splash-snd-replay', 'splashSndReplay');
  setTxt('splash-snd-hint', 'splashSndHint');
  setTxt('ob-btn-lang', 'langBtn');
  setTxt('btn-lang', 'langBtn');
  setTxt('ob-btn-theme', 'themeBtn');
  setTxt('btn-theme', 'themeBtn');
  setTxt('btn-open-setup', 'setupBtn');

  setTxt('ob-subtitle', 'obSubtitle');
  setTxt('ob-ai-headline', 'obHeadline');
  setTxt('ob-howto-line', 'obHowTo');
  setTxt('ob-copy-guide-text', 'obCopyGuide');
  setTxt('ob-chk1-title', 'obChk1');
  setTxt('ob-chk2-title', 'obChk2');
  setTxt('ob-lbl-blexe', 'obBlExe');
  setTxt('ob-lbl-blver', 'obBlVer');
  setTxt('ob-lbl-agent', 'obAgentLbl');
  if ($('ob-btn-probe') && !$('ob-btn-probe').disabled) setTxt('ob-btn-probe-text', 'obProbeBtn');
  if ($('ob-btn-hello') && !$('ob-btn-hello').disabled) setTxt('ob-btn-hello-text', 'obHelloBtn');
  setTxt('ob-btn-mcp-text', 'obMcpBtn');

  setTxt('dr-title', 'drTitle');
  setTxt('dr-sub', 'drSub');
  if ($('btn-hello-agent') && !$('btn-hello-agent').disabled) setTxt('btn-hello-text', 'helloBtn');
  setTxt('btn-test-mcp', 'mcpBtn');
  setTxt('btn-toggle-add-agent', 'addAgentBtn');
  setTxt('ca-title', 'caTitle');
  setTxt('btn-ca-cancel', 'cancel');
  setTxt('btn-ca-save', 'saveSwitch');

  setTxt('t-bl-panel', 'blPanel');
  if ($('btn-blender-probe') && !$('btn-blender-probe').disabled) setTxt('btn-blender-probe', 'blProbe');
  setTxt('t-bl-exe', 'blExe');
  setTxt('t-bl-ver', 'blVer');
  setTxt('t-bl-dev', 'blDev');
  setTxt('t-bl-path-lbl', 'blPathLbl');
  setPh('bl-input-path', 'blPathPh');
  if ($('btn-blender-render') && !$('btn-blender-render').disabled) setTxt('bl-render-text', 'blRenderBtn');

  const sseBadge = $('top-sse-badge');
  if (sseBadge && sseBadge.textContent !== '-') {
    sseBadge.textContent = sseBadge.classList.contains('badge-ok') ? t('sseOnline') : t('sseReconn');
  }

  setTxt('t-stages', 'stages');
  setTxt('t-snaps', 'snaps');
  setTxt('t-mode-live', 'modeLive');
  setTxt('t-mode-3d', 'mode3d');
  setTxt('t-ang-front', 'front');
  setTxt('t-ang-34', 'q34');
  setTxt('t-ang-back', 'back');
  setTxt('t-empty-title', 'emptyTitle');
  setTxt('t-empty-desc', 'emptyDesc');
  setTxt('t-quick-render', 'quickRender');
  setTxt('t-pin-new', 'pinNew');
  setPh('pin-note', 'pinPh');
  setTxt('btn-pin-cancel', 'cancel');
  setTxt('btn-pin-save', 'saveTicket');

  setTxt('t-tab-dispatch', 'tabDispatch');
  setTxt('t-tab-gate', 'tabGate');
  setTxt('t-tab-stream', 'tabStream');
  setTxt('t-tab-glossary', 'tabGlossary');
  setTxt('btn-open-glossary', 'glossaryBtn');
  setTxt('t-glossary-title', 'glossaryTitle');
  setPh('glossary-search', 'glossarySearchPh');
  setTxt('t-metrics', 'metrics');
  setTxt('t-tickets', 'tickets');
  setTxt('t-extra-lbl', 'extraLbl');
  setPh('dispatch-note', 'extraPh');
  setTxt('t-run-mode', 'runMode');
  setTxt('t-dry-run', 'dryRun');
  setTxt('t-live-run', 'liveRun');
  setTxt('copy-label', 'copyPack');
  setTxt('btn-cancel-job', 'cancelJob');
  setTxt('t-gate-title', 'gateTitle');
  setTxt('t-gate-desc', 'gateDesc');
  setTxt('t-gate-approve', 'gateApprove');
  setTxt('btn-gate-reject', 'gateReject');
  setTxt('t-gate-rollback', 'gateRollback');
  setTxt('t-stream-title', 'streamTitle');

  setTxt('btn-preset-classic', 'presetClassic');
  setTxt('btn-preset-lifecycle', 'presetLife');
  setTxt('t-mode-graph', 'modeGraph');
  setTxt('t-mode-2d', 'mode2d');
  setTxt('t-ta-title', 'taTitle');
  setTxt('t-ta-upload', 'taUpload');
  setPh('ta-local-path', 'taPathPh');
  setTxt('btn-ta-ingest-path', 'taLoad');
  setTxt('t-ta-brief-lbl', 'taBriefLbl');
  setPh('ta-brief', 'taBriefPh');
  setTxt('opt-ta-prop', 'taPropOpt');
  setTxt('opt-ta-agent', 'taAgentOpt');
  setTxt('opt-ta-byok', 'taByokOpt');
  setTxt('btn-ta-generate', 'taGenBtn');
  setTxt('btn-ta-copy-prompt', 'taCopyBtn');
  setTxt('t-ta-empty-title', 'taEmptyTitle');
  setTxt('t-ta-empty-desc', 'taEmptyDesc');
  setTxt('t-mod-title', 'modTitle');
  setTxt('opt-mod-http', 'modHttpOpt');
  setTxt('opt-mod-gen', 'modGenOpt');
  setTxt('opt-mod-bang', 'modBangOpt');
  setTxt('opt-mod-rig', 'modRigOpt');
  setPh('mod-prompt', 'modPromptPh');
  setTxt('opt-mod-dry', 'modDryOpt');
  setTxt('opt-mod-live', 'modLiveOpt');
  setTxt('btn-mod-submit', 'modSubmitBtn');
  setTxt('ng-bar-hint', 'ngBarHint');
  setTxt('btn-ng-add-node', 'ngAddNode');
  setTxt('btn-ng-add-port', 'ngAddPort');
  setTxt('btn-ng-del-edge', 'ngDelEdge');
  setTxt('btn-ng-fit', 'ngFit');
  setTxt('btn-ng-reset', 'ngReset');
  setTxt('t-ng-nf-name', 'ngNfName');
  setPh('ng-nf-title', 'ngNfNamePh');
  setTxt('t-ng-nf-code', 'ngNfCode');
  setTxt('t-ng-nf-ep', 'ngNfEp');
  setPh('ng-nf-endpoint', 'ngNfEpPh');
  setTxt('t-ng-nf-in', 'ngNfIn');
  setPh('ng-nf-in', 'ngNfInPh');
  setTxt('t-ng-nf-out', 'ngNfOut');
  setPh('ng-nf-out', 'ngNfOutPh');
  setTxt('btn-ng-nf-delete', 'ngNfDel');
  setTxt('t-ng-pf-head', 'ngPfHead');
  setTxt('t-ng-pf-in', 'ngPfIn');
  setTxt('t-ng-pf-out', 'ngPfOut');
  setTxt('t-ng-pf-name', 'ngPfName');
  setPh('ng-pf-label', 'ngPfNamePh');
  setTxt('t-ng-pf-kind', 'ngPfKind');
  setTxt('btn-ng-pf-submit', 'ngPfSubmit');
  setTxt('t-pin-chips-lbl', 'pinChipsLbl');
  setTxt('btn-pin-glossary', 'pinMoreTerms');
  setTxt('t-jobs-title', 'jobsTitle');
  setTxt('t-mflt-all', 'mfltAll');
  setTxt('t-mflt-mcp', 'mfltMcp');
  setTxt('t-mflt-logs', 'mfltLogs');
  setTxt('btn-cb-reset', 'cbReset');
  setTxt('running-job-pill', 'runningPill');
  setTxt('t-combo-title', 'comboTitle');

  const tplMap = t('ngTplLabels') || {};
  document.querySelectorAll('#ng-tpl-row [data-tpl]').forEach((b) => {
    if (tplMap[b.dataset.tpl]) b.textContent = tplMap[b.dataset.tpl];
  });
  const kindMap = t('ngKindLabels') || {};
  document.querySelectorAll('#ng-pf-kind-group [data-ktxt]').forEach((sp) => {
    if (kindMap[sp.dataset.ktxt]) sp.textContent = kindMap[sp.dataset.ktxt];
  });
  if ($('ng-pop-node')) $('ng-pop-node').setAttribute('aria-label', lang === 'en' ? 'Add or Edit Node' : '新增或编辑节点');
  if ($('ng-pop-port')) $('ng-pop-port').setAttribute('aria-label', lang === 'en' ? 'Add Port' : '添加接入点');
}
