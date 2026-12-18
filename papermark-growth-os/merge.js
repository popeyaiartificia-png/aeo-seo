// ===================== PAGE MERGE =====================
// Duplicate pages are folded into the page they duplicate: each one becomes a tab there and leaves the menu.
// Anything that still opens an old page id (links, Ctrl+K, saved state, tasks) lands on the host page's tab.
// Loaded last, so it wraps every other render/view override.
(function(){
  const MERGE = {
    // core features (sidebar top, see portal.js PRIMARY)
    hblog:     [['aivblog', 'Blog studio'], ['hblog', 'Published posts'], ['offpage', 'Off-page kit'], ['studio90', '90-day plan & writer'], ['content', 'Content tasks'], ['contentqa', 'Content QA'], ['gqintel', 'Content intelligence'], ['svefacts', 'Brand facts']],
    keywords:  [['keywords', 'Keywords & ranks'], ['rktrack', 'Live Google ranks'], ['rkresearch', 'Research & clusters'], ['kwi', 'Keyword gaps']],
    technical: [['technical', 'Technical health'], ['gqaudit', 'Full site audit'], ['baudit', 'Before audit'], ['checklist', 'Page checklist'], ['images', 'Images'], ['vcwv', 'Speed budget'], ['rkindex', 'Index status']],
    tasks:     [['tasks', 'Tasks & board'], ['approvals', 'Approvals']],
    // grouped modules
    perf:      [['perf', 'Search performance'], ['traffic', 'Traffic loss'], ['competitors', 'Competitors']],
    onpage:    [['onpage', 'On-page fixes'], ['pages', 'Page 360'], ['schema', 'Schema by page'], ['vschema', 'Rich result previewer']],
    backlinks: [['backlinks', 'Backlinks'], ['rklinks', 'Link monitor'], ['linkintel', 'Internal links']],
    social:    [['social', 'Social media']],  // Leads & feeds is its own page now: Prospecting (portal.js PRIMARY)
    aichat:    [['aichat', 'Ask every AI'], ['chat', 'Task assistant']],
    svetools:  [['svetools', 'SEO & web toolbox'], ['svemigration', 'CMS & migration'], ['svefiles', 'File studio & OCR']],
    master:    [['master', 'Master report'], ['reports', 'Reports & plan'], ['dash', 'Custom dashboards'], ['vroi', 'Before & after']],
    agency:    [['agency', 'Agency admin'], ['org', 'Organization'], ['platform', 'Platform console']],
    team:      [['team', 'Team: human + AI'], ['skills', 'Skills & prompts'], ['adskills', 'Adoptify SEO skills'], ['training', 'Training'], ['flowmap', 'How the flow works']],
    gqauto:    [['gqauto', 'Automation & alerts'], ['adbg', 'Background skills'], ['svealerts', 'Alert channels']],
    setup:     [['setup', 'Setup & connections'], ['datahub', 'Data uploads'], ['apikeys', 'API keys'], ['siterepo', 'Website code & deploys'], ['svegov', 'Governance & security'], ['activity', 'Activity log']],
  };
  // AI visibility has its own section bar; its old pages, and the sidebar's Monitor + Answer engine links, open that section.
  const AIV_SUB = {aisearch: 'strategy', vmatrix: 'prompts', gqvis: 'settings', aeotools: 'readiness',
    aiv_overview: 'overview', ae_questions: 'prompts', ae_answers: 'answers', ae_strategy: 'strategy'};
  if(typeof vBlogPipe === 'function') VIEWS.aivblog = vBlogPipe;
  const HOST = {}, ORIG = {};
  Object.entries(MERGE).forEach(([host, tabs]) => tabs.forEach(([id]) => { if(id !== host) HOST[id] = host; ORIG[id] = VIEWS[id]; }));

  // pages whose host or own view is missing stay as they were
  Object.keys(HOST).forEach(id => { if(!ORIG[id] || !ORIG[HOST[id]]) delete HOST[id]; });

  const mtab = () => (S.ui.mtab = S.ui.mtab || {});
  const tabsOf = host => MERGE[host].filter(([id]) => id === host || HOST[id]);
  const curOf = host => tabsOf(host).some(([id]) => id === mtab()[host]) ? mtab()[host] : tabsOf(host)[0][0];  // first tab opens by default
  // The host tab keeps its usual frame; another tab shows that page's own tool, without a module shell
  // (shell buttons act on S.view, which is the host here).
  const MFO = typeof MF_ORIG !== 'undefined' ? MF_ORIG : {};
  Object.keys(MERGE).forEach(host => {
    if(!ORIG[host]) return;
    VIEWS[host] = function(){ const c = curOf(host); return ((c !== host && MFO[c]) || ORIG[c]).apply(this, arguments); };
  });

  // The tab bar goes above everything, including a module shell (whose own page body sits behind "Show all tools").
  const prevKit = withKit;
  withKit = function(view, html){
    if(!MERGE[view] || !ORIG[view]) return prevKit(view, html);
    const cur = curOf(view);
    // module pages (index.html mfHead) carry the tabs in their own header + nav, the same on every tab
    if(typeof mfHead === 'function' && typeof MF_BY !== 'undefined' && MF_BY[view] && !(typeof isDemo === 'function' && isDemo())){
      if(cur === view) return prevKit(view, html);
      return mfHead(view, 'tools', cur) + `<div class="mf-tool">${MFO[cur] ? html : prevKit(cur, html)}</div>`;
    }
    // a page may draw its own header + tabs (window.gqTop[host], e.g. the Blog page in blog_studio.js)
    const top = (window.gqTop || {})[view];
    const bar = top ? top(cur, tabsOf(view)) : `<div class="tabs merge-tabs" role="tablist" style="margin:0 0 14px;flex-wrap:wrap">${tabsOf(view).map(([id, l]) => `<button class="tab ${cur === id ? 'on' : ''}" role="tab" aria-selected="${cur === id}" data-a="mergeTab" data-x="${view}" data-id="${id}">${esc(l)}</button>`).join('')}</div>`;
    const body = cur === view ? prevKit(view, html) : MFO[cur] ? html : prevKit(cur, html);
    return bar + body;
  };

  ACT.mergeTab = d => { mtab()[d.x] = d.id; render(); };
  // a link to a tabbed page opens its first tab, also from another tab of the same page (sidebar: Settings while on Logs)
  const go = ACT.go; ACT.go = d => { if(MERGE[d.x] && ORIG[d.x]) mtab()[d.x] = tabsOf(d.x)[0][0]; return go(d); };
  // [page, tab] a link opens, and where the app is now: the sidebar marks the link that matches (portal.js teamPrimary)
  window.gqWhere = id => AIV_SUB[id] ? ['aivis', AIV_SUB[id]] : HOST[id] ? [HOST[id], id] : [id, null];
  window.gqHere = () => S.view === 'aivis' ? ['aivis', S.ui.aivTab || 'overview'] : MERGE[S.view] && ORIG[S.view] ? [S.view, curOf(S.view)] : [S.view, null];
  window.gqMergeTabs = host => MERGE[host] ? tabsOf(host) : null;

  // menu: drop merged pages everywhere NAV is read (sidebar, Ctrl+K, module list)
  // a host missing from the menu takes the slot of its first merged page
  const inNav = id => NAV.some(g => g[1].some(e => e[0] === id));
  Object.keys(MERGE).forEach(host => {
    if(!ORIG[host] || inNav(host)) return;
    const [hid, hl] = MERGE[host].find(([id]) => id === host);
    for(const g of NAV){ const i = g[1].findIndex(e => HOST[e[0]] === host); if(i >= 0){ g[1][i] = [hid, hl, g[1][i][2]]; break; } }
  });
  NAV.forEach(g => { g[1] = g[1].filter(e => !HOST[e[0]] && !AIV_SUB[e[0]]); });
  for(let k = NAV.length - 1; k >= 0; k--) if(!NAV[k][1].length) NAV.splice(k, 1);
  if(typeof MF_MODS !== 'undefined') for(let k = MF_MODS.length - 1; k >= 0; k--) if(HOST[MF_MODS[k][0]] || AIV_SUB[MF_MODS[k][0]]) MF_MODS.splice(k, 1);

  // any route to an old page id opens the host page on that tab;
  // arriving at a host from another page (sidebar, dashboard card) opens its first tab
  const prev = render; let last = null;
  render = function(){
    if(S && AIV_SUB[S.view]){ S.ui.aivTab = AIV_SUB[S.view]; S.ui.aivWorkflow = false; S.ui.aivOpen = null; S.view = 'aivis'; }
    if(S && HOST[S.view]){ mtab()[HOST[S.view]] = S.view; S.view = HOST[S.view]; }
    else if(S && MERGE[S.view] && last && S.view !== last) mtab()[S.view] = tabsOf(S.view)[0][0];
    if(S) last = S.view;
    return prev.apply(this, arguments);
  };
  window.gqMergedHost = id => HOST[id] || id;
  try{ render(); }catch(_){}
  // the page stays hidden until this last script has drawn the final UI (index.html head), so the old menu never flashes
  document.documentElement.classList.add('gq-ready');
})();
