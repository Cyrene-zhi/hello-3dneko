/* Hello 3DNeko Studio — Built-in 125+ Graphics & AI 3D Glossary Module (Zero-CDN) */
(function () {
  const app = window.StudioApp;
  if (!app) return;

  const state = {
    loaded: false,
    query: '',
    category: '',
    domain: '',
    data: null,
    timer: null,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function domainBadgeClass(domain) {
    if (domain === '3D管线') return 'badge-ok';
    if (domain === '生图') return 'badge-warn';
    return '';
  }

  function insertTextIntoTarget(snippet) {
    const target = app.getInsertTarget();
    if (!target) {
      navigator.clipboard?.writeText(snippet).catch(() => {});
      app.toast(app.getLang() === 'en' ? `Copied: ${snippet}` : `已复制术语：${snippet}`);
      return;
    }
    const cur = target.value || '';
    const sep = cur.trim() ? (cur.trim().endsWith(',') || cur.trim().endsWith('，') ? ' ' : ', ') : '';
    target.value = cur + sep + snippet;
    target.focus();
    target.dispatchEvent(new Event('input', { bubbles: true }));
    app.toast(app.getLang() === 'en' ? `Inserted into input: ${snippet}` : `已插入到当前输入框：${snippet}`);
  }

  async function fetchGlossary() {
    const params = new URLSearchParams();
    if (state.query) params.set('q', state.query);
    if (state.category) params.set('category', state.category);
    if (state.domain) params.set('domain', state.domain);
    params.set('limit', '60');
    try {
      state.data = await app.api(`/api/glossary?${params.toString()}`);
      state.loaded = true;
      renderGlossary();
    } catch (err) {
      app.toast(err.message, true);
    }
  }

  function renderGlossary() {
    const data = state.data;
    if (!data) return;
    const isEn = app.getLang() === 'en';
    const esc = app.escHtml;
    const domainLabel = (d) => {
      if (!isEn) return d;
      const map = { '3D管线': '3D Pipeline', '生图': '2D Gen', '引擎': 'Engine', '渲染': 'Rendering', '着色': 'Shading', '通用': 'General', '材质': 'Materials', '灯光': 'Lighting', '几何': 'Geometry' };
      return map[d] || d;
    };

    const countEl = el('glossary-count-badge');
    if (countEl) {
      countEl.textContent = `${data.matched} / ${data.total_catalog}`;
    }

    const catSel = el('glossary-cat-select');
    if (catSel && Array.isArray(data.categories)) {
      const catKey = `${isEn ? 'en' : 'zh'}:${data.categories.length}`;
      if (catSel.dataset.catKey !== catKey) {
        catSel.dataset.catKey = catKey;
        const allLabel = isEn ? 'All 10 Categories' : '全部 10 大分类';
        catSel.innerHTML = `<option value="">${allLabel}</option>` + data.categories.map((c) => (
          `<option value="${esc(c.id)}">${c.index}. ${esc(isEn ? c.title_en : c.title_zh)}</option>`
        )).join('');
        catSel.value = state.category;
      }
    }

    const domWrap = el('glossary-domain-pills');
    if (domWrap && Array.isArray(data.domains)) {
      const allBtn = `<button type="button" data-gdom="" class="btn ${state.domain === '' ? 'btn-active' : ''}" style="padding:3px 8px;font-size:11px">${isEn ? 'All' : '全部'}</button>`;
      domWrap.innerHTML = allBtn + data.domains.map((d) => (
        `<button type="button" data-gdom="${esc(d)}" class="btn ${state.domain === d ? 'btn-active' : ''}" style="padding:3px 8px;font-size:11px">${esc(domainLabel(d))}</button>`
      )).join('');
      domWrap.querySelectorAll('[data-gdom]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.domain = btn.dataset.gdom || '';
          fetchGlossary();
        });
      });
    }

    const presetWrap = el('glossary-presets');
    if (presetWrap && Array.isArray(data.presets)) {
      presetWrap.innerHTML = data.presets.map((p) => `
        <button type="button" data-gpreset="${esc(p.id)}" class="btn" style="padding:4px 8px;font-size:11px;text-align:left" title="${esc(p.prompt_template)}">
          + ${esc(isEn ? p.title_en : p.title_zh)}
        </button>
      `).join('');
      presetWrap.querySelectorAll('[data-gpreset]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const found = data.presets.find((x) => x.id === btn.dataset.gpreset);
          if (found) insertTextIntoTarget(found.prompt_template);
        });
      });
    }

    const listEl = el('glossary-list');
    if (!listEl) return;
    if (!data.items || !data.items.length) {
      listEl.innerHTML = `<div style="font-size:12px;color:var(--fg-secondary);padding:12px;border:1px dashed var(--border);border-radius:8px">${isEn ? 'No matching terms found. Try visual cues like sheen, shimmer, or manifold.' : '没有找到匹配词条，试试搜“塑料”“闪烁”“穿模”“白底”或英文术语。'}</div>`;
      return;
    }

    listEl.innerHTML = data.items.map((item) => `
      <div class="ticket-item" style="gap:5px">
        <div class="between" style="align-items:flex-start;gap:6px">
          <div style="min-width:0">
            <div style="font-size:12px;font-weight:600;color:var(--fg)">${esc(item.term_en)}</div>
            ${item.term_zh ? `<div style="font-size:11px;color:var(--fg-secondary)">${esc(item.term_zh)}</div>` : ''}
          </div>
          <span class="badge ${domainBadgeClass(item.domain)}" style="font-size:10px;padding:1px 6px;flex-shrink:0">${esc(domainLabel(item.domain))}</span>
        </div>
        <div style="font-size:12px;color:var(--fg)"><strong>${isEn ? 'Visual:' : '画面表现：'}</strong>${esc(item.visual_cue)}</div>
        <div style="font-size:11px;color:var(--fg-secondary)"><strong>${isEn ? 'Mechanism:' : '核心机制：'}</strong>${esc(item.mechanism)}</div>
        ${item.qa_hint ? `<div style="font-size:11px;color:var(--primary)"><strong>3DNeko：</strong>${esc(item.qa_hint)}</div>` : ''}
        <div class="row" style="justify-content:flex-end;gap:6px;margin-top:2px">
          <button type="button" data-gins="${esc(item.prompt_token)}" class="btn btn-primary" style="padding:2px 8px;font-size:11px">${isEn ? 'Insert' : '插入当前框'}</button>
          <button type="button" data-gcopy="${esc(item.term_en)}" class="btn" style="padding:2px 8px;font-size:11px">${isEn ? 'Copy EN' : '复制英文'}</button>
        </div>
      </div>
    `).join('');

    listEl.querySelectorAll('[data-gins]').forEach((btn) => {
      btn.addEventListener('click', () => insertTextIntoTarget(btn.dataset.gins || ''));
    });
    listEl.querySelectorAll('[data-gcopy]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const text = btn.dataset.gcopy || '';
        try { await navigator.clipboard.writeText(text); } catch {}
        app.toast(isEn ? `Copied: ${text}` : `已复制：${text}`);
      });
    });
  }

  function openGlossaryWithQuery(query) {
    app.switchRightTab('glossary');
    const searchEl = el('glossary-search');
    if (typeof query === 'string') {
      state.query = query;
      state.category = '';
      state.domain = '';
      if (searchEl) searchEl.value = query;
      const catSel = el('glossary-cat-select');
      if (catSel) catSel.value = '';
    }
    fetchGlossary();
    if (searchEl) setTimeout(() => searchEl.focus(), 40);
  }

  function bindEvents() {
    const searchEl = el('glossary-search');
    if (searchEl) {
      searchEl.addEventListener('input', () => {
        state.query = searchEl.value.trim();
        clearTimeout(state.timer);
        state.timer = setTimeout(fetchGlossary, 120);
      });
    }
    const catSel = el('glossary-cat-select');
    if (catSel) {
      catSel.addEventListener('change', () => {
        state.category = catSel.value;
        fetchGlossary();
      });
    }
    const topBtn = el('btn-open-glossary');
    if (topBtn) {
      topBtn.addEventListener('click', () => openGlossaryWithQuery());
    }

    document.querySelectorAll('[data-pin-chip]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const noteEl = el('pin-note');
        if (!noteEl) return;
        const val = btn.dataset.pinChip || '';
        const cur = noteEl.value.trim();
        noteEl.value = cur ? `${cur}, ${val}` : val;
        noteEl.focus();
      });
    });

    const pinMore = el('btn-pin-glossary');
    if (pinMore) {
      pinMore.addEventListener('click', () => openGlossaryWithQuery(''));
    }

    window.addEventListener('keydown', (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName || '')) return;
      if ((e.key === 'k' || e.key === 'K') && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        openGlossaryWithQuery();
      }
    });
  }

  app.openGlossary = openGlossaryWithQuery;
  let lastLang = '';
  app.onRender(() => {
    const curLang = app.getLang();
    if (!state.loaded && app.getRightTab() === 'glossary') {
      lastLang = curLang;
      fetchGlossary();
    } else if (state.loaded && lastLang !== curLang) {
      lastLang = curLang;
      renderGlossary();
    }
  });

  bindEvents();
  fetchGlossary();
})();
