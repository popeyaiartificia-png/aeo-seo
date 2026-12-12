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
  const has = v => v !== '' && v != null;
  function eff(it){  // what this blog actually uses: its own value, else the studio default
    const c = cfg(), o = it.cfg || {}, oi = o.img || {};
    return {master: has(o.master) ? o.master : c.master, words: +(has(o.words) ? o.words : blogS().words) || 1400,
      img: {...c.img, prompt: has(oi.prompt) ? oi.prompt : c.img.prompt, style: [c.img.style, oi.style].filter(Boolean).join('. '),
        size: has(oi.size) ? oi.size : c.img.size, fmt: has(oi.fmt) ? oi.fmt : c.img.fmt, maxMb: +(has(oi.maxMb) ? oi.maxMb : c.img.maxMb) || 0.4}};
  }
  const overrides = it => { const o = it.cfg || {}, oi = o.img || {}; return [has(o.master) && 'master prompt', has(o.words) && 'length', ...['prompt', 'style', 'size', 'fmt', 'maxMb'].filter(k => has(oi[k])).map(k => ({prompt: 'image prompt', style: 'image style', size: 'resolution', fmt: 'format', maxMb: 'file size'})[k])].filter(Boolean); };
  function imgPrompt(it){
    const e = eff(it), I = aivIdentity(), d = it.draft || {};
    const v = {title: d.title || it.q, keyword: d.primary_keyword || it.kw || it.q, question: it.q, excerpt: d.excerpt || d.meta_description || it.q,
      brand: I.name, industry: I.industry || 'business', country: I.country || 'the target market', style: e.img.style || 'natural, realistic editorial photography'};
    return e.img.prompt.replace(/\{\{(\w+)\}\}/g, (m, k) => v[k] ?? m);
  }

  // ---------------------------------------------------------------- adding topics (from anywhere)
  blogAdd = function(text, from, kw){
    text = String(text || '').trim(); if(text.length < 3 || blogHas(text)) return null;
    const it = {id: 'BLG' + (++S.seq), q: text, kw: String(kw || '').trim(), src: from || 'Manual', stage: 'idea', at: nowIso(), log: [{at: nowIso(), msg: 'Added from ' + (from || 'manual')}]};
    blogS().items.unshift(it); return it;
  };
  window.blogBtn = (text, from, kw) => !text ? '' : blogHas(text) ? '<span class="bs-in" title="Already in Blog studio">✓ In Blog</span>'
    : `<button class="btn sm ghost bs-send" data-a="blogAdd" data-q="${esc(text)}" data-src="${esc(from)}"${kw ? ` data-kw="${esc(kw)}"` : ''} title="Send to Blog studio">✍ Blog</button>`;

  function research(){  // every generated question and keyword not yet in the studio
    const out = [], seen = new Set(), push = (text, from, kind, kw, note) => { text = String(text || '').trim(); const n = blogNorm(text); if(text.length < 3 || seen.has(n) || blogHas(text)) return; seen.add(n); out.push({text, from, kind, kw: kw || '', note: note || ''}); };
    try{ (aiv().prompts || []).forEach(p => push(p.q, 'AI prompts', 'q', '', p.intent)); }catch(_){}
    try{ blogGapsAll().forEach(([q, from]) => push(q, from, 'q')); }catch(_){}
    (S.keywords || []).forEach(k => push(k.kw, 'Keywords & ranks', 'k', k.kw, k.pos ? 'position ' + k.pos : ''));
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
      const j = await blogApi('/api/blog-engine/draft', {question: it.q, keyword: it.kw || '', related: blogRelated(it.q), cited: blogCited(it.q), ...ctx,
        rules: [ctx.rules, it.notes].filter(Boolean).join('\n'), words: e.words, master_prompt: e.master, min_score: cfg().minScore, language: aiv().settings.lang});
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
  { const _pub = blogPublish; blogPublish = async function(id, mode){
    const it = blogS().items.find(x => x.id === id);
    if(it && mode !== 'draft' && low(it)){ toast(`SEO score ${score(it)}: this studio needs ${cfg().minScore}+ to publish. Press Auto-fix.`); return; }
    RUN.add(id); try{ return await _pub(id, mode); }finally{ RUN.delete(id); } }; }
  async function blogFix(id){
    const it = blogS().items.find(x => x.id === id); if(!it?.draft || RUN.has(id)) return;
    const ctx = blogCtx(), before = score(it); RUN.add(id); it.busy = 'Raising SEO score'; render();
    try{
      const j = await blogApi('/api/blog-engine/fix', {draft: it.draft, identity: ctx.identity, pages: aivPages().map(p => p.url), competitors: ctx.competitors,
        words: eff(it).words, sources: it.research?.sources, question: it.q, keyword: it.kw || it.draft.primary_keyword, min_score: cfg().minScore});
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

  function cover(it, big){
    const u = it.img?.url || it.draft?.cover, h = hue(it.kw || it.q);
    if(u) return `<div class="bs-cover${big ? ' big' : ''}" style="aspect-ratio:${(it.img ? it.img.width + '/' + it.img.height : '16/9')}"><img src="${esc(src(u))}" alt="${esc(it.draft?.cover_alt || '')}" loading="lazy"></div>`;
    return `<div class="bs-cover empty${big ? ' big' : ''}" style="--h:${h}"><span>${esc(it.kw || it.q)}</span>${it.busy === 'Creating image' ? '<i>Creating image…</i>' : ''}</div>`;
  }

  function card(it){
    const d = it.draft, s = score(it), busy = !!it.busy;
    const act = it.stage === 'idea'
      ? `<button class="btn pri sm" data-a="blogDraft" data-x="${it.id}" ${busy ? 'disabled' : ''}>✍ Write</button><button class="btn ghost sm" data-a="bsOpen" data-x="${it.id}">Settings</button><button class="btn ghost sm bs-x" data-a="blogDel" data-x="${it.id}" title="Remove from studio" aria-label="Remove">✕</button>`
      : `<button class="btn pri sm" data-a="bsOpen" data-x="${it.id}">Open</button>${it.url ? `<a class="btn ghost sm" href="${esc(it.url)}" target="_blank" rel="noopener">View ↗</a>` : ''}`;
    return `<article class="bs-card${busy ? ' is-busy' : ''}">${cover(it)}
      <div class="bs-card-b"><div class="bs-row">${stagePill(it)}<span class="bs-kind">${it.kw && blogNorm(it.kw) === blogNorm(it.q) ? 'Keyword' : 'Question'} · ${esc(it.src)}</span></div>
      <h3>${esc(d?.title || it.q)}</h3>${d ? `<p class="bs-target">Answers: ${esc(it.q)}</p>` : ''}
      <div class="bs-stats">${d ? `<span>${words(d.markdown)} words</span>` : `<span>~${eff(it).words} words</span>`}${s != null ? `<span class="bs-score${low(it) ? ' low' : ''}" style="--s:${s}"><i></i>SEO ${s}</span>` : ''}${overrides(it).length ? '<span title="Has its own settings">⚙ custom</span>' : ''}${it.err ? `<span class="bs-err" title="${esc(it.err)}">failed</span>` : ''}</div>
      <div class="bs-row bs-act">${act}</div></div></article>`;
  }

  function settings(){
    const c = cfg(), i = c.img, D = blogS().dests, B = blogS(), hosted = D?.hosted || [];
    const dest = (k, t, ready, sub) => `<label class="${B.dest === k ? 'on' : ''}"><span class="row" style="gap:6px;align-items:center"><input type="radio" name="bpdest" data-ch="blogDest" data-x="${k}" ${B.dest === k ? 'checked' : ''}><b>${t}</b><span class="aiv-pill ${ready ? 'ok' : 'warn'}">${ready ? 'Connected' : 'Not set up'}</span></span><span class="faint">${sub}</span></label>`;
    return `<section class="bs-panel"><header class="bs-ph"><div><h2>Studio settings</h2><p>Saved with this project and used for every blog. Any blog can override them in its own settings.</p></div><button class="btn ghost sm" data-a="bsSettings">Done</button></header>
      <div class="bs-cols">
      <div class="bs-sec"><h4>Writing</h4>
        ${field('Master prompt', `<textarea class="bs-mono" rows="6" data-ch="bsCfg" data-k="master" placeholder="Paste your master prompt here. Leave empty to use the built-in SEO + AEO prompt.">${esc(c.master)}</textarea>`, c.master.trim() ? 'Your prompt is used for every blog' : 'Empty: the built-in prompt is used')}
        <details class="bs-adv"><summary>How it works</summary><div class="bs-hint">Optional. It replaces only the writing instructions: your keywords, site pages, competitors and live Google research are always sent with it, and the AI always returns title, meta, slug, FAQ and article. Variables: ${['name', 'domain', 'country', 'question', 'keyword', 'words', 'audience', 'language'].map(v => `<code>{${v}}</code>`).join(' ')}</div>
        <div class="bs-row"><button class="btn ghost sm" data-a="bsLoadBuiltin">Load the built-in prompt to edit</button>${c.master ? '<button class="btn ghost sm" data-a="bsClearMaster">Clear (use built-in)</button>' : ''}</div></details>
        <div class="bs-2">${field('Length', `<select data-ch="blogWords">${WORDS.map(n => opt(String(n), '~' + n + ' words', String(B.words))).join('')}</select>`)}
          ${field('Minimum SEO score', `<select data-ch="bsCfg" data-k="minScore">${[90, 95, 100].map(n => opt(String(n), n + ' / 100', String(c.minScore))).join('')}</select>`, 'AI revises until it gets there')}</div>
        <h4>Publish to</h4><div class="bp-dest bs-dest">
          ${dest('hosted', 'Hosted blog', hosted.length > 0, hosted.length ? `<select data-ch="blogHosted">${hosted.map(h => opt(h.id, h.name + ' — ' + h.url.replace(/^https?:\/\//, ''), B.blogId)).join('')}</select>` : `<span>Fast, SEO-ready, hosted by Papermark.</span><button class="btn sm pri" data-a="blogMakeHosted" style="align-self:flex-start;margin-top:4px">Create hosted blog</button>`)}
          ${dest('wordpress', 'WordPress', !!D?.wordpress?.ready, D?.wordpress?.ready ? esc(D.wordpress.site) : 'Add WP_URL, WP_USER and an application password in API keys')}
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
          ${field('Image prompt', `<textarea class="bs-mono" rows="11" data-ch="bsCfg" data-k="img.prompt">${esc(i.prompt)}</textarea>`, 'filled in per blog')}
          <div class="bs-hint">Variables: ${IMG_VARS.map(v => `<code>{{${v}}}</code>`).join(' ')} · Cropped to the exact size, then compressed until it fits the file size. <button class="bs-link" data-a="bsResetImg">Reset image prompt</button></div></details></div>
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
      ? `<button class="btn ok sm" data-a="blogPub" data-x="${it.id}" data-m="publish" ${stop ? 'disabled' : ''}>Publish now</button><input type="datetime-local" id="bpAt_${it.id}" aria-label="Publish date"><button class="btn sm" data-a="blogPub" data-x="${it.id}" data-m="schedule" ${stop ? 'disabled' : ''}>Schedule</button><button class="btn ghost sm" data-a="blogPub" data-x="${it.id}" data-m="draft" ${busy ? 'disabled' : ''}>Save as draft on site</button>`
      : `<button class="btn sm" data-a="blogPub" data-x="${it.id}" data-m="publish" ${stop ? 'disabled' : ''}>↻ Update on site</button>`;
    const main = d ? `<div class="bs-sec">
        ${field('Title (H1)', `<input type="text" class="bs-title" data-ch="blogEd" data-x="${it.id}" data-k="title" value="${esc(d.title)}">`)}
        ${field('Article', `<textarea class="bs-mono bs-md" data-ch="blogEd" data-x="${it.id}" data-k="markdown">${esc(d.markdown)}</textarea>`, bl.length ? 'replace every [placeholder] with a real fact' : '')}
        <details class="bs-adv"><summary>SEO details & FAQ <em>filled by AI</em></summary>
        <div class="bs-2">${field('URL slug', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="slug" value="${esc(d.slug)}">`)}${field('Tags', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="tags" value="${esc((d.tags || []).join(', '))}">`, 'comma separated')}</div>
        <div class="bs-2">${field('Meta title', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="meta_title" value="${esc(d.meta_title)}">`, `${(d.meta_title || '').length}/60`)}${field('Meta description', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="meta_description" value="${esc(d.meta_description)}">`, `${(d.meta_description || '').length}/160`)}</div>
        ${field('Image alt text', `<input type="text" data-ch="blogEd" data-x="${it.id}" data-k="cover_alt" value="${esc(d.cover_alt || '')}">`)}
        <h4>FAQ <em>published as FAQPage schema</em></h4><div class="bs-faq">${(d.faq || []).map((f, i) => `<div><input type="text" data-ch="blogFaq" data-x="${it.id}" data-i="${i}" data-k="q" value="${esc(f.q)}"><textarea rows="3" data-ch="blogFaq" data-x="${it.id}" data-i="${i}" data-k="a">${esc(f.a)}</textarea></div>`).join('')}</div></details>
        <div class="bs-row"><button class="btn sm" data-a="blogCheck" data-x="${it.id}">Save edits & re-check</button><span class="faint" style="font-size:12px">${esc(it.model || '')}${it.promptUsed ? ' · ' + (it.promptUsed === 'master' ? 'your master prompt' : 'built-in prompt') : ''}</span></div></div>`
      : `<div class="bs-sec bs-blank"><h3>Not written yet</h3><p>AI does the rest: keyword, outline, article, SEO fields, FAQ and image. Add a note on the right only if you want to steer it.</p><button class="btn pri" data-a="blogDraft" data-x="${it.id}" ${busy ? 'disabled' : ''}>${it.busy === 'Writing' ? 'Writing…' : '✍ Write this blog'}</button></div>`;
    const imgCard = `<div class="bs-side"><h4>Featured image</h4>${cover(it, true)}
        ${img ? `<div class="bs-spec"><span>${img.width}×${img.height}</span><span>${esc(img.format.toUpperCase())}</span><span class="${img.fits ? '' : 'bad'}">${kb(img.bytes)}</span><span>${esc(img.model)}</span></div>` : `<div class="bs-spec"><span>Will be ${w}×${h}</span><span>${e.img.fmt.toUpperCase()}</span><span>≤ ${e.img.maxMb} MB</span></div>`}
        <div class="bs-row"><button class="btn sm" data-a="bsImg" data-x="${it.id}" ${busy ? 'disabled' : ''}>${it.busy === 'Creating image' ? 'Creating…' : img ? '↻ New image' : 'Create image'}</button>${img ? `<a class="btn ghost sm" href="${esc(src(img.url))}" target="_blank" rel="noopener" download>Download</a><button class="btn ghost sm" data-a="bsImgDel" data-x="${it.id}">Remove</button>` : ''}</div>
        <details><summary>${img ? 'Prompt used' : 'Prompt that will be sent'}</summary><pre>${esc(img ? img.prompt : imgPrompt(it))}</pre></details></div>`;
    const own = `<div class="bs-side"><h4>This blog's settings ${overrides(it).length ? `<button class="bs-link" data-a="bsResetItem" data-x="${it.id}">Use studio settings</button>` : ''}</h4>
        <p class="bs-hint">All optional. Empty fields use the studio settings. ${overrides(it).length ? 'Custom: ' + overrides(it).join(', ') + '.' : ''}</p>
        ${field('Anything the AI should know?', `<textarea rows="3" data-ch="bsNote" data-x="${it.id}" placeholder="e.g. mention our 600×1200 slabs, target hotel architects, no prices">${esc(it.notes || '')}</textarea>`)}
        <div class="bs-2">${field('Length', `<select data-ch="bsItem" data-x="${it.id}" data-k="words">${opt('', 'Studio (~' + blogS().words + ')', o.words ?? '')}${WORDS.map(n => opt(String(n), '~' + n + ' words', o.words ?? '')).join('')}</select>`)}
          ${field('Focus keyword', `<input type="text" data-ch="bsKw" data-x="${it.id}" value="${esc(it.kw || '')}" placeholder="AI picks one">`)}</div>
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

  function vStudio(){
    const B = blogS(); if(!B.dests) setTimeout(() => blogDests(), 0);
    B.items.forEach(i => { if(i.busy && !RUN.has(i.id)) i.busy = null; });
    const c = cfg(), open = B.items.find(i => i.id === S.ui.bpOpen);
    const st = S.ui.bpStage || 'all', counts = Object.fromEntries(Object.keys(STAGE).map(k => [k, B.items.filter(i => i.stage === k).length]));
    const items = B.items.filter(i => st === 'all' || i.stage === st), ideas = counts.idea, newN = research().length;
    const n = +S.ui.bsN || 3, queued = Math.min(n, ideas);
    const head = `<header class="bs-hero"><div><h1>Blog studio</h1><p>AI picks the topics from your keywords, AI questions and competitor gaps, writes the article and makes the image. You review and publish.</p>
        <div class="bs-meta"><button class="bs-chip ${c.master.trim() ? 'on' : ''}" data-a="bsSettings">${c.master.trim() ? '● Your master prompt' : '○ Built-in prompt'}</button><button class="bs-chip" data-a="bsSettings">${c.img.on ? `Images ${c.img.size.replace('x', '×')} · ${c.img.fmt.toUpperCase()} · ≤ ${c.img.maxMb} MB` : 'Images off'}</button><button class="bs-chip" data-a="bsSettings">~${B.words} words · ${esc({hosted: 'Hosted blog', wordpress: 'WordPress', webhook: 'Webhook'}[B.dest] || B.dest)}</button></div></div>
      <div class="bs-row"><button class="btn ghost" data-a="bsSettings">⚙ Settings</button><button class="btn ghost" data-a="bsPicker">＋ Choose topics${newN ? ` <b class="bs-badge">${newN}</b>` : ''}</button>
        <span class="bs-go"><button class="btn pri" data-a="bsAuto" ${RUN.size || (!ideas && !newN) ? 'disabled' : ''} title="${queued ? `Writes ${queued} queued topic${queued === 1 ? '' : 's'}${n > queued ? ` + ${n - queued} picked by AI` : ''}` : 'AI picks the best topics from your research'}">${RUN.size ? 'Writing…' : `✨ Write ${n} blog${n === 1 ? '' : 's'} for me`}</button><select data-ch="ui" data-k="bsN" aria-label="How many blogs">${[1, 3, 5, 10].map(x => opt(String(x), String(x), String(n))).join('')}</select></span></div></header>`;
    if(open) return `<div class="bs">${head}${S.ui.bsSet ? settings() : ''}${editor(open)}</div>`;
    return `<div class="bs">${head}${S.ui.bsSet ? settings() : ''}${S.ui.bsPick ? picker() : ''}
      <nav class="bs-rail" aria-label="Filter by stage"><button class="${st === 'all' ? 'on' : ''}" data-a="ui" data-k="bpStage" data-x="all"><b>${B.items.length}</b>All blogs</button>${Object.entries(STAGE).map(([k, [l]]) => `<button class="${st === k ? 'on' : ''}" data-a="ui" data-k="bpStage" data-x="${k}"><b>${counts[k]}</b>${l}</button>`).join('')}</nav>
      <div class="bs-compose"><input type="text" id="bsNew" placeholder="Or type your own topic: a question or a keyword (optional)" aria-label="New blog topic"><button class="btn" data-a="bsAdd">Add</button></div>
      ${items.length ? `<div class="bs-grid">${items.map(card).join('')}</div>` : `<div class="bs-emptyst"><h3>${B.items.length ? 'Nothing in this stage' : 'No blogs yet'}</h3><p>${newN ? `Press <b>✨ Write ${n} blogs for me</b> and AI picks the best of ${newN} topics from your research.` : 'Research keywords or generate AI questions first, or type a topic above.'} You can also press <b>✍ Blog</b> next to any keyword or question in the app.</p></div>`}</div>`;
  }
  vBlogPipe = vStudio;  // merge.js mounts it as the Blog page's first tab
  if(typeof VIEWS === 'object') VIEWS.aivblog = vStudio;

  // ---------------------------------------------------------------- events
  const setPath = (o, path, v) => { const ks = path.split('.'); const last = ks.pop(); ks.forEach(k => o = o[k] = o[k] || {}); o[last] = v; };
  const value = (e, k) => e.target.type === 'checkbox' ? e.target.checked : /maxMb|words|minScore/.test(k) ? (e.target.value === '' ? '' : +e.target.value) : e.target.value.trim() === '' ? '' : e.target.value;
  Object.assign(CH, {
    bsCfg: (e, ds) => { let v = value(e, ds.k); if(ds.k === 'img.size' && !/^\d{3,4}x\d{3,4}$/.test(v)){ toast('Size as width x height, e.g. 1600x900'); return; } if(ds.k === 'img.maxMb') v = Math.min(20, Math.max(0.03, +v || 0.4)); setPath(cfg(), ds.k, v); },
    bsItem: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(!it) return; it.cfg = it.cfg || {}; setPath(it.cfg, ds.k, value(e, ds.k)); },
    bsKw: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it) it.kw = e.target.value.trim(); },
    bsNote: (e, ds) => { const it = blogS().items.find(x => x.id === ds.x); if(it) it.notes = e.target.value.trim(); },
    bsSel: (e, ds) => { (S.ui.bsSel = S.ui.bsSel || {})[ds.x] = e.target.checked; },
  });
  Object.assign(ACT, {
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
    bsResetImg: () => { cfg().img.prompt = IMG_PROMPT; toast('Image prompt reset'); },
    bsClearMaster: () => { cfg().master = ''; toast('Using the built-in prompt'); },
    bsLoadBuiltin: async () => { try{ const j = await blogApi('/api/blog-engine/defaults'); const c = cfg(); if(c.master.trim() && !confirm('Replace your master prompt with the built-in one?')) return 'norender'; c.master = j.master_prompt; S.ui.bsSet = true; toast('Built-in prompt loaded: edit it, it is now your master prompt'); }catch(e){ toast(e.message); } },
    bsResetItem: ds => { const it = blogS().items.find(x => x.id === ds.x); if(it){ it.cfg = {}; toast('This blog now uses the studio settings'); } },
    bsImg: ds => { blogImage(ds.x); return 'norender'; },
    bsFix: ds => { blogFix(ds.x); return 'norender'; },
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
.bs-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(272px,1fr));gap:14px}
.bs-card{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:var(--bs-r);background:var(--panel);overflow:hidden;transition:box-shadow .2s,transform .2s,border-color .2s}
.bs-card:hover{box-shadow:var(--lift);border-color:var(--line);transform:translateY(-1px)}
.bs-card.is-busy{border-color:var(--ink3)}
.bs-cover{position:relative;aspect-ratio:16/9;background:var(--soft);overflow:hidden}
.bs-cover img{width:100%;height:100%;object-fit:cover;display:block}
.bs-cover.empty{display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-end;padding:14px;background:linear-gradient(135deg,hsl(var(--h) 45% 94%),hsl(calc(var(--h) + 40) 50% 86%));aspect-ratio:16/9}
.bs-cover.empty span{font:600 15px/1.25 var(--f-display);color:hsl(var(--h) 35% 26%);letter-spacing:-.01em;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.bs-cover.empty i{font:500 11.5px var(--f-body);color:hsl(var(--h) 30% 35%);margin-top:6px;font-style:normal;animation:bsPulse 1.4s ease-in-out infinite}
.bs-cover.big{border-radius:10px;border:1px solid var(--line2)}
@keyframes bsPulse{50%{opacity:.4}}
.bs-card-b{display:flex;flex-direction:column;gap:8px;padding:12px 14px 14px;flex:1}
.bs-card h3{margin:0;font:600 15px/1.3 var(--f-display);color:var(--ink);letter-spacing:-.01em;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.bs-target{margin:0;font-size:12px;color:var(--ink3);display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden}
.bs-kind{font-size:11.5px;color:var(--ink3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:200px}
.bs-stats{display:flex;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--ink2);margin-top:auto}
.bs-act{padding-top:8px;border-top:1px solid var(--line2)}.bs-act .bs-x{margin-left:auto}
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
.bs-in{font-size:11.5px;font-weight:600;color:var(--ok);white-space:nowrap}
@media(max-width:1100px){.bs-edb{grid-template-columns:1fr}.bs-edb aside{border-left:0;border-top:1px solid var(--line2);position:static}.bs-cols{grid-template-columns:1fr}.bs-cols>.bs-sec+.bs-sec{border-left:0;border-top:1px solid var(--line2)}}
@media(max-width:720px){.bs-rail{grid-template-columns:repeat(3,1fr)}.bs-2,.bs-3,.bs-faq{grid-template-columns:1fr}.bs-edh{grid-template-columns:1fr}.bs-pub{justify-content:flex-start}.bs-sp{display:none}}
@media(prefers-reduced-motion:reduce){.bs-card,.bs-card:hover{transition:none;transform:none}.bs-cover.empty i,.bs-pill.run:before{animation:none}}`;
  document.getElementById('bs-css')?.remove(); document.head.append(css);
})();
