// ===================== Papermark · Rank tracking suite (rank_routes.py) =====================
// Rank Tracker (daily Google positions, history, competitors, SERP features, drag-and-drop widgets, notes, tags,
// custom CSV/PDF, white-label email, live links) · Keyword Research & Clusters · Backlink Monitor · Index Status · Report a bug
(function(){
  const R = {pid: localStorage.getItem('rk_pid') || '', research: {}, links: {}, index: {}, fb: {}};
  const base = () => (typeof gqBackend === 'function' ? gqBackend() : (S?.setup?.backend || '')).replace(/\/+$/, '');
  async function api(path, opts = {}){
    if(!base()) throw new Error('Connect the backend first (Setup → Connections)');
    const init = {method: opts.method || (opts.body !== undefined ? 'POST' : 'GET'), headers: {}};
    if(opts.body !== undefined){ init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    const r = await fetch(base() + path, init);
    let j = null; try{ j = await r.json(); }catch(_){}
    if(!r.ok) throw new Error((j && (typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail))) || ('HTTP ' + r.status));
    return j;
  }
  async function download(path, name){
    try{
      const r = await fetch(base() + path); if(!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'HTTP ' + r.status);
      const url = URL.createObjectURL(await r.blob());
      const a = Object.assign(document.createElement('a'), {href: url, download: name}); document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    }catch(e){ toast('Download failed: ' + e.message); }
  }
  async function busy(key, fn){
    const run = (async () => fn())();
    R.busy = key; render();
    try{ await run; }catch(e){ toast(e.message || String(e)); }
    R.busy = ''; render();
  }
  const btn = (act, label, cls = 'pri', extra = '') => `<button class="btn sm ${cls}" data-a="${act}" ${extra} ${R.busy === act ? 'disabled' : ''}>${R.busy === act ? 'Working…' : label}</button>`;
  const lines = id => val(id).split('\n').map(s => s.trim()).filter(Boolean);
  const tbl = (head, rows, empty) => `<div class="tbl"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('') || `<tr><td colspan="${head.length}" class="faint">${empty}</td></tr>`}</tbody></table></div>`;
  const noBackend = () => base() ? '' : `<div class="card"><b>Backend not connected.</b> The rank tracking suite runs on your Papermark server. Add the backend URL in Setup → Connections.</div>`;
  const projDomain = () => (S?.project?.domain || '').replace(/^https?:\/\//, '').replace(/\/.*$/, '');
  const chg = c => c ? `<span style="color:var(--${c > 0 ? 'ok' : 'bad'});font-weight:600">${c > 0 ? '▲' : '▼'}${Math.abs(c)}</span>` : '<span class="faint">–</span>';
  const posTxt = p => p ? `<b class="mono">${p}</b>` : '<span class="faint">–</span>';
  const FEAT = t => t.replace(/_/g, ' ');
  const scheduleBtn = (kind, target, label) => btn('rkSched', label, 'ghost', `data-x="${kind}|${esc(target || '')}"`);

  // ---------------------------------------------------------------- data
  async function load(force){
    if(!base() || (R.loaded && !force) || R.loading) return;
    R.loading = true;
    try{
      R.projects = (await api('/api/rank/projects')).projects;
      if(!R.projects.some(p => p.id === R.pid)) R.pid = R.projects[0]?.id || '';
      if(R.pid) await open(R.pid);
      R.err = '';
    }catch(e){ R.err = e.message; }
    R.loaded = true; R.loading = false; render();
  }
  async function open(pid){
    R.pid = pid; localStorage.setItem('rk_pid', pid);
    R.p = await api(`/api/rank/projects/${pid}${R.tag ? '?tag=' + encodeURIComponent(R.tag) : ''}`);
    if(R.kw && !R.p.rows.some(r => r.id === R.kw)) R.kw = null;
  }
  function poll(){
    clearTimeout(R.pollT);
    R.pollT = setTimeout(async () => {
      try{
        await open(R.pid);
        if(R.p.refresh?.state === 'running') poll();
        else toast(`Rank check ${R.p.refresh?.state}: ${R.p.refresh?.done}/${R.p.refresh?.total} keywords`);
      }catch(_){}
      render();
    }, 3000);
  }

  // ---------------------------------------------------------------- charts
  function lineChart(series, {invert = true, max = 100, h = 140} = {}){
    const days = [...new Set(series.flatMap(s => s.points.map(p => p.x)))].sort();
    if(days.length < 2) return '<div class="faint" style="font-size:12px">The chart appears after the second daily check.</div>';
    const W = 640, pad = 28, X = i => pad + i * (W - pad * 2) / (days.length - 1);
    const Y = v => invert ? 10 + (Math.min(v, max) - 1) * (h - 30) / (max - 1) : h - 20 - Math.min(v, max) * (h - 30) / max;
    const cols = ['var(--accent)', '#d97706', '#0891b2', '#be123c', '#15803d', '#7c3aed'];
    const lines_ = series.map((s, i) => {
      const pts = s.points.filter(p => p.y != null).map(p => `${X(days.indexOf(p.x)).toFixed(1)},${Y(p.y).toFixed(1)}`).join(' ');
      return pts ? `<polyline fill="none" stroke="${cols[i % cols.length]}" stroke-width="${i ? 1.5 : 2.5}" points="${pts}"/>` : '';
    }).join('');
    const grid = (invert ? [1, 10, 20, 50, 100].filter(v => v <= max) : [0, 25, 50, 75, 100]).map(v => `<line x1="${pad}" x2="${W - pad}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="2" y="${Y(v) + 3}" font-size="9" fill="var(--ink3)">${v}</text>`).join('');
    const legend = series.map((s, i) => `<span style="display:inline-flex;align-items:center;gap:4px;margin-right:10px;font-size:11.5px"><i style="width:10px;height:3px;background:${cols[i % cols.length]};display:inline-block"></i>${esc(s.name)}</span>`).join('');
    return `<svg viewBox="0 0 ${W} ${h}" style="width:100%;height:auto" role="img" aria-label="Trend chart">${grid}${lines_}<text x="${pad}" y="${h - 4}" font-size="9" fill="var(--ink3)">${days[0]}</text><text x="${W - pad}" y="${h - 4}" font-size="9" fill="var(--ink3)" text-anchor="end">${days[days.length - 1]}</text></svg><div>${legend}</div>`;
  }

  // ---------------------------------------------------------------- widgets
  const WTITLE = {summary: 'Visibility', distribution: 'Position distribution', improved: 'Improved rankings', declined: 'Declined rankings', cannibalization: 'Keyword cannibalization', features: 'SERP features', competitors: 'Competitor comparison', discovered: 'Competitors found in your SERPs', volume: 'Search volume rise & drop'};
  function widget(id, p){
    const w = p.widgets_data, s = p.summary;
    const mini = (rows, f, empty) => rows.length ? rows.slice(0, 8).map(f).join('') : `<div class="faint" style="font-size:12px">${empty}</div>`;
    const kwRow = r => `<div class="row" style="justify-content:space-between;font-size:12.5px;padding:3px 0;border-bottom:1px solid var(--line)"><span>${esc(r.keyword)}</span><span>${posTxt(r.previous)} → ${posTxt(r.position)} ${chg(r.change)}</span></div>`;
    switch(id){
      case 'summary': return `<div class="row" style="gap:18px;flex-wrap:wrap"><div><div class="faint" style="font-size:11px">YOUR VISIBILITY</div><b style="font-size:30px">${s.visibility[p.domain] ?? '–'}</b></div><div><div class="faint" style="font-size:11px">AVG POSITION</div><b style="font-size:30px">${s.avg_position ?? '–'}</b></div><div><div class="faint" style="font-size:11px">KEYWORDS</div><b style="font-size:30px">${s.keywords}</b></div></div><div class="faint" style="font-size:11px;margin-top:6px">Visibility = CTR at your position ÷ CTR at #1, averaged over every keyword (0–100).</div>`;
      case 'distribution': { const d = s.distribution, tot = Object.values(d).reduce((a, b) => a + b, 0) || 1;
        return Object.entries(d).map(([k, v]) => `<div style="font-size:12px;margin:4px 0"><div class="row" style="justify-content:space-between"><span>${k.replace('_', ' ').replace('top', 'Top ')}</span><b>${v}</b></div><div class="bar"><i style="width:${100 * v / tot}%"></i></div></div>`).join(''); }
      case 'improved': return mini(w.improved, kwRow, 'No keyword moved up since the previous check.');
      case 'declined': return mini(w.declined, kwRow, 'No keyword moved down since the previous check.');
      case 'cannibalization': return mini(w.cannibalization, c => `<div style="font-size:12px;padding:4px 0;border-bottom:1px solid var(--line)"><b>${esc(c.keyword)}</b> <span class="faint">· ${esc(c.reason)}</span>${c.urls_seen.concat(c.ranking_now).filter((u, i, a) => a.indexOf(u) === i).map(u => `<div class="mono" style="font-size:11px;word-break:break-all">${esc(u)}</div>`).join('')}</div>`, 'No competing pages found. Each keyword has one ranking page.');
      case 'features': return mini(w.features, f => `<div class="row" style="justify-content:space-between;font-size:12.5px;padding:3px 0"><span>${esc(FEAT(f.feature))}</span><span><b>${f.keywords}</b> kw${f.owned != null ? ` · you own ${f.owned}` : ''}</span></div>`, 'Run a check to see SERP features.');
      case 'competitors': { const vis = Object.entries(s.visibility); const tr = w.trend || [];
        return (vis.length ? vis.map(([d, v]) => `<div class="row" style="justify-content:space-between;font-size:12.5px;padding:2px 0"><span>${esc(d)}${d === p.domain ? ' (you)' : ''}</span><b>${v}</b></div>`).join('') : '<div class="faint" style="font-size:12px">Add competitors in Settings, then run a check.</div>')
          + (tr.length > 1 ? lineChart(Object.keys(tr[tr.length - 1].visibility).map(d => ({name: d, points: tr.map(t => ({x: t.date, y: t.visibility[d]}))})), {invert: false, h: 120}) : ''); }
      case 'discovered': return mini(w.discovered, d => `<div class="row" style="justify-content:space-between;font-size:12.5px;padding:3px 0;border-bottom:1px solid var(--line)"><span>${esc(d.domain)} <span class="faint">· ${d.keywords} kw · avg #${d.avg_position}</span></span><button class="btn sm ghost" data-a="rkTrackComp" data-x="${esc(d.domain)}">Track</button></div>`, 'Run a check to discover who you compete with.');
      case 'volume': { const v = w.volume; return `<div style="font-size:12px"><b>Rise</b>${mini(v.rise, r => `<div class="row" style="justify-content:space-between"><span>${esc(r.keyword)}</span><span style="color:var(--ok)">+${r.change_pct}%</span></div>`, 'No rises yet (needs two monthly volume readings).')}<b style="display:block;margin-top:6px">Drop</b>${mini(v.drop, r => `<div class="row" style="justify-content:space-between"><span>${esc(r.keyword)}</span><span style="color:var(--bad)">${r.change_pct}%</span></div>`, 'No drops.')}</div>`; }
    }
    return '';
  }
  window.rkDragStart = (e, id) => { e.dataTransfer.setData('text/plain', id); e.dataTransfer.effectAllowed = 'move'; };
  // delegated, not inline on*= attributes: the app's Content-Security-Policy runs no inline handlers
  document.addEventListener('dragstart', e => { const el = e.target.closest?.('[data-rk-drag]'); if(el) rkDragStart(e, el.dataset.rkDrag); });
  document.addEventListener('dragover', e => { if(e.target.closest?.('[data-rk-drop]')) e.preventDefault(); });
  document.addEventListener('drop', e => { const el = e.target.closest?.('[data-rk-drop]'); if(el) rkDrop(e, el.dataset.rkDrop); });
  window.rkDrop = async (e, id) => {
    e.preventDefault();
    const from = e.dataTransfer.getData('text/plain'); if(!from || from === id) return;
    const order = R.p.widgets.filter(w => w !== from); order.splice(order.indexOf(id), 0, from);
    R.p.widgets = order; render();
    try{ await api('/api/rank/projects/' + R.pid, {method: 'PATCH', body: {widgets: order}}); }catch(err){ toast(err.message); }
  };

  // ---------------------------------------------------------------- RANK TRACKER view
  function vTrack(){
    load();
    const ps = R.projects || [], p = R.p;
    const head = pageHead('Rank Tracker', 'Daily Google positions for your keywords, with full history, competitor positions from the same results page, SERP features and alerts when rankings drop.', base() ? btn('rkReload', '↻ Refresh', 'ghost') : '');
    const picker = ps.length ? `<div class="row" style="gap:6px;flex-wrap:wrap">${ps.map(x => `<button class="btn sm ${x.id === R.pid ? 'pri' : 'ghost'}" data-a="rkOpen" data-x="${x.id}">${esc(x.name)} <span class="faint">${x.summary.keywords}</span></button>`).join('')}<button class="btn sm ghost" data-a="rkNewToggle">+ New project</button></div>` : '';
    const form = (R.showNew || !ps.length) ? `<div class="card col" style="gap:10px"><b>New rank tracking project</b>
      <div class="fields"><label class="f">Website domain<input id="rk_dom" type="text" value="${esc(projDomain())}" placeholder="example.com"></label>
      <label class="f">Project name<input id="rk_name" type="text" placeholder="Optional"></label>
      <label class="f">Country<input id="rk_cc" type="text" value="${esc((S?.setup?.country || 'US').slice(0, 2).toUpperCase())}" maxlength="2"></label>
      <label class="f">Device<select id="rk_dev">${opt('desktop', 'Desktop', 'desktop')}${opt('mobile', 'Mobile', 'desktop')}</select></label></div>
      <div class="fields"><label class="f">Keywords (one per line)<textarea id="rk_kws" rows="5" placeholder="emergency dentist sydney&#10;teeth whitening cost"></textarea></label>
      <label class="f">Competitors (one domain per line)<textarea id="rk_comps" rows="5" placeholder="rivaldental.com.au"></textarea></label></div>
      <label class="f">Tag for these keywords<input id="rk_tag" type="text" placeholder="e.g. services"></label>
      <div class="row" style="gap:8px">${btn('rkCreate', 'Create project')}<span class="faint" style="font-size:12px">After creating, use “Suggest keywords” to add terms the site already ranks for.</span></div></div>` : '';
    if(!p) return `${head}${noBackend()}${R.err ? `<div class="card faint">${esc(R.err)}</div>` : ''}${picker}${form}`;
    const rf = p.refresh || {};
    const running = rf.state === 'running';
    const tools = `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
      <div><b style="font-size:16px">${esc(p.name)}</b> <span class="faint">${esc(p.domain)} · Google ${esc(p.country)} · ${esc(p.device)}</span><div class="faint" style="font-size:12px">${running ? `Checking… ${rf.done || 0}/${rf.total}` : rf.finished_at ? `Last check ${fmtT(rf.finished_at)} · ${rf.state}${rf.errors?.length ? ` · ${rf.errors.length} error(s): ${esc(rf.errors[0])}` : ''}` : 'Not checked yet'}</div></div>
      <div class="row" style="gap:6px;flex-wrap:wrap">${btn('rkRefresh', running ? 'Checking…' : 'Check rankings now', 'pri', running ? 'disabled' : '')}${scheduleBtn('rank', p.id, 'Check daily')}${btn('rkSuggest', 'Suggest keywords', 'ghost')}${btn('rkLive', 'Live link', 'ghost')}${btn('rkReportToggle', 'Report / email', 'ghost')}${btn('rkSettingsToggle', 'Settings', 'ghost')}</div></div></div>`;
    const sugg = R.sugg ? `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between"><b>Keywords ${esc(p.domain)} already ranks for (${esc(R.sugg.source)})</b><span class="row" style="gap:6px">${btn('rkSuggAdd', 'Add selected')}<button class="btn sm ghost" data-a="rkSuggClose">Close</button></span></div>
      ${tbl(['<input type="checkbox" data-check-all=".rk_sg">', 'Keyword', 'Position', 'Volume'], R.sugg.keywords.map((k, i) => `<tr><td><input type="checkbox" class="rk_sg" data-i="${i}"></td><td>${esc(k.keyword)}</td><td>${posTxt(k.position)}</td><td>${k.volume ?? '–'}</td></tr>`), 'No new keywords found.')}</div>` : '';
    const live = R.live ? `<div class="card col" style="gap:6px"><b>Live report links</b><div class="faint" style="font-size:12px">Anyone with a link sees the current rankings (read only, not indexed). Remove a link to revoke it.</div>${R.live.map(l => `<div class="row" style="gap:8px;font-size:12.5px"><a class="mono" href="${esc(base() + l.url)}" target="_blank" rel="noopener">${esc(base() + l.url)}</a><span class="faint">${l.views} views</span><button class="btn sm ghost" data-a="rkLiveDel" data-x="${l.token}">Remove</button></div>`).join('') || '<div class="faint">No links yet.</div>'}<div>${btn('rkLiveNew', 'Create link')}</div></div>` : '';
    const FIELDS = ['keyword', 'tags', 'position', 'previous', 'change', 'best', 'url', 'volume', 'score', 'features', 'snippet', 'clicks', 'impressions', 'notes', 'competitors', 'checked'];
    const chosen = p.report_fields || ['keyword', 'position', 'change', 'url', 'volume', 'score'];
    const report = R.showReport ? `<div class="card col" style="gap:8px"><b>Custom report</b><div class="faint" style="font-size:12px">Pick the columns. Branding from Settings (logo, colour, company) is applied to PDF, email and live links.</div>
      <div class="row" style="gap:10px;flex-wrap:wrap">${FIELDS.map(f => `<label class="row" style="gap:4px;font-size:12.5px"><input type="checkbox" class="rk_f" value="${f}" ${chosen.includes(f) ? 'checked' : ''}>${f}</label>`).join('')}</div>
      <div class="row" style="gap:6px;flex-wrap:wrap">${btn('rkCsv', 'Download CSV', 'ghost')}${btn('rkPdf', 'Download PDF', 'ghost')}</div>
      <div class="fields"><label class="f">Email to (comma separated)<input id="rk_to" type="text" value="${esc((p.report_recipients || []).join(', '))}" placeholder="client@example.com"></label>
      <label class="f">Attachment<select id="rk_fmt">${opt('pdf', 'PDF', 'pdf')}${opt('csv', 'CSV', 'pdf')}</select></label></div>
      <div class="row" style="gap:6px">${btn('rkEmail', 'Send report now')}${scheduleBtn('rank_email', p.id, 'Email weekly')}<span class="faint" style="font-size:12px">Sends through SMTP when SMTP_HOST is set in API keys; otherwise it is only recorded.</span></div>
      ${(p.emails || []).length ? `<div style="font-size:12px">${p.emails.slice(0, 5).map(m => `${fmtT(m.at)} → ${esc(m.to.join(', '))} ${pill(m.state, m.state === 'sent' ? 'ok' : m.state === 'failed' ? 'bad' : '')} <span class="faint">${esc(m.detail || '')}</span>`).join('<br>')}</div>` : ''}</div>` : '';
    const b = p.branding || {}, al = p.alerts || {};
    const settings = R.showSettings ? `<div class="card col" style="gap:10px"><b>Project settings</b>
      <div class="fields"><label class="f">Competitors (one domain per line, up to 10)<textarea id="rk_s_comps" rows="4">${esc(p.competitors.join('\n'))}</textarea></label>
      <div class="col" style="gap:8px"><label class="f">Alert when a keyword drops by at least<input id="rk_s_drop" type="number" min="0" max="100" value="${al.drop_by ?? 5}"></label>
      <label class="row" style="gap:6px;font-size:13px"><input type="checkbox" id="rk_s_top10" ${al.top10_exit !== false ? 'checked' : ''}> Alert when a keyword leaves the top 10</label>
      <label class="f">Device<select id="rk_s_dev">${opt('desktop', 'Desktop', p.device)}${opt('mobile', 'Mobile', p.device)}</select></label></div></div>
      <b>White label</b><div class="fields"><label class="f">Company name<input id="rk_b_co" type="text" value="${esc(b.company || '')}"></label><label class="f">Brand colour<input id="rk_b_col" type="text" value="${esc(b.primary_color || '#4338CA')}" placeholder="#4338CA"></label>
      <label class="f">Logo (PNG/JPG)<input id="rk_b_logo" type="file" accept="image/png,image/jpeg"></label></div>
      <div class="fields"><label class="f">Report footer<input id="rk_b_foot" type="text" value="${esc(b.footer || '')}"></label><label class="f">Email intro<input id="rk_b_intro" type="text" value="${esc(b.email_intro || '')}"></label></div>
      <div class="row" style="gap:6px">${btn('rkSaveSettings', 'Save settings')}<button class="btn sm ghost" data-a="rkDelProject">Delete project</button></div>
      <b>Widgets</b><div class="row" style="gap:10px;flex-wrap:wrap">${Object.keys(WTITLE).map(w => `<label class="row" style="gap:4px;font-size:12.5px"><input type="checkbox" data-a="rkWidgetToggle" data-x="${w}" ${(p.hidden_widgets || []).includes(w) ? '' : 'checked'}>${WTITLE[w]}</label>`).join('')}</div></div>` : '';
    const shown = p.widgets.filter(w => !(p.hidden_widgets || []).includes(w));
    const widgets = `<div class="faint" style="font-size:11.5px">Drag widgets by their title to rearrange. The layout is saved for this project.</div><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px">${shown.map(w => `<div class="card col" style="gap:6px" data-rk-drop="${w}"><b draggable="true" data-rk-drag="${w}" style="cursor:grab" title="Drag to move">⠿ ${WTITLE[w]}</b>${widget(w, p)}</div>`).join('')}</div>`;
    const comps = p.competitors;
    const rows = p.rows.map(r => `<tr${r.id === R.kw ? ' style="background:var(--soft)"' : ''}><td><button class="btn sm ghost" style="padding:2px 6px;text-align:left" data-a="rkKw" data-x="${r.id}"><b>${esc(r.keyword)}</b></button>${r.tags.map(t => ` ${pill(t)}`).join('')}${r.notes ? `<div class="faint" style="font-size:11px">📝 ${esc(r.notes.slice(0, 80))}</div>` : ''}</td>
      <td>${posTxt(r.position)}${r.snippet ? ' ' + pill('snippet', 'ok') : ''}</td><td>${chg(r.change)}</td><td>${posTxt(r.best)}</td><td class="mono" style="font-size:11px;max-width:220px;word-break:break-all">${esc((r.url || '').replace(/^https?:\/\/[^/]+/, '') || '')}</td>
      <td>${r.volume ?? '–'}</td><td>${r.score}</td><td>${r.clicks ?? '–'} / ${r.impressions ?? '–'}</td>${comps.map(c => `<td>${posTxt(r.competitors[c])}</td>`).join('')}
      <td style="font-size:11px">${r.features.slice(0, 3).map(FEAT).map(esc).join(', ')}${r.features.length > 3 ? '…' : ''}</td><td><button class="btn sm ghost" data-a="rkKwDel" data-x="${r.id}" title="Stop tracking">✕</button></td></tr>`);
    const tags = p.tags.length ? `<span class="row" style="gap:4px">${['', ...p.tags].map(t => `<button class="btn sm ${(R.tag || '') === t ? 'pri' : 'ghost'}" data-a="rkTag" data-x="${esc(t)}">${t ? esc(t) : 'All'}</button>`).join('')}</span>` : '';
    const table = `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px"><b>Keywords (${p.rows.length})</b>${tags}</div>
      ${tbl(['Keyword', 'Position', 'Change', 'Best', 'URL', 'Volume', 'Visibility', 'Clicks / Impr.', ...comps.map(esc), 'SERP features', ''], rows, 'No keywords yet. Add some below.')}
      <div class="fields"><label class="f">Add keywords (one per line)<textarea id="rk_add" rows="3"></textarea></label><label class="f">Tag<input id="rk_add_tag" type="text" placeholder="Optional"></label></div><div>${btn('rkAdd', 'Add keywords')}</div></div>`;
    return `${head}${noBackend()}${R.err ? `<div class="card faint">${esc(R.err)}</div>` : ''}${picker}${form}${tools}${sugg}${live}${report}${settings}${widgets}${kwDetail(p)}${table}`;
  }
  function kwDetail(p){
    const d = R.kwData; if(!R.kw || !d) return '';
    const series = [{name: p.domain, points: d.history.map(h => ({x: h.date, y: h.position || 101}))}, ...p.competitors.map(c => ({name: c, points: d.history.map(h => ({x: h.date, y: h.comp?.[c]?.position || 101}))}))];
    const last = d.history[d.history.length - 1];
    return `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between"><b>“${esc(d.keyword)}” over time</b><button class="btn sm ghost" data-a="rkKw" data-x="">Close</button></div>
      ${lineChart(series)}
      <div class="fields"><label class="f">Notes<textarea id="rk_note" rows="2" placeholder="e.g. Rewrote the page on 3 March">${esc(d.notes || '')}</textarea></label><label class="f">Tags (comma separated)<input id="rk_kwtags" type="text" value="${esc(d.tags.join(', '))}"></label></div>
      <div>${btn('rkKwSave', 'Save notes & tags')}</div>
      ${last ? `<b>Top 10 on ${esc(last.date)}</b>${tbl(['#', 'Domain', 'URL'], last.top10.map(o => `<tr${o.domain && (o.domain === p.domain || o.domain.endsWith('.' + p.domain)) ? ' style="background:var(--accentSoft)"' : ''}><td>${o.pos}</td><td>${esc(o.domain)}</td><td class="mono" style="font-size:11px;word-break:break-all"><a href="${esc(o.url)}" target="_blank" rel="noopener noreferrer">${esc(o.url)}</a></td></tr>`), '')}` : ''}
      ${d.gsc ? `<div style="font-size:12px">Search Console, last 30 days: <b>${d.gsc.clicks}</b> clicks · <b>${d.gsc.impressions}</b> impressions · CTR ${d.gsc.ctr}% · avg position ${d.gsc.position}</div>` : ''}
      ${tbl(['Date', 'Position', 'URL', 'Features', ...p.competitors.map(esc)], d.history.slice().reverse().slice(0, 60).map(h => `<tr><td>${esc(h.date)}</td><td>${posTxt(h.position)}</td><td class="mono" style="font-size:11px">${esc((h.url || '').replace(/^https?:\/\/[^/]+/, ''))}${h.urls?.length > 1 ? ' ' + pill(h.urls.length + ' pages', 'warn') : ''}</td><td style="font-size:11px">${h.features.map(FEAT).map(esc).join(', ')}</td>${p.competitors.map(c => `<td>${posTxt(h.comp?.[c]?.position)}</td>`).join('')}</tr>`), 'No checks yet.')}</div>`;
  }

  // ---------------------------------------------------------------- KEYWORD RESEARCH view
  function vResearch(){
    load();
    const r = R.research.res, ps = R.projects || [];
    return `${pageHead('Keyword Research & Clusters', 'Finds keyword ideas from Google search suggestions (with search volumes when DataForSEO is connected) and groups them into topics you can track together.', '')}${noBackend()}
    <div class="card col" style="gap:10px"><div class="fields"><label class="f">Seed keyword<input id="rk_seed" type="text" value="${esc(R.research.seed || '')}" placeholder="teeth whitening"></label>
      <label class="f">Country<input id="rk_r_cc" type="text" maxlength="2" value="${esc(R.research.cc || 'US')}"></label><label class="f">Depth<select id="rk_r_deep">${opt('1', 'Deep (a–z + questions)', R.research.deep || '1')}${opt('0', 'Quick', R.research.deep || '1')}</select></label></div>
      <div>${btn('rkResearch', 'Find keywords')}</div></div>
    ${r ? `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px"><b>${r.ideas.length} ideas for “${esc(r.seed)}”</b><span class="row" style="gap:6px"><select id="rk_r_proj">${ps.map(p => opt(p.id, p.name, R.pid)).join('')}</select>${btn('rkResAdd', 'Add selected to project')}${btn('rkResCsv', 'Export CSV', 'ghost')}</span></div>
      <div class="faint" style="font-size:12px">${r.volume_source ? 'Volumes: ' + esc(r.volume_source) : 'Connect DataForSEO in API keys to see search volumes.'}</div>
      ${tbl(['<input type="checkbox" data-check-all=".rk_ri">', 'Keyword', 'Volume', 'Type', ''], r.ideas.map((k, i) => `<tr><td><input type="checkbox" class="rk_ri" data-i="${i}"></td><td>${esc(k.keyword)}</td><td>${k.volume ?? '–'}</td><td>${k.question ? pill('question') : ''}</td><td>${window.blogBtn?.(k.keyword, 'Keyword research', k.question ? '' : k.keyword) || ''}</td></tr>`), 'No ideas.')}</div>
    <div class="card col" style="gap:8px"><b>Clusters (${r.clusters.length})</b><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px">${r.clusters.slice(0, 40).map((c, i) => `<div class="card flat col" style="gap:4px"><div class="row" style="justify-content:space-between"><b>${esc(c.name)}</b><span class="faint">${c.keywords.length}</span></div><div style="font-size:12px">${c.keywords.slice(0, 8).map(esc).join('<br>')}${c.keywords.length > 8 ? '<br>…' : ''}</div><button class="btn sm ghost" data-a="rkClusterAdd" data-x="${i}">Add cluster to project</button></div>`).join('')}</div></div>` : ''}
    <div class="card col" style="gap:8px"><b>Cluster your own list</b><div class="faint" style="font-size:12px">Keywords already tracked in the chosen project are grouped by shared top-10 results (how Google sees topics); others by shared words.</div>
      <textarea id="rk_cl_in" rows="5" placeholder="one keyword per line">${esc(R.research.clIn || '')}</textarea><div class="row" style="gap:6px"><select id="rk_cl_proj">${opt('', 'No project (word overlap only)', R.research.clProj || '')}${ps.map(p => opt(p.id, p.name, R.research.clProj || '')).join('')}</select>${btn('rkCluster', 'Cluster')}</div>
      ${R.research.cl ? R.research.cl.map(c => `<div style="font-size:12.5px"><b>${esc(c.name)}</b> <span class="faint">(${c.keywords.length} · ${c.method === 'serp' ? 'shared results' : 'shared words'})</span>: ${c.keywords.map(esc).join(', ')}</div>`).join('') : ''}</div>`;
  }

  // ---------------------------------------------------------------- BACKLINK MONITOR view
  async function linksLoad(force){
    if(!base() || (R.links.loaded && !force)) return;
    R.links.loaded = true;
    try{ R.links.data = await api('/api/rank/backlinks'); }catch(e){ R.links.err = e.message; }
    render();
  }
  function vLinks(){
    load(); linksLoad();
    const d = R.links.data, ps = R.projects || [];
    const stCls = s => ({live: 'ok', lost: 'bad', source_error: 'bad', blocked: 'warn'}[s] || '');
    return `${pageHead('Backlink Monitor', 'Checks each page that links to you and tells you when a link disappears, turns nofollow, changes anchor text or the page goes offline.', base() ? btn('rkLinksCheck', 'Check all now') : '')}${noBackend()}${R.links.err ? `<div class="card faint">${esc(R.links.err)}</div>` : ''}
    <div class="card col" style="gap:8px"><b>Add backlinks to monitor</b><div class="faint" style="font-size:12px">One per line: <span class="mono">linking-page-url your-url [expected anchor text]</span>. Linking sites' robots.txt is respected; about one request per second per site.</div>
      <textarea id="rk_bl" rows="4" placeholder="https://blog.example.org/best-dentists https://${esc(projDomain() || 'yoursite.com')}/ Best dentist"></textarea>
      <div class="row" style="gap:6px"><select id="rk_bl_proj">${opt('', 'No project', '')}${ps.map(p => opt(p.id, p.name, R.pid)).join('')}</select>${btn('rkLinksAdd', 'Add')}${scheduleBtn('backlinks', 'all', 'Check daily')}</div></div>
    ${d ? `<div class="card col" style="gap:8px"><div class="row" style="gap:6px;flex-wrap:wrap"><b>Monitored backlinks (${d.backlinks.length})</b>${Object.entries(d.by_status).map(([s, n]) => pill(`${s.replace('_', ' ')}: ${n}`, stCls(s))).join(' ')}</div>
      ${tbl(['Linking page', 'Your URL', 'Status', 'Anchor', 'Rel', 'Last check', 'Last change', ''], d.backlinks.map(b => `<tr><td class="mono" style="font-size:11px;word-break:break-all"><a href="${esc(b.source)}" target="_blank" rel="noopener noreferrer">${esc(b.source)}</a></td><td class="mono" style="font-size:11px">${esc(b.target)}</td><td>${pill((b.status || 'unchecked').replace('_', ' '), stCls(b.status))}${b.last?.detail && b.status !== 'live' ? `<div class="faint" style="font-size:11px">${esc(b.last.detail)}</div>` : ''}</td><td>${esc(b.last?.anchor || b.anchor || '')}</td><td>${(b.last?.rel || []).map(x => pill(x, 'warn')).join(' ') || (b.status === 'live' ? pill('follow', 'ok') : '')}${b.last?.page_noindex ? ' ' + pill('page noindex', 'warn') : ''}</td><td>${b.last ? fmtT(b.last.checked_at) : '–'}</td><td style="font-size:11.5px">${esc(b.last?.change || '')}</td><td><button class="btn sm ghost" data-a="rkLinkDel" data-x="${b.id}">✕</button></td></tr>`), 'Nothing monitored yet.')}</div>` : ''}`;
  }

  // ---------------------------------------------------------------- INDEX STATUS view
  async function idxLoad(force){
    if(!base() || (R.index.loaded && !force)) return;
    R.index.loaded = true;
    try{ R.index.data = await api('/api/rank/index'); }catch(e){ R.index.err = e.message; }
    render();
  }
  function vIndex(){
    idxLoad();
    const d = R.index.data;
    return `${pageHead('Index Status Monitor', 'Asks Google Search Console whether each page is indexed, tracks changes over time and alerts you when a page drops out.', base() ? btn('rkIdxCheck', 'Check now') : '')}${noBackend()}${R.index.err ? `<div class="card faint">${esc(R.index.err)}</div>` : ''}
    <div class="card col" style="gap:8px"><b>Pages to monitor</b><div class="faint" style="font-size:12px">Needs GSC_SITE and GSC_SERVICE_ACCOUNT in API keys. Up to 200 pages are checked per run (Google allows 2,000 a day).</div>
      <textarea id="rk_ix" rows="3" placeholder="https://${esc(projDomain() || 'yoursite.com')}/page"></textarea>
      <div class="row" style="gap:6px;flex-wrap:wrap">${btn('rkIdxAdd', 'Add URLs')}<input id="rk_ix_dom" type="text" style="max-width:220px" value="${esc(projDomain())}" placeholder="domain">${btn('rkIdxAudit', 'Import pages from Site Audit', 'ghost')}${scheduleBtn('index', 'all', 'Check daily')}</div></div>
    ${d ? `<div class="card col" style="gap:8px"><div class="row" style="gap:6px;flex-wrap:wrap"><b>Pages (${d.urls.length})</b>${Object.entries(d.by_coverage).map(([s, n]) => pill(`${s}: ${n}`, /indexed/i.test(s) && !/not/i.test(s) ? 'ok' : /not checked/i.test(s) ? '' : 'warn')).join(' ')}</div>
      ${tbl(['URL', 'Verdict', 'Coverage', 'Last crawl', 'Google canonical', 'Checked', ''], d.urls.map(u => `<tr><td class="mono" style="font-size:11px;word-break:break-all">${esc(u.url)}</td><td>${u.verdict ? pill(u.verdict, u.verdict === 'PASS' ? 'ok' : 'warn') : '–'}</td><td style="font-size:12px">${esc(u.coverage || '')}${u.history?.length > 1 ? `<div class="faint" style="font-size:11px">was: ${esc(u.history[1].coverage || '')}</div>` : ''}</td><td style="font-size:12px">${u.last_crawl ? fmtT(u.last_crawl) : '–'}</td><td class="mono" style="font-size:11px;word-break:break-all">${esc(u.google_canonical && u.google_canonical !== u.url ? u.google_canonical : '')}</td><td>${u.checked_at ? fmtT(u.checked_at) : '–'}</td><td><button class="btn sm ghost" data-a="rkIdxDel" data-x="${esc(u.url)}">✕</button></td></tr>`), 'No pages yet.')}</div>` : ''}`;
  }

  // ---------------------------------------------------------------- REPORT A BUG view
  function vFeedback(){
    if(base() && !R.fb.loaded){ R.fb.loaded = true; api('/api/feedback').then(j => { R.fb.items = j.items; render(); }).catch(e => { R.fb.err = e.message; render(); }); }
    return `${pageHead('Report a bug', 'Tell us what broke or what you need. Reports are saved on your Papermark server for your admin.', '')}${noBackend()}
    <div class="card col" style="gap:8px"><div class="fields"><label class="f">Type<select id="rk_fb_kind">${opt('bug', 'Something is broken', 'bug')}${opt('idea', 'Feature idea', 'bug')}${opt('question', 'Question', 'bug')}</select></label><label class="f">Where<input id="rk_fb_page" type="text" placeholder="e.g. Rank Tracker → Report"></label></div>
      <label class="f">What happened<textarea id="rk_fb_msg" rows="4" placeholder="What you did, what you expected, what happened instead"></textarea></label><div>${btn('rkFeedback', 'Send report')}</div></div>
    ${R.fb.items?.length ? `<div class="card col" style="gap:6px"><b>Sent reports</b>${R.fb.items.map(f => `<div style="font-size:12.5px;border-bottom:1px solid var(--line);padding:4px 0">${pill(f.kind)} ${esc(f.message)} <span class="faint">· ${esc(f.page)} · ${fmtT(f.at)}</span></div>`).join('')}</div>` : ''}`;
  }

  // ---------------------------------------------------------------- actions
  const reload = async () => { R.loaded = false; await load(true); };
  const picked = cls => [...document.querySelectorAll('.' + cls)].filter(c => c.checked).map(c => +c.dataset.i);
  const fileB64 = id => new Promise(res => { const f = document.getElementById(id)?.files?.[0]; if(!f) return res(null); const rd = new FileReader(); rd.onload = () => res(String(rd.result).split(',')[1]); rd.readAsDataURL(f); });
  Object.assign(ACT, {
    rkReload: () => busy('rkReload', reload),
    rkOpen: d => busy('rkOpen', async () => { R.kw = null; R.sugg = null; R.live = null; await open(d.x); }),
    rkNewToggle: () => { R.showNew = !R.showNew; },
    rkCreate: () => busy('rkCreate', async () => {
      const p = await api('/api/rank/projects', {body: {domain: val('rk_dom'), name: val('rk_name'), country: val('rk_cc'), device: val('rk_dev'), keywords: lines('rk_kws'), competitors: lines('rk_comps'), tags: val('rk_tag') ? [val('rk_tag')] : []}});
      R.showNew = false; R.pid = p.id; toast(`Project created · ${p.summary.keywords} keywords`); await reload();
    }),
    rkRefresh: () => busy('rkRefresh', async () => { const r = await api(`/api/rank/projects/${R.pid}/refresh`, {body: {wait: false}}); toast(`Checking ${r.total || ''} keywords on Google…`); await open(R.pid); poll(); }),
    rkSuggest: () => busy('rkSuggest', async () => { R.sugg = await api(`/api/rank/projects/${R.pid}/suggested`); }),
    rkSuggClose: () => { R.sugg = null; },
    rkSuggAdd: () => busy('rkSuggAdd', async () => { const kws = picked('rk_sg').map(i => R.sugg.keywords[i].keyword); if(!kws.length) throw new Error('Tick at least one keyword'); const r = await api(`/api/rank/projects/${R.pid}/keywords`, {body: {keywords: kws, tags: ['suggested']}}); toast(`${r.added} keywords added`); R.sugg = null; await open(R.pid); }),
    rkAdd: () => busy('rkAdd', async () => { const r = await api(`/api/rank/projects/${R.pid}/keywords`, {body: {keywords: lines('rk_add'), tags: val('rk_add_tag') ? [val('rk_add_tag')] : []}}); toast(`${r.added} added${r.skipped ? `, ${r.skipped} already tracked` : ''}`); await open(R.pid); }),
    rkKwDel: d => { if(!confirm('Stop tracking this keyword? Its history is deleted.')) return 'norender'; return busy('rkKwDel', async () => { await api(`/api/rank/projects/${R.pid}/keywords/${d.x}`, {method: 'DELETE'}); await open(R.pid); }); },
    rkKw: d => busy('rkKw', async () => { R.kw = d.x || null; R.kwData = d.x ? await api(`/api/rank/projects/${R.pid}/keywords/${d.x}`) : null; }),
    rkKwSave: () => busy('rkKwSave', async () => { await api(`/api/rank/projects/${R.pid}/keywords/${R.kw}`, {method: 'PATCH', body: {notes: val('rk_note'), tags: val('rk_kwtags').split(',')}}); toast('Saved'); R.kwData = await api(`/api/rank/projects/${R.pid}/keywords/${R.kw}`); await open(R.pid); }),
    rkTag: d => busy('rkTag', async () => { R.tag = d.x; await open(R.pid); }),
    rkTrackComp: d => busy('rkTrackComp', async () => { await api('/api/rank/projects/' + R.pid, {method: 'PATCH', body: {competitors: [...R.p.competitors, d.x]}}); toast(d.x + ' added. Its positions appear after the next check.'); await open(R.pid); }),
    rkLive: () => busy('rkLive', async () => { R.live = R.live ? null : (await api(`/api/rank/projects/${R.pid}/live`)).links; }),
    rkLiveNew: () => busy('rkLiveNew', async () => { await api(`/api/rank/projects/${R.pid}/live`, {body: {}}); R.live = (await api(`/api/rank/projects/${R.pid}/live`)).links; }),
    rkLiveDel: d => busy('rkLiveDel', async () => { await api('/api/rank/live/' + d.x, {method: 'DELETE'}); R.live = (await api(`/api/rank/projects/${R.pid}/live`)).links; }),
    rkReportToggle: () => { R.showReport = !R.showReport; },
    rkSettingsToggle: () => { R.showSettings = !R.showSettings; },
    rkCsv: () => { const f = [...document.querySelectorAll('.rk_f:checked')].map(c => c.value).join(','); download(`/api/rank/projects/${R.pid}/report?format=csv&fields=${f}`, `${R.p.domain}-ranks.csv`); return 'norender'; },
    rkPdf: () => { const f = [...document.querySelectorAll('.rk_f:checked')].map(c => c.value).join(','); download(`/api/rank/projects/${R.pid}/report?format=pdf&fields=${f}`, `${R.p.domain}-ranks.pdf`); return 'norender'; },
    rkEmail: () => busy('rkEmail', async () => {
      const fields = [...document.querySelectorAll('.rk_f:checked')].map(c => c.value);
      const r = await api(`/api/rank/projects/${R.pid}/email`, {body: {to: val('rk_to').split(',').map(s => s.trim()).filter(Boolean), format: val('rk_fmt'), fields}});
      toast(r.state === 'sent' ? 'Report emailed' : r.state === 'queued_local' ? 'Recorded. Add SMTP settings in API keys to send for real.' : 'Email failed: ' + r.detail); await open(R.pid);
    }),
    rkSaveSettings: () => busy('rkSaveSettings', async () => {
      const logo = await fileB64('rk_b_logo');
      const branding = {company: val('rk_b_co'), primary_color: val('rk_b_col'), footer: val('rk_b_foot'), email_intro: val('rk_b_intro'), logo_base64: logo || R.p.branding?.logo_base64 || ''};
      await api('/api/rank/projects/' + R.pid, {method: 'PATCH', body: {competitors: lines('rk_s_comps'), device: val('rk_s_dev'), alerts: {drop_by: +val('rk_s_drop'), top10_exit: document.getElementById('rk_s_top10').checked}, branding}});
      toast('Settings saved'); await open(R.pid);
    }),
    rkWidgetToggle: d => busy('rkWidgetToggle', async () => { const h = new Set(R.p.hidden_widgets || []); h.has(d.x) ? h.delete(d.x) : h.add(d.x); await api('/api/rank/projects/' + R.pid, {method: 'PATCH', body: {hidden_widgets: [...h]}}); await open(R.pid); }),
    rkDelProject: () => { if(!confirm(`Delete ${R.p.name} and all its ranking history?`)) return 'norender'; return busy('rkDelProject', async () => { await api('/api/rank/projects/' + R.pid, {method: 'DELETE'}); R.p = null; R.pid = ''; R.showSettings = false; await reload(); }); },
    rkSched: d => busy('rkSched', async () => { const [kind, target] = d.x.split('|'); const every = kind === 'rank_email' ? 168 : 24; await api('/api/schedules', {body: {kind, target, every_hours: every}}); toast(`Scheduled every ${every === 24 ? 'day' : 'week'}. Manage it in Automation & Alerts.`); }),
    rkResearch: () => busy('rkResearch', async () => { R.research.seed = val('rk_seed'); R.research.cc = val('rk_r_cc'); R.research.deep = val('rk_r_deep'); R.research.res = await api('/api/rank/research', {body: {seed: R.research.seed, country: R.research.cc, deep: R.research.deep === '1'}}); }),
    rkResAdd: () => busy('rkResAdd', async () => { const kws = picked('rk_ri').map(i => R.research.res.ideas[i].keyword); if(!kws.length) throw new Error('Tick at least one keyword'); const pid = val('rk_r_proj'); if(!pid) throw new Error('Create a rank tracker project first'); const r = await api(`/api/rank/projects/${pid}/keywords`, {body: {keywords: kws, tags: [R.research.res.seed]}}); toast(`${r.added} keywords added`); R.loaded = false; }),
    rkClusterAdd: d => busy('rkClusterAdd', async () => { const c = R.research.res.clusters[+d.x], pid = val('rk_r_proj'); if(!pid) throw new Error('Create a rank tracker project first'); const r = await api(`/api/rank/projects/${pid}/keywords`, {body: {keywords: c.keywords, tags: [c.name.slice(0, 40)]}}); toast(`Cluster “${c.name}”: ${r.added} keywords added`); R.loaded = false; }),
    rkResCsv: () => { const rows = [['keyword', 'volume', 'question'], ...R.research.res.ideas.map(i => [i.keyword, i.volume ?? '', i.question ? 'yes' : ''])]; const a = Object.assign(document.createElement('a'), {href: URL.createObjectURL(new Blob([rows.map(r => r.map(x => `"${String(x).replace(/"/g, '""')}"`).join(',')).join('\n')], {type: 'text/csv'})), download: `keywords-${R.research.res.seed}.csv`}); a.click(); return 'norender'; },
    rkCluster: () => busy('rkCluster', async () => { R.research.clIn = val('rk_cl_in'); R.research.clProj = val('rk_cl_proj'); R.research.cl = (await api('/api/rank/clusters', {body: {keywords: R.research.clIn, project: R.research.clProj}})).clusters; }),
    rkLinksAdd: () => busy('rkLinksAdd', async () => { const r = await api('/api/rank/backlinks', {body: {links: val('rk_bl'), project: val('rk_bl_proj')}}); toast(`${r.added} backlink(s) added`); await linksLoad(true); }),
    rkLinksCheck: () => busy('rkLinksCheck', async () => { const r = await api('/api/rank/backlinks/check', {body: {}}); toast(`${r.checked} checked · ${r.changes.length} change(s)`); await linksLoad(true); }),
    rkLinkDel: d => busy('rkLinkDel', async () => { await api('/api/rank/backlinks/' + d.x, {method: 'DELETE'}); await linksLoad(true); }),
    rkIdxAdd: () => busy('rkIdxAdd', async () => { const r = await api('/api/rank/index', {body: {urls: val('rk_ix')}}); toast(`${r.added} URL(s) added`); await idxLoad(true); }),
    rkIdxAudit: () => busy('rkIdxAudit', async () => { const r = await api('/api/rank/index', {body: {from_audit: val('rk_ix_dom')}}); toast(r.added ? `${r.added} pages imported` : 'No new pages. Run a Site Audit for this domain first.'); await idxLoad(true); }),
    rkIdxCheck: () => busy('rkIdxCheck', async () => { const r = await api('/api/rank/index/check', {body: {}}); toast(`${r.checked} checked · ${r.changes.length} change(s)${r.errors.length ? ' · ' + r.errors[0] : ''}`); await idxLoad(true); }),
    rkIdxDel: d => busy('rkIdxDel', async () => { await api('/api/rank/index?url=' + encodeURIComponent(d.x), {method: 'DELETE'}); await idxLoad(true); }),
    rkFeedback: () => busy('rkFeedback', async () => { await api('/api/feedback', {body: {kind: val('rk_fb_kind'), page: val('rk_fb_page'), message: val('rk_fb_msg')}}); toast('Report sent. Thank you.'); R.fb.loaded = false; }),
  });

  // ---------------- keys for email delivery
  try{
    const grp = KEY_GROUPS.find(g => g[0].includes('Website')) || KEY_GROUPS[KEY_GROUPS.length - 1];
    for(const row of [['SMTP_HOST', 'SMTP server (report emails)', '', 'smtp.example.com'], ['SMTP_PORT', 'SMTP port', '', '587'], ['SMTP_USER', 'SMTP user', '', ''], ['SMTP_PASSWORD', 'SMTP password', '', ''], ['SMTP_FROM', 'Send reports from', '', 'reports@youragency.com']])
      if(!grp[1].some(r => r[0] === row[0])) grp[1].push(row);
  }catch(_){}

  // ---------------- register
  Object.assign(VIEWS, {rktrack: vTrack, rkresearch: vResearch, rklinks: vLinks, rkindex: vIndex, rkfeedback: vFeedback});
  Object.assign(HOW, {
    rktrack: ['Daily Google rankings with history, competitors and alerts.', ['Create a project: domain, keywords, competitors', 'Check now or daily', 'Share a live link or email a white-label report']],
    rkresearch: ['Find keywords and group them into topics.', ['Enter a seed keyword', 'Tick ideas or a whole cluster', 'Add them to a rank tracker project']],
    rklinks: ['Know when you lose a backlink.', ['Add linking pages and your URLs', 'Check now or daily', 'Get alerts for lost, nofollow or changed links']],
    rkindex: ['Know when Google drops a page from its index.', ['Add URLs or import them from Site Audit', 'Check now or daily', 'Get alerts when a page drops out']],
    rkfeedback: ['Tell the team about a problem.', ['Describe it', 'Send']],
  });
  const addNav = (sec, entry) => { let g = NAV.find(x => x[0] === sec); if(!g){ g = [sec, []]; NAV.push(g); } if(!g[1].some(e => e[0] === entry[0])) g[1].push(entry); };
  addNav('Rank tracking', ['rktrack', 'Rank Tracker', 'chart']);
  addNav('Rank tracking', ['rkresearch', 'Keyword Research & Clusters', 'key']);
  addNav('Rank tracking', ['rklinks', 'Backlink Monitor', 'link']);
  addNav('Rank tracking', ['rkindex', 'Index Status', 'page']);
  addNav('Team & settings', ['rkfeedback', 'Report a bug', 'list']);
  try{ const h = (location.hash || '').slice(1); if(VIEWS[h]) S.view = h; }catch(_){}
  render();
})();
