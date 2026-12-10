// ===================== BEFORE AUDIT =====================
// The client connects their tools, we pull the data, and the LLM does two things in one pass:
//  1) fills every onboarding field marked "AI" (OB_AUTO[k]==='ai') from that evidence,
//  2) writes a blunt "before" audit of the site, the baseline every later result is measured against.
// "Run" posts to /api/before-audit (onboard_routes.py). BA_SAMPLE shows the layout only when there is no backend.
(function(){
  const B = () => (S.ba = S.ba || {});

  // Each source: what it feeds the audit, and what we cannot judge without it.
  const BA_SOURCES = [
    ['crawl', 'Site crawl (61 checks)', 'Titles, indexability, schema, links, CWV', 'Nothing. Without a crawl there is no audit.'],
    ['gsc', 'Search Console', 'Real clicks, queries, index coverage', 'Your traffic numbers are estimates, not facts.'],
    ['ga4', 'Analytics 4', 'Conversions, landing pages, engagement', 'We cannot say which pages make money.'],
    ['semrush', 'Semrush', 'Rankings, keyword gaps, competitors', 'Keyword gaps are a guess.'],
    ['ahrefs', 'Ahrefs', 'Backlinks, referring domains, DR', 'Authority and link risk are unknown.'],
    ['ai', 'AI answer tracking', 'ChatGPT, Perplexity, Gemini, AI Overviews', 'AI visibility is unmeasured.'],
    ['cms', 'CMS', 'Page inventory, templates, publish access', 'Fixes cannot be pushed automatically.'],
  ];
  const srcOn = k => {
    if(k === 'crawl') return (S.pages || []).length > 0;
    if(k === 'cms') return !!S.setup?.cmsConn?.url;
    if(k === 'ai') return !!(S.sources?.claudeRank || (S.aiv?.runs || []).length);
    const s = S.sources?.[k]; return !!s && s.mode !== 'example';
  };

  // The AI-marked onboarding fields, in wizard order.
  const BA_FIELDS = [['industry', 'Industry'], ['desc', 'Description'], ['usp', 'Why customers choose you'], ['audience', 'Target audience'], ['icp', 'ICP segments'], ['ymyl', 'YMYL (health / finance / legal)'], ['children', 'Child keywords'], ['voice', 'Brand voice'], ['dos', 'Always do'], ['donts', 'Never do']];

  const BA_SAMPLE = () => {
    const n = S.project?.name || 'This business', dom = S.project?.domain || 'your site';
    return {
      sample: true, at: nowIso(), score: 34, grade: 'D',
      verdict: `${n} is invisible to the people already searching for it.`,
      summary: `Google indexes 41 of your 212 pages. The ones it does index rank for your brand name and little else. ChatGPT and Perplexity name three competitors for your main service and never mention you. Your homepage takes 6.8 s to load on mobile, so most of the traffic you do get leaves first.`,
      stakes: [
        {label: 'Clicks lost / month', value: '≈ 2,900', note: 'vs. top 3 competitor average on the same 40 keywords'},
        {label: 'AI answers citing you', value: '0 / 40', note: 'buyer questions tested across 4 assistants'},
        {label: 'Pages Google ignores', value: '171', note: 'crawled, not indexed, or blocked'},
      ],
      profile: {
        industry: {value: 'Dental clinic, multi-specialty', source: 'Homepage H1, service menu', confidence: 'high'},
        desc: {value: `${n} is a dental clinic offering implants, aligners and family dentistry, with same-week appointments.`, source: 'Meta description, About page', confidence: 'high'},
        usp: {value: 'Same-week appointments; in-house 3D scanning; 12 years in practice', source: 'Homepage hero, About page', confidence: 'medium'},
        audience: {value: 'Working adults 28–55 nearby, plus parents booking for children', source: 'GA4 age data, GSC queries with “near me”', confidence: 'medium'},
        icp: {value: [
          {name: 'Implant seekers', pains: 'Missing teeth, fear of pain, cost', goals: 'Permanent fix in few visits', objections: 'Price, trust', triggers: 'Broken tooth, failed bridge'},
          {name: 'Aligner adults', pains: 'Visible braces at work', goals: 'Discreet straightening', objections: 'Duration, price', triggers: 'Wedding, new job'},
        ], source: 'GSC queries, service pages', confidence: 'medium'},
        ymyl: {value: true, source: 'Medical treatment content', confidence: 'high'},
        children: {value: 'dental implants: implant cost; single tooth implant; implant vs bridge\nclear aligners: aligner cost; invisalign alternative', source: 'Semrush keyword gap', confidence: 'low'},
        voice: {value: 'Calm, plain-spoken, reassuring. Explains procedures step by step.', source: 'Existing page copy', confidence: 'medium'},
        dos: {value: 'Show prices or ranges; name the doctor; cite treatment time', source: 'Competitor pages that rank', confidence: 'low'},
        donts: {value: 'No outcome guarantees; no before/after without consent; no competitor attacks', source: 'YMYL rules', confidence: 'high'},
      },
      areas: [
        {key: 'tech', name: 'Technical', grade: 'F', score: 22, verdict: '171 pages are crawled and thrown away. Your sitemap still lists 38 URLs that return 404.', evidence: ['41 / 212 indexed (GSC)', '38 sitemap URLs → 404', 'No canonical on 96 pages']},
        {key: 'speed', name: 'Speed', grade: 'D', score: 38, verdict: 'Mobile users wait 6.8 s. A 2.4 MB hero image does most of the damage.', evidence: ['LCP 6.8 s mobile', 'CLS 0.31', 'Hero image 2.4 MB']},
        {key: 'onpage', name: 'On-page', grade: 'D', score: 41, verdict: 'Half your titles are the clinic name and nothing else. Google has nothing to rank them for.', evidence: ['104 duplicate titles', '61 missing meta descriptions', '23 pages without an H1']},
        {key: 'content', name: 'Content', grade: 'C', score: 55, verdict: 'Service pages are 150-word brochures. Competitors answer the cost and recovery questions; you do not.', evidence: ['Avg service page 148 words', '0 pages mention price', 'No FAQ on any service']},
        {key: 'authority', name: 'Authority', grade: 'D', score: 30, verdict: '19 referring domains, 7 of them directories that pass nothing. The top competitor has 340.', evidence: ['19 ref. domains (DR 11)', 'Top competitor: 340 (DR 38)', '0 local news / health sites']},
        {key: 'ai', name: 'AI visibility', grade: 'F', score: 0, verdict: 'Ask any assistant for a clinic here and you do not exist. They cite pages you never wrote.', evidence: ['0 / 40 prompts mention you', 'Competitor A cited 22×', 'No Organization / Dentist schema']},
        {key: 'local', name: 'Local', grade: 'C', score: 52, verdict: 'Your Google profile has the wrong hours, and the last review reply was 14 months ago.', evidence: ['NAP mismatch on 4 listings', '38 reviews, 4.3★', 'Last reply: 14 months']},
        {key: 'conv', name: 'Conversion', grade: 'D', score: 35, verdict: 'Booking is a contact form at the bottom of the page. On mobile it sits below six screens of text.', evidence: ['Form conversion 0.6%', 'No click-to-call on mobile', 'CTA below the fold on 9/10 pages']},
      ],
      killers: [
        {title: 'Google is ignoring 81% of your site', area: 'Technical', prio: 'P0', effort: 'M', evidence: '171 of 212 pages are not indexed; 38 sitemap URLs return 404.', cost: 'Every one of those pages earns nothing. Your implant and aligner pages are among them.', fix: 'Fix the 404s, clean the sitemap, add canonicals, then request indexing for the 20 money pages.'},
        {title: 'AI assistants recommend your competitors, never you', area: 'AI visibility', prio: 'P0', effort: 'L', evidence: '0 mentions across 40 buyer questions; Competitor A cited 22 times.', cost: 'A growing share of patients ask ChatGPT first. You are not on the shortlist they see.', fix: 'Add Dentist + FAQ schema, publish cost and recovery answers, get listed on the 6 sources the assistants cite.'},
        {title: 'Your homepage loses mobile visitors before it loads', area: 'Speed', prio: 'P1', effort: 'S', evidence: 'LCP 6.8 s, 2.4 MB hero image, CLS 0.31.', cost: 'Slow pages lose a large share of mobile visitors before they see anything, and rank lower.', fix: 'Compress the hero to WebP under 150 KB, lazy-load below the fold, reserve image space.'},
        {title: 'Titles say who you are, not what you do', area: 'On-page', prio: 'P1', effort: 'S', evidence: '104 duplicate titles, most of them just the clinic name.', cost: 'Google has nothing to match against “dental implants near me”.', fix: 'Write one title per page: service + city + one benefit, under 60 characters.'},
        {title: 'Booking is buried', area: 'Conversion', prio: 'P1', effort: 'S', evidence: '0.6% form conversion; no click-to-call on mobile.', cost: 'The visitors you already pay for leave without booking.', fix: 'Sticky “Book / Call” bar on mobile, booking widget above the fold on service pages.'},
      ],
      rights: ['Reviews are genuinely good (4.3★) and recent ones mention doctors by name.', 'HTTPS, mobile layout and a clean URL structure are in place.'],
      blind: [],
    };
  };

  const gradeCls = g => /[AB]/.test(g) ? 'ok' : g === 'C' ? 'warn' : 'bad';
  const confCls = c => c === 'high' ? 'ok' : c === 'medium' ? 'warn' : 'bad';
  const fieldText = (k, v) => k === 'ymyl' ? (v ? 'Yes, expert review required' : 'No') : k === 'icp' ? (v || []).map(c => `${c.name}: ${c.pains}`).join(' · ') : String(v || '');
  const profTarget = () => S.onboard?.d || (S.profile = S.profile || {});
  const accepted = k => { const t = profTarget(), v = B().report?.profile?.[k]?.value; return k === 'icp' ? JSON.stringify(t.icp) === JSON.stringify(v) : k === 'ymyl' ? !!t.ymyl === !!v : String(t[k] || '') === String(v || ''); };

  function vBeforeAudit(){
    const r = B().report;
    const on = BA_SOURCES.filter(s => srcOn(s[0])).length;
    const head = pageHead('Before Audit', 'What is wrong with the site today, said plainly. Built from every connected tool; it also fills the profile fields marked AI.',
      `<button class="btn ai" data-a="baRun" ${B().busy ? 'disabled' : ''}>${B().busy ? '⏳ Auditing…' : r ? '↻ Re-run audit' : '✨ Run the audit'}</button>`);

    const sources = `<section class="card col ba-sources"><div class="row" style="justify-content:space-between"><h2>What we pulled</h2><span class="muted">${on} of ${BA_SOURCES.length} connected</span></div>
      <div class="ba-src-grid">${BA_SOURCES.map(([k, n, feeds, blind]) => { const ok = srcOn(k); return `<div class="ba-src ${ok ? 'on' : 'off'}"><b>${ok ? '●' : '○'} ${esc(n)}</b><small>${esc(ok ? feeds : blind)}</small>${ok ? '' : `<button class="btn sm ghost" data-a="go" data-x="${k === 'ai' ? 'aivis' : k === 'crawl' ? 'pages' : 'setup'}">Connect</button>`}</div>`; }).join('')}</div></section>`;

    if(!r) return `${head}${sources}<section class="card col ba-empty"><h2>No audit yet</h2><p class="muted">Connect what you can, then run it. Anything not connected is listed in the report as something we could not judge, and is not filled in by guessing.</p></section>`;

    const hero = `<section class="card ba-hero">
      <div class="ba-ring ${gradeCls(r.grade)}" style="--p:${r.score}"><b>${r.score}</b><small>/100</small></div>
      <div class="col" style="gap:6px;flex:1;min-width:260px">${r.sample ? pill('Sample report: shows the layout, not your data', 'warn') : ''}<p class="ba-verdict" role="heading" aria-level="2">${esc(r.verdict)}</p><p>${esc(r.summary)}</p></div>
      <div class="ba-stakes">${(r.stakes || []).map(s => `<div><b>${esc(s.value)}</b><span>${esc(s.label)}</span><small>${esc(s.note)}</small></div>`).join('')}</div></section>`;

    const killers = `<section class="card col"><div class="row" style="justify-content:space-between"><h2>What is hurting you most</h2><button class="btn sm" data-a="baTasks">Turn into tasks</button></div>
      <ol class="ba-killers">${(r.killers || []).map(x => `<li><div class="row" style="gap:8px">${prioPill(x.prio)}<b>${esc(x.title)}</b><span class="faint">${esc(x.area)} · effort ${esc(x.effort)}</span></div>
        <dl><dt>Evidence</dt><dd>${esc(x.evidence)}</dd><dt>What it costs you</dt><dd>${esc(x.cost)}</dd><dt>Fix</dt><dd>${esc(x.fix)}</dd></dl></li>`).join('')}</ol></section>`;

    const areas = `<section class="col" style="gap:10px"><h2>Area by area</h2><div class="ba-areas">${(r.areas || []).map(a => `<article class="card ba-area"><div class="row" style="justify-content:space-between"><b>${esc(a.name)}</b><span class="ba-grade ${gradeCls(a.grade)}">${esc(a.grade)}</span></div><p>${esc(a.verdict)}</p><ul>${(a.evidence || []).map(e => `<li>${esc(e)}</li>`).join('')}</ul></article>`).join('')}</div></section>`;

    const prof = r.profile || {};
    const profile = `<section class="card col"><div class="row" style="justify-content:space-between"><h2>Profile fields the AI filled <i class="ob-auto ai" style="position:static">AI</i></h2><button class="btn sm ok" data-a="baAcceptAll">Accept all</button></div>
      <div class="tbl"><table><thead><tr><th>Field</th><th>Drafted value</th><th>Based on</th><th>Confidence</th><th></th></tr></thead><tbody>${BA_FIELDS.filter(([k]) => prof[k]).map(([k, l]) => { const f = prof[k], done = accepted(k); return `<tr><td><b>${esc(l)}</b></td><td style="min-width:280px;white-space:pre-line">${esc(fieldText(k, f.value))}</td><td class="faint">${esc(f.source)}</td><td>${pill(f.confidence, confCls(f.confidence))}</td><td>${done ? pill('In profile', 'ok') : `<button class="btn sm" data-a="baAccept" data-k="${k}">Accept</button>`}</td></tr>`; }).join('')}</tbody></table></div>
      <span class="faint" style="font-size:12px">Low confidence means the evidence is thin. Check it before you accept it. Accepted values go into the onboarding profile, where you can still edit them.</span></section>`;

    const blind = BA_SOURCES.filter(s => !srcOn(s[0])).map(s => `${s[1]}: ${s[3]}`).concat(r.blind || []);
    const tail = `<div class="grid g2"><section class="card col"><h2>What you are doing right</h2><ul class="ba-list">${(r.rights || []).map(x => `<li>${esc(x)}</li>`).join('') || '<li class="faint">Nothing worth listing yet.</li>'}</ul></section>
      <section class="card col"><h2>What we could not judge</h2><ul class="ba-list">${blind.map(x => `<li>${esc(x)}</li>`).join('') || '<li class="faint">Every source was connected.</li>'}</ul></section></div>`;

    return `${head}${hero}${killers}${areas}${profile}${tail}${sources}`;
  }

  function setField(k){ const v = B().report?.profile?.[k]?.value; if(v === undefined) return; const t = profTarget(); t[k] = k === 'icp' ? JSON.parse(JSON.stringify(v)) : v; }

  const be = () => (typeof gqBackend === 'function' && gqBackend() || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, '');

  // What the browser already knows: crawl check results, open issues, the latest AI-answer run. Counts, not raw pages.
  function appData(){
    const pages = S.pages || [], fails = {};
    pages.forEach(p => { try{ runChecks(p).forEach(c => { if(c.st === 'fail') (fails[c.n] = fails[c.n] || []).push(p.url); }); }catch(_){} });
    const run = (S.aiv?.runs || [])[0];
    return {
      crawl: pages.length ? {pages: pages.length, health: typeof projectHealth === 'function' ? projectHealth() : null,
        noindex: pages.filter(p => p.noindex).length, errors: pages.filter(p => +p.code >= 400).length, redirects: pages.filter(p => +p.code >= 300 && +p.code < 400).length,
        failing_checks: Object.entries(fails).sort((a, b) => b[1].length - a[1].length).slice(0, 20).map(([n, u]) => ({check: n, pages: u.length, examples: u.slice(0, 3)}))} : null,
      open_issues: (S.issues || []).filter(i => ['new', 'open', 'solving', 'tasks'].includes(i.status)).slice(0, 30).map(i => ({sev: i.sev, title: i.title})),
      ai_visibility: run ? {at: run.at, answers: run.stats?.answers, visibility_pct: run.stats?.visibility, share_of_voice_pct: run.stats?.sov, cited: run.stats?.cited,
        prompts_lost: typeof aivMissing === 'function' ? aivMissing(run).slice(0, 10).map(x => ({q: x.q, competitors_named: x.comps})) : []} : null,
    };
  }

  async function runAudit(){
    const site = S.profile?.website || S.onboard?.d?.website || S.project?.domain;
    if(!be()){ B().report = BA_SAMPLE(); save(); toast('No backend here, so this is the sample layout. Start server.py for a real audit.'); return; }
    if(!site){ toast('Set the website in onboarding first'); return; }
    B().busy = true; render();
    try{
      const r = await fetch(be() + '/api/before-audit', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({website: site, profile: S.onboard?.d || S.profile || {}, app: appData(), model: S.onboard?.d?.llm})});
      const j = await r.json().catch(() => ({}));
      if(!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'HTTP ' + r.status);
      B().report = {...j, at: nowIso()};
      log(`Before audit: ${j.grade} (${j.score}/100) from ${(j.used || []).join(', ') || 'site only'} · ${j.model}`, 'A9');
      toast('Audit ready');
    }catch(e){ toast('Audit stopped: ' + e.message); }
    B().busy = false; save(); render();
  }

  Object.assign(ACT, {
    baRun: runAudit,
    baAccept: d => { setField(d.k); save(); },
    baAcceptAll: () => { BA_FIELDS.forEach(([k]) => setField(k)); save(); toast('All AI fields copied into the profile'); },
    baTasks: () => { const ks = B().report?.killers || []; ks.forEach(x => createItem({mod: 'general', kind: 'task', title: x.title, prio: x.prio, evidence: x.evidence, after: x.fix, by: 'A9', dedupe: 'ba:' + x.title})); save(); toast(`${ks.length} tasks created from the audit`); },
  });

  VIEWS.baudit = vBeforeAudit;
  if(typeof HOW === 'object') HOW.baudit = ['See what is wrong today, in plain words, before any work starts.', ['Connect your tools', 'Run the audit', 'Accept the AI-filled profile fields and turn the top problems into tasks']];
  const g = NAV.find(x => x[0] === 'Workspace') || NAV[0];
  if(g && !NAV.some(x => x[1].some(e => e[0] === 'baudit'))) g[1].push(['baudit', 'Before Audit', 'chart']);
  try{ const h = (location.hash || '').slice(1); if(VIEWS[h]) S.view = h; }catch(_){}
  render();
})();
