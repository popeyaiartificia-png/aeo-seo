# Papermark brand bible

Papermark is a search and AI growth OS. It finds what is holding a website back on Google and in AI answers, turns each finding into a task, routes the task to a person or an AI agent, and verifies the fix on the live site.

This file is the source of truth for how Papermark looks, sounds and behaves. `brand.css` is the code version of it. When the two disagree, fix `brand.css`.

---

## 1. Brand idea: Signal

Most SEO tools shout: many colours, many badges and dashboards that compete for attention. Papermark stays quiet until something matters.

**A calm, monochrome workspace where colour is only ever a signal.**

- The canvas is grey and the cards are white. Text and primary actions are ink black.
- Colour appears only when it carries meaning: something is moving, something needs a human, or something is done.
- If a colour carries no meaning, use ink or grey.

### Personality

| We are | We are not |
|---|---|
| Calm, sure of ourselves | Loud, salesy, "🚀 10x your traffic" |
| Plain-spoken | Jargon-first ("SERP entity salience vectors") |
| Honest about uncertainty | Promising rankings or citations |
| Precise: numbers, owners, dates | Vague ("improve SEO") |
| A teammate who shows the work | A black box |

---

## 2. Voice and copy

Papermark talks like a capable colleague: short sentences, plain words and the next step.

1. **Lead with the state, then the action.** "1 item is waiting for your approval →", not "Approvals module".
2. **Name owners and numbers.** "4 open · 2 with AI agents · due 14 Dec."
3. **Say what happens next.** Button labels are verbs: *Run audit*, *Review*, *Write a post*, *Start onboarding →*.
4. **Never promise outcomes.** Rankings and AI citations are reported as evidence: "Results are evidence to review, not a promise of citations."
5. **Calm empty states.** Say why the space is empty and how to fill it: "Traffic appears here once Search Console is connected."
6. **Good news is quiet.** "Nothing needs your attention right now." No confetti.
7. **Sentence case everywhere.** Titles, buttons and tabs: "Keywords & rankings", not "Keywords & Rankings". Existing labels are migrating to sentence case.
8. **AI is a teammate, not magic.** Use "AI agent", "the AI drafts it, you approve it". Avoid "magic" and "auto-magically".

---

## 3. Colour

### Neutrals: the canvas

| Token | Hex | Use |
|---|---|---|
| `--pm-ink` | `#141414` | Text, primary buttons, active tab, active nav, "Going live" |
| `--pm-ink2` | `#5F636B` | Secondary text, notes |
| `--pm-ink3` | `#9A9FA8` | Captions, table headers, placeholders |
| `--pm-line` | `#ECEDF0` | Hairlines, input borders, outline buttons |
| `--pm-soft` | `#F3F4F6` | Soft pills, ↗ circle buttons, plot backgrounds, chart tracks |
| `--pm-canvas` | `#F2F3F5` | App background |
| `--pm-card` | `#FFFFFF` | Every card and panel |

### Signals: the only colours with meaning

| Signal | Token | Hex | Means | Examples |
|---|---|---|---|---|
| Blue | `--pm-blue` | `#1F6BFF` | Moving / in progress / people at work | Open tasks, In progress, visitor trend |
| Pink | `--pm-pink` | `#FF4FA0` | Needs a human | Awaiting approval, positions 11–20 ("almost there") |
| Green | `--pm-green` | `#0F8A3C` | Done / healthy / growing | Closed & verified, Live & verified, top 3 |
| Grey | `--pm-grey` | `#B8BEC8` | Not started / unassigned | Planned, Unassigned, positions 21–100 |
| Ink | `--pm-ink` | `#141414` | Shipping, or AI agents | Going live, AI-agent workload |

Deltas: up is `--pm-up #0F8A3C` with ↑, down is `--pm-down #E5484D` with ↓. Always pair the colour with the arrow.

**Rules**
- A colour keeps its meaning on every page. Pink never means "series 2". It means a human is needed.
- Never use more than three signal colours in one chart, plus grey and ink.
- The palette is validated for colour-blind readers. Blue, pink and green pass every CVD, normal-vision and contrast check (worst adjacent pair ΔE 15.1, protan). If you change a hex, re-run `node scripts/validate_palette.js "<hexes>" --mode light` from the dataviz skill.
- No gradients on surfaces, text or buttons. The only gradient allowed is the subtle sheen inside a signal icon chip.
- Retired: the indigo, violet, teal and amber accents of the older "Cobalt", "Atelier" and "premium" skins. Do not reintroduce them.

---

## 4. Typography

| Role | Font | Size / weight | Notes |
|---|---|---|---|
| Page title (h1) | Urbanist | 38px / 400, −0.02em | Light and large; one per page |
| Hero number | Urbanist | 48–60px / 400, tabular | The number is the headline |
| Card title | Urbanist | 22–24px / 500 | e.g. "Task progress" |
| Stat label | Urbanist | 16.5–18px / 500 | Wraps to two lines on purpose |
| Body / UI | Urbanist | 14px / 500 | |
| Caption / note | Urbanist | 13–13.5px / 500, ink2 | |
| Code, IDs, URLs | Geist Mono | 12px / 400–500 | `TSK-1043`, `artificia.com` |

- Light weights are for big numbers and titles only. Body text stays at 500 so it reads at small sizes.
- Superscripts carry context next to a number: `426 ↓12%`, `13 /100 At risk`.

---

## 5. Shape, space, elevation

| Token | Value | Use |
|---|---|---|
| `--pm-r` | 28px | Cards |
| `--pm-r-sm` | 18px | Inner panels, plots, banners, tiles |
| `--pm-pill` | 999px | Buttons, tabs, chips, nav items, progress tracks |
| Circle | 50% | Icon chips, ↗ buttons, avatars |

