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

  // ================================================================ CLIENT PORTAL
  // Every team feature has a results-only page here. Nothing shows how results are scored, planned or produced:
  // no formulas, prompts, models, agents, sources or settings. Clients read results, approve work, connect their own
  // tools and keep their business profile up to date. Look, colour and copy follow BRAND.md ("Signal"):
  // grey canvas, white cards, ink for the one action that matters, colour only as meaning
  // (blue = moving, pink = needs you, green = done, grey = not started; hatched = still open).
  const CV = [
    ['cl_home', 'Overview', 'grid'],
    ['cl_plan', 'Roadmap', 'cal'],
    ['cl_ai', 'AI visibility', 'bot'],
    ['cl_growth', 'Search', 'chart'],
    ['cl_health', 'Site health', 'pulse'],
    ['cl_content', 'Content', 'pen'],
    ['cl_work', 'Work', 'clipboard'],
    ['cl_approvals', 'Approvals', 'check'],
    ['cl_reports', 'Reports', 'file'],
    ['cl_connect', 'Connections', 'plug'],
    ['cl_profile', 'Business profile', 'building'],
  ];
  const CV_ACCOUNT = 'cl_connect'; // nav: "Your account" starts here
  const CV_IDS = new Set(CV.map(x => x[0]));

  // ---------------------------------------------------------------- shared charts (team Overview uses these too)
  function area(labels, vals, color = 'var(--c-accent)'){
    if(!vals || vals.length < 2) return empty('chart', 'The trend appears once a few months of data are in.');
    const w = 760, h = 230, pl = 40, pb = 26, pt = 10, max = Math.max(...vals) * 1.1 || 1;
    const X = i => pl + i * (w - pl - 8) / (vals.length - 1), Y = v => pt + (h - pt - pb) * (1 - v / max);
    const line = vals.map((v, i) => `${X(i)},${Y(v)}`).join(' ');
    const grid = [0, .25, .5, .75, 1].map(f => { const y = Y(max * f); return `<line x1="${pl}" x2="${w - 8}" y1="${y}" y2="${y}" class="g"/><text x="${pl - 8}" y="${y + 4}" text-anchor="end">${fmt(max * f)}</text>`; }).join('');
    const step = Math.ceil(labels.length / 8);
    const xl = labels.map((l, i) => i % step && i !== labels.length - 1 ? '' : `<text x="${X(i)}" y="${h - 6}" text-anchor="${i === labels.length - 1 ? 'end' : i === 0 ? 'start' : 'middle'}">${esc(String(l).replace(/ (\d\d)(\d\d)$/, " '$2"))}</text>`).join('');
    const last = vals.length - 1;
    return `<svg class="cl-area" viewBox="0 0 ${w} ${h}" role="img" aria-label="Trend chart"><defs><linearGradient id="clg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".28"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>${grid}
      <polygon points="${X(0)},${Y(0)} ${line} ${X(last)},${Y(0)}" fill="url(#clg)"/><polyline points="${line}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${X(last)}" cy="${Y(vals[last])}" r="5" fill="#fff" stroke="${color}" stroke-width="2.5"/>${xl}</svg>`;
  }
  function ring(p, label, color = 'var(--c-accent)', unit = '%'){
    const R = 44, C = 2 * Math.PI * R, len = C * Math.max(0, Math.min(100, p)) / 100;
    return `<svg class="cl-ring" viewBox="0 0 110 110" role="img" aria-label="${esc(label)} ${p}${unit}"><circle r="${R}" cx="55" cy="55" fill="none" stroke="var(--c-track)" stroke-width="10"/><circle r="${R}" cx="55" cy="55" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round" stroke-dasharray="${len} ${C}" transform="rotate(-90 55 55)"/><text x="55" y="60" text-anchor="middle">${p}${unit}</text></svg>`;
  }
  const bars = (rows, max) => `<div class="cl-bars">${rows.map(r => `<div class="cl-bar"><span class="l">${esc(r.l)}</span><span class="t"><i style="width:${max ? Math.max(2, 100 * r.v / max) : 0}%;${r.c ? 'background:' + r.c : ''}"></i></span><b>${r.txt ?? fmt(r.v)}</b></div>`).join('')}</div>`;
  const empty = (ic, msg) => `<div class="cl-empty">${ico(ic)}<p>${msg}</p></div>`;

  // ---------------------------------------------------------------- data (all read from the existing project state)
  function data(){
    const R = S.rank, n = R ? R.labels.length : 0, back = Math.min(3, Math.max(0, n - 1));
    const top10 = R ? R.dist.top3.map((v, i) => v + (R.dist.p4_10[i] || 0)) : [];
    const items = S.items || [];
    const done = items.filter(i => i.flowState === 'done');
    const av = aivRes(), ais = av ? {vis: av.score, cited: av.cited, mentions: av.named} : S.ais && S.ais.prompts && S.ais.prompts.length ? aisStats() : null;
    const live = (S.backlinks || []).filter(b => /live/i.test(b.status || ''));
    const health = S.pages.length && typeof projectHealth === 'function' ? projectHealth() : null; // the same score the team sees
    return {R, n, back, top10, items, done, ais, live, health,
      org: R ? {cur: R.organic[n - 1], prev: R.organic[n - 1 - back]} : null,
      t10: R ? {cur: top10[n - 1], prev: top10[n - 1 - back]} : null};
  }
  const needsClient = i => i.flowState !== 'done' && stageOf(i).kind === 'approve' && (i.req || []).find(r => !(i.approvals || []).some(a => a.role === r)) === 'client';
  function phase(it){
    if(it.flowState === 'done') return 'Live & verified';
    const k = stageOf(it).kind;
    if(k === 'approve') return 'Awaiting approval';
    if(k === 'deploy' || k === 'verify') return 'Going live';
    if(k === 'detect') return 'Planned';
    return 'In progress';
  }
  const PHASES = [['Planned', '#A5B4FC'], ['In progress', '#6366F1'], ['Awaiting approval', '#F59E0B'], ['Going live', '#06B6D4'], ['Live & verified', '#10B981']];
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
    return [{l: 'Top 3', v: c(1, 3), c: '#10B981', t: 'green'}, {l: 'Positions 4–10', v: c(4, 10), c: '#6366F1', t: 'blue'}, {l: 'Positions 11–20', v: c(11, 20), c: '#F59E0B', t: 'pink'}, {l: 'Positions 21–100', v: c(21, 100), c: '#CBD5E1', t: 'grey'}];
  }
  function rankSplit(R){
    const segs = kwSegs(R), tot = R.list.length;
    return `<div class="clo-split"><div class="clo-split-bar" role="img" aria-label="Keyword positions">${segs.map(s => s.v ? `<i style="flex:${s.v};background:${s.c}" title="${esc(s.l)}: ${s.v}"></i>` : '').join('')}</div>
      <ul>${segs.map(s => `<li><i style="background:${s.c}" aria-hidden="true"></i><span>${esc(s.l)}</span><b>${fmt(s.v)}</b><em>${pct(s.v, tot)}%</em></li>`).join('')}</ul>
      <p class="clo-note">${fmt(tot)} keywords tracked · ${fmt(segs[0].v + segs[1].v)} on page 1</p></div>`;
  }
  function pipeline(items){
    const by = {}; items.forEach(i => { const p = phase(i); by[p] = (by[p] || 0) + 1; }); const tot = items.length;
    if(!tot) return empty('task', 'Work appears here once it is planned.');
    return `<div class="clo-split"><div class="clo-split-bar" role="img" aria-label="Work by stage">${PHASES.map(([p, c]) => by[p] ? `<i style="flex:${by[p]};background:${c}" title="${p}: ${by[p]}"></i>` : '').join('')}</div>
      <ul>${PHASES.map(([p, c]) => `<li><i style="background:${c}" aria-hidden="true"></i><span>${p}</span><b>${fmt(by[p] || 0)}</b><em>${pct(by[p] || 0, tot)}%</em></li>`).join('')}</ul>
      <p class="clo-note">${fmt(tot)} items · ${pct(by['Live & verified'] || 0, tot)}% live and verified</p></div>`;
  }
  function byArea(items){
    const a = {}; items.forEach(i => { const k = area_(i); a[k] = a[k] || {t: 0, d: 0}; a[k].t++; if(i.flowState === 'done') a[k].d++; });
    const rows = Object.entries(a).sort((x, y) => y[1].t - x[1].t).slice(0, 7); if(!rows.length) return empty('task', 'Work will appear here once planned.');
    const max = rows[0][1].t;
    return `<div class="clo-areas">${rows.map(([k, v]) => `<div class="clo-area-r" title="${esc(k)}: ${v.d} done of ${v.t}"><span class="l">${esc(k)}</span><span class="t" aria-hidden="true"><i class="d" style="width:${100 * v.d / max}%"></i><i class="o" style="width:${100 * (v.t - v.d) / max}%"></i></span><b>${v.d}<small>/${v.t}</small></b></div>`).join('')}</div>
      <div class="clo-legend"><span><i style="background:#10B981"></i>Done</span><span><i style="background:#C7D2FE"></i>Open</span></div>`;
  }
  function aiSummary(){
    const V = aivRes();
    if(V) return `<div class="clo-ai"><div class="clo-ai-top">${ring(V.score, 'AI visibility score', '#8B5CF6', '')}<dl><div><dt>Standing</dt><dd>${esc(V.band[1])}</dd></div><div><dt>Named in</dt><dd>${fmt(V.named)}<small> of ${fmt(V.rows.length)} answers</small></dd></div><div><dt>Questions tracked</dt><dd>${fmt(V.qs.length)}</dd></div></dl></div>
      ${bars(V.engines.map(x => ({l: engName(x.e), v: pct(x.named, x.n), txt: pct(x.named, x.n) + '%', c: '#8B5CF6'})), 100)}<p class="clo-note">Share of answers that name you, per AI assistant</p></div>`;
    const A = S.ais; if(!A || !A.prompts?.length || typeof aisStats !== 'function') return empty('spark', 'AI answer tracking has not started yet.');
    const s = aisStats(), maxE = Math.max(1, ...A.engines.map(e => s.by[e].mentions + s.by[e].cited));
    return `<div class="clo-ai"><div class="clo-ai-top">${ring(s.vis, 'AI visibility', '#8B5CF6')}<dl><div><dt>Mentions</dt><dd>${fmt(s.mentions)}</dd></div><div><dt>Citations</dt><dd>${fmt(s.cited)}</dd></div><div><dt>Questions tracked</dt><dd>${fmt(A.prompts.length)}</dd></div></dl></div>
      ${bars(A.engines.map(e => ({l: ENG[e] || e, v: s.by[e].mentions + s.by[e].cited, txt: `${s.by[e].mentions} / ${s.by[e].cited}`, c: '#8B5CF6'})), maxE)}<p class="clo-note">Per assistant: mentions / citations</p></div>`;
  }

  // ---------------------------------------------------------------- client UI kit (pc-*)
  const I = n => (typeof gqIcon === 'function' && gqIcon(n)) || ico(n);
  const ARROW = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg>';
  const dShort = d => { const t = d && new Date(d); return t && !isNaN(t) ? t.toLocaleDateString('en-IN', {day: 'numeric', month: 'short'}) : ''; };
  const plural = (n, w, ws = w + 's') => `${fmt(n)} ${n === 1 ? w : ws}`;
  const go = (view, label) => view ? `<button class="pc-go" data-a="go" data-x="${view}" aria-label="${esc(label)}" title="${esc(label)}">${ARROW}</button>` : '';
  const pcHead = (title, sub = '', act = '') => `<header class="pc-head"><div><h1>${esc(title)}</h1>${sub ? `<p>${sub}</p>` : ''}</div>${act ? `<div class="pc-head-act">${act}</div>` : ''}</header>`;
  // the signature stat card: signal chip · two-line label · ↗ · hero number + superscript · note · pill
  const pcStat = ({tone = 'ink', icon, label, value, sup = '', note = '', view = '', pill = '', extra = ''}) => `<article class="pc-stat">
    <div class="pc-stat-top"><span class="pc-chip t-${tone}" aria-hidden="true">${I(icon)}</span><h3>${label}</h3>${go(view, 'Open ' + label.replace(/<br>/g, ' ').toLowerCase())}</div>
    <div class="pc-stat-v"><b>${value}</b>${sup ? `<sup>${sup}</sup>` : ''}</div>${extra}
    <div class="pc-stat-f"><small>${note}</small>${pill && view ? `<button class="pc-pill" data-a="go" data-x="${view}">${esc(pill)}</button>` : ''}</div></article>`;
  const pcStats = cards => `<section class="pc-stats" aria-label="Results at a glance">${cards.join('')}</section>`;
  const pcCard = (title, body, {view = '', meta = '', cls = '', label = ''} = {}) => `<section class="pc-card ${cls}"><header><h2>${title}</h2><div class="pc-card-x">${meta}${go(view, label || 'Open ' + title.toLowerCase())}</div></header>${body}</section>`;
  const pcGrid = (cls, ...cards) => `<div class="pc-grid ${cls}">${cards.join('')}</div>`;
  const pcEmpty = (icon, msg, act = '') => `<div class="pc-empty"><span class="pc-empty-ic" aria-hidden="true">${I(icon)}</span><p>${msg}</p>${act}</div>`;
  const pcDelta = d => d == null ? '' : `<span class="pc-d ${d >= 0 ? 'up' : 'down'}">${d >= 0 ? '↑' : '↓'}${Math.abs(d)}%</span>`;
  const pcTag = (txt, tone) => `<span class="pc-tag t-${tone}">${esc(txt)}</span>`;
  const pcDot = tone => `<i class="pc-dot t-${tone}" aria-hidden="true"></i>`;
  const pcBtn = (label, a, x = '', cls = '', icon = '') => `<button class="pc-btn ${cls}" data-a="${a}" ${x !== '' ? `data-x="${esc(x)}"` : ''}>${icon ? I(icon) : ''}${esc(label)}</button>`;
  const pcLink = (label, view) => `<button class="pc-btn" data-a="go" data-x="${view}">${esc(label)}</button>`;
  // filter pills: one row of separate pills, the current one ink
  const pcTabs = (key, opts) => `<div class="pc-tabs" role="tablist">${opts.map(([v, l, n]) => `<button role="tab" aria-selected="${(S.ui[key] || opts[0][0]) === v}" class="${(S.ui[key] || opts[0][0]) === v ? 'on' : ''}" data-a="clUi" data-k="${key}" data-x="${v}">${esc(l)}${n != null ? `<em>${fmt(n)}</em>` : ''}</button>`).join('')}</div>`;
  // 12px pill track: solid = done, the rest stays an open track
  const pcProg = (done, total, tone = 'green', label = 'Progress') => `<div class="pc-prog" role="meter" aria-label="${esc(label)}" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${done}"><span class="pc-track"><i class="t-${tone}" style="width:${pct(done, total)}%"></i></span><b>${fmt(done)}<small>/${fmt(total)}</small></b></div>`;
  function pcSplit(segs, label, note = ''){ // segs: [{l, v, t, open}]; open segments are hatched
    const tot = segs.reduce((a, s) => a + s.v, 0); if(!tot) return '';
    return `<div class="pc-split"><div class="pc-split-bar" role="img" aria-label="${esc(label)}: ${segs.map(s => `${s.l} ${s.v}`).join(', ')}">${segs.filter(s => s.v).map(s => `<i class="t-${s.t}${s.open ? ' h' : ''}" style="flex:${s.v}" title="${esc(s.l)}: ${s.v}"></i>`).join('')}</div>
      <ul class="pc-legend">${segs.map(s => `<li><i class="t-${s.t}${s.open ? ' h' : ''}" aria-hidden="true"></i><span>${esc(s.l)}</span><b>${fmt(s.v)}</b></li>`).join('')}</ul>${note ? `<p class="pc-note">${note}</p>` : ''}</div>`;
  }
  const pcBars = (rows, tone = 'blue') => { const max = Math.max(1, ...rows.map(r => r.v));
    return `<ul class="pc-bars">${rows.map(r => `<li title="${esc(r.l)}: ${esc(String(r.txt ?? r.v))}"><span class="l">${esc(r.l)}</span><span class="pc-track"><i class="t-${r.t || tone}" style="width:${Math.max(3, 100 * r.v / max)}%"></i>${r.open ? `<i class="t-grey h" style="width:${100 * r.open / max}%"></i>` : ''}</span><b>${r.txt ?? fmt(r.v)}</b></li>`).join('')}</ul>`; };
  // one 2px smooth line on a soft plot, dashed grid, a guide and dot on the latest point
  function pcLine(labels, vals, tone = 'blue', unit = ''){
    if(!vals || vals.length < 2) return '';
    const w = 720, h = 236, pl = 46, pr = 14, pt = 14, pb = 30, max = Math.max(...vals) * 1.15 || 1, L = vals.length - 1;
    const X = i => pl + i * (w - pl - pr) / L, Y = v => pt + (h - pt - pb) * (1 - v / max), P = vals.map((v, i) => [X(i), Y(v)]);
    let d = `M${P[0][0]},${P[0][1]}`; for(let i = 1; i <= L; i++){ const m = (P[i - 1][0] + P[i][0]) / 2; d += ` C${m},${P[i - 1][1]} ${m},${P[i][1]} ${P[i][0]},${P[i][1]}`; }
    const grid = [0, .5, 1].map(f => { const y = Y(max * f); return `<line x1="${pl}" x2="${w - pr}" y1="${y}" y2="${y}"/><text x="${pl - 10}" y="${y + 4}" text-anchor="end">${fmt(max * f)}${unit}</text>`; }).join('');
    const step = Math.max(1, Math.ceil(labels.length / 6));
    const xl = labels.map((l, i) => (i % step && i !== L) || (i !== L && L - i < step / 2) ? '' : `<text x="${X(i)}" y="${h - 8}" text-anchor="${i === L ? 'end' : i === 0 ? 'start' : 'middle'}">${esc(l)}</text>`).join('');
    return `<svg class="pc-line t-${tone}" viewBox="0 0 ${w} ${h}" role="img" aria-label="Trend from ${esc(labels[0])} (${fmt(vals[0])}${unit}) to ${esc(labels[L])} (${fmt(vals[L])}${unit})">
      <rect class="plot" x="${pl}" y="${pt}" width="${w - pl - pr}" height="${h - pt - pb}" rx="14"/><g class="grid">${grid}</g>
      <line class="guide" x1="${P[L][0]}" x2="${P[L][0]}" y1="${pt}" y2="${h - pb}"/><path class="ln" d="${d}"/><circle class="dot" cx="${P[L][0]}" cy="${P[L][1]}" r="5.5"/>
      ${P.map(([x, y], i) => `<circle class="hit" cx="${x}" cy="${y}" r="10"><title>${esc(labels[i])}: ${fmt(vals[i])}${unit}</title></circle>`).join('')}<g class="xl">${xl}</g></svg>`;
  }
  // rows: [{t, s (html), tag, act, lead}]
  const pcRows = rows => `<ul class="pc-rows">${rows.map(r => `<li>${r.lead || ''}<div class="pc-row-t"><b title="${esc(r.t)}">${esc(r.t)}</b>${r.s ? `<small>${r.s}</small>` : ''}</div>${r.tag || ''}${r.act || ''}</li>`).join('')}</ul>`;
  const more = (n, shown, key) => n > shown ? `<button class="pc-more" data-a="clMore" data-k="${key}">Show ${plural(n - shown, 'more item')}</button>` : '';

  // ---------------------------------------------------------------- client wording for work, areas and positions
  const AREA = {onpage: 'On-page', checklist: 'On-page', content: 'Content', technical: 'Technical', backlinks: 'Links', linkintel: 'Links', keywords: 'Keywords', social: 'Social', gmb: 'Google Business', ads: 'Ads', creative: 'Content'};
  const areaOf = it => AREA[it.mod] || 'General';
  function clPhase(it){
    const p = phase(it);
    if(p === 'Awaiting approval') return needsClient(it) ? ['Needs your OK', 'pink'] : ['In review', 'blue'];
    return [p, {'Planned': 'grey', 'In progress': 'blue', 'Going live': 'ink', 'Live & verified': 'green'}[p]];
  }
  // the onboarding tasks (index.html) are named for the team; clients see what they get
  const CL_TITLE = {'Crawl the site and build the page inventory': 'Full website health check', 'Keyword research from the SEO team’s parent keywords': 'Keyword research',
    'Competitor analysis — on-page, off-page, technical, content': 'Competitor analysis', 'Set up AI-search prompt tracking from ICP questions': 'Set up AI answer tracking'};
  const workRow = it => { const [s, t] = clPhase(it);
    return {t: CL_TITLE[it.title] || it.title, s: esc(areaOf(it)) + (it.url ? ` · <span class="mono">${esc(it.url)}</span>` : '') + (it.flowState !== 'done' && it.due ? ' · due ' + dShort(it.due) : ''), tag: pcTag(s, t)}; };
  function workSplit(items){
    const c = {}; items.forEach(i => { const [s] = clPhase(i); c[s] = (c[s] || 0) + 1; });
    return pcSplit([{l: 'Live & verified', v: c['Live & verified'] || 0, t: 'green'}, {l: 'Going live', v: c['Going live'] || 0, t: 'ink'}, {l: 'Needs your OK', v: c['Needs your OK'] || 0, t: 'pink'},
      {l: 'In progress', v: (c['In progress'] || 0) + (c['In review'] || 0), t: 'blue'}, {l: 'Planned', v: c['Planned'] || 0, t: 'grey', open: true}], 'Work by stage');
  }
  const posTone = p => !p ? 'grey' : p <= 3 ? 'green' : p <= 10 ? 'blue' : p <= 20 ? 'pink' : 'grey';
  const posTag = p => `<span class="pc-pos t-${posTone(p)}" title="${p ? 'Google position ' + p : 'Not ranking yet'}">${p ? '#' + p : '—'}</span>`;
  const connectBtn = () => pcLink('Connect Google', 'cl_connect');

  // ---------------------------------------------------------------- 90-day plan (team: 90-Day Plan), results only
  function planData(){
    const A = S.ap90; if(!A?.start || typeof apDate !== 'function' || typeof apTasks !== 'function') return null;
    const N = typeof AP_DAYS === 'number' ? AP_DAYS : 90, ti = Math.max(0, Math.min(N - 1, apIdx(A, new Date().toISOString().slice(0, 10))));
    const st = b => { const it = (S.items || []).find(i => i.id === b.item); return it?.flowState === 'done' ? 'pub' : b.item ? 'wri' : 'plan'; };
    const days = Array.from({length: N}, (_, i) => { const d = apDate(A, i); return {i, d, blogs: (A.days?.[d]?.blogs || []).map(b => ({title: b.title, st: st(b)})), tasks: apTasks(A, i)}; });
    const weeks = []; for(let w = 0; w < N; w += 7) weeks.push(days.slice(w, w + 7));
    const blogs = days.flatMap(x => x.blogs), tasks = days.flatMap(x => x.tasks);
    return {A, N, ti, weeks, blogs, tasks, cw: Math.floor(ti / 7), tDone: tasks.filter(t => A.done?.[t.id]).length, end: apDate(A, N - 1)};
  }
  const BST = {pub: ['Published', 'green'], wri: ['Being written', 'blue'], plan: ['Planned', 'grey']};
  const weekBlogs = (P, n) => (P.weeks[n] || []).flatMap(x => x.blogs);
  const weekTasks = (P, n) => (P.weeks[n] || []).flatMap(x => x.tasks);

  // ---------------------------------------------------------------- pages
  function vHome(){
    const D = data(), V = aivRes(), P = planData(), items = D.items, ap = items.filter(needsClient), org = D.org, dv = org ? delta(org.cur, org.prev) : null;
    const open = (S.issues || []).filter(i => ISS_OPEN.includes(i.status)).length, kws = S.keywords || [];
    const lead = org ? `Organic visitors are ${dv >= 0 ? 'up' : 'down'} ${Math.abs(dv)}% over the last ${plural(D.back, 'month')}.` : V ? `AI assistants name you in ${pct(V.named, V.rows.length)}% of the answers we track.` : 'Your results fill in here as data comes in.';
    const attn = ap.length ? `<button class="pc-btn pri" data-a="go" data-x="cl_approvals">${pcDot('pink')}${plural(ap.length, 'item')} ${ap.length === 1 ? 'needs' : 'need'} your approval</button>` : `<span class="pc-calm">${pcDot('green')}Nothing needs your attention right now</span>`;
    const wins = D.done.slice(-5).reverse(), next = items.filter(i => i.flowState !== 'done').slice(0, 5);
    const wk = P ? weekBlogs(P, P.cw) : [];
    return `${pcHead('Overview', lead, attn)}
    ${pcStats([
      pcStat({tone: 'blue', icon: 'up', label: 'Monthly<br>visitors', value: org ? fmt(org.cur) : '—', sup: pcDelta(dv), note: org ? `from Google · was ${fmt(org.prev)}` : 'Connect Google to see visitors', view: org ? 'cl_growth' : 'cl_connect', pill: org ? 'Search' : 'Connect'}),
      pcStat({tone: 'green', icon: 'target', label: 'Keywords<br>on page 1', value: D.t10 ? fmt(D.t10.cur) : fmt(kws.filter(k => k.pos && k.pos <= 10).length), sup: D.t10 ? pcDelta(delta(D.t10.cur, D.t10.prev)) : '', note: `of ${plural(D.R ? D.R.list.length : kws.length, 'keyword')} we track`, view: 'cl_growth', pill: 'Keywords'}),
      pcStat({tone: 'ink', icon: 'bot', label: 'AI<br>visibility', value: V ? V.score : '—', sup: V ? '/100' : '', note: V ? `${V.band[1]} · ${plural(V.qs.length, 'question')} tracked` : 'Tracking starts soon', view: 'cl_ai', pill: 'Details'}),
      pcStat({tone: 'green', icon: 'pulse', label: 'Site<br>health', value: D.health ?? '—', sup: D.health != null ? '/100' : '', note: D.health != null ? `${ovHealth(D.health)[0]} · ${plural(open, 'issue')} open` : 'Appears after the first check', view: 'cl_health', pill: 'Site health'}),
    ])}
    ${pcGrid('g-2-1',
      pcCard('Organic visitors', org ? pcLine(D.R.labels.slice(-12).map(l => String(l).slice(0, 3)), D.R.organic.slice(-12), 'blue') : pcEmpty('chart', 'Your visitors from Google appear here once Search Console is connected.', connectBtn()), {view: org ? 'cl_growth' : '', meta: org ? '<span class="pc-meta">Last 12 months</span>' : ''}),
      pcCard('Where you rank', D.R ? pcSplit(kwSegs(D.R).map((s, i) => ({...s, open: i === 3})), 'Keyword positions', `${fmt(D.t10.cur)} of ${fmt(D.R.list.length)} on page 1`) : kws.length ? pcEmpty('target', `We track ${plural(kws.length, 'keyword')} for you. Positions appear once rankings are measured.`) : pcEmpty('target', 'Keyword positions appear once rankings are tracked.'), {view: 'cl_growth'}))}
    ${pcGrid('g-3',
      pcCard('Work', items.length ? `${pcProg(D.done.length, items.length, 'green', 'Work delivered')}<p class="pc-note">${pct(D.done.length, items.length)}% delivered and verified</p>${workSplit(items)}` : pcEmpty('clipboard', 'Work appears here once it is planned.'), {view: 'cl_work'}),
      pcCard('This week', P ? (wk.length ? pcRows(wk.slice(0, 4).map(b => ({t: b.title, tag: pcTag(...BST[b.st])}))) + (wk.length > 4 ? `<p class="pc-note">+ ${plural(wk.length - 4, 'more article')}</p>` : '') : pcEmpty('cal', `No articles this week. ${plural(weekTasks(P, P.cw).length, 'growth task')} planned.`)) : pcEmpty('cal', 'Your roadmap appears here once it is planned.'), {view: 'cl_plan', meta: P ? `<span class="pc-meta">Week ${P.cw + 1} of ${P.weeks.length}</span>` : ''}),
      pcCard('AI assistants', V ? pcBars(V.engines.map(x => ({l: engName(x.e), v: pct(x.named, x.n), txt: pct(x.named, x.n) + '%', t: 'green'}))) + '<p class="pc-note">Share of answers that name you</p>' : pcEmpty('bot', 'AI answer tracking starts soon.'), {view: 'cl_ai'}))}
    ${pcGrid('g-1-1',
      pcCard(wins.length ? 'Recent wins' : 'What we’re working on', (wins.length ? wins : next).length ? pcRows((wins.length ? wins : next).map(workRow)) : pcEmpty('check', 'Nothing in progress right now.'), {view: 'cl_work'}),
      pcCard('Top keywords', D.R ? pcRows(D.R.list.slice().sort((a, b) => (b.traffic || b.vol || 0) - (a.traffic || a.vol || 0)).slice(0, 5).map(k => ({lead: posTag(k.pos), t: k.kw, s: `${fmt(k.vol)} searches a month`}))) : kws.length ? pcRows(kws.slice(0, 5).map(k => ({lead: posTag(k.pos), t: k.kw, s: k.pos ? 'Google position' : 'Not ranking yet'}))) : pcEmpty('target', 'No keywords tracked yet.'), {view: 'cl_growth'}))}`;
  }

  function vPlan(){
    const P = planData();
    if(!P) return pcHead('Roadmap', 'Your 90-day plan: what we publish and improve, week by week.') + pcCard('Roadmap', pcEmpty('cal', 'Your 90-day roadmap appears here once we have planned it.'));
    const pub = P.blogs.filter(b => b.st === 'pub').length, wri = P.blogs.filter(b => b.st === 'wri').length;
    const sel = Math.max(0, Math.min(P.weeks.length - 1, S.ui.clWeek ?? P.cw)), W = P.weeks[sel], B = weekBlogs(P, sel), T = weekTasks(P, sel), tD = T.filter(t => P.A.done?.[t.id]).length;
    const max = Math.max(1, ...P.weeks.map((_, n) => weekBlogs(P, n).length));
    const chart = `<div class="pc-cols" role="group" aria-label="Articles per week">${P.weeks.map((Wk, n) => { const b = weekBlogs(P, n), c = k => b.filter(x => x.st === k).length;
      return `<button class="pc-col ${n === sel ? 'sel' : ''} ${n === P.cw ? 'now' : n < P.cw ? 'past' : ''}" data-a="clWeek" data-x="${n}" aria-pressed="${n === sel}" aria-label="Week ${n + 1}, ${dShort(Wk[0].d)}: ${c('pub')} published, ${c('wri')} being written, ${c('plan')} planned"><span class="stk" style="height:${b.length ? Math.max(6, 100 * b.length / max) : 0}%">${['pub', 'wri', 'plan'].map(k => c(k) ? `<i class="t-${BST[k][1]}${k === 'plan' ? ' h' : ''}" style="flex:${c(k)}"></i>` : '').join('')}</span><span class="lb">W${n + 1}</span></button>`; }).join('')}</div>
      <ul class="pc-legend inline"><li><i class="t-green"></i><span>Published</span></li><li><i class="t-blue"></i><span>Being written</span></li><li><i class="t-grey h"></i><span>Planned</span></li><li><i class="t-ink ring"></i><span>This week</span></li></ul>`;
    return `${pcHead('Roadmap', `Day ${P.ti + 1} of ${P.N} · ${dShort(P.A.start)} to ${dShort(P.end)}`)}
    ${pcStats([
      pcStat({tone: 'ink', icon: 'file', label: 'Articles<br>planned', value: fmt(P.blogs.length), note: 'over the 90 days'}),
      pcStat({tone: 'green', icon: 'check', label: 'Articles<br>published', value: fmt(pub), sup: `${pct(pub, P.blogs.length)}%`, note: 'live on your site', extra: pcProg(pub, P.blogs.length, 'green', 'Articles published')}),
      pcStat({tone: 'blue', icon: 'pen', label: 'Being<br>written', value: fmt(wri), note: 'in writing or review'}),
      pcStat({tone: 'green', icon: 'wrench', label: 'Growth tasks<br>done', value: fmt(P.tDone), sup: `/${fmt(P.tasks.length)}`, note: 'site, links and research', extra: pcProg(P.tDone, P.tasks.length, 'green', 'Growth tasks done')}),
    ])}
    ${pcCard('Plan timeline', `<div class="pc-daybar" role="meter" aria-label="Plan progress" aria-valuemin="1" aria-valuemax="${P.N}" aria-valuenow="${P.ti + 1}"><span class="pc-track"><i class="t-ink" style="width:${pct(P.ti + 1, P.N)}%"></i></span><small>Day ${P.ti + 1} of ${P.N}</small></div>${chart}`, {meta: '<span class="pc-meta">Select a week to see its articles</span>'})}
    ${pcCard(`Week ${sel + 1} · ${dShort(W[0].d)} – ${dShort(W[W.length - 1].d)}${sel === P.cw ? ' · this week' : ''}`, (B.length ? pcRows(B.slice(0, S.ui.clWkN || 10).map(b => ({t: b.title, tag: pcTag(...BST[b.st])}))) + more(B.length, S.ui.clWkN || 10, 'clWkN') : pcEmpty('cal', 'No articles planned this week.'))
      + (T.length ? `<div class="pc-subline">${I('wrench')}<span>${plural(T.length, 'growth task')} this week</span>${pcProg(tD, T.length, 'green', 'Growth tasks done this week')}</div>` : ''),
      {meta: `<div class="pc-step">${sel > 0 ? `<button class="pc-ic-btn" data-a="clWeek" data-x="${sel - 1}" aria-label="Previous week">‹</button>` : ''}${sel < P.weeks.length - 1 ? `<button class="pc-ic-btn" data-a="clWeek" data-x="${sel + 1}" aria-label="Next week">›</button>` : ''}</div>`})}`;
  }

  function vAi(){
    const V = aivRes();
    if(!V) return pcHead('AI visibility', 'When people ask AI assistants for advice, are you part of the answer?') + pcCard('AI visibility', pcEmpty('bot', 'We haven’t started tracking AI answers for you yet. Once we do, you’ll see how often AI assistants name and quote you.'));
    const E = V.engines.map(x => x.e), f = S.ui.clAiF || 'all', our = V.our;
    const isNamed = x => x.rows.some(r => r.mentioned.includes(our));
    const qs = V.qs.filter(x => f === 'all' || (f === 'named') === isNamed(x)), namedQ = V.qs.filter(isNamed).length;
    const cell = r => !r ? '<span class="pc-res t-none" title="Not checked">—</span>'
      : r.mentioned.includes(our) ? `<span class="pc-res t-green" title="Named${r.rank?.[our] ? ', position ' + r.rank[our] : ''}">${r.rank?.[our] ? '#' + r.rank[our] : 'Named'}</span>`
      : (r.citedBrands || []).includes(our) ? '<span class="pc-res t-blue" title="Your page is quoted">Quoted</span>'
      : r.mentioned.length ? `<span class="pc-res t-grey" title="Named instead: ${esc(r.mentioned.slice(0, 3).join(', '))}">Other</span>` : '<span class="pc-res t-none" title="No business named">—</span>';
    return `${pcHead('AI visibility', 'When people ask AI assistants for advice, are you part of the answer?')}
    ${pcStats([
      pcStat({tone: 'ink', icon: 'bot', label: 'Visibility<br>score', value: V.score, sup: '/100', note: `${V.band[1]} · ${esc(V.band[2])}`}),
      pcStat({tone: 'green', icon: 'check', label: 'Answers that<br>name you', value: `${pct(V.named, V.rows.length)}%`, note: `${fmt(V.named)} of ${plural(V.rows.length, 'answer')}`, extra: pcProg(V.named, V.rows.length, 'green', 'Answers that name you')}),
      pcStat({tone: 'blue', icon: 'link', label: 'Times your<br>site is quoted', value: fmt(V.cited), note: `across ${plural(V.pages.length, 'page')}`}),
      pcStat({tone: 'ink', icon: 'message', label: 'Questions<br>tracked', value: fmt(V.qs.length), note: `on ${plural(E.length, 'AI assistant')}`}),
    ])}
    ${pcGrid('g-2-1',
      pcCard('Score over time', V.hist.length > 1 ? pcLine(V.hist.map(h => h.m), V.hist.map(h => h.v), 'green') : pcEmpty('chart', 'The trend appears after the next check.')),
      pcCard('By AI assistant', pcBars(V.engines.map(x => ({l: engName(x.e), v: pct(x.named, x.n), txt: `${x.named}/${x.n}`, t: 'green'}))) + '<p class="pc-note">Answers that name you, per assistant</p>'))}
    ${pcGrid('g-1-1',
      pcCard('Your pages AI quotes', V.pages.length ? pcBars(V.pages, 'blue') : pcEmpty('file', 'No page of yours is quoted yet.')),
      pcCard('Named instead of you', V.rivals.length ? pcBars(V.rivals, 'grey') : pcEmpty('check', 'No other business is named in your place.')))}
    ${pcCard('Questions we track', `${pcTabs('clAiF', [['all', 'All', V.qs.length], ['named', 'Named', namedQ], ['not', 'Not named yet', V.qs.length - namedQ]])}
      ${qs.length ? `<div class="pc-table" role="table" style="--cols:${E.length}"><div class="pc-tr th" role="row"><span role="columnheader">Question</span>${E.map(e => `<span role="columnheader">${esc(engName(e))}</span>`).join('')}</div>${qs.slice(0, S.ui.clAiN || 12).map(x => `<div class="pc-tr" role="row"><span role="cell">${esc(x.q)}</span>${E.map(e => `<span role="cell">${cell(x.rows.find(r => r.prov === e))}</span>`).join('')}</div>`).join('')}</div>${more(qs.length, S.ui.clAiN || 12, 'clAiN')}` : pcEmpty('check', 'No questions in this view.')}
      <ul class="pc-legend inline"><li><span class="pc-res t-green">#1</span><span>Named, at that position</span></li><li><span class="pc-res t-blue">Quoted</span><span>Your page quoted</span></li><li><span class="pc-res t-grey">Other</span><span>Another business named</span></li></ul>`)}`;
  }

  function vGrowth(){
    const D = data(), R = D.R, K = S.keywords || [];
    const kwTable = list => `<div class="pc-table kw" role="table"><div class="pc-tr th" role="row"><span role="columnheader">Keyword</span><span role="columnheader">Position</span><span role="columnheader">Searches / month</span><span role="columnheader">Page</span></div>${list.map(k => `<div class="pc-tr" role="row"><span role="cell"><b>${esc(k.kw)}</b></span><span role="cell">${posTag(k.pos)}</span><span role="cell">${k.vol ? fmt(k.vol) : '—'}</span><span role="cell" class="mono">${esc(k.url || '—')}</span></div>`).join('')}</div>`;
    if(!R) return `${pcHead('Search', 'How people find you on Google: visitors, keyword positions and your best pages.')}
      ${pcCard('Visitors and rankings', pcEmpty('chart', 'Your visitors and Google positions appear here once Search Console is connected.', connectBtn()))}
      ${K.length ? pcCard(`Keywords we’re growing`, pcRows(K.map(k => ({lead: posTag(k.pos), t: k.kw, s: k.pos ? 'Google position ' + k.pos : 'Positions appear once Google data is connected'}))), {meta: `<span class="pc-meta">${plural(K.length, 'keyword')}</span>`}) : ''}`;
    const n = R.labels.length, dist = R.dist, top3 = dist.top3[n - 1], almost = R.list.filter(k => k.pos > 10 && k.pos <= 20).length;
    const months = R.labels.slice(-12), stack = months.map((m, j) => { const i = n - months.length + j; return {m, a: dist.top3[i] || 0, b: dist.p4_10[i] || 0, c: dist.p11_20[i] || 0}; });
    const smax = Math.max(1, ...stack.map(s => s.a + s.b + s.c)), pages = S.pages.filter(p => p.gsc?.clk).sort((a, b) => b.gsc.clk - a.gsc.clk).slice(0, 8);
    const list = R.list.slice().sort((a, b) => (b.traffic || b.vol || 0) - (a.traffic || a.vol || 0)), N = S.ui.clKwN || 15;
    return `${pcHead('Search', 'How people find you on Google: visitors, keyword positions and your best pages.')}
    ${pcStats([
      pcStat({tone: 'blue', icon: 'up', label: 'Monthly<br>visitors', value: fmt(D.org.cur), sup: pcDelta(delta(D.org.cur, D.org.prev)), note: `vs ${plural(D.back, 'month')} ago`}),
      pcStat({tone: 'green', icon: 'target', label: 'Keywords<br>on page 1', value: fmt(D.t10.cur), sup: pcDelta(delta(D.t10.cur, D.t10.prev)), note: `of ${plural(R.list.length, 'keyword')}`}),
      pcStat({tone: 'green', icon: 'flag', label: 'Keywords<br>in the top 3', value: fmt(top3), sup: pcDelta(delta(top3, dist.top3[n - 1 - D.back])), note: 'the most clicked spots'}),
      pcStat({tone: 'pink', icon: 'zap', label: 'Almost on<br>page 1', value: fmt(almost), note: 'positions 11–20, our next wins'}),
    ])}
    ${pcGrid('g-2-1',
      pcCard('Organic visitors', pcLine(months.map(l => String(l).slice(0, 3)), R.organic.slice(-12), 'blue'), {meta: '<span class="pc-meta">Last 12 months</span>'}),
      pcCard('Where you rank', pcSplit(kwSegs(R).map((s, i) => ({...s, open: i === 3})), 'Keyword positions', `${fmt(R.list.length)} keywords tracked`)))}
    ${pcGrid('g-1-1',
      pcCard('Page 1 keywords by month', `<div class="pc-cols static" role="img" aria-label="Keywords on page 1 by month">${stack.map(s => `<div class="pc-col" title="${esc(s.m)}: top 3 ${s.a}, 4–10 ${s.b}, 11–20 ${s.c}"><span class="stk" style="height:${100 * (s.a + s.b + s.c) / smax}%">${s.c ? `<i class="t-pink" style="flex:${s.c}"></i>` : ''}${s.b ? `<i class="t-blue" style="flex:${s.b}"></i>` : ''}${s.a ? `<i class="t-green" style="flex:${s.a}"></i>` : ''}</span><span class="lb">${esc(String(s.m).slice(0, 3))}</span></div>`).join('')}</div>
        <ul class="pc-legend inline"><li><i class="t-green"></i><span>Top 3</span></li><li><i class="t-blue"></i><span>4–10</span></li><li><i class="t-pink"></i><span>11–20</span></li></ul>`),
      pcCard('Pages bringing visitors', pages.length ? pcBars(pages.map(p => ({l: p.url, v: p.gsc.clk, txt: fmt(p.gsc.clk)})), 'blue') + '<p class="pc-note">Clicks from Google, last 28 days</p>' : pcEmpty('file', 'Page data appears once Search Console is connected.', connectBtn())))}
    ${pcCard('Keywords', kwTable(list.slice(0, N)) + more(list.length, N, 'clKwN'), {meta: `<span class="pc-meta">${plural(list.length, 'keyword')}</span>`})}`;
  }

  const ISS_OPEN = ['new', 'open', 'solving', 'tasks'];
  const issSt = i => i.status === 'fixed' ? ['Fixed', 'green'] : ['solving', 'tasks'].includes(i.status) ? ['Being fixed', 'blue'] : ['Found', 'grey'];
  function vHealth(){
    const D = data(), L = S.issues || [], open = L.filter(i => ISS_OPEN.includes(i.status)), fixed = L.filter(i => i.status === 'fixed'), fixing = open.filter(i => ['solving', 'tasks'].includes(i.status));
    const cat = c => (typeof ISSUE_CATS !== 'undefined' && ISSUE_CATS[c]?.n) || 'Other';
    const types = {}; open.forEach(i => { types[cat(i.cat)] = (types[cat(i.cat)] || 0) + 1; });
    const T = Object.entries(types).sort((a, b) => b[1] - a[1]).map(([l, v]) => ({l, v}));
    const checked = S.pages.map(p => p.fetched).filter(Boolean).sort().pop();
    const f = S.ui.clIssF || 'open', list = (f === 'open' ? open : f === 'fixed' ? fixed : L).slice().sort((a, b) => (a.sev || 'P9').localeCompare(b.sev || 'P9')), N = S.ui.clIssN || 10;
    const prio = {P1: 'High priority', P2: 'Medium priority', P3: 'Low priority'};
    const pg = S.pages.map(p => ({p, s: typeof pageScore === 'function' ? pageScore(p) : null})).sort((a, b) => (a.s ?? 0) - (b.s ?? 0));
    const yes = (ok, t) => `<span class="pc-yn ${ok ? 'y' : 'n'}" title="${t}: ${ok ? 'yes' : 'no'}">${ok ? '✓' : '✕'}<span class="sr">${ok ? 'Yes' : 'No'}</span></span>`;
    return `${pcHead('Site health', 'How healthy your website is for Google and AI search: what we found and what is fixed.')}
    ${pcStats([
      pcStat({tone: 'green', icon: 'pulse', label: 'Site<br>health', value: D.health ?? '—', sup: D.health != null ? '/100' : '', note: D.health != null ? ovHealth(D.health)[0] : 'Appears after the first check', extra: D.health != null ? pcProg(D.health, 100, 'green', 'Site health') : ''}),
      pcStat({tone: 'ink', icon: 'file', label: 'Pages<br>checked', value: fmt(S.pages.length), note: checked ? 'last checked ' + dShort(checked) : 'not checked yet'}),
      pcStat({tone: 'blue', icon: 'wrench', label: 'Open<br>issues', value: fmt(open.length), note: `${fmt(fixing.length)} being fixed now`}),
      pcStat({tone: 'green', icon: 'check', label: 'Issues<br>fixed', value: fmt(fixed.length), note: 'confirmed on your live site'}),
    ])}
    ${pcGrid('g-1-2',
      pcCard('Open issues by type', T.length ? pcBars(T, 'blue') : pcEmpty('check', 'No open issues right now.')),
      pcCard('Issues', `${pcTabs('clIssF', [['open', 'Open', open.length], ['fixed', 'Fixed', fixed.length], ['all', 'All', L.length]])}
        ${list.length ? pcRows(list.slice(0, N).map(i => { const [s, t] = issSt(i); return {t: i.title, s: `${esc(cat(i.cat))}${prio[i.sev] ? ' · ' + prio[i.sev] : ''}${i.first ? ' · found ' + dShort(i.first) : ''}`, tag: pcTag(s, t)}; })) + more(list.length, N, 'clIssN') : pcEmpty('check', f === 'fixed' ? 'Fixed issues will be listed here.' : 'Nothing to fix right now.')}`))}
    ${pcCard('Your pages', pg.length ? `<div class="pc-table pages" role="table"><div class="pc-tr th" role="row"><span role="columnheader">Page</span><span role="columnheader">Health</span><span role="columnheader">Loads</span><span role="columnheader">Indexable</span><span role="columnheader">Description</span><span role="columnheader">Image text</span></div>${pg.map(({p, s}) => `<div class="pc-tr" role="row"><span role="cell" class="mono" title="${esc(p.url || p.full || '/')}">${esc(p.url || p.full || '/')}</span><span role="cell"><b class="pc-score t-${s == null ? 'grey' : s >= 80 ? 'green' : s >= 60 ? 'blue' : 'pink'}">${s ?? '—'}</b></span><span role="cell">${yes(!p.code || p.code < 400, 'Page loads')}</span><span role="cell">${yes(!p.noindex, 'Google can index it')}</span><span role="cell">${yes(!!p.desc, 'Has a description')}</span><span role="cell">${p.altMissing ? `<span class="pc-yn n" title="${p.altMissing} images without alt text">${p.altMissing} missing</span>` : yes(true, 'Every image described')}</span></div>`).join('')}</div>` : pcEmpty('file', 'Your pages appear here after the first check.'), {meta: `<span class="pc-meta">${plural(pg.length, 'page')}</span>`})}`;
  }

  // Blog posts (team: Blog studio): title, status, date and link. No SEO scores, prompts or image settings.
  async function clPosts(){
    const {blogs = []} = await clApi('/api/blogs');
    return (await Promise.all(blogs.map(b => clApi(`/api/blogs/${encodeURIComponent(b.id)}/posts`).then(j => j.posts || [], () => [])))).flat();
  }
  const postSt = p => p.live ? ['Published', 'green'] : p.status === 'published' ? ['Scheduled', 'blue'] : ['In review', 'blue'];
  function vContent(){
    const D = data(), content = D.items.filter(i => i.mod === 'content' || /content|article|blog/.test(i.kind || ''));
    const posts = clLoad('posts', clPosts) || [], live = posts.filter(p => p.live), cDone = content.filter(i => i.flowState === 'done').length;
    const doms = new Set(D.live.map(b => b.domain)).size, avgDr = D.live.length ? D.live.reduce((a, b) => a + (b.dr || 0), 0) / D.live.length : null;
    const N = S.ui.clCtN || 10;
    return `${pcHead('Content', 'Articles we write and publish for you, and the websites now linking to you.')}
    ${pcStats([
      pcStat({tone: 'green', icon: 'check', label: 'Articles<br>published', value: fmt(live.length + cDone), note: 'live on your site'}),
      pcStat({tone: 'blue', icon: 'pen', label: 'Articles<br>in progress', value: fmt(posts.length - live.length + content.length - cDone), note: 'being written or reviewed'}),
      pcStat({tone: 'blue', icon: 'link', label: 'Websites<br>linking to you', value: fmt(doms), note: plural(D.live.length, 'live link')}),
      pcStat({tone: 'ink', icon: 'gem', label: 'Average link<br>authority', value: avgDr != null ? fmt(avgDr) : '—', sup: avgDr != null ? '/100' : '', note: 'domain rating of linking sites'}),
    ])}
    ${posts.length ? pcCard('Blog posts', pcRows(posts.map(p => { const [s, t] = postSt(p); return {t: p.title || 'Untitled', s: dShort(p.publish_at || p.published_at || p.created_at), tag: pcTag(s, t), act: p.live && /^https?:/.test(p.url || '') ? `<a class="pc-go" href="${esc(p.url)}" target="_blank" rel="noopener" aria-label="Read ${esc(p.title || 'post')}" title="Read">${ARROW}</a>` : ''}; })), {meta: `<span class="pc-meta">${fmt(live.length)} live</span>`}) : ''}
    ${pcGrid('g-1-1',
      pcCard('Content work', content.length ? pcRows(content.slice(0, N).map(workRow)) + more(content.length, N, 'clCtN') : pcEmpty('pen', 'New articles will be listed here.')),
      pcCard('Websites linking to you', D.live.length ? pcRows(D.live.slice().sort((a, b) => (b.dr || 0) - (a.dr || 0)).map(b => ({lead: `<span class="pc-dr" title="Domain rating">${b.dr ?? '—'}</span>`, t: b.domain, s: `${esc(b.type || 'Link')} · to <span class="mono">${esc(b.target || '/')}</span>${b.published ? ' · ' + esc(b.published) : ''}`}))) : pcEmpty('link', 'New links are listed here as they go live.')))}`;
  }

  function vWork(){
    const D = data(), items = D.items, f = S.ui.clWorkF || 'all', N = S.ui.clWorkN || 15;
    const is = (i, k) => k === 'done' ? i.flowState === 'done' : k === 'you' ? needsClient(i) : k === 'doing' ? i.flowState !== 'done' && !needsClient(i) : true;
    const cnt = k => items.filter(i => is(i, k)).length, list = items.filter(i => is(i, f)).sort((a, b) => (a.flowState === 'done') - (b.flowState === 'done') || String(a.due || '9').localeCompare(String(b.due || '9')));
    const areas = {}; items.forEach(i => { const a = areaOf(i); areas[a] = areas[a] || {t: 0, d: 0}; areas[a].t++; if(i.flowState === 'done') areas[a].d++; });
    const ph = k => items.filter(i => clPhase(i)[0] === k).length, moving = ph('In progress') + ph('In review');
    return `${pcHead('Work', 'Everything we are doing on your website, and where each piece stands.')}
    ${pcStats([
      pcStat({tone: 'green', icon: 'check', label: 'Delivered<br>and verified', value: fmt(cnt('done')), sup: `/${fmt(items.length)}`, note: `${pct(cnt('done'), items.length)}% of planned work`, extra: pcProg(cnt('done'), items.length, 'green', 'Work delivered')}),
      pcStat({tone: 'blue', icon: 'loader', label: 'In<br>progress', value: fmt(moving), note: ph('Planned') ? `${fmt(ph('Planned'))} more planned next` : 'being worked on now'}),
      pcStat({tone: 'ink', icon: 'send', label: 'Going<br>live', value: fmt(ph('Going live')), note: 'approved, being published'}),
      pcStat({tone: 'pink', icon: 'flag', label: 'Needs<br>your OK', value: fmt(cnt('you')), note: cnt('you') ? 'waiting for your approval' : 'nothing waiting', view: cnt('you') ? 'cl_approvals' : '', pill: 'Review'}),
    ])}
    ${pcGrid('g-1-1',
      pcCard('Pipeline', items.length ? workSplit(items) : pcEmpty('clipboard', 'Work appears here once it is planned.')),
      pcCard('By area', Object.keys(areas).length ? pcBars(Object.entries(areas).sort((a, b) => b[1].t - a[1].t).map(([l, v]) => ({l, v: v.d, open: v.t - v.d, txt: `${v.d}/${v.t}`, t: 'green'}))) + '<ul class="pc-legend inline"><li><i class="t-green"></i><span>Done</span></li><li><i class="t-grey h"></i><span>Open</span></li></ul>' : pcEmpty('clipboard', 'Work appears here once it is planned.')))}
    ${pcCard('All work', `${pcTabs('clWorkF', [['all', 'All', items.length], ['doing', 'Open', cnt('doing')], ['you', 'Needs you', cnt('you')], ['done', 'Done', cnt('done')]])}
      ${list.length ? pcRows(list.slice(0, N).map(workRow)) + more(list.length, N, 'clWorkN') : pcEmpty('check', 'Nothing in this view.')}`)}`;
  }

  function vApprovals(){
    const list = (S.items || []).filter(needsClient), log = (S.clientLog || []).slice(0, 8);
    const txt = v => v == null ? '' : typeof v === 'string' ? v : (v.text || v.value || JSON.stringify(v));
    const item = i => `<section class="pc-card pc-approve" aria-labelledby="ap_${i.id}"><header><div><span class="pc-meta">${esc(areaOf(i))}${i.due ? ' · due ' + dShort(i.due) : ''}</span><h2 id="ap_${i.id}">${esc(CL_TITLE[i.title] || i.title)}</h2>${i.url ? `<span class="mono pc-url">${esc(i.url)}</span>` : ''}</div>${pcTag('Needs your OK', 'pink')}</header>
      ${i.before || i.after ? `<div class="pc-ba"><div><span>Now</span><p>${esc(txt(i.before).slice(0, 900)) || '—'}</p></div><div class="after"><span>Proposed</span><p>${esc(txt(i.after).slice(0, 900)) || '—'}</p></div></div>` : ''}
      <label class="pc-field"><span>Note for our team <em>(needed if you ask for changes)</em></span><textarea id="cln_${i.id}" rows="2" placeholder="Anything we should know"></textarea></label>
      <div class="pc-actions"><button class="pc-btn pri" data-a="clApprove" data-id="${i.id}">${I('check')}Approve</button><button class="pc-btn" data-a="clApprove" data-id="${i.id}" data-k="no">Ask for changes</button></div></section>`;
    return `${pcHead('Approvals', list.length ? `${plural(list.length, 'change')} ${list.length === 1 ? 'needs' : 'need'} your OK before we publish ${list.length === 1 ? 'it' : 'them'}.` : 'Changes that need your OK before we publish them on your website.')}
    ${list.length ? `<div class="pc-stack">${list.map(item).join('')}</div>` : pcCard('All clear', pcEmpty('check', 'Nothing is waiting for your approval. We’ll let you know when something is ready.'))}
    ${log.length ? pcCard('Your recent decisions', pcRows(log.map(l => ({t: l.title, s: `${dShort(l.at)}${l.note ? ' · “' + esc(l.note.slice(0, 120)) + '”' : ''}`, tag: pcTag(l.k === 'no' ? 'Changes asked' : 'Approved', l.k === 'no' ? 'blue' : 'green')})))) : ''}`;
  }

  function highlights(D, V, P){
    const out = [], fixed = (S.issues || []).filter(i => i.status === 'fixed').length;
    if(D.org){ const d = delta(D.org.cur, D.org.prev); out.push(`Organic visitors ${d >= 0 ? 'grew' : 'fell'} ${Math.abs(d)}% over the last ${plural(D.back, 'month')}, to ${fmt(D.org.cur)} a month.`); }
    if(D.t10) out.push(`${plural(D.t10.cur, 'keyword')} now rank${D.t10.cur === 1 ? 's' : ''} on page 1 of Google.`);
    const almost = D.R ? D.R.list.filter(k => k.pos > 10 && k.pos <= 20).length : 0; if(almost) out.push(`${plural(almost, 'keyword')} sit just off page 1, in positions 11–20.`);
    if(V) out.push(`Your AI visibility score is ${V.score}/100 (${V.band[1]}). AI assistants named you in ${fmt(V.named)} of ${plural(V.rows.length, 'answer')}.`);
    if(D.done.length) out.push(`${plural(D.done.length, 'piece')} of work ${D.done.length === 1 ? 'is' : 'are'} live and verified on your site.`);
    const open = (S.issues || []).filter(i => ISS_OPEN.includes(i.status)).length;
    if(D.health != null) out.push(`Site health is ${D.health}/100 (${ovHealth(D.health)[0].toLowerCase()}), with ${plural(open, 'issue')} open${fixed ? ` and ${fmt(fixed)} fixed` : ''}.`);
    if(V?.pages.length) out.push(`AI assistants quote ${plural(V.pages.length, 'page')} of your site, most often ${V.pages[0].l}.`);
    const moving = D.items.length - D.done.length; if(moving) out.push(`${plural(moving, 'piece')} of work ${moving === 1 ? 'is' : 'are'} under way.`);
    if(P){ const pub = P.blogs.filter(b => b.st === 'pub').length; out.push(`${fmt(pub)} of ${plural(P.blogs.length, 'planned article')} published so far.`); }
    return out;
  }
  function vReports(){
    const D = data(), V = aivRes(), P = planData(), ins = highlights(D, V, P);
    return `${pcHead('Reports', `Your summary as of ${new Date().toLocaleDateString('en-IN', {day: 'numeric', month: 'long', year: 'numeric'})}. Download it as a PDF to share with your team.`, `<button class="pc-btn pri" data-a="clPrint">${I('download')}Download PDF</button>`)}
    ${pcStats([
      pcStat({tone: 'blue', icon: 'up', label: 'Monthly<br>visitors', value: D.org ? fmt(D.org.cur) : '—', sup: D.org ? pcDelta(delta(D.org.cur, D.org.prev)) : '', note: D.org ? `vs ${plural(D.back, 'month')} ago` : 'Google not connected'}),
      pcStat({tone: 'green', icon: 'target', label: 'Keywords<br>on page 1', value: D.t10 ? fmt(D.t10.cur) : '—', sup: D.t10 ? pcDelta(delta(D.t10.cur, D.t10.prev)) : '', note: D.R ? `of ${plural(D.R.list.length, 'keyword')}` : 'Rankings not measured yet'}),
      pcStat({tone: 'ink', icon: 'bot', label: 'AI<br>visibility', value: V ? V.score : '—', sup: V ? '/100' : '', note: V ? V.band[1] : 'Tracking starts soon'}),
      pcStat({tone: 'green', icon: 'check', label: 'Work<br>delivered', value: fmt(D.done.length), sup: `/${fmt(D.items.length)}`, note: 'live and verified'}),
    ])}
    ${pcCard('Highlights', ins.length ? `<ul class="pc-ins">${ins.map(x => `<li>${pcDot('ink')}<span>${esc(x)}</span></li>`).join('')}</ul>` : pcEmpty('file', 'Your first summary appears here once results come in.'))}
`;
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
    if(!clBase()) return pcHead('Connections', 'Connect your own accounts so your reports show your real numbers.') + pcCard('Connections', pcEmpty('plug', 'Connections open once your portal is online.'));
    const keys = clLoad('keys', () => clApi('/api/keys/status')), g = clLoad('google', () => clApi('/api/google/status')), have = keys?.project || {};
    const gOn = !!(g && g.connected && (g.gsc || g.ga4));
    const status = (on, wait) => wait ? pcTag('Checking…', 'grey') : pcTag(on ? 'Connected' : 'Not connected', on ? 'green' : 'grey');
    const logo = name => `<span class="pc-logo-sm" aria-hidden="true">${esc(name[0])}</span>`;
    const google = `<section class="pc-card pc-tool"><header>${logo('Google')}<div><h2>Google Search Console & Analytics</h2><p>Your visitors, clicks and Google positions, from your own Google account. Read-only.</p></div>${status(gOn, g === null)}</header>
      ${g?.connected ? `<p class="pc-tool-line">Signed in as <b>${esc(g.email || 'your Google account')}</b>${g.gsc ? ' · Search Console ✓' : ` · no Search Console property found for <span class="mono">${esc(S.project.domain || 'your site')}</span>`}${g.ga4 ? ' · Analytics ✓' : ''}</p>` : ''}
      <div class="pc-actions">${g && g.setup === false ? '<p class="pc-tool-line">Google sign-in isn’t switched on yet. Ask your account manager.</p>' : `<button class="pc-btn ${g?.connected ? '' : 'pri'}" data-a="clGoogle" ${g === null ? 'disabled' : ''}>${g?.connected ? 'Reconnect' : 'Connect with Google'}</button>${g?.connected ? `<button class="pc-btn ghost" data-a="clGoogleOff">Disconnect</button>` : ''}`}</div></section>`;
    const tool = ([id, name, what, fields]) => { const on = fields.every(([k]) => have[k]), open = S.ui.clTool === id;
      return `<section class="pc-card pc-tool ${open ? 'open' : ''}"><header>${logo(name)}<div><h2>${esc(name)}</h2><p>${esc(what)}</p></div>${status(on, keys === null)}</header>
        ${on && !open ? `<p class="pc-tool-line">Saved key ends in <span class="mono">${esc(String(have[fields[fields.length - 1][0]]).replace(/^…/, ''))}</span></p>` : ''}
        ${open ? `<form class="pc-form" data-tool="${id}" onsubmit="return false">${fields.map(([k, l, t]) => `<label class="pc-field"><span>${esc(l)}</span><input type="${t || 'password'}" id="clk_${k}" autocomplete="off" spellcheck="false" ${on ? 'placeholder="Saved · type a new value to replace it"' : 'required'}></label>`).join('')}</form>` : ''}
        <div class="pc-actions">${open ? `<button class="pc-btn pri" data-a="clKeySave" data-x="${id}">Save & check</button><button class="pc-btn ghost" data-a="clTool" data-x="">Cancel</button>`
          : `<button class="pc-btn" data-a="clTool" data-x="${id}" ${keys === null ? 'disabled' : ''}>${on ? 'Replace key' : 'Connect'}</button>${on ? `<button class="pc-btn ghost" data-a="clKeyOff" data-x="${id}">Disconnect</button>` : ''}`}</div></section>`; };
    const n = CL_TOOLS.filter(([, , , fs]) => fs.every(([k]) => have[k])).length + (gOn ? 1 : 0);
    return `${pcHead('Connections', 'Connect your own accounts so your reports show your real numbers. You can disconnect any time.', `<span class="pc-calm">${pcDot(n ? 'green' : 'grey')}${n} of ${CL_TOOLS.length + 1} connected</span>`)}
    ${keys === false ? `<div class="pc-banner">${I('alert')}<span>We couldn’t load your connections. Check your internet connection and try again.</span>${pcBtn('Try again', 'clRetry')}</div>` : ''}
    <div class="pc-tools">${google}${CL_TOOLS.map(tool).join('')}</div>
    <p class="pc-foot">${I('key')}Keys are stored for your project only and are never shown again after saving.</p>`;
  }

  // ---------------------------------------------------------------- business profile: the client fills in their info
  // Writes the same project profile and brand facts the team uses; AI-fill sources and confidence stay out.
  const PROF = [
    ['About your business', 'What you sell and why people pick you.', [['desc', 'What you do', 'A few sentences about your business', 3, 1], ['services', 'Products & services', 'One per line', 4], ['usp', 'Why customers choose you', 'What sets you apart', 3], ['industry', 'Industry', 'e.g. Dental clinic', 1]]],
    ['Your customers', 'Who you serve and where.', [['audience', 'Who you serve', 'Describe your ideal customers', 3, 1], ['locations', 'Places you serve', 'Cities, regions or countries', 2]]],
    ['Goals', 'What you want more of.', [['goal', 'Main goal', 'e.g. More enquiries and bookings', 1], ['targets', 'What success looks like', 'e.g. 40 enquiries a month by June', 3]]],
    ['Competitors', 'The businesses you compete with online.', [['competitors', 'Competitor websites', 'One website per line', 4]]],
    ['Brand voice', 'How we should sound when we write for you.', [['voice', 'Tone of voice', 'e.g. Warm, plain and expert', 2], ['dos', 'Things to say or highlight', 'One per line', 3], ['donts', 'Things to avoid', 'One per line', 3]]],
    ['Facts we should know', 'Details that keep what we write accurate.', [['mem:Pricing', 'Pricing', 'Prices or ranges we may mention', 2], ['mem:Proof points & awards', 'Proof points & awards', 'Results, reviews, awards, certifications', 3], ['mem:Compliance rules', 'Rules we must follow', 'Claims you may not make, legal wording', 2]]],
    ['Contact details', 'Shown on your website and Google listing.', [['proj:phone', 'Phone', '+91 …', 1, 0, 'tel'], ['proj:address', 'Address', 'Street, city, postcode', 2]]],
  ];
  const PROF_MEM = new Set(PROF.flatMap(([, , fs]) => fs.map(f => f[0])).filter(k => k.startsWith('mem:')).map(k => k.slice(4)));
  const profGet = k => { const P = S.profile || {};
    if(k.startsWith('proj:')) return S.project[k.slice(5)] || '';
    if(k.startsWith('mem:')) return (S.memory || []).find(m => m.label === k.slice(4))?.value || '';
    const v = P[k]; return Array.isArray(v) ? v.join('\n') : v == null ? '' : String(v); };
  function profSet(k, v){
    if(k.startsWith('proj:')){ S.project[k.slice(5)] = v; return; }
    if(k.startsWith('mem:')){ const M = S.memory = S.memory || [], l = k.slice(4), i = M.findIndex(x => x.label === l);
      if(i >= 0){ if(v) M[i].value = v; else M.splice(i, 1); } else if(v) M.push({id: 'mem-' + Date.now().toString(36) + M.length, label: l, value: v, on: true}); return; }
    (S.profile = S.profile || {})[k] = v;
  }
  const customFacts = () => [...(S.memory || []).filter(m => !PROF_MEM.has(m.label)), ...(S.ui.clDraftFacts || []).map(id => ({id, label: '', value: ''}))];
  let profDirty = false;
  // write every field on the page into the project; returns whether anything changed
  function profFlush(){
    const view = document.getElementById('view'); if(!view || S.view !== 'cl_profile') return false;
    let changed = false;
    view.querySelectorAll('[data-clp]').forEach(el => { const v = el.value.trim(); if(v !== profGet(el.dataset.clp)){ profSet(el.dataset.clp, v); changed = true; } });
    const facts = {}; view.querySelectorAll('[data-clf]').forEach(el => { (facts[el.dataset.clf] = facts[el.dataset.clf] || {})[el.dataset.f] = el.value.trim(); });
    Object.entries(facts).forEach(([id, f]) => { const M = S.memory = S.memory || [], i = M.findIndex(x => x.id === id), label = f.label || (f.value ? 'Note' : '');
      if(i < 0){ if(f.value || f.label){ M.push({id, label, value: f.value || '', on: true}); changed = true; } return; }
      if(!label && !f.value){ M.splice(i, 1); changed = true; return; } // emptied: removed
      if(M[i].label !== label || M[i].value !== f.value){ Object.assign(M[i], {label, value: f.value}); changed = true; } });
    S.ui.clDraftFacts = [];
    if(changed){ (S.profile = S.profile || {}).clientSavedAt = new Date().toISOString(); }
    profDirty = false;
    return changed;
  }
  function vProfile(){
    const fields = PROF.flatMap(([, , fs]) => fs), filled = fields.filter(f => profGet(f[0]).trim()).length, saved = S.profile?.clientSavedAt;
    const field = ([k, l, ph, rows, req, type]) => `<label class="pc-field ${rows > 2 ? 'wide' : ''}"><span>${esc(l)}${req ? ' <em>required</em>' : ''}</span>${rows > 1 ? `<textarea data-clp="${esc(k)}" rows="${rows}" placeholder="${esc(ph)}" ${req ? 'required' : ''}>${esc(profGet(k))}</textarea>` : `<input type="${type || 'text'}" data-clp="${esc(k)}" placeholder="${esc(ph)}" value="${esc(profGet(k))}" ${req ? 'required' : ''}>`}</label>`;
    const facts = customFacts();
    return `${pcHead('Business profile', 'Tell us about your business. Everything we write and plan for you follows this, so keep it up to date.')}
    <div class="pc-profile">
      <aside class="pc-prof-side"><div class="pc-card">${pcProg(filled, fields.length, filled === fields.length ? 'green' : 'blue', 'Profile complete')}<p class="pc-note">${filled === fields.length ? 'Your profile is complete.' : `${plural(fields.length - filled, 'field')} left to fill in.`}</p>
        <nav class="pc-toc" aria-label="Profile sections">${PROF.map(([t], i) => `<a href="#pf_${i}">${esc(t)}</a>`).join('')}<a href="#pf_x">Other facts</a></nav></div></aside>
      <div class="pc-prof-main">
        ${PROF.map(([t, sub, fs], i) => `<section class="pc-card" id="pf_${i}"><header><div><h2>${esc(t)}</h2><p>${esc(sub)}</p></div></header><div class="pc-form">${fs.map(field).join('')}</div></section>`).join('')}
        <section class="pc-card" id="pf_x"><header><div><h2>Other facts</h2><p>Anything else we should always keep in mind.</p></div>${pcBtn('Add a fact', 'clFactAdd', '', '', 'plus')}</header>
          ${facts.length ? `<div class="pc-facts">${facts.map(m => `<div class="pc-fact"><input type="text" data-clf="${esc(m.id)}" data-f="label" value="${esc(m.label || '')}" placeholder="Title, e.g. Opening hours" aria-label="Fact title"><textarea data-clf="${esc(m.id)}" data-f="value" rows="2" placeholder="The fact" aria-label="${esc(m.label || 'Fact')}">${esc(m.value || '')}</textarea><button class="pc-ic-btn danger" data-a="clFactDel" data-id="${esc(m.id)}" aria-label="Remove ${esc(m.label || 'this fact')}" title="Remove">${I('trash')}</button></div>`).join('')}</div>` : pcEmpty('bulb', 'No other facts yet. Add opening hours, delivery areas, guarantees or anything else we should know.')}</section>
      </div>
    </div>
    <div class="pc-savebar ${profDirty ? 'dirty' : ''}" role="status"><span class="pc-save-st">${profDirty ? `${pcDot('pink')}You have unsaved changes` : saved ? `${pcDot('green')}All changes saved · ${dShort(saved)}` : `${pcDot('grey')}No changes yet`}</span><button class="pc-btn pri" data-a="clProfSave">${I('save')}Save changes</button></div>`;
  }
  // typing marks the profile unsaved without a re-render (re-rendering would move the cursor)
  document.addEventListener('input', e => {
    if(S?.view !== 'cl_profile' || !e.target.matches('[data-clp],[data-clf]') || profDirty) return;
    profDirty = true; const bar = document.querySelector('.pc-savebar');
    if(bar){ bar.classList.add('dirty'); bar.querySelector('.pc-save-st').innerHTML = `${pcDot('pink')}You have unsaved changes`; }
  });
  window.addEventListener('beforeunload', e => { if(profDirty && S?.view === 'cl_profile'){ e.preventDefault(); e.returnValue = ''; } });

  const VIEWS_CL = {cl_home: vHome, cl_plan: vPlan, cl_growth: vGrowth, cl_ai: vAi, cl_health: vHealth, cl_work: vWork, cl_content: vContent, cl_approvals: vApprovals, cl_reports: vReports, cl_connect: vConnect, cl_profile: vProfile};
  Object.assign(VIEWS, VIEWS_CL);
  // other modules wrap every view (withKit) with team panels; client pages never get them
  const _withKit = withKit; withKit = function(view){ return CV_IDS.has(view) ? arguments[1] : _withKit.apply(this, arguments); };

  // Core features, in priority order, always visible. Their sub-pages are tabs inside them (merge.js).
  const PRIMARY = [
    ['Plan', [['plan90', '90-Day Plan', 'chart', 'teal']]],
    ['Core', [
      ['home', 'Overview', 'chart', 'teal'],
      ['aivis', 'AI Visibility', 'spark', 'violet'],
      ['technical', 'Site Audit', 'tool'],
      ['hblog', 'Blog', 'pen', 'amber'],
      ['keywords', 'Keywords & Rankings', 'key'],
    ]],
    ['Work', [
      ['issues', 'Issues', 'check'],
      ['tasks', 'Tasks & Approvals', 'task'],
    ]],
    ['Manage', [
      ['hub', 'Projects', 'folder', 'amber'],
      ['onboard', 'Project setup', 'page'],
      ['memory', 'Brand Memory', 'bulb'],
    ]],
  ];
  // Everything else, clubbed by job. Anything not listed falls into "More tools".
  const GROUPS = [
    ['Search & on-page', 'chart', ['perf', 'onpage', 'backlinks']],
    ['Marketing', 'social', ['social', 'creative']],
    ['AI assistant & tools', 'task', ['aichat', 'svetools']],
    ['Reports & clients', 'team', ['master', 'agency']],
    ['Team & settings', 'plug', ['team', 'gqauto', 'setup', 'rkfeedback']],
  ];
  // Overview: the main features as one row of cards, above the performance snapshot.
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
    const open = mod => (S.items || []).filter(i => i.mod === mod && i.flowState !== 'done').length;
    const kw = (S.kwMap || S.keywords || []).length, ai = (S.aiv?.prompts || []).length;
    const cards = [
      ['aivis', 'AI Visibility', 'spark', 'violet', ai, 'prompts tracked across AI assistants', 'Check AI answers'],
      ['technical', 'Site Audit', 'tool', 'teal', open('technical'), 'open technical fixes', 'Run the audit'],
      ['hblog', 'Blog', 'pen', 'amber', blogStat ? `${blogStat.live}` : '—', blogStat ? (blogStat.blogs ? `live posts · ${blogStat.total} in total` : 'No blog yet — create one') : 'Write, schedule and publish posts', 'Write a post'],
      ['keywords', 'Keywords & Rankings', 'key', 'blue', kw, 'keywords tracked', 'Open rankings'],
    ];
    return `<section class="ov-sec"><header class="ov-sec-h"><h2>Core features</h2></header>
      <div class="ov-feats">${cards.map(([v, n, ic, tone, val, note, cta]) => `<button class="ov-feat" data-tone="${tone}" data-a="go" data-x="${v}"><span class="ov-feat-top"><span class="ov-feat-ic" aria-hidden="true">${gqIcon(ic) || ico(ic)}</span><b>${n}</b></span><span class="ov-feat-v">${val}</span><span class="ov-feat-n">${note}</span><span class="ov-feat-cta">${cta}<span aria-hidden="true">→</span></span></button>`).join('')}</div></section>`;
  }

  function workload(items){
    const open = items.filter(i => i.flowState !== 'done'), by = {};
    open.forEach(i => { by[i.owner || ''] = (by[i.owner || ''] || 0) + 1; });
    const rows = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 7); if(!rows.length) return empty('task', 'No open work assigned yet.');
    const max = rows[0][1], ai = open.filter(i => member(i.owner)?.type === 'ai').length;
    return `<div class="clo-areas">${rows.map(([id, n]) => { const m = member(id), isA = m?.type === 'ai', nm = m?.name || 'Unassigned';
      return `<div class="clo-wl" title="${esc(nm)}: ${n} open"><span class="wl-av ${isA ? 'ai' : m ? '' : 'none'}" aria-hidden="true">${esc(nm.replace(/^Dr\.? /, '').split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase())}</span><span class="l">${esc(nm)}</span><span class="t" aria-hidden="true"><i style="width:${100 * n / max}%;background:${isA ? '#8B5CF6' : m ? '#3B82F6' : '#94A3B8'}"></i></span><b>${n}</b></div>`; }).join('')}</div>
      <div class="clo-legend"><span><i style="background:#3B82F6"></i>People</span><span><i style="background:#8B5CF6"></i>AI agents</span><span><i style="background:#94A3B8"></i>Unassigned</span><span class="r">${pct(ai, open.length)}% of open work with AI</span></div>`;
  }

  // Team Overview: search performance and delivery, built from the client-view chart helpers.
  function teamInsights(){
    const items = S.items || [], R = S.rank, n = R ? R.labels.length : 0, back = Math.min(3, Math.max(0, n - 1));
    let top = '';
    if(R && n){ const cur = R.organic[n - 1], prev = R.organic[n - 1 - back], d = delta(cur, prev);
      top = `<div class="clo-grid g-2-1">${clPanel('Organic traffic', area(R.labels.slice(-12), R.organic.slice(-12), '#3b6ef5'), `<span class="clo-meta"><b>${fmt(cur)}</b>/mo · <span class="clo-d ${d >= 0 ? 'up' : 'down'}">${d >= 0 ? '+' : '−'}${Math.abs(d)}%</span> vs ${back} months ago</span>`, 'clo-chart')}${clPanel('Keyword positions', rankSplit(R), clMore('keywords', 'Rankings'))}</div>`; }
    return `<section class="ov-sec ov-ins"><header class="ov-sec-h"><h2>Performance & delivery</h2></header>${top}
      <div class="clo-grid g-1-1">${clPanel('Work pipeline', pipeline(items), clMore('tasks', 'Board'))}${clPanel('Team workload', workload(items), clMore('team', 'Team'))}</div>
      <div class="clo-grid g-1-1">${clPanel('AI answer visibility', aiSummary(), clMore('aivis', 'Details'))}${clPanel('Progress by area', byArea(items))}</div></section>`;
  }
  const prevHome = VIEWS.home;
  VIEWS.home = function(){
    const h = prevHome.apply(this, arguments);
    return h.includes('<!-- home-capabilities -->') ? ovSlot(ovSlot(h, 'home-capabilities', featureRow()), 'home-insights', teamInsights()) : h;
  };

  function teamGroups(){
    const all = new Map(); NAV.forEach(([, items]) => items.forEach(e => { if(!all.has(e[0])) all.set(e[0], e); }));
    const used = new Set(PRIMARY.flatMap(([, items]) => items.map(([id])=>id))), out = GROUPS.map(([g, ic, ids]) => [g, ic, ids.map(id => { used.add(id); return all.get(id); }).filter(Boolean)]).filter(g => g[2].length);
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
    return PRIMARY.map(([label, items])=>{
      const matching=items.filter(([v,l])=>(v!=='onboard'||!isPlaceholder())&&(!q||l.toLowerCase().includes(q)||label.toLowerCase().includes(q)));
      return matching.length?`<div class="nav-primary-group"><div class="navsec">${label}</div>${matching.map(([v,l,ic,tone])=>navLink(v,l,gqIcon(ic)||ico(ic),S.view===v||(v==='hub'&&S.view==='welcome'),tone)).join('')}</div>`:'';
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
  function clientNav(){
    const ap = (S.items || []).filter(needsClient).length, ag = typeof curAgency === 'function' ? curAgency() : null, m = manager();
    const name = ag?.whiteLabel?.brand || ag?.name || APP_NAME;
    const link = ([v, l, ic]) => `${v === CV_ACCOUNT ? '<div class="pc-navsec">Your account</div>' : ''}<button class="pc-navi ${S.view === v ? 'on' : ''}" data-a="go" data-x="${v}" aria-current="${S.view === v ? 'page' : 'false'}"><span class="ic" aria-hidden="true">${I(ic)}</span><span class="l">${esc(l)}</span>${v === 'cl_approvals' && ap ? `<span class="cnt" aria-label="${ap} waiting">${ap}</span>` : ''}</button>`;
    return `<div class="pc-brand"><span class="mk" aria-hidden="true">${esc(name[0])}</span><div><b>${esc(name)}</b><small>Client portal</small></div><button class="pc-ic-btn pc-nav-close" data-a="menu" aria-label="Close menu">${I('xc')}</button></div>
      <nav class="pc-nav" aria-label="Client portal">${CV.map(link).join('')}</nav>
      ${m ? `<div class="pc-manager"><span class="av" aria-hidden="true">${esc(m.name.replace(/^Dr\.? /, '').split(/\s+/).map(x => x[0]).join('').slice(0, 2).toUpperCase())}</span><div><small>Your account manager</small><b>${esc(m.name)}</b>${m.email && !/\.example$/.test(m.email) ? `<a href="mailto:${esc(m.email)}">${esc(m.email)}</a>` : ''}</div></div>` : ''}`;
  }
  navHtml = function(){ return isClient() ? clientNav() : teamNav(); };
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
    if(!isClient() && S.view==='onboard'){
      return `<div class="setup-mast"><button class="brand" data-a="go" data-x="hub" aria-label="${APP_NAME} projects"><i aria-hidden="true">P</i><span>${APP_NAME}</span></button><span class="setup-context">${esc(S.project.name)}</span><button class="btn ghost" data-a="go" data-x="hub">Save & exit</button></div>`;
    }
    if(!isClient()) return prevTop();
    const projects = typeof curAgency === 'function' ? curAgency().projects : [];
    const pick = (!LOCKED || LOGIN?.role === 'client') && projects.length > 1 ? `<select data-ch="proj2" aria-label="Project" class="pc-proj">${projects.map(p => opt(p.id, p.name, ROOT.cur.p)).join('')}</select>` : '';
    return `<button class="pc-ic-btn pc-menu" data-a="menu" aria-label="Open menu">${I('sidebar')}</button><div class="pc-top-t"><b>${esc(S.project.name)}</b><span>${S.project.domain ? esc(S.project.domain) + ' · ' : ''}updated ${new Date().toLocaleDateString('en-IN', {day: 'numeric', month: 'short'})}</span></div>
      <span class="sp"></span>${pick}${S.view === 'cl_reports' ? '' : `<button class="pc-btn" data-a="clPrint">${I('download')}<span>Report</span></button>`}${switcher()}`;
  };

  // ---------------------------------------------------------------- render guard + actions
  const prevRender = render;
  let landing = location.hash === '#setup' ? 'cl_connect' : ''; // back from Google sign-in (server.py redirects to #setup)
  render = function(){
    document.body.classList.toggle('gq-rail', !isClient() && rail());
    if(isClient()){
      S.ui.clientView = false; S.ui.openItem = null; S.ui.notifOpen = false;
      if(landing){ S.view = landing; landing = ''; } else if(!CV_IDS.has(S.view)) S.view = 'cl_home';
      document.body.classList.add('gq-client');
    } else {
      if(CV_IDS.has(S.view)) S.view = 'home';
      document.body.classList.remove('gq-client');
    }
    document.body.classList.toggle('gq-setup', !isClient() && S.view==='onboard');
    const search = document.activeElement?.id === 'gq-nav-search' ? document.activeElement : null;
    const details = [...document.querySelectorAll('#view [data-workspace-detail][open]')].map(el=>el.dataset.workspaceDetail);
    const openOptions = document.querySelector('.tb-options[open]');
    const r = prevRender.apply(this, arguments);
    details.forEach(key=>{ const detail=document.querySelector(`#view [data-workspace-detail="${key}"]`); if(detail) detail.open=true; });
    if(openOptions && !openOptions.isConnected){
      const options=document.querySelector('.tb-options');
      if(options) options.open=true;
    }
    if(search && !search.isConnected && !rail()){
      const input = document.getElementById(search.id);
      input?.focus({preventScroll:true});
      input?.setSelectionRange(search.selectionStart, search.selectionEnd);
    }
    const v = document.getElementById('view'); if(v) v.classList.toggle('cl-view', isClient());
    return r;
  };
  document.addEventListener('toggle', e=>{
    const key=e.target.dataset?.setupDetail;
    if(key && e.target.isConnected && S.view==='onboard') (S.ui.setupDetails ||= {})[key]=e.target.open;
  }, true);
  document.addEventListener('click',e=>{
    const options=document.querySelector('.tb-options[open]');
    if(options&&!options.contains(e.target)) options.open=false;
  }, true);
  document.addEventListener('keydown',e=>{
    const options=document.querySelector('.tb-options[open]');
    if(e.key==='Escape'&&options){ options.open=false; options.querySelector('summary').focus(); }
  });
  function setMode(m){ if(LOCKED) return; localStorage.setItem('gq_mode', m); S.view = m === 'client' ? 'cl_home' : 'home'; }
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
    clProfSave: () => {
      const miss = [...document.querySelectorAll('#view [data-clp][required]')].find(el => !el.value.trim());
      if(miss){ toast(`Please fill in “${miss.closest('label').querySelector('span').firstChild.textContent.trim()}”`); miss.focus(); return 'norender'; }
      if(!profFlush()){ toast('No changes to save'); return; }
      if(typeof notify === 'function') notify(`✏️ ${S.project.name} updated their business profile`, typeof ownerId === 'function' ? ownerId() : null, null, 'info');
      toast('Saved. Your account manager can see the changes.');
    },
    clFactAdd: () => { profFlush(); const id = 'mem-' + Date.now().toString(36); (S.ui.clDraftFacts = S.ui.clDraftFacts || []).push(id);
      requestAnimationFrame(() => document.querySelector(`[data-clf="${id}"]`)?.focus()); },
    clFactDel: d => { profFlush(); S.memory = (S.memory || []).filter(m => m.id !== d.id); toast('Fact removed'); },
    clUi: d => { S.ui[d.k] = d.x; S.ui.clAiN = S.ui.clIssN = S.ui.clWorkN = 0; },
    clMore: d => { S.ui[d.k] = 1e4; },
    clWeek: d => { S.ui.clWeek = +d.x; S.ui.clWkN = 0; },
    clRetry: () => { clReload('keys'); clReload('google'); },
    clApprove: async (d, el) => {
      const it = (S.items || []).find(i => i.id === d.id); if(!it || !needsClient(it)) return;
      const box = document.getElementById('cln_' + it.id), note = (box?.value || '').trim();
      if(d.k === 'no' && !note){ toast('Please write what you would like changed'); box?.focus(); return 'norender'; }
      el.closest('.pc-actions')?.querySelectorAll('button').forEach(b => { b.disabled = true; });
      let cl = S.team.find(m => m.perm === 'client');
      if(!cl){ cl = {id: 'CL' + (++S.seq), name: S.project.name + ' (client)', role: 'Client', type: 'human', perm: 'client', active: true, team: 'Client'}; S.team.push(cl); }
      const prev = S.actor; S.actor = cl.id;
      const n = (it.hist || []).length;
      try{ await stageAction(it, d.k === 'no' ? 'reject' : 'approve', {note: note || 'Approved by client', __bw: true}); } finally { S.actor = prev; }
      if((it.hist || []).length === n) return; // refused: stageAction already said why
      (S.clientLog = S.clientLog || []).unshift({id: it.id, title: CL_TITLE[it.title] || it.title, k: d.k === 'no' ? 'no' : 'ok', note, at: new Date().toISOString()}); S.clientLog.length = Math.min(S.clientLog.length, 50);
      toast(d.k === 'no' ? 'Thanks — we’ll make the changes and send it back' : 'Approved — we’ll publish it and confirm when it’s live');
    },
  });
  const _go = ACT.go;
  ACT.go = function(d){
    if(isClient() && profDirty && S.view === 'cl_profile' && d.x !== 'cl_profile'){ if(!confirm('You have unsaved changes to your profile. Leave without saving?')) return 'norender'; profDirty = false; }
    return _go.apply(this, arguments);
  };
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
      ${link ? `<div class="row" style="gap:6px"><span>Set-password link for <b>${esc(link.email)}</b>:</span><input type="text" readonly value="${esc(link.url)}" style="flex:1;min-width:260px" onfocus="this.select()" aria-label="Set-password link"></div>` : ''}
      <div class="tbl"><table><thead><tr><th>Member</th><th>Email</th><th>Login role</th><th>Status</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="5" class="faint">Invite members above to give them logins.</td></tr>'}</tbody></table></div></div>`;
  };
})();
