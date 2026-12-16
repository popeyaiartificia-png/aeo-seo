# Skill Routing Engine

**Purpose:** Route tasks to appropriate skills. Which of 25 skills for this task?

## Routing framework

### Step 1: Task characterisation
- Task type (audit, content, technical, campaign, etc.)
- Client vertical
- Compliance requirements
- Scale
- Urgency

### Step 2: Skill matching
Which skills applicable:
- Foundational skills always (seo-client-classifier, seo-master)
- Vertical skills based on classification
- Domain skills based on task type
- Coordination skills

### Step 3: Skill sequencing
Order of invocation.

### Step 4: Skill dependency resolution
Data flow between skills.

### Step 5: Skill output aggregation
Combined output.

## Skill routing patterns

### Pattern 1: Dental content optimisation
Route: seo-client-classifier → ahpra-dental-compliance → content-optimizer → topical-authority-intelligence → schema-intelligence → seo-implementation-manager

### Pattern 2: Pest control suburb programme
Route: seo-client-classifier → pest-control-seo-intelligence → local-seo-intelligence → programmatic-seo-intelligence → schema-intelligence → seo-implementation-manager

### Pattern 3: Ecommerce category enhancement
Route: seo-client-classifier → shopify-ecommerce-seo-intelligence → content-optimizer + persona skills → topical-authority-intelligence → internal-linking-intelligence → schema-intelligence

### Pattern 4: Technical audit
Route: seo-client-classifier → technical-seo-auditor → schema-intelligence → internal-linking-intelligence → seo-implementation-manager

### Pattern 5: Ranking recovery
Route: seo-client-classifier → seo-forensics-recovery-intelligence → relevant recovery skills → seo-implementation-manager

### Pattern 6: Comprehensive audit
Route: seo-client-classifier → vertical skill → all analytical skills → aggregation → recommendations

## Route optimisation

### Optimisation 1: Skill efficiency
Not invoking unnecessary skills.

### Optimisation 2: Sequencing
Right order for data flow.

### Optimisation 3: Parallel where possible
Skills that don't depend on each other can parallel.

### Optimisation 4: Route caching
Common routes recognised + optimised.

## Australian client routing examples

### Warner Lakes Dental routing patterns

Most common route (content work):
seo-master → seo-client-classifier (dental) → ahpra-dental-compliance → content-optimizer → topical-authority-intelligence → content-gap-warfare-intelligence → schema-intelligence → seo-implementation-manager → seo-reporting-intelligence

### Orbit Pest Control routing

Common route (suburb work):
seo-master → seo-client-classifier (pest) → pest-control-seo-intelligence → local-seo-intelligence → programmatic-seo-intelligence → schema-intelligence → seo-implementation-manager → seo-reporting-intelligence

### Club X routing

Common route (persona content):
seo-master → seo-client-classifier (adult ecommerce) → shopify-ecommerce-seo-intelligence → [persona skill: ruby-kane-blog / jax-calder-blog / kai-sterling-blog / clubx-harper-blog] → content-optimizer → topical-authority-intelligence → internal-linking-intelligence → schema-intelligence → seo-implementation-manager → seo-reporting-intelligence

### Auto Mover routing

Common route (route content):
seo-master → seo-client-classifier → local-seo-intelligence → content-optimizer → programmatic-seo-intelligence (if scaling) → schema-intelligence → seo-implementation-manager → seo-reporting-intelligence

## Routing evolution

Ongoing:
- Route patterns refined
- New skills integrated as added
- Route efficiency improved

## Output standard

Per skill routing:
- **Finding:** Route + effectiveness
- **Evidence:** Route execution + outcomes
- **Impact:** Orchestration effectiveness
- **Priority:** Foundational
- **Owner:** Orchestrator + programme lead
- **Steps:** Characterise → match → sequence → resolve → aggregate
- **Verification:** Routes drive quality outputs
- **Falsifiability:** If routes produce inconsistent outputs, routing logic gap

## Cross-references

- Uses `skill-dependency-engine.md`
- Uses `business-classification-engine.md`
- Feeds `workflow-decision-engine.md`
