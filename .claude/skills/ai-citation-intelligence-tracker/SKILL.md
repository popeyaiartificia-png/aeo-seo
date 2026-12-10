---
name: "ai-citation-intelligence-tracker"
description: "Enterprise GEO research: word/phrase → exact question → AI platform → answer → brand mention → cited page/blog → competitor across ChatGPT, Perplexity, Gemini, Claude, Copilot and AI Overviews, with a 1,000+ question bank, 11-sheet Excel workbook and Source Finder. Use for question-to-page citation mapping, the GEO MASTER PROMPT tracker, or \"run the next batch\"; prefer over ai-citation-strategist for the full workbook."
---

# AI Citation Intelligence Tracker

The research chain this skill produces is:

**WORD / PHRASE → EXACT QUESTION → AI PLATFORM → EXACT AI ANSWER → COMPANY MENTION → RECOMMENDATION → EXACT CITED PAGE → BLOG ARTICLE → COMPETITOR → CITATION FREQUENCY → SOURCE FINDER → GEO OPPORTUNITY**

This is not keyword research. The unit of research is an exact customer question
asked on a specific platform at a specific time, and every number in the final
report has to trace back to a recorded observation. A client will act on this
workbook, so one invented citation undermines the whole thing. That is why the
evidence rules below matter more than hitting the 1,000-question target.

This file has four appendices: A, question design; B, the `research_data.json`
schema; C, the workbook sheets and the report questions; D, the `build_workbook.py`
script. **Before Phase 2, save Appendix D's code exactly as written to
`build_workbook.py` in the working directory** (with the Write tool). Every command
below runs it.

## Inputs

Required: company name and official website. Optional: country, city, industry,
products, services, competitor URLs, language, research period. Don't ask for the
optional ones up front: pull them from the website and list your assumptions at the
top of the work. Ask only if the company or website is missing, or the site is so thin
you can't work out what the company sells.

If the user uploads a `research_data.json` from an earlier batch, load it and carry
on from there instead of starting over (see "Batches and continuity").

## Be honest about what can be tested here

Read this before you promise anything. 1,000 questions × 6 platforms = 6,000 platform
tests, and every one needs the real answer text and real cited URLs captured.

- **Live testing needs a browser** (Claude in Chrome or the built-in browser) to open
  each platform, ask the question, and copy the answer and source links. Load the
  matching browser skill first. Pages may need the user's own sign-in. Test with
  history or memory off, or in a fresh chat, and record whether you were signed in.
- **Your own answers are not a Claude platform test.** Answering a question yourself
  in this session does not show what claude.ai tells a customer. Test Claude through
  claude.ai in the browser, or mark it NOT TESTED.
- **WebSearch results are not AI citations.** A page ranking in search is a different
  fact from a page cited in an AI answer. Use WebSearch/WebFetch only for website
  inventory, competitor discovery and third-party mentions.
- **User-supplied exports count as evidence** (screenshots, copied answers, CSVs from
  tools such as Profound, Peec, Otterly or Semrush AI toolkit). Mark them as
  `source: external` with the file name as the evidence reference, kept separate from
  your live tests.
- A platform you can't reach is **NOT TESTED**. It never counts as a success or a
  failure, and it never goes into a rate.

So tell the user plainly in your first reply: the question bank and site
intelligence can be finished now; live tests run in batches as browser access allows,
and the workbook will always show exact completed and pending counts.

## Workflow

Set up a task list with these phases. Phases 1–3 always get done. Phase 4 is done in
batches.

### Phase 1: Company and website intelligence
- Fetch the homepage, sitemap(s) (`/sitemap.xml`, `/sitemap_index.xml`, robots.txt
  entries), the blog index, and the main service/product pages. Build a URL inventory
  where every URL has a title and one page type: Homepage, Service landing page,
  Product page, Industry landing page, Location landing page, Blog article, Case study,
  Comparison article, Resource page, FAQ page, About page, Other.
- Record alternative brand names and spellings, which matter for detecting mentions.
- Identify at least 10 genuine competitors: firms that sell the same thing to the same
  buyers. Find them with WebSearch on the company's core service phrases. Record each
  competitor's website and its main service and blog URLs.
- Note trust signals (case studies, reviews, credentials, third-party mentions).

### Phase 2: Question bank (1,000+ unique questions)
Follow Appendix A. It covers the 20 categories, the fields each question needs, how
to build controlled variation groups, and how to stop 1,000 questions from collapsing
into templated near-duplicates. Write questions in batches by category into
`research_data.json`, then run the duplicate check:

```bash
python build_workbook.py check-questions research_data.json
```

Rewrite or drop anything it flags until it passes.

### Phase 3: Test plan
The full set can't be tested in one pass, so pick a **priority batch** first, normally
50–100 questions covering every category, every variation group, and the
highest-commercial-intent questions. Tell the user which batch you chose and why.
Every remaining question stays in the bank as "Pending". It is never shown as tested.

### Phase 4: Live platform testing (batched)
For each question × platform, record a test object exactly as described in
Appendix B: the exact question as typed, platform, model/version if shown, date, time
(with time zone), country, language, signed-in state, the full answer text, and every
cited URL in the order shown. If the answer has no sources, record `citations: []`.
That is a NO CITATION result, which is a finding in its own right.

Judge mention, recommendation and citation separately, because they are different
facts:
- **Mentioned:** the company name appears in the answer text.
- **Recommended:** the answer presents it as an option to choose (listed in a
  "best/top" set, or suggested). Record its position in that list.
- **Cited:** one of its URLs appears in the answer's sources. A citation can happen
  with no mention, and a mention can happen with no citation. Track both ways.
- Record the exact cited URL. Never swap in the homepage when a deeper page was cited.

Save `research_data.json` after every few tests, so an interrupted session loses
little.

### Phase 5: Build the workbook
The workbook is an Excel file because the client report calls for Microsoft Excel.
The script computes every derived sheet (word/phrase visibility, page frequency,
domain analysis, platform comparison, Source Finder, dashboard and charts) from the raw
tests, so the counts stay consistent and reproducible:

```bash
python build_workbook.py build research_data.json "<Company> AI Citation Intelligence.xlsx"
```

