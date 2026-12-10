// ===================== WORKSPACE PERSISTENCE =====================
// The whole workspace (companies → projects → tasks) is saved to the server (/api/state), not only to this
// browser. localStorage stays as a fast local copy, but its ~5 MB limit can no longer lose a project:
// on start the newer of the two copies wins, and every save() is pushed to the server shortly after.
(function(){
  const be = () => (typeof gqBackend === 'function' && gqBackend() || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, '');
  const realProjects = r => (r?.agencies || []).reduce((n, a) => n + (a.projects || []).filter(p => !p.placeholder).length, 0);
  let timer = null, warned = false, ready = false;

  async function push(){
    if(!be() || !ROOT) return;
    try{
      if(S) curProjectRec().state = S;
      const r = await fetch(be() + '/api/state', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(ROOT)});
      if(r.status === 409){ if(!warned){ warned = true; toast('This workspace was updated elsewhere. Reload the page to get the latest copy; changes made here since then are not saved.'); } return; }
      if(!r.ok) throw new Error('HTTP ' + r.status);
      window.__serverSaved = Date.now(); warned = false;
    }catch(e){
      if(!warned){ warned = true; toast('Could not save to the server (' + e.message + '). Changes are only in this browser until it is back.'); }
    }
  }
  const later = () => { if(!ready) return; clearTimeout(timer); timer = setTimeout(push, 800); };

  // every existing save() now stamps the workspace and syncs it
  const _save = save;
  save = function(){ if(ROOT) ROOT.savedAt = Date.now(); const out = _save.apply(this, arguments); later(); return out; };
  window.addEventListener('pagehide', () => { if(ready && be() && ROOT){ try{ if(S) curProjectRec().state = S; navigator.sendBeacon(be() + '/api/state', new Blob([JSON.stringify(ROOT)], {type: 'application/json'})); }catch(_){} } });

  // start: take whichever copy is newer; never replace real projects with an empty workspace
  (async () => {
    if(!be()){ return; }
    try{
      const j = await (await fetch(be() + '/api/state')).json();
      const server = j.root, local = ROOT;
      const useServer = realProjects(server) > 0 && (j.role === 'client' || !realProjects(local) || (server.savedAt || 0) > (local?.savedAt || 0)); // a client never sees a cached team copy
      if(useServer){
        ROOT = server; S = null;
        const ag = ROOT.agencies.find(a => a.id === ROOT.cur?.a) || ROOT.agencies[0];
        const pr = ag.projects.find(p => p.id === ROOT.cur?.p) || ag.projects[0];
        openProject(ag.id, pr.id);
        S.view = 'home';
        try{ localStorage.setItem(ROOT_KEY, JSON.stringify(ROOT)); }catch(_){}
        render();
      }
      ready = true;
      if(!useServer) push(); // first run on this server, or this browser has newer work: upload it
    }catch(e){ ready = true; }
  })();
})();
