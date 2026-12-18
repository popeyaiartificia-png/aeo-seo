// Papermark top bar. Left = where you are (company / project, domain, data state).
// Right = quick search (Cmd+K) | how work runs | theme + density + alerts | who you are acting as.
// Final override of topHtml(); keeps every original data-a / data-ch binding.
(function(){
  const I = n => window.gqIcon ? gqIcon(n) : '';
  const initials = n => String(n||'?').split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase();
  topHtml = function(){
    try{ ensureFast(); }catch(e){}
    const ag = curAgency(), me = member(S.actor) || {}, live = S.pages.some(p => p.live);
    const unread = S.notifs.filter(n => !n.read && (n.to === S.actor || !n.to)).length;
    const state = isDemo() ? ['warn', 'Demo data'] : live ? ['ok', 'Live data'] : ['', 'No data yet'];
    const projects = ag.projects.filter(p => !p.placeholder).length;
    const fast = !!S.policy.fast, auto = !!S.autopilot;
    const isDark = document.documentElement.dataset.theme === 'dark';
    const isCompact = document.documentElement.dataset.density === 'compact';
    const page = ({welcome:'Projects',hub:'Projects',home:'Dashboard',sveleads:'Prospecting',publish:'Publish',aivis:'AI Visibility Tracking',plan90:'90-Day Plan'})[S.view] || viewName(S.view);
    return `<button class="btn menu" data-a="menu" aria-label="Menu" aria-controls="nav">${ico('menu')}</button>
  <div class="tb-ctx">
    <div class="tb-crumb">
      <details class="tb-proj">
        <summary title="Switch project"><span class="tb-pav">${esc(initials(S.project.name))}</span><b>${esc(S.project.name || 'Choose project')}</b>${I('chev')}</summary>
        <div class="tb-proj-panel" role="menu">
          <div class="tb-proj-h">Projects in ${esc(ag.name)}</div>
          ${ag.projects.map(p => `<button role="menuitem" class="tb-proj-it ${p.id===ROOT.cur.p?'on':''}" data-a="projPick" data-x="${p.id}"><span class="tb-pav">${esc(initials(p.name))}</span><span><b>${esc(p.name)}</b><small class="mono">${esc(p.domain || 'no domain')}</small></span>${p.id===ROOT.cur.p?'<i>✓</i>':''}</button>`).join('')}
          <div class="tb-proj-f"><button class="btn sm pri" data-a="ui" data-k="modal" data-x="newproj">+ Add project</button><button class="btn sm ghost" data-a="go" data-x="hub">Manage</button></div>
        </div>
      </details>
      <span class="tb-page">${esc(page)}</span>
    </div>
    <div class="tb-meta hide-m">${projects ? `<span class="mono">${esc(S.project.domain || 'no domain')}</span><i></i><span class="gdot ${state[0]}"></span>${state[1]}<i></i>${projects} project${projects === 1 ? '' : 's'}` : 'No projects yet'}</div>
  </div>
  <span class="sp"></span>
  <button class="tb-cmdk hide-m" data-a="vosCmdK" aria-label="Command palette" title="Command Palette (Ctrl+K / Cmd+K)">${I('search')}<span>Search workspace</span><span class="vos-kbd">${/Mac/.test(navigator.platform) ? '⌘K' : 'Ctrl K'}</span></button>
  <details class="tb-options">
    <summary class="tb-ic" title="Workspace controls" aria-label="Workspace controls">${I('sliders')}</summary>
    <div class="tb-options-panel">
      <label class="f">Company<select data-ch="company">${ag && ROOT.agencies.map(a => opt(a.id, a.name, ROOT.mode==='platform' ? 'platform' : ROOT.cur.a)).join('')}${opt('__newco','+ Add company')}${opt('platform','Platform console (all companies)', ROOT.mode==='platform' ? 'platform' : '')}</select></label>
      <div class="tb-options-line"><span>Drafting engine</span><div class="tb-seg" role="group" aria-label="AI engine">
      <button class="${S.aiMode==='builtin'?'on':''}" aria-pressed="${S.aiMode==='builtin'}" data-a="aiMode" data-x="builtin">Built-in</button><button class="${S.aiMode==='live'?'on':''}" aria-pressed="${S.aiMode==='live'}" data-a="aiMode" data-x="live">Claude</button>
      </div></div>
      <div class="tb-run">
    <button class="tb-tog ${auto?'on':''}" aria-label="Automation" aria-pressed="${auto}" data-a="autopilot" title="AI agents move every task forward; humans approve; approved changes publish and get re-checked"><span class="knob"></span>Automation</button>
    <button class="tb-tog ${fast?'on':''}" aria-label="Fast mode" aria-pressed="${fast}" data-a="fastToggle" title="Fast mode: AI does it, you approve, it goes live. Low-risk fixes are auto-approved.">${I('zap')}Fast</button>
  <button class="tb-ic ${isDark?'on':''}" aria-pressed="${isDark}" data-a="vosTheme" title="${isDark?'Switch to light theme':'Switch to dark theme'}" aria-label="Toggle dark theme">${isDark?'<svg class="gi" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>':'<svg class="gi" viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>'}</button>
  <button class="tb-ic ${isCompact?'on':''}" aria-pressed="${isCompact}" data-a="vosDensity" title="${isCompact?'Switch to Comfortable spacing':'Switch to Compact density'}" aria-label="Toggle UI density">${I('layers')}</button>
  ${isDemo() ? '' : `<button class="tb-ic ${simple()?'':'on'}" aria-pressed="${!simple()}" data-a="simpleToggle" title="${simple()?'Simple view – switch to Advanced':'Advanced view – switch to Simple'}" aria-label="Toggle advanced settings">${I('sliders')}</button>`}
      </div>
    </div>
  </details>
  <button class="tb-ic" data-a="notif" title="Notifications" aria-label="Notifications${unread ? ', ' + unread + ' unread' : ''}">${I('bell')}${unread ? `<b class="tb-badge">${unread > 9 ? '9+' : unread}</b>` : ''}</button>
  <label class="tb-me" title="Acting as – switch to see another person's queue and approvals">
    <span class="tb-av">${esc(initials(me.name))}</span>
    <span class="tb-who hide-m"><b>${esc(me.name || 'Choose person')}</b><small>${esc(me.role || '')}</small></span>${I('chev')}
    <select data-ch="actor" aria-label="Acting as">${memberOpts(S.actor, m => m.type === 'human')}</select>
  </label>`;
  };
  ACT.projPick = d => { if(ROOT.cur.p !== d.x){ openProject(ROOT.cur.a, d.x); toast(`Opened ${S.project.name}`); } };
  try{ render(); }catch(e){}
})();
