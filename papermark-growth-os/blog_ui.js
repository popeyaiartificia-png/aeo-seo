// ===================== Papermark · Content Publishing (hosted blog) (blog_routes.py) =====================
// A fast, SEO-ready blog in one step: free URL at once, custom domain later. Markdown editor with live preview,
// pre-publish SEO check, scheduling, tags, and import from Content Studio drafts.
(function(){
  const B = {bid: localStorage.getItem('blog_bid') || ''};
  const base = () => (typeof gqBackend === 'function' ? gqBackend() : (S?.setup?.backend || '')).replace(/\/+$/, '');
  async function api(path, opts = {}){
    if(!base()) throw new Error('Connect the backend first (Setup → Connections)');
    const init = {method: opts.method || (opts.body !== undefined ? 'POST' : 'GET'), headers: {}};
    if(opts.body !== undefined){ init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    const r = await fetch(base() + path, init);
    const text = await r.text(); let j = null; try{ j = JSON.parse(text); }catch(_){}
    if(!r.ok) throw new Error((j && (typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail))) || ('HTTP ' + r.status));
    return j ?? text;
  }
  async function busy(key, fn){
    const run = (async () => fn())();
    B.busy = key; render();
    try{ await run; }catch(e){ toast(e.message || String(e)); }
    B.busy = ''; render();
  }
  const btn = (act, label, cls = 'pri', extra = '') => `<button class="btn sm ${cls}" data-a="${act}" ${extra} ${B.busy === act ? 'disabled' : ''}>${B.busy === act ? 'Working…' : label}</button>`;
  const tbl = (head, rows, empty) => `<div class="tbl"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.join('') || `<tr><td colspan="${head.length}" class="faint">${empty}</td></tr>`}</tbody></table></div>`;
  const abs = u => /^https?:/.test(u) ? u : base() + u;

  async function load(force){
    if(!base() || (B.loaded && !force) || B.loading) return;
    B.loading = true;
    try{
      const j = await api('/api/blogs'); B.blogs = j.blogs; B.baseDomain = j.base_domain;
      if(!B.blogs.some(b => b.id === B.bid)) B.bid = B.blogs[0]?.id || '';
      if(B.bid) await open(B.bid);
      B.err = '';
    }catch(e){ B.err = e.message; }
    B.loaded = true; B.loading = false; render();
  }
  async function open(bid){
    B.bid = bid; localStorage.setItem('blog_bid', bid);
    const j = await api(`/api/blogs/${bid}/posts`); B.blog = j.blog; B.posts = j.posts;
  }
  const form = () => ({title: val('bp_title'), slug: val('bp_slug'), body: val('bp_body'), tags: val('bp_tags'), excerpt: val('bp_excerpt'),
    cover: val('bp_cover'), cover_alt: val('bp_cover_alt'), meta_title: val('bp_mt'), meta_description: val('bp_md'), canonical: val('bp_canon'),
    noindex: document.getElementById('bp_noindex')?.checked || false});

  function editor(){
    const p = B.edit; if(!p) return '';
    const seo = p.seo || [];
    return `<div class="card col" style="gap:10px"><div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px"><b>${p.id ? 'Edit post' : 'New post'}</b>
      <span class="row" style="gap:6px">${p.live ? `<a class="btn sm ghost" href="${esc(abs(p.url.startsWith('http') ? p.url : p.url))}" target="_blank" rel="noopener">View live ↗</a>` : ''}${btn('blPreview', 'Preview', 'ghost')}${btn('blSave', 'Save draft', 'ghost')}${btn('blPublish', p.status === 'published' ? 'Update' : 'Publish now')}${p.status === 'published' ? btn('blUnpublish', 'Unpublish', 'ghost') : ''}<button class="btn sm ghost" data-a="blClose">Close</button></span></div>
      <div class="fields"><label class="f">Title<input id="bp_title" type="text" value="${esc(p.title || '')}"></label><label class="f">URL slug<input id="bp_slug" type="text" value="${esc(p.slug || '')}" placeholder="made from the title"></label></div>
      <label class="f">Post (Markdown: ## heading, **bold**, [link](url), ![alt](image-url), - list)<textarea id="bp_body" rows="16" style="font-family:var(--f-mono);font-size:13px">${esc(p.body || '')}</textarea></label>
      <div class="fields"><label class="f">Tags (comma separated)<input id="bp_tags" type="text" value="${esc((p.tags || []).join(', '))}"></label><label class="f">Cover image URL (https)<input id="bp_cover" type="url" value="${esc(p.cover || '')}"></label><label class="f">Cover alt text<input id="bp_cover_alt" type="text" value="${esc(p.cover_alt || '')}"></label></div>
      <details><summary style="cursor:pointer;font-weight:600">SEO settings</summary><div class="col" style="gap:8px;margin-top:8px">
        <div class="fields"><label class="f">Search title (optional)<input id="bp_mt" type="text" maxlength="70" value="${esc(p.meta_title || '')}"></label><label class="f">Meta description<input id="bp_md" type="text" maxlength="200" value="${esc(p.meta_description || '')}"></label></div>
        <div class="fields"><label class="f">Excerpt (shown on the blog home)<input id="bp_excerpt" type="text" value="${esc(p.excerpt || '')}"></label><label class="f">Canonical URL (if first published elsewhere)<input id="bp_canon" type="url" value="${esc(p.canonical || '')}"></label></div>
        <label class="row" style="gap:6px;font-size:13px"><input type="checkbox" id="bp_noindex" ${p.noindex ? 'checked' : ''}> Hide this post from search engines (noindex)</label></div></details>
      <div class="row" style="gap:6px;flex-wrap:wrap"><label class="f" style="max-width:260px">Schedule for<input id="bp_at" type="datetime-local" value="${p.publish_at ? esc(p.publish_at.slice(0, 16)) : ''}"></label>${btn('blSchedule', 'Schedule', 'ghost')}</div>
      ${seo.length ? `<div><b>SEO check</b> <span class="faint" style="font-size:12px">${seo.filter(s => s.ok).length}/${seo.length} passed${p.words != null ? ` · ${p.words} words` : ''}</span><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:4px 14px;margin-top:6px">${seo.map(s => `<div style="font-size:12.5px">${s.ok ? '<span style="color:var(--ok)">✓</span>' : '<span style="color:var(--warn)">●</span>'} ${esc(s.check)}${s.detail ? ` <span class="faint">· ${esc(s.detail)}</span>` : ''}</div>`).join('')}</div></div>` : ''}
      ${B.preview ? `<iframe title="Post preview" sandbox="" style="width:100%;height:640px;border:1px solid var(--line);border-radius:10px;background:#fff" srcdoc="${esc(B.preview)}"></iframe>` : ''}</div>`;
  }

  function vBlog(){
    load();
    const blogs = B.blogs || [], b = B.blog;
    const head = pageHead('Content Publishing', 'A fast, search-friendly blog hosted by your Papermark server. It is live the moment you create it, and you can connect your own domain later.', base() ? btn('blReload', '↻ Refresh', 'ghost') : '');
    const create = (B.showNew || !blogs.length) ? `<div class="card col" style="gap:10px"><b>Create a blog</b><div class="faint" style="font-size:12px">Only the name is required. SEO tags, sitemap, RSS and fast pages are set up for you.</div>
      <div class="fields"><label class="f">Blog name<input id="bl_name" type="text" value="${esc(blogs.length ? '' : (S?.project?.name ? S.project.name + ' Blog' : ''))}" placeholder="Acme Notes"></label><label class="f">Tagline<input id="bl_tag" type="text" placeholder="Optional"></label><label class="f">Author<input id="bl_author" type="text" placeholder="Optional"></label></div>
      <div>${btn('blCreate', 'Create blog')}</div></div>` : '';
    const picker = blogs.length ? `<div class="row" style="gap:6px;flex-wrap:wrap">${blogs.map(x => `<button class="btn sm ${x.id === B.bid ? 'pri' : 'ghost'}" data-a="blOpen" data-x="${x.id}">${esc(x.name)} <span class="faint">${x.posts_live}</span></button>`).join('')}<button class="btn sm ghost" data-a="blNewToggle">+ New blog</button></div>` : '';
    if(!b) return `${head}${B.err ? `<div class="card faint">${esc(B.err)}</div>` : ''}${picker}${create}`;
    const d = b.domain;
    const info = `<div class="card col" style="gap:8px"><div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:8px"><div><b style="font-size:16px">${esc(b.name)}</b> <span class="faint">${b.posts_live} live · ${b.posts_total} total</span>
        <div style="font-size:13px;margin-top:4px">Live at <a href="${esc(abs(b.path_url))}" target="_blank" rel="noopener">${esc(abs(b.path_url))}</a>${b.free_subdomain ? ` · free subdomain <a href="https://${esc(b.free_subdomain)}" target="_blank" rel="noopener">${esc(b.free_subdomain)}</a>` : ''}${d?.verified ? ` · <a href="https://${esc(d.name)}" target="_blank" rel="noopener">${esc(d.name)}</a> ${pill('connected', 'ok')}` : ''}</div></div>
      <span class="row" style="gap:6px">${btn('blNewPost', 'New post')}${btn('blImportToggle', 'Import from Content Studio', 'ghost')}${btn('blDomainToggle', 'Custom domain', 'ghost')}${btn('blSettingsToggle', 'Blog settings', 'ghost')}</span></div>
      ${!b.free_subdomain ? `<div class="faint" style="font-size:11.5px">Free subdomains (yourblog.yourdomain.com) turn on when BLOG_BASE_DOMAIN is set in API keys and a wildcard DNS record points at this server.</div>` : ''}</div>`;
    const drafts = (S.items || []).filter(i => i.cs?.body && i.cs.body.length > 200);
    const imp = B.showImport ? `<div class="card col" style="gap:8px"><b>Content Studio drafts</b>${tbl(['Title', 'Keyword', 'Words', ''], drafts.map(i => `<tr><td>${esc(i.cs.title || i.title)}</td><td>${esc(i.cs.keyword || i.kw || '')}</td><td>${i.cs.body.split(/\s+/).length}</td><td><button class="btn sm" data-a="blImport" data-x="${esc(String(i.id))}">Import as draft</button></td></tr>`), 'No written drafts yet. Write one in Blogs & Content first.')}</div>` : '';
    const dom = B.showDomain ? `<div class="card col" style="gap:8px"><b>Custom domain</b>
      ${d ? `<div style="font-size:13px"><b>${esc(d.name)}</b> ${pill(d.verified ? 'connected' : 'waiting for DNS', d.verified ? 'ok' : 'warn')} <span class="faint">${esc(d.detail || '')}</span></div>
        ${!d.verified ? `<div style="font-size:12.5px">Add this DNS record at your domain provider, then press Check:${tbl(['Type', 'Name', 'Value'], (B.dns || [{type: 'CNAME', name: d.name, value: '(your Papermark server host)'}]).map(r => `<tr><td>${r.type}</td><td class="mono">${esc(r.name)}</td><td class="mono">${esc(r.value)}</td></tr>`), '')}<div class="faint" style="font-size:11.5px">For a root domain (example.com) use an A or ALIAS record to the server's IP. HTTPS needs a certificate on the server or a proxy in front of it.</div></div>` : ''}
        <div class="row" style="gap:6px">${!d.verified ? btn('blDomainVerify', 'Check connection') : ''}${btn('blDomainRemove', 'Disconnect', 'ghost')}</div>`
      : `<div class="row" style="gap:6px"><input id="bl_dom" type="text" placeholder="blog.example.com" style="max-width:280px">${btn('blDomainSet', 'Connect domain')}</div>`}</div>` : '';
    const set = B.showSettings ? `<div class="card col" style="gap:8px"><b>Blog settings</b><div class="fields"><label class="f">Name<input id="bs_name" type="text" value="${esc(b.name)}"></label><label class="f">Tagline<input id="bs_tag" type="text" value="${esc(b.tagline || '')}"></label><label class="f">Author<input id="bs_author" type="text" value="${esc(b.author || '')}"></label></div>
      <div class="fields"><label class="f">Description (home page meta description)<input id="bs_desc" type="text" value="${esc(b.description || '')}"></label><label class="f">Accent colour<input id="bs_accent" type="text" value="${esc(b.accent || '#4338CA')}"></label><label class="f">Language<input id="bs_lang" type="text" value="${esc(b.language || 'en')}"></label></div>
      <label class="f">Header links (one per line: Label | https://url)<textarea id="bs_links" rows="3">${esc((b.links || []).map(l => `${l.label} | ${l.url}`).join('\n'))}</textarea></label>
      <div class="row" style="gap:6px">${btn('blSettingsSave', 'Save')}<button class="btn sm ghost" data-a="blDelete">Delete blog</button></div></div>` : '';
    const posts = `<div class="card col" style="gap:8px"><b>Posts (${B.posts.length})</b>${tbl(['Title', 'Status', 'Date', 'Tags', 'SEO', ''], B.posts.map(p => `<tr><td><b>${esc(p.title)}</b><div class="faint mono" style="font-size:11px">/${esc(p.slug)}</div></td><td>${p.live ? pill('live', 'ok') : p.status === 'published' ? pill('scheduled ' + fmtT(p.publish_at), 'warn') : pill('draft')}</td><td>${p.published_at ? fmtT(p.published_at) : '–'}</td><td>${(p.tags || []).map(t => pill(t)).join(' ')}</td><td>${p.seo.filter(s => s.ok).length}/${p.seo.length}</td><td class="row" style="gap:4px"><button class="btn sm" data-a="blEdit" data-x="${p.id}">Edit</button>${p.live ? `<a class="btn sm ghost" href="${esc(abs(b.path_url + p.slug))}" target="_blank" rel="noopener">View</a>` : ''}<button class="btn sm ghost" data-a="blDelPost" data-x="${p.id}">✕</button></td></tr>`), 'No posts yet. Write one or import a Content Studio draft.')}</div>`;
    return `${head}${B.err ? `<div class="card faint">${esc(B.err)}</div>` : ''}${picker}${create}${info}${imp}${dom}${set}${editor()}${posts}`;
  }

  function keep(){  // copy typed values into B.edit before any re-render redraws the editor from it
    const f = form();
    Object.assign(B.edit, f, {tags: f.tags.split(',').map(t => t.trim()).filter(Boolean)});
    return f;
  }
  async function savePost(extra = {}){
    const body = {...keep(), ...extra};
    const p = B.edit.id ? await api(`/api/blogs/${B.bid}/posts/${B.edit.id}`, {method: 'PATCH', body}) : await api(`/api/blogs/${B.bid}/posts`, {body});
    B.edit = p; await open(B.bid); return p;
  }
  Object.assign(ACT, {
    blReload: () => busy('blReload', async () => { B.loaded = false; await load(true); }),
    blOpen: d => busy('blOpen', async () => { B.edit = null; B.preview = null; await open(d.x); }),
    blNewToggle: () => { B.showNew = !B.showNew; },
    blCreate: () => busy('blCreate', async () => { const b = await api('/api/blogs', {body: {name: val('bl_name'), tagline: val('bl_tag'), author: val('bl_author')}}); B.bid = b.id; B.showNew = false; toast(`Blog live at ${abs(b.path_url)}`); B.loaded = false; await load(true); }),
    blNewPost: () => { B.edit = {title: '', body: '', tags: [], status: 'draft'}; B.preview = null; },
    blEdit: d => busy('blEdit', async () => { B.edit = await api(`/api/blogs/${B.bid}/posts/${d.x}`); B.preview = null; }),
    blClose: () => { B.edit = null; B.preview = null; },
    blSave: () => busy('blSave', async () => { await savePost(); toast('Draft saved'); }),
    blPublish: () => busy('blPublish', async () => { const p = await savePost({status: 'published', publish_at: ''}); toast(p.live ? 'Published' : 'Saved'); }),
    blUnpublish: () => busy('blUnpublish', async () => { await savePost({status: 'draft'}); toast('Unpublished. The post is a draft again.'); }),
    blSchedule: () => { const at = val('bp_at'); keep(); return busy('blSchedule', async () => { if(!at) throw new Error('Pick a date and time'); const p = await savePost({status: 'published', publish_at: new Date(at).toISOString()}); toast('Scheduled for ' + fmtT(p.publish_at)); }); },
    blPreview: () => { const f = keep(); return busy('blPreview', async () => { B.preview = await api(`/api/blogs/${B.bid}/preview`, {body: f}); }); },
    blDelPost: d => { if(!confirm('Delete this post? This cannot be undone.')) return 'norender'; return busy('blDelPost', async () => { await api(`/api/blogs/${B.bid}/posts/${d.x}`, {method: 'DELETE'}); if(B.edit?.id === d.x) B.edit = null; await open(B.bid); }); },
    blImportToggle: () => { B.showImport = !B.showImport; },
    blImport: d => busy('blImport', async () => {
      const it = (S.items || []).find(i => String(i.id) === d.x); if(!it) throw new Error('Draft not found');
      const body = it.cs.body.replace(/^#\s+.*\n+/, '');  // the post title becomes the page h1
      B.edit = await api(`/api/blogs/${B.bid}/posts`, {body: {title: it.cs.title || it.title, body, tags: [it.cs.keyword || it.kw].filter(Boolean)}});
      B.showImport = false; await open(B.bid); toast('Imported as a draft. Review it, then publish.');
    }),
    blDomainToggle: () => { B.showDomain = !B.showDomain; },
    blDomainSet: () => busy('blDomainSet', async () => { const r = await api(`/api/blogs/${B.bid}/domain`, {body: {domain: val('bl_dom')}}); B.dns = r.dns; await open(B.bid); }),
    blDomainVerify: () => busy('blDomainVerify', async () => { const r = await api(`/api/blogs/${B.bid}/domain/verify`, {body: {}}); toast(r.domain.verified ? 'Domain connected' : r.domain.detail); await open(B.bid); }),
    blDomainRemove: () => busy('blDomainRemove', async () => { await api(`/api/blogs/${B.bid}/domain`, {method: 'DELETE'}); B.dns = null; await open(B.bid); }),
    blSettingsToggle: () => { B.showSettings = !B.showSettings; },
    blSettingsSave: () => busy('blSettingsSave', async () => {
      const links = val('bs_links').split('\n').map(l => l.split('|').map(s => s.trim())).filter(x => x[0] && x[1]).map(([label, url]) => ({label, url}));
      await api('/api/blogs/' + B.bid, {method: 'PATCH', body: {name: val('bs_name'), tagline: val('bs_tag'), author: val('bs_author'), description: val('bs_desc'), accent: val('bs_accent'), language: val('bs_lang'), links}});
      toast('Saved'); B.loaded = false; await load(true);
    }),
    blDelete: () => { if(!confirm(`Delete ${B.blog.name} and all its posts? This cannot be undone.`)) return 'norender'; return busy('blDelete', async () => { await api('/api/blogs/' + B.bid, {method: 'DELETE'}); B.bid = ''; B.blog = null; B.showSettings = false; B.loaded = false; await load(true); }); },
  });

  try{
    const grp = KEY_GROUPS.find(g => g[0].includes('Website')) || KEY_GROUPS[KEY_GROUPS.length - 1];
    for(const row of [['BLOG_BASE_DOMAIN', 'Free blog subdomains: wildcard domain (*.domain → this server)', '', 'blogs.youragency.com'], ['BLOG_CNAME_TARGET', 'Host customers point custom blog domains at', '', 'blogs.youragency.com']])
      if(!grp[1].some(r => r[0] === row[0])) grp[1].push(row);
  }catch(_){}

  VIEWS.hblog = vBlog;
  HOW.hblog = ['Publish to a fast, search-friendly blog hosted by your server.', ['Create a blog: it is live at once', 'Write or import a post, check SEO, publish', 'Connect your own domain when ready']];
  const g = NAV.find(x => x[0] === 'Content') || (NAV.push(['Content', []]), NAV[NAV.length - 1]);
  if(!g[1].some(e => e[0] === 'hblog')) g[1].unshift(['hblog', 'Content Publishing', 'pen']);
  try{ const h = (location.hash || '').slice(1); if(VIEWS[h]) S.view = h; }catch(_){}
  render();
})();
