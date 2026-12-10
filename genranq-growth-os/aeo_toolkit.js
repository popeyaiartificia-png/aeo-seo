// ===================== AEO TOOLKIT — features ported from the previous product (sve engine, via the Papermark backend) =====================
// AI-crawler access · deep page audit (technical + answer readiness + Microdata/RDFa) · llms.txt · crawler logs · Wikidata sameAs · IndexNow
const AEO_SEARCH = ['oai-searchbot', 'chatgpt-user', 'claude-searchbot', 'perplexitybot', 'bingbot', 'googlebot'];
const aeoBe = () => (typeof gqBackend === 'function' ? gqBackend() : S.setup?.backend || '').replace(/\/+$/, '');
function aeoS(){ S.aeo = S.aeo || {}; return S.aeo; }
async function aeoApi(path, body){
  const be = aeoBe(); if(!be) throw new Error(`Start the ${APP_NAME} backend (server.py) to run these checks`);
  const r = await fetch(be + path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {});
  let j = null; try{ j = await r.json(); }catch(e){}
  if(!r.ok) throw new Error((j && (typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail))) || ('HTTP ' + r.status));
  return j; }
const aeoHome = () => 'https://' + S.project.domain + '/';
const aeoFull = p => p.full || (/^https?:/.test(p.url || '') ? p.url : 'https://' + S.project.domain + (p.url || '/'));
async function aeoRun(key, fn){ S.ui.aeoBusy = key; render(); try{ await fn(); }catch(e){ toast(e.message); } S.ui.aeoBusy = ''; save(); render(); }
const aeoBtn = (a, label, cls = 'pri') => `<button class="btn sm ${cls}" data-a="${a}" ${S.ui.aeoBusy ? 'disabled' : ''}>${S.ui.aeoBusy === a ? '⏳ Working…' : label}</button>`;
const aeoSev = s => `<span class="pill ${s === 'P1' ? 'bad' : s === 'P2' ? '' : 'ok'}" style="font-size:11px">${s}</span>`;
const aeoYes = b => b ? '<span style="color:var(--ok,#16a34a)">✓ allowed</span>' : '<span style="color:var(--bad,#dc2626)">✗ blocked</span>';
const aeoTbl = (head, rows) => `<div class="tbl"><table><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr>${rows.join('') || `<tr><td colspan="${head.length}">Nothing found</td></tr>`}</table></div>`;
const aeoHead = (title, btns) => `<div class="row" style="justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px"><b>${title}</b><span class="row" style="gap:6px">${btns}</span></div>`;
const aeoFaint = t => t ? `<span class="faint" style="font-size:11.5px">${esc(t)}</span>` : '';

