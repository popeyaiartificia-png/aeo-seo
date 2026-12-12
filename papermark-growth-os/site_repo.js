// ===================== Papermark · Website code & deploys (backend: site_repo.py) =====================
// Connect the client's site repo (GitHub / GitLab) and host (Vercel, Netlify, Cloudflare Pages, Render, other).
// Every change — a code edit from here, or a post from Blog studio ("Website repo") — opens a pull request, merges only
// after the repo's own checks pass, then the live site is checked and a bad deploy is rolled back automatically.
// Mounted as a tab of Setup & connections by merge.js.
(function(){
  if(typeof VIEWS !== 'object' || typeof blogApi !== 'function') return;
  const R = {data: null, busy: false, err: '', edit: false, open: {}};
  const STATE = {
    queued: ['Preparing', 'info'], checks: ['Waiting for checks', 'info'], awaiting_approval: ['Needs approval', 'warn'],
    merging: ['Merging', 'info'], deploying: ['Deploying', 'info'], verifying: ['Checking live site', 'info'],
    rolling_back: ['Rolling back', 'bad'], done: ['Live ✓', 'ok'], checks_failed: ['Checks failed', 'bad'],
    unverified: ['Live, not verified', 'warn'], rolled_back: ['Rolled back', 'bad'], rollback_failed: ['Rollback needs you', 'bad'],
    failed: ['Failed', 'bad'], cancelled: ['Cancelled', '']};
  const ACTIVE = ['queued', 'checks', 'awaiting_approval', 'merging', 'deploying', 'verifying', 'rolling_back'];
  const HOSTS = [['vercel', 'Vercel'], ['netlify', 'Netlify'], ['cloudflare', 'Cloudflare Pages'], ['render', 'Render'], ['other', 'Other / own server']];
  const HOST_ID = {vercel: 'Project ID (prj_…)', netlify: 'Site ID', cloudflare: 'ACCOUNT_ID/PROJECT_NAME', render: 'Service ID (srv-…)'};
  const redraw = () => (typeof bgRender === 'function' ? bgRender() : render());
  const val = id => (document.getElementById(id)?.value || '').trim();

  async function load(){
    R.busy = true;
    try{ R.data = await blogApi('/api/site-repo'); R.err = ''; }catch(e){ R.err = e.message; }
    try{ R.app = await blogApi('/api/site-repo/github'); }catch(e){ R.app = {configured: false}; }
    R.busy = false; redraw();
  }
  async function act(path, body, ok){
    try{ const j = await blogApi(path, body || {}); if(ok) toast(ok); await load(); return j; }
    catch(e){ toast(e.message); return null; }
  }
  // in-flight changes move on their own (server thread); polling also advances them when that thread is off
  setInterval(async () => {
    const live = (R.data?.changes || []).filter(c => ACTIVE.includes(c.state));
    if(!live.length || document.hidden) return;
    for(const c of live){ try{ await blogApi('/api/site-repo/changes/' + c.id); }catch(e){} }
    load();
  }, 10000);

  const field = (label, inner, hint) => `<label class="f">${label}${inner}${hint ? `<span class="faint" style="font-size:11.5px">${hint}</span>` : ''}</label>`;
  const inp = (id, v, ph, type) => `<input type="${type || 'text'}" id="${id}" value="${esc(v || '')}" placeholder="${esc(ph || '')}" autocomplete="off">`;

  function appBlock(c){
    const A = R.app, insts = A.installations || [], repos = insts.flatMap(i => (i.repos || []).map(r => [i.id + '|' + r, r + '  ·  ' + i.account]));
    const cur = c.auth === 'app' ? c.installation_id + '|' + c.repo : '';
    return `<div class="card flat col" style="gap:8px;padding:10px 12px"><div class="row" style="gap:8px;align-items:center;flex-wrap:wrap">
        <b>GitHub</b><span class="faint" style="font-size:12.5px">Install the Papermark app on the client’s GitHub and pick the website repo: no tokens to copy, access only to the repos they choose.</span></div>
      ${repos.length ? field('Website repository', `<select id="srAppRepo">${repos.map(([v, l]) => opt(v, l, cur)).join('')}</select>`,
          `Repo missing? <a href="${esc(A.manage_url)}" target="_blank" rel="noopener">Give the app access to it on GitHub</a>, then <a href="#" data-a="srReload">refresh</a>.`)
        : `<span class="faint" style="font-size:12.5px">${insts.some(i => i.error) ? esc(insts.find(i => i.error).error) : 'Not installed for this project yet.'}</span>`}
      <div class="row" style="gap:8px"><button class="btn ${repos.length ? '' : 'pri'}" data-a="srGhInstall">${repos.length ? 'Add another GitHub account' : 'Connect with GitHub'}</button>
        <button class="btn ghost sm" data-a="srUseToken">${R.useToken ? 'Use the GitHub App instead' : 'Use an access token or GitLab instead'}</button></div></div>`;
  }

  function form(c){
    c = c || {}; const b = c.blog || {};
    const app = R.app?.configured && !R.useToken && (c.auth === 'app' || !c.repo);
    return `<div class="col" style="gap:10px">
      ${R.app?.configured && !app ? '<div><button class="btn ghost sm" data-a="srUseToken">Use the GitHub App instead</button></div>' : ''}
      ${app ? appBlock(c) : `<div class="fields">${field('Code is on', `<select id="srProv">${opt('github', 'GitHub', c.provider)}${opt('gitlab', 'GitLab', c.provider)}</select>`)}
        ${field('Repository', inp('srRepo', c.auth === 'app' ? '' : c.repo, 'owner/website'), 'GitLab: group/subgroup/project')}
        ${field('Access token', inp('srTok', '', c.git_token ? 'saved — leave empty to keep' : 'github_pat_… / glpat-…', 'password'), 'Needs write access to contents and pull requests, read access to checks. It is stored with this project’s API keys, never in the browser.')}</div>`}
      <div class="fields">${field('Live site', inp('srSite', c.site_url, 'https://www.example.com'))}
        ${field('Hosted on', `<select id="srHost">${HOSTS.map(([v, l]) => opt(v, l, c.host || 'vercel')).join('')}</select>`)}
        ${field('Host project', inp('srHp', c.host_project, 'see hint'), Object.entries(HOST_ID).map(([k, v]) => `${k}: ${v}`).join(' · '))}
        ${field('Host API token', inp('srHt', '', c.host_token ? 'saved — leave empty to keep' : 'not needed for Other', 'password'), 'Used to see production deploys and roll back instantly')}</div>
      <div class="fields">${field('Merge automatically', `<select id="srAuto">${opt('content', 'Blog posts only (code changes wait for approval)', c.auto_merge)}${opt('all', 'Everything, once checks pass', c.auto_merge)}${opt('none', 'Nothing: a person approves every merge', c.auto_merge)}</select>`)}
        ${field('Vercel team ID', inp('srTeam', c.host_team, 'team_… (only for team projects)'))}</div>
      <details><summary>Advanced</summary><div class="fields" style="margin-top:8px">
        ${field('Branch', inp('srBr', c.branch, 'default branch'))}
        ${app ? '' : field('API address', inp('srApi', c.api_base, 'GitHub Enterprise / self-hosted GitLab, https only'))}
        ${field('Posts folder', inp('srDir', b.dir, 'found automatically, e.g. src/content/blog'))}
        ${field('Post URL pattern', inp('srUrl', b.url, '/blog/{slug}'), '{slug} {yyyy} {mm} {dd}')}
        ${field('Post file type', `<select id="srExt">${opt('', 'Same as existing posts', b.ext)}${opt('md', '.md', '')}${opt('mdx', '.mdx', '')}</select>`)}
        ${field('Merge method', `<select id="srMm">${['squash', 'merge', 'rebase'].map(m => opt(m, m, c.merge_method || 'squash')).join('')}</select>`)}</div>
        <label class="row" style="gap:6px;font-size:12.5px;margin-top:6px"><input type="checkbox" id="srNoChk" ${c.allow_no_checks ? 'checked' : ''}> Allow merging when the repo has no CI or preview checks (not recommended)</label></details>
      <div class="row" style="gap:8px"><button class="btn pri" data-a="srConnect">${c.repo ? 'Save & re-test' : 'Connect & test'}</button>${c.repo ? '<button class="btn ghost" data-a="srEdit">Cancel</button>' : ''}</div></div>`;
  }

  function changeCard(c){
    const [label, cls] = STATE[c.state] || [c.state, ''], open = R.open[c.id], last = (c.log || []).slice(-1)[0];
    const btn = (a, t, k) => `<button class="btn ${k || ''} sm" data-a="${a}" data-x="${c.id}">${t}</button>`;
    const acts = [c.state === 'awaiting_approval' && btn('srApprove', '✓ Approve & merge', 'ok'),
      ['checks_failed', 'failed'].includes(c.state) && btn('srRetry', '↻ Re-check'),
      ['queued', 'checks', 'awaiting_approval', 'checks_failed', 'failed'].includes(c.state) && btn('srCancel', 'Cancel', 'ghost'),
      ['done', 'unverified', 'rollback_failed'].includes(c.state) && btn('srRollback', '↶ Roll back', 'ghost')].filter(Boolean).join('');
    return `<div class="card flat col" style="gap:6px;padding:10px 12px">
      <div class="row" style="gap:8px;align-items:center;flex-wrap:wrap"><span class="aiv-pill ${cls}">${label}</span><b>${esc(c.title)}</b>
        <span class="faint" style="font-size:12px">${c.kind === 'blog' ? 'Blog post' : 'Code change'} · ${fmtT(c.created_at)}${c.pr_url ? ` · <a href="${esc(c.pr_url)}" target="_blank" rel="noopener">PR #${esc(c.pr)}</a>` : ''}${c.revert_url ? ` · <a href="${esc(c.revert_url)}" target="_blank" rel="noopener">revert</a>` : ''}</span>
        <span style="flex:1"></span>${acts}</div>
      ${last ? `<div style="font-size:12.5px">${esc(last.msg)}</div>` : ''}
      <div class="faint" style="font-size:12px">${(c.files || []).map(f => `${f.action} <code>${esc(f.path)}</code>`).join(' · ')}</div>
      <button class="btn ghost sm" style="align-self:flex-start" data-a="srLog" data-x="${c.id}">${open ? 'Hide' : 'Show'} timeline (${(c.log || []).length})</button>
      ${open ? `<ol style="margin:0;padding-left:18px;font-size:12px">${(c.log || []).map(l => `<li><span class="faint">${fmtT(l.at)} · ${esc((STATE[l.state] || [l.state])[0])}</span> — ${esc(l.msg)}</li>`).join('')}</ol>` : ''}</div>`;
  }

  function codeForm(){
    const m = S.ui.srMode || 'find';
    return `<details class="card flat" style="padding:10px 12px" ${S.ui.srCodeOpen ? 'open' : ''}><summary><b>Propose a code change</b> <span class="faint" style="font-size:12px">opens a pull request; nothing changes on the site until checks pass${R.data?.connection?.auto_merge === 'all' ? '' : ' and you approve'}</span></summary>
      <div class="col" style="gap:8px;margin-top:8px">
        <div class="fields">${field('What and why', inp('srCTitle', '', 'Add FAQ schema to the pricing page'))}${field('File in the repo', inp('srCPath', '', 'src/pages/pricing.astro'))}
          ${field('Edit', `<select id="srCMode" data-ch="srMode">${opt('find', 'Replace a piece of text', m)}${opt('content', 'Write the whole file', m)}${opt('delete', 'Delete the file', m)}</select>`)}</div>
        ${m === 'find' ? `<div class="fields">${field('Exact text to replace (must appear once)', '<textarea id="srCFind" rows="5" class="bs-mono"></textarea>')}${field('Replace with', '<textarea id="srCRep" rows="5" class="bs-mono"></textarea>')}</div>` : ''}
        ${m === 'content' ? field('New file content', '<textarea id="srCBody" rows="10" class="bs-mono"></textarea>') : ''}
        <div class="fields">${field('After deploy, check this page', inp('srVPath', '', '/pricing'), 'optional')}${field('…shows this text', inp('srVText', '', 'optional'))}</div>
        <div><button class="btn pri" data-a="srCode">Open pull request</button></div></div></details>`;
  }

  function view(){
    if(!R.data && !R.busy && !R.err) setTimeout(load, 0);
    const D = R.data, c = D?.connection;
    const head = `<header class="insight-heading"><h2>Website code & deploys</h2><span>Changes ship through the site’s own CI/CD: pull request → checks → merge → deploy → live check → automatic rollback</span></header>`;
    if(R.err) return `<section class="card col" style="gap:10px">${head}<p style="color:#a01f1f">${esc(R.err)}</p><button class="btn" data-a="srReload">Try again</button></section>`;
    if(!D) return `<section class="card col">${head}<p class="faint">Loading…</p></section>`;
    if(!c || R.edit) return `<section class="card col" style="gap:12px">${head}
      <p class="faint" style="font-size:12.5px;margin:0">Papermark never pushes to your live branch. Each change is a pull request that merges only when your CI and your host’s preview build pass; after the production deploy the home page, robots.txt, sitemap and key pages are re-checked, and anything that broke is rolled back on the host and reverted in the repo. CI config and secret files can never be edited.</p>${form(c)}</section>`;
    const b = c.blog, changes = D.changes || [];
    return `<section class="card col" style="gap:12px">${head}
      <div class="row" style="gap:10px;flex-wrap:wrap;align-items:center"><span class="aiv-pill ok">Connected</span>
        <a href="${esc(c.repo_url || '#')}" target="_blank" rel="noopener"><b>${esc(c.repo)}</b></a><span class="faint">branch ${esc(c.branch)} · ${esc((HOSTS.find(h => h[0] === c.host) || [, c.host])[1])} · <a href="${esc(c.site_url)}" target="_blank" rel="noopener">${esc(c.site_url.replace(/^https?:\/\//, ''))}</a></span>
        <span class="faint">· merges: ${c.auto_merge === 'all' ? 'automatic' : c.auto_merge === 'none' ? 'always approved by a person' : 'blog posts automatic, code approved'}</span>
        <span style="flex:1"></span><button class="btn sm" data-a="srEdit">Settings</button><button class="btn ghost sm" data-a="srDisconnect">Disconnect</button></div>
      <div style="font-size:12.5px">${b ? `Blog posts are written to <code>${esc(b.dir)}</code> as .${esc(b.ext)}${b.sample ? `, shaped like <code>${esc(b.sample)}</code>` : ''}, live at <code>${esc(b.url)}</code>. Pick “Website repo” in Blog studio → Settings → Publish to.` : '<span style="color:#a01f1f">No posts folder found in the repo: set it in Settings → Advanced to publish blog posts here.</span>'}</div>
      ${(R.warn || []).map(w => `<div style="font-size:12.5px;color:#8a5a00">⚠ ${esc(w)}</div>`).join('')}
      ${codeForm()}
      <div class="col" style="gap:8px"><b style="font-size:13px">Changes (${changes.length})</b>${changes.length ? changes.map(changeCard).join('') : '<p class="faint">No changes yet.</p>'}</div></section>`;
  }
  VIEWS.siterepo = view;

  Object.assign(CH, {srMode: e => { S.ui.srMode = e.target.value; S.ui.srCodeOpen = true; render(); }});
  Object.assign(ACT, {
    srReload: () => { R.err = ''; load(); },
    srUseToken: () => { R.useToken = !R.useToken; redraw(); },
    srGhInstall: () => { const be = (typeof gqBackend === 'function' ? gqBackend() : S.setup.backend).replace(/\/+$/, '');
      location.href = be + '/api/site-repo/github/install?' + new URLSearchParams({company: ROOT.cur.a || '', project: ROOT.cur.p || '', back: location.origin + location.pathname}); return 'norender'; },
    srEdit: () => { R.edit = !R.edit; redraw(); },
    srLog: ds => { R.open[ds.x] = !R.open[ds.x]; redraw(); },
    srConnect: async () => {
      const pick = val('srAppRepo'), [inst, appRepo] = pick ? pick.split('|') : [];
      if(R.app?.configured && !R.useToken && !pick && !val('srRepo')){ toast('Connect with GitHub first, then pick the repo'); return; }
      const body = {provider: pick ? 'github' : val('srProv'), repo: pick ? appRepo : val('srRepo'), token: val('srTok'), site_url: val('srSite'), host: val('srHost'),
        ...(pick ? {auth: 'app', installation_id: +inst} : {}),
        host_project: val('srHp'), host_token: val('srHt'), host_team: val('srTeam'), auto_merge: val('srAuto'), branch: val('srBr'),
        api_base: val('srApi'), blog_dir: val('srDir'), blog_url: val('srUrl'), blog_ext: val('srExt'), merge_method: val('srMm'),
        allow_no_checks: !!document.getElementById('srNoChk')?.checked};
      toast('Testing the repo and host…');
      const j = await act('/api/site-repo/connect', body);
      if(j){ R.edit = false; R.warn = j.warnings; toast('Connected: ' + j.connection.repo); redraw(); }
    },
    srDisconnect: () => { if(confirm('Disconnect the repo? Its tokens are deleted; open pull requests stay on the repo.')) act('/api/site-repo/disconnect', {}, 'Disconnected'); },
    srCode: async () => {
      const m = val('srCMode') || 'find', path = val('srCPath'), edit = {path};
      if(!path){ toast('Give the file path'); return; }
      if(m === 'find'){ edit.find = document.getElementById('srCFind').value; edit.replace = document.getElementById('srCRep').value; if(!edit.find){ toast('Paste the exact text to replace'); return; } }
      else if(m === 'content') edit.content = document.getElementById('srCBody').value;
      else edit.delete = true;
      const v = val('srVPath'), verify = v ? [{path: v.startsWith('/') ? v : '/' + v, contains: val('srVText')}] : [];
      const j = await act('/api/site-repo/changes', {title: val('srCTitle'), edits: [edit], verify}, 'Pull request opened');
      if(j){ S.ui.srCodeOpen = false; R.open[j.id] = true; }
    },
    srApprove: ds => act(`/api/site-repo/changes/${ds.x}/approve`, {}, 'Approved: merging'),
    srRetry: ds => act(`/api/site-repo/changes/${ds.x}/retry`, {}, 'Re-checking'),
    srCancel: ds => act(`/api/site-repo/changes/${ds.x}/cancel`, {}, 'Cancelled'),
    srRollback: ds => { if(confirm('Roll this change back? A revert pull request is opened and merged.')) act(`/api/site-repo/changes/${ds.x}/rollback`, {}, 'Rolling back'); },
  });

  // back from GitHub: open this tab and say what happened
  const q = new URLSearchParams(location.search), gh = q.get('github');
  if(gh){
    history.replaceState(null, '', location.pathname + location.hash);
    const msg = {ok: 'GitHub connected: pick the website repo and press Connect & test.', cancelled: 'GitHub sign-in was cancelled.',
      expired: 'That took too long. Press Connect with GitHub again.', error: 'GitHub sign-in failed. Press Connect with GitHub again.',
      noinstall: 'The Papermark app is not installed on any account you can access.', notsetup: 'The GitHub App is not set up on this server yet (GITHUB_APP_* in .env).'}[gh];
    setTimeout(() => { try{ S.view = 'siterepo'; R.data = null; render(); }catch(e){} toast(msg || 'GitHub: ' + gh); }, 600);
  }
})();