- Grid gap: **18px** between cards. Card padding: **22–26px**.
- Elevation is almost flat: one 1px shadow. Cards separate from the canvas by colour, not by shadow.
- No borders on cards. Hairlines (`--pm-line`) only on outline buttons, inputs and table rows.

### 5.1 Stat card: the signature component

```
┌──────────────────────────────────────┐
│ (●icon)  Open            ( ↗ )       │   signal chip · 2-line label · ↗ circle button
│          tasks                       │
│ 1234 ↑23%                            │   hero number + superscript delta
│ 0 P0 · 4 P1 · 4 P2       [ Board ]   │   note (ink2) · soft pill action
└──────────────────────────────────────┘
```
`pmStat({tone, icon, label, view, value, sup, note, pill})` in `index.html`.

- Tones: `ink` (neutral fact), `blue`, `pink`, `green`, or `mono` (soft grey chip, used for navigation cards such as Core features).
- The ↗ button and the pill both open the detail page. The ↗ button is always there; the pill names the action.

### 5.2 Chart card
White card, 24px title, ↗ button top right, then the chart. `pmCard(title, body, extra)` in `portal.js`.

---

## 6. Data visualisation

Charts follow the same rules as the rest of the brand:

- **Solid = done, hatched = still open.** Hatching is a 135° stripe over a light tint of the series colour. It doubles as a texture cue for colour-blind readers.
- **Donuts** use round caps with a gap between segments, and the total sits in the centre (`426 projects`). A white flag pill names the segment that matters most (`143 (52%)`).
- **Progress bars** are 12px pill tracks on `--pm-soft` with a hatched fill and `n/total` on the right.
- **Line charts** use one 2px smooth line on a soft plot with dashed gridlines. A vertical guide and dot mark the latest point, and the period pills underneath outline the current one. One axis only: two measures get two charts or two figures, never a dual axis.
- **Overlapping columns** carry a 3px white ring so each edge stays visible. A count badge sits top-left.
- Every chart has a text equivalent (`aria-label`) and a native `<title>` tooltip on each mark. Values and labels use text inks, never the series colour.
- Legends: a 24px signal dot, the name in ink2, the value below in 20px ink.

---

## 7. Components

| Component | Look |
|---|---|
| **Primary button** `.btn.pri` | Ink pill, white text. **One per view**, for the main action ("+ Run report & plan next steps"). |
| **Secondary button** `.btn` | White pill with hairline border. |
| **Soft button** `.btn.acc`, `.btn.ai`, `.pm-pill` | `--pm-soft` pill, ink text. AI actions are not a separate colour. |
| **Tabs** `.tabs.merge-tabs`, `.mf-nav-p`, `.av-nav` | Separate white pills; the active tab is an ink pill. No underlines, no segmented trays. |
| **Navigation rail** | White rail. The current page is an ink pill with a white icon. Icons sit in soft grey circles. |
| **Chips / pills** `.pill` | Fully rounded. Status pills keep their meaning colours (ok / warn / bad). |
| **Inputs** | 14px radius, hairline border. Focus = ink border + soft ring. |
| **Banners** `.gate` | White, 18px radius, hairline. The action is an ink pill on the right. |
| **Module header** `.mf-hd2` | Ink circle icon, light 38px title, breadcrumb in ink3, pill tabs below. |
| **Ask AI** | Floating ink pill, bottom right. AI is ink, the same as a primary action. |

---

## 8. Iconography

- Stroke icons from `icons.js` (`gqIcon`), 1.8px stroke, round caps. Size 18–22px.
- Inside a signal chip: white icon on the signal colour. Everywhere else: ink icon in a soft grey circle.
- The ↗ arrow (`PM_ARROW`) means "open the details". Use it, not →, on cards. Text links keep "Label →".

---

## 9. Motion and accessibility

- Motion is limited to 150ms colour and background transitions on hover. Nothing bounces, and `prefers-reduced-motion` turns transitions off.
- Focus ring: 2px ink outline, 2px offset, on everything interactive.
- Text contrast: ink and ink2 on white pass WCAG AA. Ink3 is for non-essential captions only.
- Colour is never the only carrier: deltas have arrows, statuses have words, and chart segments have labels and tooltips.

---

## 10. Do / don't

| Do | Don't |
|---|---|
| Use ink for the one action that matters | Put two primary buttons side by side |
| Reserve pink for "a human must act" | Use pink because a chart needs a 4th colour |
| Make the number the headline | Bury the number under a long label |
| Use hatching for remaining or open work | Use a lighter shade of the same colour for "open" |
| Write "Run audit" | Write "Audit execution" |
| Leave white space | Fill cards with tinted gradients |

---

## 11. Implementation map

| Layer | File | Role |
|---|---|---|
| Base | `index.html` `<style>` | Layout and component structure |
| Older skins | `theme.css` → `atelier.css` → `portal.css` → `premium.css` | Structure and spacing; their accent colours were remapped to brand neutrals |
| **Brand** | **`brand.css`** (loaded last) | Tokens, type, surfaces, buttons, tabs, nav, module frame, overview components |
| Overview | `index.html` `vHome`, `pmStat` · `portal.js` `featureRow`, `teamInsights`, `taskProgress`, `workStatus`, `trend` | The reference dashboard |
| Chart colours | `portal.js` `PHASES`, `TONES`, `kwSegs` | Signal palette in JS |

**Adding a page:** use `.card` for surfaces, `.btn.pri` once, `.tabs.merge-tabs` for sub-views and `pmStat()` for headline numbers, and pick signal colours from §3 by meaning. Do not add hex values to a new stylesheet; use the `--pm-*` tokens.

`brand.css` must stay in the `ASSETS` list in `server.py`, or logged-out pages won't load it.