function vAeoTools(){
  if(!S.project?.domain) return '<div class="card">Add a project first.</div>';
  const A = aeoS(), pages = (S.pages || []).map(aeoFull), c = A.crawlers, au = A.audit, ll = A.llms || {}, lg = A.logs, wd = A.wiki, ix = A.indexnow;
  const crawl = `<div class="card col" style="gap:8px">${aeoHead('🤖 AI crawler access', aeoBtn('aeoCrawlers', 'Check robots.txt + bots'))}
    ${aeoFaint('Reads robots.txt for each documented AI and search crawler, then requests the homepage as Googlebot, OAI-SearchBot and GPTBot to spot firewall or CDN differences.')}
    ${c ? `<span style="font-size:12px">${esc(c.robots.url || '')} · HTTP ${c.robots.status ?? '—'} · ${esc(c.robots.mode || '')} · checked ${esc((c.at || '').slice(0, 16).replace('T', ' '))}</span>
      ${aeoTbl(['Crawler', 'Purpose', 'robots.txt'], c.bots.map(b => `<tr><td>${esc(b.token)}</td><td>${esc(b.purpose)}</td><td>${aeoYes(b.allowed)}</td></tr>`))}
      ${c.probes?.responses ? aeoTbl(['Requested as', 'Result', 'HTTP', 'Differs from a normal visitor'], c.probes.responses.map(r => `<tr><td>${esc(r.token)}</td><td>${esc(r.state)}</td><td>${r.status ?? '—'}</td><td>${(r.differences_from_baseline || []).length ? `<b style="color:var(--bad,#dc2626)">${esc(r.differences_from_baseline.join(', '))}</b>` : r.simulated ? 'no' : 'baseline'}</td></tr>`)) + aeoFaint(c.probes.limitations) : c.probes?.error ? `<span class="note">${esc(c.probes.error)}</span>` : ''}
      ${c.bots.some(b => !b.allowed && AEO_SEARCH.includes(b.token)) ? '<button class="btn sm" data-a="aeoCrawlTask" style="align-self:flex-start">Create task: unblock answer-engine crawlers</button>' : ''}` : ''}</div>`;
  const audit = `<div class="card col" style="gap:8px">${aeoHead('🔬 Deep page audit: technical + answer readiness', au ? '<button class="btn sm" data-a="aeoTaskAll">Create tasks for P1 + P2</button>' : '')}
    <div class="row" style="gap:6px;flex-wrap:nowrap"><input id="aeo_url" list="aeo_pages" value="${esc(au?.url || aeoHome())}" style="flex:1"><datalist id="aeo_pages">${pages.map(u => `<option value="${esc(u)}">`).join('')}</datalist>${aeoBtn('aeoAudit', 'Audit page')}</div>
    ${au ? `<span style="font-size:12px">${esc(au.url)} · HTTP ${au.status} · ${au.word_count ?? '?'} words · JSON-LD: ${esc((au.schema.json_ld || []).join(', ') || 'none')} · Microdata: ${esc((au.schema.microdata || []).join(', ') || 'none')} · RDFa: ${esc((au.schema.rdfa || []).join(', ') || 'none')}${(au.hreflang || []).length ? ' · hreflang: ' + esc(au.hreflang.map(h => h.lang).join(', ')) : ''}</span>
      ${aeoTbl(['', 'Finding', 'Evidence', ''], au.findings.map((f, i) => `<tr><td>${aeoSev(f.sev)}</td><td>${esc(f.title)}</td><td style="font-size:11.5px">${esc(f.detail)}</td><td><button class="btn sm" data-a="aeoTask" data-x="${i}">Task</button></td></tr>`))}
      ${au.answer_readiness?.criteria ? `<details><summary style="cursor:pointer;font-size:12.5px">Answer readiness: what a reviewer should judge</summary>${Object.values(au.answer_readiness.criteria).map(q => `<div style="font-size:12px;margin:6px 0">${q.state === 'not_observed' ? '⬜' : '🟨'} <b>${esc(q.question)}</b>${(q.evidence || []).slice(0, 2).map(e => `<div class="faint" style="margin-left:18px">“${esc(String(e.value).slice(0, 160))}” (${esc(e.source)})</div>`).join('')}</div>`).join('')}${aeoFaint(au.answer_readiness.limitations)}</details>` : ''}` : ''}</div>`;
  const llms = `<div class="card col" style="gap:8px">${aeoHead('📄 llms.txt', aeoBtn('aeoLlms', 'Check live file', '') + aeoBtn('aeoLlmsGen', 'Generate draft'))}
    ${ll.live ? `<span style="font-size:12px">${esc(ll.live.url)}: ${ll.live.exists ? 'found, ' + (ll.live.validation.valid ? 'valid format' : 'problems: ' + esc(ll.live.validation.problems.join('; '))) : 'not published (HTTP ' + (ll.live.status ?? '—') + ')'}</span>` : ''}
    ${ll.draft ? `<textarea id="aeo_llms" rows="10" style="font-family:monospace;font-size:11.5px">${esc(ll.draft.text)}</textarea><div class="row" style="gap:6px;align-items:center"><button class="btn sm" data-a="aeoLlmsDl">⬇ Download llms.txt</button>${aeoFaint((ll.draft.validation.valid ? 'Valid structure' : 'Check: ' + ll.draft.validation.problems.join('; ')) + ` · ${ll.draft.validation.links} links. Edit it, then upload to the site root.`)}</div>` : ''}
    ${aeoFaint((ll.draft || ll.live || {}).note || 'Optional: llms.txt is a proposal (llmstxt.org); no answer engine has documented that it changes inclusion or citation.')}</div>`;
  const logs = `<div class="card col" style="gap:8px"><b>📈 AI crawler log analysis</b>
    ${aeoFaint('Upload a web server access log (Apache / Nginx combined format). Shows which AI crawlers really visit, what they fetch, and requests to paths robots.txt disallows. IP addresses are not stored.')}
    <label class="btn sm" style="align-self:flex-start">${S.ui.aeoBusy === 'aeoLogs' ? '⏳ Analysing…' : '⬆ Upload access log'}<input type="file" data-aeolog="1" hidden></label>
    ${lg ? `<span style="font-size:12px">${lg.lines_parsed} lines read${lg.lines_unparsed ? ' · ' + lg.lines_unparsed + ' not in combined format' : ''}</span>${aeoTbl(['Crawler', 'robots.txt', 'Requests', 'Paths', 'Disallowed hits', 'Assessment'], lg.bots.map(b => `<tr><td>${esc(b.token)}</td><td>${aeoYes(b.robots_allows_homepage)}</td><td>${b.requests}</td><td>${b.unique_paths}</td><td>${b.requests_to_disallowed_paths || 0}</td><td style="font-size:11.5px">${esc(b.assessment)}</td></tr>`))}` : ''}</div>`;
  const wiki = `<div class="card col" style="gap:8px"><b>🧭 Entity check: Wikidata vs your schema sameAs</b>
    <div class="row" style="gap:6px"><input id="aeo_qid" placeholder="Wikidata item id, e.g. Q95" value="${esc(wd?.qid || '')}" style="width:240px">${aeoBtn('aeoWiki', 'Compare')}</div>
    ${wd ? `<span style="font-size:12px"><b>${esc(wd.wikidata.fields?.name || wd.qid)}</b> ${esc(wd.wikidata.description || '')}</span>
      <div style="font-size:12px"><b>On Wikidata, missing from your sameAs:</b> ${wd.gaps.listed_on_wikidata_not_declared.map(esc).join(', ') || 'none'}</div>
      <div style="font-size:12px"><b>In your sameAs, not on Wikidata:</b> ${wd.gaps.declared_not_on_wikidata.map(esc).join(', ') || 'none'}</div>${aeoFaint(wd.gaps.note)}` : ''}</div>`;
  const idx = `<div class="card col" style="gap:8px">${aeoHead('⚡ IndexNow: tell Bing (and Copilot) about new or changed pages', aeoBtn('aeoIdx', ix ? 'Verify again' : 'Set up'))}
    ${ix ? `<span style="font-size:12px">Key file <code>${esc(ix.key_file_url)}</code> containing <code>${esc(ix.key)}</code>: ${ix.verified ? '<b style="color:var(--ok,#16a34a)">verified</b>' : '<b>not on the site yet</b>'}</span>
      <div class="row" style="gap:6px">${ix.verified ? aeoBtn('aeoIdxSubmit', `Submit ${Math.max(pages.length, 1)} URL(s)`) : '<button class="btn sm" data-a="aeoIdxDl">⬇ Download key file</button>'}</div>
      ${ix.last ? `<span style="font-size:12px">Last submit ${esc(ix.last.at.slice(0, 16).replace('T', ' '))}: ${ix.last.submitted} URLs · HTTP ${ix.last.http_status}${ix.last.accepted ? ' · accepted' : ''}</span>` : ''}${aeoFaint(ix.note)}` : ''}</div>`;
  const rd = A.renderDiff;
  const renderCard = `<div class="card col" style="gap:8px">${aeoHead('🖥️ JavaScript vs raw HTML rendering comparison', '')}
    ${aeoFaint('Compares raw HTML against Chromium-rendered DOM (same-host GET only). Catches titles, headings, links or JSON-LD that only appear after JavaScript runs.')}
    <div class="row" style="gap:6px;flex-wrap:nowrap"><input id="aeo_rurl" list="aeo_pages" value="${esc(rd?.url || aeoHome())}" style="flex:1">${aeoBtn('aeoRenderDiff', 'Compare raw vs JS')}</div>
    ${rd ? (rd.rendered?.state === 'completed'
      ? `<span style="font-size:12px">${esc(rd.url)} · HTTP ${rd.status} · ${rd.rendered.elapsed_ms ?? '?'} ms · ${Object.keys(rd.rendered.differences || {}).length} difference(s)</span>
         ${aeoTbl(['Field', 'Raw HTML', 'JS-rendered DOM'], ['title', 'meta_description', 'h1', 'word_count', 'links', 'jsonld_types', 'canonicals', 'noindex'].map(f => {
           const diff = (rd.rendered.differences || {})[f];
           const rawV = diff ? diff.raw : rd.raw?.[f];
           const renV = diff ? diff.rendered : rd.raw?.[f];
           const fmt = v => Array.isArray(v) ? v.join(', ') || 'none' : (v === true ? 'yes' : v === false ? 'no' : (v ?? '—'));
           return `<tr ${diff ? 'style="background:var(--warnSoft,#fff3dd)"' : ''}><td><b>${esc(f)}</b>${diff ? ' <span class="pill warn" style="font-size:10px">changed</span>' : ''}</td><td style="font-size:11.5px">${esc(String(fmt(rawV)).slice(0, 140))}</td><td style="font-size:11.5px">${esc(String(fmt(renV)).slice(0, 140))}</td></tr>`;
         }))}
         ${aeoFaint(rd.rendered.limitations || '')}`
      : `<div class="note" style="font-size:12px"><b>Raw HTML observed:</b> ${esc(rd.raw?.title || 'no title')} · ${rd.raw?.word_count ?? 0} words · ${rd.raw?.links ?? 0} links · JSON-LD: ${esc((rd.raw?.jsonld_types || []).join(', ') || 'none')}<br><b>JS rendering:</b> ${esc(rd.rendered?.reason || rd.rendered?.state || 'unavailable')}</div>`) : ''}</div>`;
  return `<div class="col" style="gap:14px"><div class="card col" style="gap:4px"><h2 style="margin:0">AEO Toolkit</h2>${aeoFaint(`Checks for ${S.project.domain} that answer engines (ChatGPT, Perplexity, Claude, Gemini, Copilot) depend on. Results are evidence to review, not ranking or citation guarantees.`)}</div>${crawl}${audit}${renderCard}${llms}${logs}${wiki}${idx}</div>`;
}

