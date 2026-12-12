"""Headless check for the Semrush keyword gap: Missing / Untapped / Weak from synced positions + an uploaded gap export.
Run: .venv/Scripts/python check_kwgap.py index.html   (uses installed Edge, throwaway profile)"""
import sys, pathlib, json
from playwright.sync_api import sync_playwright
url = pathlib.Path(sys.argv[1]).resolve().as_uri()
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(channel='msedge', headless=True); pg = b.new_page()
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url); pg.wait_for_timeout(2500)
    r = pg.evaluate("""()=>{
      ACT.loadDemo(); const me=ourHost(); S.competitors=[{domain:'https://www.rivala.com',dr:50},{domain:'rivalb.com',dr:40}];
      const D=tlS().data; D.pos={}; D.kwGap=[];
      const empty=kwGap().length;
      ingest('positions',[{Keyword:'dental implants cost',Position:30,Volume:900,URL:'https://'+me+'/implants/'},{Keyword:'teeth whitening',Position:3,Volume:500}],me);
      ingest('positions',[{Keyword:'dental implants cost',Position:4,Volume:900},{Keyword:'how long do veneers last',Position:6,Volume:300},{Keyword:'rivala reviews',Position:1,Volume:200},{Keyword:'teeth whitening',Position:9}],'rivala.com');
      ingest('positions',[{Keyword:'dental implants cost',Position:8},{Keyword:'how long do veneers last',Position:2},{Keyword:'teeth whitening',Position:1}],'rivalb.com');
      ingest('kwgap',[{Keyword:'invisalign vs braces',Volume:700,[me]:0,'rivala.com':5,'rivalb.com':0}]);
      const g=Object.fromEntries(kwGap().map(x=>[x.kw,x]));
      const cr=compReport(0);
      S.view='kwi'; S.ui.kwiTab='gap'; render();
      return {empty, g, crGap:cr.kwGap.map(x=>[x.k.kw,x.ours,x.theirs]), tabText:document.getElementById('view').innerHTML.includes('<th>Best competitor</th>')};
    }""")
    b.close()
g = r['g']; print(json.dumps(r, indent=1))
assert r['empty'] == 0
assert g['how long do veneers last']['group'] == 'Missing' and g['how long do veneers last']['compPos'] == 2 and g['how long do veneers last']['opp'] == 'FAQ / blog answer'
assert g['dental implants cost']['group'] == 'Weak' and g['dental implants cost']['ours'] == 30 and g['dental implants cost']['opp'] == 'Cost section or article'
assert g['rivala reviews']['group'] == 'Untapped' and g['rivala reviews']['relevance'] == 'Low'
assert g['invisalign vs braces']['group'] == 'Untapped' and g['invisalign vs braces']['opp'] == 'Comparison page'
assert 'teeth whitening' not in g  # we beat rivala, so not Weak
assert ['dental implants cost', 30, 4] in r['crGap'] and r['tabText']
assert not errs, errs
print('OK')
