# Ranking Drop Recovery Workflow (Pointer)

**Owner**: seo-master
**Version**: 1.1 (v4.5) — refactored from stub
**Status**: This is a **pointer document**. The authoritative workflow lives in `seo-growth-loop-engine`.

---

## Route

For any ranking-drop recovery task, use the authoritative workflow:

**→ `seo-growth-loop-engine/workflows/ranking-recovery-workflow.md`**

That workflow orchestrates:
- `seo-forensics-recovery-intelligence` — root cause investigation
- `seo-growth-loop-engine.growth-cycle-engine` — cycle discipline
- `seo-growth-loop-engine.learning-loop-engine` — outcome capture
- `client-context-manager.decision-history-recorder-engine` — decision logging
- `technical-seo-auditor` — technical layer checks
- `content-optimizer` — content layer checks
- `authority-building-intelligence` — link layer checks

---

## Why this file exists

v4.4 had a fully-built ranking recovery workflow in `seo-growth-loop-engine`, plus a stub file here in seo-master, plus related workflows in `serp-domination-intelligence` and `seo-automation-workflow`. To avoid duplication and drift, v4.5 makes seo-growth-loop-engine's workflow authoritative and this file becomes a routing pointer.

Related workflows serve different scopes:
- `serp-domination-intelligence/workflows/page-level-ranking-recovery-workflow.md` — page-scoped, SERP-domination angle
- `seo-automation-workflow/workflows/ranking-drop-workflow.md` — automation trigger only, not full recovery

For a client-scoped or portfolio-scoped ranking recovery task, always start from the seo-growth-loop-engine workflow above.

---

## Cross-References

- **Authoritative workflow**: `seo-growth-loop-engine/workflows/ranking-recovery-workflow.md`
- **Related engines**: `seo-forensics-recovery-intelligence/engines/anomaly-detection-engine.md`, `seo-growth-loop-engine/engines/next-action-engine.md`
- **Trigger routing**: `seo-master/registry/skill-trigger-map.yaml` (ranking drop triggers route here first, then forward)
