// ===================== Papermark · Drop recovery (adoptify_recovery.js) =====================
// Catches keyword ranking drops and AI-visibility drops, opens a recovery case for each, and runs it through a loop:
// confirm → GSC errors & index → technical fixes → competitors → content update → internal links & schema →
// backlinks → new blog plan → outreach → (AI: crawler / Bing / citations) → publish → re-check → recovered or loop again.
// Each step names the skill that does it and the API it needs, creates a task in the normal flow, and moves on by itself
// when that task is done. Runs in the background while the app is open. Data: S.adx.rec (saved with the project).
(function(){
  const SKID = id => id + '-16-12-2026-adoptify';
  const X = () => (S.adx = S.adx || {});
  const sv = () => { try{ save(); }catch(_){ } };
  const tt = m => { try{ toast(m); }catch(_){ } };
  const num = v => { const n = parseFloat(v); return isFinite(n) ? n : null; };
  const today = () => new Date().toISOString().slice(0, 10);
  const daysSince = d => d ? (Date.now() - new Date(d).getTime()) / 864e5 : Infinity;
  const e_ = s => typeof esc === 'function' ? esc(s) : String(s ?? '');
  const demo = () => typeof isDemo === 'function' && isDemo();
  const host = () => { try{ return typeof ourHost === 'function' ? ourHost() : String(S.project?.domain || '').replace(/^https?:\/\//, '').replace(/\/.*$/, ''); }catch(_){ return ''; } };

  // ---------------------------------------------------------------- APIs (Setup → API keys) and the loop
  const API = {
    gsc: ['Google Search Console API', 'Google sign-in (Setup → Connections)'],
    gscIdx: ['GSC URL Inspection + Sitemaps API', 'Google sign-in'],
    ga4: ['GA4 Data API', 'Google sign-in'],
    ahrefs: ['Ahrefs API', 'AHREFS_API_KEY'],
    semrush: ['Semrush API', 'SEMRUSH_API_KEY'],
    awr: ['AWR (Advanced Web Ranking) API', 'AWR_API_KEY'],
    psi: ['PageSpeed Insights / CrUX API', 'PAGESPEED_API_KEY'],
    crawl: ['Site audit crawler (backend) / Screaming Frog', 'Backend URL'],
    rich: ['Rich Results Test', 'free, no key'],
    llm: ['LLM: Claude (Anthropic) or OpenAI', 'ANTHROPIC_API_KEY / OPENAI_API_KEY'],
    wp: ['WordPress REST / WP Vibe', 'WordPress connection'],
    mail: ['SMTP / Gmail', 'SMTP_* keys'],
    bing: ['Bing Webmaster Tools API', 'BING_WEBMASTER_API_KEY'],
    aiq: ['OpenAI, Perplexity, Gemini APIs', 'OPENAI / PERPLEXITY / GEMINI keys'],
    radar: ['Ahrefs Brand Radar', 'AHREFS_API_KEY'],
  };
  // [id, step, what it does, skill, [apis], for: 'kw' | 'ai' | 'both']
  const STEPS = [
    ['confirm', 'Confirm the drop', 'Check 3-day average in rank tracker and GSC, rule out tracking noise, note the date and any Google update', 'seo-forensics-recovery-intelligence', ['gsc', 'awr'], 'both'],
    ['gscidx', 'GSC errors & index check', 'URL Inspection for the page, coverage errors, manual actions, sitemap status, canonical chosen by Google', 'technical-seo-auditor', ['gscIdx', 'gsc'], 'both'],
    ['tech', 'Technical analysis & fixes', 'Crawl the page: status code, noindex, canonical, robots, Core Web Vitals, JS rendering; fix what broke', 'technical-seo-auditor', ['crawl', 'psi'], 'both'],
    ['comp', 'Competitor analysis', 'Who overtook us for this keyword/question and what they changed: content, links, schema, freshness', 'seo-competitive-intelligence', ['ahrefs', 'semrush', 'awr'], 'both'],
    ['serp', 'SERP & intent check', 'Did the SERP change (AI Overview, new features, different intent)? Re-align the page', 'serp-domination-intelligence', ['awr', 'ahrefs'], 'kw'],
    ['content', 'Content update', 'Refresh the page against the top 3: missing sections, entities, FAQs, freshness, E-E-A-T, passage citability', 'content-optimizer', ['llm', 'ahrefs', 'gsc'], 'both'],
    ['gap', 'Content gap check', 'Section, FAQ and comparison gaps vs the pages that now win', 'content-gap-warfare-intelligence', ['ahrefs', 'semrush'], 'both'],
    ['links', 'Internal links & schema', 'Add internal links from strong pages with good anchors; validate schema', 'internal-linking-intelligence', ['crawl', 'rich'], 'both'],
    ['backlinks', 'Backlink analysis', 'Lost or broken backlinks to the page, link gap vs the new winners', 'authority-building-intelligence', ['ahrefs', 'semrush'], 'both'],
    ['ai', 'AI search access & citations', 'AI crawler access (robots/CDN), Bing index, which sources AI now cites, llms.txt, answer-ready passages', 'seo-ai-search-intelligence', ['bing', 'aiq', 'radar'], 'ai'],
    ['blog', 'New blog plan', 'Supporting posts that answer the questions around this topic and link to the page', 'topical-authority-intelligence', ['ahrefs', 'semrush', 'llm'], 'both'],
    ['outreach', 'Outreach plan', 'Sites and journalists to pitch for links and mentions; draft emails', 'authority-building-intelligence', ['ahrefs', 'mail'], 'both'],
    ['publish', 'Publish & request indexing', 'Ship the fixes and updates, then request indexing in GSC', 'seo-implementation-manager', ['wp', 'gscIdx'], 'both'],
    ['recheck', 'Re-check recovery', 'After 14 days compare position / AI score with before the drop. Recovered → close; not → loop again', 'seo-reporting-intelligence', ['gsc', 'awr', 'aiq'], 'both'],
  ];
  const stepsFor = c => STEPS.filter(s => s[5] === 'both' || s[5] === c.type);

  // ---------------------------------------------------------------- state
  function R(){
    const r = X().rec || (X().rec = {on: true, auto: true, kwDrop: 3, aiDrop: 10, snaps: [], aiSnaps: [], cases: [], last: '', sel: null});
    return r;
  }

  // ---------------------------------------------------------------- read current positions + AI score from the app
  function ranksNow(){
    const out = {}, add = (kw, pos, url, prev) => { kw = String(kw || '').trim().toLowerCase(); pos = num(pos); if(!kw || pos == null) return; if(!out[kw] || pos < out[kw].pos) out[kw] = {pos, url: url || out[kw]?.url || '', prev: num(prev) ?? out[kw]?.prev ?? null}; };
    try{ (S.rank?.list || []).forEach(k => add(k.kw || k.keyword || k.q, k.pos ?? k.position ?? k.rank, k.url, k.prev ?? k.previous ?? k.last)); }catch(_){ }
    try{ (S.keywords || []).forEach(k => add(k.kw || k.keyword, k.pos ?? k.position, k.url, k.prev ?? k.previous)); }catch(_){ }
    try{ (S.pages || []).forEach(p => { const g = p.gsc || p.g || {}; add(p.kw || p.primaryKw, g.pos, p.url, g.prev); }); }catch(_){ }
    return out;
  }
  function aiNow(){
    const A = S.aiv; if(!A?.runs?.length) return null;
    const our = host(), score = rs => { try{ return typeof aivScore === 'function' ? aivScore(rs).score : null; }catch(_){ return null; } };
    const named = rs => { const m = {}; (rs || []).forEach(r => { const q = r.q || r.prompt || r.pid || r.qid || ''; if(!q) return; m[q] = m[q] || (r.mentioned || []).includes(our); }); return m; };
    const runs = A.runs, cur = runs[0], prev = runs[1];
    return {at: cur.at || today(), score: score(cur.results), prevScore: prev ? score(prev.results) : null, named: named(cur.results), prevNamed: prev ? named(prev.results) : {}};
  }

  // ---------------------------------------------------------------- detect drops → open cases
  function openCase(c){
    const r = R();
    if(r.cases.some(x => x.key === c.key && x.status === 'open')) return false;
    r.cases.unshift(Object.assign({id: 'rc' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), opened: today(), cycle: 1, status: 'open', steps: {}}, c));
    return true;
  }
  function detect(why = 'scheduled'){
    const r = R(); let n = 0;
    // keywords: against the app's own "previous" position, else against the last snapshot
    const now = ranksNow(), snap = r.snaps[0]?.kw || {};
    Object.entries(now).forEach(([kw, v]) => {
      const before = v.prev ?? snap[kw]?.pos; if(before == null) return;
      const drop = v.pos - before, outTop10 = before <= 10 && v.pos > 10;
      if(drop >= r.kwDrop || outTop10) n += openCase({type: 'kw', key: 'kw:' + kw, title: kw, url: v.url || snap[kw]?.url || '', from: before, to: v.pos, why: outTop10 ? 'Dropped out of the top 10' : `Down ${drop} positions`, sev: outTop10 || drop >= 10 ? 'P1' : 'P2'}) ? 1 : 0;
    });
    if(Object.keys(now).length && daysSince(r.snaps[0]?.at) >= 1){ r.snaps.unshift({at: today(), kw: now}); r.snaps = r.snaps.slice(0, 60); }
    // AI visibility: score drop vs previous run (or last snapshot), and questions where we stopped being named
    const ai = aiNow();
    if(ai){
      const before = ai.prevScore ?? r.aiSnaps[0]?.score;
      if(ai.score != null && before != null && before - ai.score >= r.aiDrop) n += openCase({type: 'ai', key: 'ai:score', title: 'AI visibility score', url: '', from: before, to: ai.score, why: `Score down ${before - ai.score} points`, sev: 'P1'}) ? 1 : 0;
      Object.entries(ai.prevNamed).forEach(([q, was]) => { if(was && ai.named[q] === false) n += openCase({type: 'ai', key: 'ai:q:' + q, title: q, url: '', from: 'named', to: 'not named', why: 'Brand no longer named in the AI answer', sev: 'P2'}) ? 1 : 0; });
      if(ai.score != null && daysSince(r.aiSnaps[0]?.at) >= 1){ r.aiSnaps.unshift({at: today(), score: ai.score}); r.aiSnaps = r.aiSnaps.slice(0, 60); }
    }
    // demo project: show how a case looks
    if(demo() && !r.cases.length && !r.demoSeeded){
      r.demoSeeded = true;
      openCase({type: 'kw', key: 'kw:dental implants mumbai', title: 'dental implants mumbai', url: '/dental-implants/', from: 3, to: 9, why: 'Down 6 positions', sev: 'P2'});
      openCase({type: 'kw', key: 'kw:teeth whitening mumbai', title: 'teeth whitening mumbai', url: '/teeth-whitening/', from: 8, to: 14, why: 'Dropped out of the top 10', sev: 'P1'});
      openCase({type: 'ai', key: 'ai:score', title: 'AI visibility score', url: '', from: 46, to: 31, why: 'Score down 15 points', sev: 'P1'});
      n += 3;
    }
    r.last = new Date().toISOString();
    if(n){ tt(`Drop recovery: ${n} new drop${n > 1 ? 's' : ''} found`); if(r.auto) r.cases.filter(c => c.status === 'open').forEach(advance); }
    sv(); return n;
  }

  // ---------------------------------------------------------------- the loop: one task per step, next step when the task is done
  const taskKey = (c, sid) => `adxrec:${c.id}:${c.cycle}:${sid}`;
  const taskOf = (c, sid) => (S.items || []).find(i => i.dedupe === taskKey(c, sid));
  function prompt(c, s){
    const [sid, name, what, skill, apis] = s;
    return `Use the skill ${SKID(skill)}. Project: ${S.project?.name || ''} (${host()}).\nRecovery step: ${name}. ${what}.\nDrop: ${c.type === 'kw' ? `keyword "${c.title}" on ${c.url || 'unknown URL'} went from position ${c.from} to ${c.to}` : `${c.title}: ${c.from} → ${c.to}`} (${c.why}), first seen ${c.opened}. Loop cycle ${c.cycle}.\nData sources: ${apis.map(a => API[a][0]).join(', ')}.\nGive findings with evidence and a fix list with owner and how to verify. Do not invent data.`;
  }
  function makeTask(c, s){
    if(typeof createItem !== 'function' || taskOf(c, s[0])) return false;
    try{ createItem({mod: 'technical', kind: 'tech', prefix: 'REC', title: `${s[1]}: ${c.type === 'kw' ? '"' + c.title + '"' : c.title}${c.url ? ' (' + c.url + ')' : ''}`, url: c.url || '/', prio: c.sev,
      evidence: `Drop recovery · ${c.why} (${c.from} → ${c.to}) · skill ${SKID(s[3])} · APIs: ${s[4].map(a => API[a][0]).join(', ')}\n\n${prompt(c, s)}`, dedupe: taskKey(c, s[0])}); return true; }catch(_){ return false; }
  }
  function advance(c){
    if(c.status !== 'open') return;
    const list = stepsFor(c);
    // a step whose task is done in the board counts as done
    list.forEach(s => { const st = c.steps[s[0]] = c.steps[s[0]] || {st: 'todo'}; const t = taskOf(c, s[0]); if(t && t.flowState === 'done' && st.st !== 'skip') st.st = 'done'; else if(t && st.st === 'todo') st.st = 'doing'; });
    // steps 1-3 run together; after that one step at a time in order
    const firstOpen = list.findIndex(s => !['done', 'skip'].includes(c.steps[s[0]].st));
    if(firstOpen < 0) return;
    const wave = firstOpen < 3 ? list.slice(0, 3) : [list[firstOpen]];
    if(R().auto) wave.forEach(s => { if(c.steps[s[0]].st === 'todo' && makeTask(c, s)) c.steps[s[0]].st = 'doing'; });
    // the last step: re-check after 14 days
    if(list[firstOpen][0] === 'recheck' && daysSince(c.fixedAt || c.opened) >= 14) recheck(c);
  }
  function recheck(c){
    let cur = null;
    if(c.type === 'kw'){ cur = ranksNow()[c.title]?.pos ?? null; }
    else if(c.key === 'ai:score'){ cur = aiNow()?.score ?? null; }
    else { const a = aiNow(); cur = a ? (a.named[c.title] ? 'named' : 'not named') : null; }
    if(cur == null){ c.note = 'No fresh data yet for the re-check'; return; }
    const ok = c.type === 'kw' ? cur <= num(c.from) + 1 : c.key === 'ai:score' ? cur >= num(c.from) - 2 : cur === 'named';
    c.hist = (c.hist || []).concat({at: today(), cycle: c.cycle, value: cur, ok});
    if(ok){ c.status = 'recovered'; c.closed = today(); tt(`Recovered: ${c.title}`); }
    else { c.cycle++; c.steps = {}; c.to = cur; tt(`Not recovered yet: ${c.title}. Loop ${c.cycle} started.`); advance(c); }
    sv();
  }

  // ---------------------------------------------------------------- background
  let lastProj = null;
  function tick(){
    try{
      if(!window.S || !S.project) return;
      try{ if(new URLSearchParams(location.search).has('client') || localStorage.getItem('gq_mode') === 'client') return; }catch(_){ }
      const r = R(); if(!r.on) return;
      const pid = (window.ROOT && ROOT.cur && ROOT.cur.p) || S.project.domain;
      if(daysSince(r.last) >= 1 || pid !== lastProj) detect();
      lastProj = pid;
      let before = JSON.stringify(r.cases.map(c => [c.status, c.cycle, Object.values(c.steps).map(s => s.st).join()]));
      r.cases.filter(c => c.status === 'open').forEach(c => { const was = Object.values(c.steps).every(s => s.st === 'done' || s.st === 'skip'); advance(c); if(!c.fixedAt && stepsFor(c).filter(s => s[0] !== 'recheck').every(s => ['done', 'skip'].includes(c.steps[s[0]]?.st))) c.fixedAt = today(); });
      if(JSON.stringify(r.cases.map(c => [c.status, c.cycle, Object.values(c.steps).map(s => s.st).join()])) !== before){ sv(); if(S.view === 'adrec') try{ render(); }catch(_){ } }
    }catch(_){ }
  }
  setTimeout(tick, 8000); setInterval(tick, 60000);

  // ---------------------------------------------------------------- page
  function vRec(){
    const r = R(), open = r.cases.filter(c => c.status === 'open'), sel = r.cases.find(c => c.id === r.sel) || open[0] || r.cases[0];
    const ai = aiNow(), keys = (() => { try{ return typeof setupKeys === 'function' ? setupKeys() : (S.setup?.keys || {}); }catch(_){ return {}; } })();
    const apiPill = a => { const k = API[a][1], has = /^[A-Z_]+$/.test(k.split(' ')[0]) ? !!keys[k.split(' ')[0]] : /Backend/.test(k) ? !!S.setup?.backend : null;
      return `<span class="pill ${has === true ? 'ok' : has === false ? 'warn' : ''}" title="${e_(k)}">${e_(API[a][0])}</span>`; };
    const pill = st => `<span class="pill ${st === 'done' ? 'ok' : st === 'doing' ? 'acc' : st === 'skip' ? '' : 'warn'}">${{done: 'Done', doing: 'In progress', skip: 'Skipped', todo: 'To do'}[st] || 'To do'}</span>`;
    const caseRow = c => { const list = stepsFor(c), done = list.filter(s => ['done', 'skip'].includes(c.steps[s[0]]?.st)).length;
      return `<tr class="click" data-a="recSel" data-x="${c.id}" ${sel && sel.id === c.id ? 'style="background:var(--accentSoft)"' : ''}><td><span class="pill ${c.type === 'kw' ? '' : 'ai'}">${c.type === 'kw' ? 'Keyword' : 'AI'}</span> <b>${e_(c.title)}</b><div class="faint mono">${e_(c.url)}</div></td><td>${e_(c.from)} → <b>${e_(c.to)}</b><div class="faint">${e_(c.why)}</div></td><td><span class="pill ${c.sev === 'P1' ? 'bad' : 'warn'}">${c.sev}</span></td><td>${c.status === 'open' ? `${done}/${list.length} steps · loop ${c.cycle}` : `<span class="pill ok">${c.status === 'recovered' ? 'Recovered' : 'Closed'}</span>`}</td></tr>`; };
    let det = '';
    if(sel){
      const list = stepsFor(sel);
      det = `<div class="card col"><div class="hd"><div><h3>${sel.type === 'kw' ? 'Keyword' : 'AI visibility'}: ${e_(sel.title)}</h3><p class="muted">${e_(sel.why)} · ${e_(sel.from)} → ${e_(sel.to)} · opened ${e_(sel.opened)} · loop ${sel.cycle}${sel.note ? ' · ' + e_(sel.note) : ''}</p></div>
        <div class="row">${sel.status === 'open' ? `<button class="btn sm pri" data-a="recTasks" data-x="${sel.id}">Create tasks for open steps</button><button class="btn sm" data-a="recCheck" data-x="${sel.id}">Re-check now</button><button class="btn sm ghost" data-a="recClose" data-x="${sel.id}">Close</button>` : `<button class="btn sm" data-a="recReopen" data-x="${sel.id}">Reopen</button>`}</div></div>
        <div class="stepper">${list.map(s => { const st = sel.steps[s[0]]?.st || 'todo'; return `<div class="st ${st === 'done' || st === 'skip' ? 'dn' : st === 'doing' ? 'cur' : ''}"><i>${st === 'done' ? '✓' : list.indexOf(s) + 1}</i>${e_(s[1])}</div>`; }).join('')}</div>
        <div class="tbl"><table><thead><tr><th>#</th><th>Step</th><th>Skill</th><th>API / data needed</th><th>Status</th><th></th></tr></thead><tbody>${list.map((s, i) => { const st = sel.steps[s[0]]?.st || 'todo', t = taskOf(sel, s[0]);
          return `<tr><td class="num">${i + 1}</td><td><b>${e_(s[1])}</b><div class="faint" style="font-size:11.5px">${e_(s[2])}</div></td><td class="mono" style="font-size:11px">${e_(SKID(s[3]))}</td><td>${s[4].map(apiPill).join(' ')}</td>
            <td><select data-rec="${sel.id}|${s[0]}">${['todo', 'doing', 'done', 'skip'].map(k => `<option value="${k}" ${st === k ? 'selected' : ''}>${{todo: 'To do', doing: 'In progress', done: 'Done', skip: 'Skip'}[k]}</option>`).join('')}</select>${t ? `<div class="faint" style="font-size:11px">Task ${e_(t.id || '')} · ${e_(t.flowState || '')}</div>` : ''}</td>
            <td style="white-space:nowrap"><button class="btn sm" data-a="recTask" data-x="${sel.id}|${s[0]}" ${t ? 'disabled' : ''}>${t ? 'Task made' : 'Task'}</button> <button class="btn sm ai" data-a="recPrompt" data-x="${sel.id}|${s[0]}">Prompt</button></td></tr>`; }).join('')}</tbody></table></div>
        ${(sel.hist || []).length ? `<p class="faint">Re-checks: ${sel.hist.map(h => `${h.at} (loop ${h.cycle}): ${e_(h.value)} ${h.ok ? '✓' : '✗'}`).join(' · ')}</p>` : ''}
        <p class="note open" style="display:block">Steps 1–3 start together; then one step at a time. When a step's task is marked done on the board, the next step's task is created. After the last fix, the re-check runs at 14 days: back to the old position → Recovered; not yet → the loop starts again.</p></div>`;
    }
    const used = [...new Set(STEPS.flatMap(s => s[4]))];
    return `<div class="col" style="gap:14px">
      <div class="hd"><div><h2>Drop recovery</h2><p class="muted">Keyword and AI-visibility drops are caught in the background and worked through a recovery loop, one task per step.</p></div>
        <div class="row"><button class="btn sm pri" data-a="recDetect">Check for drops now</button></div></div>
      <div class="grid g4">
        <div class="card kpi"><span class="v" style="color:var(--bad)">${open.length}</span><span class="l">Open drops</span></div>
        <div class="card kpi"><span class="v" style="color:var(--ok)">${r.cases.filter(c => c.status === 'recovered').length}</span><span class="l">Recovered</span></div>
        <div class="card kpi"><span class="v">${Object.keys(ranksNow()).length}</span><span class="l">Keywords watched</span></div>
        <div class="card kpi"><span class="v">${ai?.score ?? '—'}</span><span class="l">AI visibility score${ai?.prevScore != null ? ` (was ${ai.prevScore})` : ''}</span></div>
      </div>
      <div class="card flat row" style="gap:16px">
        <label class="row" style="gap:6px"><input type="checkbox" data-recset="on" ${r.on ? 'checked' : ''}> Watch for drops in the background (daily)</label>
        <label class="row" style="gap:6px"><input type="checkbox" data-recset="auto" ${r.auto ? 'checked' : ''}> Create step tasks automatically</label>
        <label class="row" style="gap:6px">Keyword drop of <input type="number" min="1" data-recset="kwDrop" value="${r.kwDrop}" style="width:56px"> positions</label>
        <label class="row" style="gap:6px">AI score drop of <input type="number" min="1" data-recset="aiDrop" value="${r.aiDrop}" style="width:56px"> points</label>
        <span class="faint">Last check: ${r.last ? new Date(r.last).toLocaleString('en-IN') : 'not yet'}</span>
      </div>
      <details class="card flat"><summary>Add a drop by hand</summary><div class="fields" style="margin-top:8px"><label class="f">Keyword or AI question<input id="rec_kw"></label><label class="f">URL<input id="rec_url" placeholder="/page/"></label><label class="f">Was (position / score)<input id="rec_from"></label><label class="f">Now<input id="rec_to"></label><label class="f">Type<select id="rec_type"><option value="kw">Keyword</option><option value="ai">AI visibility</option></select></label></div><button class="btn sm" data-a="recAdd" style="margin-top:8px">Add drop</button></details>
      <div class="tbl"><table><thead><tr><th>Drop</th><th>Change</th><th>Priority</th><th>Progress</th></tr></thead><tbody>${r.cases.map(caseRow).join('') || '<tr><td colspan="4" class="faint">No drops found. Rankings come from the rank tracker, tracked keywords and Search Console; AI scores from AI Visibility runs.</td></tr>'}</tbody></table></div>
      ${det}
      <details class="card flat"><summary>APIs this module uses (Setup → API keys)</summary><div class="tbl" style="margin-top:8px"><table><thead><tr><th>API</th><th>Key / connection</th><th>Steps</th></tr></thead><tbody>${used.map(a => `<tr><td>${apiPill(a)}</td><td class="mono">${e_(API[a][1])}</td><td>${STEPS.filter(s => s[4].includes(a)).map(s => e_(s[1])).join(', ')}</td></tr>`).join('')}</tbody></table></div></details>
      ${r.promptText ? `<div class="card col"><div class="hd"><b>Copy this prompt into Claude</b><button class="btn sm ghost" data-a="recPromptClose">Close</button></div><textarea rows="9" readonly>${e_(r.promptText)}</textarea></div>` : ''}</div>`;
  }
  const find = id => R().cases.find(c => c.id === id);
  const stepOf = sid => STEPS.find(s => s[0] === sid);
  Object.assign(ACT, {
    recSel: d => { R().sel = d.x; render(); },
    recDetect: () => { const n = detect('manual'); if(!n) tt('No new drops found'); render(); },
    recTasks: d => { const c = find(d.x); let n = 0; stepsFor(c).forEach(s => { const st = c.steps[s[0]] = c.steps[s[0]] || {st: 'todo'}; if(!['done', 'skip'].includes(st.st) && makeTask(c, s)){ st.st = 'doing'; n++; } }); sv(); tt(n + ' tasks created'); render(); },
    recTask: d => { const [id, sid] = d.x.split('|'), c = find(id); if(makeTask(c, stepOf(sid))){ (c.steps[sid] = c.steps[sid] || {}).st = 'doing'; sv(); tt('Task created'); } render(); },
    recPrompt: d => { const [id, sid] = d.x.split('|'), p = prompt(find(id), stepOf(sid));
      try{ navigator.clipboard.writeText(p).then(() => tt('Prompt copied. Paste it into Claude.'), () => { R().promptText = p; render(); }); }catch(_){ R().promptText = p; render(); } },
    recPromptClose: () => { R().promptText = ''; render(); },
    recCheck: d => { const c = find(d.x); recheck(c); render(); },
    recClose: d => { const c = find(d.x); c.status = 'closed'; c.closed = today(); sv(); render(); },
    recReopen: d => { const c = find(d.x); c.status = 'open'; sv(); render(); },
    recAdd: () => { const g = id => (document.getElementById(id)?.value || '').trim(); const kw = g('rec_kw'); if(!kw){ tt('Type the keyword or question'); return; }
      const type = g('rec_type') || 'kw', from = g('rec_from'), to = g('rec_to');
      openCase({type, key: type + ':' + kw.toLowerCase(), title: type === 'kw' ? kw.toLowerCase() : kw, url: g('rec_url'), from, to, why: 'Added by hand', sev: 'P2'}); const c = R().cases[0]; R().sel = c.id; advance(c); sv(); render(); },
  });
  document.addEventListener('change', e => {
    const d = e.target.dataset || {};
    if(d.rec){ const [id, sid] = d.rec.split('|'), c = find(id); (c.steps[sid] = c.steps[sid] || {}).st = e.target.value; advance(c); sv(); render(); }
    if(d.recset){ const r = R(); if(d.recset === 'on' || d.recset === 'auto') r[d.recset] = e.target.checked; else r[d.recset] = Math.max(1, num(e.target.value) || 1); sv(); render(); }
  });

  // ---------------------------------------------------------------- API keys in Setup → API keys
  try{
    if(Array.isArray(KEY_GROUPS)){
      const rows = [
        ['AHREFS_API_KEY', 'Ahrefs API key (keywords, backlinks, Brand Radar)', '', ''],
        ['SEMRUSH_API_KEY', 'Semrush API key (keywords, positions, competitors)', '', ''],
        ['AWR_API_KEY', 'Advanced Web Ranking API key (daily ranks, SERP features)', '', ''],
        ['PAGESPEED_API_KEY', 'PageSpeed Insights / CrUX API key', '', ''],
        ['BING_WEBMASTER_API_KEY', 'Bing Webmaster Tools API key (Bing index for ChatGPT search)', '', ''],
        ['GRID_MY_BUSINESS_API_KEY', 'Grid My Business API key (local geo-grid, GBP)', '', ''],
        ['GBP_ACCOUNT_ID', 'Google Business Profile account id', '', 'accounts/123…'],
        ['SHOPIFY_STORE', 'Shopify store domain', '', 'yourstore.myshopify.com'],
        ['SHOPIFY_ADMIN_TOKEN', 'Shopify Admin API access token', '', ''],
        ['WINDSOR_API_KEY', 'Windsor.ai API key (GSC + GA4 pipeline)', '', ''],
      ];
      const have = new Set(KEY_GROUPS.flatMap(g => (g[1] || []).map(r => r[0])));
      const add = rows.filter(r => !have.has(r[0]));
      if(add.length) KEY_GROUPS.push(['SEO data APIs (Adoptify skills)', add]);
    }
  }catch(_){ }

  VIEWS.adrec = vRec;
  try{ HOW.adrec = ['Keyword and AI-visibility drops, worked through a recovery loop.', ['Drops are found daily (or add one by hand)', 'Each step creates a task with its skill and API', 'Re-check at 14 days: recovered, or loop again']]; }catch(_){ }
  try{ const g = NAV.find(x => x[0] === 'Specialist SEO') || (NAV.push(['Specialist SEO', []]), NAV[NAV.length - 1]); if(!g[1].some(e => e[0] === 'adrec')) g[1].unshift(['adrec', 'Drop recovery', 'pulse']); }catch(_){ }
  window.ADX_REC = {detect, advance, recheck, state: R, STEPS, API};
})();
