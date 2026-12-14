"""Headless check for the AI visibility score, the rescue plays and the Prompts tab / report that show them.
Run: .venv/Scripts/python check_aiv_score.py index.html   (uses installed Edge, throwaway profile)"""
import sys, pathlib, json
from playwright.sync_api import sync_playwright
url = pathlib.Path(sys.argv[1]).resolve().as_uri()
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(channel='msedge', headless=True); pg = b.new_page(viewport={'width': 1400, 'height': 1000})
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url); pg.wait_for_timeout(2500)
    r = pg.evaluate("""()=>{
      ACT.loadDemo(); const me=ourHost(); S.competitors=[{domain:'rivala.com'},{domain:'rivalb.com'}];
      const A=aiv(); A.prompts=[]; A.runs=[]; A.settings.providers=['claude','perplexity'];
      const ans=(q,prov,mentioned,citations,cited)=>({q,prov,mentioned,rank:Object.fromEntries(mentioned.map((k,i)=>[k,i+1])),citations,citedBrands:cited||[],snippet:''});
      // per-answer points: #1 + cited = 100, #2 = 60, cited only = 30, absent = 0
      const s1=aivScore([ans('q','claude',[me],['https://'+me+'/x'],[me]),ans('q','perplexity',['rivala.com',me],[])]);
      const s2=aivScore([ans('q','claude',[],['https://'+me+'/x'],[me]),ans('q','perplexity',[],[])]);
      const mk=(q,o,results)=>{ const p=aivAdd(q,o); p.test={at:nowIso(),results:results.map(x=>Object.assign({pid:p.id},x)),errors:[]}; return p; };
      const P={
        claim:mk('who installs tiles fast',{},[ans('who installs tiles fast','perplexity',['rivala.com'],['https://'+me+'/a'],[me])]),
        community:mk('best tile shop for villas',{},[ans('best tile shop for villas','perplexity',['rivala.com'],['https://www.reddit.com/r/x'])]),
        compare:mk('rivala vs local tile shops',{},[ans('rivala vs local tile shops','claude',['rivala.com'],[])]),
        listed:mk('top tile brands in pune',{},[ans('top tile brands in pune','perplexity',['rivalb.com'],['https://www.justdial.com/x'])]),
        sharpen:mk('how much do vitrified tiles cost',{page:'https://'+me+'/pricing'},[ans('how much do vitrified tiles cost','claude',[],[])]),
        publish:mk('can tiles go on a balcony wall',{},[ans('can tiles go on a balcony wall','claude',[],[])]),
        named:mk('which tile store is best',{},[ans('which tile store is best','claude',[me],[])]),
      };
      const plays=Object.fromEntries(Object.entries(P).map(([k,p])=>[k,aivRescueOf(p,aivEvidence(p))?.play||null]));
      S.view='aivis'; S.ui.aivTab='prompts'; const h=['questions','coverage','score','rescue','plan'].map(k=>{S.ui.aqSec=k; S.ui.aqGen='1'; render(); return document.getElementById('view').innerHTML;}).join('');
      A.runs.unshift({id:'RUN1',at:nowIso(),why:'test',providers:['claude','perplexity'],country:'India',results:Object.values(P).flatMap(p=>p.test.results.map(x=>({...x,pid:p.id}))),errors:[]}); A.runs[0].stats=aivStats(A.runs[0]);
      const rep=aivReportHtml(A.runs[0]);
      S.ui.aivTab='overview'; render(); const ov=document.getElementById('view').innerHTML;
      return {s1,s2,plays,
        ui:{rail:h.includes('aq-mt'),dial:h.includes('aq-dial'),cap:h.includes('How many · max 20'),budget:h.includes('AI calls per run'),spine:h.includes('aq-panel')&&h.includes('id="aq-s4"'),rescue:h.includes('Join the conversation')&&h.includes('Claim the credit'),how:h.includes('How the score is calculated'),pick:h.includes('data-k="aivN" data-x="20"')},
        rep:{score:/AI visibility score: \\d+\\/100/.test(rep),plan:rep.includes('Get on the lists AI reads')},
        ov:ov.includes('aq-hero-score')&&ov.includes('AI visibility score')};
    }""")
    # a "Claude" test with no real in-app Claude must go to the backend as provider claude, the bare question, no client facts
    leak = pg.evaluate("""async()=>{
      const sent=[], used={shim:0}, f0=window.fetch, s0=SAMPLE, b0=S.setup.backend;
      const shim=async()=>{ used.shim++; return {text:''}; }; shim.__shim=true; SAMPLE=shim; S.setup.backend='http://be.test';
      window.fetch=async(u,o)=>{ sent.push(JSON.parse(o.body)); return new Response(JSON.stringify({text:'ok'}),{status:200}); };
      try{ await aivAsk('claude','who is best?'); }finally{ window.fetch=f0; SAMPLE=s0; S.setup.backend=b0; }
      return {shim:used.shim, prov:sent[0]?.provider, task:sent[0]?.task, facts:JSON.stringify(sent).includes('FACTS ABOUT')};
    }""")
    # Generate & test: stub the generator and the engines; q0 named by all 4, q1 by ChatGPT only, q2 by none, q3 by 2 of 4
    g = pg.evaluate("""async()=>{
      const me=ourHost(), A=aiv(); A.prompts=[]; A.runs=[]; A.settings.providers=['openai','gemini','perplexity','claude']; S.ui.aivGenM='bank'; delete S.ui.aivN;
      let n=0, asked=0;
      aivPlay=async(kind,count)=>{ n=count; for(let i=0;i<4;i++) aivAdd('stub question number '+i,{src:'stub'}); };
      aivAsk=async(prov,q)=>{ asked++; const named=q.endsWith('0')||(q.endsWith('1')&&prov==='openai')||(q.endsWith('3')&&['openai','gemini'].includes(prov));
        return {text:named?'Try '+me+' first, then rivala.com.':'Try rivala.com.',citations:[]}; };
      await aivGenGo(true);
      const st=A.prompts.map(p=>aivStand(aivQScore(aivEvidence(p)))?.[0]);
      S.view='aivis'; S.ui.aivTab='prompts'; const h=['questions','coverage','score','rescue','plan'].map(k=>{S.ui.aqSec=k; S.ui.aqGen='1'; render(); return document.getElementById('view').innerHTML;}).join('');
      const kwt=[aivKwInTitle('gohighlevel setup for crm and automation','GoHighLevel Setup for CRM & Automation in Vadodara'),
        aivKwInTitle('whatsapp automation for a clinic cost','WhatsApp Automation for Clinics in India: Pricing Guide'), aivKwInTitle('crm setup','CRM Setup in Pune')];
      const word={part:aivAnalyse(me.split('.')[0]+'care is great').mentioned.includes(me), whole:aivAnalyse('Try '+me.split('.')[0]+', it is great').mentioned.includes(me)};
      return {n,asked,st,word,kwt,ui:{gt:h.includes('Generate 20 &amp; test'),eng:h.includes('aq-eng'),stand:h.includes('Where you stand')}};
    }""")
    # blog plan on those 4 questions: Not named, then Rarely, Mostly, Owned; titles map back by n; Generate blog hands the title to the writer
    plan = pg.evaluate("""async()=>{
      const f0=window.fetch, b0=S.setup.backend; S.setup.backend='http://be.test'; let sent=null;
      window.fetch=async(u,o)=>{ sent=JSON.parse(o.body); return new Response(JSON.stringify({result:{titles:sent.data.questions.map(q=>({n:q.n,title:'T'+q.question.slice(-1),primary_keyword:'Kw '+q.n,secondary_keywords:['s1','s2'],lsi_keywords:['l1'],angle:'guide',why:'w'}))}}),{status:200}); };
      try{ await aivTitles(); }finally{ window.fetch=f0; S.setup.backend=b0; }
      const L=aivPlanRows(); S.view='aivis'; S.ui.aivTab='prompts'; const h=['questions','coverage','score','rescue','plan'].map(k=>{S.ui.aqSec=k; S.ui.aqGen='1'; render(); return document.getElementById('view').innerHTML;}).join('');
      const first=L[0].p; AIV_ACT.aivBlog({x:first.id}); const it=blogS().items.find(i=>i.q===first.q); it.custom=['my kw'];
      S.ui.bpOpen=it.id; render(); const ed=document.getElementById('view').innerHTML; let draft=null;
      S.setup.backend='http://be.test'; window.fetch=async(u,o)=>{ if(String(u).includes('/blog-engine/draft')) draft=JSON.parse(o.body); return new Response('{"detail":"stop"}',{status:500}); };
      try{ await blogDraft(it.id); }catch(_){} finally{ window.fetch=f0; S.setup.backend=b0; }
      return {order:L.map(x=>x.st[0]), prio:sent.data.questions.map(q=>q.priority), titles:L.map(x=>x.p.title), card:h.includes('Blogs to write, most urgent first'),
        item:{title:it.title,kw:it.kw,sec:it.sec,lsi:it.lsi}, editor:ed.includes('Your custom keywords')&&ed.includes('LSI / related terms'),
        draft:draft&&{intent:draft.intent,title:draft.title,keyword:draft.keyword,secondary:draft.secondary,lsi:draft.lsi,custom:draft.custom}};
    }""")
    # off-page kit: a written blog shows title, image/article copy options, the sites, and tracks a posted link
    kit = pg.evaluate("""async()=>{
      const f0=window.fetch, b0=S.setup.backend; S.setup.backend='http://be.test';
      window.fetch=async()=>new Response(JSON.stringify({html:'<h2>Hi</h2><p>Body</p>'}),{status:200});
      const it=blogAdd('kit test question about tiles','test'); Object.assign(it,{url:'https://site.com/kit-title',intent:'transactional',
        draft:{title:'Kit Title',slug:'kit-title',markdown:'## Hi\\n\\nBody with **bold** and [link](https://x.com).',faq:[{q:'Q1?',a:'A1.'}],cover_alt:'alt'}});
      S.view='hblog'; (S.ui.mtab=S.ui.mtab||{}).hblog='offpage'; S.ui.kitSel=it.id; render(); await new Promise(r=>setTimeout(r,100));
      const h=document.getElementById('view').innerHTML, P=kitParts(it);
      CH.kitUrl({target:{value:'https://medium.com/@x/kit'}},{x:it.id,k:'medium'}); render(); const h2=document.getElementById('view').innerHTML;
      window.fetch=f0; S.setup.backend=b0;
      return {tab:h.includes('Off-page kit'),title:h.includes('Kit Title'),prev:h.includes('<h2>Hi</h2>'),cat:h.includes('>Transactional<'),
        sites:['Medium','Tumblr','Blogger','LinkedIn article','WordPress.com'].every(x=>h.includes(x)),dl:h.includes('Download everything'),
        md:P.md.includes('Originally published at [https://site.com/kit-title]')&&P.md.includes('### Q1?'),text:P.text.includes('Body with bold and link (https://x.com)'),
        posted:h2.includes('Posted on 1 site')&&h2.includes('✓ Posted')};
    }""")
    pg.screenshot(path=str(pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else 'aiv_overview.png')), full_page=True)
    b.close()
