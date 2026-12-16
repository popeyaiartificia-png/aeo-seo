# Workflow Decision Engine

**Purpose:** Decide workflow per task at orchestration level. Task → workflow selection.

## Workflow decision framework

### Frame 1: Task characterisation
What kind of task is this?

### Frame 2: Client context
Which client + compliance requirements?

### Frame 3: Scale
Individual work or programmatic?

### Frame 4: Urgency
Standard or urgent?

### Frame 5: Complexity
Standard or novel?

### Frame 6: Team capacity
Who's available?

## Workflow options

### Workflow 1: Standard optimisation
Existing content improvement.

### Workflow 2: New content creation
New content development.

### Workflow 3: Technical intervention
Technical work.

### Workflow 4: Compliance-heavy
AHPRA / regulated.

### Workflow 5: Programmatic scale
Scale content deployment.

### Workflow 6: Emergency response
Crisis handling.

### Workflow 7: Strategic planning
Direction setting.

### Workflow 8: Recovery
Ranking / traffic recovery.

### Workflow 9: Experimentation
Test + learn.

### Workflow 10: Reporting cycle
Reporting cadence.

## Decision workflow

### Step 1: Task received

### Step 2: Characterisation
Task type + client context + scale + urgency + complexity

### Step 3: Workflow candidates identified
Which workflows fit.

### Step 4: Constraint checking
Capacity, dependencies, client requirements.

### Step 5: Workflow selection

### Step 6: Skill routing
Per workflow-selector-engine + skill-routing-engine.

### Step 7: Execution

## Australian client workflow decisions

### Warner Lakes Dental workflow examples

Task: "add sedation content" → compliance-heavy new content workflow (AHPRA-critical)

Task: "refresh All-on-4 hub" → standard content optimisation with compliance layer

Task: "practitioner author bio" → compliance-heavy new content (AHPRA E-E-A-T)

Task: "monthly report" → reporting cycle

### Orbit Pest Control workflow examples

Task: "15 suburb pages batch" → programmatic scale

Task: "termite pillar depth" → standard content optimisation

Task: "commercial vertical assessment" → strategic planning

### Club X workflow examples

Task: "Ruby postpartum blog" → standard new content (persona)

Task: "500 product baseline update" → programmatic scale

Task: "top brand hub build" → new content creation (bespoke)

Task: "category ranking drop investigation" → recovery

### Auto Mover workflow examples

Task: "route rewrite" → standard content optimisation

Task: "10 new route pages" → programmatic scale + bespoke

Task: "enclosed transport programme" → new content creation

Task: "corporate content assessment" → strategic planning

## Workflow decision quality

- Right workflow → efficient execution
- Wrong workflow → wasted effort or gaps
- Workflow refinement per learnings

## Output standard

Per workflow decision:
- **Finding:** Workflow selected + execution plan
- **Evidence:** Task characterisation + workflow match
- **Impact:** Execution effectiveness
- **Priority:** Foundational
- **Owner:** Orchestrator + programme lead
- **Steps:** Characterise → identify → select → route → execute
- **Verification:** Workflow drives quality outcomes
- **Falsifiability:** If workflow doesn't produce quality outcomes, selection or workflow design gap

## Cross-references

- Uses `workflow-selector-engine.md`
- Uses `skill-routing-engine.md`
- Feeds `implementation-orchestration-engine.md`
