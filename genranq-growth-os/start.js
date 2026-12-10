// ===================== FIRST RUN & START VIEW =====================
// The app always opens on Overview. With no project yet, Overview is the "Get started" screen:
// create project → website + name (modal) → AI-assisted setup wizard → launch → Overview with live data.
(function(){
  const I = n => window.gqIcon?.(n) || '';

  const STEPS = [
    ['globe', 'Add your website', 'Name the project and enter the site you want to grow.', '1 min'],
    ['wand', 'AI fills the setup', 'We read the site and your connected tools, then draft the brand profile, audience, competitors, keywords and voice.', '≈ 1 min'],
    ['check', 'Review & launch', 'Confirm what the AI drafted. Launch creates the audit, keyword plan and first tasks.', '2 min'],
  ];
  const GETS = [
    ['wrench', 'Technical site audit', 'Crawl, indexability, speed and schema, with evidence for every issue.'],
    ['bot', 'AI search visibility', 'How ChatGPT, Gemini, Perplexity and AI Overviews mention you.'],
    ['target', 'Keyword & content plan', 'Parent and child keywords mapped to pages, plus a 90-day calendar.'],
    ['clipboard', 'Tasks & approvals', 'Every finding becomes a task, worked by your team and AI agents.'],
  ];

  function vGetStarted(){
    const ag = curAgency();
    return `<div class="gs">
      <section class="gs-hero">
        <div class="gs-hero-copy">
          <span class="gs-eyebrow">${I('zap')} Get started</span>
          <h1>Set up your first project</h1>
          <p>Add a website. The AI reads it, fills the whole project setup for you, and builds the audit, keyword plan and first tasks. You review, then launch.</p>
          <div class="gs-actions">
            <button class="btn pri gs-cta" data-a="mOpen" data-x="newproj">${I('plus')} Create project</button>
            <button class="btn ghost" data-a="loadDemo">Explore a demo project</button>
          </div>
          <small class="gs-meta">${esc(ag?.name || 'Your workspace')} · about 5 minutes · you can connect Search Console, GA4 and Semrush later</small>
        </div>
        <ol class="gs-preview" aria-label="Setup preview">
          ${['Brand profile', 'Audience', 'Scope & goals', 'Competitors', 'Voice & prompts', 'Connections', 'Review & launch'].map((s, i) => `<li><span>${i + 1}</span>${s}${i < 6 ? `<i>${i === 5 ? 'Optional' : 'AI'}</i>` : ''}</li>`).join('')}
        </ol>
      </section>

      <section class="gs-section" aria-labelledby="gs-how">
        <header><h2 id="gs-how">How it works</h2></header>
        <ol class="gs-steps">${STEPS.map(([ic, t, d, time], i) => `<li class="gs-card"><div class="gs-card-top"><span class="gs-ico">${I(ic)}</span><span class="gs-step">Step ${i + 1} · ${time}</span></div><h3>${t}</h3><p>${d}</p></li>`).join('')}</ol>
      </section>

      <section class="gs-section" aria-labelledby="gs-get">
        <header><h2 id="gs-get">What you get after launch</h2></header>
        <ul class="gs-grid">${GETS.map(([ic, t, d]) => `<li class="gs-card gs-card-flat"><span class="gs-ico soft">${I(ic)}</span><div><h3>${t}</h3><p>${d}</p></div></li>`).join('')}</ul>
      </section>
    </div>`;
  }

  // Overview shows "Get started" until there is a real project
  const _home = VIEWS.home;
  VIEWS.home = () => isPlaceholder() ? vGetStarted() : _home();

  // always open on Overview (a stale #hash or last view no longer decides the first screen)
  S.view = 'home';
  try{ history.replaceState(null, '', location.pathname + location.search); }catch(_){}
  render();
})();
