// ===================== WORKSPACE PERSISTENCE =====================
// The whole workspace (companies → projects → tasks) is saved to the server (/api/state), not only to this
// browser. localStorage stays as a fast local copy, but its ~5 MB limit can no longer lose a project.
// Versions: the server stamps savedAt on every save. Each save names the version it was edited from (?base=); if someone
// saved in between, the server refuses (409) instead of this tab silently undoing their work.
(function(){
  const be = () => (typeof gqBackend === 'function' && gqBackend() || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, '');
  const BASE = 'gq_state_base', DIRTY = 'gq_state_dirty'; // the server version this browser's copy came from; it has unsaved edits
  const ls = (k, v) => { try{ v === undefined ? localStorage.removeItem(k) : localStorage.setItem(k, v); }catch(_){} };
  let timer = null, warned = false, ready = false, busy = false, again = false, edits = 0;
  let base = +(localStorage.getItem(BASE) || 0), sent = ''; // sent: the workspace as the server has it (minus savedAt)
  const snap = () => { if(S) curProjectRec().state = S; return JSON.stringify({...ROOT, savedAt: 0}); };

  async function push(){
    clearTimeout(timer); timer = null; // a push with nothing new would still move the version and make other tabs stale
    if(!be() || !ROOT) return;
    if(busy){ again = true; return; } // one save at a time: a second one would still carry the old version
    busy = true;
    const n = edits;
    try{
      const now = snap();
      if(now === sent){ if(edits === n) ls(DIRTY); return; } // nothing changed: saving would only make other tabs stale
      const r = await fetch(be() + '/api/state?base=' + base, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: now});
      if(r.status === 409){ if(!warned){ warned = true; toast('Someone saved this workspace after you opened it. Reload the page to get the latest copy; changes made here since then are not saved.'); } return; }
      if(!r.ok) throw new Error(r.status === 422 ? (await r.json()).detail : 'HTTP ' + r.status);
      base = ROOT.savedAt = (await r.json()).savedAt; ls(BASE, base); sent = now;
      if(edits === n) ls(DIRTY); // edits made while this save was in flight still need theirs
      window.__serverSaved = Date.now(); warned = false;
    }catch(e){
      if(!warned){ warned = true; toast('Could not save to the server (' + e.message + '). Changes are only in this browser until it is back.'); }
    }finally{
      busy = false;
      if(again){ again = false; push(); }
    }
  }
  const later = () => { if(!ready) return; clearTimeout(timer); timer = setTimeout(push, 800); };

  // every existing save() marks unsaved edits here and syncs them
  const _save = save;
  save = function(){ edits++; ls(DIRTY, '1'); const out = _save.apply(this, arguments); later(); return out; };
  // leaving the tab: send what's waiting now (edits it misses are sent from here on the next visit, if nobody saved since)
  document.addEventListener('visibilitychange', () => { if(document.hidden && ready && timer){ clearTimeout(timer); timer = null; push(); } });

  // start: the server copy wins, unless this browser has unsaved edits made on top of the server's current version
  async function start(){
    if(!be()){ return; }
    try{
      const res = await fetch(be() + '/api/state');
      if(!res.ok) throw new Error('HTTP ' + res.status);
      const j = await res.json();
      const server = j.root, local = ROOT, dirty = !!localStorage.getItem(DIRTY);
      const mine = dirty && j.role !== 'client' && base === (j.savedAt || 0); // a client never pushes a cached copy
      const useServer = !!(server?.agencies || []).some(a => a.projects?.length) && !mine; // an empty server takes this browser's copy
      if(useServer && dirty){ // edited on an older version: someone saved since. Keep this browser's copy, don't overwrite theirs.
        ls('gq_state_conflict', JSON.stringify(local));
        toast('Someone saved this workspace after your last changes here. Theirs is loaded; your unsaved copy is kept in this browser as a backup.');
      }
      base = j.savedAt || 0; ls(BASE, base);
      if(useServer){
        ROOT = server; S = null; ls(DIRTY);
        const ag = ROOT.agencies.find(a => a.id === ROOT.cur?.a) || ROOT.agencies[0];
        const pr = ag.projects.find(p => p.id === ROOT.cur?.p) || ag.projects[0];
        openProject(ag.id, pr.id);
        S.view = 'home';
        try{ localStorage.setItem(ROOT_KEY, JSON.stringify(ROOT)); }catch(_){}
        render();
        sent = snap();
      }
      ready = true;
      if(!useServer) push(); // first run on this server, or this browser's unsaved edits: upload them
    }catch(e){ setTimeout(start, 5000); } // never save before the server copy is read: a blind push could replace it
  }
  start();
})();
