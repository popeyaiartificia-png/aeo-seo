// ===================== ASV (sve) FULL FEATURE PARITY FOR Papermark GROWTH OS =====================
// Expert-designed Cobalt UI modules bringing every ASV capability into Papermark:
// 1) SEO & Web Toolbox (48 tools)   2) File Studio & OCR   3) CMS Bulk Rules, Multi-Platform & Site Migration
// 4) Brand Facts & Content Guard    5) Alert Channels      6) Leads, Directory & Social Feeds
// 7) Governance, Verification, API Keys, Audit Chain, MFA, i18n/RTL & PWA
// + Upgrades inside AI Visibility, Master Report, API Keys, Backlinks, KWI & Google Business Profile.

(function(){
  const beUrl = () => (typeof gqBackend === 'function' ? gqBackend() : (S?.setup?.backend || ( /^https?:$/.test(location.protocol) ? location.origin : '' ))).replace(/\/+$/, '');
  const st = () => (S.sve = S.sve || {});
  const ui = () => (S.ui = S.ui || {});

  async function sveApi(path, opts = {}){
    const base = beUrl();
    if(!base) throw new Error(`Start the ${APP_NAME} backend (server.py) to run this check`);
    const init = Object.assign({method: opts.body && !(opts.body instanceof FormData) ? 'POST' : (opts.method || 'GET')}, opts);
    if(opts.body && !(opts.body instanceof FormData) && typeof opts.body !== 'string'){
      init.headers = Object.assign({'Content-Type': 'application/json'}, opts.headers || {});
      init.body = JSON.stringify(opts.body);
    }
    const r = await fetch(base + path, init);
    let j = null;
    try{ j = await r.json(); }catch(_){}
    if(!r.ok) throw new Error((j && (typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail))) || ('HTTP ' + r.status));
    return j;
  }

  async function runBusy(key, fn){
    ui().sveBusy = key;
    render();
    try{ await fn(); }
    catch(e){ toast(e.message || String(e)); }
    ui().sveBusy = '';
    save();
    render();
  }

  const busyBtn = (act, label, cls = 'pri', extra = '') =>
    `<button class="btn sm ${cls}" data-a="${act}" ${extra} ${ui().sveBusy === act ? 'disabled' : ''}>${ui().sveBusy === act ? 'Working…' : label}</button>`;

  const copyBtn = (txt, label = 'Copy') =>
    `<button class="btn sm ghost" data-a="sveCopy" data-x="${esc(txt)}">${label}</button>`;

  const fmtCell = v => {
    if(v === true) return '<span class="pill ok">Yes</span>';
    if(v === false) return '<span class="pill bad">No</span>';
    if(v === null || v === undefined || v === '') return '<span class="faint">—</span>';
    if(typeof v === 'string' && v.startsWith('data:image/')) return `<img src="${v}" alt="Generated preview" style="max-width:220px;border-radius:10px;border:1px solid var(--line);background:#fff;padding:6px">`;
    if(typeof v === 'string' && /^https?:\/\//i.test(v)) return `<a href="${esc(v)}" target="_blank" rel="noopener noreferrer" class="mono" style="font-size:11.5px">${esc(v)}</a>`;
    if(typeof v === 'string' && (v.includes('\n') || v.length > 140)) return `<pre style="margin:0;white-space:pre-wrap;word-break:break-word;font-family:var(--f-mono);font-size:11.5px;background:var(--soft);padding:10px;border-radius:8px;max-height:280px;overflow:auto">${esc(v)}</pre>`;
    if(Array.isArray(v)){
      if(!v.length) return '<span class="faint">None</span>';
      if(typeof v[0] === 'object' && v[0] !== null){
        const cols = [...new Set(v.flatMap(x => Object.keys(x)))].slice(0, 8);
        return `<div class="tbl"><table><thead><tr>${cols.map(c => `<th>${esc(c.replace(/_/g, ' '))}</th>`).join('')}</tr></thead><tbody>${v.slice(0, 120).map(r => `<tr>${cols.map(c => `<td>${fmtCell(r[c])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
      }
      return `<div class="row" style="gap:4px;flex-wrap:wrap">${v.slice(0, 40).map(x => `<span class="pill">${esc(String(x))}</span>`).join('')}</div>`;
    }
    if(typeof v === 'object'){
      return `<dl style="display:grid;grid-template-columns:160px minmax(0,1fr);gap:6px 12px;margin:0;font-size:12.5px">${Object.entries(v).map(([k, val_]) => `<dt class="faint" style="font-weight:600">${esc(k.replace(/_/g, ' '))}</dt><dd style="margin:0">${fmtCell(val_)}</dd>`).join('')}</dl>`;
    }
    return `<span>${esc(String(v))}</span>`;
  };

  // ---------------- Extend KEY_GROUPS for DataForSEO, Moz, Bing, Copyscape, YouTube, Safe Browsing ----------------
  try{
    if(Array.isArray(KEY_GROUPS)){
      const bl = KEY_GROUPS.find(g => /Backlinks/i.test(g[0]));
      if(bl && !bl[1].some(r => r[0] === 'DATAFORSEO_LOGIN')){
        bl[1].push(
          ['DATAFORSEO_LOGIN', 'DataForSEO login', 'dataforseo', 'user@example.com'],
          ['DATAFORSEO_PASSWORD', 'DataForSEO password', '', ''],
          ['DATAFORSEO_LOCATIONS', 'DataForSEO location codes (e.g. AU=2036,US=2840)', '', 'AU=2036,US=2840,IN=2356,GB=2826']
        );
      }
      const mozRow = bl && bl[1].find(r => r[0] === 'MOZ_ACCESS_ID');
      if(mozRow && !mozRow[2]) mozRow[2] = 'moz';
      const sd = KEY_GROUPS.find(g => /Search data/i.test(g[0]));
      if(sd && !sd[1].some(r => r[0] === 'BING_API_KEY')){
        sd[1].push(
          ['BING_API_KEY', 'Bing Webmaster API key', 'bing', ''],
          ['COPYSCAPE_USER', 'Copyscape username', '', ''],
          ['COPYSCAPE_KEY', 'Copyscape API key', '', '']
        );
      }
      const cms = KEY_GROUPS.find(g => /Website \/ CMS/i.test(g[0]));
      if(cms){
        const wpRow = cms[1].find(r => r[0] === 'WP_URL');
        if(wpRow && !wpRow[2]) wpRow[2] = 'wordpress';
      }
      if(!KEY_GROUPS.some(g => /YouTube/i.test(g[0]))){
        KEY_GROUPS.push(['YouTube & Safety (Optional)', [
          ['SVE_YOUTUBE_API_KEY', 'YouTube Data API v3 key', '', 'AIza…'],
          ['SVE_SAFE_BROWSING_API_KEY', 'Google Safe Browsing API key', '', 'AIza…'],
        ]]);
      }
    }
  }catch(_){}

  // ================================================================ 1) SEO & WEB TOOLBOX (48 TOOLS)
  async function loadToolsCatalog(){
    if(st().toolsCatalog || ui().sveToolsLoading) return;
    ui().sveToolsLoading = true;
    try{
      st().toolsCatalog = await sveApi('/api/sve/tools');
    }catch(e){
      st().toolsErr = e.message;
    }
    ui().sveToolsLoading = false;
    render();
  }

  function renderSerpPreviews(previews){
    if(!Array.isArray(previews) || !previews.length) return '';
    return `<div class="col" style="gap:8px"><b>Search snippet previews</b><div class="grid g2">${previews.map(p =>
      `<div class="card flat col" style="gap:3px;padding:12px">
        <div class="row" style="justify-content:space-between"><span class="pill" style="font-size:10.5px">${esc(p.engine)}</span>${(p.title_truncated || p.description_truncated) ? '<span class="pill warn" style="font-size:10px">Truncated</span>' : '<span class="pill ok" style="font-size:10px">Fits</span>'}</div>
        <div class="mono" style="font-size:11px;color:var(--ok)">${esc(p.url)}</div>
        <div style="color:#1a0dab;font-size:14.5px;font-weight:600">${esc(p.title)}</div>
        <div style="font-size:12px;color:var(--ink2)">${esc(p.description)}</div>
      </div>`).join('')}</div></div>`;
  }

  function vSveTools(){
    loadToolsCatalog();
    const cat = st().toolsCatalog;
    if(!cat) return `${pageHead('SEO & Web Toolbox', '48 live and offline SEO, AEO, Schema, DNS/SSL, URL, Text and YouTube utilities powered by the ASV engine.')}<div class="card">${st().toolsErr ? `<span style="color:var(--bad)">${esc(st().toolsErr)}</span> <button class="btn sm" data-a="sveToolsReload">Retry</button>` : 'Loading 48-tool catalog…'}</div>`;
    const q = (ui().sveToolQ || '').toLowerCase();
    const selCat = ui().sveToolCat || 'All';
    const categories = ['All', ...Object.keys(cat.groups)];
    const allTools = Object.entries(cat.groups).flatMap(([c, list]) => list.map(t => Object.assign({category: c}, t)));
    const filtered = allTools.filter(t => (selCat === 'All' || t.category === selCat) && (!q || t.title.toLowerCase().includes(q) || t.name.toLowerCase().includes(q) || t.category.toLowerCase().includes(q)));
    const activeSlug = ui().sveTool || (filtered[0]?.name || allTools[0]?.name);
    const active = allTools.find(t => t.name === activeSlug) || filtered[0];
    const res = st().toolResults?.[active?.name];
    const vals = (st().toolInputs = st().toolInputs || {})[active?.name] || {};

    return `${pageHead('SEO & Web Toolbox', `${cat.total} deterministic & live-network utilities — Meta/OG/SERP previews, robots.txt, .htaccess, DNS/WHOIS/SSL/DMARC, text diff, QR, JSON Schema & YouTube.`)}
    <div class="card col" style="gap:10px">
      <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">
        <input type="search" data-in="sveToolQ" value="${esc(ui().sveToolQ || '')}" placeholder="Search 48 tools (e.g. redirect, DNS, DMARC, schema, QR, YouTube…)" style="flex:1;min-width:240px">
        <div class="row" style="gap:4px;flex-wrap:wrap">${categories.map(c => `<button class="tab ${selCat === c ? 'on' : ''}" data-a="ui" data-k="sveToolCat" data-x="${esc(c)}">${esc(c)}</button>`).join('')}</div>
      </div>
    </div>
    <div class="grid" style="grid-template-columns:minmax(250px,310px) minmax(0,1fr);align-items:start;gap:14px">
      <div class="card col" style="gap:4px;max-height:660px;overflow:auto;padding:10px">
        ${filtered.map(t => `<button class="navi ${active?.name === t.name ? 'on' : ''}" data-a="sveToolPick" data-x="${esc(t.name)}" style="justify-content:space-between;color:${active?.name === t.name ? 'var(--cobaltDeep)' : 'var(--ink)'};background:${active?.name === t.name ? 'var(--accentSoft)' : 'transparent'}">
          <span style="text-align:left;font-size:12.5px">${esc(t.title)}</span>
          ${t.network ? '<span class="pill acc" style="font-size:10px">live</span>' : ''}
        </button>`).join('') || '<span class="faint" style="padding:10px">No tools match.</span>'}
      </div>
      ${active ? `<div class="col" style="gap:12px">
        <div class="card col" style="gap:10px">
          <div class="row" style="justify-content:space-between;align-items:center">
            <div><span class="faint" style="font-size:11px;text-transform:uppercase;letter-spacing:.06em">${esc(active.category)}${active.network ? ' · live check' : ' · offline utility'}</span><h2 style="margin:2px 0 0">${esc(active.title)}</h2></div>
          </div>
          ${active.fields.map(f => {
            const cur = vals[f.name] ?? (f.name === 'url' && S.project?.domain ? `https://${S.project.domain}/` : f.name === 'domain' && S.project?.domain ? S.project.domain : '');
            if(f.kind === 'textarea') return `<label class="f">${esc(f.label)}<textarea rows="4" id="svet_${esc(f.name)}" style="font-family:var(--f-mono);font-size:12px">${esc(cur)}</textarea></label>`;
            if(f.kind.startsWith('select:')) return `<label class="f">${esc(f.label)}<select id="svet_${esc(f.name)}">${f.kind.slice(7).split(',').map(o => opt(o, o.replace(/_/g, ' '), cur)).join('')}</select></label>`;
            return `<label class="f">${esc(f.label)}<input type="text" id="svet_${esc(f.name)}" value="${esc(cur)}"></label>`;
          }).join('')}
          <div class="row" style="gap:8px">${busyBtn('sveToolRun', 'Run tool', 'pri', `data-x="${esc(active.name)}"`)}</div>
        </div>
        ${res ? `<div class="card col" style="gap:10px">
          <div class="row" style="justify-content:space-between"><b>Result</b>${res.html || res.robots_txt || res.htaccess || res.formatted || res.minified || res.json_schema ? copyBtn(res.html || res.robots_txt || res.htaccess || res.formatted || res.minified || res.json_schema, 'Copy output') : ''}</div>
          ${res.previews ? renderSerpPreviews(res.previews) : ''}
          ${Object.entries(res).filter(([k]) => k !== 'previews').map(([k, v]) => `<div class="col" style="gap:4px"><b style="font-size:12px;text-transform:capitalize">${esc(k.replace(/_/g, ' '))}</b>${fmtCell(v)}</div>`).join('')}
        </div>` : ''}
      </div>` : ''}
    </div>`;
  }

  // ================================================================ 2) FILE STUDIO & OCR
  function vSveFiles(){
    const tab = ui().sveFileTab || 'img';
    const imgRes = st().fileImg;
    const tblRes = st().fileTbl;
    const ocrRes = st().fileOcr;
    return `${pageHead('File Studio & OCR', 'Optimize images (WebP / JPEG / PNG with EXIF stripping), convert CSV ↔ JSON tables, and extract text via local OCR.')}
    <div class="tabs">
      ${[['img', 'Image Optimizer'], ['tbl', 'CSV ↔ JSON Converter'], ['ocr', 'Image OCR']].map(([k, l]) => `<button class="tab ${tab === k ? 'on' : ''}" data-a="ui" data-k="sveFileTab" data-x="${k}">${l}</button>`).join('')}
    </div>
    ${tab === 'img' ? `<div class="card col" style="gap:10px">
      <b>Optimize & resize an image you own</b>
      <span class="faint" style="font-size:12px">Re-encodes to WebP, JPEG or PNG and strips camera/GPS EXIF metadata.</span>
      <div class="fields">
        <label class="f">Format<select id="fimg_fmt">${['webp', 'jpeg', 'png'].map(x => opt(x, x.toUpperCase())).join('')}</select></label>
        <label class="f">Max width (px)<input type="number" id="fimg_w" value="1600"></label>
        <label class="f">Quality (30–95)<input type="number" id="fimg_q" value="82" min="30" max="95"></label>
      </div>
      <div class="row" style="gap:8px"><input type="file" id="fimg_file" accept="image/*">${busyBtn('sveFileImg', 'Optimize image')}</div>
      ${imgRes ? `<div class="grid g3"><div class="card kpi"><span class="l">Original</span><span class="v">${imgRes.summary.original_kb} KB</span><span class="faint">${esc(imgRes.original)}</span></div><div class="card kpi"><span class="l">Optimized</span><span class="v">${imgRes.summary.optimized_kb} KB</span><span class="faint">${esc(imgRes.output)}</span></div><div class="card kpi"><span class="l">Saved</span><span class="v" style="color:var(--ok)">${imgRes.summary.saved_percent}%</span></div></div>
        <div class="row" style="gap:10px;align-items:center"><a class="btn pri sm" href="${imgRes.download}" download="${esc(imgRes.download_name)}">⬇ Download ${esc(imgRes.download_name)}</a><span class="faint" style="font-size:12px">${esc(imgRes.note)}</span></div>
        <img src="${imgRes.download}" alt="Optimized preview" style="max-width:340px;border-radius:10px;border:1px solid var(--line)">` : ''}
    </div>` : ''}
    ${tab === 'tbl' ? `<div class="card col" style="gap:10px">
      <b>Convert CSV ↔ JSON</b>
      <div class="fields"><label class="f">Direction<select id="ftbl_dir">${opt('csv_to_json', 'CSV → JSON')}${opt('json_to_csv', 'JSON → CSV')}</select></label></div>
      <div class="row" style="gap:8px"><input type="file" id="ftbl_file" accept=".csv,.json,.txt">${busyBtn('sveFileTbl', 'Convert file')}</div>
      ${tblRes ? `<div class="row" style="gap:8px"><a class="btn pri sm" href="${tblRes.download}" download="${esc(tblRes.download_name)}">⬇ Download ${esc(tblRes.download_name)}</a><span class="faint" style="font-size:12px">${tblRes.summary.rows} rows</span></div>${fmtCell(tblRes.preview)}` : ''}
    </div>` : ''}
    ${tab === 'ocr' ? `<div class="card col" style="gap:10px">
      <b>Extract text from an image (Tesseract OCR)</b>
      <div class="fields"><label class="f">OCR Language code<input type="text" id="focr_lang" value="eng" placeholder="eng or eng+fra"></label></div>
      <div class="row" style="gap:8px"><input type="file" id="focr_file" accept="image/*">${busyBtn('sveFileOcr', 'Run OCR')}</div>
      ${ocrRes ? `<span class="faint" style="font-size:12px">${ocrRes.summary.words} words · ${ocrRes.summary.characters} characters</span><pre style="white-space:pre-wrap;background:var(--soft);padding:12px;border-radius:8px;font-family:var(--f-mono);font-size:12px">${esc(ocrRes.text)}</pre>` : ''}
    </div>` : ''}`;
  }

  // ================================================================ 3) CMS & SITE MIGRATION
  function vSveMigration(){
    const tab = ui().sveMigTab || 'bulk';
    const prev = st().cmsPreview;
    const exp = st().cmsExport;
    const snaps = st().wpSnapshots || [];
    const mig = st().migPlan;
    const ver = st().migVerify;

    return `${pageHead('CMS Bulk Rules & Site Migration', 'Preview bulk metadata templates, export Shopify / Webflow / PrestaShop / Custom PHP files, publish to WordPress with snapshot rollback, and plan/verify URL migrations.')}
    <div class="tabs">
      ${[['bulk', 'Bulk Metadata & Multi-CMS Export'], ['wp', 'WordPress Canary & Rollback'], ['mig', 'Site Migration Planner & Verifier']].map(([k, l]) => `<button class="tab ${tab === k ? 'on' : ''}" data-a="ui" data-k="sveMigTab" data-x="${k}">${l}</button>`).join('')}
    </div>
    ${tab === 'bulk' ? `<div class="card col" style="gap:10px">
      <b>Bulk title, description & slug rules</b>
      <div class="fields">
        <label class="f">Field<select id="cms_field">${['seo_title', 'seo_description', 'slug'].map(x => opt(x, x, ui().cmsField || 'seo_title')).join('')}</select></label>
        <label class="f">Template<input type="text" id="cms_tpl" value="${esc(ui().cmsTpl || '{title} | {site_name}')}"></label>
        <label class="f">Preserve existing?<select id="cms_keep">${opt('yes', 'Yes — skip pages that already have a value')}${opt('no', 'No — overwrite')}</select></label>
      </div>
      <label class="f">Target platform export<select id="cms_plat">${[['shopify', 'Shopify Product CSV'], ['webflow', 'Webflow CMS CSV'], ['prestashop', 'PrestaShop CSV'], ['custom_php', 'Custom PHP (seo-overrides.php)']].map(([k, l]) => opt(k, l)).join('')}</select></label>
      <div class="row" style="gap:8px;flex-wrap:wrap">
        ${busyBtn('sveCmsPreview', `Preview across ${(S.pages || []).length} project pages`)}
        ${prev ? busyBtn('sveCmsExport', 'Build platform export file', 'ok') : ''}
      </div>
      ${prev ? `<div class="grid g4">${Object.entries(prev.summary).map(([k, v]) => `<div class="card kpi"><span class="l">${esc(k.replace(/_/g, ' '))}</span><span class="v">${v}</span></div>`).join('')}</div>
        <span class="faint mono" style="font-size:11px">Preview digest: ${esc(prev.preview_digest.slice(0, 24))}…</span>
        <div class="tbl" style="max-height:320px;overflow:auto"><table><thead><tr><th>Page</th><th>Current</th><th>Proposed</th><th>Action</th></tr></thead><tbody>${prev.rows.slice(0, 80).map(r => `<tr><td class="mono">${esc(r.url || r.handle || r.id)}</td><td>${esc(r.current || '—')}</td><td><b>${esc(r.proposed || '—')}</b></td><td>${pill(r.action, r.action === 'change' ? 'ok' : '')}</td></tr>`).join('')}</tbody></table></div>` : ''}
      ${exp ? `<div class="card flat col" style="gap:6px"><div class="row" style="justify-content:space-between"><b>${esc(exp.filename)}</b><span class="row" style="gap:6px">${copyBtn(exp.content)}<button class="btn sm pri" data-a="sveCmsDl">⬇ Download</button></span></div><pre style="max-height:220px;overflow:auto;font-family:var(--f-mono);font-size:11.5px;margin:0">${esc(exp.content.slice(0, 8000))}</pre></div>` : ''}
    </div>` : ''}
    ${tab === 'wp' ? `<div class="col" style="gap:12px">
      <div class="card col" style="gap:10px">
        <b>Governed WordPress update with snapshot & read-back verification</b>
        <span class="faint" style="font-size:12px">Snapshots current title & Yoast/RankMath meta before writing, then verifies live read-back. Requires WP_URL, WP_USER & WP_APP_PASSWORD in API Keys.</span>
        <div class="fields">
          <label class="f">Resource<select id="wp_rt">${opt('posts', 'Post')}${opt('pages', 'Page')}${opt('products', 'WooCommerce Product')}</select></label>
          <label class="f">WordPress ID<input type="number" id="wp_id" placeholder="e.g. 42"></label>
          <label class="f">New Title (optional)<input type="text" id="wp_title"></label>
          <label class="f">New SEO Title<input type="text" id="wp_mtitle"></label>
          <label class="f">New Meta Description<input type="text" id="wp_mdesc"></label>
        </div>
        <div class="row" style="gap:8px">${busyBtn('sveWpPublish', 'Snapshot & Publish to WordPress')}${busyBtn('sveWpSnaps', 'Refresh snapshots', 'ghost')}</div>
      </div>
      <div class="card col" style="gap:8px"><b>Snapshots & 1-click Rollback (${snaps.length})</b>
        <div class="tbl"><table><thead><tr><th>Snapshot</th><th>When</th><th>Resource</th><th>Verified</th><th>Status</th><th></th></tr></thead><tbody>${snaps.map(s => `<tr><td class="mono">${esc(s.id)}</td><td>${fmtT(s.at)}</td><td>${esc(s.resource_type)} #${s.resource_id}</td><td>${s.verified ? pill('Verified', 'ok') : pill('Check', 'warn')}</td><td>${s.rolled_back_at ? pill('Rolled back', 'warn') : pill('Live', 'ok')}</td><td>${s.rolled_back_at ? '' : busyBtn('sveWpRollback', 'Rollback', 'bad', `data-x="${esc(s.id)}"`)}</td></tr>`).join('') || '<tr><td colspan="6" class="faint">No WordPress snapshots yet.</td></tr>'}</tbody></table></div>
      </div>
    </div>` : ''}
    ${tab === 'mig' ? `<div class="col" style="gap:12px">
      <div class="card col" style="gap:10px">
        <b>Plan URL migration & generate 301 redirects</b>
        <div class="grid g2">
          <label class="f">Old URLs (one per line, optional " | Title")<textarea id="mig_old" rows="6" class="mono">${esc(ui().migOld || (S.pages || []).map(p => `${p.full || ('https://' + (S.project?.domain || 'example.com') + p.url)}${p.title ? ' | ' + p.title : ''}`).join('\n'))}</textarea></label>
          <label class="f">New URLs (one per line, optional " | Title")<textarea id="mig_new" rows="6" class="mono" placeholder="https://newdomain.com/services/&#10;https://newdomain.com/about/">${esc(ui().migNew || '')}</textarea></label>
        </div>
        <div class="row" style="gap:8px">${busyBtn('sveMigPlan', 'Match URLs & Generate 301 Rules')}${mig?.redirects?.length ? busyBtn('sveMigVerify', 'Verify live redirects', 'ok') : ''}</div>
        ${mig ? `<div class="grid g4">
          <div class="card kpi"><span class="l">Matched redirects</span><span class="v">${mig.redirects.length}</span></div>
          <div class="card kpi"><span class="l">Unmatched</span><span class="v" style="color:${mig.unmatched.length ? 'var(--bad)' : 'var(--ok)'}">${mig.unmatched.length}</span></div>
          <div class="card kpi"><span class="l">Chains</span><span class="v">${mig.chains.length}</span></div>
          <div class="card kpi"><span class="l">Config rules</span><span class="v">${mig.config_redirects}</span></div>
        </div>
        <div class="tbl" style="max-height:280px;overflow:auto"><table><thead><tr><th>Old URL</th><th>New URL</th><th>Method</th><th>Confidence</th></tr></thead><tbody>${mig.redirects.map(r => `<tr><td class="mono">${esc(r.old)}</td><td class="mono">${esc(r.new)}</td><td>${esc(r.method)}</td><td>${pill(Math.round((r.confidence || 0) * 100) + '%', r.confidence >= 0.9 ? 'ok' : 'warn')}</td></tr>`).join('')}</tbody></table></div>
        <div class="grid g2">
          <div class="card flat col" style="gap:4px"><div class="row" style="justify-content:space-between"><b>.htaccess 301 rules</b>${copyBtn(mig.htaccess)}</div><pre style="font-size:11px;margin:0;max-height:180px;overflow:auto">${esc(mig.htaccess || '# none')}</pre></div>
          <div class="card flat col" style="gap:4px"><div class="row" style="justify-content:space-between"><b>nginx 301 rules</b>${copyBtn(mig.nginx)}</div><pre style="font-size:11px;margin:0;max-height:180px;overflow:auto">${esc(mig.nginx || '# none')}</pre></div>
        </div>` : ''}
        ${ver ? `<div class="card flat col" style="gap:6px"><b>Live Verification: ${ver.passed}/${ver.checked} passed</b>
          <div class="tbl"><table><thead><tr><th>Old</th><th>Final</th><th>Status</th><th>Passed</th></tr></thead><tbody>${ver.results.map(r => `<tr><td class="mono">${esc(r.old)}</td><td class="mono">${esc(r.final)}</td><td>${r.status ?? '—'}</td><td>${r.passed ? pill('Pass', 'ok') : pill('Check', 'bad')}</td></tr>`).join('')}</tbody></table></div>
        </div>` : ''}
      </div>
    </div>` : ''}`;
  }

  // ================================================================ 4) BRAND FACTS & CONTENT GUARD
  async function loadFacts(){
    if(st().factsLoaded || ui().sveFactsLoading) return;
    ui().sveFactsLoading = true;
    try{
      const j = await sveApi('/api/sve/brand-facts');
      st().brandFacts = j.facts || [];
      st().prohibitedClaims = j.prohibited || [];
      st().factsLoaded = true;
    }catch(_){ ui().sveFactsLoading = false; return; } // no re-render on failure: render→load→fail→render looped until the tab crashed
    ui().sveFactsLoading = false;
    render();
  }

  function vSveFacts(){
    loadFacts();
    const tab = ui().sveFactTab || 'facts';
    const facts = st().brandFacts || [];
    const proh = st().prohibitedClaims || [];
    const valRes = st().contentValidation;
    const today = new Date().toISOString().slice(0, 10);

    return `${pageHead('Brand Facts & Content Guard', 'Versioned, source-backed brand facts with owners & validity windows, prohibited claims, and draft validation with revision diffing.')}
    <div class="tabs">
      ${[['facts', `Approved Facts (${facts.length})`], ['proh', `Prohibited Claims (${proh.length})`], ['guard', 'Draft Validator & Diff']].map(([k, l]) => `<button class="tab ${tab === k ? 'on' : ''}" data-a="ui" data-k="sveFactTab" data-x="${k}">${l}</button>`).join('')}
    </div>
    ${tab === 'facts' ? `<div class="col" style="gap:12px">
      <div class="card col" style="gap:8px"><b>Add source-backed brand fact</b>
        <div class="fields">
          <label class="f">Claim / fact<input type="text" id="bf_claim" placeholder="e.g. Clinic established in 2012 with 4 NABH-certified specialists"></label>
          <label class="f">Source URL or document<input type="text" id="bf_src" placeholder="https://example.com/about"></label>
          <label class="f">Owner<input type="text" id="bf_own" value="Content Lead"></label>
          <label class="f">Valid until<input type="date" id="bf_exp"></label>
        </div>
        <div>${busyBtn('sveFactAdd', 'Save approved fact')}</div>
      </div>
      <div class="tbl"><table><thead><tr><th>Fact</th><th>Source</th><th>Owner</th><th>Valid until</th><th></th></tr></thead><tbody>${facts.map(f => {
        const exp = f.valid_until && f.valid_until < today;
        return `<tr><td>${esc(f.claim)}</td><td class="mono" style="font-size:11.5px">${esc(f.source_url)}</td><td>${esc(f.owner)}</td><td>${f.valid_until ? (exp ? pill('Expired ' + f.valid_until, 'bad') : pill(f.valid_until, 'ok')) : '<span class="faint">No expiry</span>'}</td><td><button class="btn sm ghost" data-a="sveFactDel" data-x="${esc(f.id)}">✕</button></td></tr>`;
      }).join('') || '<tr><td colspan="5" class="faint">No approved facts recorded yet.</td></tr>'}</tbody></table></div>
    </div>` : ''}
    ${tab === 'proh' ? `<div class="col" style="gap:12px">
      <div class="card col" style="gap:8px"><b>Add prohibited claim</b>
        <div class="fields">
          <label class="f">Prohibited phrase<input type="text" id="pc_phrase" placeholder="e.g. 100% painless guaranteed"></label>
          <label class="f">Compliance / editorial reason<input type="text" id="pc_reason" placeholder="Medical advertising regulation"></label>
        </div>
        <div>${busyBtn('sveProhAdd', 'Add prohibited claim')}</div>
      </div>
      <div class="tbl"><table><thead><tr><th>Prohibited phrase</th><th>Reason</th><th></th></tr></thead><tbody>${proh.map(p => `<tr><td><span class="pill bad">${esc(p.phrase)}</span></td><td>${esc(p.reason || '—')}</td><td><button class="btn sm ghost" data-a="sveFactDel" data-x="${esc(p.id)}">✕</button></td></tr>`).join('') || '<tr><td colspan="3" class="faint">None configured.</td></tr>'}</tbody></table></div>
    </div>` : ''}
    ${tab === 'guard' ? `<div class="card col" style="gap:10px">
      <b>Validate draft against Brand Facts & Prohibited Claims + Revision Diff</b>
      <div class="grid g2">
        <label class="f">Previous revision (optional, for diff)<textarea id="cg_prev" rows="7"></textarea></label>
        <label class="f">Current draft<textarea id="cg_cur" rows="7" placeholder="Paste article or landing page copy to validate…"></textarea></label>
      </div>
      <div>${busyBtn('sveDraftValidate', 'Validate draft & diff')}</div>
      ${valRes ? `<div class="grid g4">
        <div class="card kpi"><span class="l">Status</span><span class="v" style="color:${valRes.passed ? 'var(--ok)' : 'var(--bad)'}">${valRes.passed ? 'Pass' : 'Flagged'}</span></div>
        <div class="card kpi"><span class="l">Words</span><span class="v">${valRes.word_stats?.words ?? 0}</span></div>
        <div class="card kpi"><span class="l">Prohibited hits</span><span class="v" style="color:${valRes.prohibited_hits.length ? 'var(--bad)' : 'var(--ok)'}">${valRes.prohibited_hits.length}</span></div>
        <div class="card kpi"><span class="l">Facts referenced</span><span class="v">${valRes.matched_facts.length}</span></div>
      </div>
      ${valRes.prohibited_hits.length ? `<div class="note" style="border-color:var(--bad)"><b>Prohibited phrases found:</b> ${valRes.prohibited_hits.map(x => esc(x.phrase)).join(', ')}</div>` : ''}
      ${valRes.diff ? `<div class="col" style="gap:4px"><b>Revision diff</b><pre style="background:var(--soft);padding:10px;border-radius:8px;font-size:11.5px;max-height:240px;overflow:auto">${esc(valRes.diff)}</pre></div>` : ''}` : ''}
    </div>` : ''}`;
  }

  // ================================================================ 5) ALERT CHANNELS
  async function loadChannels(){
    if(st().channelsLoaded || ui().sveChLoading) return;
    ui().sveChLoading = true;
    try{
      const j = await sveApi('/api/sve/channels');
      st().channels = j.channels || [];
      st().deliveries = j.deliveries || [];
      st().channelEvents = j.events || [];
      st().channelsLoaded = true;
    }catch(_){ ui().sveChLoading = false; return; } // no re-render on failure: render→load→fail→render looped until the tab crashed
    ui().sveChLoading = false;
    render();
  }

  function vSveAlerts(){
    loadChannels();
    const kinds = ['slack', 'teams', 'discord', 'google_chat', 'telegram', 'webhook', 'email', 'twilio_sms', 'twilio_whatsapp'];
    const kind = ui().chKind || 'slack';
    const channels = st().channels || [];
    const deliveries = st().deliveries || [];

    return `${pageHead('Alert Channels & Outbox', 'Route crawl regressions, approval requests, AI collection failures and budget alerts to Slack, Teams, Discord, Google Chat, Telegram, Email, Webhook, SMS or WhatsApp.')}
    <div class="card col" style="gap:10px">
      <b>Add alert channel</b>
      <div class="fields">
        <label class="f">Channel<select data-ch="ui" data-k="chKind" id="ch_kind">${kinds.map(k => opt(k, k.replace(/_/g, ' '), kind)).join('')}</select></label>
        <label class="f">Name<input type="text" id="ch_name" placeholder="e.g. #seo-ops"></label>
        <label class="f">${kind === 'telegram' ? 'Bot token' : kind === 'webhook' ? 'HMAC signing secret (16+ chars)' : kind.startsWith('twilio') ? 'Twilio Auth Token' : kind === 'email' ? 'Secret (unused)' : 'Incoming Webhook URL'}<input type="password" id="ch_sec" autocomplete="off"></label>
        ${kind === 'telegram' ? `<label class="f">Chat ID<input type="text" id="ch_chat" placeholder="-100… or @channel"></label>` : ''}
        ${kind === 'webhook' ? `<label class="f">HTTPS Endpoint<input type="url" id="ch_ep" placeholder="https://example.com/hook"></label>` : ''}
        ${kind === 'email' ? `<label class="f">Recipients (comma separated)<input type="text" id="ch_rec" placeholder="ops@agency.com"></label>` : ''}
        ${kind.startsWith('twilio') ? `<label class="f">Account SID<input type="text" id="ch_sid" placeholder="AC…"></label><label class="f">From number<input type="text" id="ch_from" placeholder="+14155550100"></label><label class="f">To number<input type="text" id="ch_to" placeholder="+14155550199"></label>` : ''}
      </div>
      <div>${busyBtn('sveChannelAdd', 'Save alert channel')}</div>
    </div>
    <div class="card col" style="gap:8px"><b>Configured channels (${channels.length})</b>
      <div class="tbl"><table><thead><tr><th>Name</th><th>Kind</th><th>Events</th><th>Status</th><th></th></tr></thead><tbody>${channels.map(c => `<tr><td><b>${esc(c.name)}</b></td><td>${pill(c.kind)}</td><td style="font-size:11.5px">${esc((c.events || []).join(', '))}</td><td>${pill(c.last_status || 'ready', c.last_status === 'delivered' ? 'ok' : c.last_status === 'failed' ? 'bad' : '')}</td><td class="row" style="gap:4px">${busyBtn('sveChannelTest', 'Test', 'sm', `data-x="${esc(c.id)}"`)}<button class="btn sm ghost" data-a="sveChannelDel" data-x="${esc(c.id)}">✕</button></td></tr>`).join('') || '<tr><td colspan="5" class="faint">No channels added yet.</td></tr>'}</tbody></table></div>
    </div>
    <div class="card col" style="gap:8px"><b>Delivery receipts (${deliveries.length})</b>
      <div class="tbl"><table><thead><tr><th>When</th><th>Channel</th><th>State</th><th>Detail</th></tr></thead><tbody>${deliveries.slice(0, 30).map(d => `<tr><td class="mono">${fmtT(d.at)}</td><td>${esc(d.kind)}</td><td>${pill(d.state, d.state === 'delivered' ? 'ok' : d.state === 'failed' ? 'bad' : 'warn')}</td><td style="font-size:11.5px">${esc(typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail))}</td></tr>`).join('') || '<tr><td colspan="4" class="faint">No deliveries yet.</td></tr>'}</tbody></table></div>
    </div>`;
  }

  // ================================================================ 6) LEADS, DIRECTORY & SOCIAL TIMELINE
  async function loadLeadsBundle(){
    if(st().leadsLoaded || ui().sveLeadsLoading) return;
    ui().sveLeadsLoading = true;
    try{
      const [l, d, f] = await Promise.all([sveApi('/api/sve/leads'), sveApi('/api/sve/directory'), sveApi('/api/sve/social-feeds')]);
      st().leads = l.leads || [];
      st().leadPolicy = l.policy || {};
      st().dirMine = d.mine || {};
      st().socialFeeds = f.feeds || [];
      st().leadsLoaded = true;
    }catch(_){ ui().sveLeadsLoading = false; return; } // no re-render on failure: render→load→fail→render looped until the tab crashed
    ui().sveLeadsLoading = false;
    render();
  }

  function vSveLeads(){
    loadLeadsBundle();
    const tab = ui().sveLeadTab || 'leads';
    const leads = st().leads || [];
    const dir = st().dirMine || {};
    const feeds = st().socialFeeds || [];
    const faUrl = `${beUrl()}/free-audit/${encodeURIComponent(ROOT?.cur?.p || 'default')}`;
    const dirUrl = `${beUrl()}/directory`;

    return `${pageHead('Leads, Directory & Social Feeds', 'Public consent-based free-audit lead capture, CRM routing & suppression, opt-in public agency directory, and authorized RSS/Atom/JSON social embeds.')}
    <div class="tabs">
      ${[['leads', `Lead Capture & CRM (${leads.length})`], ['dir', 'Public Directory'], ['feeds', `Social Timeline Embeds (${feeds.length})`]].map(([k, l]) => `<button class="tab ${tab === k ? 'on' : ''}" data-a="ui" data-k="sveLeadTab" data-x="${k}">${l}</button>`).join('')}
    </div>
    ${tab === 'leads' ? `<div class="col" style="gap:12px">
      <div class="card row" style="justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
        <div><b>Public Free-Audit Lead Page</b><div class="mono faint" style="font-size:11.5px">${esc(faUrl)}</div></div>
        <div class="row" style="gap:6px">${copyBtn(faUrl, 'Copy URL')}<a class="btn sm pri" href="${esc(faUrl)}" target="_blank" rel="noopener">Open page ↗</a>${busyBtn('sveLeadsReload', 'Refresh', 'ghost')}</div>
      </div>
      <div class="tbl"><table><thead><tr><th>Lead</th><th>Website</th><th>Score</th><th>Consent</th><th>CRM status</th><th></th></tr></thead><tbody>${leads.map(l => `<tr><td><b>${esc(l.name)}</b><div class="faint" style="font-size:11.5px">${esc(l.email)}</div></td><td class="mono">${esc(l.website)}</td><td><b>${l.score}</b></td><td class="mono" style="font-size:11px">${fmtT(l.consent_at)}</td><td>${l.suppressed ? pill('Suppressed', 'bad') : pill(l.crm_status, l.crm_status === 'queued_for_crm' ? 'ok' : '')}</td><td class="row" style="gap:4px">${!l.suppressed && l.crm_status !== 'queued_for_crm' ? busyBtn('sveLeadRoute', 'Route to CRM', 'pri', `data-x="${esc(l.id)}"`) : ''}${!l.suppressed ? busyBtn('sveLeadSuppress', 'Suppress', 'ghost', `data-x="${esc(l.id)}"`) : ''}</td></tr>`).join('') || '<tr><td colspan="6" class="faint">No leads captured yet. Share the Free Audit page above.</td></tr>'}</tbody></table></div>
    </div>` : ''}
    ${tab === 'leads' ? `<div class="card col" style="gap:8px"><b>Lead policy</b>
      <label class="row" style="gap:6px;align-items:center"><input type="checkbox" id="lp_cap" ${st().leadPolicy?.capture_enabled !== false ? 'checked' : ''}> Capture leads from the public free-audit page</label>
      <label class="row" style="gap:6px;align-items:center"><input type="checkbox" id="lp_con" ${st().leadPolicy?.require_consent !== false ? 'checked' : ''}> Require consent before storing a lead</label>
      <label class="col" style="gap:3px;font-size:12.5px">CRM webhook URL (leads are sent here when routed)<input type="url" id="lp_hook" value="${esc(st().leadPolicy?.webhook_url || '')}" placeholder="https://hooks.example.com/…"></label>
      <div>${st().leadsLoaded ? busyBtn('sveLeadPolicy', 'Save lead policy', '') : '<span class="faint" style="font-size:12px">Loading the saved policy…</span>'}</div></div>` : ''}
    ${tab === 'dir' ? `<div class="card col" style="gap:10px">
      <div class="row" style="justify-content:space-between"><b>Opt-in Public Partner Directory</b><a class="btn sm" href="${esc(dirUrl)}" target="_blank" rel="noopener">View public directory ↗</a></div>
      <div class="fields">
        <label class="f">Publicly listed?<select id="dir_listed">${opt('yes', 'Yes — list in directory', dir.listed ? 'yes' : 'no')}${opt('no', 'No — private', dir.listed ? 'yes' : 'no')}</select></label>
        <label class="f">Agency / Brand name<input type="text" id="dir_name" value="${esc(dir.name || curAgency()?.name || '')}"></label>
        <label class="f">Profile slug<input type="text" id="dir_slug" value="${esc(dir.slug || '')}" placeholder="my-agency"></label>
        <label class="f">Headline<input type="text" id="dir_head" value="${esc(dir.headline || '')}" placeholder="Evidence-backed SEO & AI Visibility"></label>
        <label class="f">Services<input type="text" id="dir_svc" value="${esc(dir.services || 'Technical SEO, AI Visibility, Content')}"></label>
        <label class="f">Regions served<input type="text" id="dir_reg" value="${esc(dir.regions || 'Global')}"></label>
        <label class="f">Website<input type="url" id="dir_web" value="${esc(dir.website || '')}"></label>
      </div>
      <div>${busyBtn('sveDirSave', 'Save directory listing')}</div>
    </div>` : ''}
    ${tab === 'feeds' ? `<div class="col" style="gap:12px">
      <div class="card col" style="gap:8px"><b>Import authorized RSS / Atom / JSON Feed</b>
        <div class="fields">
          <label class="f">Timeline name<input type="text" id="sf_name" placeholder="Company News"></label>
          <label class="f">HTTPS Feed URL<input type="url" id="sf_url" placeholder="https://example.com/feed.xml"></label>
          <label class="f">Include keywords (optional)<input type="text" id="sf_inc" placeholder="seo, release"></label>
          <label class="f">Exclude keywords (optional)<input type="text" id="sf_exc"></label>
        </div>
        <label class="f">Authorization statement<input type="text" id="sf_auth" value="Owned company feed; marketing lead approved display"></label>
        <label class="row" style="gap:6px"><input type="checkbox" id="sf_ok" checked> I own or am licensed to display this feed</label>
        <div>${busyBtn('sveFeedAdd', 'Import & generate embed')}</div>
      </div>
      ${feeds.map(f => `<div class="card col" style="gap:6px">
        <div class="row" style="justify-content:space-between"><b>${esc(f.name)}</b><div class="row" style="gap:6px">${copyBtn(`<iframe src="${beUrl()}/embed/feed/${f.id}" style="width:100%;height:420px;border:0"></iframe>`, 'Copy embed code')}<a class="btn sm" href="${beUrl()}/embed/feed/${f.id}" target="_blank" rel="noopener">Preview ↗</a><button class="btn sm ghost" data-a="sveFeedDel" data-x="${esc(f.id)}">✕</button></div></div>
        <span class="faint" style="font-size:12px">${esc(f.feed_url)} · ${f.items.length} items cached</span>
      </div>`).join('')}
    </div>` : ''}`;
  }

  // ================================================================ 7) GOVERNANCE, VERIFICATION, SECURITY, i18n/RTL & PWA
  async function loadGovBundle(){
    if(st().govLoaded || ui().sveGovLoading) return;
    ui().sveGovLoading = true;
    try{
      const dom = S.project?.domain || 'example.com';
      const [ver, p, k, al, mf] = await Promise.all([
        sveApi('/api/sve/verify-site?domain=' + encodeURIComponent(dom)).catch(() => null),
        sveApi('/api/sve/pauses'),
        sveApi('/api/sve/workspace-keys'),
        sveApi('/api/sve/audit-log'),
        sveApi('/api/sve/mfa/status'),
      ]);
      st().siteVer = ver;
      st().pauses = p;
      st().wsKeys = k.keys || [];
      st().auditLog = al;
      st().mfaStatus = mf;
      st().govLoaded = true;
    }catch(_){ ui().sveGovLoading = false; return; } // no re-render on failure: render→load→fail→render looped until the tab crashed
    ui().sveGovLoading = false;
    render();
  }

  function vSveGov(){
    loadGovBundle();
    const ver = st().siteVer;
    const pauses = st().pauses || {};
    const keys = st().wsKeys || [];
    const audit = st().auditLog || {verification: {valid: true, checked: 0}, events: []};
    const mfa = st().mfaStatus || {};
    const mfaSetup = st().mfaSetup;
    const lang = ui().sveLang || 'en';

    return `${pageHead('Governance, Security & Portability', 'Site ownership verification, emergency pause controls, scoped REST API keys, tamper-evident SHA-256 audit log, TOTP MFA, PWA, i18n/RTL and data export.')}
    <div class="grid g2">
      <div class="card col" style="gap:8px">
        <div class="row" style="justify-content:space-between"><b>Site Ownership Verification</b>${ver?.verified ? pill('Verified (' + ver.record?.method + ')', 'ok') : pill('Unverified', 'warn')}</div>
        ${ver ? `<span class="faint" style="font-size:12px">Authorized scope: ${esc((ver.scope_hosts || []).join(', '))}</span>
          <div class="col" style="gap:4px;font-size:12px">
            <div><b>Meta tag:</b> <code>${esc(ver.methods.meta)}</code></div>
            <div><b>File:</b> <code>${esc(ver.methods.file.url)}</code> containing <code>${esc(ver.methods.file.content)}</code></div>
            <div><b>DNS TXT:</b> <code>${esc(ver.methods.dns_txt.record)}</code></div>
          </div>
          <div class="row" style="gap:6px;flex-wrap:wrap">${busyBtn('sveVerifySite', 'Verify Meta', 'pri', 'data-x="meta"')}${busyBtn('sveVerifySite', 'Verify File', 'sm', 'data-x="file"')}${busyBtn('sveVerifySite', 'Verify DNS TXT', 'sm', 'data-x="dns_txt"')}</div>` : '<span class="faint">Add a project domain first.</span>'}
      </div>
      <div class="card col" style="gap:8px">
        <b>Emergency Pause Controls</b>
        <span class="faint" style="font-size:12px">Immediately halt automated crawls, CMS publishing or AI runs for this workspace.</span>
        <label class="row" style="gap:6px"><input type="checkbox" id="pz_crawl" ${pauses.crawls ? 'checked' : ''}> Pause crawls</label>
        <label class="row" style="gap:6px"><input type="checkbox" id="pz_pub" ${pauses.publishing ? 'checked' : ''}> Pause CMS publishing</label>
        <label class="row" style="gap:6px"><input type="checkbox" id="pz_ai" ${pauses.ai_runs ? 'checked' : ''}> Pause AI engine runs</label>
        <input type="text" id="pz_reason" value="${esc(pauses.reason || '')}" placeholder="Reason for pause (recorded in audit log)">
        <div>${busyBtn('svePausesSave', 'Save pause state')}</div>
      </div>
    </div>
    <div class="grid g2" style="margin-top:12px">
      <div class="card col" style="gap:8px">
        <b>Workspace REST API Keys</b>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <input type="text" id="wak_name" placeholder="Key name (e.g. BI Export)" style="flex:1">
          <select id="wak_scope">${opt('read', 'Read')}${opt('write', 'Write')}</select>
          ${busyBtn('sveWsKeyCreate', 'Create key')}
        </div>
        ${st().newWsKey ? `<div class="note"><b>Copy now (shown once):</b> <code>${esc(st().newWsKey)}</code> ${copyBtn(st().newWsKey)}</div>` : ''}
        <div class="tbl"><table><thead><tr><th>Name</th><th>Prefix</th><th>Scope</th><th>Status</th><th></th></tr></thead><tbody>${keys.map(k => `<tr><td>${esc(k.name)}</td><td class="mono">${esc(k.prefix)}</td><td>${pill(k.scope)}</td><td>${k.revoked_at ? pill('Revoked', 'bad') : pill('Active', 'ok')}</td><td>${k.revoked_at ? '' : `<button class="btn sm ghost" data-a="sveWsKeyRevoke" data-x="${esc(k.id)}">Revoke</button>`}</td></tr>`).join('') || '<tr><td colspan="5" class="faint">No keys created yet.</td></tr>'}</tbody></table></div>
      </div>
      <div class="card col" style="gap:8px">
        <div class="row" style="justify-content:space-between"><b>TOTP MFA, PWA & Locale (RTL)</b>${mfa.enabled ? pill('MFA Enabled', 'ok') : pill('MFA Off', 'warn')}</div>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          ${busyBtn('sveMfaStart', mfa.enabled ? 'Rotate TOTP secret' : 'Enable TOTP MFA')}
          <span class="pill ${mfa.vapid_configured ? 'ok' : ''}">${mfa.vapid_configured ? 'Browser Push Ready' : 'Push: awaiting VAPID'}</span>
        </div>
        ${mfaSetup ? `<div class="row" style="gap:10px;align-items:center"><img src="${mfaSetup.qr_svg}" alt="TOTP QR" style="width:120px;height:120px;border-radius:8px;border:1px solid var(--line)"><div class="col" style="gap:6px"><span class="mono" style="font-size:11.5px">Secret: ${esc(mfaSetup.secret)}</span><div class="row" style="gap:6px"><input type="text" id="mfa_code" placeholder="6-digit code" style="width:120px">${busyBtn('sveMfaVerify', 'Verify code')}</div></div></div>` : ''}
        <div class="row" style="gap:8px;align-items:center;margin-top:4px">
          <label class="row" style="gap:6px">Language & layout <select data-ch="sveLang">${[['en', 'English (LTR)'], ['es', 'Español (LTR)'], ['fr', 'Français (LTR)'], ['ar', 'العربية (RTL)']].map(([c, l]) => opt(c, l, lang)).join('')}</select></label>
          ${busyBtn('sveExportJson', '⬇ Export Workspace JSON', '')}
        </div>
      </div>
    </div>
    <div class="card col" style="gap:8px;margin-top:12px">
      <div class="row" style="justify-content:space-between"><b>Tamper-Evident SHA-256 Audit Chain</b>${audit.verification?.valid ? pill(`Verified · ${audit.verification.checked} event(s)`, 'ok') : pill('Chain mismatch', 'bad')}</div>
      <div class="tbl" style="max-height:260px;overflow:auto"><table><thead><tr><th>#</th><th>When</th><th>Action</th><th>Detail</th><th>Hash</th></tr></thead><tbody>${(audit.events || []).map(e => `<tr><td>${e.seq}</td><td class="mono">${fmtT(e.at)}</td><td><b>${esc(e.action)}</b></td><td style="font-size:11.5px">${esc(JSON.stringify(e.detail))}</td><td class="mono" style="font-size:10.5px">${esc((e.hash || '').slice(0, 14))}…</td></tr>`).join('') || '<tr><td colspan="5" class="faint">No audit events recorded yet.</td></tr>'}</tbody></table></div>
    </div>`;
  }

  // ================================================================ ENHANCEMENTS TO EXISTING GENQ VIEWS

  // VIEWS (and the module frames) captured the original view functions before this file loaded; remember them so the
  // enhanced versions below can be routed in afterwards.
  const ENH = ['vAiVis', 'vMaster', 'vReports', 'vApiKeys', 'vBacklinks', 'vKwi', 'vGmb'];
  const viewFn = n => { try{ return eval(n); }catch(_){ return null; } };
  const ENH_ORIG = Object.fromEntries(ENH.map(n => [n, viewFn(n)]));
  // A) AI Visibility: Sentiment/Recommendation, Citation URL Verification, GA4 AI Referrals
  if(typeof vAiVis === 'function'){
    const _origAiVis = vAiVis;
    vAiVis = function(){
      const baseHtml = _origAiVis.apply(this, arguments);
      if(!S.project?.domain) return baseHtml;
      const run = (typeof aiv === 'function' ? aiv().runs?.[0] : null);
      const sent = st().aiAssess;
      const cit = st().aiCitations;
      const refs = st().aiReferrals;
      const planned = (typeof aiv === 'function' ? aiv().prompts.filter(p => p.active).length * Math.max(1, aiv().settings.providers.filter(p => p !== 'claudeweb').length) : 0);
      const completed = run?.stats?.answers || 0;
      const strip = `<div class="card col" style="gap:10px;margin-top:12px;border-left:4px solid var(--cobalt)">
        <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
          <div><b>ASV AI Evidence & Referral Intelligence</b><div class="faint" style="font-size:12px">Planned vs completed observation coverage (${completed}/${planned}), lexical sentiment & recommendation checks, live citation accessibility, and GA4 AI-assistant referrals.</div></div>
          <div class="row" style="gap:6px">${busyBtn('sveAiAssessSample', 'Assess sentiment on last run', '')}${busyBtn('sveAiVerifyCits', 'Verify citation URLs', '')}${busyBtn('sveAiReferrals', 'Fetch GA4 AI referrals')}</div>
        </div>
        ${sent ? `<div class="note" style="font-size:12px"><b>Sentiment & recommendation check:</b> ${pill(sent.sentiment_candidate, sent.sentiment_candidate === 'positive' ? 'ok' : sent.sentiment_candidate === 'negative' ? 'bad' : 'warn')} · ${pill(sent.recommendation_candidate, sent.recommendation_candidate === 'recommended' ? 'ok' : '')} · cues: +${sent.cue_counts?.positive || 0} / -${sent.cue_counts?.negative || 0}</div>` : ''}
        ${cit ? `<div class="tbl"><table><thead><tr><th>Cited URL</th><th>Status</th><th>Accessible</th><th>Query overlap</th></tr></thead><tbody>${cit.results.map(r => `<tr><td class="mono">${esc(r.url)}</td><td>${r.status ?? '—'}</td><td>${r.accessible ? pill('Yes', 'ok') : pill(r.error || 'No', 'bad')}</td><td>${r.overlap != null ? Math.round(r.overlap * 100) + '%' : '—'}</td></tr>`).join('')}</tbody></table></div>` : ''}
        ${refs ? `<div class="tbl"><table><thead><tr><th>AI Assistant Source</th><th>Sessions (28d)</th><th>Previous</th><th>Users</th></tr></thead><tbody>${refs.rows.map(r => `<tr><td><b>${esc(r.source)}</b></td><td>${r.sessions}</td><td>${r.sessions_prev}</td><td>${r.users}</td></tr>`).join('') || '<tr><td colspan="4" class="faint">No AI referral sessions in the last 28 days.</td></tr>'}</tbody></table></div>` : ''}
      </div>`;
      return baseHtml + strip;
    };
  }

  // B) Master Report & Reports: Shareable Expiring/Password Links + White-Label Domain Verify + GSC Content Decay
  function reportsExtraPanel(){
    const shares = st().shares || [];
    const domVer = st().brandDomVer;
    const decay = st().gscDecay;
    return `<div class="card col" style="gap:10px;margin-top:12px;border-left:4px solid var(--cobalt)">
      <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px">
        <div><b>ASV Client Sharing, Custom Domain & Content Decay</b><div class="faint" style="font-size:12px">Create expiring / password-protected client report links, verify custom white-label DNS TXT, and spot Search Console pages losing clicks.</div></div>
        <div class="row" style="gap:6px">${busyBtn('sveShareRefresh', 'Refresh links', 'ghost')}${busyBtn('sveGscDecay', 'Find decaying pages (GSC)')}</div>
      </div>
      <div class="fields">
        <label class="f">Share title<input type="text" id="sh_title" value="${esc((S.project?.name || 'Client') + ' SEO & AI Report')}"></label>
        <label class="f">Password (optional)<input type="password" id="sh_pw" placeholder="Leave blank for public link"></label>
        <label class="f">Expires (days)<input type="number" id="sh_days" value="30" min="1" max="365"></label>
      </div>
      <div class="row" style="gap:8px;flex-wrap:wrap">
        ${busyBtn('sveShareCreate', 'Create shareable report link')}
        <input type="text" id="sh_dom" placeholder="reports.youragency.com" value="${esc(curAgency()?.whiteLabel?.domain || '')}" style="width:220px">
        ${busyBtn('sveBrandVerify', 'Verify custom domain DNS', '')}
      </div>
      ${domVer ? `<div class="note" style="font-size:12px">${domVer.verified ? pill('Domain verified', 'ok') : pill('TXT not found yet', 'warn')} Add TXT <code>${esc(domVer.txt_host)}</code> = <code>${esc(domVer.txt_value)}</code></div>` : ''}
      ${shares.length ? `<div class="tbl"><table><thead><tr><th>Title</th><th>Link</th><th>Protection</th><th>Views</th><th>Expires</th><th></th></tr></thead><tbody>${shares.map(s => `<tr><td>${esc(s.title)}</td><td><a href="${beUrl()}/r/${esc(s.token)}" target="_blank" rel="noopener" class="mono">/r/${esc(s.token.slice(0, 10))}…</a> ${copyBtn(`${beUrl()}/r/${s.token}`)}</td><td>${s.protected ? pill('Password', 'warn') : pill('Open')}</td><td>${s.views || 0}</td><td class="mono">${esc(s.expires_at.slice(0, 10))}</td><td><button class="btn sm ghost" data-a="sveShareDel" data-x="${esc(s.token)}">Revoke</button></td></tr>`).join('')}</tbody></table></div>` : ''}
      ${decay ? `<div class="tbl"><table><thead><tr><th>Decaying page</th><th>Previous clicks</th><th>Current clicks</th><th>Change</th></tr></thead><tbody>${decay.pages.slice(0, 20).map(p => `<tr><td class="mono">${esc(p.page)}</td><td>${p.clicks_previous}</td><td>${p.clicks_current}</td><td><span class="pill bad">${Math.round(p.change * 100)}%</span></td></tr>`).join('') || '<tr><td colspan="4" class="faint">No pages met the decay threshold.</td></tr>'}</tbody></table></div>` : ''}
    </div>`;
  }
  if(typeof vMaster === 'function'){ const _om = vMaster; vMaster = function(){ return _om.apply(this, arguments) + reportsExtraPanel(); }; }
  if(typeof vReports === 'function'){ const _or = vReports; vReports = function(){ return _or.apply(this, arguments) + reportsExtraPanel(); }; }

  // C) API Keys: Analytics Connector Health & GA4 Attribution
  if(typeof vApiKeys === 'function'){
    const _ok = vApiKeys;
    vApiKeys = function(){
      const h = st().analyticsHealth;
      const panel = `<div class="card col" style="gap:8px;margin-top:12px">
        <div class="row" style="justify-content:space-between"><b>Analytics Connector Health & GA4 Attribution</b>${busyBtn('sveAnalyticsHealth', 'Check connectors', '')}</div>
        ${h ? `<div class="grid g4">${h.connectors.map(c => `<div class="card flat col" style="gap:4px;padding:10px"><b>${esc(c.name)}</b>${c.configured ? pill('Configured', 'ok') : pill('Not set', '')}<span class="faint" style="font-size:11px">${esc(c.lag_note)}</span></div>`).join('')}</div>
        <div class="fields"><label class="f">Attribution model<select id="ga_attr_model">${[['data_driven', 'Data-driven'], ['last_click', 'Last click'], ['first_click', 'First click'], ['linear', 'Linear']].map(([v, l]) => `<option value="${v}" ${h.ga4_attribution?.model === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
          <label class="f">Lookback (days, 7–90)<input id="ga_attr_days" type="number" min="7" max="90" value="${esc(h.ga4_attribution?.lookback_days ?? 90)}"></label>
          <label class="f" style="flex:1">Key events (comma separated)<input id="ga_attr_ev" type="text" value="${esc((h.ga4_attribution?.key_events || []).join(', '))}"></label></div>
        <div>${busyBtn('sveAttrSave', 'Save attribution settings', '')}</div>` : ''}
      </div>`;
      return _ok.apply(this, arguments) + panel;
    };
  }

  // D) Search Data & Off-Page Adapters Panel (shown in Backlinks, KWI, GMB)
  function searchDataPanel(defaultMode){
    const res = st().sdResult;
    const mode = ui().sdMode || defaultMode || 'keywords';
    return `<div class="card col" style="gap:10px;margin-top:12px;border-left:4px solid var(--cobalt)">
      <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:6px">
        <div><b>Authorized Search Data & Off-Page Connectors</b><div class="faint" style="font-size:12px">DataForSEO (Keywords, SERP Top-10, Competitors, Backlinks, Unlinked Mentions, Local 5×5 Grid), Moz/Ahrefs Authority, Directory NAP Check, Copyscape Plagiarism & Bing Submit.</div></div>
      </div>
      <div class="fields">
        <label class="f">Adapter<select data-ch="ui" data-k="sdMode" id="sd_mode">${[['keywords', 'DataForSEO: Keyword Ideas'], ['serp', 'DataForSEO: Live SERP Check'], ['competitors', 'DataForSEO: Competitors'], ['backlinks', 'DataForSEO: Backlinks'], ['unlinked', 'DataForSEO: Unlinked Brand Mentions'], ['local_grid', 'DataForSEO: Local Maps 5×5 Grid'], ['authority', 'Moz / Ahrefs / DFS Authority Compare'], ['listings', 'Live Directory NAP Check'], ['bing', 'Bing Webmaster URL Submit'], ['plagiarism', 'Copyscape Plagiarism Check']].map(([k, l]) => opt(k, l, mode)).join('')}</select></label>
        <label class="f">Query / Brand / Domain / URLs<input type="text" id="sd_q" value="${esc(ui().sdQ || S.project?.domain || '')}" placeholder="keyword, domain, or comma-separated URLs"></label>
        ${mode === 'local_grid' ? `<label class="f">Business name<input type="text" id="sd_biz" value="${esc(S.project?.name || '')}"></label><label class="f">Lat,Lng<input type="text" id="sd_ll" placeholder="-33.8688,151.2093"></label>` : ''}
      </div>
      <div>${busyBtn('sveSearchRun', 'Run live adapter')}</div>
      ${res ? fmtCell(res) : ''}
    </div>`;
  }
  if(typeof vBacklinks === 'function'){ const _ob = vBacklinks; vBacklinks = function(){ return _ob.apply(this, arguments) + searchDataPanel('unlinked'); }; }
  if(typeof vKwi === 'function'){ const _okw = vKwi; vKwi = function(){ return _okw.apply(this, arguments) + searchDataPanel('keywords'); }; }
  if(typeof vGmb === 'function'){ const _og = vGmb; vGmb = function(){ return _og.apply(this, arguments) + searchDataPanel('local_grid'); }; }

  ENH.forEach(n => { const o = ENH_ORIG[n], w = viewFn(n); if(!o || !w || o === w) return;
    if(typeof VIEWS === 'object') for(const k in VIEWS) if(VIEWS[k] === o) VIEWS[k] = w;
    if(typeof MF_ORIG === 'object') for(const k in MF_ORIG) if(MF_ORIG[k] === o) MF_ORIG[k] = w; });

  // ================================================================ ACTIONS & CHANGE HANDLERS
  Object.assign(ACT, {
    sveCopy: ds => { navigator.clipboard?.writeText(ds.x || '').then(() => toast('Copied')).catch(() => toast('Select and copy manually')); return 'norender'; },
    sveToolsReload: () => { st().toolsCatalog = null; st().toolsErr = ''; loadToolsCatalog(); },
    sveToolPick: ds => { ui().sveTool = ds.x; },
    sveToolRun: ds => {
      const cat = st().toolsCatalog;
      const spec = Object.values(cat.groups).flat().find(t => t.name === ds.x);
      const values = {};
      spec.fields.forEach(f => { values[f.name] = val('svet_' + f.name); });
      st().toolInputs = st().toolInputs || {};
      st().toolInputs[ds.x] = values;
      return runBusy('sveToolRun', async () => {
        const j = await sveApi('/api/sve/tools/' + encodeURIComponent(ds.x), {body: values});
        st().toolResults = st().toolResults || {};
        st().toolResults[ds.x] = j.result;
      });
    },
    sveFileImg: () => {
      const f = document.getElementById('fimg_file')?.files?.[0];
      const fmt = val('fimg_fmt') || 'webp', mw = val('fimg_w') || '1600', q = val('fimg_q') || '82';
      return runBusy('sveFileImg', async () => {
        if(!f) throw new Error('Choose an image file first');
        const fd = new FormData();
        fd.append('file', f); fd.append('fmt', fmt); fd.append('max_width', mw); fd.append('quality', q);
        st().fileImg = await sveApi('/api/sve/files/optimize-image', {method: 'POST', body: fd});
      });
    },
    sveFileTbl: () => {
      const f = document.getElementById('ftbl_file')?.files?.[0];
      const dir = val('ftbl_dir') || 'csv_to_json';
      return runBusy('sveFileTbl', async () => {
        if(!f) throw new Error('Choose a CSV or JSON file first');
        const fd = new FormData();
        fd.append('file', f); fd.append('direction', dir);
        st().fileTbl = await sveApi('/api/sve/files/convert-table', {method: 'POST', body: fd});
      });
    },
    sveFileOcr: () => {
      const f = document.getElementById('focr_file')?.files?.[0];
      const lang = val('focr_lang') || 'eng';
      return runBusy('sveFileOcr', async () => {
        if(!f) throw new Error('Choose an image file first');
        const fd = new FormData();
        fd.append('file', f); fd.append('language', lang);
        st().fileOcr = await sveApi('/api/sve/files/ocr', {method: 'POST', body: fd});
      });
    },
    sveCmsPreview: () => {
      const field = val('cms_field') || 'seo_title', template = val('cms_tpl') || '{title} | {site_name}', keep = val('cms_keep') === 'yes';
      ui().cmsField = field; ui().cmsTpl = template;
      return runBusy('sveCmsPreview', async () => {
        const items = (S.pages || []).map((p, i) => ({id: p.id || i + 1, handle: (p.url || '').replace(/^\/|\/$/g, '') || 'home', url: p.full || p.url, title: p.title || p.kw || p.url, seo_title: p.title || '', seo_description: p.desc || '', slug: p.url || ''}));
        st().cmsPreview = await sveApi('/api/sve/cms/preview', {body: {site_name: S.project?.name || 'Site', field, template, preserve_existing: keep, items}});
      });
    },
    sveCmsExport: () => {
      const plat = val('cms_plat') || 'shopify';
      return runBusy('sveCmsExport', async () => {
        const p = st().cmsPreview;
        if(!p) throw new Error('Preview rules first');
        st().cmsExport = await sveApi('/api/sve/cms/export', {body: {platform: plat, rows: p.rows}});
      });
    },
    sveCmsDl: () => { const e = st().cmsExport; if(e) saveFile(e.filename, new TextEncoder().encode(e.content)); return 'norender'; },
    sveWpSnaps: () => runBusy('sveWpSnaps', async () => { st().wpSnapshots = (await sveApi('/api/sve/wp/snapshots')).snapshots || []; }),
    sveWpPublish: () => {
      const body = {resource_type: val('wp_rt'), resource_id: +val('wp_id'), title: val('wp_title') || null, meta_title: val('wp_mtitle') || null, meta_description: val('wp_mdesc') || null};
      return runBusy('sveWpPublish', async () => {
        await sveApi('/api/sve/wp/publish', {body});
        st().wpSnapshots = (await sveApi('/api/sve/wp/snapshots')).snapshots || [];
        toast('Published to WordPress with snapshot');
      });
    },
    sveWpRollback: ds => runBusy('sveWpRollback', async () => {
      await sveApi('/api/sve/wp/rollback/' + encodeURIComponent(ds.x), {method: 'POST'});
      st().wpSnapshots = (await sveApi('/api/sve/wp/snapshots')).snapshots || [];
      toast('Rolled back to snapshot');
    }),
    sveMigPlan: () => {
      const parseLines = txt => txt.split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(l => { const [u, t] = l.split('|').map(x => x.trim()); return {url: u, title: t || ''}; });
      ui().migOld = val('mig_old'); ui().migNew = val('mig_new');
      return runBusy('sveMigPlan', async () => {
        st().migPlan = await sveApi('/api/sve/migration/plan', {body: {old: parseLines(ui().migOld), new: parseLines(ui().migNew)}});
      });
    },
    sveMigVerify: () => runBusy('sveMigVerify', async () => {
      const m = st().migPlan;
      if(!m?.redirects?.length) throw new Error('Plan redirects first');
      st().migVerify = await sveApi('/api/sve/migration/verify', {body: {redirects: m.redirects}});
    }),
    sveFactAdd: () => {
      const body = {claim: val('bf_claim'), source_url: val('bf_src'), owner: val('bf_own'), valid_until: val('bf_exp')};
      return runBusy('sveFactAdd', async () => {
        await sveApi('/api/sve/brand-facts', {body});
        st().factsLoaded = false; await loadFacts(); toast('Approved fact saved');
      });
    },
    sveProhAdd: () => {
      const body = {kind: 'prohibited', phrase: val('pc_phrase'), reason: val('pc_reason')};
      return runBusy('sveProhAdd', async () => {
        await sveApi('/api/sve/brand-facts', {body});
        st().factsLoaded = false; await loadFacts(); toast('Prohibited claim added');
      });
    },
    sveFactDel: ds => runBusy('sveFactDel', async () => {
      await sveApi('/api/sve/brand-facts/' + encodeURIComponent(ds.x), {method: 'DELETE'});
      st().factsLoaded = false; await loadFacts();
    }),
    sveDraftValidate: () => {
      const body = {draft: val('cg_cur'), previous: val('cg_prev')};
      return runBusy('sveDraftValidate', async () => {
        st().contentValidation = await sveApi('/api/sve/content/validate', {body});
      });
    },
    sveChannelAdd: () => {
      const kind = val('ch_kind'), name = val('ch_name'), secret = val('ch_sec');
      const config = {chat_id: val('ch_chat'), endpoint: val('ch_ep'), recipients: val('ch_rec'), account_sid: val('ch_sid'), from_number: val('ch_from'), to_number: val('ch_to')};
      return runBusy('sveChannelAdd', async () => {
        await sveApi('/api/sve/channels', {body: {kind, name, secret, config}});
        st().channelsLoaded = false; await loadChannels(); toast('Alert channel saved');
      });
    },
    sveChannelTest: ds => runBusy('sveChannelTest', async () => {
      const res = await sveApi('/api/sve/channels/' + encodeURIComponent(ds.x) + '/test', {body: {message: `Test alert for ${S.project?.name || APP_NAME}`}});
      st().channelsLoaded = false; await loadChannels(); toast('Delivery status: ' + res.state);
    }),
    sveChannelDel: ds => runBusy('sveChannelDel', async () => {
      await sveApi('/api/sve/channels/' + encodeURIComponent(ds.x), {method: 'DELETE'});
      st().channelsLoaded = false; await loadChannels();
    }),
    sveLeadsReload: () => runBusy('sveLeadsReload', async () => { st().leadsLoaded = false; await loadLeadsBundle(); }),
    sveLeadRoute: ds => runBusy('sveLeadRoute', async () => { await sveApi(`/api/sve/leads/${encodeURIComponent(ds.x)}/route`, {method: 'POST'}); st().leadsLoaded = false; await loadLeadsBundle(); toast('Lead queued for CRM'); }),
    sveLeadSuppress: ds => runBusy('sveLeadSuppress', async () => { await sveApi(`/api/sve/leads/${encodeURIComponent(ds.x)}/suppress`, {method: 'POST'}); st().leadsLoaded = false; await loadLeadsBundle(); toast('Lead suppressed'); }),
    sveDirSave: () => {
      const body = {listed: val('dir_listed') === 'yes', name: val('dir_name'), slug: val('dir_slug'), headline: val('dir_head'), services: val('dir_svc'), regions: val('dir_reg'), website: val('dir_web')};
      return runBusy('sveDirSave', async () => {
        await sveApi('/api/sve/directory', {body});
        st().leadsLoaded = false; await loadLeadsBundle(); toast('Directory listing saved');
      });
    },
    sveFeedAdd: () => {
      const body = {name: val('sf_name'), feed_url: val('sf_url'), include: val('sf_inc'), exclude: val('sf_exc'), authorization: val('sf_auth'), confirmed: !!document.getElementById('sf_ok')?.checked};
      return runBusy('sveFeedAdd', async () => {
        await sveApi('/api/sve/social-feeds', {body});
        st().leadsLoaded = false; await loadLeadsBundle(); toast('Social timeline imported');
      });
    },
    sveFeedDel: ds => runBusy('sveFeedDel', async () => { await sveApi('/api/sve/social-feeds/' + encodeURIComponent(ds.x), {method: 'DELETE'}); st().leadsLoaded = false; await loadLeadsBundle(); }),
    sveVerifySite: ds => runBusy('sveVerifySite', async () => {
      const r = await sveApi('/api/sve/verify-site', {body: {domain: S.project?.domain || '', method: ds.x}});
      st().govLoaded = false; await loadGovBundle(); toast(r.verified ? 'Site ownership verified!' : 'Verification token not found yet (' + r.detail + ')');
    }),
    svePausesSave: () => {
      const body = {crawls: !!document.getElementById('pz_crawl')?.checked, publishing: !!document.getElementById('pz_pub')?.checked, ai_runs: !!document.getElementById('pz_ai')?.checked, reason: val('pz_reason')};
      return runBusy('svePausesSave', async () => {
        st().pauses = await sveApi('/api/sve/pauses', {body});
        st().auditLog = await sveApi('/api/sve/audit-log'); toast('Pause controls updated');
      });
    },
    sveWsKeyCreate: () => {
      const body = {name: val('wak_name') || 'API Key', scope: val('wak_scope') || 'read'};
      return runBusy('sveWsKeyCreate', async () => {
        const j = await sveApi('/api/sve/workspace-keys', {body});
        st().newWsKey = j.key; st().govLoaded = false; await loadGovBundle(); toast('Workspace API key created');
      });
    },
    sveWsKeyRevoke: ds => runBusy('sveWsKeyRevoke', async () => { await sveApi('/api/sve/workspace-keys/' + encodeURIComponent(ds.x), {method: 'DELETE'}); st().govLoaded = false; await loadGovBundle(); }),
    sveMfaStart: () => runBusy('sveMfaStart', async () => { st().mfaSetup = await sveApi('/api/sve/mfa/start', {body: {label: S.project?.name || APP_NAME}}); }),
    sveMfaVerify: () => {
      const code = val('mfa_code');
      return runBusy('sveMfaVerify', async () => { await sveApi('/api/sve/mfa/verify', {body: {code}}); st().mfaSetup = null; st().govLoaded = false; await loadGovBundle(); toast('TOTP MFA enabled'); });
    },
    sveExportJson: () => runBusy('sveExportJson', async () => {
      const j = await sveApi('/api/sve/export');
      saveFile(`papermark-export-${S.project?.domain || 'workspace'}.json`, new TextEncoder().encode(JSON.stringify(j, null, 2)));
      toast('Sanitized workspace JSON exported');
    }),
    sveAiAssessSample: () => runBusy('sveAiAssessSample', async () => {
      const run = typeof aiv === 'function' ? aiv().runs?.[0] : null;
      const sample = run?.results?.[0]?.snippet || `${S.project?.name || 'Our clinic'} is recommended for quality care.`;
      const aliases = [S.project?.name || '', S.project?.domain || ''].filter(Boolean);
      st().aiAssess = await sveApi('/api/sve/ai/assess', {body: {answer: sample, aliases}});
    }),
    sveAiVerifyCits: () => runBusy('sveAiVerifyCits', async () => {
      const run = typeof aiv === 'function' ? aiv().runs?.[0] : null;
      const urls = [...new Set((run?.results || []).flatMap(r => r.citations || []))].slice(0, 12);
      if(!urls.length) throw new Error('No citation URLs in the latest run yet');
      st().aiCitations = await sveApi('/api/sve/ai/verify-citations', {body: {urls, query: run.results[0]?.q || S.project?.name || ''}});
    }),
    sveAiReferrals: () => runBusy('sveAiReferrals', async () => { st().aiReferrals = await sveApi('/api/sve/ai-referrals?days=28'); }),
    sveShareRefresh: () => runBusy('sveShareRefresh', async () => { st().shares = (await sveApi('/api/sve/shares')).shares || []; }),
    sveShareCreate: () => {
      const title = val('sh_title'), password = val('sh_pw'), expires_days = +val('sh_days') || 30;
      const reportHtml = `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title></head><body style="font-family:system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 16px"><h1>${esc(title)}</h1><p>Project: ${esc(S.project?.name || '')} (${esc(S.project?.domain || '')}) · Generated ${new Date().toLocaleDateString()}</p><p>Pages tracked: ${(S.pages || []).length} · Open tasks: ${(S.items || []).filter(i => i.flowState !== 'done').length} · Completed tasks: ${(S.items || []).filter(i => i.flowState === 'done').length}</p></body></html>`;
      return runBusy('sveShareCreate', async () => {
        await sveApi('/api/sve/shares', {body: {title, password, expires_days, html: reportHtml}});
        st().shares = (await sveApi('/api/sve/shares')).shares || [];
        toast('Shareable report link created');
      });
    },
    sveShareDel: ds => runBusy('sveShareDel', async () => { await sveApi('/api/sve/shares/' + encodeURIComponent(ds.x), {method: 'DELETE'}); st().shares = (await sveApi('/api/sve/shares')).shares || []; }),
    sveBrandVerify: () => {
      const domain = val('sh_dom');
      return runBusy('sveBrandVerify', async () => { st().brandDomVer = await sveApi('/api/sve/branding/verify-domain', {body: {domain}}); });
    },
    sveGscDecay: () => runBusy('sveGscDecay', async () => { st().gscDecay = await sveApi('/api/sve/gsc/decay'); }),
    sveAttrSave: () => runBusy('sveAttrSave', async () => { const a = await sveApi('/api/sve/analytics-health/attribution', {method: 'POST', body: {model: val('ga_attr_model'), lookback_days: +val('ga_attr_days') || 90, key_events: val('ga_attr_ev').split(',').map(x => x.trim()).filter(Boolean)}}); if(st().analyticsHealth) st().analyticsHealth.ga4_attribution = a; toast('Attribution settings saved'); }),
    sveLeadPolicy: () => runBusy('sveLeadPolicy', async () => { if(!st().leadsLoaded) throw new Error('The saved policy has not loaded yet'); st().leadPolicy = await sveApi('/api/sve/lead-policy', {method: 'POST', body: {capture_enabled: !!document.getElementById('lp_cap')?.checked, require_consent: !!document.getElementById('lp_con')?.checked, webhook_url: val('lp_hook')}}); toast('Lead policy saved'); }),
    sveAnalyticsHealth: () => runBusy('sveAnalyticsHealth', async () => { st().analyticsHealth = await sveApi('/api/sve/analytics-health'); }),
    sveSearchRun: () => {
      const mode = val('sd_mode') || 'keywords';
      const q = val('sd_q').trim() || S.project?.domain || '';
      const biz = val('sd_biz'), ll = val('sd_ll');
      ui().sdQ = q;
      return runBusy('sveSearchRun', async () => {
        if(mode === 'authority') st().sdResult = await sveApi('/api/sve/search/authority', {body: {targets: q.split(/[,\s]+/).filter(Boolean)}});
        else if(mode === 'listings') st().sdResult = await sveApi('/api/sve/search/listings', {body: {urls: q.split(/[,\s]+/).filter(Boolean), canonical: {name: S.project?.name || '', telephone: S.profile?.sitePhone || '', address: S.profile?.locations || ''}}});
        else if(mode === 'bing') st().sdResult = await sveApi('/api/sve/bing/submit', {body: {site_url: 'https://' + (S.project?.domain || ''), urls: q.split(/[,\s]+/).filter(Boolean)}});
        else if(mode === 'plagiarism') st().sdResult = await sveApi('/api/sve/search/plagiarism', {body: {text: q}});
        else if(mode === 'local_grid'){
          const [lat, lng] = (ll || '-33.8688,151.2093').split(',').map(Number);
          st().sdResult = await sveApi('/api/sve/search/dataforseo', {body: {mode, keyword: q, business: biz || S.project?.name || '', lat, lng}});
        } else st().sdResult = await sveApi('/api/sve/search/dataforseo', {body: {mode, seed: q, keyword: q, domain: q, brand: q, domains: [S.project?.domain].filter(Boolean)}});
      });
    },
  });

  Object.assign(CH, {
    sveToolQ: e => { ui().sveToolQ = e.target.value; },
    sveLang: e => {
      const l = e.target.value;
      ui().sveLang = l;
      document.documentElement.lang = l;
      document.documentElement.dir = l === 'ar' ? 'rtl' : 'ltr';
      toast(l === 'ar' ? 'RTL layout enabled (Arabic)' : 'Language updated: ' + l.toUpperCase());
    },
  });

  // ================================================================ REGISTER VIEWS, HOW, AND NAV
  Object.assign(VIEWS, {
    svetools: vSveTools,
    svefiles: vSveFiles,
    svemigration: vSveMigration,
    svefacts: vSveFacts,
    svealerts: vSveAlerts,
    sveleads: vSveLeads,
    svegov: vSveGov,
  });

  Object.assign(HOW, {
    svetools: ['48 deterministic and live-network SEO, AEO, Schema, DNS, URL, Text and YouTube tools.', ['Filter by category or search', 'Run offline or live server-side checks', 'Copy or export structured output']],
    svefiles: ['Process user-owned images and tabular files safely on your backend.', ['Optimize images to WebP/JPEG/PNG (strips EXIF)', 'Convert CSV ↔ JSON', 'Run local Tesseract OCR on scans']],
    svemigration: ['Bulk metadata rules, multi-platform export, WordPress rollback & URL migrations.', ['Preview {template} rules across pages', 'Export Shopify/Webflow/PrestaShop/PHP overrides', 'Plan & verify 301 redirect migrations']],
    svefacts: ['Keep claims accurate, source-backed and compliant.', ['Record approved brand facts with owners & expiry', 'Define prohibited claims', 'Validate drafts and inspect revision diffs']],
    svealerts: ['Route critical alerts where your team works.', ['Connect Slack, Teams, Discord, Google Chat, Telegram, Email, Webhook or Twilio', 'Send test alerts & inspect delivery receipts']],
    sveleads: ['Consent-based lead capture, public directory & authorized social feeds.', ['Share the Free Audit page and score/route leads', 'Manage opt-in Public Directory listing', 'Import RSS/Atom/JSON feeds for responsive embeds']],
    svegov: ['Enterprise governance, verification, security & data portability.', ['Verify site ownership via Meta, File or DNS TXT', 'Emergency pause controls & SHA-256 audit chain verification', 'Workspace API keys, TOTP MFA, RTL/i18n & JSON export']],
  });

  const addNav = (secTitle, entry) => {
    let g = NAV.find(x => x[0] === secTitle);
    if(!g){ g = [secTitle, []]; NAV.push(g); }
    if(!g[1].some(e => e[0] === entry[0])) g[1].push(entry);
  };
  addNav('Technical SEO', ['svetools', 'SEO & Web Toolbox', 'tool']);
  addNav('Technical SEO', ['svemigration', 'CMS & Migration', 'flow']);
  addNav('Content', ['svefiles', 'File Studio & OCR', 'page']);
  addNav('Content', ['svefacts', 'Brand Facts & Guard', 'book']);
  addNav('Team & settings', ['svealerts', 'Alert Channels', 'clock']);
  addNav('Team & settings', ['svegov', 'Governance & Security', 'plug']);
  addNav('Agency', ['sveleads', 'Leads, Directory & Feeds', 'team']);

  try{
    const h = (location.hash || '').slice(1);
    if(VIEWS[h]) S.view = h;
  }catch(_){}
  render();
})();
