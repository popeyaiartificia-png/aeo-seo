// ===================== ONBOARDING AUTOFILL =====================
// One click: the backend reads the client's site + connected tools (Search Console, Semrush, Ahrefs),
// sends one prompt to the project's LLM (onboard_routes.py) and every onboarding step is filled.
// Never overwrites what the client typed unless "replace" is ticked. Each filled field keeps its source + confidence.
(function(){
  const be = () => (typeof gqBackend === 'function' && gqBackend() || (/^https?:$/.test(location.protocol) ? location.origin : '')).replace(/\/+$/, '');
  const empty = v => v === undefined || v === null || (typeof v === 'string' ? !v.replace('—', '').trim() : Array.isArray(v) ? !v.length || v.every(x => x && typeof x === 'object' && !Object.values(x).some(Boolean)) : false);
  const BOOLS = ['ymyl', 'aeoFaq', 'gbReviews'];
  // fields each step owns; any field not listed belongs to step 2 (Scope & goals details)
  const STEP_KEYS = [
    ['name', 'industry', 'desc', 'country', 'locations', 'language', 'services', 'usp'],
    ['audience', 'icp'],
    null,
    ['competitors', 'seeds', 'children'],
    ['voice', 'dos', 'donts', 'geoPrompts'],
    ['cms', 'geoEngines', 'soHandles'],
  ];
  const stepOf = k => { const i = STEP_KEYS.findIndex(a => a?.includes(k)); return i < 0 ? 2 : i; };
  const CLIENT_KEYS =['website', 'name', 'industry', 'country', 'language', 'desc', 'locations', 'services', 'usp', 'audience', 'goal', 'targets', 'competitors', 'seeds'];

  async function fillAll(){
    const o = S.onboard, d = o?.d; if(!d) return;
    const site = (d.website || S.project.domain || '').trim();
    if(!site){ toast('Enter the website first'); return; }
    if(!be()){ toast('Start the backend (server.py) to fill with AI'); return; }
    S.ui.obFill = {busy: true}; render();
    try{
      const client = {}; CLIENT_KEYS.forEach(k => { if(!empty(d[k]) && !d.aiFilled?.[k]) client[k] = d[k]; });
      const r = await fetch(be() + '/api/onboard/autofill', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({website: site, client, model: d.llm})});
      const j = await r.json().catch(() => ({}));
      if(!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'HTTP ' + r.status);
      const filled = [], kept = []; d.aiFilled = d.aiFilled || {};
      const st = o.step || 0;
      Object.entries(j.fields || {}).forEach(([k, v]) => {
        if(stepOf(k) !== st) return; // only this step's fields
        const mine = !d.aiFilled[k] && (BOOLS.includes(k) ? d[k] !== undefined : !empty(d[k]));
        if(mine && !S.ui.obReplace){ kept.push(k); return; }
        d[k] = Array.isArray(v) || (v && typeof v === 'object') ? JSON.parse(JSON.stringify(v)) : v;
        d.aiFilled[k] = j.meta?.[k] || {source: 'AI', confidence: 'medium'};
        filled.push(k);
      });
      if(filled.includes('seeds') || filled.includes('children')) d.kwMap = null; // keyword map rebuilds from the new seeds
      if(filled.includes('competitors')) d.compSrc = 'AI autofill';
      if(filled.includes('seeds')) d.kwSrc = 'AI autofill — review before launch';
      S.ui.obFill = {at: nowIso(), step: st, filled, kept, used: j.used || [], skipped: j.skipped || [], model: j.model, provider: j.provider,
        low: filled.filter(k => ['low', 'none'].includes(d.aiFilled[k]?.confidence))};
      log(`Onboarding autofill (step ${st + 1}): ${filled.length} fields from ${(j.used || []).join(', ')} (${j.model})`, 'A9');
      toast(`${filled.length} fields filled on this step. Check the highlighted ones.`);
    }catch(e){ S.ui.obFill = {err: e.message}; }
    save(); render();
  }

  function panel(){
    const d = S.onboard.d, f0 = S.ui.obFill || {}, f = f0.at && f0.step !== (S.onboard.step || 0) ? {} : f0; // status belongs to the step it ran on
    const status = f.busy ? '<span class="muted">Reading the website and connected tools, then asking the AI… (20–60 s)</span>'
      : f.err ? `<span class="ob-fill-err">⚠ ${esc(f.err)}</span>`
      : f.at ? `<span>✓ <b>${f.filled.length}</b> fields filled from ${esc(f.used.join(', '))} · ${esc(f.model || '')}${f.kept.length ? ` · kept your ${f.kept.length} answers` : ''}</span>${f.skipped.length ? `<small class="faint">Not used: ${esc(f.skipped.join(' · '))}</small>` : ''}${f.low.length ? `<small class="ob-fill-low">Check these, the evidence was thin: ${esc(f.low.join(', '))}</small>` : ''}`
      : '<span class="muted">Fills this step from the website and the tools you connected. Your own answers are kept.</span>';
    return `<div class="ob-fill"><span class="gs-ico soft">${window.gqIcon?.('wand') || '✨'}</span>
      <div class="ob-fill-body"><b>AI autofill</b>${status}</div>
      <div class="ob-fill-actions"><button class="btn ${f.at ? '' : 'pri'}" data-a="obFillAll" ${f.busy ? 'disabled' : ''}>${f.busy ? 'Filling…' : f.at ? 'Fill this step again' : 'Fill this step'}</button>
      <label><input type="checkbox" data-ch="ui" data-k="obReplace" ${S.ui.obReplace ? 'checked' : ''}> Replace my answers</label></div></div>`;
  }

  // highlight AI-filled fields with their source + confidence
  function mark(h){
    const af = S.onboard?.d?.aiFilled || {};
    Object.entries(af).forEach(([k, m]) => {
      const attr = ` data-ai="${esc(m.confidence || 'medium')}" title="AI · ${esc(m.confidence || '')} confidence · ${esc(m.source || '')}"`;
      h = h.split(`data-ch="obF" data-k="${k}"`).join(`data-ch="obF" data-k="${k}"${attr}`);
      if(k === 'icp') h = h.split('data-ch="obIcp"').join('data-ch="obIcp"' + attr);
    });
    return h;
  }

  const _vo = vOnboard;
  vOnboard = function(){ const h = _vo(); if(!S.onboard) return h; return mark(h.replace('</header>', '</header>' + panel()).replace(/<div class="row" style="gap:8px"><button class="btn ai" data-a="obAI"[\s\S]*?<\/details>/, '')); }; // old per-site finder: the panel replaces it
  VIEWS.onboard = vOnboard;

  // typing in a field makes it the client's answer again
  document.addEventListener('input', e => { const k = e.target.dataset?.k; if(S?.view === 'onboard' && e.target.dataset?.ch === 'obF' && S.onboard?.d?.aiFilled?.[k]){ delete S.onboard.d.aiFilled[k]; e.target.removeAttribute('data-ai'); } }, true);

  Object.assign(ACT, {obFillAll: fillAll, obAI: fillAll});
  render();
})();
