// ===================== Papermark · Client view + Team view (portal.js) =====================
// Two experiences on one app:
//   Client view – a calm, visual portal with a results-only page for every team feature, approvals, reports, plus
//                 connecting their own tools and filling in their business profile. No formulas, prompts, agents or internals.
//   Team view   – every tool, regrouped into ten clear sections that fold away.
// Switch in the top bar. Open the app with ?client to show ONLY the client view (for presenting / sharing a screen).
// ?client is a presentation lock only. A client *login* (accounts.py) is locked here too, and the server sends it only its own projects.
(function(){
  let LOCKED = new URLSearchParams(location.search).has('client'), LOGIN = null; // LOGIN: /api/me when signed in
  const mode = () => LOCKED ? 'client' : (localStorage.getItem('gq_mode') || 'team');
  const isClient = () => mode() === 'client';
  const fmt = n => n == null || isNaN(n) ? '—' : Math.round(n).toLocaleString('en-IN');
  const pct = (a, b) => b ? Math.round(100 * a / b) : 0;
  const delta = (cur, prev) => prev ? Math.round(100 * (cur - prev) / prev) : (cur ? 100 : 0);

  // ================================================================ CLIENT VIEW
  // The client sees the team's own pages in the team's own design. Only what shows how the work is done is left out:
  // controls that run or change the work, AI models, agents, prompts, skills, settings and internal tools.
  //   1. the sidebar and each page's tabs list client pages only (CL_VIEWS, CL_TABS, CL_SUB);
  //   2. clientScrub() removes, after every render, any control not allowed here and every block in CL_HIDE;
  //   3. a capture-phase guard ignores any click or change that is not allowed, so a missed control still does nothing.
  // Clients can read everything listed, approve or ask for changes, edit Project setup and Brand Memory, and connect their tools.
  const CL_VIEWS = new Set(['plan90', 'home', 'aivis', 'technical', 'hblog', 'keywords', 'issues', 'tasks', 'onboard', 'memory', 'cl_connect', 'perf', 'onpage', 'backlinks', 'social', 'master',
    'aiv_overview', 'ae_questions', 'ae_answers']); // aiv_overview, ae_*: AI Visibility sections (merge.js AIV_SUB)
  const CL_TABS = { // merged pages (merge.js): the tabs a client sees, first = default
    hblog: ['hblog', 'content'], keywords: ['keywords', 'rktrack', 'kwi'], technical: ['technical', 'gqaudit', 'rkindex', 'vcwv', 'images'],
    tasks: ['tasks', 'approvals'], perf: ['perf', 'traffic', 'competitors'], onpage: ['onpage', 'pages', 'schema'],
    backlinks: ['backlinks', 'rklinks', 'linkintel'], social: ['social'], master: ['master', 'reports', 'vroi'],
  };
  const CL_SUB = {mfNav: ['audit', 'review', 'keywords', 'tools'], aivTab: ['overview', 'prompts', 'answers', 'sources', 'readiness', 'history']};
  const CL_ACT = new Set(['go', 'menu', 'mergeTab', 'mfNav', 'aivTab', 'ui', 'projPick', 'gqMode', 'gqNavCompact', 'gqNavSec',
    'apDay', 'apMode', 'apMon', 'gqAudJump', 'isFilter', 'isFilterComp', 'isFilterView',
    'mrPdf', 'mrDocx', 'mrXlsx', 'rbPrint', 'rbPage', 'rbCsv', 'exportXlsx', 'kwiXlsx', 'tlDocx', 'insCopy', 'insDocx', 'obDocx',
    'obNext', 'obPrev', 'obIcpAdd', 'obListRemove', 'obMapAdd', 'obMapDel', 'memAdd', 'memDel',
    'clGoogle', 'clGoogleOff', 'clTool', 'clKeySave', 'clKeyOff', 'clApprove', 'clPrint', 'blOpen', 'blReload']);
  const CL_UI_NO = new Set(['newproj', 'builder', 'obReplace', 'voiceOverwrite', 'settings', 'plan']); // ui toggles that open team tools
  const CL_CH = new Set(['proj2', 'obF', 'obIcp', 'obGoals', 'obMap', 'scT', 'mem', 'ui', 'rbRange', 'apMode']);
  const CL_CH_NO = new Set(['llm', 'backend', 'on']); // fields: AI model, backend URL, "use in AI"
  const clAllowed = d => {
    const a = d.a; if(!CL_ACT.has(a)) return false;
    if(a === 'go') return CL_VIEWS.has(d.x) || Object.values(CL_TABS).some(t => t.includes(d.x)); // merged tabs: merge.js opens the host page on that tab
    if(a === 'mergeTab') return (CL_TABS[d.x] || []).includes(d.id);
    if(CL_SUB[a]) return CL_SUB[a].includes(d.x);
    if(a === 'ui') return !CL_UI_NO.has(d.k) && !CL_UI_NO.has(d.x);
    return true;
  };
  const clChAllowed = d => CL_CH.has(d.ch || d.in) && !CL_CH_NO.has(d.k) && !CL_CH_NO.has(d.f) && !CL_UI_NO.has(d.k);
  const CV_IDS = new Set(['cl_connect']); // pages only the client view has

  // ---------------------------------------------------------------- shared charts (team Overview uses these too)
  function ring(p, label, color = 'var(--c-accent)', unit = '%'){
    const R = 44, C = 2 * Math.PI * R, len = C * Math.max(0, Math.min(100, p)) / 100;
    return `<svg class="cl-ring" viewBox="0 0 110 110" role="img" aria-label="${esc(label)} ${p}${unit}"><circle r="${R}" cx="55" cy="55" fill="none" stroke="var(--c-track)" stroke-width="10"/><circle r="${R}" cx="55" cy="55" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round" stroke-dasharray="${len} ${C}" transform="rotate(-90 55 55)"/><text x="55" y="60" text-anchor="middle">${p}${unit}</text></svg>`;
  }
  const bars = (rows, max) => `<div class="cl-bars">${rows.map(r => `<div class="cl-bar"><span class="l">${esc(r.l)}</span><span class="t"><i style="width:${max ? Math.max(2, 100 * r.v / max) : 0}%;${r.c ? 'background:' + r.c : ''}"></i></span><b>${r.txt ?? fmt(r.v)}</b></div>`).join('')}</div>`;
  const empty = (ic, msg) => `<div class="cl-empty">${ico(ic)}<p>${msg}</p></div>`;

  const needsClient = i => i.flowState !== 'done' && stageOf(i).kind === 'approve' && (i.req || []).find(r => !(i.approvals || []).some(a => a.role === r)) === 'client';
  function phase(it){
    if(it.flowState === 'done') return 'Live & verified';
    const k = stageOf(it).kind;
    if(k === 'approve') return 'Awaiting approval';
    if(k === 'deploy' || k === 'verify') return 'Going live';
    if(k === 'detect') return 'Planned';
    return 'In progress';
  }
  const PHASES = [['Planned', '#CFE8DA'], ['In progress', '#93CDAE'], ['Awaiting approval', '#56AE82'], ['Going live', '#2B8A5E'], ['Live & verified', '#145C3E']]; // one green scale: later stage = darker
  const area_ = it => (typeof MOD !== 'undefined' && MOD[it.mod]?.n) || 'General';
  const manager = () => (S.team || []).find(m => m.type === 'human' && m.perm === 'owner') || (S.team || []).find(m => m.type === 'human');

  // AI visibility results from the team's tracker (S.aiv): the latest answer per question, scored by the team's own
  // aivScore. Only outcomes leave here: the score, who is named, what is cited. Never the answers' text (it shows how
  // questions are asked), the score's parts, prompts or settings.
  function aivRes(){
    const A = S.aiv; if(!A?.prompts?.length || typeof aivEvidence !== 'function') return null;
    const qs = A.prompts.filter(p => p.active !== false).map(p => ({q: p.q, rows: aivEvidence(p)?.results || []})).filter(x => x.rows.length);
    if(!qs.length) return null;
    const our = ourHost(), rows = qs.flatMap(x => x.rows), score = aivScore(rows).score;
    const by = f => rows.filter(f).length, rivals = {}, cites = {};
    rows.forEach(r => {
      if(!r.mentioned.includes(our)) r.mentioned.forEach(b => { rivals[b] = (rivals[b] || 0) + 1; });
      new Set((r.citations || []).filter(u => hostOf(u).endsWith(our)).map(u => { try{ return new URL(u.replace(/`/g, '')).pathname; }catch(_){ return '/'; } })).forEach(p => { cites[p] = (cites[p] || 0) + 1; });
    });
    const engines = [...new Set(rows.map(r => r.prov))].map(e => { const R = rows.filter(r => r.prov === e); return {e, n: R.length, named: R.filter(r => r.mentioned.includes(our)).length}; });
    const hist = (A.runs || []).slice().reverse().map(r => ({m: new Date(r.at).toLocaleDateString('en-IN', {day: 'numeric', month: 'short'}), v: aivScore(r.results)?.score})).filter(h => h.v != null);
    const top = o => Object.entries(o).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([l, v]) => ({l, v}));
    return {qs, rows, our, score, band: aivBand(score), engines, hist, named: by(r => r.mentioned.includes(our)), cited: by(r => (r.citedBrands || []).includes(our)), rivals: top(rivals), pages: top(cites)};
  }
  const ENG = {chatgpt: 'ChatGPT', aio: 'Google AI Overviews', aimode: 'Google AI Mode', gemini: 'Gemini', perplexity: 'Perplexity', claude: 'Claude', copilot: 'Copilot'};
  const engName = e => ENG[e] || e.replace(/^./, c => c.toUpperCase());

  // ---------------------------------------------------------------- team Overview panels (clo-*)
  const clPanel = (title, body, extra = '', cls = '') => `<section class="clo-panel ${cls}"><header><h2>${ovChip(title)}${title}</h2>${extra}</header><div class="clo-body">${body}</div></section>`;
  const clMore = (view, label) => `<button class="clo-link" data-a="go" data-x="${view}">${label}<span aria-hidden="true">→</span></button>`;
  function kwSegs(R){
    const L = R.list, c = (a, b) => L.filter(k => k.pos >= a && k.pos <= b).length;
    return [{l: 'Top 3', v: c(1, 3), c: '#145C3E'}, {l: '4–10', v: c(4, 10), c: '#2B8A5E'}, {l: '11–20', v: c(11, 20), c: '#93CDAE'}, {l: '21–100', v: c(21, 100), c: '#DCE4EE'}];
  }
  function pipeline(items){
    const by = {}; items.forEach(i => { const p = phase(i); by[p] = (by[p] || 0) + 1; }); const tot = items.length;
    if(!tot) return empty('task', 'Work appears here once it is planned.');
    let at = 0; const arcs = PHASES.map(([p, c]) => { const v = 100 * (by[p] || 0) / tot, a = v ? `<circle r="46" cx="60" cy="60" pathLength="100" stroke="${c}" stroke-dasharray="${Math.max(0, v - .6)} ${100 - Math.max(0, v - .6)}" stroke-dashoffset="${-at}"/>` : ''; at += v; return a; }).join('');
    return `<div class="clo-split ovh-dn"><svg viewBox="0 0 120 120" role="img" aria-label="Work by stage: ${PHASES.map(([p]) => `${p} ${by[p] || 0}`).join(', ')}"><circle r="46" cx="60" cy="60" stroke="var(--soft)"/><g transform="rotate(-90 60 60)">${arcs}</g><text x="60" y="60" class="v">${fmt(tot)}</text><text x="60" y="76" class="l">items</text></svg>
      <ul>${PHASES.map(([p, c]) => `<li><i style="background:${c}" aria-hidden="true"></i><span>${p}</span><b>${fmt(by[p] || 0)}</b><em>${pct(by[p] || 0, tot)}%</em></li>`).join('')}</ul>
      <p class="clo-note">${fmt(tot)} items · ${pct(by['Live & verified'] || 0, tot)}% live and verified</p></div>`;
  }
  function byArea(items){
    const a = {}; items.forEach(i => { const k = area_(i); a[k] = a[k] || {t: 0, d: 0, w: 0}; a[k].t++; if(i.flowState === 'done') a[k].d++; else if(stageOf(i).kind === 'approve') a[k].w++; });
    const rows = Object.entries(a).sort((x, y) => y[1].t - x[1].t).slice(0, 7); if(!rows.length) return empty('task', 'Work will appear here once planned.');
    const max = rows[0][1].t;
    return `<div class="clo-areas">${rows.map(([k, v]) => `<div class="clo-area-r" title="${esc(k)}: ${v.d} done, ${v.w} awaiting approval, of ${v.t}"><span class="l">${esc(k)}</span><span class="t" aria-hidden="true"><i class="d" style="width:${100 * v.d / max}%"></i><i class="w" style="width:${100 * v.w / max}%"></i><i class="o" style="width:${100 * (v.t - v.d - v.w) / max}%"></i></span><b>${v.d}<small>/${v.t}</small></b></div>`).join('')}</div>
      <div class="clo-legend"><span><i style="background:#145C3E"></i>Done</span><span><i style="background:#56AE82"></i>Awaiting approval</span><span><i style="background:#CFE8DA"></i>In progress</span></div>`;
  }
  function aiSummary(){
    const V = aivRes();
    if(V) return `<div class="clo-ai"><div class="clo-ai-top">${ring(V.score, 'AI visibility score', '#2B8A5E', '')}<dl><div><dt>Standing</dt><dd>${esc(V.band[1])}</dd></div><div><dt>Named in</dt><dd>${fmt(V.named)}<small> of ${fmt(V.rows.length)} answers</small></dd></div><div><dt>Questions tracked</dt><dd>${fmt(V.qs.length)}</dd></div></dl></div>
      ${bars(V.engines.map(x => ({l: engName(x.e), v: pct(x.named, x.n), txt: pct(x.named, x.n) + '%', c: '#2B8A5E'})), 100)}<p class="clo-note">Share of answers that name you, per AI assistant</p>
      ${V.pages.length ? `<h3 class="ovh-sub">Your pages AI cites most</h3>${bars(V.pages.slice(0, 4).map(x => ({l: x.l, v: x.v, c: '#93CDAE'})), V.pages[0].v)}` : ''}
      ${V.rivals.length ? `<h3 class="ovh-sub">Also named in answers</h3><p class="ovh-chips">${V.rivals.slice(0, 6).map(x => `<span>${esc(x.l)}<b>${fmt(x.v)}</b></span>`).join('')}</p>` : ''}</div>`;
    const A = S.ais; if(!A || !A.prompts?.length || typeof aisStats !== 'function') return empty('spark', 'AI answer tracking has not started yet.');
    const s = aisStats(), maxE = Math.max(1, ...A.engines.map(e => s.by[e].mentions + s.by[e].cited));
    return `<div class="clo-ai"><div class="clo-ai-top">${ring(s.vis, 'AI visibility', '#2B8A5E')}<dl><div><dt>Mentions</dt><dd>${fmt(s.mentions)}</dd></div><div><dt>Citations</dt><dd>${fmt(s.cited)}</dd></div><div><dt>Questions tracked</dt><dd>${fmt(A.prompts.length)}</dd></div></dl></div>
      ${bars(A.engines.map(e => ({l: ENG[e] || e, v: s.by[e].mentions + s.by[e].cited, txt: `${s.by[e].mentions} / ${s.by[e].cited}`, c: '#2B8A5E'})), maxE)}<p class="clo-note">Per assistant: mentions / citations</p></div>`;
  }

  // ---------------------------------------------------------------- backend calls from the client portal
  // The server lets a client login reach only these, for its own project (accounts.allowed).
  function clBase(){ return ((typeof gqBackend === 'function' && gqBackend()) || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, ''); }
  async function clApi(path, body){
    const r = await fetch(clBase() + path, {method: body === undefined ? 'GET' : 'POST', headers: {'Content-Type': 'application/json', 'X-Company': String(ROOT?.cur?.a || ''), 'X-Project': String(ROOT?.cur?.p || '')}, body: body === undefined ? undefined : JSON.stringify(body)});
    const j = await r.json().catch(() => ({})); if(!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'HTTP ' + r.status); return j;
  }
  const CL = {}; // per project, this page load: {posts, keys, google}
  function clLoad(k, fn){ const pid = ROOT?.cur?.p, c = CL[pid] = CL[pid] || {}; if(!(k in c) && clBase()){ c[k] = null; fn().then(v => { c[k] = v; }, () => { c[k] = false; }).then(() => CV_IDS.has(S.view) && render()); } return c[k]; }
  const clReload = k => { delete (CL[ROOT?.cur?.p] || {})[k]; };

  // ---------------------------------------------------------------- connections: the client connects their own tools
  // Keys go to this project only (server: /api/keys as a client). Saved keys are never shown back.
  const CL_TOOLS = [
    ['semrush', 'Semrush', 'Keyword positions and competitor data.', [['SEMRUSH_KEY', 'API key']], 'Semrush'],
    ['ahrefs', 'Ahrefs', 'Backlinks and keyword data.', [['AHREFS_KEY', 'API key']], 'Ahrefs'],
    ['moz', 'Moz', 'Domain authority and links.', [['MOZ_ACCESS_ID', 'Access ID', 'text'], ['MOZ_SECRET', 'Secret key']], 'Moz'],
    ['bing', 'Bing Webmaster Tools', 'Clicks and indexing on Bing.', [['BING_API_KEY', 'API key']], ''],
    ['wordpress', 'WordPress', 'So changes you approve can go live on your site.', [['WP_URL', 'Site address', 'url'], ['WP_USER', 'Username', 'text'], ['WP_APP_PASSWORD', 'Application password']], 'WordPress'],
  ];
  function vConnect(){
    const head = pageHead('Connections', 'Connect your own accounts so your reports show your real numbers. Keys are saved for this project only and are never shown again.');
    if(!clBase()) return head + '<div class="note">Connections open once your portal is online.</div>';
    const keys = clLoad('keys', () => clApi('/api/keys/status')), g = clLoad('google', () => clApi('/api/google/status')), have = keys?.project || {};
    const status = (on, wait) => wait ? pill('Checking…', '') : on ? pill('Connected', 'ok') : pill('Not connected', '');
    const card = (name, what, st, body, acts) => `<div class="card col" style="gap:10px"><div class="row" style="justify-content:space-between;flex-wrap:nowrap;gap:12px"><div><h3 style="margin:0">${esc(name)}</h3><p class="muted" style="margin:4px 0 0;font-size:13px">${esc(what)}</p></div>${st}</div>${body}<div class="row" style="gap:8px">${acts}</div></div>`;
    const gOn = !!(g?.connected && (g.gsc || g.ga4));
    const google = card('Google Search Console & Analytics', 'Visitors, clicks and Google positions, from your own Google account. Read-only.', status(gOn, g === null),
      g?.connected ? `<span class="faint" style="font-size:13px">Signed in as <b>${esc(g.email || 'your Google account')}</b>${g.gsc ? ' · Search Console ✓' : ` · no Search Console property found for ${esc(S.project.domain || 'your site')}`}${g.ga4 ? ' · Analytics ✓' : ''}</span>` : '',
      g?.setup === false ? '<span class="faint">Google sign-in isn’t switched on yet. Ask your account manager.</span>'
        : `<button class="btn ${g?.connected ? '' : 'pri'}" data-a="clGoogle" ${g === null ? 'disabled' : ''}>${g?.connected ? 'Reconnect' : 'Connect with Google'}</button>${g?.connected ? '<button class="btn ghost" data-a="clGoogleOff">Disconnect</button>' : ''}`);
    const tool = ([id, name, what, fields]) => { const on = fields.every(([k]) => have[k]), open = S.ui.clTool === id;
      return card(name, what, status(on, keys === null),
        open ? `<div class="fields">${fields.map(([k, l, t]) => `<label class="f">${esc(l)}<input type="${t || 'password'}" id="clk_${k}" autocomplete="off" spellcheck="false" ${on ? 'placeholder="Saved · type a new value to replace it"' : ''}></label>`).join('')}</div>`
          : on ? `<span class="faint" style="font-size:13px">Saved key ends in ${esc(String(have[fields[fields.length - 1][0]]).replace(/^…/, ''))}</span>` : '',
        open ? `<button class="btn pri" data-a="clKeySave" data-x="${id}">Save & check</button><button class="btn ghost" data-a="clTool" data-x="">Cancel</button>`
          : `<button class="btn" data-a="clTool" data-x="${id}" ${keys === null ? 'disabled' : ''}>${on ? 'Replace key' : 'Connect'}</button>${on ? `<button class="btn ghost" data-a="clKeyOff" data-x="${id}">Disconnect</button>` : ''}`); };
    return `${head}${keys === false ? '<div class="note">We couldn’t load your connections. Reload the page to try again.</div>' : ''}
      <div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px;align-items:stretch">${google}${CL_TOOLS.map(tool).join('')}</div>`;
  }
  VIEWS.cl_connect = vConnect;

  // Tasks & Approvals → Approvals: the team page signs as team roles and writes blogs; a client signs the items waiting for them.
  const _vApprovals = VIEWS.approvals;
  VIEWS.approvals = function(){
    if(!isClient()) return _vApprovals.apply(this, arguments);
    const list = (S.items || []).filter(needsClient), txt = v => v == null ? '' : typeof v === 'string' ? v : (v.text || v.value || JSON.stringify(v));
    const log = (S.clientLog || []).slice(0, 8);
    const row = i => `<div class="card col" style="gap:10px"><div class="row" style="justify-content:space-between;flex-wrap:nowrap;gap:12px"><div><b>${esc(i.title)}</b>${i.url ? `<div class="faint mono" style="font-size:12px">${esc(i.url)}</div>` : ''}</div>${pill('Waiting for you', 'warn')}</div>
      ${i.before || i.after ? `<div class="grid" style="grid-template-columns:1fr 1fr;gap:10px"><div class="card flat col"><span class="faint" style="font-size:12px">Now</span><div style="white-space:pre-wrap;font-size:13px">${esc(txt(i.before).slice(0, 900)) || '—'}</div></div><div class="card flat col"><span class="faint" style="font-size:12px">Proposed</span><div style="white-space:pre-wrap;font-size:13px">${esc(txt(i.after).slice(0, 900)) || '—'}</div></div></div>` : ''}
      <label class="f">Note for our team (needed if you ask for changes)<textarea id="cln_${i.id}" rows="2"></textarea></label>
      <div class="row" style="gap:8px"><button class="btn pri" data-a="clApprove" data-id="${i.id}">Approve</button><button class="btn" data-a="clApprove" data-id="${i.id}" data-k="no">Ask for changes</button></div></div>`;
    return `${pageHead('Approvals', list.length ? `${list.length} ${list.length === 1 ? 'change needs' : 'changes need'} your OK before we publish.` : 'Changes that need your OK before we publish them.')}
      ${list.length ? `<div class="col" style="gap:12px">${list.map(row).join('')}</div>` : '<div class="note">Nothing is waiting for your approval right now.</div>'}
      ${log.length ? `<div class="card col"><h3>Your recent decisions</h3><div class="tbl"><table><thead><tr><th>Item</th><th>Decision</th><th>Note</th><th>Date</th></tr></thead><tbody>${log.map(l => `<tr><td>${esc(l.title)}</td><td>${l.k === 'no' ? pill('Changes asked', 'warn') : pill('Approved', 'ok')}</td><td>${esc(l.note || '')}</td><td>${esc(String(l.at).slice(0, 10))}</td></tr>`).join('')}</tbody></table></div></div>` : ''}`;
  };

  // Core features, in priority order, always visible. Their sub-pages are tabs inside them (merge.js).
  // Ids that are a tab of another page (competitors, siterepo, datahub, activity) or an AI Visibility section
  // (aiv_overview, ae_*: merge.js AIV_SUB) open that page on that tab.
  // Ordered as the SEO workflow runs, first step to last: set up → research → audit → plan → create → links → execute → track → report.
  const PRIMARY = [
    ['', [['home', 'Dashboard', 'chart', 'teal']]],
    ['Step 1 · Set up project', [
      ['hub', 'Projects', 'folder', 'amber'],
      ['onboard', 'Project setup', 'page'],
      ['memory', 'Site memory', 'bulb'],
      ['siterepo', 'Connect website', 'plug'],
    ]],
    ['Step 2 · Research', [
      ['keywords', 'Keywords & Rankings', 'key'],
      ['competitors', 'Competitive Analysis', 'team'],
    ]],
    ['Step 3 · Audit', [
      ['technical', 'Audit', 'tool'],
      ['issues', 'Issues', 'check'],
    ]],
    ['Step 4 · Plan', [
      ['plan90', '90-Day Plan', 'cal', 'teal'],
    ]],
    ['Step 5 · Create & optimise', [
      ['onpage', 'On-page fixes', 'page'],
      ['hblog', 'Blog', 'pen', 'amber'],
    ]],
    ['Step 6 · Build authority', [
      ['backlinks', 'Backlinks', 'link'],
    ]],
    ['Step 7 · Execute & publish', [
      ['tasks', 'Tasks & Approvals', 'task'],
      ['publish', 'Review & publish', 'send', 'amber'],
    ]],
    ['Step 8 · Track results', [
      ['perf', 'SEO Analytics', 'chart'],
      ['aiv_overview', 'AI Visibility', 'spark', 'violet'],
      ['adrec', 'Drop recovery', 'pulse', 'amber'],
      ['ae_questions', 'AI questions', 'message', 'violet'],
      ['ae_answers', 'AI answers & citations', 'bot'],
      ['ae_strategy', 'AI search strategy', 'compass'],
    ]],
    ['Step 9 · Report', [
      ['master', 'Reports', 'page'],
    ]],
    ['Agency', [
      ['agency', 'Clients & agency', 'team'],
      ['sveleads', 'Prospecting', 'target', 'amber'],
    ]],
    ['Settings', [
      ['setup', 'Settings', 'gear'],
      ['datahub', 'Your data', 'layers'],
      ['activity', 'Logs', 'clock'],
    ]],
  ];
  // Everything else, clubbed by job. Anything not listed falls into "More tools".
  const GROUPS = [
    ['Search & on-page', 'chart', ['perf', 'onpage', 'backlinks']],
    ['Marketing', 'social', ['social', 'creative']],
    ['AI assistant & tools', 'task', ['aichat', 'svetools']],
    ['Specialist SEO', 'tool', ['adrec', 'adlocal', 'adpseo', 'adshop', 'adcro', 'adexp', 'adloop']],
    ['Reports & clients', 'team', ['master', 'agency']],
    // (Step order for the main menu is in PRIMARY above.)
    ['Team & settings', 'plug', ['team', 'gqauto', 'setup', 'rkfeedback']],
  ];
  // Overview: a strip of KPI tiles (health + the four main tools); the trend charts follow in teamInsights.
  let blogStat = null, blogAsked = false;
  function featureRow(){
    const be = typeof gqBackend === 'function' ? gqBackend() : (S.setup?.backend || '');
    if(be && !blogAsked){
      blogAsked = true;
      fetch(be.replace(/\/+$/, '') + '/api/blogs').then(r => r.ok ? r.json() : null).then(j => {
        if(!j) return; const b = j.blogs || [];
        blogStat = {blogs: b.length, live: b.reduce((a, x) => a + (x.posts_live || 0), 0), total: b.reduce((a, x) => a + (x.posts_total || 0), 0)};
        if(S.view === 'home') render();
      }).catch(() => {});
    }
    const stack = (segs, label) => { const t = segs.reduce((a, x) => a + x.v, 0); return `<div class="ovh-stack" role="img" aria-label="${esc(label)}: ${segs.map(x => `${x.l} ${x.v}`).join(', ')}">${t ? segs.map(x => x.v ? `<i style="flex:${x.v};background:${x.c}"></i>` : '').join('') : ''}</div>`; };
    // AI Visibility: the team tracker's score when it has run, else the built-in answer check
    const V = aivRes(), A = S.ais, s = !V && A?.prompts?.length && typeof aisStats === 'function' ? aisStats() : null;
    // Site Audit: every audited page by its checklist score (status colours: they mean good / needs work / poor)
    const P = S.pages || [], sc = typeof pageScore === 'function' ? P.map(pageScore) : [];
    const tRows = [['Healthy (80+)', sc.filter(x => x >= 80).length, '#2B8A5E'], ['Needs work', sc.filter(x => x >= 50 && x < 80).length, '#D69E2E'], ['Poor (under 50)', sc.filter(x => x < 50).length, '#D92D45']];
    // Blog: live posts from the blog backend; until it answers, the content pieces moving through the team's flow
    const C = (S.items || []).filter(i => i.mod === 'content'), cBy = {}; C.forEach(i => { const ph = phase(i); cBy[ph] = (cBy[ph] || 0) + 1; });
    const bs = blogStat?.total ? [{l: 'Live', v: blogStat.live, c: '#145C3E'}, {l: 'Not live yet', v: blogStat.total - blogStat.live, c: '#CFE8DA'}] : null;
    const cs = PHASES.map(([l, c]) => ({l, v: cBy[l] || 0, c})).filter(x => x.v);
    // Keywords: where they rank (rank tracker, else the tracked keywords' own positions); before any rank check, the topics they cover
    const R = S.rank, K = S.keywords || [], kwN = R?.list?.length || K.length || (S.kwMap || []).length;
    const ranked = R?.list?.length ? R : K.some(k => k.pos) ? {list: K.filter(k => k.pos)} : null, segs = ranked ? kwSegs(ranked) : null;
    const topics = {}; K.forEach(k => { const t = k.parent || k.kw; topics[t] = (topics[t] || 0) + 1; });
    const tp = Object.entries(topics).sort((a, b) => b[1] - a[1]), TC = ['#145C3E', '#2B8A5E', '#56AE82', '#93CDAE', '#CFE8DA'];
    const tSegs = tp.slice(0, 4).map(([l, v], k) => ({l, v, c: TC[k]})).concat(tp.length > 4 ? [{l: `${tp.length - 4} more topics`, v: tp.slice(4).reduce((a, x) => a + x[1], 0), c: TC[4]}] : []);
    // KPI strip: one tile per headline number, each a way into its module. Same green scale; status colours only where they mean good/needs work/poor.
    const kpi = (v, label, ic, val, unit, viz, sub, tag = '') => `<button class="ovk" data-a="go" data-x="${v}"><span class="ovk-h"><span class="ovh-ic" aria-hidden="true">${gqIcon(ic) || ico(ic)}</span><span class="ovk-l">${label}</span>${tag}</span><span class="ovk-v">${val}${unit ? `<small>${unit}</small>` : ''}</span>${viz || '<span class="ovh-stack" aria-hidden="true"></span>'}<span class="ovk-s">${sub}</span></button>`;
    const fill = (p, c, label) => stack([{l: label, v: Math.max(0, Math.min(100, p || 0)), c}, {l: 'rest', v: 100 - Math.max(0, Math.min(100, p || 0)), c: 'transparent'}], label);
    const open = (S.items || []).filter(i => i.flowState !== 'done'), appr = open.filter(i => flowOf(i)[i.stage]?.kind === 'approve');
    const hv = projectHealth(), hs = ovHealth(hv), hc = hs[1] === 'bad' ? '#D92D45' : hs[1] === 'warn' ? '#D69E2E' : '#2B8A5E';
    const avg = sc.length ? Math.round(sc.reduce((a, x) => a + x, 0) / sc.length) : null, weak = tRows[1][1] + tRows[2][1];
    const aiv = V ? V.score : s ? s.vis : null;
    return `<div class="ovk-row">
      ${kpi('reports', 'Health', 'pulse', hv, '/100', fill(hv, hc, 'Project health'), `${fmt(open.length)} open · ${fmt(appr.length)} to approve`, `<span class="ovh-tag ${hs[1]}">${hs[0]}</span>`)}
      ${kpi('aivis', 'AI visibility', 'spark', aiv == null ? '—' : fmt(aiv), aiv == null ? '' : V ? '/100' : '%', aiv == null ? '' : fill(aiv, '#2B8A5E', 'AI visibility'), V ? `Named in ${fmt(V.named)} of ${fmt(V.rows.length)} answers` : s ? `${fmt(s.mentions)} mentions · ${fmt(s.cited)} citations` : 'Add questions to start tracking')}
      ${kpi('technical', 'Site audit', 'tool', avg == null ? '—' : fmt(avg), avg == null ? '' : 'avg score', sc.length ? stack(tRows.map(([l, v, c]) => ({l, v, c})), 'Pages by score') : '', sc.length ? `${fmt(sc.length)} pages · ${fmt(weak)} need work` : 'Run the audit to score pages')}
      ${kpi('keywords', segs ? 'Page 1 keywords' : 'Keywords', 'key', fmt(segs ? segs[0].v + segs[1].v : kwN), segs ? `of ${fmt(kwN)}` : 'tracked', segs ? stack(segs, 'Keyword positions') : tp.length ? stack(tSegs, 'Keywords by topic') : '', segs ? 'Positions 1–10 in Google' : tp.length ? `${fmt(tp.length)} topics · not ranked yet` : 'Add keywords to start')}
      ${kpi('hblog', 'Blog', 'pen', fmt(bs ? blogStat.live : C.length), bs ? `of ${fmt(blogStat.total)} live` : 'in pipeline', bs ? stack(bs, 'Blog posts') : cs.length ? stack(cs, 'Posts by stage') : '', bs ? `${fmt(blogStat.blogs)} blog${blogStat.blogs === 1 ? '' : 's'}` : cs.length ? cs.map(x => `${x.l} ${x.v}`).join(' · ') : 'No posts planned yet')}</div>`;
  }

  function workload(items){
    const open = items.filter(i => i.flowState !== 'done'), by = {};
    open.forEach(i => { by[i.owner || ''] = (by[i.owner || ''] || 0) + 1; });
    const rows = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 7); if(!rows.length) return empty('task', 'No open work assigned yet.');
    const max = rows[0][1], ai = open.filter(i => member(i.owner)?.type === 'ai').length;
    return `<div class="clo-areas">${rows.map(([id, n]) => { const m = member(id), isA = m?.type === 'ai', nm = m?.name || 'Unassigned';
      return `<div class="clo-wl" title="${esc(nm)}: ${n} open"><span class="wl-av ${isA ? 'ai' : m ? '' : 'none'}" aria-hidden="true">${esc(nm.replace(/^Dr\.? /, '').split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase())}</span><span class="l">${esc(nm)}</span><span class="t" aria-hidden="true"><i style="width:${100 * n / max}%;background:${isA ? '#93CDAE' : m ? '#2B8A5E' : '#CBD5E1'}"></i></span><b>${n}</b></div>`; }).join('')}</div>
      <div class="clo-legend"><span><i style="background:#2B8A5E"></i>People</span><span><i style="background:#93CDAE"></i>AI agents</span><span><i style="background:#CBD5E1"></i>Unassigned</span><span class="r">${pct(ai, open.length)}% of open work with AI</span></div>`;
  }

  // Sparkline: shape only (no axes); the number and change sit beside it.
  function spark(vals, color = '#2B8A5E'){
    const max = Math.max(...vals), min = Math.min(...vals), r = max - min || 1, w = 100, h = 40, X = i => i * w / (vals.length - 1), Y = v => 3 + (h - 6) * (1 - (v - min) / r);
    const pts = vals.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(' ');
    return `<svg class="ovh-sp" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polygon points="0,${h} ${pts} ${w},${h}" fill="${color}" fill-opacity=".09"/><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>`;
  }
  // Search performance: four trends over the chosen period, from the rank tracker's monthly history.
  function perfStrip(){
    const R = S.rank, n = R?.labels?.length || 0;
    if(n < 2) return ''; // no monthly history yet: the activity strip below still shows the work
    const per = Math.min(+S.ui.ovPer || 6, n - 1), from = n - 1 - per, D = R.dist || {}, sum = (a, b) => (a || []).map((v, i) => v + ((b || [])[i] || 0));
    const cols = [
      ['Organic visits', R.organic, 'Visits from unpaid Google results, per month'],
      ['Branded searches', R.branded, 'People searching for your name'],
      ['Keywords on page 1', D.top3 && sum(D.top3, D.p4_10), 'Tracked keywords in positions 1–10'],
      ['In AI Overviews', D.aio, 'Keywords where Google’s AI answer shows you'],
    ].filter(c => c[1]?.length === n);
    const col = ([l, v, note]) => { const cur = v[n - 1], d = delta(cur, v[from]), up = d >= 0;
      return `<div class="ovh-pc"><span class="ovh-pk">${l}</span>${spark(v.slice(from))}<span class="ovh-pv">${fmt(cur)}</span><span class="ovh-pd ${cur === v[from] ? '' : up ? 'up' : 'down'}">${up ? '+' : '−'}${Math.abs(d)}% <span>vs ${esc(R.labels[from])}</span></span><p>${note}</p></div>`; };
    return `<section class="ovh-perf"><header><div><h2>Search performance</h2><p>Change over the last ${per} months, to ${esc(R.labels[n - 1])}</p></div>
      <label class="ovh-per"><span class="sr-only">Period</span><select data-ch="ui" data-k="ovPer">${[3, 6, 12].filter(m => m < n).map(m => `<option value="${m}" ${m === per ? 'selected' : ''}>Last ${m} months</option>`).join('')}</select></label></header>
      <div class="ovh-pcs">${cols.map(col).join('')}</div></section>`;
  }
  // Daily bars: one per day, today darkest; empty days keep a short stub so the rhythm stays visible.
  function dayBars(vals){
    const max = Math.max(1, ...vals), w = vals.length * 10;
    return `<svg class="ovh-sp ovh-bars" viewBox="0 0 ${w} 40" preserveAspectRatio="none" aria-hidden="true">${vals.map((v, i) => { const h = v ? Math.max(4, 38 * v / max) : 2; return `<rect x="${i * 10 + 1.5}" y="${40 - h}" width="7" height="${h}" rx="1.5" fill="${v ? (i === vals.length - 1 ? '#145C3E' : '#56AE82') : 'var(--soft)'}"/>`; }).join('')}</svg>`;
  }
  // Activity: what happened on the project each day for the last two weeks, from its own logs.
  function activityStrip(){
    const N = 14, day = k => new Date(Date.now() - k * 864e5).toISOString().slice(0, 10), days = Array.from({length: 2 * N}, (_, k) => day(2 * N - 1 - k));
    const count = dates => { const c = {}; dates.forEach(d => { if(d) c[String(d).slice(0, 10)] = (c[String(d).slice(0, 10)] || 0) + 1; }); return days.map(d => c[d] || 0); };
    const D = S.digest || {}, fromDigest = k => days.map(d => (D[d]?.[k] || []).length);
    const cols = [
      ['Tasks created', count((S.items || []).map(i => i.created)), 'New work planned by the team and its agents'],
      ['Issues found', fromDigest('new'), 'Problems caught by the daily checks'],
      ['Issues fixed', fromDigest('fixed'), 'Problems closed and re-checked'],
      ['Work updates', count((S.activity || []).map(a => a.at)), 'Drafts, reviews, approvals and reports logged'],
    ];
    const col = ([l, v, note]) => { const cur = v.slice(N).reduce((a, x) => a + x, 0), prev = v.slice(0, N).reduce((a, x) => a + x, 0), d = delta(cur, prev);
      return `<div class="ovh-pc"><span class="ovh-pk">${l}</span>${dayBars(v.slice(N))}<span class="ovh-pv">${fmt(cur)}</span><span class="ovh-pd ${cur === prev || !prev ? '' : d > 0 ? 'up' : 'down'}">${prev ? `${d >= 0 ? '+' : '−'}${Math.abs(d)}% <span>vs the 14 days before</span>` : `<span>${cur ? 'all in the last 14 days' : 'nothing yet'}</span>`}</span><p>${note}</p></div>`; };
    const f = d => new Date(d).toLocaleDateString('en-IN', {day: 'numeric', month: 'short'});
    return `<section class="ovh-perf"><header><div><h2>Activity</h2><p>Last 14 days, ${f(days[N])} – ${f(days[2 * N - 1])}</p></div></header><div class="ovh-pcs">${cols.map(col).join('')}</div></section>`;
  }
  // Team Overview: trends, then how the work is moving, built from the client-view chart helpers.
  function teamInsights(){
    const items = S.items || [];
    return `${perfStrip()}${activityStrip()}<section class="ov-sec ov-ins"><header class="ov-sec-h"><h2>Work & delivery</h2></header>
      <div class="clo-grid g-1-1">${clPanel('Work pipeline', pipeline(items), clMore('tasks', 'Board'))}${clPanel('Progress by area', byArea(items))}</div>
      <div class="clo-grid g-1-1">${clPanel('AI answer visibility', aiSummary(), clMore('aivis', 'Details'))}${isClient() ? '' // team workload shows who (and which AI agent) does the work: not for clients
        : clPanel('Team workload', workload(items), clMore('team', 'Team'))}</div></section>`; // paired by height: lists with lists, charts with charts
  }
  const prevHome = VIEWS.home;
  VIEWS.home = function(){
    let h = prevHome.apply(this, arguments);
    const who = LOGIN?.name || (isClient() ? '' : null); // greet the signed-in person; a presented client view greets no one by the team's name
    if(who != null) h = h.replace(/<span class="ovx-nm">[^<]*<\/span>/, who ? `<span class="ovx-nm">, ${esc(who.split(/\s+/)[0])}</span>` : '');
    return h.includes('<!-- home-capabilities -->') ? ovSlot(ovSlot(h, 'home-capabilities', featureRow()), 'home-insights', teamInsights()) : h;
  };

  function teamGroups(){
    const all = new Map(); NAV.forEach(([, items]) => items.forEach(e => { if(!all.has(e[0])) all.set(e[0], e); }));
    const used = new Set(PRIMARY.flatMap(([, items]) => items.map(([id])=>id))), out = GROUPS.map(([g, ic, ids]) => [g, ic, ids.map(id => { used.add(id); return all.get(id); }).filter(e => e && (!isClient() || CL_VIEWS.has(e[0])))]).filter(g => g[2].length);
    if(isClient()) return out;
    const rest = [...all.values()].filter(e => !used.has(e[0]) && !CV_IDS.has(e[0]));
    if(rest.length) out.push(['More tools', 'list', rest]);
    return out;
  }
  let openSecs; try{ openSecs = JSON.parse(localStorage.getItem('gq_nav_open') || '[]'); }catch(_){ openSecs = []; }
  const desktop = matchMedia('(min-width: 861px)');
  let compactNav = localStorage.getItem('gq_nav_compact') === '1';
  const rail = () => desktop.matches && compactNav;
  const prevNav = navHtml;
  function navLink(v, l, icon, active, tone = '', count = 0){
    return `<button class="navi ${active ? 'on' : ''}" data-a="go" data-x="${v}" aria-current="${active ? 'page' : 'false'}" title="${esc(l)}"><span class="nav-glyph" ${tone ? `data-tone="${tone}"` : ''} aria-hidden="true">${icon}</span><span class="nav-label">${esc(l)}</span>${count ? `<span class="cnt">${count}</span>` : ''}</button>`;
  }
  const navQuery=()=>rail()?'':(S.ui.vosNavQ||'').trim().toLowerCase();
  function teamPrimary(){
    const q=navQuery();
    const clOk = v => CL_VIEWS.has(v) || Object.values(CL_TABS).some(t => t.includes(v));
    const groups = isClient() ? PRIMARY.map(([label, items]) => [label, [...items.filter(([v]) => clOk(v)), ...(label === 'Settings' ? [['cl_connect', 'Connections', 'plug']] : [])]]) : PRIMARY;
    // the current item: the one opening this exact page + tab, else the first one opening this page
    const where = v => window.gqWhere ? gqWhere(v) : [v, null], here = window.gqHere ? gqHere() : [S.view, null];
    const ids = groups.flatMap(g => g[1].map(e => e[0]));
    const on = (v, tab) => { const w = where(v); return w[0] === here[0] && (tab === undefined || w[1] === tab); };
    const cur = ids.find(v => where(v)[1] != null && on(v, here[1])) || ids.find(v => on(v, null)) || ids.find(v => on(v));
    return groups.map(([label, items])=>{
      const matching=items.filter(([v,l])=>(v!=='onboard'||!isPlaceholder())&&(!q||l.toLowerCase().includes(q)||label.toLowerCase().includes(q)));
      return matching.length?`<div class="nav-primary-group">${label ? `<div class="navsec">${label}</div>` : ''}${matching.map(([v,l,ic,tone])=>navLink(v,l,gqIcon(ic)||ico(ic),v===cur||(v==='hub'&&S.view==='welcome'),tone)).join('')}</div>`:'';
    }).join('');
  }
  function teamSections(){
    const open = (S.items || []).filter(i => i.flowState !== 'done');
    const cnt = v => v === 'tasks' ? open.length : v === 'approvals' ? open.filter(i => stageOf(i).kind === 'approve').length : (VIEW_MOD[v] ? open.filter(i => i.mod === VIEW_MOD[v]).length : 0);
    const q = navQuery();
    const secs = teamGroups().map(([g, ic, items]) => {
      const vis = items.filter(([, l]) => !q || l.toLowerCase().includes(q) || g.toLowerCase().includes(q));
      if(!vis.length) return '';
      const active = items.some(e => e[0] === S.view);
      const isOpen = !rail() && (!!q || openSecs.includes(g) || active);
      const total = items.reduce((a, [v]) => a + cnt(v), 0);
      return `<div class="gq-sec ${isOpen ? 'open' : ''}"><button class="gq-sec-h ${active ? 'current' : ''}" data-a="gqNavSec" data-x="${esc(g)}" aria-expanded="${isOpen}" title="${esc(g)}"><span class="nav-glyph" data-tone="${ic}" aria-hidden="true">${ico(ic)}</span><span class="nav-label">${esc(g)}</span>${!isOpen && total ? `<em>${total}</em>` : ''}<span class="nav-chevron" aria-hidden="true">${gqIcon('chev')}</span></button>
        ${isOpen ? `<div class="gq-sec-b">${vis.map(([v, l, ic]) => navLink(v, l, gqIcon(ic) || ico(IC[ic] ? ic : 'page'), S.view === v, '', cnt(v))).join('')}</div>` : ''}</div>`;
    }).join('');
    return secs || (teamPrimary()?'':'<p class="nav-empty" role="status">No matching tools</p>');
  }
  function teamNav(){
    const compactLabel = rail() ? 'Expand sidebar' : 'Collapse sidebar';
    let tail = ''; try{ const raw = prevNav(); const i = raw.indexOf('<div class="navsec">Demo</div>'); if(i >= 0) tail = raw.slice(i); }catch(_){}
    return `<div class="team-brand"><div class="brand"><i aria-hidden="true">P</i><span>${APP_NAME}</span></div>
      <button class="tb-ic nav-toggle" data-a="gqNavCompact" aria-label="${compactLabel}" title="${compactLabel}">${gqIcon('sidebar')}</button>
      <button class="tb-ic nav-close" data-a="menu" aria-label="Close menu">${gqIcon('xc')}</button></div>
      <div class="nav-actions">
        <div class="nav-search">${gqIcon('search')}<input type="search" class="vos-nav-search" id="gq-nav-search" placeholder="Search tools" value="${esc(S.ui.vosNavQ || '')}" aria-label="Search tools"></div>
        <button class="tb-ic nav-find" data-a="vosCmdK" aria-label="Search tools" title="Search tools">${gqIcon('search')}</button>
        <button class="newbtn" data-a="newTask" aria-label="New task" title="New task">${gqIcon('plus')}</button>
      </div>
      <div class="nav-primary">${teamPrimary()}</div>
      <div class="navsec nav-directory">All modules</div><div class="gq-nav">${teamSections()}</div>
      <div class="nav-footer">${switcher()}${tail}</div>`;
  }
  navHtml = teamNav;
  document.getElementById('nav').addEventListener('input', e => {
    if(e.target.id !== 'gq-nav-search') return;
    S.ui.vosNavQ = e.target.value;
    document.querySelector('.nav-primary').innerHTML = teamPrimary();
    document.querySelector('.gq-nav').innerHTML = teamSections();
  });

  // ---------------------------------------------------------------- top bar
  const prevTop = topHtml;
  const switcher = () => LOCKED ? '' : `<div class="gq-mode" role="tablist" aria-label="View"><button role="tab" aria-selected="${isClient()}" class="${isClient() ? 'on' : ''}" data-a="gqMode" data-x="client">${ico('home')} Client view</button><button role="tab" aria-selected="${!isClient()}" class="${!isClient() ? 'on' : ''}" data-a="gqMode" data-x="team">${ico('tool')} Team view</button></div>`;
  topHtml = function(){
    if(S.view==='onboard'){ const back = isClient() ? 'home' : 'hub';
      return `<div class="setup-mast"><button class="brand" data-a="go" data-x="${back}" aria-label="${APP_NAME} projects"><i aria-hidden="true">P</i><span>${APP_NAME}</span></button><span class="setup-context">${esc(S.project.name)}</span><button class="btn ghost" data-a="go" data-x="${back}">Save & exit</button></div>`;
    }
    return prevTop();
  };

  // ---------------------------------------------------------------- render guard + actions
  const prevRender = render;
  let landing = location.hash === '#setup' ? 'cl_connect' : ''; // back from Google sign-in (server.py redirects to #setup)
  render = function(){
    document.body.classList.toggle('gq-rail', !isClient() && rail());
    if(isClient()){
      S.ui.clientView = false; S.ui.openItem = null; S.ui.notifOpen = false;
      if(landing){ S.view = landing; landing = ''; } else if(!CL_VIEWS.has(S.view)) S.view = 'home';
      const mt = S.ui.mtab = S.ui.mtab || {}; Object.entries(CL_TABS).forEach(([h, tabs]) => { if(!tabs.includes(mt[h])) mt[h] = tabs[0]; });
      if(typeof MF_BY !== 'undefined' && MF_BY[S.view] && S.view !== 'aivis'){ const ft = S.ui.mftab = S.ui.mftab || {}, fm = S.ui.mfm = S.ui.mfm || {}, sub = fm[S.view] || (typeof MF_OV !== 'undefined' && MF_OV[S.view] ? 'audit' : 'work');
        if(!(ft[S.view] === 'review' || ((ft[S.view] || 'manage') === 'manage' && CL_SUB.mfNav.includes(sub) && !(sub === 'keywords' && MF_NO_KW.has(S.view))))) ft[S.view] = 'review'; }
      if(S.view === 'aivis'){ (S.ui.mftab = S.ui.mftab || {}).aivis = 'manage'; }
      if(S.view === 'aivis' && !CL_SUB.aivTab.includes(S.ui.aivTab || 'overview')) S.ui.aivTab = 'overview';
      S.ui.aivWorkflow = false;
    } else if(CV_IDS.has(S.view)) S.view = 'home';
    document.body.classList.toggle('gq-cv', isClient());
    document.body.classList.toggle('gq-setup', S.view==='onboard');
    const search = document.activeElement?.id === 'gq-nav-search' ? document.activeElement : null;
    const details = [...document.querySelectorAll('#root [data-workspace-detail][open]')].map(el=>el.dataset.workspaceDetail);
    const openOptions = document.querySelector('.tb-options[open]');
    const r = prevRender.apply(this, arguments);
    details.forEach(key=>{ const detail=document.querySelector(`#root [data-workspace-detail="${key}"]`); if(detail) detail.open=true; });
    if(openOptions && !openOptions.isConnected){
      const options=document.querySelector('.tb-options');
      if(options) options.open=true;
    }
    if(search && !search.isConnected && !rail()){
      const input = document.getElementById(search.id);
      input?.focus({preventScroll:true});
      input?.setSelectionRange(search.selectionStart, search.selectionEnd);
    }
    if(isClient()) clientScrub();
    return r;
  };
  document.addEventListener('toggle', e=>{
    const key=e.target.dataset?.setupDetail;
    if(key && e.target.isConnected && S.view==='onboard') (S.ui.setupDetails ||= {})[key]=e.target.open;
  }, true);
  document.addEventListener('click',e=>{
    const options=document.querySelector('.tb-options[open]');
    if(options&&!options.contains(e.target)) options.open=false;
    document.querySelectorAll('.more-menu[open]').forEach(m=>{ if(!m.contains(e.target)) m.open=false; });
  }, true);
  document.addEventListener('keydown',e=>{
    const options=document.querySelector('.tb-options[open]');
    if(e.key==='Escape'&&options){ options.open=false; options.querySelector('summary').focus(); }
  });
  function setMode(m){ if(LOCKED) return; localStorage.setItem('gq_mode', m); S.view = 'home'; }
  // ---------------------------------------------------------------- client view: strip what shows how we work
  // Blocks of team pages that explain or drive the work rather than show results. Selectors first, then text matches
  // (for blocks with no hook of their own): the closest card around the matching heading is removed.
  // How the agency works (agents, models, autopilot, setup gates, cost meters) — never shown to clients.
  const CL_HIDE = ['.fab', '#gqaibar', '.vos-fab', '.panel-chat', '.mchat', '.tb-options', '[data-a="notif"]',
    '.ap-hd-st', '.p9-act', '.ovx-ai', '.ovx-gate', '.aph-set', 'details.aplg', '.ov-next', '.ovh-foot', '.aq-budget',
    '.ob-fill', '.cmd', '.mf-flow', '.flow', '.fast-strip', '.setup-help', '.aph-bar', '.pill.ai', '[data-sec="score"]', '[data-workspace-detail="is-upload"]'];
  const CL_HIDE_TEXT = [ // [selector, text, closest block to remove]
    ['.nav-footer .navsec', /^\s*Demo\s*$/],
    ['summary', /How it.s tracked|Client config|Add API keys|^\s*RUN-\d/, 'details'],
    ['details > div', /Screaming Frog|backend status checker/, 'details'],
    ['.ov-sec-h h2', /Tools & details/, '.ov-sec'],
    ['.ov-panel-h h2', /My queue/, '.ov-panel'],
    ['.pill, span.faint', /backend/i],
    ['.note, p.faint', /^\s*(Launch will|Rules:|Drag a card)|Run the module/],
    ['.aph-kn', /Runs (daily|every morning)/],
    ['b', /Page-wise workflow|Upcoming follow-ups|^\s*Create a blog\s*$/, '.card'],
    ['h2', /^\s*New content piece\s*$/, '.card'],
    ['h3', /^\s*What the AI sees\s*$/, '.card'],
    ['.hd span.faint', /^\s*Flow:/],
    ['tr > th', /^\s*Weight\s*$/, 'tr'],
    ['option', /Agent\s*$/],
  ];
  // client-facing names for setup steps that are named after how we work
  const CL_RENAME = [[/Voice & prompts/g, 'Brand voice'], [/New \/ AI diagnosis/, 'New'], [/^Last replan$/, 'Last updated'],
    [/Every AI chat, blog draft, plan and audit reads these\. Add your own fields, or switch one off to leave it out\./, 'Add your own fields any time.'],
    [/What the AI should know or follow/, 'What we should know or follow'],
    [/Choose how tracking runs and connect your data sources when ready\./, 'Connect your data sources any time from Connections in the sidebar.'],
    [/Research → keywords → brief → writer \(human or AI\).*/, 'Your articles and pages, from brief to live.']];
  // AI agents shown as owners on cards, rows and plans read as the agency team
  const clAgent = t => { const x = t.replace(/^[\s·]+/, '').trim(); return typeof AGENTS !== 'undefined' && AGENTS.some(a => a[1] === x); };
  function clientScrub(){
    const root = document.getElementById('root'); if(!root) return;
    // a blocked control goes; a blocked card or row stays as read-only content
    root.querySelectorAll('[data-a]').forEach(el => { if(clAllowed(el.dataset)) return;
      const row = el.dataset.a === 'open' && !el.matches('.btn'); // a task row/card: keep it, without the click
      if(!row && el.matches('button,a,input,select,summary,.btn,.chip,[role=button]')) el.remove();
      else { el.removeAttribute('data-a'); el.removeAttribute('draggable'); el.style.cursor = 'default'; } });
    root.querySelectorAll('[draggable]').forEach(el => el.removeAttribute('draggable'));
    root.querySelectorAll('[data-ch],[data-in]').forEach(el => { if(!clChAllowed(el.dataset)) (el.closest('label.f,label') || el).remove(); });
    CL_HIDE.forEach(sel => root.querySelectorAll(sel).forEach(el => el.remove()));
    CL_HIDE_TEXT.forEach(([sel, re, up]) => root.querySelectorAll(sel).forEach(el => { if(re.test(el.textContent)) (up ? el.closest(up) || el : el).remove(); }));
    root.querySelectorAll('.av[title]').forEach(av => { if(clAgent(av.title)){ av.title = 'Agency team'; av.textContent = 'AT'; av.classList.remove('ai'); } });
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
    while((n = tw.nextNode())){ if(n.parentElement.matches('span,td') && clAgent(n.nodeValue)) n.nodeValue = n.nodeValue.replace(/[^\s·].*$/, 'Agency team'); }
    tw.currentNode = root;
    root.querySelectorAll('[title],[placeholder],[data-tip]').forEach(el => ['title', 'placeholder', 'data-tip'].forEach(k => { const o = el.getAttribute(k); if(o == null) return;
      const v = CL_RENAME.reduce((t, [re, to]) => t.replace(re, to), o); if(v !== o) el.setAttribute(k, v); }));
    while((n = tw.nextNode())) CL_RENAME.forEach(([re, to]) => { const v = n.nodeValue.replace(re, to); if(v !== n.nodeValue) n.nodeValue = v; });
  }
  // a control the scrub missed still does nothing for a client
  document.addEventListener('click', e => { if(!isClient()) return; const el = e.target.closest('[data-a]'); if(el && !clAllowed(el.dataset)){ e.stopImmediatePropagation(); e.preventDefault(); } }, true);
  ['dragstart', 'drop'].forEach(t => document.addEventListener(t, e => { if(isClient()){ e.stopImmediatePropagation(); e.preventDefault(); } }, true));
  document.addEventListener('change', e => { if(!isClient()) return; const el = e.target.closest('[data-ch],[data-in]'); if(el && !clChAllowed(el.dataset)) e.stopImmediatePropagation(); }, true);
  Object.assign(ACT, {
    gqMode: d => setMode(d.x),
    clientView: () => setMode('client'),
    exitClient: () => setMode('team'),
    gqNavCompact: () => {
      compactNav = !compactNav;
      localStorage.setItem('gq_nav_compact', compactNav ? '1' : '0');
      requestAnimationFrame(() => document.querySelector('.nav-toggle')?.focus({preventScroll:true}));
    },
    gqNavSec: d => {
      if(rail()){
        compactNav = false;
        S.ui.vosNavQ = '';
        localStorage.setItem('gq_nav_compact', '0');
        if(!openSecs.includes(d.x)) openSecs = [...openSecs, d.x];
        requestAnimationFrame(() => document.querySelector(`.gq-sec-h[data-x="${CSS.escape(d.x)}"]`)?.focus());
      } else {
        openSecs = openSecs.includes(d.x) ? openSecs.filter(x => x !== d.x) : [...openSecs, d.x];
      }
      localStorage.setItem('gq_nav_open', JSON.stringify(openSecs));
    },
    clPrint: () => { setTimeout(() => window.print(), 50); return 'norender'; },
    clGoogle: () => { location.href = clBase() + '/api/google/connect?' + new URLSearchParams({company: ROOT.cur.a || '', project: ROOT.cur.p || '', domain: S.project.domain || '', back: location.origin + location.pathname}); return 'norender'; },
    clGoogleOff: async (d, el) => { el.disabled = true; try{ await clApi('/api/google/disconnect', {}); toast('Google disconnected'); }catch(e){ toast('Could not disconnect: ' + e.message); } clReload('google'); },
    clTool: d => { S.ui.clTool = d.x; },
    clKeySave: async (d, el) => {
      const t = CL_TOOLS.find(x => x[0] === d.x); if(!t) return;
      const keys = Object.fromEntries(t[3].map(([k]) => [k, (document.getElementById('clk_' + k)?.value || '').trim()]).filter(([, v]) => v));
      const saved = CL[ROOT.cur.p]?.keys?.project || {}; // a replace may leave a saved field empty
      const miss = t[3].find(([k]) => !keys[k] && !saved[k]);
      if(miss){ toast(`Please fill in ${miss[1].toLowerCase()}`); document.getElementById('clk_' + miss[0])?.focus(); return 'norender'; }
      if(!Object.keys(keys).length){ toast('Type a new value to replace the saved one'); return 'norender'; }
      el.disabled = true; el.textContent = 'Checking…';
      try{
        await clApi('/api/keys', {level: 'project', keys});
        const r = await clApi('/api/keys/test', {provider: t[0]}).catch(() => ({ok: false}));
        if(t[4] && S.setup?.apis) S.setup.apis[t[4]] = {key: '', on: true}; // the team's Setup page shows it connected
        toast(r.ok ? `${t[1]} connected` : `${t[1]} saved, but it didn’t accept the details. Check them and try again.`);
        S.ui.clTool = '';
      }catch(e){ toast('Not saved: ' + e.message); }
      clReload('keys');
    },
    clKeyOff: async (d, el) => {
      const t = CL_TOOLS.find(x => x[0] === d.x); if(!t || !confirm(`Disconnect ${t[1]}? Its saved key is deleted.`)) return 'norender';
      el.disabled = true;
      try{ await clApi('/api/keys', {level: 'project', keys: Object.fromEntries(t[3].map(([k]) => [k, '']))}); if(t[4] && S.setup?.apis) S.setup.apis[t[4]] = {key: '', on: false}; toast(`${t[1]} disconnected`); }
      catch(e){ toast('Could not disconnect: ' + e.message); }
      clReload('keys');
    },
    clApprove: async (d, el) => {
      const it = (S.items || []).find(i => i.id === d.id); if(!it || !needsClient(it)) return;
      const box = document.getElementById('cln_' + it.id), note = (box?.value || '').trim();
      if(d.k === 'no' && !note){ toast('Please write what you would like changed'); box?.focus(); return 'norender'; }
      el.parentElement?.querySelectorAll('button').forEach(b => { b.disabled = true; });
      let cl = S.team.find(m => m.perm === 'client');
      if(!cl){ cl = {id: 'CL' + (++S.seq), name: S.project.name + ' (client)', role: 'Client', type: 'human', perm: 'client', active: true, team: 'Client'}; S.team.push(cl); }
      const prev = S.actor; S.actor = cl.id;
      const n = (it.hist || []).length;
      try{ await stageAction(it, d.k === 'no' ? 'reject' : 'approve', {note: note || 'Approved by client', __bw: true}); } finally { S.actor = prev; }
      if((it.hist || []).length === n) return; // refused: stageAction already said why
      (S.clientLog = S.clientLog || []).unshift({id: it.id, title: it.title, k: d.k === 'no' ? 'no' : 'ok', note, at: new Date().toISOString()}); S.clientLog.length = Math.min(S.clientLog.length, 50);
      toast(d.k === 'no' ? 'Thanks — we’ll make the changes and send it back' : 'Approved — we’ll publish it and confirm when it’s live');
    },
  });
  desktop.addEventListener('change', () => render());
  // The command palette lists every team tool, so it stays closed in the client view.
  window.addEventListener('keydown', e => { if(isClient() && ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')){ e.stopImmediatePropagation(); e.preventDefault(); } }, true);
  if(LOCKED) document.title = (S.project?.name || 'Client') + ' · Client portal';
  render();

  // ---------------------------------------------------------------- real logins (accounts.py)
  const be = () => (typeof gqBackend === 'function' && gqBackend() || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, '');
  const api = async (path, body, method) => { const r = await fetch(be() + path, body === undefined && !method ? {} : {method: method || 'POST', headers: {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
    const j = await r.json().catch(() => ({})); if(!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'HTTP ' + r.status); return j; };
  let logins = null; // owner only: [{email, role, active, invited_at}]
  const loadLogins = async () => { try{ logins = (await api('/api/users')).users; }catch(_){ logins = null; } };
  if(be()) api('/api/me').then(me => {
    LOGIN = me;
    if(me.role === 'client'){ LOCKED = true; document.title = (S.project?.name || 'Client') + ' · Client portal'; }
    if(me.role === 'owner') loadLogins().then(() => S.view === 'agency' && render());
    render();
  }).catch(() => {});

  // Agency admin → Users & roles: inviting a member also creates their login; removing them removes it.
  const LOGIN_ROLE = r => ['owner', 'admin'].includes(r) ? 'owner' : r === 'client' ? 'client' : 'team';
  const loginProjects = (ag, proj) => (proj === 'all' ? ag.projects.map(p => p.id) : [proj]).map(id => `${ag.id}::${id}`);
  async function makeLogin(m, ag){
    if(!be() || LOGIN?.role !== 'owner' || !/@/.test(m.email) || /\.example$/.test(m.email)) return;
    try{
      const j = await api('/api/users', {email: m.email, name: m.name, role: LOGIN_ROLE(m.role), projects: loginProjects(ag, m.projects === 'all' ? 'all' : (m.projects || [])[0])});
      if(!j.emailed && j.invite_url){ S.ui.loginLink = {email: m.email, url: j.invite_url}; try{ await navigator.clipboard.writeText(j.invite_url); }catch(_){} }
      toast(j.emailed ? `Login invite emailed to ${m.email}` : `Login created. No SMTP set, so send ${m.email} the set-password link (copied).`);
      await loadLogins(); render();
    }catch(e){ toast('Login not created: ' + e.message); }
  }
  const _inv = ACT.inviteUser, _rm = ACT.agRemove;
  ACT.inviteUser = function(){ const ag = curAgency(), n = ag.members.length; const out = _inv.apply(this, arguments); if(ag.members.length > n) makeLogin(ag.members[ag.members.length - 1], ag); return out; };
  ACT.agRemove = function(d){ const m = curAgency().members[+d.i]; const out = _rm.apply(this, arguments);
    if(m && !curAgency().members.includes(m) && logins?.some(u => u.email === m.email?.toLowerCase())) api('/api/users/' + encodeURIComponent(m.email), undefined, 'DELETE').then(loadLogins).then(render).catch(e => toast('Login not removed: ' + e.message));
    return out; };
  ACT.loginInvite = d => { const ag = curAgency(), m = ag.members.find(x => x.email === d.x); if(m) makeLogin(m, ag); return 'norender'; };

  const _vAgency = VIEWS.agency;
  VIEWS.agency = function(){
    const html = _vAgency.apply(this, arguments);
    if((S.ui.agTab || 'projects') !== 'users' || !logins) return html;
    const ag = curAgency(), by = Object.fromEntries(logins.map(u => [u.email, u])), link = S.ui.loginLink;
    const rows = ag.members.filter(m => m.type !== 'ai' && m.email).map(m => { const u = by[m.email.toLowerCase()];
      return `<tr><td><b>${esc(m.name)}</b></td><td class="mono" style="font-size:11.5px">${esc(m.email)}</td><td>${u ? pill(u.role, u.role === 'client' ? 'acc' : '') : '<span class="faint">—</span>'}</td><td>${!u ? '<span class="faint">No login</span>' : u.active ? pill('Active', 'ok') : pill('Invited ' + (u.invited_at || ''), 'warn')}</td>
        <td><button class="btn sm ghost" data-a="loginInvite" data-x="${esc(m.email)}">${u ? (u.active ? 'Reset password' : 'Resend invite') : 'Create login'}</button></td></tr>`; }).join('');
    return html + `<div class="card col"><h3>Logins</h3><p class="faint" style="font-size:12px;margin:0">Each person signs in with their own email and password. Clients only see the client portal for their projects. Removing a member removes their login.</p>
      ${link ? `<div class="row" style="gap:6px"><span>Set-password link for <b>${esc(link.email)}</b>:</span><input type="text" readonly value="${esc(link.url)}" style="flex:1;min-width:260px" data-select-all aria-label="Set-password link"></div>` : ''}
      <div class="tbl"><table><thead><tr><th>Member</th><th>Email</th><th>Login role</th><th>Status</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="5" class="faint">Invite members above to give them logins.</td></tr>'}</tbody></table></div></div>`;
  };
})();
