// ===================== Papermark · Adoptify SEO skills map (adoptify_skills.js) =====================
// Which of the 25 Adoptify general SEO skills (pack dated 16-12-2026) runs in which module of this app,
// which skills have no module to run in yet, and which tools / MCP connectors each skill needs.
// Team-only page: it opens as a tab of Team (merge.js), next to "Skills & prompts". Clients never see it.
(function(){
  // ---------------------------------------------------------------- app modules (sidebar pages, merge.js tabs)
  const MODS = {
    home:      {n: 'Dashboard & Projects', t: 'Dashboard, New task, Projects hub'},
    onboard:   {n: 'Project setup',        t: 'Onboarding / business profile'},
    memory:    {n: 'Brand Memory',         t: 'Brand voice, facts, rules'},
    aivis:     {n: 'AI Visibility',        t: 'Overview, Prompts, Answers, Sources, Readiness, Strategy'},
    hblog:     {n: 'Blog studio',          t: 'Blog studio, Off-page kit, 90-day plan & writer, Content tasks, Content QA, Content intelligence, Brand facts'},
    keywords:  {n: 'Keywords & ranks',     t: 'Keywords & ranks, Live Google ranks, Research & clusters, Keyword gaps'},
    technical: {n: 'Technical health',     t: 'Technical health, Full site audit, Before audit, Page checklist, Images, Speed budget, Index status'},
    onpage:    {n: 'On-page',              t: 'On-page fixes, Page 360, Schema by page, Rich result previewer'},
    backlinks: {n: 'Links',                t: 'Backlinks, Link monitor, Internal links'},
    perf:      {n: 'Search performance',   t: 'Search performance, Traffic loss, Competitors'},
    tasks:     {n: 'Tasks & approvals',    t: 'Tasks & board, Approvals'},
    master:    {n: 'Reports',              t: 'Master report, Reports & plan, Custom dashboards, Before & after'},
    plan90:    {n: '90-Day Plan',          t: '90-day roadmap'},
    gqauto:    {n: 'Automation & alerts',  t: 'Automation & alerts, Alert channels'},
    team:      {n: 'Team',                 t: 'Team: human + AI, Skills & prompts, Training, How the flow works'},
    agency:    {n: 'Agency admin',         t: 'Agency admin, Organization, Platform console'},
    setup:     {n: 'Setup & connections',  t: 'Setup & connections, Data uploads, API keys, Website code & deploys'},
    svetools:  {n: 'SEO & web toolbox',    t: 'SEO & web toolbox, CMS & migration, File studio & OCR'},
    social:    {n: 'Social media',         t: 'Social media'},
    sveleads:  {n: 'Prospecting',          t: 'Leads & feeds'},
    aichat:    {n: 'Ask every AI',         t: 'Ask every AI, Task assistant'},
    adrec:     {n: 'Drop recovery',        t: 'Keyword + AI visibility drops, 14-step recovery loop, re-check', isNew: 1},
    adlocal:   {n: 'Local SEO',            t: 'Business profile, Geo-grid & competitors, Citations / NAP, Reviews', isNew: 1},
    adpseo:    {n: 'Programmatic SEO',     t: 'Template & data, Quality gate & index plan', isNew: 1},
    adshop:    {n: 'Shopify & ecommerce',  t: 'Catalogue audit, Shopify technical checks', isNew: 1},
    adcro:     {n: 'Conversion (CRO)',     t: 'Page conversion table, barriers, gain per month', isNew: 1},
    adexp:     {n: 'SEO experiments',      t: 'Tests, results, significance, sample size', isNew: 1},
    adloop:    {n: 'Growth loop',          t: 'Portfolio next actions, review cycles, learnings', isNew: 1},
  };

  // ---------------------------------------------------------------- the 25 skills
  // st: used = a module runs it · partial = only part of it has a home · unused = no module runs it yet
  // m:  [module id, tab id to open, what the skill does there]
  // mcp: MCP connectors the skill calls · ext: other tools / data sources it needs
  const SK = [
    {id: 'seo-master', n: 'SEO Master (orchestrator)', g: 'Core', st: 'used',
      m: [['home', 'home', 'Every "New task" starts here: picks the right specialist skills'], ['gqauto', 'gqauto', 'Routes automated runs to the right skill'], ['team', 'skills', 'Registry of all skills']],
      mcp: ['Ahrefs', 'AWR', 'Windsor.ai', 'WordPress.com', 'WP Vibe', 'Shopify', 'Google Drive', 'Gmail'], ext: ['Google Search Console', 'GA4', 'Screaming Frog']},
    {id: 'seo-client-classifier', n: 'Client Classifier', g: 'Core', st: 'used',
      m: [['onboard', 'onboard', 'Profiles business, site type, market, YMYL, expert voice'], ['home', 'hub', 'Runs first when a project is added']],
      mcp: [], ext: ['Website fetch (web fetch / search)', 'Client confirmation']},
    {id: 'client-context-manager', n: 'Client Context Manager', g: 'Core', st: 'used',
      m: [['memory', 'memory', 'One context bundle: voice, facts, rules, decision history'], ['onboard', 'onboard', 'Stores services, locations, goals']],
      mcp: [], ext: ['App storage (Brand Memory)', 'GSC / GA4 / GBP / Ahrefs property IDs']},
    {id: 'technical-seo-auditor', n: 'Technical SEO Auditor', g: 'Audit', st: 'used',
      m: [['technical', 'gqaudit', 'Full crawl / index / canonical / CWV audit'], ['technical', 'baudit', 'Before-audit baseline'], ['technical', 'vcwv', 'Core Web Vitals budget'], ['technical', 'rkindex', 'Indexation checks']],
      mcp: ['Ahrefs (Site Audit)', 'Windsor.ai (GSC)'], ext: ['Screaming Frog', 'GSC URL Inspection & Sitemaps', 'PageSpeed / Lighthouse / CrUX', 'Rich Results Test']},
    {id: 'keyword-research-intelligence', n: 'Keyword Research', g: 'Research', st: 'used',
      m: [['keywords', 'rkresearch', 'Volume, intent, clusters, long-tail'], ['keywords', 'kwi', 'GSC quick wins and keyword gaps'], ['keywords', 'keywords', 'Keyword-to-page mapping, cannibalisation']],
      mcp: ['Ahrefs', 'Windsor.ai (GSC)', 'AWR (People Also Ask)', 'Google Drive'], ext: ['Google Search Console']},
    {id: 'content-optimizer', n: 'Content Optimizer', g: 'Content', st: 'used',
      m: [['onpage', 'onpage', 'Page-level fixes, intent alignment, E-E-A-T'], ['hblog', 'contentqa', 'Quality, thin and duplicate content checks'], ['hblog', 'aivblog', 'Content briefs for new and refreshed posts']],
      mcp: ['Ahrefs', 'Google Drive', 'Windsor.ai (GSC)'], ext: ['Google Search Console', 'Screaming Frog', 'GA4']},
    {id: 'content-gap-warfare-intelligence', n: 'Content Gap Warfare', g: 'Content', st: 'used',
      m: [['hblog', 'gqintel', 'Section, entity, FAQ and comparison gaps vs top rivals'], ['keywords', 'kwi', 'Keyword coverage gaps']],
      mcp: ['Ahrefs'], ext: ['Screaming Frog', 'Google Search Console', 'Web search (SERP review)']},
    {id: 'topical-authority-intelligence', n: 'Topical Authority', g: 'Content', st: 'used',
      m: [['hblog', 'studio90', 'Pillar + cluster map that drives the 90-day writer'], ['plan90', 'plan90', 'Topical roadmap in the 90-day plan'], ['hblog', 'gqintel', 'Semantic coverage and entity gaps']],
      mcp: ['Ahrefs'], ext: ['Screaming Frog']},
    {id: 'seo-content-production-intelligence', n: 'Content Production', g: 'Content', st: 'used',
      m: [['hblog', 'content', 'Author routing, briefs, writer velocity'], ['tasks', 'approvals', 'Review cycle and 12-item publish gate'], ['hblog', 'svefacts', 'No-invention check against brand facts']],
      mcp: ['Google Drive', 'Gmail', 'WordPress.com', 'WP Vibe'], ext: ['Google Search Console', 'Rich Results Test', 'Originality / plagiarism check']},
    {id: 'internal-linking-intelligence', n: 'Internal Linking', g: 'On-site', st: 'used',
      m: [['backlinks', 'linkintel', 'Orphans, money-page flow, anchor mix, link roadmap']],
      mcp: ['Ahrefs', 'Google Drive'], ext: ['Screaming Frog', 'Google Search Console']},
    {id: 'schema-intelligence', n: 'Schema Intelligence', g: 'On-site', st: 'used',
      m: [['onpage', 'schema', 'Schema audit and recommendations per page'], ['onpage', 'vschema', 'Rich result eligibility preview']],
      mcp: [], ext: ['Rich Results Test', 'Schema Markup Validator', 'GSC Enhancements', 'Screaming Frog']},
    {id: 'authority-building-intelligence', n: 'Authority Building', g: 'Off-site', st: 'used',
      m: [['backlinks', 'backlinks', 'Backlink gap and link quality'], ['backlinks', 'rklinks', 'Lost / new link monitoring'], ['hblog', 'offpage', 'Digital PR and outreach kit']],
      mcp: ['Ahrefs (incl. Brand Radar)'], ext: ['Google Search Console', 'Google Business Profile', 'PR request platforms (HARO-type)']},
    {id: 'serp-domination-intelligence', n: 'SERP Domination', g: 'Research', st: 'used',
      m: [['keywords', 'rktrack', 'Top-3 reverse engineering for a named keyword'], ['perf', 'competitors', 'Outrank plan vs page-1 rivals']],
      mcp: ['Ahrefs', 'AWR (SERP features)'], ext: ['Screaming Frog', 'Wayback Machine']},
    {id: 'seo-competitive-intelligence', n: 'Competitive Intelligence', g: 'Research', st: 'used',
      m: [['perf', 'competitors', 'Competitor audit, keyword / link / entity gaps']],
      mcp: ['Ahrefs', 'AWR'], ext: ['Screaming Frog', 'PageSpeed Insights', 'Wayback Machine', 'Semrush (optional)']},
    {id: 'seo-ai-search-intelligence', n: 'AI Search Intelligence', g: 'AI search', st: 'used',
      m: [['aivis', 'aivis', 'ChatGPT / Perplexity / Gemini / AI Overviews visibility, citations, readiness'], ['adrec', 'adrec', 'AI-visibility drop step: crawler access, Bing index, citations'], ['aichat', 'aichat', 'Asks every AI the tracked prompts']],
      mcp: ['Ahrefs Brand Radar', 'AWR'], ext: ['Bing Webmaster Tools', 'Google Search Console', 'ChatGPT / Perplexity / Gemini / Claude', 'Profound / Peec / Otterly (optional)']},
    {id: 'seo-forensics-recovery-intelligence', n: 'Forensics & Recovery', g: 'Diagnose', st: 'used',
      m: [['perf', 'traffic', 'Traffic and ranking drop diagnosis, recovery roadmap'], ['adrec', 'adrec', 'Confirms each drop and runs the recovery loop']],
      mcp: ['Ahrefs', 'AWR', 'Windsor.ai (GSC / GA4)'], ext: ['Google Search Console', 'GA4', 'Wayback Machine', 'Google Search Status Dashboard']},
    {id: 'seo-reporting-intelligence', n: 'Reporting', g: 'Report', st: 'used',
      m: [['master', 'master', 'Monthly / quarterly client report'], ['master', 'dash', 'SEO health dashboards'], ['master', 'vroi', 'Before & after results']],
      mcp: ['Ahrefs', 'Windsor.ai', 'AWR', 'Google Drive', 'Gmail'], ext: ['Google Search Console', 'GA4', 'Screaming Frog', 'Looker Studio']},
    {id: 'seo-implementation-manager', n: 'Implementation Manager', g: 'Execute', st: 'used',
      m: [['tasks', 'tasks', 'Tickets, sprints, dependencies'], ['tasks', 'approvals', 'QA and sign-off'], ['setup', 'siterepo', 'Developer handoff and deploy log']],
      mcp: ['WordPress.com', 'WP Vibe'], ext: ['Jira / Asana / Trello / ClickUp / Notion', 'Google Search Console', 'Rich Results Test', 'Screaming Frog', 'Yoast / Rank Math']},
    {id: 'seo-automation-workflow', n: 'Automation Workflow', g: 'Execute', st: 'used',
      m: [['gqauto', 'gqauto', 'Monthly cycle, recurring sprint rhythm'], ['team', 'flowmap', 'Role handoffs and quality gates']],
      mcp: ['Windsor.ai', 'Porter Metrics'], ext: ['Looker Studio', 'Slack']},
    {id: 'seo-growth-loop-engine', n: 'Growth Loop Engine', g: 'Execute', st: 'used',
      m: [['adloop', 'adloop', 'Portfolio: next action for every client, cycles, learnings'], ['gqauto', 'gqauto', 'Weekly / monthly / quarterly cycles'], ['plan90', 'plan90', 'Next highest-impact action per client']],
      added: 'New Growth loop module',
      mcp: ['Ahrefs', 'AWR', 'Windsor.ai (via other skills)'], ext: ['Google Search Console', 'GA4']},
    {id: 'seo-conversion-intelligence', n: 'Conversion (SEO + CRO)', g: 'Convert', st: 'used',
      m: [['adcro', 'adcro', 'Which ranking pages under-convert, barriers, gain per month'], ['onpage', 'pages', 'Page 360 shows CTA / form flags per page'], ['master', 'vroi', 'Before & after']],
      added: 'New Conversion (CRO) module',
      mcp: ['Windsor.ai (GA4)'], ext: ['GA4', 'Google Search Console', 'Hotjar / Microsoft Clarity', 'Google Tag Manager']},
    {id: 'seo-experimentation-intelligence', n: 'Experimentation', g: 'Convert', st: 'used',
      m: [['adexp', 'adexp', 'Hypothesis, control vs test, significance, roll out / back'], ['master', 'vroi', 'Before & after can show a change result']],
      added: 'New SEO experiments module',
      mcp: [], ext: ['Google Search Console', 'GA4', 'Rich Results Test']},
    {id: 'local-seo-intelligence', n: 'Local SEO', g: 'Specialist', st: 'used', m: [['adlocal', 'adlocal', 'GBP checklist, geo-grid, citations / NAP, review velocity']],
      added: 'New Local SEO module',
      mcp: ['Grid My Business', 'Ahrefs', 'AWR', 'Windsor.ai', 'Google Drive', 'Gmail'], ext: ['Google Business Profile', 'BrightLocal / Whitespark / Local Falcon', 'Rich Results Test']},
    {id: 'programmatic-seo-intelligence', n: 'Programmatic SEO', g: 'Specialist', st: 'used', m: [['adpseo', 'adpseo', 'Template + data, uniqueness and similarity gate, index plan']],
      added: 'New Programmatic SEO module',
      mcp: [], ext: ['Screaming Frog', 'Google Search Console', 'Rich Results Test']},
    {id: 'shopify-ecommerce-seo-intelligence', n: 'Shopify / Ecommerce SEO', g: 'Specialist', st: 'used', m: [['adshop', 'adshop', 'Catalogue CSV audit and Shopify technical checks']],
      added: 'New Shopify & ecommerce module',
      mcp: ['Shopify'], ext: ['Google Search Console', 'Screaming Frog', 'PageSpeed Insights', 'Bing Webmaster Tools', 'Merchant Center']},
  ];
  const FULL = id => id + '-16-12-2026-adoptify';
  const ST = {used: ['ok', 'Used'], partial: ['warn', 'Partly used'], unused: ['bad', 'Not used']};

  // ---------------------------------------------------------------- tool catalogue: what each tool is for, and who needs it
  const TOOLS = [
    ['Ahrefs', 'MCP', 'Keywords, backlinks, competitors, Brand Radar (AI mentions), site audit, GSC data'],
    ['AWR (Advanced Web Ranking)', 'MCP', 'Daily ranks, SERP features, People Also Ask, visibility'],
    ['Windsor.ai', 'MCP', 'GSC + GA4 + ad data in one pull'],
    ['Grid My Business', 'MCP', 'Geo-grid local pack ranks, GBP audit, reviews, NAP'],
    ['WordPress.com / WP Vibe', 'MCP', 'Read and publish on WordPress sites'],
    ['Shopify', 'MCP', 'Products, collections, metafields, blogs'],
    ['Google Drive', 'MCP', 'Save briefs, drafts and reports'],
    ['Gmail', 'MCP', 'Review and report emails'],
    ['Porter Metrics', 'MCP', 'Looker Studio dashboards'],
    ['Google Search Console', 'Account', 'Clicks, impressions, positions, indexing, enhancements'],
    ['GA4', 'Account', 'Traffic, conversions, landing pages'],
    ['Screaming Frog', 'Desktop', 'Site crawl export'],
    ['PageSpeed / Lighthouse / CrUX', 'Free', 'Core Web Vitals'],
    ['Rich Results Test / Schema validator', 'Free', 'Schema checks'],
    ['Bing Webmaster Tools', 'Account', 'Bing index (feeds ChatGPT search)'],
    ['Google Business Profile', 'Account', 'Local listing data'],
    ['Wayback Machine', 'Free', 'Old versions of pages'],
    ['Hotjar / Clarity, GTM', 'Account', 'Behaviour and conversion tracking'],
  ];
  const usersOf = name => { const k = name.split(/[ /(]/)[0].toLowerCase(); return SK.filter(s => [...s.mcp, ...s.ext].some(t => t.toLowerCase().includes(k))); };

  // ---------------------------------------------------------------- view
  const U = () => (S.ui.adsk = S.ui.adsk || {tab: 'modules', q: ''});
  const pill = s => `<span class="pill ${ST[s.st][0]}">${ST[s.st][1]}</span>`;
  const chips = (a, cls = '') => a.length ? a.map(t => `<span class="pill ${cls}" style="margin:0 3px 3px 0">${esc(t)}</span>`).join('') : '<span class="faint">None</span>';
  const go = (m, tab, label) => `<button class="btn sm ghost" style="padding:2px 6px" data-a="go" data-x="${esc(tab || m)}">${esc(label)} →</button>`;
  const tbl = (head, rows) => `<div class="tbl"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
  const match = s => { const q = U().q.trim().toLowerCase(); return !q || (s.n + ' ' + s.id + ' ' + s.g + ' ' + s.mcp.join(' ') + ' ' + s.ext.join(' ')).toLowerCase().includes(q); };

  function byModule(){
    const rows = Object.entries(MODS).map(([mid, M]) => {
      const sk = SK.filter(s => match(s) && s.m.some(x => x[0] === mid));
      return {mid, M, sk};
    });
    const used = rows.filter(r => r.sk.length), empty = rows.filter(r => !r.sk.length);
    return tbl(['Module', 'Skills that run here', 'What each one does here'], used.map(({mid, M, sk}) => `<tr>
        <td style="min-width:170px"><b>${esc(M.n)}</b><div class="faint" style="font-size:11.5px">${esc(M.t)}</div>${go(mid, mid, 'Open')}</td>
        <td style="min-width:190px">${sk.map(s => `<div style="margin-bottom:4px">${esc(s.n)} ${s.st !== 'used' ? pill(s) : ''}</div>`).join('')}</td>
        <td>${sk.map(s => s.m.filter(x => x[0] === mid).map(x => `<div style="margin-bottom:4px"><b>${esc(s.n)}:</b> ${esc(x[2])}</div>`).join('')).join('')}</td></tr>`))
      + (empty.length ? `<p class="faint" style="margin:8px 0 0">Modules with no SEO skill (they are not SEO work): ${empty.map(r => esc(r.M.n)).join(', ')}.</p>` : '');
  }

  function bySkill(){
    return tbl(['Skill', 'Status', 'Modules (click to open)', 'MCP connectors', 'Other tools & data'], SK.filter(match).map(s => `<tr>
      <td style="min-width:170px"><b>${esc(s.n)}</b><div class="mono faint" style="font-size:10.5px;word-break:break-all">${esc(FULL(s.id))}</div><span class="pill">${esc(s.g)}</span></td>
      <td>${pill(s)}</td>
      <td style="min-width:200px">${s.m.length ? s.m.map(x => `<div>${go(x[0], x[1], MODS[x[0]].n)}<div class="faint" style="font-size:11.5px;padding-left:6px">${esc(x[2])}</div></div>`).join('') : `<span class="faint">No module yet</span>`}</td>
      <td style="min-width:150px">${chips(s.mcp, 'ai')}</td>
      <td style="min-width:170px">${chips(s.ext)}</td></tr>`));
  }

  function notUsed(){
    const list = SK.filter(s => (s.st !== 'used' || s.added) && match(s));
    return `<div class="col">${list.map(s => `<div class="card flat" style="border-left:4px solid var(--${ST[s.st][0]})">
      <div class="hd"><div><h3>${esc(s.n)} ${pill(s)}</h3><div class="mono faint" style="font-size:11px">${esc(FULL(s.id))}</div></div></div>
      ${s.gap ? `<p style="margin:8px 0 4px"><b>Gap:</b> ${esc(s.gap)}</p>` : `<p style="margin:8px 0 4px"><span class="pill acc">Added</span> ${esc(s.added)}</p>`}
      ${s.m.length ? `<p style="margin:4px 0"><b>Runs today in:</b> ${s.m.map(x => go(x[0], x[1], MODS[x[0]].n)).join(' ')}</p>` : ''}
      ${s.where ? `<p style="margin:4px 0"><b>Where to add it:</b> ${esc(s.where)}</p>` : ''}
      <p style="margin:4px 0 0"><b>Tools it needs:</b> ${chips(s.mcp, 'ai')} ${chips(s.ext)}</p></div>`).join('')}</div>`;
  }

  function tools(){
    return tbl(['Tool', 'Type', 'Used for', 'Skills that need it'], TOOLS.map(([t, type, why]) => {
      const u = usersOf(t).filter(match);
      return `<tr><td><b>${esc(t)}</b></td><td><span class="pill ${type === 'MCP' ? 'ai' : ''}">${esc(type)}</span></td><td>${esc(why)}</td>
        <td>${u.length ? `<b>${u.length}</b> · ${u.map(s => esc(s.n)).join(', ')}` : '<span class="faint">—</span>'}</td></tr>`;
    })) + `<p class="note" style="margin-top:8px">MCP connectors are added under Setup → API keys / connections. Skills fall back to manual exports (CSV from GSC, Screaming Frog, Ahrefs) when a connector is missing.</p>`;
  }

  function vAdSkills(){
    const u = U(), n = st => SK.filter(s => s.st === st).length;
    const mods0 = 0, mods = new Set(SK.flatMap(s => s.m.map(x => x[0]))).size;
    const TABS = [['modules', 'By module'], ['skills', 'By skill + tools'], ['gaps', `New modules (${SK.filter(s => s.added).length})`], ['tools', 'Tools & connectors']];
    const body = {modules: byModule, skills: bySkill, gaps: notUsed, tools: tools}[u.tab]();
    return `<div class="col" style="gap:14px">
      <div class="hd"><div><h2>Adoptify SEO skills</h2><p class="muted">25 general SEO skills (pack of 16-12-2026): where each one runs in this app, which have no module yet, and the tools each one needs.</p></div>
        <button class="btn sm" data-a="adskCsv">Download CSV</button></div>
      <div class="grid g4">
        <div class="card kpi"><span class="v">${SK.length}</span><span class="l">Skills in the pack</span></div>
        <div class="card kpi"><span class="v" style="color:var(--ok)">${n('used')}</span><span class="l">Used in a module</span></div>
        <div class="card kpi"><span class="v" style="color:var(--warn)">${n('partial')}</span><span class="l">Partly used</span></div>
        <div class="card kpi"><span class="v" style="color:var(--bad)">${n('unused')}</span><span class="l">Not used (no module)</span></div>
      </div>
      <div class="row" style="justify-content:space-between">
        <div class="tabs" role="tablist">${TABS.map(([k, l]) => `<button class="tab ${u.tab === k ? 'on' : ''}" role="tab" aria-selected="${u.tab === k}" data-a="adskTab" data-x="${k}">${esc(l)}</button>`).join('')}</div>
        <input type="text" id="adsk_q" placeholder="Filter by skill, tool or group" value="${esc(u.q)}" style="min-width:220px">
      </div>
      <p class="faint" style="margin:0">${mods} app modules use at least one skill.</p>
      ${body}</div>`;
  }

  // ---------------------------------------------------------------- actions
  ACT.adskTab = d => { U().tab = d.x; render(); };
  document.addEventListener('input', e => { if(e.target && e.target.id === 'adsk_q'){ U().q = e.target.value; clearTimeout(window._adskT); window._adskT = setTimeout(() => { render(); const i = document.getElementById('adsk_q'); if(i){ i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }, 250); } });
  ACT.adskCsv = () => {
    const q = v => `"${String(v).replace(/"/g, '""')}"`;
    const rows = [['Skill', 'Skill id', 'Group', 'Status', 'Modules', 'MCP connectors', 'Other tools', 'Gap']]
      .concat(SK.map(s => [s.n, FULL(s.id), s.g, ST[s.st][1], s.m.map(x => MODS[x[0]].n + ' – ' + x[2]).join(' | '), s.mcp.join(', '), s.ext.join(', '), s.gap || '']));
    const url = URL.createObjectURL(new Blob([rows.map(r => r.map(q).join(',')).join('\n')], {type: 'text/csv'}));
    const a = Object.assign(document.createElement('a'), {href: url, download: 'adoptify-seo-skills-map.csv'}); document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };

  // ---------------------------------------------------------------- register (merge.js shows it as a tab of Team)
  VIEWS.adskills = vAdSkills;
  try{ HOW.adskills = ['Which Adoptify SEO skill runs in which module, which are unused, and the tools each needs.', ['Pick a view: by module, by skill, gaps or tools', 'Click a module to open it', 'Download the CSV']]; }catch(_){}
  window.ADOPTIFY_SKILLS = SK;
})();
