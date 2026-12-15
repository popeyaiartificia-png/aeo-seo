// ===================== WORKSPACE PERSISTENCE =====================
// The whole workspace (companies → projects → tasks) is saved to the server (/api/state), not only to this
// browser. localStorage stays as a fast local copy, but its ~5 MB limit can no longer lose a project.
// Saves merge project by project (server.py _merge): each save lists what this tab changed since it last loaded or saved,
// and each project carries the rev it was edited from. A project someone else changed in the meantime is never written
// over: the server keeps theirs and says so. People working on different projects never clash.
(function(){
  const be = () => (typeof gqBackend === 'function' && gqBackend() || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, '');
  const DIRTY = 'gq_state_dirty', SYNCED = 'gq_state_synced', META = '#meta';
  const ls = (k, v) => { try{ v === undefined ? localStorage.removeItem(k) : localStorage.setItem(k, v); }catch(_){} };
  const hash = s => { // cyrb53: a fingerprint, so "changed since the server's copy" needs no second copy of the workspace
    let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
    for(let i = 0, c; i < s.length; i++){ c = s.charCodeAt(i); h1 = Math.imul(h1 ^ c, 2654435761); h2 = Math.imul(h2 ^ c, 1597334677); }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return 4294967296 * (2097151 & h2) + (h1 >>> 0);
  };
  const skip = (k, v) => (k === 'rev' || k === 'metaRev' || k === 'savedAt' || k === 'changes') ? undefined : v;
  // the workspace split the way the server merges it: {key: [fingerprint, rev]} per project, plus the company-level part
  function parts(root){
    if(root === ROOT && S) curProjectRec().state = S;
    const out = {[META]: [hash(JSON.stringify({...root, cur: 0, agencies: (root.agencies || []).map(a => ({...a, projects: 0}))}, skip)), root.metaRev || 0]};
    for(const a of root.agencies || []) for(const p of a.projects || []) out[a.id + '::' + p.id] = [hash(JSON.stringify(p, skip)), p.rev || 0];
    return out;
  }
  let synced = {}; // the server's copy as this browser last loaded or saved it
  try{ synced = JSON.parse(localStorage.getItem(SYNCED) || '{}'); }catch(_){}
  const remember = () => ls(SYNCED, JSON.stringify(synced));
  let timer = null, warned = false, shown = '', ready = false, busy = false, again = false, edits = 0;

  async function push(){
    clearTimeout(timer); timer = null;
    if(!be() || !ROOT) return;
    if(busy){ again = true; return; } // one save at a time
    busy = true;
    const n = edits;
    try{
      const now = parts(ROOT);
      const projects = Object.keys(now).filter(k => k !== META && now[k][0] !== synced[k]?.[0]);
      const deleted = Object.fromEntries(Object.keys(synced).filter(k => k !== META && !(k in now)).map(k => [k, synced[k][1]]));
      const meta = now[META][0] !== synced[META]?.[0];
      if(!projects.length && !Object.keys(deleted).length && !meta){ if(edits === n) ls(DIRTY); return; } // nothing to save
      const r = await fetch(be() + '/api/state', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...ROOT, changes: {projects, deleted, meta}})});
      if(!r.ok) throw new Error(r.status === 422 ? (await r.json()).detail : 'HTTP ' + r.status);
      const j = await r.json(), lost = new Set(j.conflicts || []);
      for(const a of ROOT.agencies || []) for(const p of a.projects || []){
        const k = a.id + '::' + p.id;
        if(k in (j.revs || {})){ p.rev = j.revs[k]; synced[k] = [now[k][0], p.rev]; }
      }
      for(const k in deleted) if(!lost.has(k)) delete synced[k];
      if(meta && !lost.has('company settings')){ ROOT.metaRev = j.metaRev; synced[META] = [now[META][0], j.metaRev]; }
      ROOT.savedAt = j.savedAt; remember();
      if(edits === n) ls(DIRTY); // edits made while this save was in flight still need theirs
      window.__serverSaved = Date.now(); warned = false;
      if(lost.size && [...lost].join() !== shown){
        shown = [...lost].join(); ls('gq_state_conflict', JSON.stringify(ROOT));
        const names = [...lost].map(k => k === 'company settings' ? k : (ROOT.agencies.flatMap(a => (a.projects || []).filter(p => a.id + '::' + p.id === k))[0]?.name || k));
        toast(`Someone else changed ${names.join(', ')} after you opened it, so your changes there weren’t saved (this browser keeps a backup). Reload to see theirs.`);
      }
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
  // leaving the tab: send what's waiting now (anything it misses is merged in from here on the next visit)
  document.addEventListener('visibilitychange', () => { if(document.hidden && ready && timer) push(); });

  // start: merge in edits this browser never got to the server, then load the server's copy
  async function start(){
    if(!be()){ return; }
    try{
      if(localStorage.getItem(DIRTY) && synced[META]) await push();
      const res = await fetch(be() + '/api/state');
      if(!res.ok) throw new Error('HTTP ' + res.status);
      const server = (await res.json()).root;
      if((server?.agencies || []).some(a => a.projects?.length)){
        ROOT = server; S = null;
        const ag = ROOT.agencies.find(a => a.id === ROOT.cur?.a) || ROOT.agencies[0];
        const pr = ag.projects.find(p => p.id === ROOT.cur?.p) || ag.projects[0];
        openProject(ag.id, pr.id);
        S.view = 'home';
        try{ localStorage.setItem(ROOT_KEY, JSON.stringify(ROOT)); }catch(_){}
        render();
        synced = parts(ROOT); remember(); ls(DIRTY);
      } else synced = {}; // an empty server (first run, or a new database) takes this browser's copy
      ready = true;
      if(!synced[META]) push(); // first run on this server: upload this browser's copy
    }catch(e){ setTimeout(start, 5000); } // never save before the server copy is read: a blind push could replace it
  }
  start();
})();
