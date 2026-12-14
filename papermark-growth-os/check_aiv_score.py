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
      S.view='aivis'; S.ui.aivTab='prompts'; render(); const h=document.getElementById('view').innerHTML;
      A.runs.unshift({id:'RUN1',at:nowIso(),why:'test',providers:['claude','perplexity'],country:'India',results:Object.values(P).flatMap(p=>p.test.results.map(x=>({...x,pid:p.id}))),errors:[]}); A.runs[0].stats=aivStats(A.runs[0]);
      const rep=aivReportHtml(A.runs[0]);
      S.ui.aivTab='overview'; render(); const ov=document.getElementById('view').innerHTML;
      return {s1,s2,plays,
        ui:{rail:h.includes('aq-rail'),dial:h.includes('aq-dial'),cap:h.includes('How many · max 20'),budget:h.includes('AI calls per run'),spine:h.includes('aq-flow')&&h.includes('data-n="4"'),rescue:h.includes('Join the conversation')&&h.includes('Claim the credit'),how:h.includes('How the score is calculated'),pick:h.includes('data-k="aivN" data-x="20"')},
        rep:{score:/AI visibility score: \\d+\\/100/.test(rep),plan:rep.includes('Get on the lists AI reads')},
        ov:ov.includes('aq-hero-score')&&ov.includes('AI visibility score')};
    }""")
    pg.screenshot(path=str(pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else 'aiv_overview.png')), full_page=True)
    b.close()
print(json.dumps(r, indent=1))
assert r['s1'] == {'score': 80, 'named': 40, 'pos': 25, 'cited': 15, 'n': 2}, r['s1']  # (100 + 60) / 2
assert r['s2']['score'] == 15 and r['s2']['cited'] == 15 and r['s2']['named'] == 0  # cited but never named: (30 + 0) / 2
assert r['plays'] == {'claim': 'claim', 'community': 'community', 'compare': 'compare', 'listed': 'listed', 'sharpen': 'sharpen', 'publish': 'publish', 'named': None}, r['plays']
assert all(r['ui'].values()), r['ui']
assert all(r['rep'].values()) and r['ov'], (r['rep'], r['ov'])
assert not errs, errs
print('OK')