function aeoMk(au, f){
  let path = au.url; try{ path = new URL(au.url).pathname; }catch(e){}
  return createItem({mod:'technical', kind:'tech', prefix:'AEO', title:`${f.title} (${path})`, url:au.url, prio:f.sev,
    evidence:`Deep page audit, AEO Toolkit: ${f.title}${f.detail ? ': ' + f.detail : ''}`, dedupe:'aeo:' + au.url + ':' + f.title}); }

const AEO_ACT = {
  aeoCrawlers: () => aeoRun('aeoCrawlers', async () => { const j = await aeoApi('/api/aeo/crawlers?domain=' + encodeURIComponent(S.project.domain)); j.at = nowIso(); aeoS().crawlers = j; }),
  aeoCrawlTask: () => { const bl = aeoS().crawlers.bots.filter(b => !b.allowed && AEO_SEARCH.includes(b.token)).map(b => b.token);
    createItem({mod:'technical', kind:'tech', prefix:'AEO', title:'robots.txt blocks answer-engine crawlers: ' + bl.join(', '), url:'/robots.txt', prio:'P1',
      evidence:'AEO Toolkit robots.txt check. Blocked: ' + bl.join(', '), dedupe:'aeo:robots'}); toast('Task created'); },
  aeoAudit: () => { const u = val('aeo_url').trim() || aeoHome(); return aeoRun('aeoAudit', async () => { aeoS().audit = await aeoApi('/api/aeo/audit?url=' + encodeURIComponent(u)); }); },
  aeoRenderDiff: () => { const u = val('aeo_rurl').trim() || aeoHome(); return aeoRun('aeoRenderDiff', async () => { aeoS().renderDiff = await aeoApi('/api/sve/render-diff?url=' + encodeURIComponent(u)); }); },
  aeoTask: d => { const au = aeoS().audit; aeoMk(au, au.findings[+d.x]); toast('Task created'); },
  aeoTaskAll: () => { const au = aeoS().audit; const n = au.findings.filter(f => f.sev !== 'P3').map(f => aeoMk(au, f)).length; toast(n + ' tasks created'); },
  aeoLlms: () => aeoRun('aeoLlms', async () => { (aeoS().llms = aeoS().llms || {}).live = await aeoApi('/api/aeo/llms?domain=' + encodeURIComponent(S.project.domain)); }),
  aeoLlmsGen: () => aeoRun('aeoLlmsGen', async () => {
    let pages = (S.pages || []).filter(p => !p.noindex && !(+p.code >= 300)).map(p => ({url:aeoFull(p), title:p.title, description:p.desc}));
    if(!pages.length){ const sm = await aeoApi('/api/sitemap?domain=' + encodeURIComponent(S.project.domain)); pages = sm.urls.slice(0, 200).map(u => ({url:u.url})); }
    if(!pages.length) pages = [{url:aeoHome(), title:S.project.name}];
    const P = S.project, summary = [P.name, P.industry, P.city ? 'in ' + P.city : ''].filter(Boolean).join(' · ');
    (aeoS().llms = aeoS().llms || {}).draft = await aeoApi('/api/aeo/llms/generate', {name:P.name, summary, pages}); }),
  aeoLlmsDl: () => { saveFile('llms.txt', new TextEncoder().encode(val('aeo_llms'))); return 'norender'; },
  aeoWiki: () => { const q = val('aeo_qid').trim(); return aeoRun('aeoWiki', async () => { if(!q) throw new Error('Type a Wikidata id such as Q95');
    const j = await aeoApi(`/api/aeo/wikidata?qid=${encodeURIComponent(q)}&domain=${encodeURIComponent(S.project.domain)}`); j.qid = q; aeoS().wiki = j; }); },
  aeoIdx: () => aeoRun('aeoIdx', async () => { const last = aeoS().indexnow?.last; aeoS().indexnow = Object.assign(await aeoApi('/api/aeo/indexnow?domain=' + encodeURIComponent(S.project.domain)), last ? {last} : {}); }),
  aeoIdxDl: () => { const ix = aeoS().indexnow; saveFile(ix.key + '.txt', new TextEncoder().encode(ix.key)); return 'norender'; },
  aeoIdxSubmit: () => aeoRun('aeoIdxSubmit', async () => { const urls = (S.pages || []).map(aeoFull); if(!urls.length) urls.push(aeoHome());
    const j = await aeoApi('/api/aeo/indexnow', {domain:S.project.domain, urls}); j.at = nowIso(); aeoS().indexnow.last = j; toast(`${j.submitted} URLs sent to IndexNow (HTTP ${j.http_status})`); }),
};
document.addEventListener('change', e => { const f = e.target; if(!f.dataset?.aeolog || !f.files?.[0]) return; const file = f.files[0]; f.value = '';
  aeoRun('aeoLogs', async () => { aeoS().logs = await aeoApi('/api/aeo/logs', {domain:S.project.domain, log:(await file.text()).slice(0, 20000000)}); }); });

VIEWS.aeotools = vAeoTools;
HOW.aeotools = ['AEO checks from the previous product, run on your backend.', ['AI crawler access: robots.txt + live bot requests', 'Deep page audit: technical issues, Microdata/RDFa, answer readiness', 'llms.txt, crawler logs, Wikidata sameAs, IndexNow']];
{ const g = NAV.find(x => x[0] === 'Modules') || NAV[1]; const i = g[1].findIndex(e => e[0] === 'aivis'); g[1].splice(i >= 0 ? i + 1 : g[1].length, 0, ['aeotools', 'AEO Toolkit', 'spark']); }
Object.assign(ACT, AEO_ACT);
if(location.hash === '#aeotools') S.view = 'aeotools';
render();