print(json.dumps(r, indent=1))
assert r['s1'] == {'score': 80, 'named': 40, 'pos': 25, 'cited': 15, 'n': 2}, r['s1']  # (100 + 60) / 2
assert r['s2']['score'] == 15 and r['s2']['cited'] == 15 and r['s2']['named'] == 0  # cited but never named: (30 + 0) / 2
assert r['plays'] == {'claim': 'claim', 'community': 'community', 'compare': 'compare', 'listed': 'listed', 'sharpen': 'sharpen', 'publish': 'publish', 'named': None}, r['plays']
assert all(r['ui'].values()), r['ui']
assert all(r['rep'].values()) and r['ov'], (r['rep'], r['ov'])
print(json.dumps(g, indent=1), leak)
assert leak == {'shim': 0, 'prov': 'claude', 'task': 'visibility', 'facts': False}, leak
assert g['n'] == 20 and g['asked'] == 16, g  # default 20 questions; 4 new questions × 4 engines
assert g['st'] == ['Owned', 'Rarely named', 'Not named', 'Mostly named'], g['st']
assert all(g['ui'].values()), g['ui']
assert g['kwt'] == ['gohighlevel setup for crm', 'whatsapp automation', 'crm setup'], g['kwt']  # always a phrase the locked title contains
assert g['word'] == {'part': False, 'whole': True}, g['word']  # "artificia" must not match "artificial"
print(plan)
assert plan['order'] == ['Not named', 'Rarely named', 'Mostly named', 'Owned'], plan
assert plan['prio'] == ['Priority 1', 'Priority 2', 'Priority 3', 'Hold'] and plan['titles'] == ['T2', 'T1', 'T3', 'T0'] and plan['card'], plan
assert plan['item'] == {'title': 'T2', 'kw': 'kw 1', 'sec': ['s1', 's2'], 'lsi': ['l1']} and plan['editor'], plan
assert plan['draft'] == {'intent': 'commercial', 'title': 'T2', 'keyword': 'kw 1', 'secondary': ['s1', 's2'], 'lsi': ['l1'], 'custom': ['my kw']}, plan
print(kit)
assert all(kit.values()), kit
assert not errs, errs
print('OK')
