// ===================== PAGE MERGE =====================
// Duplicate pages are folded into the page they duplicate: each one becomes a tab there and leaves the menu.
// Anything that still opens an old page id (links, Ctrl+K, saved state, tasks) lands on the host page's tab.
// Loaded last, so it wraps every other render/view override.
(function(){
  const MERGE = {
    keywords:  [['keywords', 'Keywords & ranks'], ['rktrack', 'Live Google ranks'], ['rkresearch', 'Research & clusters']],
    aivis:     [['aivis', 'Tracking'], ['aisearch', 'GEO strategy & tasks'], ['gqvis', 'Answer-engine benchmarks'], ['vmatrix', 'Share of model & simulator']],
    schema:    [['schema', 'Schema by page'], ['vschema', 'Rich result previewer']],
    backlinks: [['backlinks', 'Backlinks'], ['rklinks', 'Link monitor']],
    aichat:    [['aichat', 'Ask every AI'], ['chat', 'Task assistant']],
    gqauto:    [['gqauto', 'Automation & alerts'], ['svealerts', 'Alert channels']],
    technical: [['technical', 'Technical health'], ['checklist', 'Page checklist'], ['vcwv', 'Speed budget'], ['rkindex', 'Index status']],
    master:    [['master', 'Master report'], ['dash', 'Custom dashboards'], ['vroi', 'Before & after']],
    setup:     [['setup', 'Setup & connections'], ['apikeys', 'API keys'], ['svegov', 'Governance & security']],
    agency:    [['agency', 'Agency admin'], ['org', 'Organization'], ['platform', 'Platform console']],
  };
  const HOST = {}, ORIG = {};
  Object.entries(MERGE).forEach(([host, tabs]) => tabs.forEach(([id]) => { if(id !== host) HOST[id] = host; ORIG[id] = VIEWS[id]; }));

  // pages whose host or own view is missing stay as they were
  Object.keys(HOST).forEach(id => { if(!ORIG[id] || !ORIG[HOST[id]]) delete HOST[id]; });

  const mtab = () => (S.ui.mtab = S.ui.mtab || {});
  Object.keys(MERGE).forEach(host => {
    if(!ORIG[host]) return;
    VIEWS[host] = function(){
      const tabs = MERGE[host].filter(([id]) => id === host || HOST[id]);
      const cur = tabs.some(([id]) => id === mtab()[host]) ? mtab()[host] : host;
      // a module shell tab other than "Manage" shows nothing here (see mfInstall)
      const body = ORIG[cur].apply(this, arguments);
      if(typeof MF_BY !== 'undefined' && MF_BY[host] && ((S.ui.mftab || {})[host] || 'manage') !== 'manage') return body;
      const bar = `<div class="tabs merge-tabs" style="margin:0 0 14px">${tabs.map(([id, l]) => `<button class="tab ${cur === id ? 'on' : ''}" data-a="mergeTab" data-x="${host}" data-id="${id}">${esc(l)}</button>`).join('')}</div>`;
      return bar + body;
    };
  });

  ACT.mergeTab = d => { mtab()[d.x] = d.id; render(); };

  // menu: drop merged pages everywhere NAV is read (sidebar, Ctrl+K, module list)
  // a host missing from the menu takes the slot of its first merged page
  const inNav = id => NAV.some(g => g[1].some(e => e[0] === id));
  Object.keys(MERGE).forEach(host => {
    if(!ORIG[host] || inNav(host)) return;
    const [hid, hl] = MERGE[host][0];
    for(const g of NAV){ const i = g[1].findIndex(e => HOST[e[0]] === host); if(i >= 0){ g[1][i] = [hid, hl, g[1][i][2]]; break; } }
  });
  NAV.forEach(g => { g[1] = g[1].filter(e => !HOST[e[0]]); });
  for(let k = NAV.length - 1; k >= 0; k--) if(!NAV[k][1].length) NAV.splice(k, 1);
  if(typeof MF_MODS !== 'undefined') for(let k = MF_MODS.length - 1; k >= 0; k--) if(HOST[MF_MODS[k][0]]) MF_MODS.splice(k, 1);

  // any route to an old page id opens the host page on that tab
  const prev = render;
  render = function(){
    if(S && HOST[S.view]){ mtab()[HOST[S.view]] = S.view; S.view = HOST[S.view]; }
    return prev.apply(this, arguments);
  };
  window.gqMergedHost = id => HOST[id] || id;
  try{ render(); }catch(_){}
})();
