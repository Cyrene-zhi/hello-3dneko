/* Hello 3DNeko Studio — Unified Backend REST API & SSE Transport Layer (Zero-CDN) */

export async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

const post = (path, body = {}) => api(path, { method: 'POST', body: JSON.stringify(body) });
const patch = (path, body = {}) => api(path, { method: 'PATCH', body: JSON.stringify(body) });
const del = (path) => api(path, { method: 'DELETE' });

/**
 * Typed facade over every backend route exposed by pipeline/studio_http.py.
 */
export const StudioAPI = {
  // Core state & preferences
  getState: () => api('/api/state'),
  setPreferences: (payload) => post('/api/preferences', payload),

  // Onboarding gate
  completeOnboarding: () => post('/api/onboarding/complete', {}),
  resetOnboarding: () => post('/api/onboarding/reset', {}),

  // Stage & workflow presets
  selectStage: (stageId) => post('/api/stage/select', { stage_id: stageId }),
  createStage: (payload) => post('/api/stages', payload),
  updateStage: (stageId, payload) => patch(`/api/stages/${encodeURIComponent(stageId)}`, payload),
  deleteStage: (stageId) => del(`/api/stages/${encodeURIComponent(stageId)}`),
  applyWorkflowPreset: (preset) => post('/api/workflow/preset', { preset }),

  // BYOA agents & models
  selectAgent: (agentId) => post('/api/agents/select', { agent_id: agentId }),
  upsertCustomAgent: (payload) => post('/api/agents', payload),
  deleteCustomAgent: (agentId) => del(`/api/agents/${encodeURIComponent(agentId)}`),
  pingAgent: (payload) => post('/api/agents/ping', payload),
  probeModels: () => post('/api/models/probe', {}),

  // Headless Blender worker
  probeBlender: () => post('/api/blender/probe', {}),
  renderBlender: (payload) => post('/api/blender/render', payload),

  // 2D Turnaround workbench
  buildTurnaroundPrompt: (payload) => post('/api/turnaround/prompt', payload),
  ingestTurnaround: (payload) => post('/api/turnaround/ingest', payload),
  generateTurnaround: (payload) => post('/api/turnaround/generate', payload),

  // AI 3D modeling providers & local BYOK credentials
  startModelingJob: (payload) => post('/api/modeling/generate', payload),
  resumeModelingJob: (jobId) => post(`/api/modeling/jobs/${encodeURIComponent(jobId)}/resume`, {}),
  getCredentials: () => api('/api/credentials'),
  saveCredentials: (payload) => post('/api/credentials', payload),

  // Visual pin tickets
  createTicket: (payload) => post('/api/tickets', payload),
  updateTicket: (stageId, ticketId, payload) =>
    patch(`/api/tickets/${encodeURIComponent(stageId)}/${encodeURIComponent(ticketId)}`, payload),
  deleteTicket: (stageId, ticketId) =>
    del(`/api/tickets/${encodeURIComponent(stageId)}/${encodeURIComponent(ticketId)}`),

  // Dispatch, approval gate, jobs & MCP controls
  dispatchToAgent: (payload) => post('/api/dispatch', payload),
  updateGate: (payload) => post('/api/gate', payload),
  cancelJob: (jobId) => post(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {}),
  setMcpHold: (hold) => post('/api/mcp/hold', { hold: Boolean(hold) }),
  resetCircuitBreaker: () => post('/api/circuit-breaker/reset', {}),

  // Node graph layout persistence & Skill-driven repair nodes
  saveGraphLayout: (layout) => post('/api/graph/layout', layout),
  listSkills: () => api('/api/skills'),
  readSkill: (skillId) => api(`/api/skills/${encodeURIComponent(skillId)}`),
  dispatchSkillRepair: (payload) => post('/api/skills/dispatch', payload),

  // Built-in 125+ graphics & 3D glossary
  searchGlossary: (params) => api(`/api/glossary?${params.toString()}`),

  // Live SSE event bus (/api/events)
  connectSSE(handlers = {}) {
    const es = new EventSource('/api/events');
    if (handlers.onOpen) es.onopen = handlers.onOpen;
    if (handlers.onError) es.onerror = handlers.onError;
    for (const evt of ['state', 'render_complete', 'log', 'mcp_activity', 'job', 'turnaround_ready']) {
      if (typeof handlers[evt] === 'function') {
        es.addEventListener(evt, (ev) => {
          try {
            handlers[evt](ev.data ? JSON.parse(ev.data) : null);
          } catch {
            handlers[evt](null);
          }
        });
      }
    }
    return es;
  },
};
