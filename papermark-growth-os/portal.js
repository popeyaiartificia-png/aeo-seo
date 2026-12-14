// ===================== Papermark · Client view + Team view (portal.js) =====================
// Two experiences on one app:
//   Client view – a calm, visual portal: results, progress, AI visibility, approvals, reports. No tools, keys or internals.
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

  // ---------------------------------------------------------------- client pages
  const CV = [
    ['cl_home', 'Overview', 'home'],
    ['cl_growth', 'Search growth', 'chart'],
    ['cl_ai', 'AI visibility', 'spark'],
    ['cl_work', 'Work & progress', 'task'],
    ['cl_content', 'Content & links', 'link'],
    ['cl_approvals', 'Approvals', 'check'],
    ['cl_reports', 'Reports', 'list'],
  ];
  const CV_IDS = new Set(CV.map(x => x[0]));

  // ---------------------------------------------------------------- tiny SVG charts
  function spark(vals, color = 'var(--c-accent)'){
    const v = (vals || []).filter(x => x != null); if(v.length < 2) return '';
    const max = Math.max(...v), min = Math.min(...v), w = 120, h = 36, r = max - min || 1;
    const pts = v.map((x, i) => [i * w / (v.length - 1), h - 3 - (x - min) / r * (h - 6)]);
    const line = pts.map(p => p.join(',')).join(' ');
    return `<svg class="cl-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polygon points="0,${h} ${line} ${w},${h}" fill="${color}" opacity=".12"/><polyline points="${line}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  }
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
  function donut(segs, center, sub){
    const tot = segs.reduce((a, s) => a + s.v, 0) || 1, R = 52, C = 2 * Math.PI * R; let off = 0;
    const arcs = segs.map(s => { const len = C * s.v / tot; const a = `<circle r="${R}" cx="70" cy="70" fill="none" stroke="${s.c}" stroke-width="18" stroke-dasharray="${len} ${C - len}" stroke-dashoffset="${-off}" transform="rotate(-90 70 70)"/>`; off += len; return a; }).join('');
    return `<div class="cl-donut"><svg viewBox="0 0 140 140" aria-hidden="true"><circle r="${R}" cx="70" cy="70" fill="none" stroke="var(--c-track)" stroke-width="18"/>${arcs}<text x="70" y="68" text-anchor="middle" class="big">${center}</text><text x="70" y="86" text-anchor="middle" class="small">${sub}</text></svg>
      <ul>${segs.map(s => `<li><i style="background:${s.c}"></i><span>${esc(s.l)}</span><b>${fmt(s.v)}</b></li>`).join('')}</ul></div>`;
  }
  function ring(p, label, color = 'var(--c-accent)'){
    const R = 44, C = 2 * Math.PI * R, len = C * Math.max(0, Math.min(100, p)) / 100;
    return `<svg class="cl-ring" viewBox="0 0 110 110" role="img" aria-label="${esc(label)} ${p}%"><circle r="${R}" cx="55" cy="55" fill="none" stroke="var(--c-track)" stroke-width="10"/><circle r="${R}" cx="55" cy="55" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round" stroke-dasharray="${len} ${C}" transform="rotate(-90 55 55)"/><text x="55" y="60" text-anchor="middle">${p}%</text></svg>`;
  }
  const bars = (rows, max) => `<div class="cl-bars">${rows.map(r => `<div class="cl-bar"><span class="l">${esc(r.l)}</span><span class="t"><i style="width:${max ? Math.max(2, 100 * r.v / max) : 0}%;${r.c ? 'background:' + r.c : ''}"></i></span><b>${r.txt ?? fmt(r.v)}</b></div>`).join('')}</div>`;
  const empty = (ic, msg) => `<div class="cl-empty">${ico(ic)}<p>${msg}</p></div>`;
  const kpi = (label, value, d, series, note, color) => `<div class="cl-kpi"><div class="cl-kpi-top"><span>${label}</span>${d == null ? '' : `<em class="${d >= 0 ? 'up' : 'down'}">${d >= 0 ? '▲' : '▼'} ${Math.abs(d)}%</em>`}</div><b>${value}</b>${spark(series, color)}<small>${note || ''}</small></div>`;
  const card = (title, body, extra = '', cls = '') => `<section class="cl-card ${cls}"><header><h3>${title}</h3>${extra}</header>${body}</section>`;
  const head = (title, sub) => `<div class="cl-head"><h1>${title}</h1>${sub ? `<p>${sub}</p>` : ''}</div>`;

  // ---------------------------------------------------------------- data (all read from the existing project state)
  function data(){
    const R = S.rank, n = R ? R.labels.length : 0, back = Math.min(3, Math.max(0, n - 1));
    const top10 = R ? R.dist.top3.map((v, i) => v + (R.dist.p4_10[i] || 0)) : [];
    const items = S.items || [];
    const done = items.filter(i => i.flowState === 'done');
    const ais = S.ais && S.ais.prompts && S.ais.prompts.length ? aisStats() : null;
    const live = (S.backlinks || []).filter(b => /live/i.test(b.status || ''));
    const health = (typeof healthScore === 'function' ? healthScore() : null) ?? (S.pages.length ? Math.round(100 * S.pages.filter(p => !p.noindex && p.formOk !== false).length / S.pages.length) : null);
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
  // Brand signal colours (BRAND.md §3): grey = not started, blue = moving, pink = needs a human, ink = shipping, green = done.
  const PHASES = [['Planned', '#B8BEC8'], ['In progress', '#1F6BFF'], ['Awaiting approval', '#FF4FA0'], ['Going live', '#141414'], ['Live & verified', '#0F8A3C']];
  const area_ = it => (typeof MOD !== 'undefined' && MOD[it.mod]?.n) || 'General';
  const manager = () => (S.team || []).find(m => m.type === 'human' && m.perm === 'owner') || (S.team || []).find(m => m.type === 'human');

  // ---------------------------------------------------------------- views
  // Overview: summary header, one KPI band, traffic trend + ranking split, then work and keywords.
  const clMeter = (p, label, cls = '') => `<span class="clo-meter ${cls}" role="meter" aria-label="${label}" aria-valuenow="${p}" aria-valuemin="0" aria-valuemax="100"><i style="width:${p}%"></i></span>`;
  const clStat = (label, value, d, note, extra = '') => `<div class="clo-stat"><span class="clo-stat-l"><span class="clo-lab">${ovChip(label)}${label}</span>${d == null ? '' : `<em class="${d >= 0 ? 'up' : 'down'}">${d >= 0 ? '+' : '−'}${Math.abs(d)}%</em>`}</span><b>${value}</b>${extra}<small>${note || ''}</small></div>`;
  const clPanel = (title, body, extra = '', cls = '') => `<section class="clo-panel ${cls}"><header><h2>${ovChip(title)}${title}</h2>${extra}</header><div class="clo-body">${body}</div></section>`;
  const clMore = (view, label) => `<button class="clo-link" data-a="go" data-x="${view}">${label}<span aria-hidden="true">→</span></button>`;
  function rankSplit(R){
    const segs = kwSegs(R), tot = R.list.length;
    return `<div class="clo-split"><div class="clo-split-bar" role="img" aria-label="Keyword positions">${segs.map(s => s.v ? `<i style="flex:${s.v};background:${s.c}" title="${esc(s.l)}: ${s.v}"></i>` : '').join('')}</div>
      <ul>${segs.map(s => `<li><i style="background:${s.c}" aria-hidden="true"></i><span>${esc(s.l)}</span><b>${fmt(s.v)}</b><em>${pct(s.v, tot)}%</em></li>`).join('')}</ul>
      <p class="clo-note">${fmt(tot)} keywords tracked · ${fmt(segs[0].v + segs[1].v)} on page 1</p></div>`;
  }
  const workRows = list => `<ul class="clo-rows">${list.map(i => { const ph = phase(i), c = (PHASES.find(p => p[0] === ph) || PHASES[1])[1];
    return `<li><div><b>${esc(i.title)}</b><small>${esc(area_(i))}${i.url ? ' · ' + esc(i.url) : ''}${i.due && i.flowState !== 'done' ? ' · due ' + esc(String(i.due).slice(0, 10)) : ''}</small></div><span class="clo-status" style="--c:${c}">${ph}</span></li>`; }).join('')}</ul>`;
  const kwRows = (list, n) => `<ul class="clo-rows clo-kw">${list.slice().sort((a, b) => (b.traffic || b.vol || 0) - (a.traffic || a.vol || 0)).slice(0, n).map(k => `<li><span class="clo-pos ${posCls(k.pos)}" title="Google position">${k.pos}</span><div><b>${esc(k.kw)}</b><small>${esc(k.url || '')}</small></div><span class="clo-vol"><b>${fmt(k.vol)}</b> searches/mo</span></li>`).join('')}</ul>`;

  // Shared panels: client Overview and team Overview draw the same charts from the same data.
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
      <div class="clo-legend"><span><i style="background:#0F8A3C"></i>Done</span><span><i style="background:#D6DAE0"></i>Open</span></div>`;
  }
  function aiSummary(){
    const A = S.ais; if(!A || !A.prompts?.length || typeof aisStats !== 'function') return empty('spark', 'AI answer tracking has not started yet.');
    const s = aisStats(), maxE = Math.max(1, ...A.engines.map(e => s.by[e].mentions + s.by[e].cited));
    return `<div class="clo-ai"><div class="clo-ai-top">${ring(s.vis, 'AI visibility', '#141414')}<dl><div><dt>Mentions</dt><dd>${fmt(s.mentions)}</dd></div><div><dt>Citations</dt><dd>${fmt(s.cited)}</dd></div><div><dt>Questions tracked</dt><dd>${fmt(A.prompts.length)}</dd></div></dl></div>
      ${bars(A.engines.map(e => ({l: ENG[e] || e, v: s.by[e].mentions + s.by[e].cited, txt: `${s.by[e].mentions} / ${s.by[e].cited}`, c: '#141414'})), maxE)}<p class="clo-note">Per assistant: mentions / citations</p></div>`;
  }

  function vHome(){
    const D = data(), wins = D.done.slice(-5).reverse(), ap = D.items.filter(needsClient), doing = D.items.filter(i => i.flowState !== 'done').slice(0, 6);
    const hi = D.org ? `Organic visitors are ${D.org.cur >= D.org.prev ? 'up' : 'down'} <b>${Math.abs(delta(D.org.cur, D.org.prev))}%</b> over the last ${D.back} months` : 'Your growth summary appears here once search data is connected';
    return `<header class="clo-head"><div><span class="clo-eyebrow">${esc(S.project.domain || '')}</span><h1>${esc(S.project.name)}</h1><p>${hi}.</p></div>
      ${ap.length ? `<button class="clo-cta" data-a="go" data-x="cl_approvals"><span class="clo-dot warn" aria-hidden="true"></span>${ap.length} item${ap.length > 1 ? 's' : ''} waiting for your approval<span aria-hidden="true">→</span></button>` : `<span class="clo-clear"><span class="clo-dot" aria-hidden="true"></span>Nothing needs your attention right now</span>`}</header>
    <section class="clo-stats" aria-label="Results at a glance">
      ${clStat('Site health', D.health != null ? `${D.health}<small>%</small>` : '—', null, D.health != null ? `<b class="ov-hs ${ovHealth(D.health)[1]}">${ovHealth(D.health)[0]}</b> · pages indexable and working` : 'Pages indexable and working', D.health != null ? clMeter(D.health, 'Site health', ovHealth(D.health)[1]) : '')}
      ${clStat('Monthly visitors', D.org ? fmt(D.org.cur) : '—', D.org ? delta(D.org.cur, D.org.prev) : null, D.org ? `Organic · vs ${fmt(D.org.prev)} ${D.back} months ago` : 'Connect Search Console', spark(D.R?.organic.slice(-12), '#1F6BFF'))}
      ${clStat('Page 1 keywords', D.t10 ? fmt(D.t10.cur) : '—', D.t10 ? delta(D.t10.cur, D.t10.prev) : null, D.R ? `of ${fmt(D.R.list.length)} tracked keywords` : 'Not tracked yet', spark(D.top10.slice(-12), '#1F6BFF'))}
      ${clStat('AI answer visibility', D.ais ? `${D.ais.vis}<small>%</small>` : '—', null, D.ais ? `${D.ais.cited} citations · ${D.ais.mentions} mentions` : 'Tracking not started')}
      ${clStat('Work delivered', fmt(D.done.length), null, `${pct(D.done.length, D.items.length)}% of ${D.items.length} planned items`, clMeter(pct(D.done.length, D.items.length), 'Work delivered'))}
    </section>
    <div class="clo-grid g-2-1">
      ${clPanel('Organic visitors', D.R ? area(D.R.labels.slice(-12), D.R.organic.slice(-12), '#1F6BFF') : empty('chart', 'Traffic appears here once Search Console or a rank tool is connected.'), D.R ? '<span class="clo-meta">Last 12 months</span>' : '', 'clo-chart')}
      ${clPanel('Where your keywords rank', D.R ? rankSplit(D.R) : empty('key', 'Keyword positions appear once rankings are tracked.'), clMore('cl_growth', 'Details'))}
    </div>
    <div class="clo-grid g-3">
      ${clPanel('Work pipeline', pipeline(D.items), clMore('cl_work', 'Details'))}
      ${clPanel('AI answer visibility', aiSummary(), clMore('cl_ai', 'Details'))}
      ${clPanel('Progress by area', byArea(D.items))}
    </div>
    <div class="clo-grid g-1-1">
      ${wins.length ? clPanel('Recent wins', workRows(wins), clMore('cl_work', 'All work'))
        : clPanel('What we’re working on', doing.length ? workRows(doing) : empty('check', 'Nothing in progress right now.'), clMore('cl_work', 'All work'))}
      ${clPanel('Top keywords', D.R ? kwRows(D.R.list, 6) : empty('key', 'No keywords tracked yet.'), clMore('cl_growth', 'All keywords'))}
    </div>`;
  }
  function kwSegs(R){
    const L = R.list, c = (a, b) => L.filter(k => k.pos >= a && k.pos <= b).length;
    return [{l: 'Top 3', v: c(1, 3), c: '#0F8A3C'}, {l: 'Positions 4–10', v: c(4, 10), c: '#1F6BFF'}, {l: 'Positions 11–20', v: c(11, 20), c: '#FF4FA0'}, {l: '21–100', v: c(21, 100), c: '#B8BEC8'}];
  }
  const posCls = p => p <= 3 ? 'g' : p <= 10 ? 'b' : p <= 20 ? 'a' : 'n';
  const kwList = (list, n) => `<ul class="cl-kw">${list.slice().sort((a, b) => (b.traffic || b.vol || 0) - (a.traffic || a.vol || 0)).slice(0, n).map(k => `<li><span class="pos ${posCls(k.pos)}">#${k.pos}</span><div><b>${esc(k.kw)}</b><small>${esc(k.url || '')}</small></div><em>${fmt(k.vol)} searches/mo</em></li>`).join('')}</ul>`;

  function vGrowth(){
    const D = data(), R = D.R;
    if(!R) return head('Search growth') + card('Search growth', empty('chart', 'Rankings and traffic appear here once your search data is connected.'));
    const months = R.labels.slice(-12), dist = R.dist;
    const stack = months.map((m, j) => { const i = R.labels.length - 12 + j; return {m, a: dist.top3[i] || 0, b: dist.p4_10[i] || 0, c: dist.p11_20[i] || 0}; });
    const smax = Math.max(...stack.map(s => s.a + s.b + s.c)) || 1;
    const pages = S.pages.filter(p => p.gsc).sort((a, b) => b.gsc.clk - a.gsc.clk).slice(0, 8);
    return `${head('Search growth', 'How people find you on Google: visitors, keyword positions and your best-performing pages.')}
    <div class="cl-kpis">${kpi('Organic visitors / month', fmt(D.org.cur), delta(D.org.cur, D.org.prev), R.organic.slice(-12), '', '#1F6BFF')}${kpi('Keywords on page 1', fmt(D.t10.cur), delta(D.t10.cur, D.t10.prev), D.top10.slice(-12), '', '#1F6BFF')}${kpi('Keywords in top 3', fmt(dist.top3[R.labels.length - 1]), delta(dist.top3[R.labels.length - 1], dist.top3[R.labels.length - 1 - D.back]), dist.top3.slice(-12), '', '#0F8A3C')}${kpi('Almost there (11–20)', fmt(R.list.filter(k => k.pos > 10 && k.pos <= 20).length), null, null, 'Our next quick wins', '#FF4FA0')}</div>
    ${card('Organic visitors', area(R.labels.slice(-12), R.organic.slice(-12), '#1F6BFF'), '<span class="cl-chip">Last 12 months</span>')}
    <div class="cl-grid g-1-1">
      ${card('Keywords on page 1, month by month', `<div class="cl-cols">${stack.map(s => `<div class="col" title="${esc(s.m)}: top 3 ${s.a}, 4–10 ${s.b}, 11–20 ${s.c}"><div class="stk" style="height:${100 * (s.a + s.b + s.c) / smax}%"><i style="flex:${s.c};background:#FF4FA0"></i><i style="flex:${s.b};background:#1F6BFF"></i><i style="flex:${s.a};background:#0F8A3C"></i></div><span>${esc(s.m.slice(0, 3))}</span></div>`).join('')}</div><div class="cl-legend"><span><i style="background:#0F8A3C"></i>Top 3</span><span><i style="background:#1F6BFF"></i>4–10</span><span><i style="background:#FF4FA0"></i>11–20</span></div>`)}
      ${card('Pages bringing the most visitors', pages.length ? bars(pages.map(p => ({l: p.url, v: p.gsc.clk, txt: fmt(p.gsc.clk) + ' clicks'})), pages[0].gsc.clk) : empty('page', 'Page data appears once Search Console is connected.'))}
    </div>
    ${card('Top keywords', kwList(R.list, 15))}`;
  }

  const ENG = {chatgpt: 'ChatGPT', aio: 'Google AI Overviews', aimode: 'Google AI Mode', gemini: 'Gemini', perplexity: 'Perplexity', claude: 'Claude', copilot: 'Copilot'};
  function vAi(){
    const A = S.ais;
    if(!A || !A.prompts?.length) return head('AI visibility') + card('AI visibility', empty('spark', 'We haven’t started tracking AI answers for you yet. Once we do, you’ll see how often ChatGPT, Gemini, Perplexity and Google AI mention and cite you.'));
    const s = aisStats(), maxE = Math.max(1, ...A.engines.map(e => s.by[e].mentions + s.by[e].cited));
    const cell = r => !r ? '<span class="dot na" title="Not checked"></span>' : r.mentioned ? '<span class="dot ok" title="You are mentioned"></span>' : r.cited ? '<span class="dot ci" title="Your page is cited"></span>' : '<span class="dot no" title="Not mentioned"></span>';
    return `${head('AI visibility', 'When customers ask AI assistants for advice, are you part of the answer?')}
    <div class="cl-grid g-1-2">
      ${card('Visibility score', `<div class="cl-center">${ring(s.vis, 'AI visibility', '#141414')}<p>Share of tracked questions where an AI answer mentions you.</p><div class="cl-mini"><div><b>${s.mentions}</b><span>Mentions</span></div><div><b>${s.cited}</b><span>Citations</span></div><div><b>${A.prompts.length}</b><span>Questions tracked</span></div></div></div>`)}
      ${card('By AI assistant', bars(A.engines.map(e => ({l: ENG[e] || e, v: s.by[e].mentions + s.by[e].cited, txt: `${s.by[e].mentions} mentions · ${s.by[e].cited} cited`, c: '#141414'})), maxE))}
    </div>
    ${card('Citations over time', area((A.hist || []).map(h => h.m), (A.hist || []).map(h => h.cited), '#141414'))}
    ${card('Questions we track', `<div class="cl-matrix"><div class="row h"><span>Question</span>${A.engines.map(e => `<span>${esc(ENG[e] || e)}</span>`).join('')}</div>${A.prompts.map(p => `<div class="row"><span>${esc(p.q)}</span>${A.engines.map(e => `<span>${cell(p.res?.[e])}</span>`).join('')}</div>`).join('')}</div>
      <div class="cl-legend"><span><span class="dot ok"></span>Mentioned</span><span><span class="dot ci"></span>Your page cited</span><span><span class="dot no"></span>Not yet</span></div>`)}`;
  }

  const nowList = list => list.length ? `<ul class="cl-list">${list.map(i => `<li><span class="ph" style="--c:${(PHASES.find(p => p[0] === phase(i)) || PHASES[1])[1]}">${phase(i)}</span><div><b>${esc(i.title)}</b><small>${esc(area_(i))}${i.due ? ' · due ' + esc(String(i.due).slice(0, 10)) : ''}</small></div></li>`).join('')}</ul>` : empty('check', 'Nothing in progress right now.');
  function vWork(){
    const D = data(), by = {}; D.items.forEach(i => { by[phase(i)] = (by[phase(i)] || 0) + 1; });
    const areas = {}; D.items.forEach(i => { const a = area_(i); areas[a] = areas[a] || {t: 0, d: 0}; areas[a].t++; if(i.flowState === 'done') areas[a].d++; });
    const active = D.items.filter(i => i.flowState !== 'done').slice(0, 10);
    return `${head('Work & progress', 'Everything our team is doing on your website, and where each piece of work stands.')}
    <div class="cl-grid g-1-2">
      ${card('Overall progress', `<div class="cl-center">${ring(pct(D.done.length, D.items.length), 'Completed', '#0F8A3C')}<p><b>${D.done.length}</b> of <b>${D.items.length}</b> items completed and verified on your live site.</p></div>`)}
      ${card('Pipeline', `<div class="cl-pipe">${PHASES.map(([p, c]) => `<div style="--c:${c}"><b>${by[p] || 0}</b><span>${p}</span></div>`).join('')}</div><div class="cl-stackbar">${PHASES.map(([p, c]) => by[p] ? `<i style="flex:${by[p]};background:${c}" title="${p}: ${by[p]}"></i>` : '').join('')}</div>`)}
    </div>
    <div class="cl-grid g-1-1">
      ${card('Progress by area', Object.keys(areas).length ? `<div class="cl-bars">${Object.entries(areas).sort((a, b) => b[1].t - a[1].t).map(([a, v]) => `<div class="cl-bar"><span class="l">${esc(a)}</span><span class="t"><i style="width:${pct(v.d, v.t)}%;background:#0F8A3C"></i></span><b>${v.d}/${v.t}</b></div>`).join('')}</div>` : empty('task', 'Work will appear here once planned.'))}
      ${card('In progress now', nowList(active))}
    </div>`;
  }

  function vContent(){
    const D = data(), content = D.items.filter(i => i.mod === 'content' || /content|article|blog/.test(i.kind || ''));
    return `${head('Content & links', 'Articles we publish for you and the websites now linking to you.')}
    <div class="cl-kpis">${kpi('Content pieces', fmt(content.length), null, null, `${content.filter(i => i.flowState === 'done').length} published`, '#1F6BFF')}${kpi('Live backlinks', fmt(D.live.length), null, null, `${new Set(D.live.map(b => b.domain)).size} websites`, '#1F6BFF')}${kpi('Avg. authority of links', D.live.length ? fmt(D.live.reduce((a, b) => a + (b.dr || 0), 0) / D.live.length) : '—', null, null, 'Domain rating, 0–100', '#0F8A3C')}</div>
    <div class="cl-grid g-1-1">
      ${card('Content', content.length ? `<ul class="cl-list">${content.map(i => `<li><span class="ph" style="--c:${(PHASES.find(p => p[0] === phase(i)) || PHASES[1])[1]}">${phase(i)}</span><div><b>${esc(i.title)}</b><small>${esc(i.url || '')}</small></div></li>`).join('')}</ul>` : empty('pen', 'New articles will be listed here.'))}
      ${card('Websites linking to you', D.live.length ? `<ul class="cl-links">${D.live.sort((a, b) => (b.dr || 0) - (a.dr || 0)).map(b => `<li><div class="dr" style="--p:${b.dr || 0}"><b>${b.dr ?? '—'}</b></div><div><b>${esc(b.domain)}</b><small>${esc(b.type || '')} · links to ${esc(b.target || '/')}${b.published ? ' · ' + esc(b.published) : ''}</small></div></li>`).join('')}</ul>` : empty('link', 'New links will be listed here as they go live.'))}
    </div>`;
  }

  function vApprovals(){
    const list = (S.items || []).filter(needsClient);
    const txt = v => v == null ? '' : typeof v === 'string' ? v : (v.text || v.value || JSON.stringify(v));
    return `${head('Approvals', 'Changes that need your OK before we publish them on your website.')}
    ${list.length ? list.map(i => `<section class="cl-card cl-approve"><header><div><span class="cl-chip">${esc(area_(i))}</span><h3>${esc(i.title)}</h3>${i.url ? `<small>${esc(i.url)}</small>` : ''}</div></header>
      ${i.before || i.after ? `<div class="cl-ba"><div><span>Now</span><p>${esc(txt(i.before)).slice(0, 600) || '—'}</p></div><div><span>Proposed</span><p>${esc(txt(i.after)).slice(0, 600) || '—'}</p></div></div>` : ''}
      <textarea id="cln_${i.id}" rows="2" placeholder="Optional note (required if you ask for changes)"></textarea>
      <div class="cl-actions"><button class="cl-btn pri" data-a="clApprove" data-id="${i.id}">${ico('check')} Approve</button><button class="cl-btn" data-a="clApprove" data-id="${i.id}" data-k="no">Ask for changes</button></div></section>`).join('')
      : card('All clear', empty('check', 'Nothing is waiting for your approval. We’ll let you know when something is ready.'))}`;
  }

  function vReports(){
    const D = data(); let ins = [];
    try{ if(typeof mrInsights === 'function' && typeof mrData === 'function') ins = mrInsights(mrData()); }catch(_){}
    const reps = (S.reports || []).slice(0, 8);
    return `${head('Reports', 'Your monthly summary. Download it as a PDF to share with your team.')}
    <div class="cl-actions" style="margin-bottom:16px"><button class="cl-btn pri" data-a="clPrint">${ico('list')} Download as PDF</button></div>
    <div class="cl-kpis">${kpi('Organic visitors / month', D.org ? fmt(D.org.cur) : '—', D.org ? delta(D.org.cur, D.org.prev) : null, D.R?.organic.slice(-12), '', '#1F6BFF')}${kpi('Keywords on page 1', D.t10 ? fmt(D.t10.cur) : '—', D.t10 ? delta(D.t10.cur, D.t10.prev) : null, D.top10.slice(-12), '', '#1F6BFF')}${kpi('AI visibility', D.ais ? D.ais.vis + '%' : '—', null, null, '', '#141414')}${kpi('Work delivered', fmt(D.done.length), null, null, '', '#0F8A3C')}</div>
    ${card('Highlights this period', ins.length ? `<ul class="cl-ins">${ins.map(x => `<li>${ico('spark')}<span>${esc(x.replace(/ — [^.]*(Keyword rankings page|Approvals)[^.]*\.?/g, '.'))}</span></li>`).join('')}</ul>` : empty('list', 'Your first summary will appear here at the end of the month.'))}
    ${reps.length ? card('Past reports', `<ul class="cl-list">${reps.map(r => `<li><span class="ph" style="--c:#1F6BFF">${esc(String(r.at || r.date || '').slice(0, 10))}</span><div><b>${esc(r.title || r.name || 'Report')}</b></div></li>`).join('')}</ul>`) : ''}`;
  }
  const VIEWS_CL = {cl_home: vHome, cl_growth: vGrowth, cl_ai: vAi, cl_work: vWork, cl_content: vContent, cl_approvals: vApprovals, cl_reports: vReports};
  Object.assign(VIEWS, VIEWS_CL);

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
      ['aivis', 'AI Visibility', 'spark', ai, 'Prompts tracked across AI assistants', 'Check answers'],
      ['technical', 'Site Audit', 'wrench', open('technical'), 'Open technical fixes', 'Run audit'],
      ['hblog', 'Blog', 'pen', blogStat ? `${blogStat.live}` : '—', blogStat ? (blogStat.blogs ? `Live posts · ${blogStat.total} in total` : 'No blog yet — create one') : 'Write, schedule and publish', 'Write'],
      ['keywords', 'Keywords & Rankings', 'key', kw, 'Keywords tracked', 'Rankings'],
    ];
    return `<section class="ov-sec"><header class="ov-sec-h"><h2>Core features</h2><p>Where the work happens</p></header>
      <div class="pm-stats">${cards.map(([v, n, ic, val, note, cta]) => pmStat({tone: 'mono', icon: ic, label: n, view: v, value: val, note, pill: cta})).join('')}</div></section>`;
  }

  function workload(items){
    const open = items.filter(i => i.flowState !== 'done'), by = {};
    open.forEach(i => { by[i.owner || ''] = (by[i.owner || ''] || 0) + 1; });
    const rows = Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 7); if(!rows.length) return empty('task', 'No open work assigned yet.');
    const max = rows[0][1], ai = open.filter(i => member(i.owner)?.type === 'ai').length;
    return `<div class="clo-areas">${rows.map(([id, n]) => { const m = member(id), isA = m?.type === 'ai', nm = m?.name || 'Unassigned';
      return `<div class="clo-wl" title="${esc(nm)}: ${n} open"><span class="wl-av ${isA ? 'ai' : m ? '' : 'none'}" aria-hidden="true">${esc(nm.replace(/^Dr\.? /, '').split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase())}</span><span class="l">${esc(nm)}</span><span class="t" aria-hidden="true"><i style="width:${100 * n / max}%;background:${isA ? '#141414' : m ? '#1F6BFF' : '#B8BEC8'}"></i></span><b>${n}</b></div>`; }).join('')}</div>
      <div class="clo-legend"><span><i style="background:#1F6BFF"></i>People</span><span><i style="background:#141414"></i>AI agents</span><span><i style="background:#B8BEC8"></i>Unassigned</span><span class="r">${pct(ai, open.length)}% of open work with AI</span></div>`;
  }

  // ---------------------------------------------------------------- brand charts (BRAND.md §6)
  // Solid = done, hatched = still open. Area colours follow the validated signal order (pink, blue, green, ink).
  const TONES = ['#FF4FA0', '#1F6BFF', '#0F8A3C', '#141414'];
  const pmCard = (title, body, extra = '', cls = '') => `<section class="pm-card ${cls}"><header><h3>${title}</h3>${extra}</header>${body}</section>`;
  const pmGo = view => `<button class="pm-go" data-a="go" data-x="${view}" aria-label="Open details">${PM_ARROW}</button>`;
  const isDone = i => i.flowState === 'done';

  function taskProgress(items){
    const a = {}; items.forEach(i => { const k = area_(i); a[k] = a[k] || {t: 0, d: 0}; a[k].t++; if(isDone(i)) a[k].d++; });
    const rows = Object.entries(a).sort((x, y) => y[1].t - x[1].t).slice(0, 4); // ponytail: top 4 areas only; the rest live on the Tasks board
    if(!rows.length) return empty('task', 'Work appears here once it is planned.');
    const D = items.filter(isDone).length, max = rows[0][1].t;
    return `<div class="pm-tp"><div class="pm-tp-top"><div><div class="pm-big">${pct(D, items.length)}%</div><small class="pm-sub">Average task progress · ${D} of ${items.length} done</small></div>
      <ul class="pm-legend">${rows.map(([k, v], i) => `<li><span class="pm-lchip" style="--c:${TONES[i]}" aria-hidden="true"></span><span>${esc(k)}</span><b>${pct(v.d, v.t)}%</b></li>`).join('')}</ul></div>
      <div class="pm-cols" role="img" aria-label="Tasks by area: ${rows.map(([k, v]) => `${esc(k)} ${v.d} of ${v.t} done`).join(', ')}">${rows.map(([k, v], i) =>
        `<div class="pm-col" style="--c:${TONES[i]};height:${Math.max(34, 100 * v.t / max)}%;z-index:${i + 1}" title="${esc(k)}: ${v.d} done of ${v.t}"><span class="pm-badge">${v.t}</span><i class="pm-hatch" style="height:${Math.min(82, 100 * (v.t - v.d) / v.t)}%"></i></div>`).join('')}</div></div>`;
  }

  function workStatus(items){
    const tot = items.length; if(!tot) return empty('task', 'Work appears here once it is planned.');
    const by = {}; items.forEach(i => { const p = phase(i); by[p] = (by[p] || 0) + 1; });
    const R = 54, SW = 14, C = 2 * Math.PI * R; let off = 0;
    const arcs = PHASES.map(([p, c]) => { const v = by[p] || 0; if(!v) return ''; const len = C * v / tot, dash = Math.max(.01, len - SW - 4);
      const s = `<circle r="${R}" cx="70" cy="70" fill="none" stroke="${c}" stroke-width="${SW}" stroke-linecap="round" stroke-dasharray="${dash} ${C - dash}" stroke-dashoffset="${-(off + (SW + 4) / 2)}" transform="rotate(-90 70 70)"><title>${p}: ${v}</title></circle>`; off += len; return s; }).join('');
    const live = by['Live & verified'] || 0;
    return `<div class="pm-ws"><div class="pm-donut"><span class="pm-flag"><i style="background:#0F8A3C" aria-hidden="true"></i>${live} live (${pct(live, tot)}%)</span>
      <svg viewBox="0 0 140 140" role="img" aria-label="Work by stage">${arcs}</svg><div class="pm-donut-c"><b>${fmt(tot)}</b><span>work items</span></div></div>
      <div class="pm-pbs">${PHASES.map(([p, c]) => `<div class="pm-pb" title="${p}: ${by[p] || 0} of ${tot}"><div class="pm-pb-h"><span>${p}</span><b>${by[p] || 0}<small>/${tot}</small></b></div><span class="pm-track"><i style="--c:${c};width:${pct(by[p] || 0, tot)}%"></i></span></div>`).join('')}</div></div>`;
  }

  // Smooth line through points (Catmull-Rom → cubic Bézier).
  const smooth = P => P.map((p, i) => { if(!i) return `M${p}`; const a = P[i - 2] || P[i - 1], b = P[i - 1], d = P[i + 1] || p;
    return `C${b[0] + (p[0] - a[0]) / 6},${b[1] + (p[1] - a[1]) / 6} ${p[0] - (d[0] - b[0]) / 6},${p[1] - (d[1] - b[1]) / 6} ${p}`; }).join('');
  function trend(R, D){
    const L = R.labels.slice(-6), V = R.organic.slice(-6), w = 320, h = 170, max = Math.max(...V) * 1.15 || 1, min = Math.min(...V) * .85;
    const P = V.map((v, i) => [Math.round(8 + i * (w - 16) / Math.max(1, V.length - 1)), Math.round(h - 14 - (h - 28) * (v - min) / (max - min || 1))]), last = P[P.length - 1];
    const dO = delta(D.org.cur, D.org.prev), dT = delta(D.t10.cur, D.t10.prev);
    const arrow = d => `<sup class="pm-d ${d >= 0 ? 'up' : 'bad'}">${d >= 0 ? '↑' : '↓'} ${Math.abs(d)}%</sup>`;
    return `<div class="pm-trend"><div class="pm-plot"><span class="pm-tag"><i aria-hidden="true"></i>Organic visitors / month</span>
      <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Organic visitors, last ${V.length} months">${[.25, .5, .75].map(f => `<line x1="0" x2="${w}" y1="${h * f}" y2="${h * f}" class="g"/>`).join('')}
        <line x1="${last[0]}" x2="${last[0]}" y1="0" y2="${h}" class="v"/><path d="${smooth(P)}" fill="none" stroke="#1F6BFF" stroke-width="2"/>
        <circle cx="${last[0]}" cy="${last[1]}" r="5" fill="#1F6BFF" stroke="#fff" stroke-width="2"/>${P.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="12" fill="transparent"><title>${esc(L[i])}: ${fmt(V[i])} visitors</title></circle>`).join('')}</svg>
      <div class="pm-days">${L.map((l, i) => `<span class="${i === L.length - 1 ? 'on' : ''}">${esc(String(l).slice(0, 3))}</span>`).join('')}</div></div>
      <div class="pm-pair"><div><small>Monthly visitors</small><b>${fmt(D.org.cur)}${arrow(dO)}</b></div><div><small>Page-1 keywords</small><b>${fmt(D.t10.cur)}${arrow(dT)}</b></div></div></div>`;
  }

  // Team Overview: the reference's chart row (progress · status · trend), then the supporting panels.
  function teamInsights(){
    const items = S.items || [], D = data(), R = D.R;
    const third = R ? pmCard('Search trend', trend(R, D), pmGo('keywords')) : pmCard('Team workload', workload(items), pmGo('team'));
    return `<section class="ov-sec ov-ins"><header class="ov-sec-h"><h2>Performance & delivery</h2><p>Search results and where the work stands</p></header>
      <div class="pm-row">${pmCard('Task progress', taskProgress(items), pmGo('tasks'))}${pmCard('Work status', workStatus(items), pmGo('tasks'))}${third}</div>
      <div class="pm-row">${R ? pmCard('Keyword positions', rankSplit(R), pmGo('keywords')) : ''}${R ? pmCard('Team workload', workload(items), pmGo('team')) : ''}${pmCard('AI answer visibility', aiSummary(), pmGo('aivis'))}</div></section>`;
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
    return `<div class="cl-brand"><i>${esc(name[0])}</i><div><b>${esc(name)}</b><span>Client portal</span></div></div>
      <div class="cl-nav">${CV.map(([v, l, ic]) => `<button class="navi ${S.view === v ? 'on' : ''}" data-a="go" data-x="${v}">${ico(ic)}<span>${l}</span>${v === 'cl_approvals' && ap ? `<span class="cnt">${ap}</span>` : ''}</button>`).join('')}</div>
      ${m ? `<div class="cl-manager"><span class="av">${esc(m.name.replace('Dr. ', '').split(' ').map(x => x[0]).join('').slice(0, 2))}</span><div><small>Your account manager</small><b>${esc(m.name)}</b></div></div>` : ''}`;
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
    const pick = (!LOCKED || LOGIN?.role === 'client') && projects.length > 1 ? `<select data-ch="proj2" aria-label="Client" class="cl-proj">${projects.map(p => opt(p.id, p.name, ROOT.cur.p)).join('')}</select>` : '';
    return `<button class="btn menu" data-a="menu" aria-label="Menu">${ico('menu')}</button><div class="cl-top-t"><b>${esc((CV.find(c => c[0] === S.view) || CV[0])[1])}</b><span>${esc(S.project.name)} · updated ${new Date().toLocaleDateString('en-IN', {day: 'numeric', month: 'short'})}</span></div>
      <span class="sp"></span>${pick}<button class="cl-btn" data-a="clPrint">${ico('list')} Download report</button>${switcher()}`;
  };

  // ---------------------------------------------------------------- render guard + actions
  const prevRender = render;
  render = function(){
    document.body.classList.toggle('gq-rail', !isClient() && rail());
    if(isClient()){
      S.ui.clientView = false; S.ui.openItem = null; S.ui.notifOpen = false;
      if(!CV_IDS.has(S.view)) S.view = 'cl_home';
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
    clApprove: async d => {
      const it = (S.items || []).find(i => i.id === d.id); if(!it) return;
      const note = (document.getElementById('cln_' + it.id)?.value || '').trim();
      if(d.k === 'no' && !note){ toast('Please write what you would like changed'); return 'norender'; }
      let cl = S.team.find(m => m.perm === 'client');
      if(!cl){ cl = {id: 'CL' + (++S.seq), name: S.project.name + ' (client)', role: 'Client', type: 'human', perm: 'client', active: true, team: 'Client'}; S.team.push(cl); }
      const prev = S.actor; S.actor = cl.id;
      try{ await stageAction(it, d.k === 'no' ? 'reject' : 'approve', {note: note || 'Approved by client'}); } finally { S.actor = prev; }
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
      ${link ? `<div class="row" style="gap:6px"><span>Set-password link for <b>${esc(link.email)}</b>:</span><input type="text" readonly value="${esc(link.url)}" style="flex:1;min-width:260px" onfocus="this.select()" aria-label="Set-password link"></div>` : ''}
      <div class="tbl"><table><thead><tr><th>Member</th><th>Email</th><th>Login role</th><th>Status</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="5" class="faint">Invite members above to give them logins.</td></tr>'}</tbody></table></div></div>`;
  };
})();
