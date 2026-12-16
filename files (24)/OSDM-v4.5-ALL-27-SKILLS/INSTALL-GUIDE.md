# OSDM SEO Stack v4.5 — Claude Install Guide

**Goal**: Install all 27 skills into Claude.ai (or Claude Code) for testing.

---

## What each zip contains

Each `.zip` file contains one skill folder ready for Claude:

```
seo-master.zip
└── seo-master/
    ├── SKILL.md            ← Frontmatter (name + description) that Claude reads
    ├── engines/
    ├── workflows/
    ├── data-models/
    ├── integrations/
    └── ... (other sub-folders)
```

Every SKILL.md has valid YAML frontmatter with `name` and `description` — Claude's skill auto-selection uses these.

---

## Option A: Claude.ai web interface (recommended for testing)

1. Go to **Settings → Capabilities → Skills**
2. Click **Upload skill**
3. Upload one `.zip` from `OSDM-v4.5-ALL-27-SKILLS/` at a time
4. Claude will extract the folder and register the skill automatically
5. Skill is now available in the chat's Skills panel

**Recommended install order** (for phased testing):

### Phase 1 — Core preflight (4 skills)
Start here. These form the mandatory preflight chain:
1. `seo-client-classifier.zip`
2. `client-context-manager.zip` (NEW in v4.4)
3. `ahpra-compliance-reviewer.zip`
4. `seo-master.zip` (v4.5 — orchestrator)

Test with a simple client classification: *"Classify warnerlakesdental.com.au"*

### Phase 2 — Foundation specialists (5 skills)
Once preflight works, add the technical + keyword foundations:
5. `technical-seo-auditor.zip` (v3.1 — has new Screaming Frog parser)
6. `keyword-research-intelligence.zip`
7. `content-optimizer.zip`
8. `schema-intelligence.zip`
9. `seo-forensics-recovery-intelligence.zip` (v1.1 — has new engines)

Test with: *"Run a technical audit on [test URL]"*

### Phase 3 — Growth + reporting (4 skills)
10. `seo-growth-loop-engine.zip` (NEW in v4.4)
11. `seo-reporting-intelligence.zip`
12. `seo-implementation-manager.zip`
13. `seo-automation-workflow.zip`

Test with: *"Open a growth cycle for [client] All-on-4 page"*

### Phase 4 — Specialists (14 skills)
Remaining skills — add as needed by workflow:
14. `local-seo-intelligence.zip`
15. `internal-linking-intelligence.zip`
16. `authority-building-intelligence.zip`
17. `topical-authority-intelligence.zip`
18. `serp-domination-intelligence.zip`
19. `seo-competitive-intelligence.zip`
20. `content-gap-warfare-intelligence.zip`
21. `seo-ai-search-intelligence.zip`
22. `seo-conversion-intelligence.zip`
23. `seo-experimentation-intelligence.zip`
24. `programmatic-seo-intelligence.zip`
25. `seo-content-production-intelligence.zip`
26. `pest-control-seo-intelligence.zip`
27. `shopify-ecommerce-seo-intelligence.zip`

---

## Option B: Claude Code (developer setup)

If you use Claude Code CLI:

```bash
# Extract all 27 skills to your Claude Code skills directory
cd ~/.claude/skills/user/  # or wherever Claude Code reads skills
for zip in /path/to/OSDM-v4.5-ALL-27-SKILLS/*.zip; do
  unzip -o "$zip"
done
```

Claude Code auto-loads skills from that directory.

---

## Testing checklist

After installing Phase 1, verify:

- [ ] Type in Claude: *"start SEO work on [client]"* → seo-master should activate
- [ ] Ask a dental question → ahpra-compliance-reviewer should route in
- [ ] Ask: *"what does client-context-manager do?"* → skill should be discoverable

After all 27 installed, test the v4.5 additions specifically:

- [ ] *"Find cannibalisation on [client]"* → should trigger the new cannibalisation workflow (seo-master v4.5)
- [ ] *"Parse this Screaming Frog export"* → should trigger new parser engine (technical-seo-auditor v3.1)
- [ ] *"Which MCP for keyword volume?"* → should reference the new MCP registry (seo-master v4.5)

---

## Troubleshooting

**Skill upload fails with "invalid SKILL.md"**
→ Check that the zip contains one folder at root (not multiple), and SKILL.md is directly inside that folder.

**Skill doesn't auto-activate**
→ Frontmatter description drives auto-selection. If Claude isn't picking up the skill, try the trigger phrases listed in the SKILL.md's "When to Use" section.

**"description too long" error**
→ All descriptions in v4.5 are under 1024 chars, but if Claude's limit is stricter for your account tier, trim the description field.

**Skill activates but references files it can't find**
→ Sub-folder files (e.g. `engines/*.md`, `workflows/*.md`) should be uploaded WITH the SKILL.md in the zip. Do not upload SKILL.md alone.

---

## v4.5 code changes (only these 2 skills have new features)

- **seo-master** v4.5 — new data schemas, MCP registry, cannibalisation workflow
- **technical-seo-auditor** v3.1 — new Screaming Frog parser engine

Other 25 skills carry the v4.5 stack stamp but are functionally identical to v4.4.
