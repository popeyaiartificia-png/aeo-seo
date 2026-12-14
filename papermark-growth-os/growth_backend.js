// ===================== Papermark · server-backed modules (growth_routes.py) =====================
// Site Audit (ASV rules engine, evidence, fix verification) · AI Answer Tracking (official APIs)
// Content Intelligence (readiness, intent, briefs, schema, entity/NAP, reviews, internal links, live QA tools)
// Automation (schedules, alerts, browser push, PDF reports, workspace backup, approvals log, billing records)
// + hooks that turn UI-only buttons (prompt test, QA tool keys, approvals) into real backend calls.
(function(){
  const G = {aud: {}, vis: {}, intel: {}, auto: {}};
  const base = () => (typeof gqBackend === 'function' ? gqBackend() : (S?.setup?.backend || '')).replace(/\/+$/, '');

  async function api(path, opts = {}){
    if(!base()) throw new Error('Connect the backend first (Setup → Connections)');
    const init = {method: opts.method || (opts.body !== undefined ? 'POST' : 'GET'), headers: {}};
    if(opts.body !== undefined){ init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    const r = await fetch(base() + path, init);
    let j = null;
    try{ j = await r.json(); }catch(_){}
    if(!r.ok) throw new Error((j && (typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail))) || ('HTTP ' + r.status));
    return j;
  }
  async function download(path, name){
    try{
      const r = await fetch(base() + path);
      if(!r.ok) throw new Error('HTTP ' + r.status);
      const url = URL.createObjectURL(await r.blob());
      const a = Object.assign(document.createElement('a'), {href: url, download: name});
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    }catch(e){ toast('Download failed: ' + e.message); }
  }
  async function busy(key, fn){
    const run = (async () => fn())();  // fn reads its inputs synchronously, before the re-render below replaces them
    G.busy = key; render();
    try{ await run; }catch(e){ toast(e.message || String(e)); }
    G.busy = ''; render();
  }
  const btn = (act, label, cls = 'pri', extra = '') =>
    `<button type="button" class="btn sm ${cls}" data-a="${act}" ${extra} ${G.busy === act ? 'disabled' : ''}>${G.busy === act ? 'Working…' : label}</button>`;
  const lines = id => val(id).split('\n').map(s => s.trim()).filter(Boolean);
  const csvList = s => String(s || '').split(',').map(x => x.trim()).filter(Boolean);
  const pct = v => v === null || v === undefined ? '—' : Math.round(v * 1000) / 10 + '%';
  const sevCls = s => ({critical: 'bad', high: 'bad', medium: 'warn', low: '', info: ''}[s] || '');
  const projDomain = () => (S?.project?.domain || '').replace(/^https?:\/\//, '').replace(/\/.*$/, '');
  const noBackend = () => base() ? '' : `<div class="card" style="border-color:var(--warn,#c80)"><b>Backend not connected.</b> These modules run on your Papermark server. Add the backend URL in Setup → Connections.</div>`;
  const tbl = (head, rows, empty) => `<div class="tbl"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('') || `<tr><td colspan="${head.length}" class="faint">${empty}</td></tr>`}</tbody></table></div>`;

  // ================================================================ SITE AUDIT
  const audContext = () => JSON.stringify([base(), ROOT.cur.a, ROOT.cur.p]);
  async function audLoad(force){
    if(!base() || (G.aud.loaded && !force) || G.aud.loading) return;
    const aud = G.aud;
    aud.loading = true;
    try{
      const {sites} = await api('/api/audit/sites');
      if(aud.context !== audContext()) return;
      aud.sites = sites;
      const dom = sites.find(s => s.domain === aud.domain)?.domain || (sites.find(s => s.domain === projDomain().replace(/^www\./, '')) || sites[0] || {}).domain;
      if(dom) await audOpen(dom);
      const active = sites.find(s => s.latest?.state === 'running')?.latest;
      if(active && !aud.live && aud.context === audContext()){ aud.live = active; audPoll(active.id); }
      aud.err = '';
    }catch(e){ aud.err = e.message; }
    finally{
      aud.loaded = true; aud.loading = false;
      if(aud.context === audContext()) bgRender();
    }
  }
  async function audOpen(domain){
    const aud = G.aud;
    const lookup = {};
    aud.lookup = lookup;
    const params = new URLSearchParams({domain, status: aud.status || 'open', severity: aud.sev || '', q: aud.query || ''});
    const [f, runs] = await Promise.all([api(`/api/audit/findings?${params}`),
                                         api(`/api/audit/runs?domain=${encodeURIComponent(domain)}`)]);
    if(aud.context !== audContext() || aud.lookup !== lookup) return;
    const last = runs.runs.find(r => r.state === 'completed' || r.state === 'partial');
    const run = last ? await api('/api/audit/runs/' + last.id) : null;
    if(aud.context !== audContext() || aud.lookup !== lookup) return;
    Object.assign(aud, {domain, findings: f, runs: runs.runs, run});
  }
  function audPoll(id){
    const aud = G.aud;
    clearTimeout(aud.pollT);
    aud.pollT = setTimeout(async () => {
      if(aud.context !== audContext()) return;
      try{
        const r = await api('/api/audit/runs/' + id);
        if(aud.context !== audContext()) return;
        aud.live = r;
        if(r.state === 'running'){ audPoll(id); }
        else{ aud.live = null; toast(r.state === 'failed' ? 'Audit failed: ' + (r.error || '') : `Audit ${r.state}: ${r.pages ?? 0} pages · ${(r.stats?.findings?.new || 0)} new, ${(r.stats?.findings?.resolved || 0)} resolved`); aud.loaded = false; aud.domain = r.domain; await audLoad(true); return; }
      }catch(e){ aud.live = null; aud.err = e.message; }
      bgRender();
    }, 2500);
  }

  function auditStatus(state){
    return pill(state.replace(/_/g, ' '), ['completed','resolved'].includes(state) ? 'ok' : state === 'failed' ? 'bad' : state === 'open' ? '' : 'warn');
  }

  function auditEvidence(finding){
    if(!finding) return '<p class="insight-empty">Open a finding to review its evidence, recommended fix and verification steps.</p>';
    const {fingerprint, affected_urls, evidence, score_explanation, history} = finding;
    return `<div class="audit-evidence-body">
      <div class="audit-finding-title"><h3>${esc(finding.title)}</h3>${pill(finding.severity, sevCls(finding.severity))}</div>
      <dl class="audit-explanation">
        <div><dt>What we saw</dt><dd>${esc(finding.observation)}</dd></div>
        <div><dt>How to fix</dt><dd>${esc(finding.recommendation)}</dd></div>
        <div><dt>How it is verified</dt><dd>${esc(finding.validation_method)}</dd></div>
        ${finding.false_positives ? `<div><dt>Possible false positives</dt><dd>${esc(finding.false_positives)}</dd></div>` : ''}
      </dl>
      <details class="setup-details" open><summary>Affected URLs (${finding.affected_count})</summary><div class="audit-url-list">${affected_urls.slice(0, 100).map(url => `<div>${/^https?:\/\//i.test(url) ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a>` : esc(url)}</div>`).join('') || 'This finding applies to the whole website.'}
      ${affected_urls.length > 100 ? `<p>Showing 100 of ${affected_urls.length} URLs. Download the findings CSV for the full list.</p>` : ''}</div></details>
      <details class="setup-details" open><summary>Evidence (${evidence.length})</summary><div>
        ${evidence.length ? `<ol class="audit-records">${evidence.slice(0, 30).map(e => `<li><dl>${[
          ['URL', e.url], ['Field', e.field], ['Value', typeof e.value === 'string' ? e.value : JSON.stringify(e.value)],
          ['Test', e.test], ['Observed', e.observed_at]
        ].map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value || '—')}</dd></div>`).join('')}</dl></li>`).join('')}</ol>` : 'No evidence rows.'}
        ${evidence.length > 30 ? `<p>Showing 30 of ${evidence.length} evidence records.</p>` : ''}</div></details>
      <details class="setup-details"><summary>Priority score</summary><div>${score_explanation.map(s => `${esc(s.factor)} ${esc(String(s.value))}${s.multiplier !== undefined ? ' ×' + esc(s.multiplier) : ''}`).join(' · ')}</div></details>
      <div class="audit-triage">
        <label class="f">Triage<select id="gq_tri_status">${['open', 'in_progress', 'accepted_risk', 'false_positive'].map(s => opt(s, s.replace('_', ' '), finding.status)).join('')}</select></label>
        <label class="f">Reason<input id="gq_tri_reason" type="text" placeholder="Required for accepted risk / false positive" value="${esc(finding.status_reason || '')}"></label>
        <div class="row">${btn('gqAudTriage', 'Save triage', 'pri', `data-x="${esc(fingerprint)}"`)}
        ${['open','in_progress'].includes(finding.status) ? btn('gqAudVerify', 'Verify fix', '', `data-x="${esc(fingerprint)}"`) : ''}</div>
      </div>
      ${history.length ? `<details class="setup-details"><summary>Triage history (${history.length})</summary><div>${history.map(h => `<div>${fmtT(h.at)} · <strong>${esc(h.status.replace(/_/g,' '))}</strong> ${esc(h.reason || '')}</div>`).join('')}</div></details>` : ''}
    </div>`;
  }

  function vAudit(){
    const context = audContext();
    if(G.aud.context !== context){ clearTimeout(G.aud.pollT); G.aud = {context}; }
    audLoad();
    const {sites = [], findings, run, live, domain, runs = [], loading, err} = G.aud;
    const card = run?.scorecard;
    const site = sites.find(s => s.domain === domain);
    const selected = findings?.findings.find(x => x.fingerprint === G.aud.sel);
    const diff = run?.stats?.diff;
    const trend = (site?.trend || []).filter(([, health]) => Number.isFinite(health)).slice(-12);
    const metrics = card ? [
      ['Technical health', card.technical_health.value == null ? '—' : card.technical_health.value + '%', `${card.technical_health.numerator}/${card.technical_health.denominator} indexable pages free of critical and high findings`, 'pulse'],
      ['Pages recorded', card.coverage.urls_recorded, `${card.coverage.fetched} fetched · ${card.coverage.blocked_robots} blocked by robots · ${card.coverage.failed} failed${card.coverage.limit_reached ? ' · Page limit reached' : ''}`, 'file'],
      ['Indexable', card.indexability.indexable, `${card.indexability.noindex} noindex · ${card.indexability.canonicalised_elsewhere} canonicalised`, 'layers'],
      ['This run', `${run.stats?.findings?.new ?? 0} new`, `${run.stats?.findings?.resolved ?? 0} resolved · ${run.stats?.findings?.regressed ?? 0} regressed`, 'repeat'],
    ] : [];
    const tabs = [['audit-overview','Overview'], ['audit-findings','Findings'], ['audit-websites','Websites'], ['audit-history','History'], ['audit-rules','Rules']];
    return `<div class="visibility-workspace audit-workspace">
      <header class="hd insight-page"><div><h1>Site Audit</h1><p class="muted">Check crawlability, indexability and page quality. Review the evidence behind each finding and verify your fixes.</p></div>
        <div class="row">${base() ? btn('gqAudReload', '↻ Refresh', 'ghost') : ''}${card ? btn('gqAudPdf', 'PDF report') : ''}</div></header>
      <nav class="insight-nav" aria-label="Audit sections">${tabs.map(([id,label]) => `<button type="button" class="tab ${(G.aud.section || 'audit-overview') === id ? 'on' : ''}" data-a="gqAudJump" data-x="${id}">${label}</button>`).join('')}</nav>
      ${noBackend()}${err ? `<p class="note" role="alert">${esc(err)}</p>` : ''}
      <section class="card audit-run" id="audit-overview" tabindex="-1">
        <header class="insight-heading"><h2>Run an audit</h2></header>
        <form class="audit-run-form" data-audit-run novalidate>
          <label class="f">Website<input id="gq_aud_url" type="url" required value="${esc(G.aud.url ?? (projDomain() ? 'https://' + projDomain() + '/' : ''))}" placeholder="https://example.com/"></label>
          <label class="f">Page limit<select id="gq_aud_pages">${[25, 50, 100, 250, 500].map(n => opt(n, n + ' pages', G.aud.pages || 50)).join('')}</select></label>
          <label class="f">Max click depth<select id="gq_aud_depth">${[2, 4, 6, 10].map(n => opt(n, n, G.aud.depth || 6)).join('')}</select></label>
          <button class="btn pri" ${live || !base() || G.busy === 'gqAudRun' ? 'disabled' : ''}>${live || G.busy === 'gqAudRun' ? 'Audit running…' : 'Run audit'}</button>
        </form>
        <div class="audit-run-status" role="status">${live ? pill(`Running · ${live.progress?.pages || 0} pages fetched`, 'warn') : ''}<span>About one request per second. Crawl directives can extend the run.</span></div>
      </section>
      <section class="card insight-snapshot">
        <header class="insight-heading"><h2>Performance snapshot</h2><span>${card ? esc(domain) + ' · ' + fmtT(run.created_at) : loading ? 'Loading audit history…' : 'Awaiting first audit'}</span></header>
        ${card ? `<div class="insight-metrics">${metrics.map(([label, value, note, icon]) => `<div class="card insight-metric"><div><span class="nav-glyph" aria-hidden="true">${gqIcon(icon)}</span>${label}</div><strong>${value}</strong><small>${note}</small></div>`).join('')}</div>
          <div class="audit-export row">${btn('gqAudCsv', 'Findings CSV', '')}${btn('gqAudPagesCsv', 'Pages CSV', '')}${btn('gqAudSched', 'Re-audit weekly', 'ghost')}</div>
          <p class="muted audit-caption">${esc(card.technical_health.limitations)}</p>` : '<p class="insight-empty">Run an audit to measure site health, crawl coverage and indexability.</p>'}
      </section>
      ${run?.ai_content?.score != null ? (ai => `<section class="card insight-panel"><header class="insight-heading"><h2>AI-written content</h2>
        <span>${pill(`${ai.score}% looks AI-written · ${ai.risk} risk`, ai.risk === 'low' ? 'ok' : ai.risk === 'medium' ? 'warn' : 'bad')}</span></header>
        <p class="muted">${esc(ai.method)}</p>
        ${ai.top_pages.filter(p => p.score >= 30).map(p => `<div><strong>${p.score}%</strong> ${esc(p.url)}</div>`).join('')}
        <details class="setup-details"><summary>What this can cause (${ai.problems.length})</summary><ul>${ai.problems.map(x => `<li>${esc(x)}</li>`).join('')}</ul></details>
        <details class="setup-details" ${ai.risk === 'low' ? '' : 'open'}><summary>How to fix it (${ai.solutions.length})</summary><ol>${ai.solutions.map(x => `<li>${esc(x)}</li>`).join('')}</ol></details>
      </section>`)(run.ai_content) : ''}
      ${card ? `<div class="insight-grid audit-review">
        <section class="card insight-panel"><header class="insight-heading"><h2>Audit health trend</h2><span>${trend.length} scored ${trend.length === 1 ? 'run' : 'runs'}</span></header>
          ${trend.length > 1 ? lineChart(trend.map(([date])=>date), [{name:'Technical health', color:'var(--accent)', vals:trend.map(([,health])=>health)}], {width:640,h:165,max:100,unit:'%',label:'Technical health by audit date'}) : '<p class="insight-empty">Complete two scored audits to see a trend.</p>'}</section>
        <section class="card insight-panel"><header class="insight-heading"><h2>Changes &amp; follow-up</h2></header>
          <div class="audit-change-list">${site ? `<div><span>Open critical and high</span><strong>${site.open.critical + site.open.high}</strong></div><div><span>Waiting to verify</span><strong>${site.verifying}</strong></div>` : ''}
          ${diff ? `<div><span>Changes since the previous audit</span><span>${Object.entries(diff.counts).filter(([,n])=>n).map(([k,n])=>pill(`${k.replace(/_/g, ' ')} ${n}`)).join(' ') || 'None recorded'}</span></div>` : '<p class="muted">Run another audit to compare changes.</p>'}</div>
          <footer><button class="btn ghost" data-a="gqAudJump" data-x="audit-findings">Review findings ↗</button></footer></section>
      </div>` : ''}
      <section class="audit-findings-grid" id="audit-findings" tabindex="-1">
        <section class="card insight-panel">
          <header class="insight-heading"><h2>Findings${findings ? ` (${findings.total})` : ''}</h2><span>Highest priority first</span></header>
          ${findings ? `<div class="audit-filters">
            <form class="audit-search" data-audit-search><input type="search" id="gq_aud_search" aria-label="Search findings" placeholder="Search finding, rule or URL…" value="${esc(G.aud.query || '')}" maxlength="200"><button class="btn">Search</button>${G.aud.query ? btn('gqAudClearSearch', 'Clear', 'ghost') : ''}</form>
            <div class="audit-statuses" role="group" aria-label="Finding status">${['open', 'resolved', 'accepted_risk', 'false_positive', 'all'].map(s => `<button class="tab ${(G.aud.status || 'open') === s ? 'on' : ''}" aria-pressed="${(G.aud.status || 'open') === s}" data-a="gqAudStatus" data-x="${s}">${cap(s.replace(/_/g, ' '))}</button>`).join('')}</div>
            <label class="f">Severity<select id="gq_aud_sev" data-ch="gqAudSev">${opt('', 'All severities', G.aud.sev || '')}${['critical', 'high', 'medium', 'low', 'info'].map(s => opt(s, cap(s), G.aud.sev || '')).join('')}</select></label>
          </div>
          ${tbl(['Priority', 'Severity', 'Finding', 'Rule', 'URLs', 'Status', 'Actions'], findings.findings.map(x => `<tr class="${x.fingerprint === G.aud.sel ? 'audit-selected' : ''}"><td class="mono">${esc(x.priority)}</td><td>${pill(x.severity, sevCls(x.severity))}</td><td><strong>${esc(x.title)}</strong><small>${esc((x.observation || '').slice(0, 160))}</small></td><td class="mono">${esc(x.rule_id)}</td><td>${x.affected_count}</td><td>${auditStatus(x.status)}${x.regressions ? ' ' + pill('regressed ×' + x.regressions, 'bad') : ''}</td><td><div class="row"><button class="btn sm" data-a="gqAudSel" data-x="${esc(x.fingerprint)}" aria-pressed="${x.fingerprint === G.aud.sel}">Evidence</button>${['open', 'in_progress'].includes(x.status) ? btn('gqAudVerify', 'Verify fix', 'ghost', `data-x="${esc(x.fingerprint)}"`) : ''}</div></td></tr>`), 'No findings match the current filters.')}
          ${findings.findings.length < findings.total ? `<p class="muted audit-caption">Showing ${findings.findings.length} of ${findings.total}. Use filters to narrow the full list.</p>` : ''}
          <p class="muted audit-caption">${esc(findings.priority_note || '')}</p>` : '<p class="insight-empty">Findings appear here after an audit has results.</p>'}
        </section>
        ${findings ? `<section class="card insight-panel audit-evidence" id="audit-evidence" tabindex="-1" aria-label="Finding evidence"><header class="insight-heading"><h2>Finding evidence</h2></header>${auditEvidence(selected)}</section>` : ''}
      </section>
      <section class="card insight-panel" id="audit-websites" tabindex="-1">
        <header class="insight-heading"><h2>Websites (${sites.length})</h2></header>
        ${tbl(['Website', 'Health', 'Critical', 'High', 'Medium', 'Low', 'Waiting to verify', 'Last audit', 'Actions'], sites.map(s => `<tr class="${s.domain === domain ? 'audit-selected' : ''}"><td><strong>${esc(s.domain)}</strong></td><td>${s.health == null ? '—' : s.health + '%'}</td><td>${s.open.critical}</td><td>${s.open.high}</td><td>${s.open.medium}</td><td>${s.open.low}</td><td>${s.verifying}</td><td>${s.latest ? `${fmtT(s.latest.created_at)} ${auditStatus(s.latest.state)}` : '—'}</td><td><div class="row"><button class="btn sm" data-a="gqAudOpen" data-x="${esc(s.domain)}">Open</button><button class="btn sm ghost" data-a="gqAudDel" data-x="${esc(s.domain)}" aria-label="Delete audit history for ${esc(s.domain)}" title="Delete audit history">✕</button></div></td></tr>`), 'No audited websites yet.')}
      </section>
      <section class="card insight-panel" id="audit-history" tabindex="-1">
        <header class="insight-heading"><h2>Audit history</h2>${domain ? `<span>${esc(domain)}</span>` : ''}</header>
        ${tbl(['Started', 'State', 'Pages', 'Health', 'New', 'Resolved', 'Regressed'], runs.map(r => `<tr><td>${fmtT(r.created_at)}</td><td>${auditStatus(r.state)}${r.error ? `<small>${esc(r.error)}</small>` : ''}</td><td>${r.pages ?? '—'}</td><td>${r.health == null ? '—' : r.health + '%'}</td><td>${r.stats?.findings?.new ?? '—'}</td><td>${r.stats?.findings?.resolved ?? '—'}</td><td>${r.stats?.findings?.regressed ?? '—'}</td></tr>`), 'No audit runs yet.')}
      </section>
      <section class="card insight-panel" id="audit-rules" tabindex="-1">
        <header class="insight-heading"><h2>Audit rules${G.aud.rules ? ` (${G.aud.rules.rules.length} · v${esc(G.aud.rules.version)})` : ''}</h2>${G.aud.rules ? '' : btn('gqAudRules', 'Show the rules')}</header>
        ${G.aud.rules ? tbl(['Rule', 'Category', 'Severity', 'Fix risk', 'What to do', 'False positives'], G.aud.rules.rules.map(r => `<tr><td><strong>${esc(r.title)}</strong><br><small class="faint">${esc(r.id)}</small></td><td>${esc(r.category)}</td><td>${pill(r.severity)}</td><td>${esc(r.fix_risk)}</td><td style="font-size:11.5px">${esc(r.recommendation)}</td><td style="font-size:11.5px">${esc(r.false_positives)}</td></tr>`), '') : '<p class="faint">Every check the audit runs, with its severity, the fix and known false positives.</p>'}
      </section>
    </div>`;
  }


  // ================================================================ AI ANSWER TRACKING
  async function visLoad(force){
    if(!base() || (G.vis.loaded && !force) || G.vis.loading) return;
    G.vis.loading = true;
    try{
      const [e, b] = await Promise.all([api('/api/visibility/engines'), api('/api/visibility/benchmarks')]);
      G.vis.engines = e; G.vis.list = b.benchmarks;
      const id = G.vis.sel || b.benchmarks[0]?.id;
      if(id) await visOpen(id);
      G.vis.err = '';
    }catch(e){ G.vis.err = e.message; }
    G.vis.loaded = true; G.vis.loading = false; render();
  }
  async function visOpen(id){
    G.vis.sel = id;
    const [s, o] = await Promise.all([api(`/api/visibility/benchmarks/${id}/summary`), api(`/api/visibility/benchmarks/${id}/observations?limit=40`)]);
    G.vis.summary = s; G.vis.obs = o.observations;
  }
  function vVis(){
    visLoad();
    const eng = G.vis.engines?.engines || [], list = G.vis.list || [], s = G.vis.summary, cur = list.find(b => b.id === G.vis.sel);
    const brands = cur ? [cur.brand.name, ...cur.competitors.map(c => c.name)] : [];
    return `${pageHead('AI Answer Tracking', 'Ask ChatGPT, Gemini, Perplexity, Claude, Grok and Google AI features your customers\' questions through their official APIs. Records who is named, recommended and cited, and how that changes over time.', base() ? btn('gqVisReload', '↻ Refresh', 'ghost') : '')}
    ${noBackend()}${G.vis.err ? `<div class="card faint">${esc(G.vis.err)}</div>` : ''}
    <div class="card col" style="gap:8px"><b>Answer engines</b><div class="row" style="gap:6px;flex-wrap:wrap">${eng.map(e => pill(`${e.platform}${e.ready ? '' : ' · add key'}`, e.ready ? 'ok' : '')).join('')}</div>
      <div class="faint" style="font-size:11.5px">${esc(Object.entries(G.vis.engines?.unsupported || {}).map(([k, v]) => `${k}: ${v}`).join(' '))}</div></div>
    <div class="card col" style="gap:10px"><b>New benchmark</b>
      <div class="fields"><label class="f">Your brand<input id="gq_vb_brand" type="text" value="${esc(S?.project?.name || '')}"></label>
      <label class="f">Other names (comma separated)<input id="gq_vb_alias" type="text" placeholder="e.g. Smile Co Dental"></label>
      <label class="f">Your domains<input id="gq_vb_dom" type="text" value="${esc(projDomain())}"></label>
      <label class="f">Country<input id="gq_vb_cc" type="text" value="AU" maxlength="2" style="width:70px"></label></div>
      <div class="fields"><label class="f" style="flex:1">Questions (one per line)<textarea id="gq_vb_q" rows="4" placeholder="best dentist in sydney&#10;how much do dental implants cost"></textarea></label>
      <label class="f" style="flex:1">Competitors (one per line: Name | other names | domain)<textarea id="gq_vb_comp" rows="4" placeholder="Rival Dental | Rival | rivaldental.com.au"></textarea></label></div>
      <div class="row" style="gap:10px;flex-wrap:wrap">${eng.map(e => `<label style="font-size:12.5px"><input type="checkbox" class="gq_vb_eng" value="${e.engine}" ${e.ready ? 'checked' : ''}> ${esc(e.platform)}</label>`).join('')}</div>
      <div>${btn('gqVisCreate', 'Create benchmark')}</div></div>
    <div class="card col" style="gap:8px"><b>Import AI citation research</b><div class="faint" style="font-size:12px">Load the research_data.json made by the Claude skills (ai-citation-intelligence-tracker, ai-visibility-finder, ai-citation-strategist). Re-import after each batch; answers already loaded are skipped.</div>
      <div class="row" style="gap:6px;flex-wrap:wrap"><input id="gq_vr_file" type="file" accept=".json,application/json">${btn('gqVisResearch', 'Import')}</div></div>
    <div class="card col" style="gap:8px"><b>Benchmarks (${list.length})</b>${tbl(['Name', 'Questions', 'Engines', 'Answers', 'Last run', ''], list.map(b => `<tr${b.id === G.vis.sel ? ' style="background:var(--soft)"' : ''}><td><b>${esc(b.name)}</b></td><td>${b.queries.length}</td><td style="font-size:11.5px">${esc(b.engines.join(', '))}</td><td>${b.observations}</td><td>${b.runs[0] ? fmtT(b.runs[0].at) : '—'}</td><td class="row" style="gap:4px">${btn('gqVisRun', 'Run now', 'pri', `data-x="${b.id}"`)}<button class="btn sm" data-a="gqVisOpen" data-x="${b.id}">Results</button><button class="btn sm ghost" data-a="gqVisSched" data-x="${b.id}">Weekly</button><button class="btn sm ghost" data-a="gqVisDel" data-x="${b.id}">✕</button></td></tr>`), 'No benchmarks yet.')}</div>
    ${s && cur ? `<div class="card col" style="gap:8px"><b>${esc(cur.name)} · results by engine</b>
      ${tbl(['Engine', 'Answers', 'Questions covered', ...brands.map(n => esc(n) + ' named'), 'You recommended', 'Your share of voice', 'Answers citing your site'], s.engines.map(g => `<tr><td><b>${esc(g.platform)}</b><div class="faint" style="font-size:11px">${esc(g.model_version)}</div></td><td>${g.answers}</td><td>${g.query_coverage.observed}/${g.query_coverage.expected}</td>${brands.map(n => `<td>${pct(g.brands[n]?.mention_rate)}</td>`).join('')}<td>${pct(g.brands[cur.brand.name]?.recommended_rate)}</td><td>${pct(g.brands[cur.brand.name]?.share_of_voice)}</td><td>${pct(g.owned_citation_rate)}</td></tr>`), 'Run the benchmark to collect answers.')}
      ${s.trend.length ? `<div style="font-size:12.5px"><b>Trend</b> (share of answers naming you): ${s.trend.map(([d, v]) => `${d}: <b>${v}%</b>`).join(' → ')}</div>` : ''}
      ${s.lost_mentions.length ? `<div style="font-size:12.5px"><b>Lost since the previous run:</b> ${s.lost_mentions.map(l => pill(`${l.engine}: ${l.query}`, 'bad')).join(' ')}</div>` : ''}
      <b>Most-cited sources</b>${tbl(['Engine', 'Domain', 'Whose', 'Answers citing'], s.engines.flatMap(g => g.citation_sources.slice(0, 6).map(c => `<tr><td>${esc(g.platform)}</td><td class="mono">${esc(c.domain)}</td><td>${pill(c.owner, c.owner === 'you' ? 'ok' : '')}</td><td>${c.answers_citing}</td></tr>`)), 'No citations recorded.')}
      <div class="faint" style="font-size:11px">${esc(s.limitations.join(' '))}${s.failed ? ` · ${s.failed} request(s) failed` : ''}</div></div>
    <div class="card col" style="gap:8px"><b>Recorded answers</b>${(G.vis.obs || []).slice(0, 25).map(o => `<details><summary>${pill(o.platform)} ${esc(o.query)} · ${fmtT(o.at)} ${Object.entries(o.brands).filter(([, v]) => v.mentioned).map(([n]) => pill(n + ' named', n === cur.brand.name ? 'ok' : '')).join(' ')}${o.state !== 'succeeded' ? pill(o.state, 'bad') : ''}</summary><div style="white-space:pre-wrap;font-size:12.5px;margin:6px 0">${esc(o.answer || o.error || '')}</div><div style="font-size:11.5px">${o.citations.map(c => `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.domain)}</a> (${esc(c.owner)})`).join(' · ')}</div></details>`).join('') || '<span class="faint">No answers yet.</span>'}
      <b style="margin-top:8px">Add an answer you captured yourself</b><div class="fields"><label class="f">Engine<input id="gq_vo_eng" type="text" placeholder="e.g. Microsoft Copilot"></label><label class="f">Question<select id="gq_vo_q">${cur.queries.map(q => opt(q, q, '')).join('')}</select></label></div>
      <label class="f">Answer text<textarea id="gq_vo_a" rows="3"></textarea></label><label class="f">Cited URLs (one per line)<textarea id="gq_vo_c" rows="2"></textarea></label><div>${btn('gqVisImport', 'Save answer', 'ghost')}</div></div>` : ''}`;
  }

  // ================================================================ CONTENT INTELLIGENCE
  function vIntel(){
    const I = G.intel;
    const kinds = ['Organization', 'LocalBusiness', 'Service', 'Product', 'Article', 'Person', 'Event'];
    const res = (k, html) => I[k] ? `<div style="margin-top:6px">${html(I[k])}</div>` : '';
    return `${pageHead('Content Intelligence', 'Answer readiness, search intent, evidence-based briefs, schema from approved facts, NAP consistency, review replies, internal links and live QA tools: all computed on your backend.')}
    ${noBackend()}
    <div class="card col" style="gap:8px"><b>Answer readiness of a page</b><div class="row" style="gap:6px"><input id="gq_rd_url" type="url" style="flex:1" placeholder="https://example.com/page" value="${esc(I.rdUrl || '')}">${btn('gqReady', 'Check page')}</div>
      ${res('ready', r => tbl(['Question', 'State', 'Evidence found'], Object.values(r.criteria).map(c => `<tr><td>${esc(c.question)}</td><td>${pill(c.state.replace(/_/g, ' '), c.state === 'observed_candidates' ? 'ok' : 'warn')}</td><td style="font-size:11.5px">${c.evidence.slice(0, 3).map(e => esc(String(e.value).slice(0, 140))).join('<br>')}</td></tr>`), '') + `<div class="faint" style="font-size:11px">${esc(r.limitations)}</div>`)}</div>
    <div class="card col" style="gap:8px"><b>Answer readiness of a draft</b><textarea id="gq_rd_draft" rows="5" placeholder="Paste the draft (Markdown headings work) before it is published">${esc(I.rdDraft || '')}</textarea><div>${btn('gqReadyDraft', 'Check draft')}</div>
      ${res('readyDraft', r => tbl(['Question', 'State', 'Evidence found'], Object.values(r.criteria).map(c => `<tr><td>${esc(c.question)}</td><td>${pill(c.state.replace(/_/g, ' '), c.state === 'observed_candidates' ? 'ok' : 'warn')}</td><td style="font-size:11.5px">${c.evidence.slice(0, 3).map(e => esc(String(e.value).slice(0, 140))).join('<br>')}</td></tr>`), '') + `<div class="faint" style="font-size:11px">${esc(r.limitations)}</div>`)}</div>
    <div class="card col" style="gap:8px"><b>Search intent</b><textarea id="gq_int_q" rows="3" placeholder="One query per line">${esc(I.intQ || '')}</textarea><div>${btn('gqIntent', 'Classify')}</div>
      ${res('intent', r => tbl(['Query', 'Intent', 'Confidence', 'Why'], r.rows.map(x => `<tr><td>${esc(x.query)}</td><td>${pill(x.intent)}</td><td>${x.confidence}</td><td style="font-size:11.5px">${esc(x.reason)}</td></tr>`), ''))}</div>
    <div class="card col" style="gap:8px"><b>Content brief</b><div class="fields"><label class="f" style="flex:1">Main question<input id="gq_br_q" type="text"></label><label class="f">Goal<input id="gq_br_goal" type="text" placeholder="Book a consultation"></label></div>
      <div class="fields"><label class="f" style="flex:1">Sub-questions (one per line)<textarea id="gq_br_sub" rows="3"></textarea></label><label class="f" style="flex:1">Facts to use (key = value, one per line)<textarea id="gq_br_facts" rows="3" placeholder="price = Implants from $2,000"></textarea></label></div>
      <div>${btn('gqBrief', 'Build brief')}</div>${res('brief', b => `<div><b>Intent:</b> ${esc(b.intent)} · <b>Facts available:</b> ${b.facts_available}</div><ol>${b.outline.map(o => `<li>${esc(o)}</li>`).join('')}</ol><div class="faint" style="font-size:12px">${esc(b.format_guidance)}</div><div style="font-size:12px"><b>Editorial gates:</b> ${b.editorial_gates.map(x => pill(x)).join(' ')}</div>`)}</div>
    <div class="card col" style="gap:8px"><b>Schema suggestions per page</b><div class="faint" style="font-size:12px">Reads each page, picks the schema.org types it should carry, and drafts ready-to-paste JSON-LD from what the page already shows. Up to 15 URLs.</div>
      <textarea id="gq_sg_urls" rows="3" placeholder="One page URL per line: homepage, a blog post, a product, contact…">${esc(I.sgUrls ?? (projDomain() ? 'https://' + projDomain() + '/' : ''))}</textarea><div>${btn('gqSchemaSuggest', 'Suggest schema')}</div>
      ${res('sug', r => r.pages.map((p, i) => p.error ? `<div class="card"><span class="mono" style="font-size:12px">${esc(p.url)}</span> ${pill('Could not read', 'bad')} <span class="faint">${esc(p.error)}</span></div>` :
        `<details class="card" ${i === 0 ? 'open' : ''}><summary><span class="mono" style="font-size:12px">${esc(p.url)}</span> ${pill(p.page_type)} ${p.suggested.filter(s => !s.present).length ? pill(p.suggested.filter(s => !s.present).length + ' missing', 'warn') : pill('All present', 'ok')}</summary>
        <div class="faint" style="font-size:12px;margin:6px 0">${esc(p.why)}${p.faq_count ? ` · ${p.faq_count} question headings found` : ''} · On the page now: ${esc(p.existing_types.join(', ') || 'no schema')}</div>
        <div>${p.suggested.map(s => pill(s.type + (s.present ? ' ✓' : ''), s.present ? 'ok' : 'warn')).join(' ')}</div>
        ${p.fill_in.length ? `<div style="font-size:12px;margin-top:6px"><b>Add by hand:</b><ul style="margin:4px 0">${p.fill_in.map(f => `<li>${esc(f)}</li>`).join('')}</ul></div>` : ''}
        ${p.errors.length ? `<div>${pill('Check failed', 'bad')} ${p.errors.map(e => `<div class="faint" style="font-size:12px">${esc(e)}</div>`).join('')}</div>` : ''}
        <textarea readonly rows="10" class="mono" style="font-size:12px;width:100%;margin-top:6px">${esc(p.html)}</textarea>
        <div class="row" style="gap:6px">${btn('gqSchemaCopy', 'Copy HTML', 'ghost', `data-x="${i}"`)}${btn('gqSchemaWp', 'Publish to WordPress', 'ghost', `data-x="${i}"`)}</div></details>`).join('') +
        `<div style="margin-top:8px"><b>Tools to test and publish it</b></div>` + tbl(['Tool', 'What it is for'], r.tools.map(t => `<tr><td>${t.url ? `<a href="${esc(t.url)}" target="_blank" rel="noopener noreferrer">${esc(t.tool)}</a>` : esc(t.tool)}</td><td style="font-size:12px">${esc(t.use)}</td></tr>`), ''))}</div>
    <div class="card col" style="gap:8px"><b>Schema from approved facts</b><div class="fields"><label class="f">Type<select id="gq_sc_kind">${kinds.map(k => opt(k, k, I.scKind || 'Organization')).join('')}</select></label><label class="f" style="flex:1">Entity @id<input id="gq_sc_id" type="text" value="${esc(projDomain() ? 'https://' + projDomain() + '/#org' : '')}"></label><label class="f" style="flex:1">Page URL (for the visible-text check)<input id="gq_sc_url" type="url"></label></div>
      <div class="fields"><label class="f" style="flex:1">Property = fact key (one per line)<textarea id="gq_sc_map" rows="3" placeholder="name = brand&#10;telephone = phone"></textarea></label><label class="f" style="flex:1">Facts (key = value, one per line)<textarea id="gq_sc_facts" rows="3" placeholder="brand = Smile Co&#10;phone = +61 2 9000 0000"></textarea></label></div>
      <div class="row" style="gap:6px">${btn('gqSchema', 'Generate')}${btn('gqSchemaValidate', 'Validate JSON-LD below', 'ghost')}</div>
      <textarea id="gq_sc_out" rows="6" class="mono" style="font-size:12px">${esc(I.schema ? JSON.stringify(I.schema.jsonld, null, 2) : I.scText || '')}</textarea>
      ${I.schema ? `<div>${I.schema.passed ? pill('Passes checks', 'ok') : pill('Needs fixes', 'bad')} ${I.schema.errors.map(e => `<div class="faint" style="font-size:12px">${esc(e)}</div>`).join('')}</div>` : ''}
      ${I.scValid ? `<div>${I.scValid.valid ? pill('Valid: ' + I.scValid.types.join(', '), 'ok') : pill('Invalid', 'bad')} ${I.scValid.errors.map(e => `<div class="faint" style="font-size:12px">${esc(e)}</div>`).join('')}</div>` : ''}</div>
    <div class="card col" style="gap:8px"><b>Name, address and phone consistency</b><div class="fields"><label class="f">Name<input id="gq_en_name" type="text" value="${esc(S?.project?.name || '')}"></label><label class="f" style="flex:1">Address<input id="gq_en_addr" type="text"></label><label class="f">Phone<input id="gq_en_tel" type="text"></label></div>
      <label class="f">Listings you checked (one per line: URL | name | address | phone)<textarea id="gq_en_obs" rows="3" placeholder="https://www.yelp.com.au/biz/x | Smile Co | 1 George St, Sydney | 02 9000 0000"></textarea></label><div>${btn('gqEntity', 'Compare')}</div>
      ${res('entity', r => tbl(['Field', 'Yours', 'Listing', 'Source'], r.conflicts.map(c => `<tr><td>${esc(c.field)}</td><td>${esc(JSON.stringify(c.canonical))}</td><td>${esc(JSON.stringify(c.observed))}</td><td class="mono" style="font-size:11px">${esc(c.source.url)}</td></tr>`), 'No conflicts in the listings you supplied.') + `<div class="faint" style="font-size:11px">${esc(r.limitation)}</div>`)}</div>
    <div class="card col" style="gap:8px"><b>Review reply draft</b><textarea id="gq_rv_text" rows="2" placeholder="Paste the customer review"></textarea><div>${btn('gqReview', 'Draft reply')}</div>
      ${res('review', r => `<div style="white-space:pre-wrap">${esc(r.draft)}</div>${r.privacy_flags.map(f => pill(f, 'warn')).join(' ')}<div class="faint" style="font-size:11px">${esc(r.limitations)}</div>`)}</div>
    <div class="card col" style="gap:8px"><b>Internal link opportunities</b><div class="faint" style="font-size:12px">Uses the latest Site Audit of this website.</div><div class="row" style="gap:6px"><input id="gq_il_dom" type="text" value="${esc(I.ilDom || projDomain())}">${btn('gqLinks', 'Find opportunities')}</div>
      ${res('links', r => tbl(['Page needing links', 'Internal links now', 'Link to it from', 'Anchor idea'], r.opportunities.map(o => `<tr><td class="mono" style="font-size:11.5px">${esc(o.target)}</td><td>${o.inlinks}</td><td style="font-size:11.5px">${o.suggested_sources.map(s => esc(s.from)).join('<br>') || '—'}</td><td>${esc(o.anchor_hint || '')}</td></tr>`), 'Every crawled page already has 3+ internal links.'))}</div>
    <div class="card col" style="gap:8px"><b>Live QA tools</b><div class="fields"><label class="f">Tool<select id="gq_qc_tool">${[['languagetool', 'LanguageTool (grammar)'], ['copyscape', 'Copyscape (plagiarism)'], ['originalityai', 'Originality.ai (AI + plagiarism)'], ['googlenaturallanguage', 'Google Natural Language (entities)']].map(([v, l]) => opt(v, l, I.qcTool || 'languagetool')).join('')}</select></label></div>
      <textarea id="gq_qc_text" rows="4" placeholder="Paste the draft"></textarea><div>${btn('gqQc', 'Run check')}</div>
      ${res('qc', r => `<div><b>${esc(r.tool)}</b> · ${esc(r.check)}${r.count !== undefined ? ' · ' + r.count + ' result(s)' : ''}${r.ai_probability_pct !== undefined ? ` · AI ${r.ai_probability_pct}% · plagiarism ${r.plagiarism_pct ?? '—'}%` : ''}${r.max_overlap_pct !== undefined ? ` · max overlap ${r.max_overlap_pct}%` : ''}</div>` +
        (r.issues ? tbl(['Issue', 'Context', 'Suggestions'], r.issues.slice(0, 40).map(i => `<tr><td>${esc(i.message)}</td><td style="font-size:11.5px">${esc(i.context || '')}</td><td>${esc(i.replacements.join(', '))}</td></tr>`), 'No issues.') : '') +
        (r.matches ? tbl(['URL', 'Words matched'], r.matches.map(m => `<tr><td><a href="${esc(m.url)}" target="_blank" rel="noopener noreferrer">${esc(m.url)}</a></td><td>${m.words_matched}</td></tr>`), 'No copies found.') : '') +
        (r.entities ? tbl(['Entity', 'Type', 'Salience'], r.entities.slice(0, 25).map(e => `<tr><td>${esc(e.name)}</td><td>${esc(e.type)}</td><td>${e.salience}</td></tr>`), '') : ''))}</div>`;
  }
  const kv = id => Object.fromEntries(lines(id).map(l => l.split('=').map(x => x.trim())).filter(p => p.length >= 2 && p[0]).map(([k, ...v]) => [k, v.join('=')]));

  // ================================================================ AUTOMATION, ALERTS, REPORTS, BACKUP, BILLING
  async function autoLoad(force){
    if(!base() || (G.auto.loaded && !force) || G.auto.loading) return;
    G.auto.loading = true;
    try{
      const [s, a, r, ap, b, p] = await Promise.all([api('/api/schedules'), api('/api/alerts'), api('/api/reports'), api('/api/approvals'), api('/api/billing'), api('/api/push/key')]);
      Object.assign(G.auto, {sched: s.schedules, alerts: a, reports: r.reports, approvals: ap.approvals, billing: b, push: p, err: ''});
      try{ G.auto.snap = await api('/api/workspace/snapshot?meta=true'); }catch(_){ G.auto.snap = null; }
      try{ G.auto.llm = await api('/api/llm/usage?days=30'); }catch(_){ G.auto.llm = null; }
    }catch(e){ G.auto.err = e.message; }
    G.auto.loaded = true; G.auto.loading = false; render();
  }
  function llmCard(u){
    if(!u) return '';
    const t = u.totals, usd = v => '$' + (v < 1 ? v.toFixed(4) : v.toFixed(2)), n = v => Number(v || 0).toLocaleString();
    const rows = o => Object.entries(o).sort((a, b) => b[1].usd - a[1].usd || b[1].calls - a[1].calls)
      .map(([k, v]) => `<tr><td>${esc(k)}</td><td>${n(v.calls)}</td><td>${n(v.cache_hits)}</td><td>${n(v.tokens)}</td><td>${usd(v.usd)}</td></tr>`);
    const head = ['', 'Calls', 'From cache', 'Tokens', 'Cost'];
    const flagNames = {injection: 'possible prompt injection', secret: 'credential removed from prompt', card: 'card number removed',
      output_secret: 'credential removed from answer', hidden_unicode: 'hidden characters removed', truncated: 'answer cut off',
      refused: 'answer refused', empty: 'empty answer', estimated: 'tokens estimated', no_usage: 'no token count from engine'};
    return `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between"><b>AI spend · last ${u.days} days</b>${pill('Estimated from provider list prices', 'warn')}</div>
      <div class="row" style="gap:18px;flex-wrap:wrap;font-size:12.5px"><span><b>${usd(t.usd)}</b> spent</span><span><b>${usd(t.saved_usd)}</b> saved by cache</span>
        <span><b>${n(t.calls)}</b> calls · ${Math.round(t.cache_hit_rate * 100)}% from cache</span><span><b>${n(t.tokens)}</b> tokens</span>
        ${t.errors ? `<span>${pill(n(t.errors) + ' failed', 'bad')}</span>` : ''}${t.unpriced_calls ? `<span class="faint">${n(t.unpriced_calls)} calls on models with no price set</span>` : ''}</div>
      ${Object.keys(u.flags || {}).length ? `<div class="row" style="gap:6px;flex-wrap:wrap">${Object.entries(u.flags).map(([f, c]) => pill(`${flagNames[f] || f}: ${c}`, ['injection', 'output_secret', 'refused'].includes(f) ? 'bad' : 'warn')).join('')}</div>` : ''}
      <details open><summary style="font-size:12.5px">By task</summary>${tbl(head, rows(u.by_task), 'No AI calls yet.')}</details>
      <details><summary style="font-size:12.5px">By model</summary>${tbl(head, rows(u.by_model), 'No AI calls yet.')}</details>
      <details><summary style="font-size:12.5px">By day</summary>${tbl(head, Object.entries(u.by_day).reverse().map(([k, v]) => `<tr><td>${esc(k)}</td><td>${n(v.calls)}</td><td>${n(v.cache_hits)}</td><td>${n(v.tokens)}</td><td>${usd(v.usd)}</td></tr>`), 'No AI calls yet.')}</details>
      <div class="faint" style="font-size:11.5px">Limits are set in API keys: LLM_DAILY_TOKENS, LLM_MONTHLY_USD, LLM_RPM, LLM_DISABLED (kill switch). Prices can be corrected with LLM_PRICES.</div></div>`;
  }
  function vAuto(){
    autoLoad();
    const A = G.auto, b = A.billing;
    const metrics = A.alerts?.metrics || {};
    return `${pageHead('Automation & Alerts', 'Recurring audits, AI answer collection and reports run on the server, alerts go to your channels and this browser, and the workspace is backed up to the backend.', base() ? btn('gqAutoReload', '↻ Refresh', 'ghost') : '')}
    ${noBackend()}${A.err ? `<div class="card faint">${esc(A.err)}</div>` : ''}
    <div class="card col" style="gap:8px"><b>Schedules</b><div class="fields"><label class="f">What<select id="gq_sc_k">${[['audit', 'Site audit'], ['visibility', 'AI answer benchmark'], ['report', 'PDF report'], ['alerts', 'Alert check']].map(([v, l]) => opt(v, l, 'audit')).join('')}</select></label>
      <label class="f" style="flex:1">Target (website URL/domain, or benchmark ID)<input id="gq_sc_t" type="text" value="${esc(projDomain() ? 'https://' + projDomain() + '/' : '')}"></label><label class="f">Every<select id="gq_sc_e">${[[24, 'day'], [168, 'week'], [336, '2 weeks'], [720, '30 days']].map(([v, l]) => opt(v, l, 168)).join('')}</select></label></div>
      <div>${btn('gqSchedAdd', 'Add schedule')}</div>
      ${tbl(['What', 'Target', 'Every', 'Next run', 'Last run', ''], (A.sched || []).map(s => `<tr><td>${esc(s.kind)}</td><td class="mono" style="font-size:11.5px">${esc(s.target)}</td><td>${s.every_hours}h</td><td>${s.enabled ? fmtT(s.next_at) : pill('paused')}</td><td>${s.last_at ? `${fmtT(s.last_at)} ${pill(s.last_state, s.last_state === 'ok' ? 'ok' : 'bad')}<div class="faint" style="font-size:11px">${esc(s.last_detail || '')}</div>` : '—'}</td><td class="row" style="gap:4px">${btn('gqSchedRun', 'Run now', 'ghost', `data-x="${s.id}"`)}<button class="btn sm ghost" data-a="gqSchedToggle" data-x="${s.id}">${s.enabled ? 'Pause' : 'Resume'}</button><button class="btn sm ghost" data-a="gqSchedDel" data-x="${s.id}">✕</button></td></tr>`), 'No schedules. The server checks every minute while it is running.')}</div>
    <div class="card col" style="gap:8px"><b>Alert rules</b><div class="fields"><label class="f" style="flex:1">When<select id="gq_al_m">${Object.entries(metrics).map(([k, l]) => opt(k, l, 'health_below')).join('')}</select></label><label class="f">Threshold<input id="gq_al_t" type="number" value="80" style="width:90px"></label><label class="f">Website (optional)<input id="gq_al_d" type="text" placeholder="all websites"></label></div>
      <div class="row" style="gap:6px">${btn('gqAlertAdd', 'Add rule')}${btn('gqAlertCheck', 'Check now', 'ghost')}</div>
      ${tbl(['Rule', 'Threshold', 'Website', ''], (A.alerts?.rules || []).map(r => `<tr><td>${esc(metrics[r.metric] || r.metric)}</td><td>${r.threshold}</td><td>${esc(r.domain || 'all')}</td><td><button class="btn sm ghost" data-a="gqAlertDel" data-x="${r.id}">✕</button></td></tr>`), 'No rules yet.')}
      <b>Recent alerts</b>${tbl(['When', 'Alert', 'Delivered to'], (A.alerts?.alerts || []).slice(0, 20).map(a => `<tr><td>${fmtT(a.at)}</td><td>${esc(a.message)}</td><td style="font-size:11.5px">${a.deliveries.map(d => pill(`${d.kind}: ${d.state}`, d.state === 'delivered' || d.state === 'accepted' ? 'ok' : d.state === 'failed' ? 'bad' : '')).join(' ') || '<span class="faint">no channel connected</span>'}</td></tr>`), 'No alerts fired.')}
      <div class="faint" style="font-size:11.5px">Channels (Slack, Teams, email, webhook…) are managed in Alert Channels.</div></div>
    <div class="card col" style="gap:8px"><b>Alerts in this browser</b><div class="row" style="gap:6px">${btn('gqPushOn', 'Enable browser alerts')}${btn('gqPushTest', 'Send a test', 'ghost')}${btn('gqPushOff', 'Turn off in this browser', 'ghost')}<span class="faint" style="font-size:12px">${A.push ? A.push.subscriptions + ' browser(s) subscribed' : ''}</span></div></div>
    <div class="card col" style="gap:8px"><b>Reports</b><div class="row" style="gap:6px"><input id="gq_rp_dom" type="text" value="${esc(projDomain())}">${btn('gqReport', 'Create PDF report')}</div>
      ${tbl(['Created', 'Website', 'Period', 'Health', ''], (A.reports || []).slice(0, 15).map(r => `<tr><td>${fmtT(r.at)}</td><td>${esc(r.domain)}</td><td>${esc(r.period.start)} → ${esc(r.period.end)}</td><td>${r.health ?? '—'}</td><td><button class="btn sm" data-a="gqReportGet" data-x="${r.id}" data-k="${esc(r.domain)}">Download</button></td></tr>`), 'No reports yet.')}</div>
    <div class="card col" style="gap:8px"><b>Workspace backup</b><div style="font-size:12.5px">Tasks, approvals, settings and history for <b>${esc(S?.project?.name || 'this project')}</b> are kept in this browser. Back them up to the server to restore on another device.</div>
      <div class="row" style="gap:6px">${btn('gqSnapSave', 'Back up now')}${btn('gqSnapLoad', 'Restore from server', 'ghost')}<label style="font-size:12.5px"><input type="checkbox" id="gq_snap_auto" ${localStorage.getItem('gq_auto_backup') === '1' ? 'checked' : ''} onchange="ACT.gqSnapAuto()"> Back up automatically</label></div>
      <div class="faint" style="font-size:12px">${A.snap ? `Server copy v${A.snap.version} · ${fmtT(A.snap.updated_at)} · ${Math.round(A.snap.bytes / 1024)} KB` : 'No server copy yet.'}</div></div>
    <div class="card col" style="gap:8px"><b>Approval log</b>${tbl(['When', 'Item', 'Decision', 'By', 'Reason'], (A.approvals || []).slice(0, 20).map(a => `<tr><td>${fmtT(a.at)}</td><td>${esc(a.item_id)} ${esc(a.title)}</td><td>${pill(a.decision.replace('_', ' '), a.decision === 'approved' ? 'ok' : 'bad')}</td><td>${esc(a.actor)}</td><td style="font-size:11.5px">${esc(a.reason)}</td></tr>`), 'Approvals made in Tasks & Approvals are recorded here and in the audit chain.')}</div>
    ${llmCard(A.llm)}
    ${b ? `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between"><b>Plan & usage</b>${pill('Records only · nothing is charged', 'warn')}</div>
      <div class="fields"><label class="f">Plan<select id="gq_bl_plan">${Object.entries(b.plans).map(([k, p]) => opt(k, `${k} · $${p.price_usd}/mo`, b.plan)).join('')}</select></label><div style="align-self:end">${btn('gqPlan', 'Save plan', 'ghost')}</div></div>
      ${tbl(['This month', 'Used', 'Plan limit'], ['audits', 'audit_pages', 'ai_answers', 'ai_calls', 'images', 'reports'].map(m => `<tr><td>${m.replace('_', ' ')}</td><td>${b.usage[m] || 0}</td><td>${b.plans[b.plan][m] ?? '—'}${b.over_limit.includes(m) ? ' ' + pill('over', 'bad') : ''}</td></tr>`), '')}
      <div class="row" style="gap:6px">${btn('gqInvoice', 'Create invoice record', 'ghost')}<input id="gq_pc" type="text" placeholder="Partner code" style="width:140px">${btn('gqRedeem', 'Apply code', 'ghost')}${b.discount_pct ? pill(b.discount_pct + '% partner discount', 'ok') : ''}</div>
      ${tbl(['Invoice', 'Month', 'Plan', 'Amount', 'State', ''], b.invoices.map(i => `<tr><td class="mono">${i.id}</td><td>${i.month}</td><td>${i.plan}</td><td>$${i.amount_usd}</td><td>${pill(i.state)}${b.refunds.some(r => r.invoice_id === i.id) ? ' ' + pill('refund requested', 'warn') : ''}</td><td><button class="btn sm ghost" data-a="gqRefund" data-x="${i.id}">Request refund</button></td></tr>`), 'No invoices.')}
      <details><summary style="font-size:12.5px">Partner codes (${b.partner_codes.length})</summary><div class="row" style="gap:6px;margin-top:6px"><input id="gq_pc_new" type="text" placeholder="CODE"><input id="gq_pc_pct" type="number" value="10" style="width:70px"><input id="gq_pc_partner" type="text" placeholder="Partner name">${btn('gqPartner', 'Create code', 'ghost')}</div>
      ${b.partner_codes.map(p => `<div style="font-size:12px">${esc(p.code)} · ${p.discount_pct}% · ${esc(p.partner)} · used ${p.redemptions}×</div>`).join('')}</details></div>` : ''}`;
  }

  // ================================================================ actions
  const reAud = async () => { G.aud.loaded = false; await audLoad(true); };
  function focusAudit(id){
    const section = document.getElementById(id);
    if(!section) return;
    section.focus({preventScroll:true});
    section.scrollIntoView({block:'start'});
  }
  function auditSearch(query){
    return busy('gqAudSearch', async () => {
      G.aud.query = query.trim();
      G.aud.sel = null;
      await audOpen(G.aud.domain);
      requestAnimationFrame(()=>document.getElementById('gq_aud_search')?.focus({preventScroll:true}));
    });
  }
  document.addEventListener('submit', e => {
    if(e.target.matches('[data-audit-run]')){ e.preventDefault(); ACT.gqAudRun(); }
    if(e.target.matches('[data-audit-search]')){ e.preventDefault(); auditSearch(val('gq_aud_search')); }
  });
  document.addEventListener('input', e => {
    const field = {gq_aud_url:'url', gq_aud_pages:'pages', gq_aud_depth:'depth'}[e.target.id];
    if(field) G.aud[field] = field === 'url' ? e.target.value : +e.target.value;
  });
  CH.gqAudSev = e => {
    const severity = e.target.value;
    busy('gqAudSev', async () => { G.aud.sev = severity; G.aud.sel = null; await audOpen(G.aud.domain); });
  };
  Object.assign(ACT, {
    gqAudReload: () => busy('gqAudReload', reAud),
    gqAudRun: () => busy('gqAudRun', async () => {
      const aud = G.aud;
      aud.url = val('gq_aud_url'); aud.pages = +val('gq_aud_pages'); aud.depth = +val('gq_aud_depth');
      const r = await api('/api/audit/run', {body: {url: aud.url, max_pages: aud.pages, max_depth: aud.depth}});
      if(aud.context !== audContext()) return;
      aud.live = r; toast('Audit started for ' + r.domain); audPoll(r.id);
    }),
    gqAudOpen: d => busy('gqAudOpen', async () => { G.aud.sel = null; G.aud.query = ''; await audOpen(d.x); requestAnimationFrame(()=>focusAudit('audit-overview')); }),
    gqAudDel: d => { if(!confirm(`Delete all audit history for ${d.x}?`)) return 'norender'; return busy('gqAudDel', async () => { const aud = G.aud; await api('/api/audit/sites/' + encodeURIComponent(d.x), {method: 'DELETE'}); if(aud.context !== audContext()) return; Object.assign(aud, {domain:null, findings:null, run:null, runs:[], sel:null}); await reAud(); }); },
    gqAudStatus: d => busy('gqAudStatus', async () => { G.aud.status = d.x; G.aud.sel = null; await audOpen(G.aud.domain); }),
    gqAudClearSearch: () => auditSearch(''),
    gqAudRules: () => busy('gqAudRules', async () => { G.aud.rules = await api('/api/audit/rules'); }),
    gqAudJump: d => { G.aud.section = d.x; requestAnimationFrame(()=>focusAudit(d.x)); },
    gqAudSel: d => { G.aud.sel = d.x; requestAnimationFrame(()=>focusAudit('audit-evidence')); },
    gqAudTriage: d => busy('gqAudTriage', async () => {
      const aud = G.aud;
      await api(`/api/audit/findings/${d.x}/triage`, {body: {domain: aud.domain, status: val('gq_tri_status'), reason: val('gq_tri_reason')}});
      if(aud.context === audContext()){ toast('Triage saved'); await audLoad(true); }
    }),
    gqAudVerify: d => busy('gqAudVerify', async () => {
      const aud = G.aud;
      const r = await api(`/api/audit/findings/${d.x}/verify`, {body: {domain: aud.domain}});
      if(aud.context !== audContext()) return;
      aud.live = r.run; toast('Re-audit started; the finding resolves only if every affected URL passes');
      audPoll(r.run.id); await audLoad(true);
    }),
    gqAudCsv: () => download(`/api/audit/export.csv?domain=${encodeURIComponent(G.aud.domain)}`, G.aud.domain + '-findings.csv'),
    gqAudPagesCsv: () => download(`/api/audit/export.csv?domain=${encodeURIComponent(G.aud.domain)}&kind=pages`, G.aud.domain + '-pages.csv'),
    gqAudPdf: () => busy('gqAudPdf', async () => { const r = await api('/api/reports/generate', {body: {domain: G.aud.domain, branding: {brand: S?.project?.name}}}); await download(`/api/reports/${r.id}/file`, `${G.aud.domain}-report.pdf`); G.auto.loaded = false; }),
    gqAudSched: () => busy('gqAudSched', async () => { await api('/api/schedules', {body: {kind: 'audit', target: G.aud.run?.start_url || 'https://' + G.aud.domain + '/', every_hours: 168, max_pages: G.aud.run?.config?.max_pages || 50}}); toast('Weekly re-audit scheduled'); G.auto.loaded = false; }),

    gqVisReload: () => busy('gqVisReload', () => { G.vis.loaded = false; return visLoad(true); }),
    gqVisCreate: () => busy('gqVisCreate', async () => {
      const comps = lines('gq_vb_comp').map(l => { const [name, al, dom] = l.split('|').map(x => (x || '').trim()); return {name, aliases: csvList(al), domains: csvList(dom)}; }).filter(c => c.name);
      const engines = [...document.querySelectorAll('.gq_vb_eng:checked')].map(x => x.value);
      const bm = await api('/api/visibility/benchmarks', {body: {brand: {name: val('gq_vb_brand'), aliases: csvList(val('gq_vb_alias')), domains: csvList(val('gq_vb_dom'))}, competitors: comps, queries: lines('gq_vb_q'), engines, country: val('gq_vb_cc')}});
      G.vis.sel = bm.id; G.vis.loaded = false; await visLoad(true); toast('Benchmark created. Run it to collect answers.');
    }),
    gqVisRun: d => busy('gqVisRun', async () => { const r = await api(`/api/visibility/benchmarks/${d.x}/run`, {body: {}}); toast(`${r.succeeded}/${r.answers} answers recorded${Object.keys(r.skipped || {}).length ? ' · skipped ' + Object.keys(r.skipped).join(', ') + ' (no key)' : ''}`); G.vis.sel = d.x; G.vis.loaded = false; await visLoad(true); }),
    gqVisOpen: d => busy('gqVisOpen', () => visOpen(d.x)),
    gqVisDel: d => { if(!confirm('Delete this benchmark and its recorded answers?')) return 'norender'; return busy('gqVisDel', async () => { await api('/api/visibility/benchmarks/' + d.x, {method: 'DELETE'}); G.vis.sel = null; G.vis.summary = null; G.vis.loaded = false; await visLoad(true); }); },
    gqVisSched: d => busy('gqVisSched', async () => { await api('/api/schedules', {body: {kind: 'visibility', target: d.x, every_hours: 168}}); toast('Weekly collection scheduled'); G.auto.loaded = false; }),
    gqVisResearch: () => busy('gqVisResearch', async () => {
      const f = document.getElementById('gq_vr_file')?.files?.[0]; if(!f) throw new Error('Choose research_data.json first');
      let data; try{ data = JSON.parse(await f.text()); }catch(_){ throw new Error('That file is not valid JSON'); }
      const r = await api('/api/visibility/import-research', {body: data});
      toast(`${r.imported} answers imported · ${r.already_imported} already there · ${r.not_tested} not tested · ${r.questions} questions`);
      G.vis.sel = r.benchmark; G.vis.loaded = false; await visLoad(true); }),
    gqVisImport: () => busy('gqVisImport', async () => { await api(`/api/visibility/benchmarks/${G.vis.sel}/observations`, {body: {engine: val('gq_vo_eng') || 'manual', query: val('gq_vo_q'), answer: val('gq_vo_a'), citations: lines('gq_vo_c')}}); toast('Answer saved'); await visOpen(G.vis.sel); }),

    gqReadyDraft: () => busy('gqReadyDraft', async () => { G.intel.rdDraft = val('gq_rd_draft'); if(!G.intel.rdDraft.trim()) throw new Error('Paste a draft first'); G.intel.readyDraft = await api('/api/aeo/readiness/draft', {body: {body: G.intel.rdDraft, claims: []}}); }),
    gqReady: () => busy('gqReady', async () => { G.intel.rdUrl = val('gq_rd_url'); G.intel.ready = await api('/api/aeo/readiness', {body: {url: G.intel.rdUrl}}); }),
    gqIntent: () => busy('gqIntent', async () => { G.intel.intQ = val('gq_int_q'); G.intel.intent = await api('/api/intel/intent', {body: {queries: lines('gq_int_q')}}); }),
    gqBrief: () => busy('gqBrief', async () => { G.intel.brief = await api('/api/intel/brief', {body: {primary_question: val('gq_br_q'), subquestions: lines('gq_br_sub'), conversion_goal: val('gq_br_goal'), facts: Object.entries(kv('gq_br_facts')).map(([key, value]) => ({key, value}))}}); }),
    gqSchema: () => busy('gqSchema', async () => { G.intel.scKind = val('gq_sc_kind'); G.intel.scValid = null; G.intel.schema = await api('/api/intel/schema/generate', {body: {kind: G.intel.scKind, entity_id: val('gq_sc_id'), url: val('gq_sc_url'), mappings: kv('gq_sc_map'), facts: Object.entries(kv('gq_sc_facts')).map(([key, value]) => ({key, value}))}}); }),
    gqSchemaSuggest: () => busy('gqSchemaSuggest', async () => { G.intel.sgUrls = val('gq_sg_urls'); G.intel.sug = await api('/api/intel/schema/suggest', {body: {urls: lines('gq_sg_urls')}}); }),
    gqSchemaCopy: d => { navigator.clipboard?.writeText(G.intel.sug.pages[+d.x].html).then(() => toast('Copied')).catch(() => toast('Select the HTML and copy it manually')); return 'norender'; },
    gqSchemaWp: d => busy('gqSchemaWp', async () => { const p = G.intel.sug.pages[+d.x]; const j = await api('/api/wp/schema', {body: {url: p.url, jsonld: p.jsonld}}); toast(`Published ${j.types.join(', ')} to ${j.link || p.url} (snapshot ${j.snapshot})`); }),
    gqSchemaValidate: () => busy('gqSchemaValidate', async () => { G.intel.scText = val('gq_sc_out'); G.intel.schema = null; G.intel.scValid = await api('/api/intel/schema/validate', {body: {jsonld: G.intel.scText}}); }),
    gqEntity: () => busy('gqEntity', async () => {
      const now = new Date().toISOString();
      const observations = lines('gq_en_obs').map(l => { const [url, name, address, telephone] = l.split('|').map(x => (x || '').trim()); return {source: {url, observed_at: now, method: 'manual check by operator'}, authorized: true, fields: Object.fromEntries(Object.entries({name, address, telephone}).filter(([, v]) => v))}; });
      G.intel.entity = await api('/api/intel/entity/compare', {body: {canonical: {name: val('gq_en_name'), address: val('gq_en_addr'), telephone: val('gq_en_tel')}, observations}});
    }),
    gqReview: () => busy('gqReview', async () => { G.intel.review = await api('/api/intel/review-response', {body: {text: val('gq_rv_text')}}); }),
    gqLinks: () => busy('gqLinks', async () => { G.intel.ilDom = val('gq_il_dom'); G.intel.links = await api('/api/intel/internal-links?domain=' + encodeURIComponent(G.intel.ilDom)); }),
    gqQc: () => busy('gqQc', async () => { G.intel.qcTool = val('gq_qc_tool'); G.intel.qc = await api('/api/qc/' + G.intel.qcTool, {body: {text: val('gq_qc_text')}}); }),

    gqAutoReload: () => busy('gqAutoReload', () => { G.auto.loaded = false; return autoLoad(true); }),
    gqSchedAdd: () => busy('gqSchedAdd', async () => { await api('/api/schedules', {body: {kind: val('gq_sc_k'), target: val('gq_sc_t'), every_hours: +val('gq_sc_e')}}); G.auto.loaded = false; await autoLoad(true); }),
    gqSchedRun: d => busy('gqSchedRun', async () => { const r = await api(`/api/schedules/${d.x}/run`, {body: {}}); toast(r.results.map(x => `${x.kind}: ${x.state} · ${x.detail}`).join(' | ')); G.auto.loaded = false; G.aud.loaded = false; await autoLoad(true); }),
    gqSchedToggle: d => busy('gqSchedToggle', async () => { await api(`/api/schedules/${d.x}/toggle`, {body: {}}); G.auto.loaded = false; await autoLoad(true); }),
    gqSchedDel: d => busy('gqSchedDel', async () => { await api('/api/schedules/' + d.x, {method: 'DELETE'}); G.auto.loaded = false; await autoLoad(true); }),
    gqAlertAdd: () => busy('gqAlertAdd', async () => { await api('/api/alerts/rules', {body: {metric: val('gq_al_m'), threshold: +val('gq_al_t'), domain: val('gq_al_d')}}); G.auto.loaded = false; await autoLoad(true); }),
    gqAlertDel: d => busy('gqAlertDel', async () => { await api('/api/alerts/rules/' + d.x, {method: 'DELETE'}); G.auto.loaded = false; await autoLoad(true); }),
    gqAlertCheck: () => busy('gqAlertCheck', async () => { const r = await api('/api/alerts/check', {body: {}}); toast(r.fired.length ? r.fired.length + ' alert(s) fired' : 'All rules are within their thresholds'); G.auto.loaded = false; await autoLoad(true); }),
    gqPushOn: () => busy('gqPushOn', async () => {
      if(!('serviceWorker' in navigator) || !('PushManager' in window)) throw new Error('This browser does not support push notifications');
      if(await Notification.requestPermission() !== 'granted') throw new Error('Notifications were not allowed');
      const reg = await navigator.serviceWorker.register('/sw.js');
      const key = (await api('/api/push/key')).public_key;
      const raw = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - key.length % 4) % 4)), c => c.charCodeAt(0));
      const sub = (await reg.pushManager.getSubscription()) || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: raw});
      await api('/api/push/subscribe', {body: sub.toJSON()}); toast('Browser alerts enabled'); G.auto.loaded = false; await autoLoad(true);
    }),
    gqPushOff: () => busy('gqPushOff', async () => {
      const reg = 'serviceWorker' in navigator ? await navigator.serviceWorker.getRegistration('/sw.js') : null;
      const sub = reg && await reg.pushManager.getSubscription();
      if(!sub){ toast('This browser is not subscribed'); return; }
      await api('/api/push/unsubscribe', {body: {endpoint: sub.endpoint}}); await sub.unsubscribe(); toast('Browser alerts turned off'); G.auto.loaded = false; await autoLoad(true);
    }),
    gqPushTest: () => busy('gqPushTest', async () => { const r = await api('/api/push/test', {body: {}}); toast(r.results.map(x => x.state).join(', ')); }),
    gqReport: () => busy('gqReport', async () => { const d = val('gq_rp_dom'); const r = await api('/api/reports/generate', {body: {domain: d, branding: {brand: S?.project?.name}}}); await download(`/api/reports/${r.id}/file`, `${d}-report.pdf`); G.auto.loaded = false; await autoLoad(true); }),
    gqReportGet: d => download(`/api/reports/${d.x}/file`, `${d.k}-${d.x}.pdf`),
    gqSnapSave: () => busy('gqSnapSave', () => snapSave(true)),
    gqSnapLoad: () => busy('gqSnapLoad', async () => {
      const s = await api('/api/workspace/snapshot');
      if(!confirm(`Replace this project's local data with the server copy v${s.version} from ${fmtT(s.updated_at)}?`)) return;
      Object.keys(S).forEach(k => delete S[k]); Object.assign(S, s.data); S.ui = S.ui || {}; G.snapVer = s.version; save(); toast('Restored from the server copy');
    }),
    gqSnapAuto: () => { localStorage.setItem('gq_auto_backup', document.getElementById('gq_snap_auto')?.checked ? '1' : '0'); return 'norender'; },
    gqPlan: () => busy('gqPlan', async () => { await api('/api/billing/plan', {body: {plan: val('gq_bl_plan')}}); G.auto.loaded = false; await autoLoad(true); }),
    gqInvoice: () => busy('gqInvoice', async () => { await api('/api/billing/invoices', {body: {}}); G.auto.loaded = false; await autoLoad(true); }),
    gqRedeem: () => busy('gqRedeem', async () => { const r = await api('/api/billing/partner-codes/redeem', {body: {code: val('gq_pc')}}); toast(r.discount_pct + '% discount applied'); G.auto.loaded = false; await autoLoad(true); }),
    gqPartner: () => busy('gqPartner', async () => { await api('/api/billing/partner-codes', {body: {code: val('gq_pc_new'), discount_pct: +val('gq_pc_pct'), partner: val('gq_pc_partner')}}); G.auto.loaded = false; await autoLoad(true); }),
    gqRefund: d => { const reason = prompt('Why is a refund needed?'); if(!reason) return 'norender'; return busy('gqRefund', async () => { await api('/api/billing/refunds', {body: {invoice_id: d.x, reason}}); G.auto.loaded = false; await autoLoad(true); }); },
  });

  // ---------------- workspace backup (manual + optional automatic)
  async function snapSave(manual){
    const data = JSON.parse(JSON.stringify(S, (k, v) => k === 'ui' ? undefined : v));
    try{
      const r = await api('/api/workspace/snapshot', {method: 'PUT', body: {data, base_version: G.snapVer ?? null}});
      G.snapVer = r.version; G.auto.snap = r;
      if(manual) toast(`Backed up · v${r.version} · ${Math.round(r.bytes / 1024)} KB`);
    }catch(e){ if(manual) throw e; }
  }
  if(typeof save === 'function'){
    const _save = save;
    save = function(){ const out = _save.apply(this, arguments); if(localStorage.getItem('gq_auto_backup') === '1' && base()){ clearTimeout(G.snapT); G.snapT = setTimeout(() => snapSave(false), 30000); } return out; };
  }

  // ---------------- hooks: make UI-only paths call the backend
  if(ACT.psTest){
    const _psTest = ACT.psTest;
    ACT.psTest = async d => {
      const id = d.x.replace(/\W/g, '_');
      const model = val('ps_model_' + id) || S.modPrompts?.[d.x]?.model;
      if(!model || model === 'builtin' || model === 'claude-live' || !base()) return _psTest(d);
      const r = promptRec(d.x, ''); r.text = val('ps_text_' + id) || r.text; r.model = model; S.modPrompts[d.x] = r;
      const it = d.x.startsWith('task:') ? it_(d.x.slice(5)) : d.x.startsWith('mod:') ? S.items.find(i => i.mod === d.x.slice(4) && i.flowState !== 'done') : null;
      const filled = fillPrompt(r.text, {url: it?.url || S.pages[0]?.url, kw: it?.kw, topic: it?.title});
      try{ const j = await api('/api/ai-models/run', {body: {model, prompt: filled + (it ? `\n\nTask: ${it.title}\nEvidence: ${it.evidence}` : '')}}); r.test = (j.text || 'No answer') + `\n\n— ${j.provider} · ${j.model}`; }
      catch(e){ r.test = `${model}: ${e.message}`; }
    };
  }
  if(ACT.qcConn){
    const _qcConn = ACT.qcConn;
    ACT.qcConn = async d => {
      const id = d.x.toLowerCase().replace(/\W/g, ''), k = val('qck_' + d.x.replace(/\W/g, ''));
      const wasOn = S.qcTools?.[d.x]?.on;
      const out = _qcConn(d);
      if(base() && !wasOn && k && !/^•+$/.test(k)){
        try{ await api('/api/keys', {body: {level: 'project', keys: {[`QC_${id.toUpperCase()}_KEY`]: k}}}); S.qcTools[d.x].status = `Key saved on the backend ${fmtT(nowIso())} · checks run through /api/qc/${id}`; }
        catch(e){ S.qcTools[d.x].on = false; S.qcTools[d.x].status = 'Key not saved: ' + e.message; toast(S.qcTools[d.x].status); }
        save(); render();
      }
      return out;
    };
  }
  if(typeof stageAction === 'function'){
    const _sa = stageAction;
    stageAction = async function(it, action, payload){
      const r = await _sa(it, action, payload);
      try{
        if(base() && (action === 'approve' || action === 'reject')){
          const actor = (typeof member === 'function' && member(S.actor)?.name) || 'operator';
          api('/api/approvals', {body: {item_id: String(it.id), title: it.title || '', decision: action === 'approve' ? 'approved' : 'rejected', reason: typeof payload === 'string' ? payload : (payload?.reason || ''), actor}}).catch(() => {});
        }
        if(base() && action === 'qa' && it.cs?.qa?.checks && it.cs.body){  // replace "scan queued" placeholders with real tool results
          const live = {grammar: 'languagetool', plagiarism: ['copyscape', 'originalityai'], ai_detect: 'originalityai'};
          for(const [check, tools] of Object.entries(live)){
            const tool = typeof qcToolFor === 'function' ? qcToolFor(check) : null;
            const tid = tool?.id.toLowerCase().replace(/\W/g, '');
            if(!tid || ![].concat(tools).includes(tid)) continue;
            try{
              const res = await api('/api/qc/' + tid, {body: {text: it.cs.body}});
              const n = check === 'grammar' ? `Grammar · ${tool.id}: ${res.count} issue(s)` : check === 'plagiarism' ? `Plagiarism · ${tool.id}: ${res.max_overlap_pct ?? res.plagiarism_pct ?? 0}% overlap` : `AI-content · ${tool.id}: ${res.ai_probability_pct}% likely AI`;
              const ok = check === 'grammar' ? res.count <= 3 : check === 'plagiarism' ? (res.max_overlap_pct ?? res.plagiarism_pct ?? 0) <= (S.qcPolicy?.plagMax ?? 10) : res.ai_probability_pct <= (S.qcPolicy?.aiMax ?? 30);
              it.cs.qa.checks = it.cs.qa.checks.filter(c => !c.n.startsWith({grammar: 'Grammar ·', plagiarism: 'Plagiarism ·', ai_detect: 'AI-content ·'}[check])).concat([{n, ok}]);
            }catch(e){ it.cs.qa.checks.push({n: `${tool.id}: ${e.message}`, ok: false}); }
          }
          save();
        }
      }catch(_){}
      return r;
    };
  }

  // ---------------- extra keys on the API keys page
  try{
    const grp = name => KEY_GROUPS.find(g => g[0].includes(name));
    const add = (g, row) => { if(g && !g[1].some(r => r[0] === row[0])) g[1].push(row); };
    add(grp('AI models'), ['ANTHROPIC_KEY', 'Anthropic / Claude key', 'claude', 'sk-ant-…']);
    add(grp('Default models'), ['ANTHROPIC_MODEL', 'Claude default model', '', 'claude-sonnet-5-5']);
    add(grp('Default models'), ['CUSTOM_AI_URL', 'Custom model endpoint (OpenAI-compatible, https)', '', 'https://llm.example.com/v1']);
    add(grp('Default models'), ['CUSTOM_AI_KEY', 'Custom model key', '', '']);
    add(grp('Default models'), ['CUSTOM_AI_MODEL', 'Custom model name', '', '']);
    add(grp('Website'), ['SF_CLI_PATH', 'Screaming Frog CLI path (optional)', '', 'C:\\Program Files (x86)\\Screaming Frog SEO Spider\\ScreamingFrogSEOSpiderCli.exe']);
    if(typeof PROV_KEY === 'object') PROV_KEY.claude = PROV_KEY.claude || 'ANTHROPIC_KEY';
  }catch(_){}

  // ---------------- register
  Object.assign(VIEWS, {gqaudit: vAudit, gqvis: vVis, gqintel: vIntel, gqauto: vAuto});
  Object.assign(HOW, {
    gqaudit: ['A full-site technical audit run by your server with evidence for every finding.', ['Run an audit (robots.txt and crawl-delay respected)', 'Open a finding for its evidence and fix', 'Verify fix re-audits; it resolves only when every URL passes']],
    gqvis: ['Track how AI answer engines describe and cite you, through their official APIs.', ['Create a benchmark: brand, competitors, questions', 'Run now or weekly', 'Compare mentions, recommendations and citations per engine']],
    gqintel: ['Evidence-based content tools that run on your backend.', ['Check a page\'s answer readiness', 'Build a brief or schema from approved facts', 'Run grammar, plagiarism and entity checks']],
    gqauto: ['Make the backend do recurring work and tell you about it.', ['Schedule audits, AI collection and reports', 'Add alert rules and enable browser alerts', 'Back up this workspace to the server']],
  });
  const addNav = (sec, entry) => { let g = NAV.find(x => x[0] === sec); if(!g){ g = [sec, []]; NAV.push(g); } if(!g[1].some(e => e[0] === entry[0])) g[1].push(entry); };
  addNav('Technical SEO', ['gqaudit', 'Site Audit · server', 'tool']);
  addNav('AI visibility', ['gqvis', 'AI Answer Tracking', 'spark']);
  addNav('Content', ['gqintel', 'Content Intelligence', 'brain']);
  addNav('Team & settings', ['gqauto', 'Automation & Alerts', 'clock']);
  try{ const h = (location.hash || '').slice(1); if(VIEWS[h]) S.view = h; }catch(_){}
  render();
})();
