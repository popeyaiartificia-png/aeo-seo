// ===================== Papermark · Background skill runner (adoptify_bg.js) =====================
// Runs the 25 Adoptify SEO skills in the background while the app is open: each skill checks the open project's
// data on its own schedule and turns what it finds into tasks (createItem, deduplicated), which then move through
// the normal flow: AI agents draft, people approve, changes go live and get re-checked.
// Settings and the run log are saved with the project (S.adx.bg). Page: Automation → Background skills.
(function(){
  const SKID = id => id + '-16-12-2026-adoptify';
  const X = () => (S.adx = S.adx || {});
  const sv = () => { try{ save(); }catch(_){ } };
  const num = v => { const n = parseFloat(v); return isFinite(n) ? n : 0; };
  const url = p => p.url || p.u || p.path || '';
  const fl = p => Object.assign({}, p, p.flags || p.f || {});
  const gsc = p => p.gsc || p.g || {};
  const words = p => num(p.words ?? p.wc ?? p.wordCount ?? fl(p).words);
  const daysSince = d => d ? (Date.now() - new Date(d).getTime()) / 864e5 : Infinity;
  const FREQ = {open: [0.25, 'Every 6 hours while open'], daily: [1, 'Daily'], weekly: [7, 'Weekly'], monthly: [30, 'Monthly'], quarterly: [90, 'Quarterly']};
  const A = () => window.ADX || {};

  // ---------------------------------------------------------------- skill checks
  // each returns findings: {t: title, u: url, p: P1|P2|P3, e: evidence}
  const pages = () => S.pages || [];
  const SK = [
    ['technical-seo-auditor', 'Technical SEO', 'TEC', 'daily', () => pages().flatMap(p => { const f = fl(p), out = [];
      if(f.noindex) out.push({t: 'Page is noindex but should rank', u: url(p), p: 'P1', e: 'noindex tag found on a page with a target keyword'});
      if(+p.code >= 400) out.push({t: `Page returns HTTP ${p.code}`, u: url(p), p: 'P1', e: 'Broken page'});
      try{ if(typeof pageScore === 'function' && pageScore(p) < 50) out.push({t: `Page health ${pageScore(p)}/100`, u: url(p), p: 'P2', e: 'Page checklist score under 50'}); }catch(_){ }
      return out; })],
    ['content-optimizer', 'Content optimisation', 'CON', 'weekly', () => pages().flatMap(p => { const out = [], t = p.title || '', d = p.desc ?? p.description;
      if(!t) out.push({t: 'Missing title tag', u: url(p), p: 'P1', e: 'No <title>'}); else if(t.length > 60) out.push({t: `Title ${t.length} characters (over 60)`, u: url(p), p: 'P3', e: t});
      else if(t.length < 25) out.push({t: `Title too short (${t.length} characters)`, u: url(p), p: 'P2', e: t});
      if(d !== undefined && !d) out.push({t: 'Missing meta description', u: url(p), p: 'P2', e: 'No meta description'});
      if(/service|landing/i.test(p.type || '') && words(p) && words(p) < 600) out.push({t: `Thin service page (${words(p)} words)`, u: url(p), p: 'P2', e: 'Service pages that rank usually cover cost, process, FAQs'});
      const h1 = (p.headings || p.h || []).filter(h => (Array.isArray(h) ? h[0] : h.l) === 1).length; if((p.headings || p.h) && h1 !== 1) out.push({t: h1 ? `${h1} H1 headings` : 'No H1 heading', u: url(p), p: 'P2', e: 'Exactly one H1 per page'});
      return out; })],
    ['schema-intelligence', 'Schema', 'SCH', 'weekly', () => pages().filter(p => /service|location|blog|homepage/i.test(p.type || '') && !((fl(p).schema || []).length)).map(p => ({t: `No structured data on ${String(p.type || 'page').toLowerCase()} page`, u: url(p), p: 'P2', e: `Recommend ${/location/i.test(p.type) ? 'LocalBusiness/Dentist' : /blog/i.test(p.type) ? 'Article + Person author' : /home/i.test(p.type) ? 'Organization + WebSite' : 'Service + FAQPage + BreadcrumbList'}`}))],
    ['internal-linking-intelligence', 'Internal linking', 'LNK', 'weekly', () => pages().filter(p => fl(p).inbound === 0).map(p => ({t: 'Orphan page: no internal links point to it', u: url(p), p: 'P1', e: '0 inbound internal links'}))],
    ['keyword-research-intelligence', 'Keyword quick wins', 'KW', 'weekly', () => pages().filter(p => { const g = gsc(p); return num(g.pos) >= 4 && num(g.pos) <= 15 && num(g.imp) >= 1000; }).map(p => { const g = gsc(p); return {t: `Near page 1: position ${g.pos} with ${num(g.imp).toLocaleString('en-IN')} impressions`, u: url(p), p: 'P2', e: `Primary keyword ${p.kw || p.primaryKw || ''}. Expand content and internal links to reach the top 3.`}; })],
    ['serp-domination-intelligence', 'SERP domination', 'SRP', 'monthly', () => pages().filter(p => { const g = gsc(p); return num(g.pos) > 3 && num(g.pos) <= 8 && num(g.imp) >= 3000; }).slice(0, 3).map(p => ({t: `Top-3 outrank plan for position ${gsc(p).pos}`, u: url(p), p: 'P2', e: 'Reverse-engineer the top 3 results for this page\'s main keyword'}))],
    ['seo-content-production-intelligence', 'E-E-A-T authorship', 'EAT', 'weekly', () => pages().filter(p => fl(p).ymyl && fl(p).author === false).map(p => ({t: 'Health / money page has no named author or reviewer', u: url(p), p: 'P1', e: 'YMYL content needs a real expert byline and review date'}))],
    ['seo-conversion-intelligence', 'Conversion barriers', 'CRO', 'weekly', () => pages().flatMap(p => { const f = fl(p), out = [];
      if(f.cta === false && num(gsc(p).clk) > 20) out.push({t: 'Ranking page has no clear call to action', u: url(p), p: 'P2', e: `${gsc(p).clk} organic clicks with no CTA`});
      if(f.form && f.formOk === false) out.push({t: 'Lead form is broken', u: url(p), p: 'P1', e: 'Form test failed: leads are being lost'});
      return out; })],
    ['local-seo-intelligence', 'Local SEO', 'LOC', 'weekly', () => { const L = X().local; if(!L){ try{ A().seedLocal?.(); }catch(_){ } } const M = X().local; if(!M) return [];
      const out = [];
      M.locs.forEach(l => { const miss = (A().GBP_CHECKS || []).filter((_, k) => !l.checks[k]); if(miss.length > 3) out.push({t: `GBP for ${l.name}: ${miss.length} profile items missing`, u: '', p: 'P2', e: miss.join('; ')}); });
      M.cit.filter(c => c.nap === 'mismatch').forEach(c => out.push({t: `NAP mismatch on ${c.dir}`, u: c.url, p: 'P2', e: 'Name, address or phone differs from the website'}));
      pages().filter(p => fl(p).napBad).forEach(p => out.push({t: 'Location page NAP differs from Google Business Profile', u: url(p), p: 'P1', e: 'Fix address/phone so every source matches'}));
      return out; }],
    ['programmatic-seo-intelligence', 'Programmatic SEO', 'PSE', 'weekly', () => { try{ if(!X().pseo) A().seedPseo?.(); }catch(_){ } const P = X().pseo; if(!P || !A().pseoPages) return []; return A().pseoPages(P).filter(p => !p.ok).map(p => ({t: `Programmatic page fails quality gate`, u: p.url, p: 'P2', e: p.issues.join('; ')})); }],
    ['shopify-ecommerce-seo-intelligence', 'Shopify SEO', 'SHP', 'weekly', () => { try{ if(!X().shop) A().seedShop?.(); }catch(_){ } const Sh = X().shop; if(!Sh || !A().shopIssues) return []; const dupe = {}, by = {};
      Sh.items.forEach(i => { const k = i['SEO Title']; if(k) dupe[k] = (dupe[k] || 0) + 1; });
      Sh.items.forEach(i => A().shopIssues(i, dupe).forEach(x => { const k = x.replace(/\s*\(?\d+.*$/, ''); (by[k] = by[k] || []).push(i.Handle); }));
      const out = Object.entries(by).map(([k, hs]) => ({t: `${hs.length} catalogue items: ${k}`, u: '/products/', p: hs.length > 20 ? 'P1' : 'P2', e: hs.slice(0, 15).join(', ') + (hs.length > 15 ? '…' : '')}));
      (A().SHOP_CHECKS || []).forEach(([c], k) => { if(Sh.checks[k]?.st === 'issue') out.push({t: 'Shopify: ' + c, u: '', p: 'P2', e: Sh.checks[k].note || 'Marked as an issue'}); });
      return out; }],
    ['seo-experimentation-intelligence', 'Experiments', 'EXP', 'daily', () => { try{ if(!X().exp) A().seedExp?.(); }catch(_){ } return (X().exp || []).filter(e => A().expStats && A().expStats(e).ended && !e.decision).map(e => ({t: `Test finished, decide: ${e.name}`, u: e.test, p: 'P2', e: A().expStats(e).verdict})); }],
    ['seo-forensics-recovery-intelligence', 'Traffic drop watch', 'FOR', 'daily', () => { const o = S.rank?.organic || []; if(o.length < 2) return []; const a = o[o.length - 1], b = o[o.length - 2];
      return b && a < b * 0.85 ? [{t: `Organic visits down ${Math.round(100 - 100 * a / b)}% month on month`, u: '/', p: 'P1', e: `${b} → ${a}. Run the drop diagnosis: algorithm, technical, content, links.`}] : []; }],
    ['seo-ai-search-intelligence', 'AI search', 'AIS', 'weekly', () => { const n = (S.aiv?.prompts || []).filter(p => p.active !== false).length; const out = [];
      if(!n) out.push({t: 'No AI-search questions tracked yet', u: '', p: 'P2', e: 'Add the questions buyers ask ChatGPT, Perplexity and Google AI'});
      try{ const r = (S.aiv?.runs || [])[0]; if(r && typeof aivScore === 'function' && aivScore(r.results).score < 40) out.push({t: `AI visibility score ${aivScore(r.results).score}/100`, u: '', p: 'P1', e: 'Brand rarely named or cited in AI answers'}); }catch(_){ }
      return out; }],
    ['seo-client-classifier', 'Project profile', 'CLS', 'monthly', () => { const P = S.project || {}; const miss = ['domain', 'industry', 'city'].filter(k => !P[k]); return miss.length ? [{t: 'Project profile incomplete: ' + miss.join(', '), u: '', p: 'P2', e: 'The classifier needs these before content work'}] : []; }],
    ['client-context-manager', 'Brand context', 'CTX', 'monthly', () => (S.memory && Object.keys(S.memory).length) || (S.brandMemory && Object.keys(S.brandMemory).length) ? [] : [{t: 'Brand memory is empty', u: '', p: 'P3', e: 'Add brand voice, facts and rules so every skill uses the same context'}]],
    // cadence skills: nothing to detect from local data, so they open a recurring task with the skill brief
    ['seo-competitive-intelligence', 'Competitor review', 'CMP', 'monthly', cadence('Monthly competitor review', 'Who moved, which keywords they took, their new pages and links')],
    ['authority-building-intelligence', 'Link building', 'AUT', 'monthly', cadence('Monthly backlink gap and outreach list', 'Competitor link gap, unlinked brand mentions, citations')],
    ['topical-authority-intelligence', 'Topical authority', 'TOP', 'quarterly', cadence('Quarterly topical map refresh', 'Pillars, clusters and entity gaps vs competitors')],
    ['content-gap-warfare-intelligence', 'Content gaps', 'GAP', 'monthly', cadence('Monthly content gap scan', 'Sections, FAQs and comparisons the top 3 have and we do not')],
    ['seo-reporting-intelligence', 'Monthly report', 'REP', 'monthly', cadence('Prepare the monthly SEO report', 'Rankings, traffic, AI visibility, work shipped, next month')],
    ['seo-growth-loop-engine', 'Growth loop', 'LOP', 'daily', () => { const L = X().loop || {}; return (A().CYC || []).filter(([k, , d]) => daysSince(L[k]) > d).map(([k, l, d, what]) => ({t: `${l} is due`, u: '', p: k === 'weekly' ? 'P3' : 'P2', e: what})); }],
    ['seo-implementation-manager', 'Implementation', 'IMP', 'daily', () => { const old = (S.items || []).filter(i => i.flowState !== 'done' && daysSince(i.created) > 21).length; return old >= 5 ? [{t: `${old} tasks open for more than 3 weeks`, u: '', p: 'P2', e: 'Re-plan the sprint: unblock, reassign or close'}] : []; }],
    ['seo-automation-workflow', 'Workflow', 'WFL', 'weekly', () => S.autopilot ? [] : [{t: 'Automation is off', u: '', p: 'P3', e: 'Turn on Automation (top bar → controls) so agents move tasks forward and the cycle runs'}]],
    ['seo-master', 'SEO Master', 'MST', 'open', () => []], // the orchestrator: runs every other skill (this runner)
  ];
  function cadence(title, what){ return () => [{t: title + ' · ' + new Date().toLocaleDateString('en-IN', {month: 'short', year: 'numeric'}), u: '', p: 'P3', e: what}]; }

  // ---------------------------------------------------------------- state
  function bg(){
    const B = X().bg || (X().bg = {on: true, auto: true, cap: 3, skills: {}, log: []});
    SK.forEach(([id, , , freq]) => { if(!B.skills[id]) B.skills[id] = {on: true, freq, last: '', found: [], made: 0}; });
    return B;
  }
  const due = (B, id) => { const s = B.skills[id]; return s.on && daysSince(s.last) >= FREQ[s.freq][0]; };
  let running = false;
  async function runSkills(ids, why){
    if(running || !window.S || !S.project) return 0;
    running = true; const B = bg(); let made = 0, found = 0; const at = new Date().toISOString();
    try{
      for(const [id, name, prefix] of SK){
        if(!ids.includes(id)) continue;
        await new Promise(r => (window.requestIdleCallback || setTimeout)(r, {timeout: 400}));
        let F = []; try{ F = SK.find(s => s[0] === id)[4]() || []; }catch(e){ F = []; }
        const s = B.skills[id]; s.last = at; s.found = F.slice(0, 50); found += F.length;
        let n = 0;
        if(B.auto && typeof createItem === 'function') for(const f of F){
          if(n >= num(B.cap || 5)) break;
          const key = 'adx:' + id + ':' + (f.u || '') + ':' + f.t.replace(/\d[\d,.]*/g, '#');
          if((S.items || []).some(i => i.dedupe === key)) continue;
          try{ createItem({mod: 'technical', kind: 'tech', prefix, title: f.t + (f.u ? ` (${f.u})` : ''), url: f.u || '/', prio: f.p,
            evidence: `${name} · skill ${SKID(id)} (background run). ${f.e || ''}`, dedupe: key}); n++; }catch(_){ }
        }
        s.made = (s.made || 0) + n; made += n;
      }
      B.log.unshift({at, why, skills: ids.length, found, made}); B.log = B.log.slice(0, 40);
      sv();
      if(made) try{ toast(`Background skills: ${made} new task${made > 1 ? 's' : ''} created`); }catch(_){ }
      try{ render(); }catch(_){ }
    }finally{ running = false; }
    return made;
  }
  let lastProj = null;
  function tick(){
    try{
      if(!window.S || !S.project) return;
      try{ if(new URLSearchParams(location.search).has('client') || localStorage.getItem('gq_mode') === 'client') return; }catch(_){ }
      const B = bg(); if(!B.on) return;
      const pid = (window.ROOT && ROOT.cur && ROOT.cur.p) || S.project.domain;
      const ids = SK.map(s => s[0]).filter(id => due(B, id) || (pid !== lastProj && B.skills[id].on && !B.skills[id].last));
      lastProj = pid;
      if(ids.length) runSkills(ids, 'scheduled');
    }catch(_){ }
  }
  setTimeout(tick, 6000); setInterval(tick, 60000);

  // ---------------------------------------------------------------- page: Automation → Background skills
  function vBg(){
    const B = bg(), esc_ = typeof esc === 'function' ? esc : String;
    const open = (S.items || []).filter(i => i.flowState !== 'done' && String(i.dedupe || '').startsWith('adx:')).length;
    const last = B.log[0];
    const rows = SK.map(([id, name, prefix]) => { const s = B.skills[id], next = s.last ? new Date(new Date(s.last).getTime() + FREQ[s.freq][0] * 864e5) : null;
      return `<tr><td><label class="row" style="gap:6px"><input type="checkbox" data-adxbg="on" data-x="${id}" ${s.on ? 'checked' : ''}><b>${esc_(name)}</b></label><div class="mono faint" style="font-size:10.5px">${esc_(SKID(id))}</div></td>
        <td><select data-adxbg="freq" data-x="${id}">${Object.entries(FREQ).map(([k, [, l]]) => `<option value="${k}" ${s.freq === k ? 'selected' : ''}>${l}</option>`).join('')}</select></td>
        <td>${s.last ? new Date(s.last).toLocaleString('en-IN', {day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'}) : '<span class="faint">not yet</span>'}</td>
        <td>${!s.on ? '<span class="faint">off</span>' : next ? (next < new Date() ? '<span class="pill warn">due</span>' : next.toLocaleDateString('en-IN', {day: '2-digit', month: 'short'})) : '<span class="pill warn">due</span>'}</td>
        <td class="num">${s.found.length}</td><td class="num">${s.made || 0}</td>
        <td><button class="btn sm" data-a="adxBgRun" data-x="${id}">Run now</button> ${s.found.length ? `<details><summary class="faint" style="font-size:11.5px">Findings</summary>${s.found.slice(0, 12).map(f => `<div style="font-size:11.5px"><span class="pill ${f.p === 'P1' ? 'bad' : f.p === 'P2' ? 'warn' : ''}">${f.p}</span> ${esc_(f.t)} <span class="mono faint">${esc_(f.u || '')}</span></div>`).join('')}</details>` : ''}</td></tr>`; });
    return `<div class="col" style="gap:14px">
      <div class="hd"><div><h2>Background skills</h2><p class="muted">The 25 Adoptify SEO skills check this project on their own schedule while the app is open, and turn what they find into tasks. Tasks then go through the normal flow: agents draft, people approve, changes go live.</p></div>
        <div class="row"><button class="btn sm pri" data-a="adxBgRunAll" ${running ? 'disabled' : ''}>${running ? 'Running…' : 'Run all now'}</button></div></div>
      <div class="grid g4">
        <div class="card kpi"><span class="v" style="color:var(--${B.on ? 'ok' : 'bad'})">${B.on ? 'On' : 'Off'}</span><span class="l">Background running</span></div>
        <div class="card kpi"><span class="v">${SK.filter(([id]) => B.skills[id].on).length}/${SK.length}</span><span class="l">Skills switched on</span></div>
        <div class="card kpi"><span class="v">${open}</span><span class="l">Open tasks from skills</span></div>
        <div class="card kpi"><span class="v">${last ? new Date(last.at).toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit'}) : '—'}</span><span class="l">Last run${last ? ` · ${last.found} found, ${last.made} new tasks` : ''}</span></div>
      </div>
      <div class="card flat row" style="gap:18px">
        <label class="row" style="gap:6px"><input type="checkbox" data-adxbg="gon" ${B.on ? 'checked' : ''}> Run skills in the background</label>
        <label class="row" style="gap:6px"><input type="checkbox" data-adxbg="auto" ${B.auto ? 'checked' : ''}> Create tasks from findings automatically</label>
        <label class="row" style="gap:6px">Max new tasks per skill per run <input type="number" min="1" max="50" data-adxbg="cap" value="${esc_(B.cap)}" style="width:64px"></label>
      </div>
      <p class="note open" style="display:block">Runs only while this app is open in a browser tab, for the project that is open. It works on the project's own data (site audit, Search Console, rank tracker, the specialist modules). Same finding never makes a second task. ${S.autopilot ? 'Automation is on, so agents pick up new tasks at once.' : 'Turn on <b>Automation</b> in the top bar so agents pick up these tasks without a click.'}</p>
      <div class="tbl"><table><thead><tr><th>Skill</th><th>How often</th><th>Last run</th><th>Next</th><th>Found</th><th>Tasks made</th><th></th></tr></thead><tbody>${rows.join('')}</tbody></table></div>
      ${B.log.length ? `<details><summary>Run log</summary>${B.log.map(l => `<div style="font-size:12px">${new Date(l.at).toLocaleString('en-IN')} · ${esc_(l.why)} · ${l.skills} skills · ${l.found} findings · ${l.made} new tasks</div>`).join('')}</details>` : ''}</div>`;
  }
  ACT.adxBgRun = d => { runSkills([d.x], 'manual'); };
  ACT.adxBgRunAll = () => { runSkills(SK.map(s => s[0]).filter(id => bg().skills[id].on), 'manual'); };
  document.addEventListener('change', e => {
    const k = e.target.dataset && e.target.dataset.adxbg; if(!k) return;
    const B = bg(), id = e.target.dataset.x;
    if(k === 'on') B.skills[id].on = e.target.checked;
    if(k === 'freq') B.skills[id].freq = e.target.value;
    if(k === 'gon') B.on = e.target.checked;
    if(k === 'auto') B.auto = e.target.checked;
    if(k === 'cap') B.cap = Math.max(1, Math.min(50, num(e.target.value) || 5));
    sv(); try{ render(); }catch(_){ }
  });

  VIEWS.adbg = vBg;
  try{ HOW.adbg = ['Skills run on their own schedule and create tasks.', ['Choose which skills run and how often', 'Findings become tasks automatically', 'Agents and approvals take it from there']]; }catch(_){ }
  window.ADX_BG = {run: runSkills, state: bg, skills: SK.map(s => s[0])};
})();
