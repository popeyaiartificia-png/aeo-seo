// ===================== Papermark UI & FEATURE SUITE =====================
// 1) Dark/light theme and compact density
// 2) Sidebar Quick-Filter + Collapsible Nav Sections
// 3) Global Command Palette (Cmd/Ctrl+K) & Keyboard Shortcuts (?)
// 4) 4 New Workspaces: CWV & Speed Budget, Rich Result Schema Previewer,
//    Share-of-Model Matrix & Prompt Simulator, Before & After Results.

(function(){
  const beUrl = () => (typeof gqBackend === 'function' ? gqBackend() : (S?.setup?.backend || (/^https?:$/.test(location.protocol) ? location.origin : ''))).replace(/\/+$/, '');
  const vst = () => (S.vantage = S.vantage || {});
  const vui = () => (S.ui = S.ui || {});

  // ---------------- Theme & Density Persistence ----------------
  try{
    const savedTheme = localStorage.getItem('vos_theme');
    if(savedTheme === 'dark' || savedTheme === 'light') document.documentElement.dataset.theme = savedTheme;
    const savedDens = localStorage.getItem('vos_density');
    if(savedDens === 'compact' || savedDens === 'comfort') document.documentElement.dataset.density = savedDens;
  }catch(_){}

  async function vosApi(path, body){
    const base = beUrl();
    if(!base) throw new Error(`Start the ${APP_NAME} backend (server.py) to run this check`);
    const request = body !== undefined ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
    const response = await fetch(base + '/api/papermark/' + path, request);
    const r = response.status === 404 ? await fetch(base + '/api/vantage/' + path, request) : response;
    let j = null;
    try{ j = await r.json(); }catch(_){}
    if(!r.ok) throw new Error((j && (typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail))) || ('HTTP ' + r.status));
    return j;
  }

  async function runBusy(key, fn){
    vui().vosBusy = key;
    render();
    try{ await fn(); }
    catch(e){ toast(e.message || String(e)); }
    vui().vosBusy = '';
    save();
    render();
  }

  const busyBtn = (act, label, cls = 'pri', extra = '') =>
    `<button class="btn sm ${cls}" data-a="${act}" ${extra} ${vui().vosBusy === act ? 'disabled' : ''}>${vui().vosBusy === act ? 'Working…' : label}</button>`;

  // ---------------- Rebrand + Sidebar Filter + Collapsible Sections ----------------
  let collapsedSecs = {};
  try{ collapsedSecs = JSON.parse(localStorage.getItem('vos_nav_col') || '{}'); }catch(_){}

  if(typeof navHtml === 'function'){
    const _origNavHtml = navHtml;
    navHtml = function(){
      const open = (S.items || []).filter(i => i.flowState !== 'done');
      const cnt = v => {
        if(v === 'tasks') return open.length;
        if(v === 'approvals') return open.filter(i => stageOf(i).kind === 'approve').length;
        const m = typeof VIEW_MOD !== 'undefined' ? VIEW_MOD[v] : null;
        return m ? open.filter(i => i.mod === m).length : 0;
      };
      const q = (vui().vosNavQ || '').trim().toLowerCase();
      const sectionsHtml = NAV.map(([sec, items]) => {
        const vis = items.filter(([, l]) => !q || l.toLowerCase().includes(q) || sec.toLowerCase().includes(q));
        if(!vis.length) return '';
        const isCol = !q && !!collapsedSecs[sec];
        return `<div class="navsec vos-sec ${isCol ? 'collapsed' : ''}" data-a="vosNavSec" data-x="${esc(sec)}"><span>${esc(sec)}</span><i>▾</i></div>` +
          (isCol ? '' : vis.map(([v, l, ic]) => {
            const c = cnt(v);
            return `<button class="navi ${S.view === v ? 'on' : ''}" data-a="go" data-x="${v}">${ico(ic)}<span>${esc(l)}</span>${c ? `<span class="cnt">${c}</span>` : ''}</button>`;
          }).join(''));
      }).join('');
      let tail = '';
      try{
        const raw = _origNavHtml();
        const idx = raw.indexOf('<div class="navsec">Demo</div>');
        if(idx >= 0) tail = raw.slice(idx);
      }catch(_){}
      return `<div class="brand"><i aria-hidden="true">P</i>${APP_NAME}</div>
        <input type="search" class="vos-nav-search" id="vos_nav_q" placeholder="Filter modules…" value="${esc(vui().vosNavQ || '')}" data-in="vosNavQ" aria-label="Filter navigation modules">
        <button class="newbtn" data-a="newTask">${ico('plus')} Create new task</button>
        ${sectionsHtml}
        ${tail}`;
    };
  }

  // Mount the command palette alongside the workspace
  if(typeof render === 'function'){
    const _origRender = render;
    render = function(){
      const out = _origRender.apply(this, arguments);
      try{
        if(!document.getElementById('vos-cmdk-root')){
          const host = document.createElement('div');
          host.id = 'vos-cmdk-root';
          document.body.appendChild(host);
        }
        renderCmdK();
      }catch(_){}
      return out;
    };
  }

  // ---------------- Global Command Palette (Cmd/Ctrl+K) & Shortcuts ----------------
  const CMDK = {open: false, q: '', idx: 0, shortcuts: false};

  function cmdkItems(){
    const q = CMDK.q.trim().toLowerCase();
    const out = [];
    // Views
    NAV.forEach(([sec, list]) => {
      list.forEach(([v, l]) => {
        out.push({kind: 'View · ' + sec, title: l, hint: '#' + v, run: () => { S.view = v; }});
      });
    });
    // Quick Actions
    const isDark = document.documentElement.dataset.theme === 'dark';
    const isCompact = document.documentElement.dataset.density === 'compact';
    out.push(
      {kind: 'Action', title: isDark ? 'Switch to Light Cobalt Theme' : 'Switch to Dark Cobalt Theme', hint: 'Theme', run: () => ACT.vosTheme()},
      {kind: 'Action', title: isCompact ? 'Switch to Comfortable Spacing' : 'Switch to Compact Density', hint: 'Density', run: () => ACT.vosDensity()},
      {kind: 'Action', title: 'Create New Task', hint: 'N', run: () => ACT.newTask && ACT.newTask()},
      {kind: 'Action', title: 'Toggle Automation Mode', hint: 'Autopilot', run: () => ACT.autopilot && ACT.autopilot()},
      {kind: 'Action', title: 'Toggle Fast Mode', hint: 'Policy', run: () => ACT.fastToggle && ACT.fastToggle()},
      {kind: 'Action', title: 'Keyboard Shortcuts Reference', hint: '?', run: () => { CMDK.shortcuts = true; }}
    );
    // 48 Toolbox tools if loaded
    const cat = S?.sve?.toolsCatalog?.groups;
    if(cat){
      Object.entries(cat).forEach(([c, arr]) => {
        arr.forEach(t => {
          out.push({kind: 'Tool · ' + c, title: t.title, hint: t.network ? 'live' : 'tool', run: () => { S.view = 'svetools'; vui().sveTool = t.name; }});
        });
      });
    }
    // Project Pages
    (S?.pages || []).slice(0, 40).forEach(p => {
      out.push({kind: 'Page 360', title: p.url, hint: p.kw || p.type || '', run: () => { S.view = 'pages'; vui().p360 = p.id; }});
    });
    // Open Tasks
    (S?.items || []).filter(i => i.flowState !== 'done').slice(0, 30).forEach(it => {
      out.push({kind: 'Task · ' + (it.prio || 'P2'), title: it.title, hint: it.id, run: () => { vui().openItem = it.id; }});
    });

    const filtered = q ? out.filter(x => (x.title + ' ' + x.kind + ' ' + x.hint).toLowerCase().includes(q)) : out.slice(0, 18);
    return filtered.slice(0, 24);
  }

  function renderCmdK(){
    const el = document.getElementById('vos-cmdk-root');
    if(!el) return;
    if(CMDK.shortcuts){
      el.innerHTML = `<div class="vos-backdrop" data-a="vosCmdClose">
        <div class="vos-palette" onclick="event.stopPropagation()" role="dialog" aria-label="Keyboard shortcuts">
          <div class="vos-pal-head"><b>Keyboard Shortcuts</b><span class="sp"></span><button class="btn sm ghost" data-a="vosCmdClose">Esc</button></div>
          <div class="vos-pal-list" style="padding:14px;gap:8px">
            ${[['Ctrl+K / ⌘K', 'Open Command Palette (jump to any view, tool, page, or task)'],
               ['?', 'Show this shortcuts reference'],
               ['Esc', 'Close Command Palette or Task Drawer'],
               ['↑ / ↓ + Enter', 'Navigate and execute Command Palette items']].map(([k, d]) =>
              `<div class="row" style="justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--line)"><span>${esc(d)}</span><span class="vos-kbd">${esc(k)}</span></div>`).join('')}
          </div>
        </div></div>`;
      return;
    }
    if(!CMDK.open){ el.innerHTML = ''; return; }
    const items = cmdkItems();
    if(CMDK.idx >= items.length) CMDK.idx = Math.max(0, items.length - 1);
    el.innerHTML = `<div class="vos-backdrop" data-a="vosCmdClose">
      <div class="vos-palette" onclick="event.stopPropagation()" role="dialog" aria-label="Command Palette">
        <div class="vos-pal-head">
          <span style="color:var(--cobalt);font-weight:700">⌘</span>
          <input id="vos_cmd_in" type="text" value="${esc(CMDK.q)}" placeholder="Jump to any module, 48 SEO tools, page, task, or action…" autocomplete="off">
          <span class="vos-kbd">Esc</span>
        </div>
        <div class="vos-pal-list">
          ${items.map((it, i) => `<button class="vos-pal-item ${i === CMDK.idx ? 'on' : ''}" data-a="vosCmdPick" data-x="${i}">
            <span class="col" style="gap:1px;min-width:0"><b style="font-size:13px">${esc(it.title)}</b><span class="faint" style="font-size:11px">${esc(it.kind)}</span></span>
            ${it.hint ? `<span class="vos-kbd">${esc(it.hint)}</span>` : ''}
          </button>`).join('') || '<div class="faint" style="padding:18px;text-align:center">No matching commands, tools, or pages.</div>'}
        </div>
        <div class="vos-pal-foot"><span>${APP_NAME} Command Palette</span><span>↑↓ navigate · ↵ run · ? shortcuts</span></div>
      </div>
    </div>`;
    const inp = document.getElementById('vos_cmd_in');
    if(inp && document.activeElement !== inp){ inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
  }

  document.addEventListener('keydown', e => {
    if((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k'){
      e.preventDefault();
      CMDK.open = !CMDK.open; CMDK.shortcuts = false; CMDK.q = ''; CMDK.idx = 0;
      renderCmdK();
      return;
    }
    const inField = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '');
    if(e.key === '?' && !inField && !CMDK.open){
      e.preventDefault(); CMDK.shortcuts = true; renderCmdK(); return;
    }
    if(e.key === 'Escape' && (CMDK.open || CMDK.shortcuts)){
      CMDK.open = false; CMDK.shortcuts = false; renderCmdK(); return;
    }
    if(CMDK.open){
      const items = cmdkItems();
      if(e.key === 'ArrowDown'){ e.preventDefault(); CMDK.idx = Math.min(items.length - 1, CMDK.idx + 1); renderCmdK(); }
      else if(e.key === 'ArrowUp'){ e.preventDefault(); CMDK.idx = Math.max(0, CMDK.idx - 1); renderCmdK(); }
      else if(e.key === 'Enter' && items[CMDK.idx]){
        e.preventDefault();
        const fn = items[CMDK.idx].run;
        CMDK.open = false; CMDK.q = '';
        fn(); save(); render();
      }
    }
  });
  document.addEventListener('input', e => {
    if(e.target?.id === 'vos_cmd_in'){ CMDK.q = e.target.value; CMDK.idx = 0; renderCmdK(); }
  });

  // ---------------- 1) CWV & SPEED BUDGET SIMULATOR ----------------
  function vCwv(){
    const d = vst().cwv;
    const simImg = +(vui().cwvSimImg ?? 45);
    const simJs = +(vui().cwvSimJs ?? 50);
    const simCss = +(vui().cwvSimCss ?? 25);
    const riskPill = r => r === 'good' ? pill('Good', 'ok') : r === 'needs_improvement' ? pill('Needs work', 'warn') : pill('Poor', 'bad');
    const curHtml = d?.html_kb || 85;
    const curBlk = d?.counts?.render_blocking_scripts || 0;
    const projHtml = Math.max(8, Math.round(curHtml * (1 - simCss / 200)));
    const projBlk = Math.max(0, Math.round(curBlk * (1 - simJs / 100)));

    return `${pageHead('CWV & Performance Budget', 'Inspect live HTML resource weight, render-blocking scripts, DOM size and image layout-shift risks, and model optimization savings.')}
    <div class="card col" style="gap:10px">
      <b>Inspect live page budget</b>
      <div class="row" style="gap:8px;flex-wrap:nowrap">
        <input id="vcwv_url" type="url" value="${esc(vui().cwvUrl || (S.project?.domain ? `https://${S.project.domain}/` : ''))}" placeholder="https://example.com/" style="flex:1">
        ${busyBtn('vosCwvCheck', 'Analyze resource budget')}
      </div>
      ${d ? `<div class="grid g4">
        <div class="card kpi"><span class="l">LCP Risk</span><span class="v" style="font-size:18px">${riskPill(d.risk.lcp)}</span><span class="faint">${d.html_kb} KB HTML · ${d.counts.render_blocking_scripts} blocking JS</span></div>
        <div class="card kpi"><span class="l">CLS Risk</span><span class="v" style="font-size:18px">${riskPill(d.risk.cls)}</span><span class="faint">${d.counts.images_missing_dims} images missing width/height</span></div>
        <div class="card kpi"><span class="l">INP Risk</span><span class="v" style="font-size:18px">${riskPill(d.risk.inp)}</span><span class="faint">${d.dom_nodes} DOM nodes · ${d.counts.external_scripts} ext scripts</span></div>
        <div class="card kpi"><span class="l">Inline CSS / Alts</span><span class="v">${d.inline_css_kb} KB</span><span class="faint">${d.counts.images_missing_alt} missing alt</span></div>
      </div>
      <div class="grid g2">
        <div class="card flat col" style="gap:8px">
          <b>What-If Speed Budget Simulator</b>
          <label class="f">Image WebP / compression savings: ${simImg}%<input type="range" min="0" max="80" value="${simImg}" data-ch="ui" data-k="cwvSimImg"></label>
          <label class="f">Defer render-blocking scripts: ${simJs}%<input type="range" min="0" max="100" value="${simJs}" data-ch="ui" data-k="cwvSimJs"></label>
          <label class="f">Trim inline / unused CSS: ${simCss}%<input type="range" min="0" max="80" value="${simCss}" data-ch="ui" data-k="cwvSimCss"></label>
          <div class="note" style="font-size:12px">Projected HTML: <b>${projHtml} KB</b> · Blocking scripts: <b>${curBlk} → ${projBlk}</b> · Image payload reduction: <b>~${simImg}%</b></div>
        </div>
        <div class="card flat col" style="gap:6px">
          <b>Observed render-blocking &amp; resource breakdown</b>
          <div class="tbl"><table><tbody>
            <tr><td>DOM Elements</td><td><b>${d.dom_nodes}</b> ${d.dom_nodes > 1500 ? pill('Heavy (>1500)', 'warn') : pill('Healthy', 'ok')}</td></tr>
            <tr><td>Stylesheets</td><td><b>${d.counts.stylesheets}</b></td></tr>
            <tr><td>Total / External Scripts</td><td><b>${d.counts.total_scripts}</b> / <b>${d.counts.external_scripts}</b></td></tr>
            <tr><td>Images (total / no dims)</td><td><b>${d.counts.images}</b> / <b>${d.counts.images_missing_dims}</b></td></tr>
          </tbody></table></div>
          ${(d.counts.render_blocking_scripts || d.counts.images_missing_dims) ? `<button class="btn sm pri" data-a="vosCwvTask">Create technical optimization task</button>` : ''}
        </div>
      </div>
      <span class="faint" style="font-size:11.5px">${esc(d.note)}</span>` : '<div class="note">Enter a URL above to inspect its live resource budget and simulate Core Web Vitals improvements.</div>'}
    </div>`;
  }

  // ---------------- 2) INTERACTIVE SCHEMA & RICH-RESULT PREVIEWER ----------------
  function vRichSchema(){
    const d = vst().schemaInspect;
    const raw = vui().vschJson || d?.raw_jsonld || '';
    const renderPreviewCard = rep => {
      const p = rep.preview || {};
      return `<div class="vos-serp">
        <div class="row" style="justify-content:space-between"><span class="vos-serp-cite">${esc(p.url || 'https://example.com/')}</span><span class="pill ${rep.valid_required ? 'ok' : 'bad'}" style="font-size:10.5px">${esc(rep.type)}</span></div>
        <div class="vos-serp-title">${esc(p.title || rep.type + ' Rich Result')}</div>
        ${p.description ? `<div style="font-size:12.5px;color:var(--ink2)">${esc(p.description.slice(0, 160))}</div>` : ''}
        ${p.brand || p.price ? `<div class="row" style="gap:8px;font-size:12px;margin-top:4px">${p.brand ? `<span class="pill">Brand: ${esc(p.brand)}</span>` : ''}${p.price ? `<span class="pill ok">Price: ${esc(p.price)}</span>` : ''}</div>` : ''}
        ${(p.breadcrumbs || []).length ? `<div class="faint" style="font-size:12px;margin-top:4px">${p.breadcrumbs.map(b => esc(b.name)).join(' › ')}</div>` : ''}
        ${(p.faqs || []).length ? `<div class="vos-serp-faq">${p.faqs.map(f => `<div><b>▸ ${esc(f.q)}</b><div class="faint">${esc(String(f.a || '').slice(0, 140))}</div></div>`).join('')}</div>` : ''}
        <div class="row" style="gap:6px;margin-top:6px;font-size:11.5px">
          ${rep.missing_required.length ? `<span style="color:var(--bad)">Missing required: ${esc(rep.missing_required.join(', '))}</span>` : '<span style="color:var(--ok)">✓ All required properties present</span>'}
          ${rep.missing_recommended.length ? `<span class="faint">· Recommended: ${esc(rep.missing_recommended.join(', '))}</span>` : ''}
        </div>
      </div>`;
    };

    return `${pageHead('Rich Result & Schema Previewer', 'Inspect JSON-LD from any live URL or custom snippet, validate Google Rich Result properties, and preview how search snippets render.')}
    <div class="card col" style="gap:10px">
      <div class="row" style="gap:8px;flex-wrap:wrap">
        <input id="vsch_url" type="url" value="${esc(vui().vschUrl || (S.project?.domain ? `https://${S.project.domain}/` : ''))}" placeholder="https://example.com/page" style="flex:1;min-width:240px">
        ${busyBtn('vosSchemaFetch', 'Fetch & inspect URL')}
      </div>
      <label class="f">Or paste / edit JSON-LD directly<textarea id="vsch_json" rows="7" class="mono" placeholder='{"@context":"https://schema.org","@type":"FAQPage","mainEntity":[{"@type":"Question","name":"How long does it take?","acceptedAnswer":{"@type":"Answer","text":"Usually 30 minutes."}}]}'>${esc(raw)}</textarea></label>
      <div>${busyBtn('vosSchemaValidate', 'Validate & preview JSON-LD', 'ok')}</div>
    </div>
    ${d ? `<div class="col" style="gap:12px">
      <div class="row" style="justify-content:space-between"><b>Detected Schema Nodes (${d.node_count})</b>${d.source_url ? `<span class="faint mono">${esc(d.source_url)}</span>` : ''}</div>
      <div class="grid g2">${d.reports.map(renderPreviewCard).join('') || '<div class="note">No @type JSON-LD nodes detected.</div>'}</div>
    </div>` : ''}`;
  }

  // ---------------- 3) AI SHARE-OF-MODEL MATRIX & PROMPT SIMULATOR ----------------
  function vModelMatrix(){
    const A = typeof aiv === 'function' ? aiv() : {prompts: [], runs: []};
    const run = A.runs?.[0];
    const sim = vst().aiSim;
    const stages = ['Awareness', 'Consideration', 'Comparison', 'Decision'];
    const classifyStage = q => {
      const s = String(q || '').toLowerCase();
      if(/vs|compare|alternative|better/.test(s)) return 'Comparison';
      if(/price|cost|book|near me|quote|buy/.test(s)) return 'Decision';
      if(/best|top|review|clinic|provider/.test(s)) return 'Consideration';
      return 'Awareness';
    };
    const provs = run?.providers?.length ? run.providers : ['openai', 'perplexity', 'gemini', 'claude'];
    const our = typeof ourHost === 'function' ? ourHost() : (S.project?.domain || '');
    const cellRate = (stage, prov) => {
      if(!run?.results?.length) return null;
      const rows = run.results.filter(r => r.prov === prov && classifyStage(r.q) === stage);
      if(!rows.length) return null;
      const hits = rows.filter(r => r.mentioned.includes(our)).length;
      return {pct: Math.round(100 * hits / rows.length), hits, total: rows.length};
    };

    return `${pageHead('Share-of-Model Matrix & Simulator', 'Cross-engine buyer-journey visibility matrix plus live multi-model prompt simulator (ChatGPT, Gemini, Perplexity).')}
    <div class="card col" style="gap:10px">
      <b>Live Multi-Engine Prompt Simulator</b>
      <span class="faint" style="font-size:12px">Run one prompt across your connected AI keys side by side and inspect mention, sentiment, recommendation and citations immediately.</span>
      <div class="row" style="gap:8px;flex-wrap:wrap">
        <input id="vsim_prompt" type="text" value="${esc(vui().vsimPrompt || `What is the best ${S.profile?.industry || 'provider'} in ${S.profile?.locations || 'my city'}?`)}" style="flex:1;min-width:260px">
        ${busyBtn('vosAiSimRun', 'Simulate across AI engines')}
      </div>
      ${sim ? `<div class="grid g3">${sim.results.map(r => `<div class="card flat col" style="gap:6px">
        <div class="row" style="justify-content:space-between"><b>${esc(r.provider.toUpperCase())}</b>${r.status === 'ok' ? (r.mentioned ? pill('Mentioned ×' + r.mention_count, 'ok') : pill('Not mentioned', 'bad')) : pill(r.status, 'warn')}</div>
        ${r.status === 'ok' ? `<div class="row" style="gap:6px">${pill(r.sentiment)}${pill(r.recommendation, r.recommendation === 'recommended' ? 'ok' : '')}<span class="faint mono" style="font-size:11px">${esc(r.model)}</span></div>
          <div style="font-size:12px;max-height:160px;overflow:auto;white-space:pre-wrap">${esc(r.text)}</div>
          ${(r.citations || []).length ? `<div class="faint" style="font-size:11px">Citations: ${r.citations.slice(0, 4).map(u => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(u)}</a>`).join(', ')}</div>` : ''}`
          : `<span class="faint" style="font-size:12px">${esc(r.error)}</span>`}
      </div>`).join('')}
      <div><button class="btn sm" data-a="vosSimPromote">➕ Add prompt to Answer Engine Insights</button></div></div>` : ''}
    </div>
    <div class="card col" style="gap:10px;margin-top:12px">
      <b>Share-of-Model Heatmap Matrix (Buyer Journey × AI Engine)</b>
      <span class="faint" style="font-size:12px">Built from your latest Answer Engine Insights run (${run ? run.stats.answers + ' answers' : 'run Answer Engine Insights to populate'}).</span>
      <div class="tbl"><table><thead><tr><th>Journey Stage</th>${provs.map(p => `<th>${esc(p)}</th>`).join('')}</tr></thead><tbody>
        ${stages.map(stName => `<tr><td><b>${stName}</b></td>${provs.map(p => {
          const c = cellRate(stName, p);
          if(!c) return '<td><span class="vos-heat lo">—</span></td>';
          const cls = c.pct >= 50 ? 'hi' : c.pct > 0 ? 'mid' : 'lo';
          return `<td><span class="vos-heat ${cls}" title="${c.hits}/${c.total} answers">${c.pct}%</span></td>`;
        }).join('')}</tr>`).join('')}
      </tbody></table></div>
    </div>`;
  }

  // ---------------- 4) BEFORE & AFTER RESULTS (replaces ROI forecast) ----------------
  // "Before" = manual value > earliest tracked history > snapshot taken when the baseline was set.
  function progressMetrics(){
    const tot = a => a.reduce((x, y) => x + (+y || 0), 0);
    const avg = a => a.length ? tot(a) / a.length : null;
    const A = typeof aiv === 'function' ? aiv() : {runs: []};
    const runs = (A.runs || []).filter(r => r.stats);
    const firstRun = runs[runs.length - 1], lastRun = runs[0];
    let ourKey = '';
    try{ ourKey = aivBrands()[0].key; }catch(_){}
    const ai = (run, f) => run ? (f(run.stats, run.stats.by?.[ourKey] || {}) ?? null) : null;
    const R = S.rank?.dist ? S.rank : null;
    const n = R?.labels?.length || 0;
    const rd = (b, i) => R ? (+R.dist[b]?.[i] || 0) : null;
    const BK = ['top3', 'p4_10', 'p11_20', 'p21_50', 'p51_100'];
    const rankSum = (bs, i) => R ? tot(bs.map(b => rd(b, i))) : null;
    let r0 = 0;
    while(R && r0 < n - 1 && !rankSum(BK, r0)) r0++; // first month with tracked rankings
    const kws = (S.keywords || []).filter(k => k.hist?.length);
    const gsc = f => (S.pages || []).length ? tot(S.pages.map(p => p.gsc?.[f])) : null;
    const gbp = (k, last) => { const a = S.gbp?.perf?.[k] || []; return a.length >= 14 ? tot(last ? a.slice(-7) : a.slice(0, 7)) : null; };
    const items = S.items || [];
    const startAt = [firstRun?.at, ...items.map(i => i.created)].filter(Boolean).sort()[0] || nowIso();
    const t0 = Date.parse(vst().baseline?.at || startAt);
    const bl = S.backlinks || [];
    const blOld = bl.filter(b => Date.parse(b.first) < t0);
    const nil = () => null;
    // [group, key, label, before(), now(), opts]
    return {startAt, rows: [
      ['AI visibility', 'ai_vis', 'AI visibility: answers mentioning the brand', () => ai(firstRun, s => s.visibility), () => ai(lastRun, s => s.visibility), {u: '%'}],
      ['AI visibility', 'ai_sov', 'AI share of voice vs competitors', () => ai(firstRun, s => s.sov), () => ai(lastRun, s => s.sov), {u: '%'}],
      ['AI visibility', 'ai_cited', 'AI answers citing our website', () => ai(firstRun, s => s.cited), () => ai(lastRun, s => s.cited)],
      ['AI visibility', 'ai_top1', 'Times recommended #1 by AI', () => ai(firstRun, (s, o) => o.top1), () => ai(lastRun, (s, o) => o.top1)],
      ['AI visibility', 'ai_rank', 'Average position in AI answers', () => ai(firstRun, (s, o) => o.avgRank), () => ai(lastRun, (s, o) => o.avgRank), {lower: 1}],
      ['AI visibility', 'ai_gaps', 'Sources AI cites instead of us', () => ai(firstRun, s => s.gaps), () => ai(lastRun, s => s.gaps), {lower: 1}],
      ['AI visibility', 'aio', 'Keywords shown in Google AI Overviews', () => rd('aio', r0), () => rd('aio', n - 1)],
      ['Google rankings', 'top3', 'Keywords in positions 1–3', () => rankSum(['top3'], r0), () => rankSum(['top3'], n - 1)],
      ['Google rankings', 'top10', 'Keywords on page 1 (top 10)', () => rankSum(['top3', 'p4_10'], r0), () => rankSum(['top3', 'p4_10'], n - 1)],
      ['Google rankings', 'top20', 'Keywords in top 20', () => rankSum(['top3', 'p4_10', 'p11_20'], r0), () => rankSum(['top3', 'p4_10', 'p11_20'], n - 1)],
      ['Google rankings', 'ranked', 'Total ranking keywords', () => rankSum(BK, r0), () => rankSum(BK, n - 1)],
      ['Google rankings', 'serp', 'SERP features won (snippets, local pack…)', () => rd('serp', r0), () => rd('serp', n - 1)],
      ['Google rankings', 'kwpos', 'Average position of tracked keywords', () => avg(kws.map(k => k.hist[0])), () => avg(kws.map(k => k.pos)), {lower: 1}],
      ['Organic traffic', 'org', 'Organic clicks per month', () => R?.organic ? +R.organic[r0] || 0 : null, () => R?.organic ? +R.organic[n - 1] || 0 : null],
      ['Organic traffic', 'gsc_clk', 'Search Console clicks', nil, () => gsc('clk')],
      ['Organic traffic', 'gsc_imp', 'Search Console impressions', nil, () => gsc('imp')],
      ['Organic traffic', 'gsc_ctr', 'Click-through rate', nil, () => { const i = gsc('imp'); return i ? 100 * gsc('clk') / i : null; }, {u: '%'}],
      ['Authority & backlinks', 'rd', 'Referring domains', () => new Set(blOld.map(b => b.domain)).size, () => new Set(bl.filter(b => b.status !== 'Lost').map(b => b.domain)).size],
      ['Authority & backlinks', 'bl', 'Live backlinks', () => blOld.length, () => bl.filter(b => b.status === 'Live').length],
      ['Technical SEO', 'health', 'Site health score', nil, () => typeof projectHealth === 'function' && (S.pages || []).length ? projectHealth() : null, {u: '/100'}],
      ['Technical SEO', 'pages', 'Pages tracked & optimised', nil, () => (S.pages || []).length || null],
      ['Local SEO', 'gbp_calls', 'Google Business calls / week', () => gbp('calls'), () => gbp('calls', 1)],
      ['Local SEO', 'gbp_dir', 'Direction requests / week', () => gbp('directions'), () => gbp('directions', 1)],
      ['Local SEO', 'gbp_clk', 'Website clicks from Google Business / week', () => gbp('clicks'), () => gbp('clicks', 1)],
      ['Local SEO', 'reviews', 'Google reviews', nil, () => (S.gmbReviews || []).length || null],
      ['Work delivered', 'done', 'Fixes shipped & verified', () => 0, () => items.filter(i => i.flowState === 'done').length],
    ]};
  }

  function vProgress(){
    const {startAt, rows} = progressMetrics();
    const safe = f => { try{ const v = f(); return v == null || isNaN(v) ? null : +v; }catch(_){ return null; } };
    const V = vst();
    if(!V.baseline){ // first visit: freeze current values for metrics that have no history yet
      V.baseline = {at: startAt, vals: {}};
      rows.forEach(([, k, , before, now]) => { if(safe(before) == null){ const v = safe(now); if(v != null) V.baseline.vals[k] = v; } });
      save();
    }
    const B = V.baseline;
    const fmt = (v, u = '') => v == null ? '—' : (Number.isInteger(v) ? fmtN(v) : v.toFixed(1)) + u;
    let up = 0, down = 0;
    const data = rows.map(([g, k, label, before, now, o = {}]) => {
      const b = B.vals[k] ?? safe(before), nw = safe(now);
      const d = b != null && nw != null ? nw - b : null;
      const good = d ? (o.lower ? d < 0 : d > 0) : null;
      if(good === true) up++; else if(good === false) down++;
      return {g, k, label, b, nw, d, good, o};
    }).filter(r => r.b != null || r.nw != null);
    const hero = data.filter(r => ['ai_vis', 'top10', 'org', 'rd'].includes(r.k));
    let lastG = '';
    const body = data.map(r => {
      const head = r.g !== lastG ? `<tr><td colspan="4" style="background:var(--bg2,transparent);padding-top:12px"><b>${esc(lastG = r.g)}</b></td></tr>` : '';
      const pctTxt = r.d && r.b ? ` (${r.d > 0 ? '+' : ''}${Math.round(100 * r.d / Math.abs(r.b))}%)` : '';
      const chg = r.d == null ? '<span class="faint">—</span>' : r.d === 0 ? '<span class="faint">No change</span>'
        : `<span style="color:var(--${r.good ? 'ok' : 'bad'});font-weight:600">${r.d > 0 ? '▲ +' : '▼ −'}${fmt(Math.abs(r.d), r.o.u)}${pctTxt}</span>`;
      return head + `<tr><td>${esc(r.label)}</td>
        <td class="num"><input type="number" step="any" value="${r.b == null ? '' : Math.round(r.b * 10) / 10}" data-ch="vosBase" data-k="${r.k}" title="Edit to use the client's pre-engagement number" style="width:96px;text-align:right"></td>
        <td class="num"><b>${fmt(r.nw, r.o.u)}</b></td><td class="num">${chg}</td></tr>`;
    }).join('');

    return `${pageHead('Before & After Results', 'What has changed on the site since we started: AI visibility, rankings, traffic, authority, technical and local SEO.', `<button class="btn sm" data-a="vosBaseReset">Reset baseline to today</button>`)}
    <div class="note">Baseline: <b>${esc(new Date(B.at).toLocaleDateString())}</b>. "Before" uses the earliest tracked data (first AI visibility run, first ranking month, links that existed then) or a snapshot taken on that date. Edit any "Before" value to enter the client's own starting number.</div>
    <div class="grid g4">${hero.map(r => `<div class="card kpi"><span class="l">${esc(r.label)}</span><span class="v">${fmt(r.b, r.o.u)} → <span style="color:var(--${r.good === false ? 'bad' : 'ok'})">${fmt(r.nw, r.o.u)}</span></span></div>`).join('')}</div>
    <div class="card kpi" style="margin-top:12px"><span class="l">Summary</span><span class="v" style="font-size:18px"><span style="color:var(--ok)">${up} metrics improved</span> · <span style="color:var(--bad)">${down} declined</span> · ${data.length - up - down} unchanged or not yet measured</span></div>
    <div class="card col" style="gap:8px;margin-top:12px">
      <div class="tbl"><table><thead><tr><th>Metric</th><th class="num">Before</th><th class="num">Now</th><th class="num">Change</th></tr></thead><tbody>
        ${body || '<tr><td colspan="4" class="faint">No data yet. Run Answer Engine Insights, import rankings, or crawl pages to start measuring.</td></tr>'}
      </tbody></table></div>
    </div>`;
  }

  // ---------------- ACTIONS & CHANGE HANDLERS ----------------
  Object.assign(ACT, {
    vosTheme: () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      try{ localStorage.setItem('vos_theme', next); }catch(_){}
      toast(next === 'dark' ? 'Dark Cobalt theme enabled' : 'Light Cobalt theme enabled');
    },
    vosDensity: () => {
      const next = document.documentElement.dataset.density === 'compact' ? 'comfort' : 'compact';
      document.documentElement.dataset.density = next;
      try{ localStorage.setItem('vos_density', next); }catch(_){}
      toast(next === 'compact' ? 'Compact density enabled' : 'Comfortable spacing enabled');
    },
    vosNavSec: ds => {
      collapsedSecs[ds.x] = !collapsedSecs[ds.x];
      try{ localStorage.setItem('vos_nav_col', JSON.stringify(collapsedSecs)); }catch(_){}
    },
    vosCmdK: () => { CMDK.open = true; CMDK.shortcuts = false; CMDK.q = ''; CMDK.idx = 0; renderCmdK(); return 'norender'; },
    vosCmdClose: () => { CMDK.open = false; CMDK.shortcuts = false; renderCmdK(); return 'norender'; },
    vosCmdPick: ds => {
      const it = cmdkItems()[+ds.x];
      CMDK.open = false; CMDK.q = '';
      if(it) it.run();
    },
    vosCwvCheck: () => {
      const u = val('vcwv_url').trim() || (S.project?.domain ? `https://${S.project.domain}/` : '');
      vui().cwvUrl = u;
      return runBusy('vosCwvCheck', async () => { vst().cwv = await vosApi('cwv-budget?url=' + encodeURIComponent(u)); });
    },
    vosCwvTask: () => {
      const d = vst().cwv; if(!d) return;
      createItem({mod: 'technical', kind: 'tech', prefix: 'CWV', title: `Optimize CWV resource budget on ${d.url}`, url: d.url, prio: 'P2', evidence: `${d.counts.render_blocking_scripts} blocking scripts, ${d.counts.images_missing_dims} images without dimensions, ${d.dom_nodes} DOM nodes.`, dedupe: 'cwv:' + d.url});
      toast('CWV optimization task created');
    },
    vosSchemaFetch: () => {
      const u = val('vsch_url').trim();
      vui().vschUrl = u;
      return runBusy('vosSchemaFetch', async () => { vst().schemaInspect = await vosApi('schema-inspect', {url: u, jsonld: ''}); vui().vschJson = vst().schemaInspect.raw_jsonld; });
    },
    vosSchemaValidate: () => {
      const j = val('vsch_json').trim();
      vui().vschJson = j;
      return runBusy('vosSchemaValidate', async () => { vst().schemaInspect = await vosApi('schema-inspect', {url: '', jsonld: j}); });
    },
    vosAiSimRun: () => {
      const prompt = val('vsim_prompt').trim();
      vui().vsimPrompt = prompt;
      const aliases = [S.project?.name || '', S.project?.domain || ''].filter(Boolean);
      return runBusy('vosAiSimRun', async () => { vst().aiSim = await vosApi('ai-simulate', {prompt, aliases}); });
    },
    vosBaseReset: () => {
      const {rows} = progressMetrics();
      const vals = {};
      rows.forEach(([, k, , , now]) => { try{ const v = now(); if(v != null && !isNaN(v)) vals[k] = +v; }catch(_){} });
      vst().baseline = {at: nowIso(), vals};
      toast('Baseline reset: today\'s numbers are now the "Before" values');
    },
    vosSimPromote: () => {
      const p = vst().aiSim?.prompt;
      if(p && typeof aivAdd === 'function'){ aivAdd(p, {src: 'Prompt Simulator'}); toast('Promoted to Answer Engine Insights prompts'); }
    },
  });

  Object.assign(CH, {
    vosNavQ: e => { vui().vosNavQ = e.target.value; },
    vosBase: (e, d) => { const b = vst().baseline; const v = e.target.value.trim(); if(v === '') delete b.vals[d.k]; else b.vals[d.k] = +v; },
  });

  // ---------------- REGISTER NEW VIEWS & NAV ----------------
  Object.assign(VIEWS, {
    vcwv: vCwv,
    vschema: vRichSchema,
    vmatrix: vModelMatrix,
    vroi: vProgress,
  });
  Object.assign(HOW, {
    vcwv: ['Inspect HTML weight, render-blocking scripts, DOM count and image dimensions, and simulate Core Web Vitals savings.', ['Analyze any live URL', 'Adjust optimization sliders', 'Create technical tasks']],
    vschema: ['Validate JSON-LD and preview how Google Rich Results render.', ['Fetch live page JSON-LD or paste custom code', 'Inspect missing required/recommended properties', 'Preview FAQ, Breadcrumb, Product and Article cards']],
    vmatrix: ['Compare brand visibility across AI models and buyer-journey stages, and test live prompts.', ['Simulate prompts across ChatGPT, Gemini & Perplexity', 'Review buyer-journey × AI engine heatmap', 'Promote prompts into tracking']],
    vroi: ['Before vs now for every SEO and AI-visibility metric we track for this client.', ['Review what improved since the baseline', 'Edit "Before" with the client\'s own starting numbers', 'Reset the baseline when a new engagement starts']],
  });

  const addNav = (secTitle, entry) => {
    let g = NAV.find(x => x[0] === secTitle);
    if(!g){ g = [secTitle, []]; NAV.push(g); }
    if(!g[1].some(e => e[0] === entry[0])) g[1].push(entry);
  };
  addNav('Technical SEO', ['vcwv', 'CWV & Speed Budget', 'chart']);
  addNav('Technical SEO', ['vschema', 'Rich Result Previewer', 'tool']);
  addNav('AI visibility', ['vmatrix', 'Share-of-Model Matrix', 'spark']);
  addNav('Analytics & reports', ['vroi', 'Before & After Results', 'chart']);

  // Keep nav search input focus across renders when typing
  document.addEventListener('input', e => {
    if(e.target?.id === 'vos_nav_q'){
      vui().vosNavQ = e.target.value;
      render();
      const el = document.getElementById('vos_nav_q');
      if(el){ el.focus(); el.setSelectionRange(el.value.length, el.value.length); }
    }
  });

  render();
})();
