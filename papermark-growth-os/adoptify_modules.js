// ===================== Papermark · Adoptify specialist modules (adoptify_modules.js) =====================
// Six modules for the Adoptify SEO skills that had no home in the app:
//   adlocal  Local SEO            ← local-seo-intelligence
//   adpseo   Programmatic SEO     ← programmatic-seo-intelligence
//   adshop   Shopify & ecommerce  ← shopify-ecommerce-seo-intelligence
//   adcro    Conversion (SEO+CRO) ← seo-conversion-intelligence
//   adexp    SEO experiments      ← seo-experimentation-intelligence
//   adloop   Growth loop          ← seo-growth-loop-engine
// Each works in the browser on the project's own data (saved with the project, S.adx), shows the skill that powers it
// and the tools it needs, and copies a ready prompt that runs the skill in Claude with this project's numbers.
(function(){
  const SKID = id => id + '-16-12-2026-adoptify';
  const sv = () => { try{ save(); }catch(_){ } };
  const tt = m => { try{ toast(m); }catch(_){ } };
  const num = v => { const n = parseFloat(String(v ?? '').replace(/,/g, '')); return isFinite(n) ? n : 0; };
  const f0 = n => Math.round(n || 0).toLocaleString('en-IN');
  const f1 = n => (Math.round((n || 0) * 10) / 10).toLocaleString('en-IN');
  const pc = n => (Math.round((n || 0) * 1000) / 10) + '%';
  const today = () => new Date().toISOString().slice(0, 10);
  const daysSince = d => d ? Math.floor((Date.now() - new Date(d).getTime()) / 864e5) : Infinity;
  const host = () => String(S?.project?.domain || '').replace(/^https?:\/\//, '').replace(/\/.*$/, '');
  const pageUrl = p => p.url || p.u || p.path || '';
  const pageGsc = p => p.gsc || p.g || {};
  const pageFlags = p => p.flags || p.f || p;
  const X = () => (S.adx = S.adx || {});
  const UI = () => (S.ui.adx = S.ui.adx || {});

  // ---------------------------------------------------------------- shared bits
  const tbl = (head, rows, emptyMsg = 'Nothing yet') => `<div class="tbl"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('') || `<tr><td colspan="${head.length}" class="faint">${emptyMsg}</td></tr>`}</tbody></table></div>`;
  const inp = (path, v, o = {}) => `<input type="${o.type || 'text'}" data-adx="${path}" ${o.num ? 'data-num="1"' : ''} value="${esc(v ?? '')}" ${o.ph ? `placeholder="${esc(o.ph)}"` : ''} style="${o.w ? 'width:' + o.w : ''}">`;
  const sel = (path, v, opts) => `<select data-adx="${path}">${opts.map(o => { const [val, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(val)}" ${String(v) === String(val) ? 'selected' : ''}>${esc(l)}</option>`; }).join('')}</select>`;
  const chk = (path, on) => `<input type="checkbox" data-adx="${path}" data-bool="1" ${on ? 'checked' : ''}>`;
  const kpi = (v, l, c = '') => `<div class="card kpi"><span class="v" ${c ? `style="color:var(--${c})"` : ''}>${v}</span><span class="l">${l}</span></div>`;
  const tabs = (key, list) => { const cur = UI()[key] || list[0][0]; return `<div class="tabs" role="tablist">${list.map(([k, l]) => `<button class="tab ${cur === k ? 'on' : ''}" role="tab" aria-selected="${cur === k}" data-a="adxTab" data-k="${key}" data-x="${k}">${esc(l)}</button>`).join('')}</div>`; };
  const curTab = (key, def) => UI()[key] || def;
  const status = (ok, warn) => ok ? '<span class="pill ok">Pass</span>' : warn ? '<span class="pill warn">Check</span>' : '<span class="pill bad">Fix</span>';

  function head(title, sub, skill, mcp, ext, prompt){
    return `<div class="hd"><div><h2>${esc(title)}</h2><p class="muted">${esc(sub)}</p></div>
      <div class="row"><button class="btn sm ai" data-a="adxPrompt" data-x="${prompt}" title="Copies a prompt that runs this skill in Claude with this project's data">Copy Claude prompt</button></div></div>
      <div class="note open" style="display:block">Powered by skill <b class="mono">${esc(SKID(skill))}</b> · Connectors: ${mcp.map(t => `<span class="pill ai">${esc(t)}</span>`).join(' ') || '<span class="faint">none needed</span>'} · Tools: ${ext.map(t => `<span class="pill">${esc(t)}</span>`).join(' ')}</div>`;
  }

  // two-way binding: data-adx="a.b.0.c" → S.adx.a.b[0].c
  function setPath(path, val){
    const ks = path.split('.'); let o = X();
    for(let i = 0; i < ks.length - 1; i++){ const k = ks[i]; if(o[k] == null) o[k] = /^\d+$/.test(ks[i + 1]) ? [] : {}; o = o[k]; }
    o[ks[ks.length - 1]] = val;
  }
  document.addEventListener('change', e => {
    const el = e.target.closest && e.target.closest('[data-adx]'); if(!el) return;
    const v = el.dataset.bool ? el.checked : el.dataset.num ? num(el.value) : el.value;
    setPath(el.dataset.adx, v); sv(); render();
  });

  const PROMPTS = {};
  ACT.adxTab = d => { UI()[d.k] = d.x; render(); };
  ACT.adxPrompt = d => {
    const p = PROMPTS[d.x] ? PROMPTS[d.x]() : '';
    const done = () => tt('Prompt copied. Paste it into Claude.');
    try{ navigator.clipboard.writeText(p).then(done, () => { UI().promptText = p; render(); }); }catch(_){ UI().promptText = p; render(); }
  };
  const proj = () => `Project: ${S.project?.name || ''} (${host()})${S.project?.city ? ', ' + S.project.city : ''}. Industry: ${S.project?.industry || 'n/a'}.`;
  const csvDl = (name, rows) => {
    const q = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const url = URL.createObjectURL(new Blob([rows.map(r => r.map(q).join(',')).join('\n')], {type: 'text/csv'}));
    const a = Object.assign(document.createElement('a'), {href: url, download: name}); document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };
  function parseCsv(t){
    const rows = []; let row = [], cell = '', q = false;
    for(let i = 0; i < t.length; i++){
      const c = t[i];
      if(q){ if(c === '"'){ if(t[i + 1] === '"'){ cell += '"'; i++; } else q = false; } else cell += c; }
      else if(c === '"') q = true;
      else if(c === ','){ row.push(cell); cell = ''; }
      else if(c === '\n' || c === '\r'){ if(c === '\r' && t[i + 1] === '\n') i++; row.push(cell); rows.push(row); row = []; cell = ''; }
      else cell += c;
    }
    if(cell || row.length){ row.push(cell); rows.push(row); }
    const h = (rows.shift() || []).map(s => s.trim());
    return rows.filter(r => r.some(x => x.trim())).map(r => Object.fromEntries(h.map((k, i) => [k, (r[i] || '').trim()])));
  }
  const words = s => String(s || '').replace(/<[^>]+>/g, ' ').split(/\s+/).filter(Boolean);

  // ================================================================ 1. LOCAL SEO
  const GBP_CHECKS = ['Primary category is the main service', 'Secondary categories added', 'Business description (up to 750 characters)', 'Every service listed with a description', 'Opening hours + holiday hours set', 'Photos added in the last 30 days', 'A post in the last 7 days', 'Questions & answers seeded', 'Every review replied to', 'Booking / appointment link', 'Website link has UTM tags', 'Name, address, phone match the website exactly'];
  const DIRS = ['Google Business Profile', 'Bing Places', 'Apple Business Connect', 'Facebook', 'Justdial', 'Practo', 'Sulekha', 'Yellow Pages', 'Yelp', 'Foursquare'];
  function seedLocal(){
    const L = X().local; if(L) return L;
    const P = S.project || {}, locPages = (S.pages || []).filter(p => /\/locations?\//.test(pageUrl(p)));
    const names = locPages.length ? locPages.map(p => (p.title || pageUrl(p)).replace(/\s*\|.*$/, '').replace(/^Dentist in /i, '')) : [P.city || 'Main location'];
    const demo = typeof isDemo === 'function' && isDemo();
    let seed = 11; const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    return (X().local = {
      kw: (P.industry || '').toLowerCase().includes('dental') ? 'dentist near me' : 'near me',
      locs: names.map((n, i) => ({name: n, address: i === 0 ? (P.address || '') : '', phone: P.phone || '', category: '', rating: demo ? +(4.3 + r() * 0.6).toFixed(1) : 0, reviews: demo ? Math.round(80 + r() * 300) : 0,
        perMonth: demo ? [0, 0, 0, 0, 0, 0].map(() => Math.round(2 + r() * 12)) : [0, 0, 0, 0, 0, 0], checks: GBP_CHECKS.map((_, k) => demo ? r() > 0.45 : false)})),
      cit: DIRS.map(d => ({dir: d, listed: demo ? (r() > 0.3 ? 'yes' : 'no') : 'unknown', nap: demo ? (r() > 0.7 ? 'mismatch' : 'match') : 'unknown', url: ''})),
      grid: Array.from({length: 25}, (_, k) => demo ? (() => { const x = k % 5 - 2, y = Math.floor(k / 5) - 2, d = Math.hypot(x, y); return Math.min(20, Math.max(1, Math.round(1 + d * 3 + r() * 4))); })() : ''),
      rivals: demo ? [{n: 'smilecare.example', rank: 2, reviews: 410, rating: 4.7}, {n: 'dentalhub.example', rank: 3, reviews: 260, rating: 4.5}] : [],
      li: 0,
    });
  }
  function vLocal(){
    const L = seedLocal(), t = curTab('local', 'gbp'), li = Math.min(L.li || 0, L.locs.length - 1), loc = L.locs[li];
    const gbpScore = l => Math.round(100 * l.checks.filter(Boolean).length / GBP_CHECKS.length);
    const g = L.grid.map(num).filter(Boolean), avg = g.length ? g.reduce((a, b) => a + b, 0) / g.length : 0, top3 = g.length ? g.filter(v => v <= 3).length / g.length : 0;
    const citBad = L.cit.filter(c => c.listed !== 'yes' || c.nap === 'mismatch').length;
    const vel = l => l.perMonth.reduce((a, b) => a + num(b), 0) / 6;
    let body = '';
    if(t === 'gbp') body = `<div class="row"><label class="f">Location${sel('local.li', li, L.locs.map((l, i) => [i, l.name]))}</label><button class="btn sm" data-a="adxLocAdd">+ Add location</button></div>
      <div class="grid g2"><div class="card flat col"><h3>Profile details</h3><div class="fields">
        <label class="f">Name${inp(`local.locs.${li}.name`, loc.name)}</label><label class="f">Phone${inp(`local.locs.${li}.phone`, loc.phone)}</label>
        <label class="f" style="grid-column:1/-1">Address${inp(`local.locs.${li}.address`, loc.address)}</label><label class="f">Primary category${inp(`local.locs.${li}.category`, loc.category, {ph: 'e.g. Dentist'})}</label>
        <label class="f">Rating${inp(`local.locs.${li}.rating`, loc.rating, {num: 1, type: 'number'})}</label><label class="f">Reviews${inp(`local.locs.${li}.reviews`, loc.reviews, {num: 1, type: 'number'})}</label></div>
        ${S.project?.phone && loc.phone && loc.phone.replace(/\D/g, '') !== S.project.phone.replace(/\D/g, '') ? '<div class="gate">Phone differs from the project phone: check NAP consistency.</div>' : ''}</div>
        <div class="card flat col"><div class="hd"><h3>GBP optimisation checklist</h3><b>${gbpScore(loc)}/100</b></div>
        ${GBP_CHECKS.map((c, k) => `<label class="row" style="gap:8px">${chk(`local.locs.${li}.checks.${k}`, loc.checks[k])}<span>${esc(c)}</span></label>`).join('')}</div></div>`;
    if(t === 'grid'){
      const col = v => !v ? 'var(--soft)' : v <= 3 ? 'var(--ok)' : v <= 10 ? 'var(--warn)' : 'var(--bad)';
      body = `<div class="row"><label class="f">Keyword${inp('local.kw', L.kw)}</label><span class="faint">5 × 5 grid around the location. Type the map-pack rank seen at each point (Grid My Business fills it when connected).</span></div>
        <div style="display:grid;grid-template-columns:repeat(5,64px);gap:6px">${L.grid.map((v, k) => `<div style="background:${col(num(v))};border-radius:8px;padding:6px;text-align:center;${k === 12 ? 'outline:3px solid var(--dark)' : ''}"><input data-adx="local.grid.${k}" data-num="1" value="${esc(v)}" style="width:40px;text-align:center;font-weight:800" aria-label="Rank at point ${k + 1}"></div>`).join('')}</div>
        <div class="grid g3">${kpi(g.length ? f1(avg) : '—', 'Average map rank')}${kpi(pc(top3), 'Share of points in top 3', top3 >= .5 ? 'ok' : 'warn')}${kpi(g.filter(v => v > 10).length, 'Points out of top 10', 'bad')}</div>
        <h3>Map-pack competitors</h3>${tbl(['Competitor', 'Rank at centre', 'Reviews', 'Rating', ''], L.rivals.map((c, i) => `<tr><td>${inp(`local.rivals.${i}.n`, c.n)}</td><td>${inp(`local.rivals.${i}.rank`, c.rank, {num: 1, w: '60px'})}</td><td>${inp(`local.rivals.${i}.reviews`, c.reviews, {num: 1, w: '80px'})}</td><td>${inp(`local.rivals.${i}.rating`, c.rating, {num: 1, w: '60px'})}</td><td><button class="btn sm ghost" data-a="adxDel" data-x="local.rivals" data-i="${i}">Remove</button></td></tr>`))}
        <button class="btn sm" data-a="adxAdd" data-x="local.rivals">+ Add competitor</button>`;
    }
    if(t === 'cit') body = tbl(['Directory', 'Listed', 'NAP', 'Listing URL', ''], L.cit.map((c, i) => `<tr><td>${inp(`local.cit.${i}.dir`, c.dir)}</td><td>${sel(`local.cit.${i}.listed`, c.listed, [['yes', 'Yes'], ['no', 'No'], ['unknown', 'Unknown']])}</td><td>${sel(`local.cit.${i}.nap`, c.nap, [['match', 'Match'], ['mismatch', 'Mismatch'], ['unknown', 'Unknown']])}</td><td>${inp(`local.cit.${i}.url`, c.url, {ph: 'https://'})}</td><td>${c.listed === 'yes' && c.nap === 'match' ? status(true) : status(false, c.listed === 'unknown')}</td></tr>`)) + `<button class="btn sm" data-a="adxAdd" data-x="local.cit">+ Add directory</button>`;
    if(t === 'rev'){
      const mon = Array.from({length: 6}, (_, k) => new Date(new Date().getFullYear(), new Date().getMonth() - 5 + k, 1).toLocaleDateString('en-IN', {month: 'short'}));
      const lead = Math.max(0, ...L.rivals.map(c => num(c.reviews)));
      body = tbl(['Location', ...mon, 'Per month', 'Total', 'Gap to top rival', 'Months to close'], L.locs.map((l, i) => { const v = vel(l), gap = Math.max(0, lead - num(l.reviews));
        return `<tr><td><b>${esc(l.name)}</b></td>${l.perMonth.map((m, k) => `<td>${inp(`local.locs.${i}.perMonth.${k}`, m, {num: 1, w: '52px'})}</td>`).join('')}<td class="num">${f1(v)}</td><td class="num">${f0(l.reviews)}</td><td class="num">${gap ? f0(gap) : '—'}</td><td class="num">${gap ? (v ? f1(gap / v) : '∞') : '—'}</td></tr>`; }))
        + `<p class="note open" style="display:block">Review velocity matters more than the total: aim for a steady flow every month rather than bursts.</p>`;
    }
    PROMPTS.local = () => `Use the skill ${SKID('local-seo-intelligence')}. ${proj()}\nRun a local SEO audit and a 90-day plan.\nLocations:\n${L.locs.map(l => `- ${l.name}: ${l.address}, ${l.phone}; category ${l.category || '?'}; ${l.reviews} reviews, ${l.rating}★, ${f1(vel(l))}/month; GBP checklist ${gbpScore(l)}/100; missing: ${GBP_CHECKS.filter((_, k) => !l.checks[k]).join('; ')}`).join('\n')}\nGeo-grid for "${L.kw}": average rank ${f1(avg)}, ${pc(top3)} of points in top 3.\nCitations not listed or mismatched: ${L.cit.filter(c => c.listed !== 'yes' || c.nap === 'mismatch').map(c => c.dir).join(', ') || 'none'}.\nCompetitors: ${L.rivals.map(c => `${c.n} (rank ${c.rank}, ${c.reviews} reviews, ${c.rating}★)`).join('; ') || 'none'}.`;
    return `<div class="col" style="gap:14px">${head('Local SEO', 'Google Business Profile, map pack, citations and reviews for every location.', 'local-seo-intelligence', ['Grid My Business', 'Ahrefs', 'AWR'], ['Google Business Profile', 'BrightLocal / Whitespark'], 'local')}
      <div class="grid g4">${kpi(L.locs.length, 'Locations')}${kpi(Math.round(L.locs.reduce((a, l) => a + gbpScore(l), 0) / L.locs.length) + '/100', 'Avg GBP score')}${kpi(g.length ? f1(avg) : '—', 'Avg map rank')}${kpi(citBad, 'Citations to fix', citBad ? 'bad' : 'ok')}</div>
      ${tabs('local', [['gbp', 'Business profile'], ['grid', 'Geo-grid & competitors'], ['cit', 'Citations / NAP'], ['rev', 'Reviews']])}${body}</div>`;
  }
  ACT.adxLocAdd = () => { const L = seedLocal(); L.locs.push({name: 'New location', address: '', phone: '', category: '', rating: 0, reviews: 0, perMonth: [0, 0, 0, 0, 0, 0], checks: GBP_CHECKS.map(() => false)}); L.li = L.locs.length - 1; sv(); render(); };
  const BLANK = {'local.rivals': {n: '', rank: '', reviews: 0, rating: 0}, 'local.cit': {dir: '', listed: 'unknown', nap: 'unknown', url: ''}, 'pseo.rows': {area: '', landmark: '', distance: '', fact: '', custom: ''}};
  const getPath = p => p.split('.').reduce((o, k) => o?.[k], X());
  ACT.adxAdd = d => { const a = getPath(d.x); if(Array.isArray(a)){ a.push(JSON.parse(JSON.stringify(BLANK[d.x] || {}))); sv(); render(); } };
  ACT.adxDel = d => { const a = getPath(d.x); if(Array.isArray(a)){ a.splice(+d.i, 1); sv(); render(); } };

  // ================================================================ 2. PROGRAMMATIC SEO
  function seedPseo(){
    if(X().pseo) return X().pseo;
    const P = S.project || {}, demo = typeof isDemo === 'function' && isDemo();
    return (X().pseo = {
      url: '/dentist-in-{area}/', title: 'Dentist in {area} | ' + (P.name || '{brand}'), h1: 'Dentist in {area}',
      body: `Looking for a dentist in {area}? ${P.name || 'Our clinic'} is {distance} from {landmark}. {fact} We offer check-ups, implants, root canals and whitening with same-week appointments. {custom}`,
      minUnique: 30, maxSim: 70, minWords: 300,
      rows: demo ? [
        {area: 'Khar West', landmark: 'Khar station', distance: '6 minutes', fact: 'Many Khar patients visit us for evening appointments after work.', custom: ''},
        {area: 'Santacruz', landmark: 'Santacruz station', distance: '12 minutes', fact: '', custom: ''},
        {area: 'Juhu', landmark: 'Juhu beach', distance: '15 minutes', fact: 'Parking is free for Juhu patients at our Hill Road clinic.', custom: 'Our Juhu patients often ask about Invisalign for teenagers, which we fit in two visits.'},
        {area: 'Bandra West', landmark: 'Bandra station', distance: '4 minutes', fact: '', custom: ''},
      ] : [],
    });
  }
  function pseoPages(Pz){
    const fill = (tpl, r) => tpl.replace(/\{(\w+)\}/g, (_, k) => k === 'brand' ? (S.project?.name || '') : (r[k] || ''));
    const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
    const staticToks = new Set(words(Pz.body.replace(/\{\w+\}/g, ' ')).map(w => w.toLowerCase()));
    const pages = Pz.rows.map(r => {
      const body = fill(Pz.body, r), toks = words(body).map(w => w.toLowerCase());
      const varToks = toks.filter(w => !staticToks.has(w)).length;
      return {r, url: Pz.url.replace(/\{(\w+)\}/g, (_, k) => slug(r[k] || '')), title: fill(Pz.title, r), h1: fill(Pz.h1, r), words: toks.length, uniq: toks.length ? varToks / toks.length : 0, set: new Set(toks)};
    });
    pages.forEach((p, i) => { p.sim = 0; pages.forEach((q, j) => { if(i === j) return; const inter = [...p.set].filter(w => q.set.has(w)).length, uni = new Set([...p.set, ...q.set]).size; p.sim = Math.max(p.sim, uni ? inter / uni : 0); }); });
    const existing = new Set((S.pages || []).map(pageUrl)), titles = {};
    pages.forEach(p => { titles[p.title] = (titles[p.title] || 0) + 1; });
    pages.forEach(p => {
      p.issues = [];
      if(p.uniq * 100 < Pz.minUnique) p.issues.push(`Only ${pc(p.uniq)} unique words`);
      if(p.sim * 100 > Pz.maxSim) p.issues.push(`${pc(p.sim)} like another page`);
      if(p.words < Pz.minWords) p.issues.push(`${p.words} words (min ${Pz.minWords})`);
      if(!p.r.fact) p.issues.push('No local fact');
      if(existing.has(p.url)) p.issues.push('URL already exists');
      if(titles[p.title] > 1) p.issues.push('Duplicate title');
      p.ok = !p.issues.length; p.index = p.ok ? 'index' : p.issues.some(x => /URL already|Duplicate/.test(x)) ? 'merge' : 'noindex';
    });
    return pages;
  }
  function vPseo(){
    const Pz = seedPseo(), pages = pseoPages(Pz), t = curTab('pseo', 'tpl'), pass = pages.filter(p => p.ok).length;
    let body = '';
    if(t === 'tpl') body = `<div class="card flat col"><h3>Template</h3><div class="fields">
        <label class="f">URL pattern${inp('pseo.url', Pz.url)}</label><label class="f">Title${inp('pseo.title', Pz.title)}</label><label class="f">H1${inp('pseo.h1', Pz.h1)}</label></div>
        <label class="f">Body template (variables: {area} {landmark} {distance} {fact} {custom} {brand})<textarea data-adx="pseo.body" rows="4">${esc(Pz.body)}</textarea></label>
        <div class="fields"><label class="f">Min unique words %${inp('pseo.minUnique', Pz.minUnique, {num: 1, type: 'number'})}</label><label class="f">Max similarity %${inp('pseo.maxSim', Pz.maxSim, {num: 1, type: 'number'})}</label><label class="f">Min words / page${inp('pseo.minWords', Pz.minWords, {num: 1, type: 'number'})}</label></div></div>
        <h3>Variable data (one row = one page)</h3>${tbl(['Area', 'Landmark', 'Distance', 'Local fact (real, checked)', 'Extra unique copy', ''], Pz.rows.map((r, i) => `<tr><td>${inp(`pseo.rows.${i}.area`, r.area)}</td><td>${inp(`pseo.rows.${i}.landmark`, r.landmark)}</td><td>${inp(`pseo.rows.${i}.distance`, r.distance, {w: '100px'})}</td><td>${inp(`pseo.rows.${i}.fact`, r.fact)}</td><td>${inp(`pseo.rows.${i}.custom`, r.custom)}</td><td><button class="btn sm ghost" data-a="adxDel" data-x="pseo.rows" data-i="${i}">Remove</button></td></tr>`))}
        <div class="row"><button class="btn sm" data-a="adxAdd" data-x="pseo.rows">+ Add row</button><label class="btn sm">Import CSV (area, landmark, distance, fact, custom)<input type="file" accept=".csv,text/csv" id="adx_pseo_csv" hidden></label></div>`;
    if(t === 'qa') body = tbl(['URL', 'Title', 'Words', 'Unique', 'Max similarity', 'Issues', 'Index plan'], pages.map(p => `<tr><td class="mono">${esc(p.url)}</td><td>${esc(p.title)}</td><td class="num">${p.words}</td><td class="num">${pc(p.uniq)}</td><td class="num">${pc(p.sim)}</td><td>${p.ok ? status(true) : p.issues.map(x => `<div>${esc(x)}</div>`).join('')}</td><td><span class="pill ${p.index === 'index' ? 'ok' : p.index === 'merge' ? 'warn' : 'bad'}">${p.index}</span></td></tr>`), 'Add rows on the Template tab')
      + `<div class="row"><button class="btn sm" data-a="adxPseoCsv">Download page plan CSV</button><span class="faint">Only "index" pages go in the sitemap. Add them in batches and watch indexing before the next batch.</span></div>`;
    PROMPTS.pseo = () => `Use the skill ${SKID('programmatic-seo-intelligence')}. ${proj()}\nQuality-gate this programmatic page set before launch.\nURL pattern ${Pz.url}; title "${Pz.title}"; body template: ${Pz.body}\nRules: unique ≥ ${Pz.minUnique}%, similarity ≤ ${Pz.maxSim}%, ≥ ${Pz.minWords} words.\nPages:\n${pages.map(p => `- ${p.url}: ${p.words} words, ${pc(p.uniq)} unique, ${pc(p.sim)} max similarity, plan ${p.index}${p.issues.length ? ' — ' + p.issues.join('; ') : ''}`).join('\n')}\nExisting site URLs: ${(S.pages || []).map(pageUrl).join(', ')}`;
    return `<div class="col" style="gap:14px">${head('Programmatic SEO', 'Plan and quality-gate pages made at scale from a template plus real data.', 'programmatic-seo-intelligence', [], ['Screaming Frog', 'Google Search Console', 'Rich Results Test'], 'pseo')}
      <div class="grid g4">${kpi(pages.length, 'Pages planned')}${kpi(pass, 'Pass the quality gate', 'ok')}${kpi(pages.length - pass, 'Need work', pages.length - pass ? 'bad' : 'ok')}${kpi(pages.length ? pc(pages.reduce((a, p) => a + p.uniq, 0) / pages.length) : '—', 'Avg unique words')}</div>
      ${tabs('pseo', [['tpl', 'Template & data'], ['qa', 'Quality gate & index plan']])}${body}</div>`;
  }
  ACT.adxPseoCsv = () => { const pages = pseoPages(seedPseo()); csvDl('programmatic-page-plan.csv', [['URL', 'Title', 'H1', 'Words', 'Unique %', 'Max similarity %', 'Index plan', 'Issues']].concat(pages.map(p => [p.url, p.title, p.h1, p.words, Math.round(p.uniq * 100), Math.round(p.sim * 100), p.index, p.issues.join('; ')]))); };
  document.addEventListener('change', e => {
    if(e.target.id !== 'adx_pseo_csv' || !e.target.files?.[0]) return;
    e.target.files[0].text().then(t => { const rows = parseCsv(t); const Pz = seedPseo(); rows.forEach(r => Pz.rows.push({area: r.area || r.Area || '', landmark: r.landmark || r.Landmark || '', distance: r.distance || r.Distance || '', fact: r.fact || r.Fact || '', custom: r.custom || r.Custom || ''})); sv(); render(); tt(rows.length + ' rows added'); });
  });

  // ================================================================ 3. SHOPIFY & ECOMMERCE
  const SHOP_CHECKS = [
    ['Product links point to /products/handle, not /collections/x/products/handle', 'Internal links'],
    ['Canonical on collection-scoped product URLs points to /products/handle', 'Canonicals'],
    ['Tag-filtered collection pages (/collections/x/tag) are noindex or canonicalised', 'Index bloat'],
    ['Vendor and type pages (/collections/vendors?q=) blocked or noindex', 'Index bloat'],
    ['Faceted filter URLs (?filter.) not crawlable at scale', 'Crawl budget'],
    ['robots.txt.liquid customised only where needed', 'Robots'],
    ['Sitemap includes products, collections, pages and blogs only', 'Sitemap'],
    ['Variant URLs (?variant=) canonical to the product', 'Variants'],
    ['Product schema: price, availability, reviews, GTIN', 'Schema'],
    ['Collection pages have 150+ words of unique intro copy', 'Content'],
    ['Out-of-stock products stay live with alternatives (not deleted)', 'Lifecycle'],
    ['Deleted products 301 to the closest collection', 'Redirects'],
    ['Review app outputs aggregateRating in JSON-LD', 'Schema'],
    ['Theme scripts and apps pass Core Web Vitals on product pages', 'Speed'],
  ];
  function seedShop(){
    if(X().shop) return X().shop;
    const demo = typeof isDemo === 'function' && isDemo();
    return (X().shop = {checks: SHOP_CHECKS.map(() => ({st: 'unknown', note: ''})), items: demo ? [
      {Handle: 'electric-toothbrush-pro', Title: 'Electric Toothbrush Pro', 'SEO Title': '', 'SEO Description': '', 'Image Alt Text': '', Body: 'Rechargeable sonic toothbrush with 3 modes.', Variants: 3, Type: 'Product'},
      {Handle: 'whitening-kit', Title: 'Whitening Kit', 'SEO Title': 'Teeth Whitening Kit for Home Use | Dentist-Approved Gel and LED Tray', 'SEO Description': 'Whiten teeth at home.', 'Image Alt Text': 'Whitening kit with LED tray', Body: words('x '.repeat(220)).join(' '), Variants: 1, Type: 'Product'},
      {Handle: 'floss-picks', Title: 'Floss Picks', 'SEO Title': 'Floss Picks (100 pack)', 'SEO Description': 'Mint floss picks for daily cleaning between teeth, 100 per pack, gentle on gums and easy to hold.', 'Image Alt Text': '', Body: 'Pack of 100.', Variants: 2, Type: 'Product'},
      {Handle: 'oral-care', Title: 'Oral Care', 'SEO Title': 'Floss Picks (100 pack)', 'SEO Description': '', 'Image Alt Text': '', Body: '', Variants: 0, Type: 'Collection'},
    ] : []});
  }
  function shopIssues(it, dupe){
    const st = it['SEO Title'] || '', sd = it['SEO Description'] || '', out = [];
    if(!st) out.push('No SEO title (uses product title)'); else if(st.length > 60) out.push(`SEO title ${st.length} chars`);
    if(!sd) out.push('No meta description'); else if(sd.length < 70) out.push(`Description ${sd.length} chars (short)`); else if(sd.length > 160) out.push(`Description ${sd.length} chars (long)`);
    if(st && dupe[st] > 1) out.push('Duplicate SEO title');
    if(it.Type !== 'Collection' && !it['Image Alt Text']) out.push('Image alt missing');
    const w = words(it.Body || it['Body (HTML)']).length; if(w < (it.Type === 'Collection' ? 150 : 50)) out.push(`Thin copy (${w} words)`);
    return out;
  }
  function vShop(){
    const Sh = seedShop(), t = curTab('shop', 'cat'), dupe = {};
    Sh.items.forEach(i => { const k = i['SEO Title']; if(k) dupe[k] = (dupe[k] || 0) + 1; });
    const rows = Sh.items.map(i => ({i, iss: shopIssues(i, dupe)})), bad = rows.filter(r => r.iss.length).length;
    const ch = Sh.checks, chBad = ch.filter(c => c.st === 'issue').length, chOk = ch.filter(c => c.st === 'ok').length;
    let body = '';
    if(t === 'cat') body = `<div class="row"><label class="btn sm pri">Import Shopify product CSV<input type="file" accept=".csv,text/csv" id="adx_shop_csv" hidden></label><span class="faint">Shopify Admin → Products → Export. Collections can be added with Type = Collection.</span>${Sh.items.length ? '<button class="btn sm ghost" data-a="adxShopClear">Clear</button>' : ''}</div>`
      + tbl(['Handle', 'Type', 'SEO title', 'Variants', 'Issues'], rows.slice(0, 400).map(({i, iss}) => `<tr><td class="mono">${esc(i.Handle)}</td><td>${esc(i.Type || 'Product')}</td><td>${esc(i['SEO Title'] || i.Title)}</td><td class="num">${esc(i.Variants ?? '')}</td><td>${iss.length ? iss.map(x => `<div>${esc(x)}</div>`).join('') : status(true)}</td></tr>`), 'Import a product export to audit the catalogue')
      + (rows.length > 400 ? `<p class="faint">Showing 400 of ${f0(rows.length)}. The CSV download has every row.</p>` : '') + (rows.length ? '<button class="btn sm" data-a="adxShopCsv">Download fix list CSV</button>' : '');
    if(t === 'tech') body = tbl(['Check', 'Area', 'Status', 'Note'], SHOP_CHECKS.map(([c, a], k) => `<tr><td>${esc(c)}</td><td><span class="pill">${esc(a)}</span></td><td>${sel(`shop.checks.${k}.st`, ch[k].st, [['unknown', 'Not checked'], ['ok', 'OK'], ['issue', 'Issue'], ['na', 'N/A']])}</td><td>${inp(`shop.checks.${k}.note`, ch[k].note)}</td></tr>`));
    PROMPTS.shop = () => `Use the skill ${SKID('shopify-ecommerce-seo-intelligence')}. ${proj()}\nAudit this Shopify store and give a prioritised fix plan.\nTechnical checks with issues: ${SHOP_CHECKS.filter((_, k) => ch[k].st === 'issue').map(c => c[0]).join('; ') || 'none marked'}. Not checked: ${ch.filter(c => c.st === 'unknown').length}.\nCatalogue: ${rows.length} items, ${bad} with issues. Examples:\n${rows.filter(r => r.iss.length).slice(0, 25).map(r => `- ${r.i.Handle}: ${r.iss.join('; ')}`).join('\n')}`;
    return `<div class="col" style="gap:14px">${head('Shopify & ecommerce SEO', 'Catalogue SEO at scale and Shopify technical limits: collections, products, variants, facets.', 'shopify-ecommerce-seo-intelligence', ['Shopify'], ['Google Search Console', 'Screaming Frog', 'Merchant Center', 'PageSpeed Insights'], 'shop')}
      <div class="grid g4">${kpi(f0(rows.length), 'Catalogue items')}${kpi(f0(bad), 'Items to fix', bad ? 'bad' : 'ok')}${kpi(`${chOk}/${SHOP_CHECKS.length}`, 'Technical checks OK', 'ok')}${kpi(chBad, 'Technical issues', chBad ? 'bad' : 'ok')}</div>
      ${tabs('shop', [['cat', 'Catalogue audit'], ['tech', 'Shopify technical checks']])}${body}</div>`;
  }
  ACT.adxShopClear = () => { seedShop().items = []; sv(); render(); };
  ACT.adxShopCsv = () => { const Sh = seedShop(), dupe = {}; Sh.items.forEach(i => { const k = i['SEO Title']; if(k) dupe[k] = (dupe[k] || 0) + 1; });
    csvDl('shopify-seo-fixes.csv', [['Handle', 'Type', 'Title', 'SEO Title', 'SEO Description', 'Issues']].concat(Sh.items.map(i => [i.Handle, i.Type || 'Product', i.Title, i['SEO Title'], i['SEO Description'], shopIssues(i, dupe).join('; ')]))); };
  document.addEventListener('change', e => {
    if(e.target.id !== 'adx_shop_csv' || !e.target.files?.[0]) return;
    e.target.files[0].text().then(t => {
      const by = {};
      parseCsv(t).forEach(r => { const h = r.Handle; if(!h) return; if(!by[h]) by[h] = {Handle: h, Title: r.Title || '', 'SEO Title': r['SEO Title'] || '', 'SEO Description': r['SEO Description'] || '', 'Image Alt Text': r['Image Alt Text'] || '', Body: r['Body (HTML)'] || r.Body || '', Type: r.Type === 'Collection' ? 'Collection' : 'Product', Variants: 0};
        const b = by[h]; b.Variants++; ['Title', 'SEO Title', 'SEO Description', 'Image Alt Text'].forEach(k => { if(!b[k] && r[k]) b[k] = r[k]; }); if(!b.Body && r['Body (HTML)']) b.Body = r['Body (HTML)']; });
      const Sh = seedShop(); Sh.items = Object.values(by).slice(0, 5000).map(i => ({...i, Body: words(i.Body).slice(0, 400).join(' ')})); sv(); render(); tt(Sh.items.length + ' products imported');
    });
  });

  // ================================================================ 4. CONVERSION (SEO + CRO)
  function seedCro(){
    const C = X().cro || (X().cro = {bench: 3, rows: {}});
    (S.pages || []).forEach(p => {
      const u = pageUrl(p); if(!u || C.rows[u]) return;
      const g = pageGsc(p), fl = pageFlags(p), ses = num(g.clk ?? g.clicks ?? p.clicks);
      C.rows[u] = {ses, conv: 0, val: 0, cta: fl.cta === false ? 'no' : fl.cta ? 'yes' : '?', form: fl.form ? (fl.formOk === false ? 'no' : 'yes') : '?', trust: fl.author ? 'yes' : '?', speed: '?'};
    });
    return C;
  }
  function vCro(){
    const C = seedCro(), bench = num(C.bench) / 100;
    const list = Object.entries(C.rows).map(([u, r]) => { const cr = num(r.ses) ? num(r.conv) / num(r.ses) : 0, gain = Math.max(0, bench - cr) * num(r.ses), barriers = ['cta', 'form', 'trust', 'speed'].filter(k => r[k] === 'no');
      return {u, r, cr, gain, rev: gain * num(r.val), barriers}; }).sort((a, b) => (b.rev - a.rev) || (b.gain - a.gain));
    const yn = (u, k, v) => sel(`cro.rows.${u.replace(/\./g, '%2E')}.${k}`, v, [['?', '?'], ['yes', 'Yes'], ['no', 'No']]);
    const tSes = list.reduce((a, x) => a + num(x.r.ses), 0), tConv = list.reduce((a, x) => a + num(x.r.conv), 0);
    PROMPTS.cro = () => `Use the skill ${SKID('seo-conversion-intelligence')}. ${proj()}\nFind the biggest SEO→conversion opportunities and the barriers to fix. Benchmark conversion rate ${C.bench}%.\nPages (organic sessions/month, conversions, value each, barriers):\n${list.slice(0, 30).map(x => `- ${x.u}: ${f0(x.r.ses)} sessions, ${x.r.conv} conv (${pc(x.cr)}), value ${x.r.val}; CTA ${x.r.cta}, form ${x.r.form}, trust ${x.r.trust}, speed ${x.r.speed}`).join('\n')}`;
    return `<div class="col" style="gap:14px">${head('Conversion (SEO + CRO)', 'Turn organic traffic into leads: which ranking pages under-convert, why, and what it is worth.', 'seo-conversion-intelligence', ['Windsor.ai (GA4)'], ['GA4', 'Google Search Console', 'Hotjar / Clarity', 'Google Tag Manager'], 'cro')}
      <div class="grid g4">${kpi(f0(tSes), 'Organic sessions / month')}${kpi(tSes ? pc(tConv / tSes) : '—', 'Site conversion rate')}${kpi(f0(list.reduce((a, x) => a + x.gain, 0)), 'Extra conversions at benchmark', 'ok')}${kpi(list.filter(x => x.barriers.length).length, 'Pages with barriers', 'bad')}</div>
      <div class="row"><label class="f">Benchmark conversion rate %${inp('cro.bench', C.bench, {num: 1, type: 'number', w: '90px'})}</label><span class="faint">Sessions start from Search Console clicks. Add conversions and value from GA4 (or connect Windsor.ai).</span></div>
      ${tbl(['Page', 'Sessions', 'Conversions', 'Value each', 'Conv. rate', 'CTA clear', 'Form works', 'Trust signals', 'Speed OK', 'Gain / month'], list.map(x => { const k = x.u.replace(/\./g, '%2E');
        return `<tr><td class="mono">${esc(x.u)}</td><td>${inp(`cro.rows.${k}.ses`, x.r.ses, {num: 1, w: '70px'})}</td><td>${inp(`cro.rows.${k}.conv`, x.r.conv, {num: 1, w: '60px'})}</td><td>${inp(`cro.rows.${k}.val`, x.r.val, {num: 1, w: '70px'})}</td><td class="num">${pc(x.cr)}</td><td>${yn(x.u, 'cta', x.r.cta)}</td><td>${yn(x.u, 'form', x.r.form)}</td><td>${yn(x.u, 'trust', x.r.trust)}</td><td>${yn(x.u, 'speed', x.r.speed)}</td><td class="num"><b>${f1(x.gain)}</b>${x.rev ? `<div class="faint">≈ ${f0(x.rev)}</div>` : ''}</td></tr>`; }), 'No pages yet: run the site audit first')}</div>`;
  }
  // cro row keys are URLs: dots are stored encoded in the path and decoded here
  const _setPath = setPath;
  setPath = function(path, val){ if(path.startsWith('cro.rows.')){ const rest = path.slice(9), i = rest.lastIndexOf('.'); const u = rest.slice(0, i).replace(/%2E/g, '.'); seedCro().rows[u][rest.slice(i + 1)] = val; return; } return _setPath(path, val); };

  // ================================================================ 5. SEO EXPERIMENTS
  function seedExp(){
    if(X().exp) return X().exp;
    const demo = typeof isDemo === 'function' && isDemo();
    return (X().exp = demo ? [
      {name: 'Price in service titles', hyp: 'Adding a price ("from ₹X") to service page titles lifts CTR by 10%+', type: 'Title / meta', control: '/root-canal-treatment/, /invisalign/', test: '/dental-implants/, /teeth-whitening/', start: new Date(Date.now() - 40 * 864e5).toISOString().slice(0, 10), days: 28, cb: [120, 5600], ca: [118, 5500], tb: [510, 16900], ta: [640, 17200], decision: ''},
      {name: 'FAQ schema on blog posts', hyp: 'FAQPage schema on cost guides earns AI Overview citations and more clicks', type: 'Schema', control: '/blog/root-canal-pain-myths/', test: '/blog/dental-implant-cost-guide/', start: new Date(Date.now() - 9 * 864e5).toISOString().slice(0, 10), days: 28, cb: [0, 0], ca: [0, 0], tb: [0, 0], ta: [0, 0], decision: ''},
    ] : []);
  }
  const ctr = a => num(a?.[1]) ? num(a[0]) / num(a[1]) : 0;
  function expStats(e){
    const cB = ctr(e.cb), cA = ctr(e.ca), tB = ctr(e.tb), tA = ctr(e.ta);
    const lift = cB && cA && tB ? (tA / tB) / (cA / cB) - 1 : null;
    // two-proportion z-test: test group after vs before
    const n1 = num(e.tb?.[1]), n2 = num(e.ta?.[1]), p = (num(e.tb?.[0]) + num(e.ta?.[0])) / ((n1 + n2) || 1);
    const z = n1 && n2 ? (tA - tB) / Math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2) || 1) : 0;
    const pv = n1 && n2 ? 2 * (1 - normCdf(Math.abs(z))) : null;
    const end = new Date(new Date(e.start).getTime() + num(e.days) * 864e5), ended = Date.now() >= end.getTime();
    const verdict = !ended ? 'Running' : lift == null ? 'Add results' : pv < 0.05 && lift > 0 ? 'Winner: roll out' : pv < 0.05 && lift < 0 ? 'Loser: roll back' : 'No clear effect';
    return {cB, cA, tB, tA, lift, pv, end: end.toISOString().slice(0, 10), ended, verdict};
  }
  function normCdf(x){ const t = 1 / (1 + 0.2316419 * x), d = 0.3989423 * Math.exp(-x * x / 2); return 1 - d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); }
  function vExp(){
    const E = seedExp(), U = UI(), i = Math.min(U.expI ?? 0, E.length - 1), e = E[i];
    const calc = U.calc = U.calc || {ctr: 3, lift: 10, imp: 500};
    const pb = num(calc.ctr) / 100, dl = pb * num(calc.lift) / 100, need = dl ? Math.ceil(16 * pb * (1 - pb) / (dl * dl)) : 0, days = num(calc.imp) ? Math.ceil(need / num(calc.imp)) : 0;
    const list = E.map((x, k) => { const s = expStats(x); return `<tr class="click" data-a="adxExpPick" data-x="${k}"><td><b>${esc(x.name)}</b><div class="faint">${esc(x.type)}</div></td><td>${esc(x.start)} → ${s.end}</td><td>${s.lift == null ? '—' : (s.lift >= 0 ? '+' : '') + pc(s.lift)}</td><td>${s.pv == null ? '—' : s.pv < 0.001 ? '<0.001' : s.pv.toFixed(3)}</td><td><span class="pill ${/Winner/.test(s.verdict) ? 'ok' : /Loser/.test(s.verdict) ? 'bad' : s.ended ? 'warn' : ''}">${esc(s.verdict)}</span></td><td>${esc(x.decision || '')}</td></tr>`; });
    let det = '';
    if(e){
      const s = expStats(e), P = `exp.${i}`;
      const pair = (k, l) => `<tr><td>${l}</td><td>${inp(`${P}.${k}.0`, e[k][0], {num: 1, w: '90px'})}</td><td>${inp(`${P}.${k}.1`, e[k][1], {num: 1, w: '100px'})}</td><td class="num">${pc(ctr(e[k]))}</td></tr>`;
      det = `<div class="card flat col"><div class="hd"><h3>${esc(e.name)}</h3><button class="btn sm ghost" data-a="adxDel" data-x="exp" data-i="${i}">Delete test</button></div>
        <div class="fields"><label class="f">Name${inp(`${P}.name`, e.name)}</label><label class="f">Type${sel(`${P}.type`, e.type, ['Title / meta', 'Schema', 'Internal links', 'Content', 'Other'])}</label><label class="f">Start${inp(`${P}.start`, e.start, {type: 'date'})}</label><label class="f">Days${inp(`${P}.days`, e.days, {num: 1, type: 'number'})}</label></div>
        <label class="f">Hypothesis${inp(`${P}.hyp`, e.hyp)}</label><div class="fields"><label class="f">Control URLs (no change)${inp(`${P}.control`, e.control)}</label><label class="f">Test URLs (changed)${inp(`${P}.test`, e.test)}</label></div>
        <b>Results from Search Console (same length before and after)</b>${tbl(['Group', 'Clicks', 'Impressions', 'CTR'], [pair('cb', 'Control · before'), pair('ca', 'Control · after'), pair('tb', 'Test · before'), pair('ta', 'Test · after')])}
        <div class="grid g3">${kpi(s.lift == null ? '—' : (s.lift >= 0 ? '+' : '') + pc(s.lift), 'CTR lift vs control', s.lift > 0 ? 'ok' : s.lift < 0 ? 'bad' : '')}${kpi(s.pv == null ? '—' : s.pv.toFixed(3), 'p-value (needs < 0.05)')}${kpi(esc(s.verdict), 'Verdict')}</div>
        <label class="f">Decision${sel(`${P}.decision`, e.decision, [['', 'Not decided'], ['Rolled out', 'Rolled out sitewide'], ['Rolled back', 'Rolled back'], ['Extended', 'Extended the test']])}</label></div>`;
    }
    PROMPTS.exp = () => `Use the skill ${SKID('seo-experimentation-intelligence')}. ${proj()}\nReview these SEO tests: is each result valid, what should we roll out or roll back, and what should we test next?\n${E.map(x => { const s = expStats(x); return `- ${x.name} (${x.type}): ${x.hyp}. Control ${x.control}; test ${x.test}; ${x.start} for ${x.days} days. Clicks/impr control ${x.cb.join('/')}→${x.ca.join('/')}, test ${x.tb.join('/')}→${x.ta.join('/')}. Lift ${s.lift == null ? 'n/a' : pc(s.lift)}, p ${s.pv == null ? 'n/a' : s.pv.toFixed(3)}, verdict ${s.verdict}.`; }).join('\n')}`;
    return `<div class="col" style="gap:14px">${head('SEO experiments', 'Test a change on some pages against control pages before rolling it out sitewide.', 'seo-experimentation-intelligence', [], ['Google Search Console', 'GA4', 'Rich Results Test'], 'exp')}
      <div class="grid g4">${kpi(E.length, 'Tests')}${kpi(E.filter(x => !expStats(x).ended).length, 'Running')}${kpi(E.filter(x => /Winner/.test(expStats(x).verdict)).length, 'Winners', 'ok')}${kpi(E.filter(x => expStats(x).ended && !x.decision).length, 'Waiting for a decision', 'warn')}</div>
      <div class="row"><button class="btn sm pri" data-a="adxExpNew">+ New test</button></div>
      ${tbl(['Test', 'Dates', 'Lift', 'p-value', 'Verdict', 'Decision'], list, 'No tests yet')}${det}
      <div class="card flat col"><h3>Sample size</h3><div class="fields"><label class="f">Baseline CTR %<input data-adx-calc="ctr" value="${esc(calc.ctr)}"></label><label class="f">Smallest lift to detect %<input data-adx-calc="lift" value="${esc(calc.lift)}"></label><label class="f">Daily impressions per group<input data-adx-calc="imp" value="${esc(calc.imp)}"></label></div>
        <p style="margin:0">Need about <b>${f0(need)}</b> impressions per group, so <b>${days || '—'}</b> days. ${days > 60 ? 'Too long: test on more pages or look for a bigger effect.' : ''}</p></div></div>`;
  }
  ACT.adxExpPick = d => { UI().expI = +d.x; render(); };
  ACT.adxExpNew = () => { const E = seedExp(); E.unshift({name: 'New test', hyp: '', type: 'Title / meta', control: '', test: '', start: today(), days: 28, cb: [0, 0], ca: [0, 0], tb: [0, 0], ta: [0, 0], decision: ''}); UI().expI = 0; sv(); render(); };
  document.addEventListener('change', e => { const k = e.target.dataset?.adxCalc; if(!k) return; UI().calc[k] = e.target.value; render(); });

  // ================================================================ 6. GROWTH LOOP (portfolio)
  const CYC = [['weekly', 'Weekly review', 7, 'Rank drift, open approvals, running tests'], ['monthly', 'Monthly recovery', 30, 'Drops → forensics, report, re-check fixes'], ['quarterly', 'Quarterly growth', 90, 'New clusters, authority push, next 90-day plan']];
  function projState(p){ try{ return p.id === ROOT.cur.p ? S : p.state; }catch(_){ return p.state; } }
  function nextAction(st){
    if(!st) return {a: 'Open the project to load its data', w: 0};
    const items = (st.items || []).filter(i => i.flowState !== 'done');
    let appr = 0; try{ appr = items.filter(i => stageOf(i).kind === 'approve').length; }catch(_){ }
    let poor = 0; try{ poor = (st.pages || []).filter(p => pageScore(p) < 50).length; }catch(_){ }
    const exps = (st.adx?.exp || []).filter(e => expStats(e).ended && !e.decision).length;
    const L = st.adx?.loop || {};
    const due = CYC.filter(([k, , d]) => daysSince(L[k]) > d);
    if(appr) return {a: `Clear ${appr} approval${appr > 1 ? 's' : ''}: work is waiting to go live`, w: 90, appr, poor, exps, open: items.length, due};
    if(exps) return {a: `Read ${exps} finished test${exps > 1 ? 's' : ''} and decide`, w: 80, appr, poor, exps, open: items.length, due};
    if(due.find(c => c[0] === 'monthly')) return {a: 'Run the monthly recovery check', w: 70, appr, poor, exps, open: items.length, due};
    if(poor) return {a: `Fix ${poor} poor page${poor > 1 ? 's' : ''} (score under 50)`, w: 60, appr, poor, exps, open: items.length, due};
    if(due.length) return {a: `Run the ${due[0][1].toLowerCase()}`, w: 50, appr, poor, exps, open: items.length, due};
    return {a: 'Plan the next growth sprint from the 90-day plan', w: 20, appr, poor, exps, open: items.length, due};
  }
  function vLoop(){
    let ag = null; try{ ag = curAgency(); }catch(_){ }
    const projs = (ag?.projects || []).filter(p => !p.placeholder);
    const rows = projs.map(p => ({p, n: nextAction(projState(p))})).sort((a, b) => b.n.w - a.n.w);
    const L = X().loop = X().loop || {};
    const learn = (X().exp || []).filter(e => e.decision).map(e => `<li><b>${esc(e.name)}</b>: ${esc(e.decision)} (${esc(expStats(e).verdict)})</li>`);
    PROMPTS.loop = () => `Use the skill ${SKID('seo-growth-loop-engine')}. Agency: ${ag?.name || ''}.\nFor each client, confirm the highest-impact next action, flag ranking drift, and list what we learned from finished tests.\n${rows.map(r => `- ${r.p.name} (${r.p.domain || ''}): next "${r.n.a}"; open tasks ${r.n.open ?? '?'}, approvals ${r.n.appr ?? '?'}, poor pages ${r.n.poor ?? '?'}, tests to read ${r.n.exps ?? '?'}; cycles overdue: ${(r.n.due || []).map(c => c[1]).join(', ') || 'none'}`).join('\n')}`;
    return `<div class="col" style="gap:14px">${head('Growth loop', 'Every client\'s next highest-impact action, review cycles and what the tests taught us.', 'seo-growth-loop-engine', ['Ahrefs', 'AWR', 'Windsor.ai'], ['Google Search Console', 'GA4'], 'loop')}
      <div class="grid g4">${kpi(projs.length, 'Active projects')}${kpi(rows.filter(r => r.n.w >= 80).length, 'Need action now', 'bad')}${kpi(rows.filter(r => (r.n.due || []).length).length, 'Cycles overdue', 'warn')}${kpi(learn.length, 'Learnings logged', 'ok')}</div>
      <h3>Portfolio: next action per client</h3>
      ${tbl(['Project', 'Next action', 'Open tasks', 'Approvals', 'Poor pages', 'Tests to read', 'Overdue cycles', ''], rows.map(r => `<tr><td><b>${esc(r.p.name)}</b><div class="mono faint">${esc(r.p.domain || '')}</div></td><td>${r.n.w >= 80 ? '<span class="dot bad"></span> ' : r.n.w >= 60 ? '<span class="dot warn"></span> ' : '<span class="dot ok"></span> '}${esc(r.n.a)}</td><td class="num">${r.n.open ?? '—'}</td><td class="num">${r.n.appr ?? '—'}</td><td class="num">${r.n.poor ?? '—'}</td><td class="num">${r.n.exps ?? '—'}</td><td>${(r.n.due || []).map(c => `<span class="pill warn">${esc(c[1])}</span>`).join(' ') || '—'}</td><td>${r.p.id === ROOT?.cur?.p ? '<span class="pill acc">Open</span>' : `<button class="btn sm" data-a="adxOpenProj" data-x="${esc(r.p.id)}">Open</button>`}</td></tr>`), 'No projects yet')}
      <h3>Cycles for ${esc(S.project?.name || 'this project')}</h3>
      <div class="grid g3">${CYC.map(([k, l, d, what]) => { const ds = daysSince(L[k]), over = ds > d;
        return `<div class="card flat col"><div class="hd"><b>${l}</b><span class="pill ${over ? 'warn' : 'ok'}">${L[k] ? (over ? `${ds - d} days overdue` : `next in ${d - ds} days`) : 'never run'}</span></div><span class="faint">${what}</span><span>Last: ${L[k] || '—'}</span><button class="btn sm" data-a="adxCycle" data-x="${k}">Mark done today</button></div>`; }).join('')}</div>
      <h3>Learnings</h3>${learn.length ? `<ul>${learn.join('')}</ul>` : '<p class="faint">Decided SEO experiments show up here, so the same test is not repeated.</p>'}</div>`;
  }
  ACT.adxCycle = d => { (X().loop = X().loop || {})[d.x] = today(); sv(); render(); tt('Cycle marked done'); };
  ACT.adxOpenProj = d => { try{ openProject(ROOT.cur.a, d.x); }catch(_){ } };

  // ---------------------------------------------------------------- prompt fallback (no clipboard)
  const wrap = fn => function(){ const h = fn.apply(this, arguments), p = UI().promptText; return p ? h + `<div class="card col"><div class="hd"><b>Copy this prompt into Claude</b><button class="btn sm ghost" data-a="adxPromptClose">Close</button></div><textarea rows="10" readonly>${esc(p)}</textarea></div>` : h; };
  ACT.adxPromptClose = () => { UI().promptText = ''; render(); };

  // ---------------------------------------------------------------- register
  const V = {adlocal: vLocal, adpseo: vPseo, adshop: vShop, adcro: vCro, adexp: vExp, adloop: vLoop};
  Object.entries(V).forEach(([k, fn]) => { VIEWS[k] = wrap(fn); });
  try{ Object.assign(HOW, {
    adlocal: ['Google Business Profile, map pack, citations and reviews.', ['Fill each location\'s profile checklist', 'Enter geo-grid ranks and competitors', 'Fix citations, grow reviews']],
    adpseo: ['Pages at scale from a template plus real data, quality-gated.', ['Write the template', 'Add one row per page with a real local fact', 'Index only pages that pass']],
    adshop: ['Shopify catalogue and technical SEO.', ['Import the product export', 'Fix flagged titles, descriptions and copy', 'Work through the technical checks']],
    adcro: ['Ranking pages that do not convert, and what they are worth.', ['Add conversions and value', 'Mark barriers', 'Fix the top pages first']],
    adexp: ['Test SEO changes before rolling them out.', ['Write a hypothesis', 'Pick control and test pages', 'Enter results and decide']],
    adloop: ['Next best action for every client, on a steady cycle.', ['Work the top of the portfolio list', 'Mark weekly / monthly / quarterly cycles', 'Log learnings']],
  }); }catch(_){ }
  const addNav = (sec, entry) => { let g = NAV.find(x => x[0] === sec); if(!g){ g = [sec, []]; NAV.push(g); } if(!g[1].some(e => e[0] === entry[0])) g[1].push(entry); };
  [['adlocal', 'Local SEO', 'pin'], ['adpseo', 'Programmatic SEO', 'layers'], ['adshop', 'Shopify & ecommerce', 'tag'], ['adcro', 'Conversion (CRO)', 'chart'], ['adexp', 'SEO experiments', 'zap'], ['adloop', 'Growth loop', 'pulse']]
    .forEach(e => addNav('Specialist SEO', e));
  window.ADX_VIEWS = Object.keys(V);
  window.ADX = {seedLocal, seedPseo, pseoPages, seedShop, shopIssues, seedCro, seedExp, expStats, nextAction, GBP_CHECKS, SHOP_CHECKS, CYC, PROMPTS};
})();