Appendix C says what each of the 11 sheets contains. Before writing the GEO action
plan, have the script list gap candidates (questions where competitors appear and the
company doesn't):

```bash
python build_workbook.py gaps research_data.json
```

Then write `actions` entries in the data file, each backed by test IDs, and rebuild.

**Source Finder.** Sheet 11 lists, for every word, phrase and question, each source
URL the AI platforms cited: company page, company blog, competitor page or blog, or
third-party domain. It gives the platform, how many times it was cited, and the test
IDs. When the user asks "which sources get cited when people ask about X" or "what
does ChatGPT cite for question Q0042", answer from the command instead of reading
the sheet by eye:

```bash
python build_workbook.py sources research_data.json --term "enterprise"
python build_workbook.py sources research_data.json --term "ai governance consulting" --platform Perplexity
python build_workbook.py sources research_data.json --question Q0042
```

Terms match whole words and phrases inside the exact question text, and only
completed tests count. Always quote the number of matching tests with the result,
because "cited 3 times" means something different out of 4 tests than out of 400.

Open the finished workbook and spot-check it: pick five citation rows and confirm each
URL matches what was recorded in the test.

### Phase 6: Executive report
Answer the 18 questions in Appendix C using only the recorded evidence. Use sections
A–I: Verified observations, Platform-wise results, Word and phrase visibility,
Question-to-page mapping, Company blog citation analysis, Competitor intelligence,
Third-party source analysis, GEO content opportunities, Research limitations. State
sample sizes next to every rate (for example "Perplexity: 7 of 60 completed tests,
11.7%"). When a question can't be answered yet because the tests aren't done, say so
instead of estimating. Deliver the report as a document (Docs type when available)
unless the user wants it inside the workbook.

## Evidence rules (why each one exists)

- **No fabricated answers, citations, URLs, model versions or test results.** The
  workbook is evidence for a client; a made-up row becomes a false finding they act on.
- **Generated questions are not tested questions.** Keep QUESTION DISCOVERY
  (Sheet 2) and COMPLETED LIVE TESTING (Sheets 3–4) visibly separate.
- **Association, not causation.** A word showing up in questions that earn citations
  does not prove the word caused them. Platforms, personalization, time and question
  intent all vary. Make word-level claims only from controlled variation groups (same
  base question, one word changed, same platform, same session conditions), and still
  call them "observed differences".
- **Rates use completed tests only**, broken down by platform, category and phrase,
  always with n. Never combine platforms into one "AI visibility score", and never
  present results as universal AI rankings.
- **Google organic rankings, AI Overview absence, and search snippets are not
  citations.** Only sources the AI answer itself shows count.
- **No guaranteed outcomes.** GEO recommendations describe opportunities, not promised
  citations.
- Flag duplicate questions and duplicate URLs (trailing slashes, tracking parameters,
  http/https). The script normalizes URLs, so pass them in exactly as recorded.

## Batches and continuity

Files in this workspace don't survive into a future conversation. At the end of every
session, send the user:
1. the workbook (`.xlsx`), and
2. `research_data.json`, which is the raw evidence and the resume file.

Tell them to upload `research_data.json` next time and say "run the next batch". On
resume, save the script again from Appendix D, then run
`python build_workbook.py status research_data.json` and report completed and pending
counts per platform. Pick the next batch, continue testing, and rebuild. Never
re-test a question-platform pair that already has a completed test unless the user
asks for a re-test. A re-test gets a new test ID and date, and both observations are
kept, because answers change over time.

## Load the evidence into this project's app

In the artificia-sve repo, finish every batch by loading `research_data.json` into the
app's AI visibility benchmark (the site for `meta.website` must already exist in the
user's workspace; ask for their login email if you don't know it):

```powershell
.venv/Scripts/python.exe -m sve.cli import-research research_data.json --email <user email> --country US --language en
```

`--country` must be a short code (meta.country is often a full name). Record test times
with a numeric offset (`16:05 +05:30`); for abbreviations such as `IST` add
`--utc-offset +05:30`. Re-running is safe: tests already imported are skipped by test
ID, and new batches only add observations. The approved question set is fixed after the
first import, so questions added later need a new `--benchmark` name. Report the
printed counts and any skipped tests with their reasons.

## Final reply

Keep it short: completed and pending test counts per platform, the 3–5 strongest
verified findings with their n, the biggest gap, the files, and the next batch to run.

---

# Appendix A: Question design (1,000+ unique natural-language questions)

The research unit is an exact question a real buyer would type into ChatGPT, Gemini,
Perplexity and similar tools. These are conversational and often long. Avoid short
keyword fragments.

## The 20 categories (aim for about 50 each; weight toward the commercial ones)

1. Commercial recommendation: "Which firms are best for…"
2. Transactional: "Where can I hire…", "How do I get a quote for…"
3. Informational: "What is…", "How does … work"
4. Comparison: "X vs Y for…", "What's the difference between…"
5. Brand-specific: names the company ("Is <Company> good for…")
6. Product-specific
7. Service-specific
8. Industry-specific: "…for hospitals", "…for fintech startups"
9. Local recommendations: city/country qualifiers
10. Conversational AI: long, situational ("We're a 300-person insurer and…")
11. Problem-solving: "Our … keeps failing, who can help"
12. Pricing and cost
13. Trust and reputation: "Is … reliable", "reviews of…"
14. Competitor comparisons: names a competitor ("Alternatives to <Competitor>")
15. Educational / blog-type: the questions the company's blog articles answer
16. Expert recommendations: "Which experts/consultants…"
17. Enterprise-level
18. Implementation: "How long does it take to implement…"
19. Alternatives and replacement
20. Industry challenges and solutions

Brand-specific questions (5, and the brand half of 13) measure what AI says *about*
the company. They aren't a visibility test, because naming the brand forces a
mention. Keep them, but the script reports them separately (category name contains
"Brand"), so they don't inflate the unbranded mention rate.

## Fields per question

| Field | Notes |
|---|---|
| question_id | `Q0001`… stable forever; never renumber |
| question | exact wording, as it will be typed |
| category | one of the 20 above |
| primary_phrase | the core service phrase, e.g. "enterprise AI adoption consulting" |
| supporting_words | the modifiers, e.g. "best; USA" |
| phrase_combination | the word classes combined, e.g. "commercial + service + location" |
| search_intent | informational / commercial / transactional / navigational |
| customer_intent | plain words: "shortlist vendors", "understand cost" |
| industry, country, audience | |
| relevant_service | the company service this maps to |
| relevant_landing_page | the company URL that *should* win this question, or "NONE – gap" |
| related_blog_topic | |
| variation_group | an ID if this question belongs to a controlled set, else blank |
| variation_word | the one word/phrase that differs from the group's base question |

## Word classes for phrase combinations
commercial (best, top, leading), service (consulting, implementation, agency),
industry, location, trust (reliable, certified, trusted), pricing (cost, affordable,
pricing), comparison (vs, alternative, compare), problem (fix, struggling, failing).

## Controlled variation groups

These are how word-level claims get tested. Build at least 15–20 groups of 4–6
questions each. One question is the base, and each variant changes **exactly one**
word or phrase:

- VG01 base: "Which companies provide AI adoption consulting?"
- VG01 variants: leading / reliable / enterprise / affordable / "in the USA"

Run every question in a group on the same platform, in the same session, close
together in time, signed in the same way. Otherwise time or account differences can
be mistaken for word effects.

## Avoiding near-duplicates

1,000 questions made by swapping one adjective across a template add no information.
Outside variation groups:
- vary the situation (company size, industry, urgency, prior failed vendor)
- vary the form (who / which / how / should I / is it worth / what should I look for)
- mix short and long conversational questions
- base the educational questions on real topics from the company's blog and its
  competitors' blogs

Write the bank in batches of about 100, run `check-questions` after each batch, and
fix flags before moving on. Questions inside the same variation group are expected to
be similar, and the checker ignores those pairs.

---

# Appendix B: research_data.json schema

One JSON file holds all raw evidence. The workbook is always rebuilt from it, so
never hand-edit the workbook's computed sheets.

```json
{
  "meta": {
    "company": "Acme AI",
    "website": "https://www.acme.ai",
    "brand_aliases": ["Acme", "Acme AI Labs"],
    "country": "United States",
    "language": "English",
    "research_period": "2026-11-20 to 2026-11-30",
    "research_date": "2026-11-25",
    "assumptions": ["Industry inferred from homepage"],
    "limitations": ["Copilot not reachable: NOT TESTED"],
    "opportunities": ["Short headline strings for the dashboard"]
  },
  "company_urls": [
    {"url": "https://www.acme.ai/services/ai-governance", "title": "AI Governance Consulting", "page_type": "Service landing page"}
  ],
  "competitors": [
    {"name": "Contoso Consulting", "website": "https://contoso.com", "aliases": ["Contoso"]}
  ],
  "domain_types": {"g2.com": "Review platform", "forbes.com": "News website"},
  "questions": [
    {"question_id": "Q0001", "question": "…", "category": "Commercial recommendation",
     "primary_phrase": "…", "supporting_words": "…", "phrase_combination": "…",
     "search_intent": "commercial", "customer_intent": "…", "industry": "…",
     "country": "…", "audience": "…", "relevant_service": "…",
     "relevant_landing_page": "…", "related_blog_topic": "…",
     "variation_group": "VG01", "variation_word": "leading"}
  ],
  "tests": [
    {"test_id": "T00001", "question_id": "Q0001",
     "question_as_typed": "exact text typed (if different from bank)",
     "platform": "Perplexity", "model": "Sonar (default)",
     "date": "2026-11-25", "time": "16:05 IST",
     "country": "United States", "language": "English",
     "signed_in": false, "source": "live",
     "status": "COMPLETED",
     "answer": "full answer text",
     "brand_mentioned": true, "company_recommended": true,
     "recommendation_position": 2,
     "company_mention_context": "sentence where the brand appears",
     "competitors_mentioned": ["Contoso Consulting"],
     "competitors_recommended": [{"name": "Contoso Consulting", "position": 1, "context": "…"}],
     "citations": [
       {"url": "https://www.acme.ai/blog/ai-governance-framework", "title": "…", "position": 1, "context": "claim it supports"}
     ],
     "evidence_ref": "screenshot T00001.png / copied text / export file name",
     "verification": "Verified"}
  ],
  "actions": [
    {"missing_question": "…", "phrase": "…", "platform": "…", "competitor": "…",
     "competitor_url": "…", "gap": "…", "existing_url": "…",
     "recommended_content": "…", "suggested_title": "…", "target_page": "…",
     "improvements": "…", "internal_linking": "…", "priority": "High",
     "objective": "…", "evidence_basis": "T00012, T00048"}
  ]
}
```

## Field rules
- `platform` must be exactly one of: `ChatGPT Search`, `Perplexity`, `Google Gemini`,
  `Claude`, `Microsoft Copilot`, `Google AI Overviews`.
- `status`: `COMPLETED`, `NOT TESTED`, or `FAILED` (attempted, but no usable answer
  was captured). Only COMPLETED counts in metrics.
- For a question that was attempted but where AI Overviews didn't show, use
  `COMPLETED` with `answer: "NO AI OVERVIEW SHOWN"`, `citations: []`. That is a real
  observation. Record it once and don't re-check repeatedly.
- `source`: `live` (you tested it) or `external` (user-supplied export or screenshot).
- Competitor names in `competitors_mentioned` / `competitors_recommended` must match
  the `name` in `competitors` exactly, so the sheets can join them.
- Citation `url`: exactly as shown, including the path. The script normalizes it for
  matching (lowercase host, strips `www.`, trailing slash, `utm_*`, and `#fragments`)
  but displays the original.
- Citations are classified automatically: the company's domain gives Official
  website, or Official blog when the URL's inventory page_type is "Blog article" or
  its path contains `/blog`, `/insights`, `/articles`, `/news/`, `/post/`. A
  competitor domain gives Competitor website or Competitor blog. Anything else is
  Third-party, typed from `domain_types` or else "Third-party (unclassified)". Fill
  `domain_types` for frequently cited domains before the final build.
- Optional fields can be omitted. Missing values show as blank, never as "No".

---

# Appendix C: Workbook sheets and executive report

Every sheet has a frozen header, autofilter, wrapped text and fixed column widths.

1. **Executive Dashboard**: company, website, research date, questions generated,
   potential / completed / pending tests, platforms tested, headline counts
   (mentions, recommendations, official site citations, blog citations, competitor
   citations, third-party citations, unique company URLs and blogs cited), most
   visible platform, most cited company page and blog, most recommended competitor,
   opportunities, assumptions, limitations. Charts: brand mention rate by platform,
   top cited company pages, top cited blogs, competitor recommendations.
2. **Master Question Bank**: every question with all design fields and its status per
   platform (Completed / Pending / Not tested).
3. **AI Platform Test Tracker**: one row per test.
4. **Answer & Citation Mapping**: one row per citation. A completed test with no
   citations gets one "NO CITATION" row. Includes the full answer (truncated at
   Excel's 32,000-character cell limit, with a note).
5. **Word & Phrase Visibility**: a `Level` column separates *Word* (single
   non-stopword tokens, n ≥ 2), *Phrase* (primary_phrase), *Combination*
   (phrase_combination), and *Variation* (each question in a controlled group with its
   variation word, so differences inside the group can be read side by side). Each
   gets an "All platforms" row plus one row per platform. Brand-specific questions are
   excluded from Word/Phrase/Combination rates.
6. **Company Page & Blog Citations**: company URL × platform: frequency, unique
   questions, triggering questions and phrases, mentioned/recommended when cited, last
   date. Never-cited inventory URLs are listed with frequency 0.
7. **Competitor Intelligence**: one row per test × competitor mentioned, recommended
   or cited, with the visibility gap flagged.
8. **Citation Source Domains**: cited URL × platform, with source type, frequency,
   unique questions and mention flags.
9. **GEO Action Plan**: the analyst-written `actions`, followed by auto-detected gap
   candidates marked "Gap candidate – analyst to complete".
10. **Platform Comparison**: all six platforms, with counts and rates. A platform with
    zero completed tests shows NOT TESTED and blank rates.
11. **Source Finder**: Word / Phrase / Question → AI platform → cited source URL, with
    title, domain, classification (Official website, Official blog, Competitor
    website, Competitor blog, Third-party), owner, source type, times cited, unique
    questions citing it, completed tests containing the term, and test IDs. Filter
    column B to look up any word or question.

## Metric definitions (completed tests only)
- Brand Mention Rate = tests with brand mention / completed tests × 100
- Company Recommendation Rate = tests recommending the company / completed × 100
- Official Website Citation Rate = tests citing any official URL (site or blog) / completed × 100
- Official Blog Citation Rate = tests citing an official blog / completed × 100
- Competitor Recommendation Rate = tests recommending ≥1 competitor / completed × 100
- Page / Blog Citation Frequency = distinct question-platform observations of that URL
- Phrase Visibility Rate = completed tests containing the phrase with a brand mention / completed tests containing the phrase × 100

## Executive report: the 18 questions
1. Which exact words are present in questions that generate brand visibility?
2. Which exact phrases are associated with company citations?
3. Which exact questions generate company mentions?
4. Which exact questions generate company recommendations?
5. Which questions generate official website citations?
6. Which questions generate official blog citations?
7. Which exact company pages are cited?
8. Which exact blog articles are cited?
9. Which AI platform cites each page?
10. Which platform generates the most company mentions?
11. Which platform generates the most official citations?
12. Which competitors are recommended most frequently?
13. Which competitor pages are cited?
14. Which competitor blogs are cited?
15. Which third-party websites influence AI answers? (Use the Source Finder.)
16. Which words and phrases are associated with competitor visibility?
17. Which pages have the highest citation frequency?
18. Which content gaps should be prioritized?

---

# Appendix D: build_workbook.py

Save this exactly as `build_workbook.py`. It needs Python 3.9+ and openpyxl
(`pip install openpyxl --break-system-packages` if it's missing).

```python
#!/usr/bin/env python3
"""AI Citation Intelligence Tracker: workbook builder and analysis helpers.

Commands:
  check-questions DATA            flag duplicate / near-duplicate questions
  build DATA OUT.xlsx             build the 11-sheet workbook from raw evidence
  gaps DATA                       list gap candidates (competitor visible, company not)
  sources DATA --term TEXT        Source Finder: every source cited for questions
          [--question QID]        containing a word/phrase, or for one question
          [--platform NAME]
  status DATA                     completed / pending counts per platform

All metrics use COMPLETED tests only. Nothing here invents data: every row is
derived from tests recorded in DATA.
"""
import argparse, json, re, sys
from collections import Counter, defaultdict
from urllib.parse import urlsplit, parse_qsl, urlencode

PLATFORMS = ["ChatGPT Search", "Perplexity", "Google Gemini", "Claude",
             "Microsoft Copilot", "Google AI Overviews"]
BLOG_HINTS = ("/blog", "/insights", "/articles", "/news/", "/post/", "/resources/blog")
STOP = set("""a an the and or of for to in on at by with from is are was be been do does
did can could should would will what which who whom whose how why when where that this
these those it its i we our us you your my me they them their there than then as about
into over any some most more best top also if not no vs per get""".split())
STOP -= {"best", "top", "vs"}  # commercial/comparison words are research signals
MAX_CELL = 32000

# ---------------------------------------------------------------- helpers

def load(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    for k in ("company_urls", "competitors", "questions", "tests", "actions"):
        d.setdefault(k, [])
    d.setdefault("meta", {}); d.setdefault("domain_types", {})
    return d

def host(url):
    try:
        h = urlsplit(url.strip()).hostname or ""
    except ValueError:
        return ""
    return h.lower().removeprefix("www.")

def norm_url(url):
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_")
         and k.lower() not in ("gclid", "fbclid", "ref", "source")]
    path = p.path.rstrip("/") or "/"
    return f"{host(url)}{path}" + (f"?{urlencode(q)}" if q else "")

def domain_match(h, site_host):
    return bool(site_host) and (h == site_host or h.endswith("." + site_host))

def words(text):
    return [w for w in re.findall(r"[a-z0-9][a-z0-9\-']*", (text or "").lower())
            if w not in STOP and len(w) > 1]

def yn(v):
    return "" if v is None else ("Yes" if v else "No")

def pct(a, n):
    return round(a / n * 100, 1) if n else None

def is_branded(q):
    return "brand" in (q.get("category") or "").lower()


class Ctx:
    """Indexes the raw data once and classifies every citation."""

    def __init__(self, d):
        self.d = d
        self.meta = d["meta"]
        self.site = host(self.meta.get("website", ""))
        self.inv = {norm_url(u["url"]): u for u in d["company_urls"]}
        self.comps = [(c, host(c.get("website", ""))) for c in d["competitors"]]
        self.q = {q["question_id"]: q for q in d["questions"]}
        self.tests = d["tests"]
        self.done = [t for t in self.tests if t.get("status") == "COMPLETED"]
        for t in self.tests:
            t.setdefault("citations", [])
            for c in t["citations"]:
                c.update(self.classify(c.get("url", "")))

    def qtext(self, t):
        return t.get("question_as_typed") or self.q.get(t.get("question_id"), {}).get("question", "")

    def classify(self, url):
        h, n = host(url), norm_url(url)
        path = urlsplit(url).path.lower() if url else ""
        blogish = any(x in path for x in BLOG_HINTS)
        if domain_match(h, self.site):
            inv = self.inv.get(n, {})
            ptype = inv.get("page_type") or ("Blog article" if blogish else "Other")
            cls = "Official blog" if ptype == "Blog article" or blogish else "Official website"
            return {"_cls": cls, "_owner": self.meta.get("company", ""), "_ptype": ptype,
                    "_norm": n, "_domain": h}
        for c, ch in self.comps:
            if domain_match(h, ch):
                return {"_cls": "Competitor blog" if blogish else "Competitor website",
                        "_owner": c["name"], "_ptype": "Blog article" if blogish else "",
                        "_norm": n, "_domain": h}
        st = self.d["domain_types"].get(h) or "Third-party (unclassified)"
        return {"_cls": "Third-party", "_owner": "", "_ptype": st, "_norm": n, "_domain": h}

    def flags(self, t):
        cls = {c["_cls"] for c in t["citations"]}
        return {
            "official": bool(cls & {"Official website", "Official blog"}),
            "blog": "Official blog" in cls,
            "comp_cited": bool(cls & {"Competitor website", "Competitor blog"}),
            "comp_blog": "Competitor blog" in cls,
            "third": "Third-party" in cls,
            "comp_mentioned": bool(t.get("competitors_mentioned")),
            "comp_recommended": bool(t.get("competitors_recommended")),
        }

# ---------------------------------------------------------------- commands

def check_questions(d):
    qs = d["questions"]
    issues, seen = [], {}
    ids = Counter(q.get("question_id") for q in qs)
    for i, n in ids.items():
        if n > 1:
            issues.append(f"DUPLICATE ID {i} x{n}")
    sets = []
    for q in qs:
        key = re.sub(r"\W+", " ", q.get("question", "").lower()).strip()
        if key in seen:
            issues.append(f"EXACT DUPLICATE {q['question_id']} = {seen[key]}")
        seen[key] = q["question_id"]
        sets.append((q, set(words(q.get("question", "")))))
    # near-duplicates outside variation groups (bucketed by content words for speed)
    buckets = defaultdict(list)
    for q, s in sets:
        for w in sorted(s)[:3]:
            buckets[w].append((q, s))
    reported = set()
    for items in buckets.values():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                (a, sa), (b, sb) = items[i], items[j]
                pair = tuple(sorted((a["question_id"], b["question_id"])))
                if pair in reported or not sa or not sb:
                    continue
                if a.get("variation_group") and a.get("variation_group") == b.get("variation_group"):
                    continue
                if len(sa & sb) / len(sa | sb) >= 0.85:
                    reported.add(pair)
                    issues.append(f"NEAR DUPLICATE {pair[0]} ~ {pair[1]}: {a['question']!r} / {b['question']!r}")
    missing = [q.get("question_id") for q in qs if not q.get("category") or not q.get("primary_phrase")]
    if missing:
        issues.append(f"MISSING category/primary_phrase: {', '.join(map(str, missing[:30]))}")
    print(f"{len(qs)} questions, {len(set(q.get('category') for q in qs))} categories, "
          f"{len({q.get('variation_group') for q in qs if q.get('variation_group')})} variation groups")
    print("\n".join(issues) if issues else "OK: no duplicates found")
    return 1 if issues else 0


def status(d):
    c = Ctx(d)
    nq = len(d["questions"])
    print(f"Questions: {nq}  (potential tests: {nq * len(PLATFORMS)})")
    for p in PLATFORMS:
        ts = [t for t in c.tests if t["platform"] == p]
        done = {t["question_id"] for t in ts if t.get("status") == "COMPLETED"}
        nt = sum(1 for t in ts if t.get("status") == "NOT TESTED")
        print(f"  {p:22} completed {len(done):5}  pending {nq - len(done):5}  not-tested records {nt}")


def gap_rows(c):
    rows = []
    for t in c.done:
        f = c.flags(t)
        if (f["comp_mentioned"] or f["comp_recommended"] or f["comp_cited"]) and not t.get("brand_mentioned") \
                and not f["official"] and not is_branded(c.q.get(t["question_id"], {})):
            comps = sorted(set(t.get("competitors_mentioned") or []) |
                           {x["name"] for x in t.get("competitors_recommended") or []} |
                           {x["_owner"] for x in t["citations"] if x["_cls"].startswith("Competitor")})
            curls = [x["url"] for x in t["citations"] if x["_cls"].startswith("Competitor")]
            q = c.q.get(t["question_id"], {})
            rows.append({"test_id": t["test_id"], "question": c.qtext(t), "phrase": q.get("primary_phrase", ""),
                         "platform": t["platform"], "competitors": "; ".join(comps),
                         "competitor_urls": "\n".join(curls),
                         "existing_url": q.get("relevant_landing_page", "")})
    return rows


def gaps(d):
    rows = gap_rows(Ctx(d))
    print(f"{len(rows)} gap candidates")
    for r in rows:
        print(f"{r['test_id']} | {r['platform']} | {r['question']} | competitors: {r['competitors']}")


def term_pattern(term):
    tl = (term or "").lower().strip()
    return re.compile(r"(?<![a-z0-9])" + re.escape(tl) + r"(?![a-z0-9])") if tl else None


def source_rows(c, term=None, qid=None, platform=None):
    """Source Finder core: aggregate cited sources for matching completed tests."""
    pat = term_pattern(term)
    scope, agg = [], {}
    for t in c.done:
        if platform and t["platform"] != platform:
            continue
        if qid and t["question_id"] != qid:
            continue
        if pat and not pat.search(c.qtext(t).lower()):
            continue
        scope.append(t)
        for x in t["citations"]:
            k = (x["_norm"], t["platform"])
            a = agg.setdefault(k, {"url": x["url"], "title": x.get("title", ""), "domain": x["_domain"],
                                   "cls": x["_cls"], "owner": x["_owner"], "ptype": x["_ptype"],
                                   "platform": t["platform"], "tests": [], "qids": set()})
            a["tests"].append(t["test_id"]); a["qids"].add(t["question_id"])
    return scope, sorted(agg.values(), key=lambda a: (-len(a["tests"]), a["platform"], a["url"]))


def sources(d, term, qid, platform):
    c = Ctx(d)
    scope, rows = source_rows(c, term, qid, platform)
    print(f"Source Finder: term={term!r} question={qid} platform={platform}")
    print(f"Matching completed tests: {len(scope)} | distinct cited sources: {len(rows)}")
    for a in rows:
        print(f"[{len(a['tests'])}x] {a['platform']} | {a['cls']}{' – ' + a['owner'] if a['owner'] else ''} | "
              f"{a['ptype']} | {a['url']} | tests: {', '.join(a['tests'])}")

# ---------------------------------------------------------------- workbook

def build(d, out):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.chart import BarChart, Reference
    from openpyxl.utils import get_column_letter

    c = Ctx(d); m = c.meta
    company = m.get("company", "Company")
    wb = Workbook(); wb.remove(wb.active)
    HFILL = PatternFill("solid", fgColor="1F3864"); HFONT = Font(bold=True, color="FFFFFF")
    thin = Side(style="thin", color="D0D7E5")

    def sheet(title, headers, rows, widths=None):
        ws = wb.create_sheet(title[:31])
        ws.append(headers)
        for r in rows:
            vals = []
            for v in r:
                if isinstance(v, (list, tuple, set)):
                    v = "; ".join(map(str, v))
                if isinstance(v, str) and len(v) > MAX_CELL:
                    v = v[:MAX_CELL] + " …[TRUNCATED – full text in research_data.json]"
                vals.append(v)
            ws.append(vals)
        for cell in ws[1]:
            cell.fill, cell.font = HFILL, HFONT
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.freeze_panes = "A2"
        if ws.max_row > 1:
            ws.auto_filter.ref = ws.dimensions
        for i, h in enumerate(headers, 1):
            w = (widths or {}).get(h) or (60 if any(k in h for k in ("Answer", "Question", "Context", "URL")) else
                                          max(12, min(28, len(h) + 4)))
            ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                cell.border = Border(bottom=thin)
        return ws

    qrow = lambda t: c.q.get(t["question_id"], {})

    # ---- Sheet 2 Master Question Bank
    tested = defaultdict(dict)
    for t in c.tests:
        prev = tested[t["question_id"]].get(t["platform"])
        if t.get("status") == "COMPLETED" or prev is None:
            tested[t["question_id"]][t["platform"]] = {"COMPLETED": "Completed"}.get(t.get("status"), t.get("status", "").title())
    s2 = [[q.get(k, "") for k in ("question_id", "question", "category", "primary_phrase", "supporting_words",
                                     "phrase_combination", "search_intent", "customer_intent", "industry",
                                     "country", "relevant_service", "relevant_landing_page",
                                     "related_blog_topic", "variation_group", "variation_word")]
          + [tested[q["question_id"]].get(p, "Pending") for p in PLATFORMS] for q in d["questions"]]

    # ---- Sheet 3 tracker
    s3 = []
    for t in c.tests:
        f = c.flags(t)
        s3.append([t["test_id"], t["question_id"], c.qtext(t), t["platform"], t.get("model", ""), t.get("date", ""),
                   t.get("time", ""), t.get("country", ""), t.get("language", ""), t.get("status", ""),
                   t.get("source", "live"), yn(t.get("signed_in")),
                   yn(t.get("brand_mentioned")), yn(t.get("company_recommended")), yn(f["official"]),
                   yn(f["blog"]), yn(f["comp_mentioned"]), yn(f["comp_recommended"]), yn(f["third"]),
                   len(t["citations"]), t.get("evidence_ref", ""), t.get("verification", "")])

    # ---- Sheet 4 citation mapping
    s4 = []
    for t in c.done:
        base = [t["test_id"], c.qtext(t), t["platform"], t.get("answer", ""),
                t.get("company_mention_context", ""), t.get("recommendation_position", "")]
        if not t["citations"]:
            s4.append(base + ["NO CITATION", "", "", "", "", "", "", "", t.get("date", ""), t.get("evidence_ref", "")])
        for x in t["citations"]:
            comp = x["_owner"] if x["_cls"].startswith("Competitor") else ""
            s4.append(base + [x["url"], x.get("title", ""), x["_ptype"], x["_cls"], comp,
                              x["url"] if comp else "", x.get("context", ""), x.get("position", ""),
                              t.get("date", ""), t.get("evidence_ref", "")])

    # ---- Sheet 5 word & phrase visibility
    def agg_group(tests):
        n = len(tests); fl = [c.flags(t) for t in tests]
        offc = Counter(x["url"] for t in tests for x in t["citations"] if x["_cls"] == "Official website")
        blgc = Counter(x["url"] for t in tests for x in t["citations"] if x["_cls"] == "Official blog")
        bm = sum(1 for t in tests if t.get("brand_mentioned"))
        return [len({t["question_id"] for t in tests}), n, bm,
                sum(1 for t in tests if t.get("company_recommended")),
                sum(f["official"] for f in fl), sum(f["blog"] for f in fl),
                sum(f["comp_mentioned"] or f["comp_recommended"] for f in fl), sum(f["comp_cited"] for f in fl),
                offc.most_common(1)[0][0] if offc else "", blgc.most_common(1)[0][0] if blgc else "",
                pct(bm, n)]

    def by_platform(key_fn, level, label_cols):
        rows, groups = [], defaultdict(list)
        for t in c.done:
            q = qrow(t)
            if level != "Variation" and is_branded(q):
                continue
            for k in key_fn(t, q):
                groups[k].append(t)
        for k, ts in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            if level == "Word" and len(ts) < 2:
                continue
            plats = sorted({t["platform"] for t in ts})
            for p in ["All platforms"] + plats:
                sub = ts if p == "All platforms" else [t for t in ts if t["platform"] == p]
                rows.append([level] + label_cols(k, ts) + [p] + agg_group(sub) +
                            [", ".join(sorted({t["test_id"] for t in sub})[:40])])
        return rows

    s5 = []
    s5 += by_platform(lambda t, q: set(words(c.qtext(t))), "Word",
                      lambda k, ts: [k, "", "", "", ""])
    s5 += by_platform(lambda t, q: [q["primary_phrase"]] if q.get("primary_phrase") else [], "Phrase",
                      lambda k, ts: ["", k, "", qrow(ts[0]).get("category", ""), ""])
    s5 += by_platform(lambda t, q: [q["phrase_combination"]] if q.get("phrase_combination") else [], "Combination",
                      lambda k, ts: ["", "", k, "", ""])
    s5 += by_platform(lambda t, q: [(q["variation_group"], q["question_id"])] if q.get("variation_group") else [],
                      "Variation", lambda k, ts: [qrow(ts[0]).get("variation_word", "") or "(base)",
                                                  c.qtext(ts[0]), "", qrow(ts[0]).get("category", ""), k[0]])
    s5_ids = [[f"WP{i:04d}"] + r for i, r in enumerate(s5, 1)]

    # ---- Sheet 6 company pages & blogs
    page = defaultdict(list)
    for t in c.done:
        for x in t["citations"]:
            if x["_cls"].startswith("Official"):
                page[(x["_norm"], t["platform"])].append((t, x))
    s6, pid = [], 0
    cited_norms = {k[0] for k in page}
    for (n, p), obs in sorted(page.items(), key=lambda kv: -len(kv[1])):
        pid += 1; t0, x0 = obs[0]
        inv = c.inv.get(n, {})
        s6.append([f"P{pid:04d}", inv.get("title") or x0.get("title", ""), inv.get("url") or x0["url"], x0["_ptype"],
                   "Yes", p, "\n".join(sorted({c.qtext(t) for t, _ in obs})),
                   "; ".join(sorted({qrow(t).get("primary_phrase", "") for t, _ in obs} - {""})),
                   f"{sum(1 for t, _ in obs if t.get('brand_mentioned'))}/{len(obs)}",
                   f"{sum(1 for t, _ in obs if t.get('company_recommended'))}/{len(obs)}",
                   " | ".join(x.get("context", "") for _, x in obs if x.get("context"))[:2000],
                   ", ".join(str(x.get("position")) for _, x in obs if x.get("position") is not None),
                   len(obs), len({t["question_id"] for t, _ in obs}), max(t.get("date", "") for t, _ in obs),
                   ", ".join(t["test_id"] for t, _ in obs)])
    for n, inv in c.inv.items():
        if n not in cited_norms:
            pid += 1
            s6.append([f"P{pid:04d}", inv.get("title", ""), inv["url"], inv.get("page_type", ""), "Yes",
                       "None observed", "", "", "", "", "", "", 0, 0, "", ""])

    # ---- Sheet 7 competitor intelligence
    s7 = []
    for t in c.done:
        names = set(t.get("competitors_mentioned") or [])
        rec = {x["name"]: x for x in t.get("competitors_recommended") or []}
        cits = defaultdict(list)
        for x in t["citations"]:
            if x["_cls"].startswith("Competitor"):
                cits[x["_owner"]].append(x)
        for name in sorted(names | set(rec) | set(cits)):
            site = next((cc.get("website", "") for cc, _ in c.comps if cc["name"] == name), "")
            r = rec.get(name, {})
            xs = cits.get(name, [])
            gap = "Gap: competitor present, company absent" if not t.get("brand_mentioned") and not c.flags(t)["official"] else ""
            s7.append([name, site, t["platform"], c.qtext(t), r.get("context", ""),
                       "Recommended" if name in rec else ("Cited only" if name not in names else "Mentioned"),
                       r.get("position", ""), "\n".join(x["url"] for x in xs), "\n".join(x.get("title", "") for x in xs),
                       "; ".join(sorted({x["_ptype"] for x in xs if x["_ptype"]})),
                       yn(any(x["_cls"] == "Competitor blog" for x in xs)) if xs else "", len(xs), gap,
                       t.get("date", ""), t["test_id"]])

    # ---- Sheet 8 source domains
    src = defaultdict(list)
    for t in c.done:
        for x in t["citations"]:
            src[(x["_norm"], t["platform"])].append((t, x))
    s8 = []
    for (n, p), obs in sorted(src.items(), key=lambda kv: -len(kv[1])):
        t0, x0 = obs[0]
        stype = x0["_cls"] if x0["_cls"] != "Third-party" else x0["_ptype"]
        s8.append([x0["_domain"], x0["url"], stype, x0.get("title", ""), p,
                   "\n".join(sorted({c.qtext(t) for t, _ in obs})),
                   "; ".join(sorted({qrow(t).get("primary_phrase", "") for t, _ in obs} - {""})),
                   yn(any(t.get("brand_mentioned") for t, _ in obs)),
                   yn(any(c.flags(t)["comp_mentioned"] for t, _ in obs)), len(obs),
                   len({t["question_id"] for t, _ in obs}), max(t.get("date", "") for t, _ in obs),
                   "Verified" if all(t.get("verification", "Verified") == "Verified" for t, _ in obs) else "Mixed",
                   ", ".join(t["test_id"] for t, _ in obs)])

    # ---- Sheet 9 action plan
    s9 = [[a.get(k, "") for k in ("missing_question", "phrase", "platform", "competitor", "competitor_url", "gap",
                                     "existing_url", "recommended_content", "suggested_title", "target_page",
                                     "improvements", "internal_linking", "priority", "objective", "evidence_basis")]
          for a in d["actions"]]
    for g in gap_rows(c):
        s9.append([g["question"], g["phrase"], g["platform"], g["competitors"], g["competitor_urls"],
                   "Competitor visible, company not mentioned or cited", g["existing_url"],
                   "Gap candidate – analyst to complete", "", "", "", "", "", "", g["test_id"]])

    # ---- Sheet 10 platform comparison
    s10, plat_rate = [], []
    for p in PLATFORMS:
        ts_all = [t for t in c.tests if t["platform"] == p and t.get("status") in ("COMPLETED", "FAILED")]
        ts = [t for t in c.done if t["platform"] == p]
        n = len(ts); fl = [c.flags(t) for t in ts]
        bm = sum(1 for t in ts if t.get("brand_mentioned"))
        off = sum(f["official"] for f in fl); blg = sum(f["blog"] for f in fl)
        pages = {x["_norm"] for t in ts for x in t["citations"] if x["_cls"] == "Official website"}
        blogs = {x["_norm"] for t in ts for x in t["citations"] if x["_cls"] == "Official blog"}
        models = "; ".join(sorted({t.get("model", "") for t in ts} - {""}))
        status_ = "NOT TESTED" if not n else ("Partial" if n < len(d["questions"]) else "Complete")
        s10.append([p, models, len({t["question_id"] for t in ts_all}), n, bm,
                    sum(1 for t in ts if t.get("company_recommended")), off, blg,
                    sum(f["comp_mentioned"] for f in fl), sum(f["comp_recommended"] for f in fl),
                    sum(f["third"] for f in fl), len(pages), len(blogs),
                    pct(bm, n), pct(off, n), pct(blg, n), status_])
        if n:
            plat_rate.append((p, pct(bm, n), n))

    # ---- Sheet 11 Source Finder (word / phrase / question -> cited sources)
    s11 = []
    def add_finder(level, term, tests):
        agg = {}
        for t in tests:
            for x in t["citations"]:
                k = (x["_norm"], t["platform"])
                a = agg.setdefault(k, [x, t["platform"], [], set()])
                a[2].append(t["test_id"]); a[3].add(t["question_id"])
        for (x, p, tids, qids) in sorted(agg.values(), key=lambda a: -len(a[2])):
            s11.append([level, term, p, x["url"], x.get("title", ""), x["_domain"], x["_cls"], x["_owner"],
                        x["_ptype"], len(tids), len(qids), len(tests), ", ".join(tids)])
    wordmap, phrasemap = defaultdict(list), defaultdict(list)
    for t in c.done:
        for w in set(words(c.qtext(t))):
            wordmap[w].append(t)
        ph = qrow(t).get("primary_phrase")
        if ph:
            phrasemap[ph].append(t)
    for w, ts in sorted(wordmap.items()):
        if len(ts) >= 2:
            add_finder("Word", w, ts)
    for ph, ts in sorted(phrasemap.items()):
        add_finder("Phrase", ph, ts)
    byq = defaultdict(list)
    for t in c.done:
        byq[t["question_id"]].append(t)
    for qid, ts in sorted(byq.items()):
        add_finder("Question", f"{qid}: {c.qtext(ts[0])}", ts)

    # ---- Sheet 1 dashboard
    comp_rec = Counter(x["name"] for t in c.done for x in t.get("competitors_recommended") or [])
    page_freq = Counter(); blog_freq = Counter()
    for t in c.done:
        for x in {x["_norm"]: x for x in t["citations"]}.values():
            if x["_cls"] == "Official website":
                page_freq[x["url"]] += 1
            if x["_cls"] == "Official blog":
                blog_freq[x["url"]] += 1
    allf = [c.flags(t) for t in c.done]
    n_done = len(c.done)
    best = max(plat_rate, key=lambda r: (r[1], r[2])) if plat_rate else None
    dash = [
        ("Company", company), ("Website", m.get("website", "")), ("Research period", m.get("research_period", "")),
        ("Research / build date", m.get("research_date", "")),
        ("Questions generated", len(d["questions"])),
        ("Potential platform tests", len(d["questions"]) * len(PLATFORMS)),
        ("Completed platform tests", n_done),
        ("Pending tests", len(d["questions"]) * len(PLATFORMS) - len({(t["question_id"], t["platform"]) for t in c.done})),
        ("Platforms tested", ", ".join(r[0] for r in plat_rate) or "None yet"),
        ("Brand mentions", sum(1 for t in c.done if t.get("brand_mentioned"))),
        ("Company recommendations", sum(1 for t in c.done if t.get("company_recommended"))),
        ("Tests with official website citations", sum(f["official"] for f in allf)),
        ("Tests with official blog citations", sum(f["blog"] for f in allf)),
        ("Tests with competitor citations", sum(f["comp_cited"] for f in allf)),
        ("Tests with third-party citations", sum(f["third"] for f in allf)),
        ("Unique company URLs cited", len({x["_norm"] for t in c.done for x in t["citations"] if x["_cls"].startswith("Official")})),
        ("Unique company blog articles cited", len({x["_norm"] for t in c.done for x in t["citations"] if x["_cls"] == "Official blog"})),
        ("Most visible platform (brand mention rate)", f"{best[0]}: {best[1]}% of {best[2]} completed tests" if best else "Not enough data"),
        ("Most cited company page", f"{page_freq.most_common(1)[0][0]} ({page_freq.most_common(1)[0][1]} observations)" if page_freq else "None observed"),
        ("Most cited company blog", f"{blog_freq.most_common(1)[0][0]} ({blog_freq.most_common(1)[0][1]} observations)" if blog_freq else "None observed"),
        ("Most recommended competitor", f"{comp_rec.most_common(1)[0][0]} ({comp_rec.most_common(1)[0][1]} tests)" if comp_rec else "None observed"),
        ("Major GEO opportunities", "\n".join(m.get("opportunities", [])) or f"{len(gap_rows(c))} gap candidates – see GEO Action Plan"),
        ("Assumptions", "\n".join(m.get("assumptions", []))),
        ("Research limitations", "\n".join(m.get("limitations", []) +
                                          ["Metrics use completed tests only; NOT TESTED and pending records are excluded.",
                                           "Word/phrase findings are observed associations, not proof of causation."])),
    ]
    ws = wb.create_sheet("1 Executive Dashboard", 0)
    ws["A1"] = f"{company} – AI Brand, Word, Question & Page Citation Intelligence"
    ws["A1"].font = Font(bold=True, size=14, color="1F3864")
    ws.append([])
    for k, v in dash:
        ws.append([k, v])
    for row in ws.iter_rows(min_row=3, max_col=2):
        row[0].font = Font(bold=True)
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 42; ws.column_dimensions["B"].width = 70

    def block(col, header, items, title_, anchor):
        r0 = 3
        ws.cell(r0, col, header[0]).font = Font(bold=True); ws.cell(r0, col + 1, header[1]).font = Font(bold=True)
        for i, (a, b) in enumerate(items, 1):
            ws.cell(r0 + i, col, a); ws.cell(r0 + i, col + 1, b)
        if not items:
            return
        ch = BarChart(); ch.type = "bar"; ch.title = title_; ch.legend = None
        ch.height, ch.width = 7, 14
        ch.add_data(Reference(ws, min_col=col + 1, min_row=r0, max_row=r0 + len(items)), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=col, min_row=r0 + 1, max_row=r0 + len(items)))
        ws.add_chart(ch, anchor)
    block(4, ("Platform", "Brand mention rate %"), [(p, r) for p, r, _ in plat_rate], "Brand mention rate by platform (completed tests)", "D30")
    block(7, ("Company page", "Citations"), page_freq.most_common(10), "Top cited company pages", "L30")
    block(10, ("Company blog", "Citations"), blog_freq.most_common(10), "Top cited company blogs", "D46")
    block(13, ("Competitor", "Tests recommended"), comp_rec.most_common(10), "Competitor recommendations", "L46")

    sheet("2 Master Question Bank", ["Question ID", "Exact User Question", "Question Category", "Exact Primary Phrase",
          "Supporting Words", "Phrase Combination", "Search Intent", "Customer Intent", "Industry", "Country",
          "Relevant Service", "Relevant Landing Page", "Related Blog Topic", "Variation Group", "Variation Word"]
          + [f"Status: {p}" for p in PLATFORMS], s2)
    sheet("3 AI Platform Test Tracker", ["Test ID", "Question ID", "Exact Question", "AI Platform", "Model/Version",
          "Test Date", "Test Time", "Country", "Language", "Testing Status", "Evidence Source", "Signed In",
          "Brand Mention", "Company Recommended", "Official Website Cited", "Official Blog Cited",
          "Competitor Mention", "Competitor Recommended", "Third-Party Cited", "Citation Count",
          "Evidence Reference", "Verification Status"], s3)
    sheet("4 Answer & Citation Mapping", ["Test ID", "Exact Question", "AI Platform", "Exact AI Answer",
          "Company Mention Context", "Company Recommendation Position", "Exact Cited URL", "Cited Page Title",
          "Page Category", "Citation Classification", "Competitor Name", "Competitor Citation URL",
          "Citation Context", "Citation Position", "Test Date", "Evidence Reference"], s4,
          {"Exact AI Answer": 80})
    sheet("5 Word & Phrase Visibility", ["Word/Phrase ID", "Level", "Exact Word", "Exact Phrase",
          "Phrase Combination", "Question Category", "Controlled Variation Group", "Platform",
          "Total Questions Containing", "Completed Tests", "Brand Mentions", "Company Recommendations",
          "Official Website Citations", "Official Blog Citations", "Competitor Mentions/Recs",
          "Competitor Citations", "Most Cited Company URL", "Most Cited Blog", "Phrase Visibility Rate %",
          "Evidence Reference (Test IDs)"], s5_ids)
    sheet("6 Company Page & Blog Cites", ["Page ID", "Page Title", "Exact URL", "Page Type", "Official Company Page",
          "AI Platform", "Exact Triggering Questions", "Triggering Phrases", "Company Mentioned (cited tests)",
          "Company Recommended (cited tests)", "Citation Context", "Citation Positions", "Citation Frequency",
          "Unique Questions Generating Citation", "Last Test Date", "Evidence Reference"], s6)
    sheet("7 Competitor Intelligence", ["Competitor Name", "Official Website", "AI Platform", "Exact Question",
          "Exact Answer Context", "Mentioned or Recommended", "Recommendation Position", "Exact Cited URL",
          "Cited Page Title", "Page Type", "Blog Citation", "Citation Count (this test)",
          "Company's Visibility Gap", "Test Date", "Evidence Reference"], s7)
    sheet("8 Citation Source Domains", ["Source Domain", "Exact Source URL", "Source Type", "Page Title",
          "AI Platform", "Exact Questions", "Triggering Phrases", "Company Mention", "Competitor Mention",
          "Citation Frequency", "Unique Questions", "Last Test Date", "Verification Status",
          "Evidence Reference"], s8)
    sheet("9 GEO Action Plan", ["Missing Question", "Exact Word/Phrase", "AI Platform", "Competitor Appearing",
          "Competitor Cited URL", "Company Visibility Gap", "Existing Company URL", "Recommended Content",
          "Suggested Title", "Target Landing Page", "Content Improvements", "Internal Linking", "Priority",
          "Expected Objective", "Evidence Basis"], s9)
    sheet("10 Platform Comparison", ["Platform", "Model/Version", "Questions Tested", "Completed Tests",
          "Brand Mentions", "Company Recommendations", "Official Website Citations (tests)",
          "Official Blog Citations (tests)", "Competitor Mentions", "Competitor Recommendations",
          "Third-Party Citations (tests)", "Unique Company Pages Cited", "Unique Company Blogs Cited",
          "Brand Mention Rate %", "Official Citation Rate %", "Blog Citation Rate %", "Testing Status"], s10)
    sheet("11 Source Finder", ["Level", "Word / Phrase / Question", "AI Platform", "Cited Source URL",
          "Source Title", "Source Domain", "Source Classification", "Owner (Company/Competitor)",
          "Page / Source Type", "Times Cited", "Unique Questions Citing", "Completed Tests Containing Term",
          "Evidence (Test IDs)"], s11, {"Word / Phrase / Question": 50})
    wb.save(out)
    print(f"Saved {out}: {len(d['questions'])} questions, {len(c.tests)} test records "
          f"({n_done} completed), {sum(len(t['citations']) for t in c.done)} citations, "
          f"{len(s11)} source-finder rows")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check-questions", "gaps", "status"):
        sp.add_parser(name).add_argument("data")
    b = sp.add_parser("build"); b.add_argument("data"); b.add_argument("out")
    s = sp.add_parser("sources"); s.add_argument("data")
    s.add_argument("--term"); s.add_argument("--question"); s.add_argument("--platform", choices=PLATFORMS)
    a = ap.parse_args()
    d = load(a.data)
    if a.cmd == "check-questions":
        sys.exit(check_questions(d))
    if a.cmd == "build":
        build(d, a.out)
    elif a.cmd == "gaps":
        gaps(d)
    elif a.cmd == "status":
        status(d)
    elif a.cmd == "sources":
        if not (a.term or a.question):
            ap.error("sources needs --term or --question")
        sources(d, a.term, a.question, a.platform)


if __name__ == "__main__":
    main()
```