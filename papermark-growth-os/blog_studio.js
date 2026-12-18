// ===================== Papermark · Blog studio =====================
// Any keyword or question in the app (AI prompts, question bank, keywords & ranks, keyword research) → "✍ Blog" →
// one queue here → draft with the master prompt (blog_routes ENGINE_*) → featured image (/api/blog-engine/image) →
// review & SEO gate → publish (hosted blog / WordPress / webhook).
// Settings are saved with the project: global in aiv().blog.cfg, per blog in item.cfg (a blank per-blog field inherits).
(function(){
  if(typeof blogS !== 'function') return;

  const IMG_PROMPT = `Featured image for a blog article.
Article: "{{title}}"
Topic / keyword: {{keyword}}
What it is about: {{excerpt}}
Brand: {{brand}} ({{industry}}), readers in {{country}}.

Show one clear, real-world scene a reader instantly connects with the topic: the product, place, people or result the article is about, never an abstract concept. One focal subject, uncluttered background, natural composition with calm negative space on one side so a headline can sit over it. Realistic materials and textures, true-to-life colours, sharp focus on the subject.
Look and lighting: {{style}}

No text, letters, numbers, logos, watermarks, signage, UI elements or borders. No distorted hands, faces or objects. No stock-photo clichés (handshakes, people pointing at screens, light bulbs).`;
  const IMG_VARS = ['title', 'keyword', 'question', 'excerpt', 'brand', 'industry', 'country', 'style'];
  const SIZES = [['1600x900', 'Blog hero 16:9 · 1600×900'], ['1200x630', 'Social card · 1200×630'], ['1920x1080', 'Full HD 16:9 · 1920×1080'], ['2400x1260', 'Retina social · 2400×1260'], ['1080x1080', 'Square · 1080×1080'], ['1200x1500', 'Portrait 4:5 · 1200×1500']];
  const LOOKS = ['Natural daylight, soft shadows', 'Bright studio softbox, clean backdrop', 'Warm golden-hour light', 'Moody low-key light, deep contrast', 'Architectural photography, wide angle', 'Overhead flat-lay, editorial styling', 'Minimal flat vector illustration in brand colours', 'Soft isometric 3D illustration'];
  const WORDS = [900, 1200, 1400, 1800, 2200, 2800];
  const RUN = new Set();  // blogs with a request in flight in this tab; a saved "busy" flag without one is stale

  const base = () => String(S.setup?.backend || '').replace(/\/+$/, '');
  const src = u => !u ? '' : /^https?:/.test(u) ? u : base() + u;
  const kb = n => n >= 1048576 ? (n / 1048576).toFixed(2) + ' MB' : Math.round(n / 1024) + ' KB';
  const words = md => typeof plain_words === 'function' ? plain_words(md) : String(md || '').split(/\s+/).filter(Boolean).length;
  const score = it => it.checks?.length ? Math.round(100 * it.checks.filter(c => c.ok).length / it.checks.length) : null;
  const kindOf = t => /\?$|^(how|what|why|which|when|where|who|is|are|can|does|do|should)\b/i.test(String(t).trim()) ? 'q' : 'k';
  const low = it => { const s = score(it); return s != null && s < cfg().minScore; };  // below the SEO score the studio requires
  const hue = s => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);

  function cfg(){
    const B = blogS(); const c = B.cfg = B.cfg || {};
    if(c.master == null) c.master = '';
    if(!c.minScore) c.minScore = 95;
    c.img = Object.assign({on: true, auto: true, prompt: IMG_PROMPT, style: LOOKS[0], size: '1600x900', fmt: 'webp', maxMb: 0.4, provider: 'auto'}, c.img || {});
    return c;
  }
  // The three blog prompts live in the prompt library (Skills & prompts → Prompts, "SEO · Content & Blog") so they can be
  // edited and versioned there; Blog studio settings edit the same entries. Tagged with blogKey because saving renames/un-built-ins them.
  const LIB = {master: 'Blog writer · master prompt', image: 'Blog featured image prompt', fix: 'Blog SEO auto-fix prompt'};
  const DEF = {image: IMG_PROMPT};  // master + fix come from the server (blog_routes ENGINE_STEPS, REVISE_PROMPT)
  let defLoading = false;
  const lib = k => (S?.prompts || []).find(p => p.blogKey === k);
  function seedLib(){
    if(!S) return;
    if(DEF.master == null && !defLoading && S.setup?.backend){ defLoading = true;
      blogApi('/api/blog-engine/defaults').then(j => { DEF.master = j.master_prompt; DEF.fix = j.fix_prompt; seedLib(); render(); }).catch(() => {}).finally(() => { defLoading = false; }); }
    S.prompts = S.prompts || [];
    const old = blogS().cfg || {};
    for(const k of ['fix', 'image', 'master']){
      const e = lib(k);
      // a never-edited seed (built-in, 1 version, not a migrated custom master) follows the server's current prompt,
      // so an old copy is never sent as if the user had edited it
      if(e && k !== 'image' && DEF[k] != null && e.builtIn && e.versions?.length === 1 && !(k === 'master' && String(old.master || '').trim()) && e.text !== DEF[k]){
        e.text = e.versions[0].text = DEF[k]; }
      if(e || DEF[k] == null) continue;
      const text = k === 'master' ? (String(old.master || '').trim() || DEF.master) : k === 'image' ? (old.img?.prompt || DEF.image) : DEF.fix;
      S.prompts.unshift({id: 'PR' + (++S.seq), blogKey: k, name: LIB[k], cat: 'SEO · Content & Blog', kinds: [], ctypes: [], funnel: '', text, llm: 'builtin', builtIn: true, versions: [{v: 1, at: nowIso(), text}], uses: 0});
    }
  }
  const libText = k => lib(k)?.text ?? (k === 'image' ? (blogS().cfg?.img?.prompt || IMG_PROMPT) : k === 'master' ? (blogS().cfg?.master || '') : '');
  const libSend = k => { const t = String(libText(k) || '').trim(); return !t || t === String(DEF[k] || '').trim() ? '' : t; };  // unchanged built-in → server's own
  const libEdited = k => libSend(k) !== '';
  // every other /api/blog-engine/draft caller (Content module writer, AI-visibility blog pipeline) sends the same library prompts
  window.blogPrompts = () => ({master_prompt: libSend('master'), fix_prompt: libSend('fix'), min_score: cfg().minScore});
  { const _es = typeof ensureSteps === 'function' ? ensureSteps : null; if(_es) ensureSteps = function(){ _es.apply(this, arguments); try{ seedLib(); }catch(_){} }; }
  const has = v => v !== '' && v != null;
  function eff(it){  // what this blog actually uses: its own value, else the studio default
    const c = cfg(), o = it.cfg || {}, oi = o.img || {};
    return {master: has(o.master) ? o.master : libSend('master'), words: +(has(o.words) ? o.words : blogS().words) || 1400,
      img: {...c.img, prompt: has(oi.prompt) ? oi.prompt : libText('image'), style: [c.img.style, oi.style].filter(Boolean).join('. '),
        size: has(oi.size) ? oi.size : c.img.size, fmt: has(oi.fmt) ? oi.fmt : c.img.fmt, maxMb: +(has(oi.maxMb) ? oi.maxMb : c.img.maxMb) || 0.4}};
  }
  const overrides = it => { const o = it.cfg || {}, oi = o.img || {}; return [has(o.master) && 'master prompt', has(o.words) && 'length', ...['prompt', 'style', 'size', 'fmt', 'maxMb'].filter(k => has(oi[k])).map(k => ({prompt: 'image prompt', style: 'image style', size: 'resolution', fmt: 'format', maxMb: 'file size'})[k])].filter(Boolean); };
  function imgPrompt(it){
    const e = eff(it), I = aivIdentity(), d = it.draft || {};
    const v = {title: d.title || it.q, keyword: d.primary_keyword || it.kw || it.q, question: it.q, excerpt: d.excerpt || d.meta_description || it.q,
      brand: I.name, industry: I.industry || 'business', country: I.country || 'the target market', style: e.img.style || 'natural, realistic editorial photography'};
    return e.img.prompt.replace(/\{\{(\w+)\}\}/g, (m, k) => v[k] ?? m);
  }

  // every blog is commercial (comparing options) or transactional (ready to buy): its own choice, else the AI-visibility question's intent
  const INTENT = {commercial: 'Commercial', transactional: 'Transactional'};
  const intentOf = it => INTENT[it.intent] ? it.intent : /^transactional$/i.test((aiv().prompts || []).find(p => blogNorm(p.q) === blogNorm(it.q))?.intent || '') ? 'transactional' : 'commercial';

  // ---------------------------------------------------------------- adding topics (from anywhere)
  blogAdd = function(text, from, kw){
    text = String(text || '').trim(); if(text.length < 3 || blogHas(text)) return null;
    const it = {id: 'BLG' + (++S.seq), q: text, kw: String(kw || '').trim(), src: from || 'Manual', stage: 'idea', at: nowIso(), log: [{at: nowIso(), msg: 'Added from ' + (from || 'manual')}]};
    blogS().items.unshift(it); return it;
  };
  // "✍ Generate blog" next to any keyword or question: opens the blog page and starts writing that topic
  const findQ = text => blogS().items.find(x => blogNorm(x.q) === blogNorm(text));
  window.blogBtn = (text, from, kw) => { if(!text) return ''; const it = findQ(text), done = !!it?.draft;
    return `<button class="btn sm ${done ? 'ghost' : 'ai'} bs-send" data-a="bsGo" data-q="${esc(text)}" data-src="${esc(from)}"${kw ? ` data-kw="${esc(kw)}"` : ''} title="${done ? 'Open this blog' : 'Write a blog on this and open the blog page'}">${done ? '✓ Open blog' : '✍ Generate blog'}</button>`; };

  // Live Google ranks keeps its keywords on the server (rank_routes): load this site's once per page load / project switch
  let RK = null, RKdom = '';
  const siteDom = () => String(S.project?.domain || '').toLowerCase().replace(/^https?:\/\/|\/.*$/g, '').replace(/^www\./, '');
  async function loadRank(){
    RK = []; RKdom = siteDom();
    try{ const ps = (await blogApi('/api/rank/projects')).projects || [];
      for(const p of ps.filter(p => !RKdom || String(p.domain).replace(/^www\./, '') === RKdom)) RK.push(...((await blogApi('/api/rank/projects/' + p.id)).rows || []));
    }catch(_){}
    render();
  }
  function research(){  // every generated question and keyword not yet in the studio
    const out = [], seen = new Set(), push = (text, from, kind, kw, note) => { text = String(text || '').trim(); const n = blogNorm(text); if(text.length < 3 || seen.has(n) || blogHas(text)) return; seen.add(n); out.push({text, from, kind, kw: kw || '', note: note || ''}); };
    try{ (aiv().prompts || []).forEach(p => push(p.q, 'AI prompts', 'q', '', p.intent)); }catch(_){}
    try{ blogGapsAll().forEach(([q, from]) => push(q, from, 'q')); }catch(_){}
    (S.keywords || []).forEach(k => push(k.kw, 'Keywords & ranks', 'k', k.kw, k.pos ? 'position ' + k.pos : ''));
    (RK || []).forEach(r => { const k = kindOf(r.keyword); push(r.keyword, 'Live Google ranks', k, k === 'k' ? r.keyword : '', [r.position ? 'position ' + r.position : 'not ranking yet', r.volume ? r.volume + '/mo' : ''].filter(Boolean).join(' · ')); });
    try{ (aiv().play?.bank?.result?.questions || []).forEach(Q => push(Q.question, 'Question bank', 'q', '', Q.intent || '')); }catch(_){}
    try{ kwGap().filter(x => x.relevance === 'High').forEach(x => { const k = kindOf(x.kw); push(x.kw, 'Competitor gap', k, k === 'k' ? x.kw : '', x.comp); }); }catch(_){}
    (S.kwi?.primaries || []).forEach(p => { push(p.kw, 'Keyword research', 'k', p.kw, p.intent);
      Object.entries(p.children || {}).forEach(([g, arr]) => (arr || []).forEach(k => { const q = /\?$/.test(k) || /question/i.test(g); push(k, 'Keyword research · ' + g, q ? 'q' : 'k', q ? '' : k); })); });
    return out;
  }
  // AI picks topics when the user gives none: gaps where competitors/AI answers win first, then near-page-1 keywords, then the rest
  function autoPick(n){
    const kw = Object.fromEntries((S.keywords || []).map(k => [blogNorm(k.kw), k]));
    const rank = x => { const k = kw[blogNorm(x.text)];
      return /gap|audit|fix pack/i.test(x.from) ? 100 : x.from === 'AI prompts' ? 80 : k && k.pos >= 4 && k.pos <= 30 ? 70 + Math.min(20, (k.vol || 0) / 500) : x.kind === 'q' ? 50 : 30; };
    return research().map(x => [x, rank(x)]).sort((a, b) => b[1] - a[1]).slice(0, n).map(([x]) => x);
  }


  // ---------------------------------------------------------------- write, image, publish
  blogDraft = async function(id){
    const it = blogS().items.find(x => x.id === id); if(!it || RUN.has(id)) return;
    const e = eff(it), ctx = blogCtx(); RUN.add(id); it.busy = 'Writing'; it.err = ''; render();
    try{
      const j = await blogApi('/api/blog-engine/draft', {question: it.q, keyword: it.kw || '', intent: intentOf(it), title: it.title || '', secondary: it.sec || [], lsi: it.lsi || [], custom: it.custom || [], related: blogRelated(it.q), cited: blogCited(it.q), ...ctx,
        rules: [ctx.rules, it.notes].filter(Boolean).join('\n'), words: e.words, master_prompt: e.master, fix_prompt: libSend('fix'), min_score: cfg().minScore, language: aiv().settings.lang});
      const cover = it.img?.url ? {cover: it.img.url, cover_alt: it.draft?.cover_alt || j.draft.title} : {};
      Object.assign(it, {draft: {...j.draft, ...cover}, checks: j.checks, research: j.research, model: j.model, promptUsed: j.prompt, stage: 'review', drafted: j.at});
      it.log.push({at: nowIso(), msg: `Drafted with ${j.model} · ${j.prompt === 'master' ? 'your master prompt' : 'built-in prompt'} · ~${e.words} words · SEO ${j.score}/100${j.revisions ? ` after ${j.revisions} auto-fix${j.revisions > 1 ? 'es' : ''}` : ''}`});
    }catch(err){ it.err = err.message; it.log.push({at: nowIso(), msg: 'Draft failed: ' + err.message}); toast('Draft failed: ' + err.message); }
    RUN.delete(id); it.busy = null; save(); render();
    if(!it.err && e.img.on && e.img.auto && !it.img) await blogImage(id);
  };
  async function blogImage(id){
    const it = blogS().items.find(x => x.id === id); if(!it || RUN.has(id)) return;
    const e = eff(it), [w, h] = e.img.size.split('x').map(Number), prompt = imgPrompt(it);
    RUN.add(id); it.busy = 'Creating image'; render();
    try{
      const r = await blogApi('/api/blog-engine/image', {prompt, width: w, height: h, format: e.img.fmt, max_mb: e.img.maxMb, provider: e.img.provider});
      it.img = {...r, prompt, at: nowIso()};
      if(it.draft){ it.draft.cover = r.url; it.draft.cover_alt = it.draft.cover_alt || it.draft.title; }
      it.log.push({at: nowIso(), msg: `Image ${r.width}×${r.height} ${r.format.toUpperCase()} · ${kb(r.bytes)}${r.fits ? '' : ' (could not reach the size cap)'} · ${r.model}`});
    }catch(err){ it.log.push({at: nowIso(), msg: 'Image failed: ' + err.message}); toast('Image failed: ' + err.message); }
    RUN.delete(id); it.busy = null; save(); render();
  }
  // ---------------------------------------------------------------- where a blog goes: every destination the backend can publish to
  const DEST = {hosted: 'Papermark blog', wordpress: 'WordPress', ghost: 'Ghost', shopify: 'Shopify blog', webhook: 'Webhook · Zapier, Make, n8n or your own site', repo: 'Website repo · GitHub / GitLab pull request', download: 'Download · HTML + Markdown'};
  function destOpts(){  // [value, label, connected, what to set up]
    const D = blogS().dests || {}, hosted = D.hosted || [];
    return [...(hosted.length ? hosted.map(h => ['hosted:' + h.id, 'Papermark blog · ' + h.name, true]) : [['hosted', DEST.hosted, false, 'create one in ⚙ Settings']]),
      ...[['wordpress', 'WP_URL, WP_USER, WP_APP_PASSWORD'], ['ghost', 'GHOST_URL, GHOST_ADMIN_KEY'], ['shopify', 'SHOPIFY_STORE, SHOPIFY_TOKEN, SHOPIFY_BLOG_ID'], ['webhook', 'BLOG_WEBHOOK_URL'], ['repo', 'Setup → Website code']]
        .map(([k, need]) => [k, DEST[k], !!D[k]?.ready, need]), ['download', DEST.download, true]];
  }
  const defTo = () => { const B = blogS(); return B.dest === 'hosted' ? 'hosted:' + B.blogId : B.dest; };
  const pick = v => { const o = destOpts(); return [v, defTo()].find(x => o.some(y => y[0] === x && y[2])) || o.find(y => y[2])[0]; };
  const pubTo = it => pick(it.pubTo);
  const destName = v => { const k = String(v || '').split(':')[0]; return k === 'hosted' ? (destOpts().find(o => o[0] === v)?.[1] || DEST.hosted) : (DEST[k] || k).split(' · ')[0]; };
  const destSel = (v, attrs) => { const o = destOpts(), off = o.filter(x => !x[2]);
    return `<select class="bs-dsel" ${attrs} aria-label="Publish to"><optgroup label="Connected">${o.filter(x => x[2]).map(x => opt(x[0], x[1], v)).join('')}</optgroup>${off.length ? `<optgroup label="Not connected · add in API keys">${off.map(x => `<option disabled>${esc(x[1])} (${esc(x[3])})</option>`).join('')}</optgroup>` : ''}</select>`; };

  async function download(it){
    const d = it.draft, slug = d.slug || 'blog';
    try{
      const j = await blogApi('/api/blog-engine/html', {draft: d, identity: blogIdent()});
      const img = (j.document.match(/property="og:image" content="([^"]+)"/) || [])[1];
      const fm = ['---', ['title', d.title], ['meta_title', d.meta_title], ['description', d.meta_description], ['slug', slug], ['category', INTENT[intentOf(it)]], ['date', new Date().toISOString()], ['tags', d.tags || []], ['image', img], ['image_alt', d.cover_alt]]
        .map(x => typeof x === 'string' ? x : x[1] ? `${x[0]}: ${JSON.stringify(x[1])}` : '').filter(Boolean).join('\n');
      const faq = (d.faq || []).length ? '\n\n## Frequently asked questions\n\n' + d.faq.map(f => `### ${f.q}\n\n${f.a}`).join('\n\n') : '';
      await saveFile(slug + '.html', j.document); await saveFile(slug + '.md', `${fm}\n---\n\n${d.markdown}${faq}\n`);
      if(it.stage === 'review') it.stage = 'ready';
      it.log.push({at: nowIso(), msg: `Downloaded ${slug}.html and ${slug}.md`});
    }catch(err){ toast('Download failed: ' + err.message); }
    save(); render();
  }

  // One publish for the list, the preview and the editor: SEO gate, the blog's own destination, update-in-place, then track the question.
  async function publishTo(id, mode){
    mode = mode || 'publish';
    const B = blogS(), it = B.items.find(x => x.id === id); if(!it?.draft || RUN.has(id)) return;
    const to = pubTo(it), [dest, blogId = ''] = to.split(':'), bl = blogBlocking(it);
    if(mode !== 'draft' && (bl.length || low(it))){ toast(bl.length ? 'Fix first: ' + bl.map(c => c.check).join('; ') : `SEO score ${score(it)}: needs ${cfg().minScore}+ to publish. Press Auto-fix.`); return; }
    if(dest === 'download') return download(it);
    const at = mode === 'schedule' ? document.getElementById('bpAt_' + id)?.value : ''; if(mode === 'schedule' && !at){ toast('Pick a date and time to schedule'); return; }
    const same = it.dest === to || (it.dest === dest && blogId === B.blogId);  // older posts stored just "hosted"
    RUN.add(id); it.busy = mode === 'draft' ? 'Saving draft' : 'Publishing'; render();
    try{
      const r = await blogApi('/api/blog-engine/publish', {destination: dest, mode, draft: it.draft, identity: blogIdent(), blog_id: blogId, remote_id: same ? it.remoteId || '' : '', publish_at: at ? new Date(at).toISOString() : ''});
      Object.assign(it, {dest: to, remoteId: r.remote_id, url: r.url || (same ? it.url : ''), prUrl: r.pr_url || '', stage: mode === 'publish' ? 'published' : mode === 'schedule' ? 'scheduled' : 'ready', publishedAt: mode === 'publish' ? nowIso() : it.publishedAt, scheduledFor: at || null});
      it.log.push({at: nowIso(), msg: `${mode === 'draft' ? 'Saved as draft' : mode === 'schedule' ? 'Scheduled' : same && it.publishedAt ? 'Published / updated' : 'Published'} on ${destName(to)}${r.url ? ' · ' + r.url : ''}${r.pr_url ? ' · pull request ' + r.pr_url : ''}`});
      if(mode !== 'draft'){ aivAdd(it.q, {src: 'Blog pipeline', tags: ['published blog']}); const Q = aiv().play?.bank?.result?.questions?.find(x => blogNorm(x.question) === blogNorm(it.q)); if(Q && r.url) Q.landing_page = r.url; }
      toast(dest === 'repo' ? 'Pull request opened: it goes live after the repo checks pass' : mode === 'draft' ? `Draft saved on ${destName(to)}` : mode === 'schedule' ? 'Scheduled' : `Live on ${destName(to)}: tracking this question in AI visibility`);
    }catch(err){ it.log.push({at: nowIso(), msg: 'Publish failed: ' + err.message}); toast('Publish failed: ' + err.message); }
    RUN.delete(id); it.busy = null; save(); render();
  }
  blogPublish = publishTo;

  const PREV = new Map();  // blog id → {k, html}: the article rendered by the server, kept until the text changes
  async function loadPrev(it){
    const d = it.draft, k = d.title + '\n' + d.markdown; if(PREV.get(it.id)?.k === k) return;
    PREV.set(it.id, {k, html: ''});
    try{ PREV.set(it.id, {k, html: (await blogApi('/api/blog-engine/html', {draft: {...d, cover: ''}, identity: blogIdent()})).html}); }
    catch(err){ PREV.set(it.id, {k, html: `<p class="bs-err">Preview failed: ${esc(err.message)}</p>`}); }
    render();
  }
  async function blogFix(id){
    const it = blogS().items.find(x => x.id === id); if(!it?.draft || RUN.has(id)) return;
    const ctx = blogCtx(), before = score(it); RUN.add(id); it.busy = 'Raising SEO score'; render();
    try{
      const j = await blogApi('/api/blog-engine/fix', {draft: it.draft, identity: ctx.identity, pages: aivPages().map(p => p.url), competitors: ctx.competitors,
        words: eff(it).words, sources: it.research?.sources, question: it.q, keyword: it.kw || it.draft.primary_keyword, min_score: cfg().minScore, fix_prompt: libSend('fix')});
      it.draft = {...j.draft, cover: it.draft.cover, cover_alt: it.draft.cover_alt}; it.checks = j.checks;
      it.log.push({at: nowIso(), msg: `Auto-fix: SEO ${before} → ${j.score}/100`});
      toast(j.score >= cfg().minScore ? `SEO score ${j.score}/100` : `SEO score ${j.score}/100: what is left needs your facts (see the checks)`);
    }catch(err){ toast('Auto-fix failed: ' + err.message); }
    RUN.delete(id); it.busy = null; save(); render();
  }

  // ---------------------------------------------------------------- view
  const STAGE = {idea: ['Idea', ''], review: ['In review', 'warn'], ready: ['Ready', 'ok'], scheduled: ['Scheduled', 'info'], published: ['Published', 'ok']};
  const stagePill = it => it.busy ? `<span class="bs-pill run">${esc(it.busy)}…</span>` : it.stage === 'review' && blogBlocking(it).length ? `<span class="bs-pill bad">${blogBlocking(it).length} to fix</span>` : `<span class="bs-pill ${STAGE[it.stage]?.[1] || ''}">${STAGE[it.stage]?.[0] || esc(it.stage)}</span>`;
  const field = (label, inner, hint) => `<label class="bs-f"><span>${label}${hint ? `<em>${hint}</em>` : ''}</span>${inner}</label>`;
  const kwList = (it, k, label, hint, ph) => field(label, `<input type="text" data-ch="bsKwl" data-x="${it.id}" data-k="${k}" value="${esc((it[k] || []).join(', '))}" placeholder="${ph} · comma separated">`, hint);

  function cover(it, big){
    const u = it.img?.url || it.draft?.cover, h = hue(it.kw || it.q);
    if(u) return `<div class="bs-cover${big ? ' big' : ''}" style="aspect-ratio:${(it.img ? it.img.width + '/' + it.img.height : '16/9')}"><img src="${esc(src(u))}" alt="${esc(it.draft?.cover_alt || '')}" loading="lazy"></div>`;
    return `<div class="bs-cover empty${big ? ' big' : ''}" style="--h:${h}"><span>${esc(it.kw || it.q)}</span>${it.busy === 'Creating image' ? '<i>Creating image…</i>' : ''}</div>`;
  }

  const ring = (it, big) => { const s = score(it); if(s == null) return `<span class="bs-ring none" title="Scored after the blog is written">–</span>`;
    return `<button class="bs-ring${low(it) ? ' low' : ''}${big ? ' big' : ''}" style="--s:${s}" ${low(it) ? `data-a="bsFix" data-x="${it.id}" title="Below ${cfg().minScore}: click to auto-fix"` : `data-a="bsPrev" data-x="${it.id}" title="SEO score ${s}/100"`}><b>${s}</b></button>`; };
  const spin = t => `<span class="bs-run"><i></i>${t}…</span>`;

  // One row per blog: title → Generate blog → Generate image → SEO score → Publish to [dropdown]
  function row(it){
    const d = it.draft, busy = !!it.busy, chk = (S.ui.bsChk || {})[it.id], img = it.img || (d?.cover ? {url: d.cover} : null), live = it.stage === 'published' || it.stage === 'scheduled';
    const content = it.busy === 'Writing' || it.busy === 'Raising SEO score' ? spin(it.busy === 'Writing' ? 'Writing' : 'Fixing')
      : d ? `<span class="bs-done">✓ ${words(d.markdown).toLocaleString()} words</span><span class="bs-mini"><button class="bs-link" data-a="bsPrev" data-x="${it.id}">Preview</button></span>`
      : `<button class="btn pri sm" data-a="blogDraft" data-x="${it.id}" ${busy ? 'disabled' : ''}>✍ Generate blog</button>${it.err ? `<span class="bs-err" title="${esc(it.err)}">Last try failed</span>` : `<span class="bs-mini">~${eff(it).words} words</span>`}`;
    const image = it.busy === 'Creating image' ? spin('Creating')
      : img ? `<span class="bs-done">✓ ${it.img?.width ? `${it.img.width}×${it.img.height} · ${kb(it.img.bytes)}` : 'Image set'}</span><span class="bs-mini"><button class="bs-link" data-a="bsImg" data-x="${it.id}" ${busy ? 'disabled' : ''}>New image</button></span>`
      : `<button class="btn sm" data-a="bsImg" data-x="${it.id}" ${busy ? 'disabled' : ''}>🖼 Generate image</button><span class="bs-mini">${eff(it).img.size.replace('x', '×')}</span>`;
    const pub = it.busy === 'Publishing' || it.busy === 'Saving draft' ? spin(it.busy)
      : live ? `<span class="bs-live"><i></i>${it.stage === 'scheduled' ? 'Scheduled' : 'Live'} · ${esc(destName(it.dest))}</span><span class="bs-mini">${it.url ? `<a class="bs-link" href="${esc(it.url)}" target="_blank" rel="noopener">View ↗</a>` : ''}<button class="bs-link" data-a="blogPub" data-x="${it.id}" data-m="publish" ${busy || low(it) ? 'disabled' : ''}>Update</button></span>`
      : `<span class="bs-pubc">${destSel(pubTo(it), `data-ch="bsTo" data-x="${it.id}" ${d ? '' : 'disabled'}`)}<button class="btn ok sm" data-a="blogPub" data-x="${it.id}" data-m="publish" ${!d || busy || low(it) || blogBlocking(it).length ? 'disabled' : ''} title="${!d ? 'Generate the blog first' : low(it) ? `SEO score must be ${cfg().minScore}+` : ''}">Publish</button></span>`;
    return `<div class="bs-tr${chk ? ' on' : ''}${busy ? ' is-busy' : ''}" role="row">
      <label class="bs-cb"><input type="checkbox" data-ch="bsChk" data-x="${it.id}" ${chk ? 'checked' : ''} aria-label="Select"></label>
      <div class="bs-blog"><button class="bs-th" data-a="${d ? 'bsPrev' : 'bsOpen'}" data-x="${it.id}" aria-label="Open">${cover(it)}</button>
        <div class="bs-bt"><button class="bs-ttl" data-a="${d ? 'bsPrev' : 'bsOpen'}" data-x="${it.id}">${esc(d?.title || it.title || it.q)}</button>
        <div class="bs-sub">${stagePill(it)}<span class="bs-k ${kindOf(it.q)}">${kindOf(it.q) === 'q' ? 'Q' : 'K'}</span><span class="bs-cat ${intentOf(it)}">${INTENT[intentOf(it)]}</span><span class="bs-kind">${d ? 'Answers: ' + esc(it.q) : esc(it.src)}</span>${overrides(it).length ? '<span class="bs-kind" title="Has its own settings">⚙</span>' : ''}</div></div></div>
      <div class="bs-step" data-h="Content">${content}</div>
      <div class="bs-step" data-h="Image">${image}</div>
      <div class="bs-step c" data-h="SEO">${ring(it)}</div>
      <div class="bs-step" data-h="Publish">${pub}</div>
      <div class="bs-more"><details class="more-menu"><summary class="btn ghost sm" aria-label="More actions" title="More actions">⋯</summary><div class="more-menu-panel"><button data-a="bsOpen" data-x="${it.id}">Edit & settings</button>${d ? `<button data-a="blogDraft" data-x="${it.id}" ${busy ? 'disabled' : ''}>Rewrite</button><button data-a="kitOpen" data-x="${it.id}">Off-page kit</button>` : ''}<button class="danger" data-a="bsDel" data-x="${it.id}">Remove from studio</button></div></details></div></div>`;
  }

  // "They can see it": Google result, social card, the article as readers get it, and publish, all in one drawer
  function drawer(it){
    const d = it.draft; if(!d) return ''; loadPrev(it);
    const P = PREV.get(it.id), I = aivIdentity(), host = String(I.domain || 'yoursite.com').replace(/^https?:\/\/|\/.*$/g, ''), live = it.stage === 'published';
    const mt = d.meta_title || d.title, md = d.meta_description || d.excerpt || '', u = it.img?.url || d.cover;
    const cnt = (n, max, min) => `<em class="${n > max || n < min ? 'bad' : ''}">${n}/${max}</em>`;
    return `<div class="bs-scrim" data-a="bsPrev" data-x=""></div><aside class="bs-drawer" role="dialog" aria-label="Blog preview">
      <header class="bs-dh"><div>${stagePill(it)}<h2>${esc(d.title)}</h2><p>Answers: ${esc(it.q)}</p></div><button class="btn ghost sm" data-a="bsPrev" data-x="" aria-label="Close">✕</button></header>
      <div class="bs-dbar">${ring(it, true)}<div class="bs-dmeta"><b>${low(it) ? `Needs ${cfg().minScore}+ to publish` : 'Ready to publish'}</b><span>${words(d.markdown).toLocaleString()} words · ${(d.faq || []).length} FAQs · ${esc(it.model || '')}</span></div>
        <span style="flex:1"></span>${low(it) ? `<button class="btn pri sm" data-a="bsFix" data-x="${it.id}" ${it.busy ? 'disabled' : ''}>✨ Auto-fix</button>` : ''}<button class="btn ghost sm" data-a="bsOpen" data-x="${it.id}">✎ Edit</button>
        <button class="btn ghost sm" data-a="bsImg" data-x="${it.id}" ${it.busy ? 'disabled' : ''}>${it.busy === 'Creating image' ? 'Creating…' : u ? '↻ New image' : '🖼 Generate image'}</button></div>
      <div class="bs-dpub">${destSel(pubTo(it), `data-ch="bsTo" data-x="${it.id}"`)}<button class="btn ok sm" data-a="blogPub" data-x="${it.id}" data-m="publish" ${it.busy || low(it) || blogBlocking(it).length ? 'disabled' : ''}>${live && it.dest === pubTo(it) ? '↻ Update' : 'Publish now'}</button>
        <input type="datetime-local" id="bpAt_${it.id}" aria-label="Publish date"><button class="btn sm" data-a="blogPub" data-x="${it.id}" data-m="schedule" ${it.busy || low(it) ? 'disabled' : ''}>Schedule</button><button class="btn ghost sm" data-a="blogPub" data-x="${it.id}" data-m="draft" ${it.busy ? 'disabled' : ''}>Save as draft</button>
        ${it.url ? `<a class="bs-link" href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.url.replace(/^https?:\/\//, ''))} ↗</a>` : ''}</div>
      <div class="bs-dgrid"><section><h4>Google result ${cnt(mt.length, 60, 30)} ${cnt(md.length, 160, 120)}</h4>
          <div class="bs-serp"><div class="bs-surl"><i>${esc(host[0] || 'W').toUpperCase()}</i><span><b>${esc(I.name || host)}</b>${esc(host)} › blog › ${esc(d.slug || '')}</span></div><h3>${esc(mt.length > 60 ? mt.slice(0, 58) + '…' : mt)}</h3><p>${esc(md.length > 160 ? md.slice(0, 157) + '…' : md)}</p></div></section>
        <section><h4>Social share</h4><div class="bs-og">${u ? `<img src="${esc(src(u))}" alt="">` : '<div class="bs-og0">No image yet</div>'}<div><span>${esc(host.toUpperCase())}</span><b>${esc(mt)}</b><p>${esc(md)}</p></div></div></section></div>
      <article class="bs-read">${u ? `<img class="bs-hero-img" src="${esc(src(u))}" alt="${esc(d.cover_alt || '')}">` : ''}<h1>${esc(d.title)}</h1>
        ${P?.html ? P.html : '<p class="bs-mini">Rendering…</p>'}
        ${(d.faq || []).length ? `<h2>Frequently asked questions</h2>${d.faq.map(f => `<details><summary>${esc(f.q)}</summary><p>${esc(f.a)}</p></details>`).join('')}` : ''}</article></aside>`;
  }

  const libBox = (k, title, rows, hint) => { const p = lib(k), t = libText(k), edited = libEdited(k);
    const open = (S.ui.bsLibOpen || {})[k] ?? edited;  // remembered: the app re-renders often and a plain <details> would snap shut
    return `<details class="bs-adv bs-lib" ${open ? 'open' : ''}><summary data-a="bsLibTog" data-x="${k}" data-o="${open ? 1 : 0}">${title} <em>${edited ? '● your version' : '○ built-in'}${p ? ' · v' + p.versions.length : ''}</em></summary>
      ${t ? `<textarea class="bs-mono" rows="${rows}" data-ch="bsLib" data-k="${k}">${esc(t)}</textarea>` : '<p class="bs-hint">Loading the built-in prompt…</p>'}
      <div class="bs-hint">${hint}</div><div class="bs-row">${edited ? `<button class="btn ghost sm" data-a="bsLibReset" data-x="${k}">Reset to built-in</button>` : ''}<button class="btn ghost sm" data-a="bsLibOpen" data-x="${k}">Open in prompt library ↗</button></div></details>`; };
  function settings(){
    const c = cfg(), i = c.img, D = blogS().dests, B = blogS(), hosted = D?.hosted || [];
    const dest = (k, t, ready, sub) => `<label class="${B.dest === k ? 'on' : ''}"><span class="row" style="gap:6px;align-items:center"><input type="radio" name="bpdest" data-ch="blogDest" data-x="${k}" ${B.dest === k ? 'checked' : ''}><b>${t}</b><span class="aiv-pill ${ready ? 'ok' : 'warn'}">${ready ? 'Connected' : 'Not set up'}</span></span><span class="faint">${sub}</span></label>`;
    return `<section class="bs-panel"><header class="bs-ph"><div><h2>Studio settings</h2><p>Saved with this project and used for every blog. Any blog can override them in its own settings.</p></div><button class="btn ghost sm" data-a="bsSettings">Done</button></header>
      <div class="bs-cols">
      <div class="bs-sec"><h4>Writing</h4>
        <p class="bs-hint">The 3 blog prompts are saved in <button class="bs-link" data-a="bsLibOpen" data-x="master">Skills & prompts → Prompts</button> (SEO · Content & Blog). Edit them here or there, with version history.</p>
        ${libBox('master', 'Prompt 1 · Blog writer (master prompt)', 9, `Replaces only the writing instructions: your keywords, site pages, competitors and live Google research are always sent with it, and the AI always returns title, meta, slug, FAQ and article. Variables: ${['name', 'domain', 'country', 'question', 'keyword', 'words', 'audience', 'language'].map(v => `<code>{${v}}</code>`).join(' ')}`)}
        ${libBox('fix', 'Prompt 3 · SEO auto-fix', 7, `Sent when a blog scores below ${c.minScore}: the AI fixes only the failed checks. Variables: ${['score', 'target', 'failed', 'pages'].map(v => `<code>{${v}}</code>`).join(' ')}`)}
        <div class="bs-2">${field('Length', `<select data-ch="blogWords">${WORDS.map(n => opt(String(n), '~' + n + ' words', String(B.words))).join('')}</select>`)}
          ${field('Minimum SEO score', `<select data-ch="bsCfg" data-k="minScore">${[90, 95, 100].map(n => opt(String(n), n + ' / 100', String(c.minScore))).join('')}</select>`, 'AI revises until it gets there')}</div>
        <h4>Publish to <em>default for new blogs · each blog can pick its own</em></h4><div class="bp-dest bs-dest">
          ${dest('hosted', 'Hosted blog', hosted.length > 0, hosted.length ? `<select data-ch="blogHosted">${hosted.map(h => opt(h.id, h.name + ' — ' + h.url.replace(/^https?:\/\//, ''), B.blogId)).join('')}</select>` : `<span>Fast, SEO-ready, hosted by Papermark.</span><button class="btn sm pri" data-a="blogMakeHosted" style="align-self:flex-start;margin-top:4px">Create hosted blog</button>`)}
          ${dest('wordpress', 'WordPress', !!D?.wordpress?.ready, D?.wordpress?.ready ? esc(D.wordpress.site) : 'Add WP_URL, WP_USER and an application password in API keys')}
          ${dest('ghost', 'Ghost', !!D?.ghost?.ready, D?.ghost?.ready ? esc(D.ghost.site) : 'Add GHOST_URL and GHOST_ADMIN_KEY (Ghost Admin → Integrations) in API keys')}
          ${dest('shopify', 'Shopify blog', !!D?.shopify?.ready, D?.shopify?.ready ? esc(D.shopify.store) : 'Add SHOPIFY_STORE, SHOPIFY_TOKEN (Admin API, write_content) and SHOPIFY_BLOG_ID in API keys')}
          ${dest('webhook', 'Your website (webhook)', !!D?.webhook?.ready, D?.webhook?.ready ? esc(D.webhook.url) : 'Add BLOG_WEBHOOK_URL in API keys')}
          ${dest('repo', 'Website repo (Git + CI/CD)', !!D?.repo?.ready, D?.repo?.ready ? esc(D.repo.repo) + ' · ' + esc(D.repo.dir) + ' · pull request, merged after checks pass' : D?.repo?.connected ? 'No posts folder found: set it in Setup → Website code' : 'Connect GitHub or GitLab in Setup → Website code')}</div></div>
      <div class="bs-sec"><h4>Featured image</h4>
        <label class="bs-tog"><input type="checkbox" data-ch="bsCfg" data-k="img.on" ${i.on ? 'checked' : ''}> AI makes a featured image for every blog</label>
        <div class="bs-2">${field('Size', `<select data-ch="bsCfg" data-k="img.size">${SIZES.map(([v, l]) => opt(v, l, i.size)).join('')}${SIZES.some(([v]) => v === i.size) ? '' : opt(i.size, i.size.replace('x', '×') + ' (custom)', i.size)}</select>`)}
          ${field('Max file size', `<span class="bs-unit"><input type="number" min="0.03" max="20" step="0.05" data-ch="bsCfg" data-k="img.maxMb" value="${i.maxMb}"><b>MB</b></span>`)}</div>
        ${field('Look', `<input type="text" data-ch="bsCfg" data-k="img.style" value="${esc(i.style)}" placeholder="e.g. warm daylight, minimal, brand teal accents">`, 'pick one or type your own')}
        <div class="bs-chips">${LOOKS.map(l => `<button class="bs-chip${i.style === l ? ' on' : ''}" data-a="bsLook" data-x="${esc(l)}">${esc(l)}</button>`).join('')}</div>
        <details class="bs-adv"><summary>Advanced</summary>
          <div class="bs-3">${field('Custom size', `<input type="text" data-ch="bsCfg" data-k="img.size" value="${esc(i.size)}" placeholder="1600x900">`, 'w×h px')}
          ${field('Format', `<select data-ch="bsCfg" data-k="img.fmt">${[['webp', 'WebP (smallest)'], ['jpeg', 'JPEG'], ['png', 'PNG']].map(([v, l]) => opt(v, l, i.fmt)).join('')}</select>`)}
          ${field('Image AI', `<select data-ch="bsCfg" data-k="img.provider">${[['auto', 'Auto'], ['gemini', 'Gemini'], ['openai', 'OpenAI']].map(([v, l]) => opt(v, l, i.provider)).join('')}</select>`)}</div>
          <label class="bs-tog"><input type="checkbox" data-ch="bsCfg" data-k="img.auto" ${i.auto ? 'checked' : ''}> Make the image right after the article is written</label>
          </details>
        ${libBox('image', 'Prompt 2 · Featured image', 10, `Filled in per blog. Variables: ${IMG_VARS.map(v => `<code>{{${v}}}</code>`).join(' ')} · cropped to the exact size, then compressed until it fits the file size.`)}</div>
      </div></section>`;
  }

  function picker(){
    const all = research(), q = (S.ui.bsQ || '').toLowerCase(), kind = S.ui.bsKind || 'all', sel = S.ui.bsSel || (S.ui.bsSel = {});
    const rows = all.filter(x => (kind === 'all' || x.kind === kind) && (!q || x.text.toLowerCase().includes(q)));
    const n = rows.filter(x => sel[x.text]).length, cnt = k => all.filter(x => x.kind === k).length;
    return `<section class="bs-panel"><header class="bs-ph"><div><h2>Add from your research</h2><p>Every question and keyword the app has generated that is not in the studio yet. You can also press <b>✍ Blog</b> next to any of them on its own page.</p></div><button class="btn ghost sm" data-a="bsPicker">Close</button></header>
      <div class="bs-row bs-pickbar"><div class="bs-seg">${[['all', 'All', all.length], ['q', 'Questions', cnt('q')], ['k', 'Keywords', cnt('k')]].map(([k, l, c]) => `<button class="${kind === k ? 'on' : ''}" data-a="ui" data-k="bsKind" data-x="${k}">${l} <b>${c}</b></button>`).join('')}</div>
        <input type="search" data-ch="ui" data-k="bsQ" value="${esc(S.ui.bsQ || '')}" placeholder="Filter…" aria-label="Filter research"><span style="flex:1"></span>
        <button class="btn ghost sm" data-a="bsPickAll" data-x="1">Select shown</button><button class="btn ghost sm" data-a="bsPickAll" data-x="0">Clear</button><button class="btn pri sm" data-a="bsAddPicked" ${n ? '' : 'disabled'}>Add ${n || ''} to studio</button></div>
      <div class="bs-list">${rows.slice(0, 300).map(x => `<label class="bs-li"><input type="checkbox" data-ch="bsSel" data-x="${esc(x.text)}" ${sel[x.text] ? 'checked' : ''}><span class="bs-k ${x.kind}">${x.kind === 'q' ? 'Q' : 'K'}</span><span class="bs-t">${esc(x.text)}</span><span class="bs-from">${esc(x.from)}${x.note ? ' · ' + esc(x.note) : ''}</span></label>`).join('') || '<p class="bs-empty">Nothing new. Generate buyer questions in AI visibility or research keywords first.</p>'}</div></section>`;
  }

  function editor(it){
    const d = it.draft, e = eff(it), o = it.cfg || {}, oi = o.img || {}, c = cfg(), bl = d ? blogBlocking(it) : [], s = score(it), busy = !!it.busy, stop = busy || bl.length || low(it);
    const img = it.img, [w, h] = e.img.size.split('x');
    const pubBtns = !d ? '' : it.stage !== 'published'
      ? `${destSel(pubTo(it), `data-ch="bsTo" data-x="${it.id}"`)}<button class="btn ok sm" data-a="blogPub" data-x="${it.id}" data-m="publish" ${stop ? 'disabled' : ''}>Publish now</button><input type="datetime-local" id="bpAt_${it.id}" aria-label="Publish date"><button class="btn sm" data-a="blogPub" data-x="${it.id}" data-m="schedule" ${stop ? 'disabled' : ''}>Schedule</button><button class="btn ghost sm" data-a="blogPub" data-x="${it.id}" data-m="draft" ${busy ? 'disabled' : ''}>Save as draft on site</button>`
      : `${destSel(pubTo(it), `data-ch="bsTo" data-x="${it.id}"`)}<button class="btn sm" data-a="blogPub" data-x="${it.id}" data-m="publish" ${stop ? 'disabled' : ''}>${it.dest === pubTo(it) ? '↻ Update on ' + esc(destName(it.dest)) : 'Publish here too'}</button>`;
    const main = d ? `<div class="bs-sec">
        ${field('Title (H1)', `<input type="text" class="bs-title" data-ch="blogEd" data-x="${it.id}" data-k="title" value="${esc(d.title)}">`)}
        ${field('Article', `<textarea class="bs-mono bs-md" data-ch="blogEd" data-x="${it.id}" data-k="markdown">${esc(d.markdown)}</textarea>`, bl.length ? 'replace every [placeholder] with a real fact' : '')}
        <details class="bs-adv"><summary>SEO details & FAQ <em>filled by AI</em></summary>
        <div class="bs-2">${field('URL slug', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="slug" value="${esc(d.slug)}">`)}${field('Tags', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="tags" value="${esc((d.tags || []).join(', '))}">`, 'comma separated')}</div>
        <div class="bs-2">${field('Meta title', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="meta_title" value="${esc(d.meta_title)}">`, `${(d.meta_title || '').length}/60`)}${field('Meta description', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="meta_description" value="${esc(d.meta_description)}">`, `${(d.meta_description || '').length}/160`)}</div>
        ${field('Image alt text', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="cover_alt" value="${esc(d.cover_alt || '')}">`)}
        <h4>FAQ <em>published as FAQPage schema</em></h4><div class="bs-faq">${(d.faq || []).map((f, i) => `<div><input type="text" data-ch="blogFaq" data-x="${it.id}" data-i="${i}" data-k="q" value="${esc(f.q)}"><textarea rows="3" data-ch="blogFaq" data-x="${it.id}" data-i="${i}" data-k="a">${esc(f.a)}</textarea></div>`).join('')}</div></details>
        <div class="bs-row"><button class="btn sm" data-a="blogCheck" data-x="${it.id}">Save edits & re-check</button><span class="faint" style="font-size:12px">${esc(it.model || '')}${it.promptUsed ? ' · ' + (it.promptUsed === 'master' ? 'your master prompt' : 'built-in prompt') : ''}</span></div></div>`
      : `<div class="bs-sec bs-blank"><h3>Not written yet</h3><p>The article is written on this title and these keywords. Edit any of them, add your own, or leave a field empty and AI picks it.</p>
        <div class="bs-kwp">${field('Blog category', `<select data-ch="bsIntent" data-x="${it.id}">${Object.entries(INTENT).map(([v, l]) => opt(v, l + (v === 'commercial' ? ' · comparing options' : ' · ready to buy'), intentOf(it))).join('')}</select>`, 'shapes the angle and call to action')}
          ${field('Title (H1)', `<input type="text" data-ch="bsTtl" data-x="${it.id}" value="${esc(it.title || '')}" placeholder="AI writes one">`)}
          ${field('Primary keyword', `<input type="text" data-ch="bsKw" data-x="${it.id}" value="${esc(it.kw || '')}" placeholder="AI picks one">`, 'in the title, first sentence and an H2')}
          ${kwList(it, 'sec', 'Secondary keywords', 'used in H2s, H3s and the body', 'AI picks 3-6')}
          ${kwList(it, 'lsi', 'LSI / related terms', 'woven through the body', 'AI uses natural related terms')}
          ${kwList(it, 'custom', 'Your custom keywords', 'each appears at least once', 'e.g. pune, crm automation')}</div><button class="btn pri" data-a="blogDraft" data-x="${it.id}" ${busy ? 'disabled' : ''}>${it.busy === 'Writing' ? 'Writing…' : '✍ Write this blog'}</button></div>`;
    const imgCard = `<div class="bs-side"><h4>Featured image</h4>${cover(it, true)}
        ${img ? `<div class="bs-spec"><span>${img.width}×${img.height}</span><span>${esc(img.format.toUpperCase())}</span><span class="${img.fits ? '' : 'bad'}">${kb(img.bytes)}</span><span>${esc(img.model)}</span></div>` : `<div class="bs-spec"><span>Will be ${w}×${h}</span><span>${e.img.fmt.toUpperCase()}</span><span>≤ ${e.img.maxMb} MB</span></div>`}
        <div class="bs-row"><button class="btn sm" data-a="bsImg" data-x="${it.id}" ${busy ? 'disabled' : ''}>${it.busy === 'Creating image' ? 'Creating…' : img ? '↻ New image' : 'Create image'}</button>${img ? `<a class="btn ghost sm" href="${esc(src(img.url))}" target="_blank" rel="noopener" download>Download</a><button class="btn ghost sm" data-a="bsImgDel" data-x="${it.id}">Remove</button>` : ''}</div>
        <details><summary>${img ? 'Prompt used' : 'Prompt that will be sent'}</summary><pre>${esc(img ? img.prompt : imgPrompt(it))}</pre></details></div>`;
    const own = `<div class="bs-side"><h4>This blog's settings ${overrides(it).length ? `<button class="bs-link" data-a="bsResetItem" data-x="${it.id}">Use studio settings</button>` : ''}</h4>
        <p class="bs-hint">All optional. Empty fields use the studio settings. ${overrides(it).length ? 'Custom: ' + overrides(it).join(', ') + '.' : ''}</p>
        ${field('Anything the AI should know?', `<textarea rows="3" data-ch="bsNote" data-x="${it.id}" placeholder="e.g. mention our 600×1200 slabs, target hotel architects, no prices">${esc(it.notes || '')}</textarea>`)}
        <div class="bs-2">${field('Length', `<select data-ch="bsItem" data-x="${it.id}" data-k="words">${opt('', 'Studio (~' + blogS().words + ')', o.words ?? '')}${WORDS.map(n => opt(String(n), '~' + n + ' words', o.words ?? '')).join('')}</select>`)}
</div>
        ${field('Add to this image', `<input type="text" data-ch="bsItem" data-x="${it.id}" data-k="img.style" value="${esc(oi.style || '')}" placeholder="e.g. night shot, show the 600×1200 slab">`)}
        <details class="bs-adv" ${has(oi.prompt) || has(o.master) || has(oi.size) || has(oi.maxMb) ? 'open' : ''}><summary>More options</summary>
        <div class="bs-2">${field('Image size', `<select data-ch="bsItem" data-x="${it.id}" data-k="img.size">${opt('', 'Studio (' + c.img.size.replace('x', '×') + ')', oi.size ?? '')}${SIZES.map(([v, l]) => opt(v, l, oi.size ?? '')).join('')}</select>`)}
          ${field('Max file size', `<span class="bs-unit"><input type="number" min="0.03" max="20" step="0.05" data-ch="bsItem" data-x="${it.id}" data-k="img.maxMb" value="${esc(oi.maxMb ?? '')}" placeholder="${c.img.maxMb}"><b>MB</b></span>`)}</div>
        <details ${has(oi.prompt) ? 'open' : ''}><summary>Own image prompt</summary><textarea class="bs-mono" rows="7" data-ch="bsItem" data-x="${it.id}" data-k="img.prompt" placeholder="Empty: the studio image prompt">${esc(oi.prompt || '')}</textarea></details>
        <details ${has(o.master) ? 'open' : ''}><summary>Own master prompt</summary><textarea class="bs-mono" rows="9" data-ch="bsItem" data-x="${it.id}" data-k="master" placeholder="${c.master ? 'Empty: the studio master prompt' : 'Empty: the built-in prompt'}">${esc(o.master || '')}</textarea>${d ? '<p class="bs-hint">Rewrite the blog to apply a new prompt or length.</p>' : ''}</details></details></div>`;
    const checks = it.checks ? `<div class="bs-side"><h4>SEO & quality <span class="bs-score big" style="--s:${s}"><i></i>${s}/100</span></h4>
        <div class="bs-checks">${it.checks.map(ch => `<div title="${esc(ch.detail || '')}"><span class="bp-mk ${ch.ok ? 'ok' : ch.level === 'block' ? 'bad' : 'warn'}">${ch.ok ? '✓' : ch.level === 'block' ? '✕' : '!'}</span><span>${esc(ch.check)}${!ch.ok && ch.detail ? `<em>${esc(ch.detail)}</em>` : ''}</span></div>`).join('')}</div>
        ${it.research ? `<p class="bs-hint">Research: ${(it.research.serp || []).length} ranking pages · ${(it.research.sources || []).length} sources${(it.research.via || []).length ? ' · ' + esc(it.research.via.join(', ')) : ''}</p>` : ''}</div>` : '';
    return `<section class="bs-ed"><header class="bs-edh"><button class="btn ghost sm" data-a="bsOpen" data-x="">← All blogs</button><div class="bs-edt"><div class="bs-row">${stagePill(it)}<span class="bs-kind">${esc(it.src)}</span></div><h2>${esc(d?.title || it.q)}</h2>${d ? `<p>Answers: ${esc(it.q)}</p>` : ''}</div>
        <div class="bs-row bs-pub">${d ? `<button class="btn ghost sm" data-a="blogDraft" data-x="${it.id}" ${busy ? 'disabled' : ''}>${it.busy === 'Writing' ? 'Writing…' : '↻ Rewrite'}</button>` : ''}${pubBtns}</div></header>
      ${low(it) || bl.length ? `<div class="bs-block"><span>${low(it) ? `SEO score ${s}/100: needs ${c.minScore}+ to publish.` : ''} ${bl.length ? 'Fix: ' + bl.map(ch => esc(ch.check)).join(' · ') : ''}</span>${low(it) ? `<button class="btn pri sm" data-a="bsFix" data-x="${it.id}" ${busy ? 'disabled' : ''}>${it.busy === 'Raising SEO score' ? 'Fixing…' : `✨ Auto-fix to ${c.minScore}+`}</button>` : ''}</div>` : ''}
      <div class="bs-edb"><div>${main}</div><aside>${imgCard}${own}${checks}${it.log?.length ? `<details class="bs-side"><summary>History (${it.log.length})</summary>${it.log.slice(-8).reverse().map(l => `<div class="bs-log"><time>${fmtT(l.at)}</time>${esc(l.msg)}</div>`).join('')}</details>` : ''}</aside></div></section>`;
  }

  let fresh = false;
  // Every keyword and question from the app, right on the page: Generate → optional input → the blog is written
  function topics(){
    const all = research(), q = (S.ui.bsTQ || '').toLowerCase(), kind = S.ui.bsTKind || 'all', lim = +S.ui.bsLim || 40, open = S.ui.bsGen;
    const rows = all.filter(x => (kind === 'all' || x.kind === kind) && (!q || x.text.toLowerCase().includes(q))), cnt = k => all.filter(x => x.kind === k).length;
    if(!all.length) return '';
    return `<section class="bs-topics" id="bsTopics"><header class="bs-ph"><div><h2>Topics from your research <span class="bs-badge">${all.length}</span></h2><p>Your keywords, rank-tracker keywords, AI questions and competitor gaps. Press <b>Generate</b> on any of them.</p></div>
        <div class="bs-row"><div class="bs-seg">${[['all', 'All', all.length], ['q', 'Questions', cnt('q')], ['k', 'Keywords', cnt('k')]].map(([k, l, c]) => `<button class="${kind === k ? 'on' : ''}" data-a="ui" data-k="bsTKind" data-x="${k}">${l} <b>${c}</b></button>`).join('')}</div>
        <input type="search" data-ch="ui" data-k="bsTQ" value="${esc(S.ui.bsTQ || '')}" placeholder="Search topics…" aria-label="Search topics"></div></header>
      <div class="bs-tl">${rows.slice(0, lim).map(x => open === x.text ? `<div class="bs-topic open"><div class="bs-tt"><span class="bs-k ${x.kind}">${x.kind === 'q' ? 'Q' : 'K'}</span><b>${esc(x.text)}</b><span class="bs-from">${esc(x.from)}${x.note ? ' · ' + esc(x.note) : ''}</span></div>
          <div class="bs-genf"><label class="bs-f"><span>Anything the AI should know? <em>optional</em></span><textarea id="bsGenNote" rows="2" placeholder="e.g. who it is for, your offer, points to cover, things to avoid"></textarea></label>
          <label class="bs-f"><span>Focus keyword <em>optional</em></span><input type="text" id="bsGenKw" value="${esc(x.kw)}" placeholder="AI picks one"></label>
          <div class="bs-row"><button class="btn pri" data-a="bsGenGo" data-x="${esc(x.text)}">✍ Generate blog</button><button class="btn ghost" data-a="bsGenOpen" data-x="">Cancel</button><span class="bs-mini">~${blogS().words} words · image ${cfg().img.on ? cfg().img.size.replace('x', '×') : 'off'} · SEO ${cfg().minScore}+</span></div></div></div>`
        : `<div class="bs-topic"><div class="bs-tt"><span class="bs-k ${x.kind}">${x.kind === 'q' ? 'Q' : 'K'}</span><span class="bs-t">${esc(x.text)}</span><span class="bs-from">${esc(x.from)}${x.note ? ' · ' + esc(x.note) : ''}</span></div><button class="btn sm" data-a="bsGenOpen" data-x="${esc(x.text)}">Generate</button></div>`).join('') || '<p class="bs-empty">No topic matches.</p>'}</div>
      ${rows.length > lim ? `<div class="bs-row" style="padding:10px 18px"><button class="btn ghost sm" data-a="ui" data-k="bsLim" data-x="${lim + 60}">Show more (${rows.length - lim} left)</button></div>` : ''}</section>`;
  }
  function list(items){
    const sel = items.filter(i => (S.ui.bsChk || {})[i.id]), n = sel.length, all = n === items.length;
    const bar = n ? `<div class="bs-bulk" role="toolbar" aria-label="Selected blogs"><b>${n} selected</b>
        <button class="btn sm" data-a="bsBulk" data-x="draft">✍ Generate blogs</button><button class="btn sm" data-a="bsBulk" data-x="image">🖼 Generate images</button>
        <span class="bs-pubc">${destSel(pick(S.ui.bsBulkTo), 'data-ch="ui" data-k="bsBulkTo"')}<button class="btn ok sm" data-a="bsBulk" data-x="publish">Publish ${n}</button></span>
        <span style="flex:1"></span><button class="btn ghost sm" data-a="bsBulk" data-x="del">Remove</button><button class="btn ghost sm" data-a="bsChkAll" data-x="0">Clear</button></div>` : '';
    return `${bar}<div class="bs-tbl" role="table" aria-label="Blogs"><div class="bs-tr bs-thd" role="row"><label class="bs-cb"><input type="checkbox" data-a="bsChkAll" data-x="${all ? 0 : 1}" ${all ? 'checked' : ''} aria-label="Select all"></label><span>Blog</span><span>Content</span><span>Image</span><span class="c">SEO</span><span>Publish to</span><span></span></div>
      ${items.map(row).join('')}</div>`;
  }
  // Overview above the list: where every blog is, and four rates. The legend doubles as the stage filter.
  const STONE = {idea: '#CFE8DA', review: '#D69E2E', ready: '#56AE82', scheduled: '#2B8A5E', published: '#145C3E'};
  function pipeline(B, counts, st, newN){
    const N = B.items.length; if(!N) return '';
    const pct = (a, b) => b ? Math.round(100 * a / b) : null;
    const W = B.items.filter(i => i.draft), sc = W.map(score).filter(v => v != null);
    const imgs = B.items.filter(i => i.img || i.draft?.cover).length, pass = sc.filter(v => v >= cfg().minScore).length;
    const tw = W.reduce((a, i) => a + words(i.draft.markdown), 0), live = counts.published + counts.scheduled;
    const kpis = [['Drafts written', pct(W.length, N), `${W.length} of ${N} blogs · ${tw.toLocaleString()} words`],
      ['Pass the SEO check', pct(pass, W.length), W.length ? `${pass} of ${W.length} drafts score ${cfg().minScore}+` : 'Scored once a draft is written'],
      ['Images ready', pct(imgs, N), `${imgs} of ${N} blogs have a cover image`],
      ['Research covered', pct(N, N + newN), `${N} of ${N + newN} researched topics are in the studio`]];
    const btn = (k, l, n) => `<li><button class="${st === k ? 'on' : ''}" data-a="ui" data-k="bpStage" data-x="${k}" aria-pressed="${st === k}">${k === 'all' ? '' : `<i style="background:${STONE[k]}"></i>`}${l}<b>${n}</b></button></li>`;
    return `<div class="avx-hero blx"><section class="card blx-c"><header><h2>Publishing pipeline</h2><p>Every blog in the studio by stage. Select a stage to filter the list.</p></header>
      <div class="blx-say"><p class="big"><b style="${live ? '' : 'color:var(--ink)'}">${live} of ${N}</b> blog${N === 1 ? '' : 's'} ${live === 1 ? 'is' : 'are'} live or scheduled.</p><p class="sub">${counts.review ? `${counts.review} waiting for review` : 'Nothing waiting for review'} · ${counts.idea ? `${counts.idea} not written yet` : 'every topic has a draft'}</p></div>
      <div class="blx-stack" role="img" aria-label="Blogs by stage: ${Object.keys(STAGE).map(k => `${STAGE[k][0]} ${counts[k]}`).join(', ')}">${Object.keys(STAGE).map(k => counts[k] ? `<i style="flex:${counts[k]};background:${STONE[k]}" title="${STAGE[k][0]}: ${counts[k]}"></i>` : '').join('')}</div>
      <ul class="blx-lg">${btn('all', 'All', N)}${Object.entries(STAGE).map(([k, [l]]) => btn(k, l, counts[k])).join('')}</ul></section>
      <div class="avx-kpis">${kpis.map(([l, v, d]) => `<section class="card avx-kpi">${ringSm(v, l)}<div><h3>${l}</h3><p>${d}</p></div></section>`).join('')}</div></div>`;
  }
  // Page header + tabs on every Blog tab (merge.js calls this instead of its pill bar)
  (window.gqTop = window.gqTop || {}).hblog = (cur, tabs) => {
    const B = blogS(), c = cfg(), live = B.items.filter(i => i.stage === 'published').length, studio = cur === 'aivblog';
    const n = +S.ui.bsN || 3, ideas = B.items.filter(i => i.stage === 'idea').length, newN = research().length, queued = Math.min(n, ideas);
    const state = RUN.size ? ['Writing', ''] : live ? [`${live} live`, ''] : ['Nothing live yet', 'idle'];
    const meta = studio ? `~${B.words} words · SEO ${c.minScore}+ · ${libEdited('master') ? 'your master prompt' : 'built-in prompt'} · publishes to ${esc(destName(defTo()))}` : 'Write, check and publish blog posts';
    const act = studio ? `<div class="p9-act"><span class="p9-grp"><button class="p9-b" data-a="bsSettings">Settings</button><button class="p9-b" data-a="bsPicker">Choose topics${newN ? `<em class="blx-n">${newN}</em>` : ''}</button></span>
      <span class="bs-go"><button class="btn pri" data-a="bsAuto" ${RUN.size || (!ideas && !newN) ? 'disabled' : ''} title="${queued ? `Writes ${queued} queued topic${queued === 1 ? '' : 's'}${n > queued ? ` + ${n - queued} picked by AI` : ''}` : 'AI picks the best topics from your research'}">${RUN.size ? 'Writing…' : `Write ${n} blog${n === 1 ? '' : 's'} for me`}</button><select data-ch="ui" data-k="bsN" aria-label="How many blogs">${[1, 3, 5, 10].map(x => opt(String(x), String(x), String(n))).join('')}</select></span></div>` : '';
    return `${AP_HEAD_CSS}${P9_CSS}<div class="mf-top blx-top"><header class="hd ap-hd p9-hd"><div class="p9-ttl"><h1>Blog</h1><p class="p9-sub"><span class="p9-state ${state[1]}">${state[0]}</span><span>${siteDom() ? esc(siteDom()) + ' · ' : ''}${meta}</span></p></div>${act}</header>
      <nav class="mf-nav" aria-label="Blog sections"><div class="mf-nav-p" role="tablist">${tabs.map(([id, l]) => `<button role="tab" aria-selected="${cur === id}" class="${cur === id ? 'on' : ''}" data-a="mergeTab" data-x="hblog" data-id="${id}">${esc(l)}</button>`).join('')}</div></nav></div>`;
  };
  function vStudio(){
    if(RK === null || RKdom !== siteDom()){ RK = RK || []; RKdom = siteDom(); setTimeout(loadRank, 0); }
    seedLib();
    const B = blogS(); if(!fresh){ fresh = true; setTimeout(() => blogDests(true), 0); }  // keys may have changed since last visit
    B.items.forEach(i => { if(i.busy && !RUN.has(i.id)) i.busy = null; });
    const c = cfg(), open = B.items.find(i => i.id === S.ui.bpOpen);
    const st = S.ui.bpStage || 'all', counts = Object.fromEntries(Object.keys(STAGE).map(k => [k, B.items.filter(i => i.stage === k).length]));
    const items = B.items.filter(i => st === 'all' || i.stage === st), ideas = counts.idea, newN = research().length;
    const n = +S.ui.bsN || 3, queued = Math.min(n, ideas);
    const head = '';  // header + actions: gqTop.hblog below
    const pv = B.items.find(i => i.id === S.ui.bsPrev && i.draft), dr = pv ? drawer(pv) : '';
    if(open) return `<div class="bs">${head}${S.ui.bsSet ? settings() : ''}${editor(open)}${dr}</div>`;
    return `<div class="bs">${head}${S.ui.bsSet ? settings() : ''}${S.ui.bsPick ? picker() : ''}
      ${pipeline(B, counts, st, newN)}
      <div class="bs-compose"><input type="text" id="bsNew" placeholder="Or type your own topic: a question or a keyword (optional)" aria-label="New blog topic"><button class="btn" data-a="bsAdd">Add</button></div>
      ${items.length ? `<div class="blx-lh"><h2>${st === 'all' ? 'All blogs' : STAGE[st][0]}<span>${items.length}</span></h2>${st !== 'all' ? '<button class="sa-link" data-a="ui" data-k="bpStage" data-x="all">Show all blogs</button>' : ''}</div>` + list(items) : !B.items.length && newN ? '' : `<div class="bs-emptyst"><h3>${B.items.length ? 'Nothing in this stage' : newN ? 'No blogs yet' : 'No keywords or questions in this project yet'}</h3><p>${newN ? `Press <b>Generate</b> on a topic below, or <b>✨ Write ${n} blogs for me</b> and AI picks the best of ${newN}.` : 'AI can find buyer questions for your business to write about, or type your own topic above.'} You can also press <b>✍ Generate blog</b> next to any keyword or question in the app.</p>${newN ? '' : `<button class="btn pri" data-a="bsFind" ${S.ui.aivBusy === 'gen' ? 'disabled' : ''}>${S.ui.aivBusy === 'gen' ? 'Finding topics…' : '✨ Find blog topics with AI'}</button>`}</div>`}${topics()}${dr}</div>`;
  }
  // ---------------------------------------------------------------- off-page kit: everything to republish a written blog by hand
  // Posting on other blog sites earns mentions and a link back that Google and AI engines read. Nothing is posted automatically.
  const OFFSITES = [  // key, name, where to start, how to paste
    ['medium', 'Medium', 'https://medium.com/p/import', 'Best option once your post is live: "Import a story" with its link. Medium then marks your page as the original.'],
    ['linkedin', 'LinkedIn article', 'https://www.linkedin.com/article/new/', 'Copy rich text and paste. Upload the image as the cover.'],
    ['blogger', 'Blogger', 'https://www.blogger.com/', 'New post, switch to HTML view, paste the HTML.'],
    ['tumblr', 'Tumblr', 'https://www.tumblr.com/new/text', 'Copy rich text and paste, or set the editor to Markdown and paste the Markdown.'],
    ['wpcom', 'WordPress.com', 'https://wordpress.com/post', 'Copy rich text and paste. Set the image as the featured image.'],
    ['substack', 'Substack', 'https://substack.com/', 'New post, copy rich text and paste.'],
    ['quora', 'Quora Space', 'https://www.quora.com/spaces', 'Post a shorter version in your Space and link to the full article.']];
  const KIT = new Map();  // blog id -> {html} (the article as HTML, built once by the backend)
  function kitParts(it){
    const d = it.draft, faq = (d.faq || []).length ? '\n\n## Frequently asked questions\n\n' + d.faq.map(f => `### ${f.q}\n\n${f.a}`).join('\n\n') : '';
    const md = `${d.markdown}${faq}${it.url ? `\n\n*Originally published at [${it.url}](${it.url})*` : ''}\n`;
    const text = md.replace(/^#{1,6}\s*/gm, '').replace(/\*\*|__|`/g, '').replace(/(^|\s)\*(\S[^*]*)\*/g, '$1$2').replace(/!?\[([^\]]*)\]\(([^)]+)\)/g, (m, a, u) => a === u ? u : `${a} (${u})`);
    return {md, text, html: KIT.get(it.id)?.html || ''};
  }
  async function kitLoad(it){ if(KIT.has(it.id)) return; KIT.set(it.id, {html: ''});
    try{ const j = await blogApi('/api/blog-engine/html', {draft: {...it.draft, markdown: kitParts(it).md}, identity: blogIdent()}); KIT.set(it.id, {html: j.html || ''}); }
    catch(e){ KIT.delete(it.id); toast('Could not build the HTML: ' + e.message); }
    render(); }
  async function kitCopy(it, kind){ const P = kitParts(it);
    try{
      if(kind === 'rich' && window.ClipboardItem && P.html) await navigator.clipboard.write([new ClipboardItem({'text/html': new Blob([P.html], {type: 'text/html'}), 'text/plain': new Blob([P.text], {type: 'text/plain'})})]);
      else await navigator.clipboard.writeText(kind === 'title' ? it.draft.title : kind === 'md' ? P.md : kind === 'html' ? P.html : P.text);
      toast(({title: 'Title', rich: 'Article (rich text)', md: 'Markdown', html: 'HTML', text: 'Plain text'})[kind] + ' copied');
    }catch(e){ toast('Copy failed: ' + e.message); } }
  async function kitImage(it){ const u = it.img?.url || it.draft.cover; if(!u) return;
    try{ const r = await fetch(src(u)); if(!r.ok) throw new Error('HTTP ' + r.status); await saveFile((it.draft.slug || 'blog') + '.' + (u.split('.').pop().split('?')[0] || 'webp'), await r.blob()); }
    catch(e){ toast('Image download failed: ' + e.message); } }
  async function kitAll(it){ const P = kitParts(it), slug = it.draft.slug || 'blog';
    await saveFile(slug + '-title.txt', it.draft.title + '\n'); await saveFile(slug + '.md', `# ${it.draft.title}\n\n${P.md}`);
    if(P.html) await saveFile(slug + '.html', `<h1>${esc(it.draft.title)}</h1>\n${P.html}`); await saveFile(slug + '.txt', `${it.draft.title}\n\n${P.text}`);
    await kitImage(it); (it.log = it.log || []).push({at: nowIso(), msg: 'Off-page kit downloaded'}); save(); }
  function vKit(){
    const L = blogS().items.filter(i => i.draft);
    const head = `<header class="bs-hero"><div><h1>Off-page kit</h1><p>Republish your blogs by hand on other blog sites (Medium, LinkedIn, Tumblr, Blogger…). Each copy is another place Google and AI engines can find your brand, with a link back to your site. Copy or download the title, image and article, post it, then paste the live link here to keep track.</p></div></header>`;
    if(!L.length) return `<div class="bs">${head}<div class="bs-emptyst"><h3>No written blogs yet</h3><p>Write a blog in Blog studio first; it appears here ready to copy.</p><button class="btn pri" data-a="mergeTab" data-x="hblog" data-id="aivblog">Open Blog studio</button></div></div>`;
    const it = L.find(i => i.id === S.ui.kitSel) || L[0], d = it.draft, P = kitParts(it), img = it.img?.url || d.cover, off = it.off || {};
    if(!KIT.has(it.id)) kitLoad(it);
    const posted = i => Object.keys(i.off || {}).length;
    return `<div class="bs">${head}<div class="kit">
      <nav class="kit-list" aria-label="Written blogs">${L.map(i => `<button class="${i === it ? 'on' : ''}" data-a="kitSel" data-x="${i.id}"><b>${esc(i.draft.title)}</b><small><span class="bs-cat ${intentOf(i)}">${INTENT[intentOf(i)]}</span> ${posted(i) ? `Posted on ${posted(i)} site${posted(i) === 1 ? '' : 's'}` : 'Not posted yet'}</small></button>`).join('')}</nav>
      <section class="kit-main">
        <div class="kit-sec"><div class="bs-row"><span class="bs-cat ${intentOf(it)}">${INTENT[intentOf(it)]}</span>${it.url ? `<a class="bs-link" href="${esc(it.url)}" target="_blank" rel="noopener">Original: ${esc(it.url.replace(/^https?:\/\//, ''))} ↗</a>` : '<span class="faint">Publish the original on your site first, so each copy links back to it.</span>'}<span style="flex:1"></span><button class="btn pri sm" data-a="kitAll" data-x="${it.id}">Download everything</button></div>
          <h4>Title</h4><div class="kit-row"><input type="text" readonly value="${esc(d.title)}" aria-label="Title"><button class="btn sm" data-a="kitCopy" data-x="${it.id}" data-k="title">Copy</button></div>
          <h4>Featured image</h4>${img ? `<div class="kit-img"><img src="${esc(src(img))}" alt="${esc(d.cover_alt || d.title)}"><div><p class="faint">Alt text: ${esc(d.cover_alt || d.title)}</p><button class="btn sm" data-a="kitImg" data-x="${it.id}">Download image</button></div></div>`
            : `<p class="faint">No image yet. <button class="btn sm" data-a="bsImg" data-x="${it.id}" ${it.busy ? 'disabled' : ''}>${it.busy === 'Creating image' ? 'Creating…' : 'Create image'}</button></p>`}
          <h4>Article</h4><div class="bs-row"><button class="btn sm pri" data-a="kitCopy" data-x="${it.id}" data-k="rich" ${P.html ? '' : 'disabled'}>Copy rich text</button><button class="btn sm" data-a="kitCopy" data-x="${it.id}" data-k="html" ${P.html ? '' : 'disabled'}>Copy HTML</button><button class="btn sm" data-a="kitCopy" data-x="${it.id}" data-k="md">Copy Markdown</button><button class="btn sm" data-a="kitCopy" data-x="${it.id}" data-k="text">Copy plain text</button></div>
          <div class="kit-prev">${P.html || '<p class="faint">Preparing the article…</p>'}</div></div>
        <div class="kit-sec"><h4>Where to post it</h4><p class="faint">Open a site, paste, publish, then paste the live link below. Change the first paragraph a little on each site so the copies are not identical.</p>
          <div class="kit-sites">${OFFSITES.map(([k, n, u, how]) => `<div class="kit-site ${off[k] ? 'done' : ''}"><div><b>${n}</b>${off[k] ? `<a class="bs-link" href="${esc(off[k].url)}" target="_blank" rel="noopener">✓ Posted ↗</a>` : ''}</div><small>${how}</small>
            <div class="kit-row"><a class="btn sm" href="${u}" target="_blank" rel="noopener">Open ${n} ↗</a><input type="url" placeholder="Live link once posted" value="${esc(off[k]?.url || '')}" data-ch="kitUrl" data-x="${it.id}" data-k="${k}" aria-label="${n} live link"></div></div>`).join('')}</div></div>
      </section></div></div>`;
  }
  if(typeof VIEWS === 'object') VIEWS.offpage = vKit;
  window.kitParts = kitParts;  // for the headless check

  // ---------------------------------------------------------------- Publish (sidebar → Publish): connect the site, then publish written blogs
  // The same rows, destinations and preview as Blog studio, limited to blogs that have a draft.
  function vPublish(){
    const B = blogS(); if(!fresh){ fresh = true; setTimeout(() => blogDests(true), 0); }
    B.items.forEach(i => { if(i.busy && !RUN.has(i.id)) i.busy = null; });
    const open = B.items.find(i => i.id === S.ui.bpOpen); if(open) return `<div class="bs">${editor(open)}</div>`;
    const W = B.items.filter(i => i.draft), todo = W.filter(i => i.stage !== 'published' && i.stage !== 'scheduled'), live = W.filter(i => !todo.includes(i));
    const pv = W.find(i => i.id === S.ui.bsPrev), conn = destOpts().filter(o => o[2] && o[0] !== 'download');
    const head = pageHead('Publish', 'Connect your website, then publish the blogs you have written. Every post passes the SEO check first.');
    const site = `<section class="card col" style="gap:10px"><div class="row" style="justify-content:space-between;gap:12px;flex-wrap:wrap"><div><h3 style="margin:0">Your website</h3>
        <p class="muted" style="margin:4px 0 0;font-size:13px">${conn.length ? 'Publishing to: ' + conn.map(o => esc(o[1])).join(' · ') : 'Not connected yet. Until it is, blogs can be downloaded as HTML + Markdown.'}</p></div>
        <div class="row" style="gap:8px"><button class="btn ${conn.length ? '' : 'pri'}" data-a="go" data-x="siterepo">Connect website code</button><button class="btn" data-a="go" data-x="apikeys">WordPress, Ghost, Shopify or webhook</button></div></div></section>`;
    const sec = (t, L, empty) => `<div class="blx-lh"><h2>${t}<span>${L.length}</span></h2></div>${L.length ? list(L) : `<p class="faint">${empty}</p>`}`;
    return `<div class="bs">${head}${site}
      ${sec('Review queue', todo, W.length ? 'Every written blog is live or scheduled.' : 'No written blogs yet. Write one in Blog, then publish it here.')}
      ${live.length ? sec('Live & scheduled', live, '') : ''}
      ${W.length ? '' : '<div><button class="btn pri" data-a="go" data-x="hblog">Open Blog</button></div>'}${pv ? drawer(pv) : ''}</div>`;
  }
  if(typeof VIEWS === 'object') VIEWS.publish = vPublish;

  vBlogPipe = vStudio;  // merge.js mounts it as the Blog page's first tab
  if(typeof VIEWS === 'object') VIEWS.aivblog = vStudio;

  // ---------------------------------------------------------------- events
  const setPath = (o, path, v) => { const ks = path.split('.'); const last = ks.pop(); ks.forEach(k => o = o[k] = o[k] || {}); o[last] = v; };
  const value = (e, k) => e.target.type === 'checkbox' ? e.target.checked : /maxMb|words|minScore/.test(k) ? (e.target.value === '' ? '' : +e.target.value) : e.target.value.trim() === '' ? '' : e.target.value;
  Object.assign(CH, {
    bsCfg: (e, ds) => { let v = value(e, ds.k); if(ds.k === 'img.size' && !/^\d{3,4}x\d{3,4}$/.test(v)){ toast('Size as width x height, e.g. 1600x900'); return; } if(ds.k === 'img.maxMb') v = Math.min(20, Math.max(0.03, +v || 0.4)); setPath(cfg(), ds.k, v); },
    bsItem: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(!it) return; it.cfg = it.cfg || {}; setPath(it.cfg, ds.k, value(e, ds.k)); },
    bsKw: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it) it.kw = e.target.value.trim(); },
    bsIntent: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it && INTENT[e.target.value]) it.intent = e.target.value; },
    kitUrl: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x), u = e.target.value.trim(); if(!it) return; it.off = it.off || {}; if(u && !/^https?:\/\//.test(u)){ toast('Paste the full link, starting with https://'); return; } if(u) it.off[ds.k] = {url: u, at: nowIso()}; else delete it.off[ds.k]; },
    bsTtl: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it) it.title = e.target.value.trim(); },
    bsKwl: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it && ['sec', 'lsi', 'custom'].includes(ds.k)) it[ds.k] = [...new Set(e.target.value.split(',').map(x => x.trim()).filter(Boolean))].slice(0, 15); },
    bsNote: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it) it.notes = e.target.value.trim(); },
    bsSel: (e, ds) => { (S.ui.bsSel = S.ui.bsSel || {})[ds.x] = e.target.checked; },
    bsLib: (e, ds) => { seedLib(); const p = lib(ds.k), t = e.target.value.trim() ? e.target.value : (DEF[ds.k] || ''); if(!p || t === p.text) return;
      p.text = t; p.versions.push({v: p.versions.length + 1, at: nowIso(), text: t}); toast(`${p.name}: saved v${p.versions.length}`); },
    bsChk: (e, ds) => { (S.ui.bsChk = S.ui.bsChk || {})[ds.x] = e.target.checked; render(); },
    bsTo: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it){ it.pubTo = e.target.value; render(); } },
  });
  Object.assign(ACT, {
    bsFind: () => { (async () => { const k = (typeof aivFromProject === 'function' ? aivFromProject() : 0) + await aivGenerate(20);
      toast(k ? `${k} topics found: press Generate on any of them below` : 'No topics found: add your services in Project setup, or type a topic above'); render(); })(); return 'norender'; },
    bsGenOpen: ds => { S.ui.bsGen = ds.x || null; if(ds.x) requestAnimationFrame(() => document.getElementById('bsGenNote')?.focus()); },
    bsGenGo: ds => { const x = research().find(r => r.text === ds.x) || {from: 'Typed', kw: ''}, note = document.getElementById('bsGenNote')?.value.trim() || '', kw = document.getElementById('bsGenKw')?.value.trim() || '';
      const it = blogAdd(ds.x, x.from, kw || x.kw) || findQ(ds.x); if(!it) return; if(note) it.notes = note; if(kw) it.kw = kw;
      S.ui.bsGen = null; S.ui.bpStage = 'all'; setTimeout(() => blogDraft(it.id), 0); toast(`Writing “${String(ds.q || ds.x).slice(0, 60)}”: it is at the top of your blogs`);
      requestAnimationFrame(() => { const m = document.getElementById('main'); if(m) m.scrollTop = 0; }); },
    bsGo: ds => { const it = blogAdd(ds.q, ds.src, ds.kw) || findQ(ds.q); if(!it) return;
      const B = blogS(); B.items = [it, ...B.items.filter(x => x !== it)];  // it sits at the top of the list
      ACT.go({x: 'hblog'}); (S.ui.mtab = S.ui.mtab || {}).hblog = 'aivblog';
      Object.assign(S.ui, {bpOpen: null, bsSet: false, bsPick: false, bpStage: 'all', bsPrev: it.draft ? it.id : null});
      if(!it.draft && !RUN.has(it.id)){ setTimeout(() => blogDraft(it.id), 0); toast(`Writing “${String(it.q).slice(0, 60)}”: the image follows`); } },
    blogPub: ds => { publishTo(ds.x, ds.m); return 'norender'; },
    blogAdd: ds => { const it = blogAdd(ds.q, ds.src, ds.kw); toast(it ? `Added to Blog studio: “${String(ds.q).slice(0, 60)}”` : 'Already in Blog studio'); },
    bsAdd: () => { const v = document.getElementById('bsNew')?.value || ''; toast(blogAdd(v, 'Typed', kindOf(v) === 'k' ? v : '') ? 'Added' : 'Type at least 3 characters that are not already in the studio'); },
    bsAuto: () => { const n = +S.ui.bsN || 3, B = blogS(); const ids = B.items.filter(i => i.stage === 'idea').slice(0, n).map(i => i.id);
      autoPick(n - ids.length).forEach(x => { const it = blogAdd(x.text, x.from + ' · picked by AI', x.kw); if(it) ids.push(it.id); });
      if(!ids.length){ toast('No topics yet: research keywords or generate AI questions first'); return; }
      S.ui.bpStage = 'all'; toast(`Writing ${ids.length} blog${ids.length === 1 ? '' : 's'}: you can keep working`);
      (async () => { for(const id of ids) await blogDraft(id); toast('Done: open each blog to review and publish'); })(); },
    bsSettings: () => { S.ui.bsSet = !S.ui.bsSet; if(S.ui.bsSet) S.ui.bsPick = false; },
    bsPicker: () => { S.ui.bsPick = !S.ui.bsPick; if(S.ui.bsPick){ S.ui.bsSet = false; S.ui.bpOpen = null; } },
    bsOpen: ds => { S.ui.bpOpen = ds.x || null; S.ui.bsPick = false; requestAnimationFrame(() => { const m = document.getElementById('main'); if(m) m.scrollTop = 0; }); },
    bsPickAll: ds => { const q = (S.ui.bsQ || '').toLowerCase(), kind = S.ui.bsKind || 'all'; S.ui.bsSel = {}; if(ds.x === '1') research().filter(x => (kind === 'all' || x.kind === kind) && (!q || x.text.toLowerCase().includes(q))).slice(0, 300).forEach(x => S.ui.bsSel[x.text] = true); },
    bsAddPicked: () => { const sel = S.ui.bsSel || {}; let n = 0; research().filter(x => sel[x.text]).forEach(x => { if(blogAdd(x.text, x.from, x.kw)) n++; }); S.ui.bsSel = {}; S.ui.bsPick = false; S.ui.bpStage = 'idea'; toast(`${n} added to Blog studio`); },
    bsLook: ds => { const c = cfg(); c.img.style = c.img.style === ds.x ? '' : ds.x; },
    bsLibTog: ds => { (S.ui.bsLibOpen = S.ui.bsLibOpen || {})[ds.x] = ds.o !== '1'; return 'norender'; },
    bsLibReset: ds => { const p = lib(ds.x); if(!p || DEF[ds.x] == null) return; if(!confirm(`Reset “${p.name}” to the built-in prompt? Your version stays in its history.`)) return 'norender';
      p.text = DEF[ds.x]; p.versions.push({v: p.versions.length + 1, at: nowIso(), text: p.text}); toast('Reset to the built-in prompt'); },
    bsLibOpen: ds => { seedLib(); const p = lib(ds.x); if(!p) return; ACT.go({x: 'skills'}); Object.assign(S.ui, {skTab: 'prompts', prCat: 'SEO · Content & Blog', pr: p.id}); },
    bsResetItem: ds => { const it = blogS().items.find(x => x.id === ds.x); if(it){ it.cfg = {}; toast('This blog now uses the studio settings'); } },
    bsImg: ds => { blogImage(ds.x); return 'norender'; },
    kitSel: ds => { S.ui.kitSel = ds.x; },
    kitCopy: ds => { const it = blogS().items.find(x => x.id === ds.x); if(it?.draft) kitCopy(it, ds.k); return 'norender'; },
    kitImg: ds => { const it = blogS().items.find(x => x.id === ds.x); if(it?.draft) kitImage(it); return 'norender'; },
    kitAll: ds => { const it = blogS().items.find(x => x.id === ds.x); if(it?.draft) kitAll(it); return 'norender'; },
    kitOpen: ds => { S.ui.kitSel = ds.x; (S.ui.mtab = S.ui.mtab || {}).hblog = 'offpage'; S.ui.bsPrev = null; ACT.go({x: 'hblog'}); },
    bsFix: ds => { blogFix(ds.x); return 'norender'; },
    bsPrev: ds => { S.ui.bsPrev = ds.x || null; },
    bsDel: ds => { const B = blogS(), it = B.items.find(x => x.id === ds.x); if(it?.draft && !confirm(`Remove “${it.draft.title}” from the studio? The written blog is deleted here (a published copy stays on your site).`)) return 'norender'; B.items = B.items.filter(x => x.id !== ds.x); },
    bsChkAll: ds => { const st = S.ui.bpStage || 'all'; S.ui.bsChk = {}; if(ds.x === '1') blogS().items.filter(i => st === 'all' || i.stage === st).forEach(i => S.ui.bsChk[i.id] = true); },
    bsBulk: ds => { const B = blogS(), ids = B.items.filter(i => (S.ui.bsChk || {})[i.id]).map(i => i.id), get = id => B.items.find(x => x.id === id);
      if(ds.x === 'del'){ if(!confirm(`Remove ${ids.length} blog${ids.length === 1 ? '' : 's'} from the studio? Published copies stay on your sites.`)) return 'norender'; B.items = B.items.filter(i => !ids.includes(i.id)); S.ui.bsChk = {}; return; }
      const run = {draft: id => !get(id)?.draft && blogDraft(id), image: id => !get(id)?.img && blogImage(id),
        publish: id => { const it = get(id); if(!it?.draft || low(it) || blogBlocking(it).length || it.stage === 'published') return; it.pubTo = pick(S.ui.bsBulkTo); return publishTo(id, 'publish'); }}[ds.x];
      const skip = ds.x === 'publish' ? ids.filter(id => { const it = get(id); return !it.draft || low(it) || blogBlocking(it).length; }).length : 0;
      toast(`Working on ${ids.length - skip} blog${ids.length - skip === 1 ? '' : 's'}${skip ? ` · ${skip} skipped (not written yet or SEO below ${cfg().minScore})` : ''}`);
      (async () => { for(const id of ids) await run(id); })(); return 'norender'; },
    bsImgDel: ds => { const it = blogS().items.find(x => x.id === ds.x); if(!it) return; it.img = null; if(it.draft){ it.draft.cover = ''; } },
  });

  // ---------------------------------------------------------------- styles
  const css = document.createElement('style'); css.id = 'bs-css';
  css.textContent = `
.bs{display:flex;flex-direction:column;gap:16px;--bs-r:14px}
.bs-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.bs-hero{display:flex;justify-content:space-between;gap:18px;align-items:flex-start;flex-wrap:wrap;padding:4px 0 2px}
.bs-hero h1{margin:0;font:600 26px/1.15 var(--f-display);letter-spacing:-.02em;color:var(--ink)}
.bs-hero p{margin:6px 0 0;max-width:720px;color:var(--ink2);font-size:13.5px;line-height:1.5}
.bs-meta{display:flex;gap:6px;flex-wrap:wrap;margin-top:12px}
.bs-chip{border:1px solid var(--line);background:var(--panel);color:var(--ink2);border-radius:999px;padding:4px 11px;font:500 12px/1.4 var(--f-body);cursor:pointer;transition:border-color .15s,background .15s}
.bs-chip:hover{border-color:var(--ink3)}.bs-chip.on{background:var(--ink);color:var(--panel);border-color:var(--ink)}
.bs-badge{display:inline-block;min-width:18px;padding:0 5px;border-radius:9px;background:var(--ink);color:var(--panel);font-size:11px;line-height:18px;text-align:center;margin-left:4px}
.btn.pri .bs-badge{background:var(--panel);color:var(--ink)}
.bs-rail{display:grid;grid-template-columns:repeat(6,1fr);border:1px solid var(--line);border-radius:var(--bs-r);background:var(--panel);overflow:hidden}
.bs-rail button{all:unset;cursor:pointer;padding:12px 16px;font-size:12.5px;color:var(--ink3);border-right:1px solid var(--line2);position:relative;transition:background .15s}
.bs-rail button:last-child{border-right:0}.bs-rail button:hover{background:var(--soft)}
.bs-rail b{display:block;font:600 22px/1.1 var(--f-display);color:var(--ink);letter-spacing:-.02em;margin-bottom:2px;font-variant-numeric:tabular-nums}
.bs-rail button.on{background:var(--soft);color:var(--ink)}.bs-rail button.on:after{content:"";position:absolute;left:16px;right:16px;bottom:0;height:2px;background:var(--ink);border-radius:2px}
.bs-rail button:focus-visible,.bs-seg button:focus-visible{outline:2px solid var(--ink);outline-offset:-2px}
.bs-compose{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:8px;border:1px solid var(--line);border-radius:var(--bs-r);background:var(--panel)}
.bs-compose input{flex:1 1 320px;border:0;background:transparent;font-size:14px;padding:8px 10px;min-width:0}.bs-compose input:focus{outline:none}
.bs-compose:focus-within{border-color:var(--ink3);box-shadow:var(--lift)}.bs-sp{flex:0 0 1px;height:24px;background:var(--line);margin:0 4px}
.bs-seg{display:inline-flex;background:var(--soft);border-radius:9px;padding:3px;gap:2px}
.bs-seg button{all:unset;cursor:pointer;padding:5px 11px;border-radius:7px;font-size:12.5px;color:var(--ink2)}
.bs-seg button.on{background:var(--panel);color:var(--ink);box-shadow:0 1px 2px rgba(16,24,40,.08);font-weight:600}.bs-seg b{font-weight:500;color:var(--ink3);margin-left:3px}
.bs-cover{position:relative;aspect-ratio:16/9;background:var(--soft);overflow:hidden}
.bs-cover img{width:100%;height:100%;object-fit:cover;display:block}
.bs-cover.empty{display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-end;padding:14px;background:linear-gradient(135deg,hsl(var(--h) 45% 94%),hsl(calc(var(--h) + 40) 50% 86%));aspect-ratio:16/9}
.bs-cover.empty span{font:600 15px/1.25 var(--f-display);color:hsl(var(--h) 35% 26%);letter-spacing:-.01em;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.bs-cover.empty i{font:500 11.5px var(--f-body);color:hsl(var(--h) 30% 35%);margin-top:6px;font-style:normal;animation:bsPulse 1.4s ease-in-out infinite}
.bs-cover.big{border-radius:10px;border:1px solid var(--line2)}
@keyframes bsPulse{50%{opacity:.4}}
.bs-kind{font-size:11.5px;color:var(--ink3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:200px}
.bs-pill{display:inline-flex;align-items:center;gap:5px;font:600 11px/1 var(--f-body);padding:4px 8px;border-radius:999px;background:var(--soft);color:var(--ink2);text-transform:uppercase;letter-spacing:.04em}
.bs-pill:before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;opacity:.7}
.bs-pill.ok{background:color-mix(in srgb,var(--ok) 12%,transparent);color:var(--ok)}.bs-pill.warn{background:color-mix(in srgb,var(--warn) 14%,transparent);color:var(--warn)}
.bs-pill.bad{background:color-mix(in srgb,var(--bad) 12%,transparent);color:var(--bad)}.bs-pill.info{background:color-mix(in srgb,#2563eb 12%,transparent);color:#2563eb}
.bs-pill.run{background:var(--ink);color:var(--panel)}.bs-pill.run:before{animation:bsPulse 1s infinite;opacity:1}
.bs-score{display:inline-flex;align-items:center;gap:6px;font-variant-numeric:tabular-nums}
.bs-score i{width:34px;height:5px;border-radius:3px;background:linear-gradient(90deg,var(--ok) calc(var(--s)*1%),var(--line) 0)}
.bs-score.big{font-size:12px;color:var(--ink2);margin-left:auto}.bs-score.big i{width:60px}
.bs-err{color:var(--bad)}.bs-score.low{color:var(--bad)}.bs-score.low i{background:linear-gradient(90deg,var(--bad) calc(var(--s)*1%),var(--line) 0)}
.bs-block{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.bs-panel,.bs-ed{border:1px solid var(--line);border-radius:var(--bs-r);background:var(--panel);box-shadow:var(--shadow)}
.bs-ph{display:flex;justify-content:space-between;gap:12px;align-items:flex-start;padding:16px 18px;border-bottom:1px solid var(--line2)}
.bs-ph h2{margin:0;font:600 16px var(--f-display)}.bs-ph p{margin:4px 0 0;font-size:12.5px;color:var(--ink3);max-width:680px}
.bs-cols{display:grid;grid-template-columns:1fr 1fr}.bs-cols>.bs-sec+.bs-sec{border-left:1px solid var(--line2)}
.bs-sec{display:flex;flex-direction:column;gap:12px;padding:16px 18px;min-width:0}
.bs-sec h4,.bs-side h4{margin:4px 0 0;font:600 11px/1 var(--f-body);text-transform:uppercase;letter-spacing:.08em;color:var(--ink3);display:flex;align-items:center;gap:8px}
.bs-sec h4 em,.bs-side h4 em{font-style:normal;text-transform:none;letter-spacing:0;font-weight:400}
.bs-f{display:flex;flex-direction:column;gap:5px;min-width:0}
.bs-f>span{display:flex;justify-content:space-between;gap:8px;font-size:12px;font-weight:600;color:var(--ink2)}.bs-f>span em{font-style:normal;font-weight:400;color:var(--ink3)}
.bs-f input,.bs-f select,.bs-f textarea,.bs-side textarea,.bs-faq input,.bs-faq textarea{width:100%;box-sizing:border-box}
.bs-mono{font:12.5px/1.6 var(--f-mono)!important}
.bs-kwp{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px;margin:12px 0 14px;text-align:left}.bs-kwp>.bs-f:nth-child(2){grid-column:1/-1}
.bs-md{min-height:520px;resize:vertical}.bs-title{font:600 17px var(--f-display)!important}
.bs-2{display:grid;grid-template-columns:1fr 1fr;gap:10px}.bs-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}
.bs-unit{display:flex;align-items:center;gap:6px}.bs-unit b{font-size:12px;color:var(--ink3);font-weight:500}
.bs-hint{margin:0;font-size:12px;line-height:1.5;color:var(--ink3)}.bs-hint code{font:11.5px var(--f-mono);background:var(--soft);padding:1px 5px;border-radius:4px;color:var(--ink2)}
.bs-chips{display:flex;gap:6px;flex-wrap:wrap}
.bs-tog{display:inline-flex;gap:7px;align-items:center;font-size:13px;color:var(--ink)}
.bs-link{all:unset;cursor:pointer;color:var(--ink);text-decoration:underline;text-underline-offset:2px;font-size:12px;font-weight:500;text-transform:none;letter-spacing:0}
.bs-dest{grid-template-columns:1fr}
.bs-pickbar{padding:12px 18px;border-bottom:1px solid var(--line2)}.bs-pickbar input{max-width:240px}
.bs-list{max-height:440px;overflow:auto;padding:6px 8px}
.bs-li{display:grid;grid-template-columns:auto auto 1fr auto;gap:10px;align-items:center;padding:7px 10px;border-radius:8px;cursor:pointer;font-size:13px}
.bs-li:hover{background:var(--soft)}.bs-t{color:var(--ink)}.bs-from{font-size:11.5px;color:var(--ink3);white-space:nowrap}
.bs-k{width:20px;height:20px;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font:700 10.5px var(--f-mono)}
.bs-k.q{background:color-mix(in srgb,#7c3aed 12%,transparent);color:#7c3aed}.bs-k.k{background:color-mix(in srgb,#0891b2 12%,transparent);color:#0891b2}
.bs-empty{padding:18px;color:var(--ink3);font-size:13px;margin:0}
.bs-emptyst{border:1px dashed var(--line);border-radius:var(--bs-r);padding:44px 24px;text-align:center;display:flex;flex-direction:column;align-items:center;gap:10px}
.bs-emptyst h3{margin:0;font:600 17px var(--f-display)}.bs-emptyst p{margin:0;max-width:520px;color:var(--ink3);font-size:13px;line-height:1.55}
.bs-edh{display:grid;grid-template-columns:auto 1fr auto;gap:16px;align-items:start;padding:16px 18px;border-bottom:1px solid var(--line2)}
.bs-edt h2{margin:6px 0 0;font:600 19px/1.25 var(--f-display);letter-spacing:-.01em}.bs-edt p{margin:4px 0 0;font-size:12.5px;color:var(--ink3)}
.bs-pub{justify-content:flex-end}.bs-pub input{font-size:12px}
.bs-block{margin:12px 18px 0;padding:10px 12px;border-radius:9px;background:color-mix(in srgb,var(--bad) 8%,transparent);color:var(--bad);font-size:12.5px}
.bs-edb{display:grid;grid-template-columns:minmax(0,1fr) 360px;align-items:start}
.bs-edb aside{border-left:1px solid var(--line2);display:flex;flex-direction:column;position:sticky;top:0}
.bs-side{display:flex;flex-direction:column;gap:10px;padding:16px 18px;border-bottom:1px solid var(--line2)}.bs-side:last-child{border-bottom:0}
.bs-side details summary,.bs-side>summary{cursor:pointer;font-size:12.5px;font-weight:600;color:var(--ink2)}
.bs-side pre{white-space:pre-wrap;font:11.5px/1.5 var(--f-mono);background:var(--soft);padding:10px;border-radius:8px;max-height:220px;overflow:auto;margin:8px 0 0;color:var(--ink2)}
.bs-spec{display:flex;flex-wrap:wrap;gap:4px}.bs-spec span{font:500 11.5px var(--f-mono);background:var(--soft);padding:3px 7px;border-radius:6px;color:var(--ink2)}.bs-spec span.bad{color:var(--bad)}
.bs-checks{display:flex;flex-direction:column;gap:5px;font-size:12.5px;max-height:340px;overflow:auto}.bs-checks div{display:flex;gap:7px}.bs-checks em{display:block;font-style:normal;color:var(--ink3);font-size:11.5px}
.bs-faq{display:grid;grid-template-columns:1fr 1fr;gap:8px}.bs-faq>div{display:flex;flex-direction:column;gap:4px;padding:8px;border:1px solid var(--line2);border-radius:9px}.bs-faq input{font-weight:600}
.bs-blank{align-items:flex-start;padding:40px 24px}.bs-blank h3{margin:0;font:600 17px var(--f-display)}.bs-blank p{margin:0;color:var(--ink3);font-size:13px;max-width:460px}
.bs-log{font-size:12px;color:var(--ink2);padding:4px 0}.bs-log time{display:block;font:11px var(--f-mono);color:var(--ink3)}
.bs-adv>summary{cursor:pointer;font-size:12.5px;font-weight:600;color:var(--ink2);padding:2px 0}.bs-adv>summary em{font-style:normal;font-weight:400;color:var(--ink3);margin-left:4px}.bs-adv[open]{display:flex;flex-direction:column;gap:10px}
.bs-go{display:inline-flex}.bs-go .btn{border-top-right-radius:0;border-bottom-right-radius:0}.bs-go select{border-top-left-radius:0;border-bottom-left-radius:0;margin-left:-1px;width:auto;padding:0 8px;background:var(--ink);color:var(--panel);border-color:var(--ink)}
.bs-lib[open]{padding:10px 12px;border:1px solid var(--line2);border-radius:10px}.bs-lib>summary em{font-style:normal;font-weight:400;color:var(--ink3);margin-left:6px}
.bs-in{font-size:11.5px;font-weight:600;color:var(--ok);white-space:nowrap}
.bs-tbl{border:1px solid var(--line);border-radius:var(--bs-r);background:var(--panel);overflow:hidden}
.bs-tr{display:grid;grid-template-columns:36px minmax(260px,2.2fr) 150px 150px 64px minmax(250px,1.5fr) 84px;gap:12px;align-items:center;padding:12px 14px;border-top:1px solid var(--line2);transition:background .15s}
.bs-tr:first-child{border-top:0}.bs-tr:hover{background:color-mix(in srgb,var(--soft) 55%,transparent)}.bs-tr.on{background:var(--soft)}
.bs-thd{padding:9px 14px;background:var(--soft);font:600 11px/1 var(--f-body);text-transform:uppercase;letter-spacing:.07em;color:var(--ink3)}.bs-thd:hover{background:var(--soft)}
.c{text-align:center;justify-content:center}.bs-cb{display:flex;justify-content:center}.bs-cb input{width:16px;height:16px;cursor:pointer;accent-color:var(--ink)}
.bs-blog{display:flex;gap:12px;align-items:center;min-width:0}
.bs-th{all:unset;cursor:pointer;flex:0 0 96px;border-radius:8px;overflow:hidden;border:1px solid var(--line2)}.bs-th .bs-cover{aspect-ratio:16/9!important;padding:6px}.bs-th .bs-cover.empty span{font-size:9.5px;-webkit-line-clamp:2}.bs-th .bs-cover.empty i{display:none}
.bs-th:focus-visible,.bs-ttl:focus-visible,.bs-ring:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.bs-bt{display:flex;flex-direction:column;gap:6px;min-width:0}
.bs-ttl{all:unset;cursor:pointer;font:600 14.5px/1.3 var(--f-display);color:var(--ink);letter-spacing:-.01em;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.bs-ttl:hover{text-decoration:underline;text-underline-offset:3px}
.bs-sub{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center;min-width:0}.bs-sub>*{flex:0 0 auto;white-space:nowrap}.bs-sub .bs-kind{max-width:none;flex:1;min-width:0}.bs-sub .bs-k{width:17px;height:17px;font-size:9.5px;flex:0 0 auto}
.bs-step{display:flex;flex-direction:column;align-items:flex-start;gap:4px;min-width:0}.bs-step.c{align-items:center}
.bs-done{font-size:12.5px;font-weight:600;color:var(--ok);white-space:nowrap}
.bs-mini{display:flex;gap:10px;font-size:11.5px;color:var(--ink3)}.bs-mini .bs-link{font-size:11.5px}.bs-link[disabled]{opacity:.4;cursor:default}
.bs-run{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;font-weight:600;color:var(--ink)}
.bs-run i{width:13px;height:13px;border-radius:50%;border:2px solid var(--line);border-top-color:var(--ink);animation:bsSpin .8s linear infinite}
@keyframes bsSpin{to{transform:rotate(360deg)}}
.bs-ring{all:unset;cursor:pointer;width:40px;height:40px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(var(--ok) calc(var(--s)*1%),var(--line2) 0);position:relative}
.bs-ring:before{content:"";position:absolute;inset:4px;border-radius:50%;background:var(--panel)}.bs-ring b{position:relative;font:700 12.5px var(--f-display);color:var(--ok);font-variant-numeric:tabular-nums}
.bs-ring.low{background:conic-gradient(var(--bad) calc(var(--s)*1%),var(--line2) 0)}.bs-ring.low b{color:var(--bad)}
.bs-ring.none{cursor:default;background:none;border:2px dashed var(--line);box-sizing:border-box;color:var(--ink3);font-size:13px}.bs-ring.none:before{display:none}
.bs-ring.big{width:54px;height:54px}.bs-ring.big:before{inset:5px}.bs-ring.big b{font-size:16px}
.bs-pubc{display:flex;gap:6px;align-items:center;width:100%}.bs-dsel{flex:1;min-width:0;max-width:240px;font-size:12.5px}
.bs-live{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;font-weight:600;color:var(--ink)}.bs-live i{width:8px;height:8px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 3px color-mix(in srgb,var(--ok) 20%,transparent)}
.bs-more{display:flex;gap:2px;justify-content:flex-end;opacity:.55;transition:opacity .15s}.bs-tr:hover .bs-more,.bs-more:focus-within{opacity:1}
.bs-bulk{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 14px;border-radius:var(--bs-r);background:var(--ink);color:var(--panel);position:sticky;top:8px;z-index:5;box-shadow:var(--lift)}
.bs-bulk b{font-size:13px;margin-right:6px}.bs-bulk .btn.ghost{color:var(--panel)}.bs-bulk .btn.ok{background:var(--ok);color:#fff;border-color:var(--ok)}.bs-bulk .bs-pubc{width:auto}
.bs-scrim{position:fixed;inset:0;background:rgba(15,18,30,.34);z-index:60}
.bs-drawer{position:fixed;top:0;right:0;bottom:0;width:min(760px,100vw);background:var(--panel);z-index:61;overflow:auto;box-shadow:-24px 0 60px rgba(15,18,30,.18)}
.bs-dh{display:flex;justify-content:space-between;gap:14px;padding:20px 24px 14px}.bs-dh h2{margin:8px 0 0;font:600 20px/1.25 var(--f-display);letter-spacing:-.015em}.bs-dh p{margin:4px 0 0;font-size:12.5px;color:var(--ink3)}
.bs-dbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 24px;border-top:1px solid var(--line2);border-bottom:1px solid var(--line2)}
.bs-dmeta{display:flex;flex-direction:column;gap:2px}.bs-dmeta b{font-size:13.5px}.bs-dmeta span{font-size:12px;color:var(--ink3)}
.bs-dpub{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:12px 24px;background:var(--soft)}.bs-dpub input{font-size:12px}
.bs-dgrid{display:grid;grid-template-columns:1fr 1fr;gap:16px;padding:18px 24px}.bs-dgrid h4{margin:0 0 8px;font:600 11px/1 var(--f-body);text-transform:uppercase;letter-spacing:.08em;color:var(--ink3);display:flex;gap:8px}
.bs-dgrid h4 em{font:500 11px var(--f-mono);text-transform:none;letter-spacing:0;color:var(--ok)}.bs-dgrid h4 em.bad{color:var(--bad)}
.bs-serp{padding:14px;border:1px solid var(--line2);border-radius:12px;font-family:arial,sans-serif;background:#fff;color:#202124}
.bs-surl{display:flex;gap:9px;align-items:center;font-size:12px;color:#4d5156}.bs-surl i{width:26px;height:26px;border-radius:50%;background:#f1f3f4;display:grid;place-items:center;font:700 12px arial;color:#5f6368;font-style:normal}.bs-surl span{display:flex;flex-direction:column;line-height:1.3}.bs-surl b{font-weight:400;color:#202124;font-size:13px}
.bs-serp h3{margin:8px 0 3px;font:400 19px/1.3 arial,sans-serif;color:#1a0dab}.bs-serp p{margin:0;font-size:13.5px;line-height:1.55;color:#4d5156}
.bs-og{border:1px solid var(--line2);border-radius:12px;overflow:hidden;background:#fff;color:#0f1419}.bs-og img,.bs-og0{width:100%;aspect-ratio:1200/630;object-fit:cover;display:block;background:var(--soft)}.bs-og0{display:grid;place-items:center;font-size:12px;color:var(--ink3)}
.bs-og>div{padding:10px 12px;display:flex;flex-direction:column;gap:2px}.bs-og span{font-size:11px;color:#536471}.bs-og b{font-size:13.5px;line-height:1.3}.bs-og p{margin:0;font-size:12.5px;color:#536471;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.bs-read{padding:8px 56px 56px;max-width:680px;margin:0 auto;font:17px/1.75 Georgia,'Iowan Old Style',serif;color:var(--ink)}
.bs-read h1{font:700 32px/1.2 var(--f-display);letter-spacing:-.02em;margin:22px 0 14px}.bs-read h2{font:700 22px/1.3 var(--f-display);margin:34px 0 10px}.bs-read h3{font:600 18px/1.35 var(--f-display);margin:24px 0 8px}
.bs-read p,.bs-read li{margin:0 0 16px}.bs-read a{color:inherit;text-underline-offset:3px}.bs-read img{max-width:100%;border-radius:10px}.bs-hero-img{display:block;width:100%;margin-top:12px}
.bs-read table{border-collapse:collapse;width:100%;font:14px/1.5 var(--f-body)}.bs-read th,.bs-read td{border:1px solid var(--line);padding:7px 10px;text-align:left}.bs-read .t{overflow:auto;margin:0 0 18px}
.bs-read blockquote{margin:0 0 16px;padding:2px 18px;border-left:3px solid var(--ink)}.bs-read code{font:14px var(--f-mono);background:var(--soft);padding:1px 5px;border-radius:4px}
.bs-read details{border-top:1px solid var(--line2);padding:12px 0}.bs-read summary{cursor:pointer;font:600 16px var(--f-display)}.bs-read details p{margin:8px 0 0}
@media(max-width:1280px){.bs-tr{grid-template-columns:28px minmax(250px,1.7fr) 118px 124px 48px minmax(190px,1fr) 32px;gap:10px}.bs-th{flex-basis:64px}.bs-sub .bs-kind{display:none}}
@media(max-width:1020px){.bs-thd{display:none}.bs-tr{grid-template-columns:28px 1fr 1fr;row-gap:12px}.bs-cb{grid-row:1/span 4;align-self:start;padding-top:4px}.bs-blog{grid-column:2/-1}.bs-step{grid-column:span 1}.bs-step:before{content:attr(data-h);font:600 10.5px var(--f-body);text-transform:uppercase;letter-spacing:.07em;color:var(--ink3)}.bs-step.c{align-items:flex-start}.bs-more{grid-column:2/-1;justify-content:flex-start;opacity:1}.bs-dgrid{grid-template-columns:1fr}.bs-read{padding:8px 24px 40px}}
.bs-tbl{container-type:inline-size}@container (max-width:900px){.bs-thd{display:none}.bs-tr{grid-template-columns:28px 1fr 1fr;row-gap:12px}.bs-cb{grid-row:1/span 4;align-self:start;padding-top:4px}.bs-blog{grid-column:2/-1}.bs-step{grid-column:span 1}.bs-step:before{content:attr(data-h);font:600 10.5px var(--f-body);text-transform:uppercase;letter-spacing:.07em;color:var(--ink3)}.bs-step.c{align-items:flex-start}.bs-more{grid-column:2/-1;justify-content:flex-start;opacity:1}.bs-dgrid{grid-template-columns:1fr}.bs-read{padding:8px 24px 40px}}
.bs-topics{border:1px solid var(--line);border-radius:var(--bs-r);background:var(--panel)}.bs-topics .bs-ph{align-items:center;flex-wrap:wrap}.bs-topics .bs-ph h2{display:flex;align-items:center;gap:6px}.bs-topics input[type=search]{max-width:220px}
.bs-tl{display:flex;flex-direction:column}
.bs-topic{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 18px;border-top:1px solid var(--line2)}.bs-topic:first-child{border-top:0}.bs-topic:hover{background:color-mix(in srgb,var(--soft) 55%,transparent)}
.bs-tt{display:flex;align-items:center;gap:10px;min-width:0;flex:1;font-size:13.5px}.bs-tt .bs-t,.bs-tt b{color:var(--ink);min-width:0}.bs-tt .bs-from{margin-left:auto}
.bs-topic.open{flex-direction:column;align-items:stretch;background:var(--soft);padding:14px 18px}
.bs-genf{display:grid;grid-template-columns:2fr 1fr;gap:10px;align-items:end}.bs-genf .bs-row{grid-column:1/-1}
@media(max-width:720px){.bs-genf{grid-template-columns:1fr}.bs-tt{flex-wrap:wrap}.bs-tt .bs-from{margin-left:0}}
@media(max-width:1100px){.bs-edb{grid-template-columns:1fr}.bs-edb aside{border-left:0;border-top:1px solid var(--line2);position:static}.bs-cols{grid-template-columns:1fr}.bs-cols>.bs-sec+.bs-sec{border-left:0;border-top:1px solid var(--line2)}}
@media(max-width:720px){.bs-rail{grid-template-columns:repeat(3,1fr)}.bs-2,.bs-3,.bs-faq{grid-template-columns:1fr}.bs-edh{grid-template-columns:1fr}.bs-pub{justify-content:flex-start}.bs-sp{display:none}}
/* Blog page: overview card, list heading, calmer chips */
html #view .blx .card{border-radius:18px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
html #view .blx-c{display:flex;flex-direction:column;gap:16px;padding:22px 24px}
html #view .blx-c h2{margin:0;font:600 16px/1.3 var(--f-display);letter-spacing:-.015em;color:var(--ink)}html #view .blx-c>header p{margin:3px 0 0;font-size:12.5px;color:var(--ink3)}
html #view .blx-say p{margin:0}html #view .blx-say .big{font:600 22px/1.3 var(--f-display);letter-spacing:-.02em;color:var(--ink)}html #view .blx-say .big b{color:#2B8A5E;font-weight:650}html #view .blx-say .sub{margin-top:8px;font-size:12.5px;color:var(--ink3)}
html #view .blx-stack{display:flex;gap:2px;height:12px;border-radius:6px;overflow:hidden;background:var(--soft)}
html #view .blx-lg{display:flex;flex-wrap:wrap;gap:4px;margin:0 0 0 -10px;padding:0;list-style:none}
html #view .blx-lg button{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;gap:7px;padding:6px 10px;border-radius:8px;font-size:12.5px;color:var(--ink2);cursor:pointer}
html #view .blx-lg button:hover{background:var(--soft)}html #view .blx-lg button.on{background:var(--soft);color:var(--ink);box-shadow:inset 0 0 0 1px var(--line)}
html #view .blx-lg button:focus-visible{outline:2px solid var(--ink);outline-offset:1px}
html #view .blx-lg i{width:9px;height:9px;border-radius:2px}html #view .blx-lg b{font-weight:600;color:var(--ink);font-variant-numeric:tabular-nums}
.blx-n{font:600 11px/1 var(--f-mono);font-style:normal;padding:3px 6px;border-radius:999px;background:#EDF6F0;color:#145C3E}
html #view .blx-lh{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:6px 0 -4px}
html #view .blx-lh h2{display:flex;align-items:center;gap:8px;margin:0;font:600 16px var(--f-display);letter-spacing:-.015em;color:var(--ink)}html #view .blx-lh h2 span{font:500 12px var(--f-mono);color:var(--ink3)}
html #view .blx-lh .sa-link{padding:0;border:0;background:none;font:500 13px var(--f-body);color:var(--ink);cursor:pointer}html #view .blx-lh .sa-link:hover{text-decoration:underline}
html #view .bs-tbl,html #view .bs-topics,html #view .bs-compose{border-radius:18px}
html #view .p9-act .bs-go .btn{height:38px;border-radius:10px 0 0 10px}html #view .p9-act .bs-go select{height:38px;min-width:0;width:auto;margin:0 0 0 -1px;padding:0 26px 0 12px;border:1px solid var(--ink);border-radius:0 10px 10px 0;background-color:var(--ink);color:var(--panel);font-weight:600}
html #view .blx-lg{margin-top:auto}
html #view .blx-top .p9-hd>.p9-ttl{flex:1 1 320px;min-width:0}
.bs-pill{text-transform:none;letter-spacing:0;white-space:nowrap}.bs-pill.info{background:#EDF6F0;color:#145C3E}
.bs-k.q,.bs-k.k{background:var(--soft);color:var(--ink2)}
@media(prefers-reduced-motion:reduce){.bs-cover.empty i,.bs-pill.run:before,.bs-run i{animation:none}}`;
  css.textContent += `
.bs-cat{display:inline-block;padding:1px 8px;border-radius:99px;font:600 11px/18px var(--f-ui,inherit);background:#E7F5EE;color:var(--good,#0F8A3C)}.bs-cat.transactional{background:var(--accentSoft,#ECEFFF);color:var(--accentInk,#1C2FB8)}
.kit{display:grid;grid-template-columns:280px minmax(0,1fr);gap:16px;align-items:start}
.kit-list{display:flex;flex-direction:column;gap:6px;position:sticky;top:12px}.kit-list button{all:unset;box-sizing:border-box;display:flex;flex-direction:column;gap:4px;padding:10px 12px;border:1px solid var(--line);border-radius:12px;background:var(--panel,#fff);cursor:pointer}
.kit-list button.on{border-color:var(--ink);box-shadow:0 0 0 1px var(--ink)}.kit-list b{font-size:13px;line-height:1.3}.kit-list small{font-size:12px;color:var(--ink2)}
.kit-main{display:flex;flex-direction:column;gap:16px}.kit-sec{border:1px solid var(--line);border-radius:16px;background:var(--panel,#fff);padding:16px 18px}.kit-sec h4{margin:16px 0 6px;font-size:13px}
.kit-row{display:flex;gap:8px;align-items:center}.kit-row input{flex:1;min-width:0}
.kit-img{display:flex;gap:14px;align-items:flex-start}.kit-img img{width:260px;max-width:45%;border-radius:10px;border:1px solid var(--line)}
.kit-prev{margin-top:10px;max-height:420px;overflow:auto;border:1px solid var(--line);border-radius:10px;padding:12px 16px;font-size:14px;line-height:1.55}
.kit-sites{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:10px}.kit-site{display:flex;flex-direction:column;gap:6px;border:1px solid var(--line);border-radius:12px;padding:12px}
.kit-site>div:first-child{display:flex;justify-content:space-between;gap:8px}.kit-site.done{border-color:var(--good,#0F8A3C)}.kit-site small{color:var(--ink2);font-size:12px}
@media(max-width:900px){.kit{grid-template-columns:1fr}.kit-list{position:static}}`;
  document.getElementById('bs-css')?.remove(); document.head.append(css);

  try{  // CMS keys for the publish dropdown, in API keys → Website / CMS
    const grp = KEY_GROUPS.find(g => g[0].includes('Website')) || KEY_GROUPS[KEY_GROUPS.length - 1];
    for(const r of [['GHOST_URL', 'Ghost site URL', '', 'https://yourblog.ghost.io'], ['GHOST_ADMIN_KEY', 'Ghost Admin API key (Settings → Integrations, id:secret)', '', ''],
      ['SHOPIFY_STORE', 'Shopify store domain', '', 'yourstore.myshopify.com'], ['SHOPIFY_TOKEN', 'Shopify Admin API token (write_content)', '', 'shpat_…'], ['SHOPIFY_BLOG_ID', 'Shopify blog ID (Online Store → Blog posts → Manage blogs, number in the URL)', '', '']])
      if(!grp[1].some(x => x[0] === r[0])) grp[1].push(r);
  }catch(_){}
})();
