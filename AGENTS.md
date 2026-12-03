# Project requirements

The following product requirements and engineering principles govern this repository. Implement phases only when requested.

## 2. OVERALL PROJECT OBJECTIVE

Develop an industrial proof of concept that demonstrates how an LLM can assist aircraft engine service engineers in investigating diagnostic events.

The eventual system will allow a service engineer to:

1. Select an aircraft from a fleet.
2. Select one of its two installed engines.
3. Inspect historical engine telemetry, health indicators, advisories and alerts.
4. Select a diagnostic event or correlated incident.
5. Review the exact deterministic diagnostic rule that triggered it.
6. Examine neighboring sensor data, normalized deviations and related diagnostic events.
7. Review an AI-generated engineering investigation.
8. Inspect the technical documentation, maintenance records and telemetry cited by the AI.
9. Ask interactive follow-up questions.
10. Request additional numerical analyses and comparisons.

The LLM will synthesize four primary information sources:

- Aircraft engine technical documentation.
- Historical maintenance and incident records.
- Engine telemetry surrounding diagnostic events.
- Exact diagnostic rule definitions and triggering evidence.

The LLM will have access to restricted local computational and retrieval tools.

The objective is to reduce the effort required for engineers to interpret diagnostic events, identify plausible causes, examine competing explanations and identify applicable maintenance procedures.

This is a synthetic industrial demonstration, not a certified aviation maintenance system.

## 3. PERMANENT PRODUCT REQUIREMENTS

Record these requirements in AGENTS.md and maintain them throughout subsequent implementation phases.

### Fleet

- Exactly 50 aircraft.
- Exactly 100 engines.
- Two engines installed on each aircraft.
- Aircraft identifiers AC-001 through AC-050.
- Engine identifiers ENG-001 through ENG-100.
- One generic engine model.
- Generic high-bypass twin-spool turbofan architecture.
- No fictional manufacturer or commercial branding is necessary.
- Variable engine ages, accumulated cycles and operational histories.
- Hundreds of historical flight cycles where supported by the underlying data.
- Coherent aircraft-level operating conditions shared between paired engines.
- Independent engine health states and maintenance histories.

### Engineering dataset

- NASA N-CMAPSS as the foundational dataset.
- Physically informed synthetic extensions for unavailable subsystems and sensors.
- Explicit provenance for native, transformed, derived and synthetic signals.
- Environmental and operational normalization.
- Exactly 50 meaningfully distinct engineered fault mechanisms.
- Progressive degradation, sudden faults and intermittent abnormalities.
- Concurrent faults and cascading effects.
- Instrumentation failures and benign abnormalities.
- Realistic historical maintenance interventions and their effects.
- Hidden ground truth for internal validation.

### Fleet health distribution

The fleet must be heterogeneous.

Some engines must be healthy and have no active diagnostic issues.

Some engines must exhibit isolated abnormalities.

Some engines must exhibit two or three concurrent diagnostic issues.

Some engines must exhibit complex interacting abnormalities, eventually producing approximately 15 simultaneous diagnostic issues.

Do not equate 15 diagnostic issues with 15 independent mechanical failures. Multiple diagnostic rules may respond to the same underlying fault or causal chain.

Avoid unrealistically assigning identical histories or fault patterns to multiple engines.

### Diagnostic networks

The eventual system must contain exactly 100 distinct deterministic diagnostic rules.

These rules are not neural networks or machine-learning classifiers.

They operate on observable measurements, computed features, normalized residuals, persistence conditions, cross-sensor relationships and other explicitly defined mathematical conditions.

There are two diagnostic categories:

ADVISORY:

Evidence of a potential abnormality requiring investigation.

- Tier 1: Strong abnormality requiring prompt investigation.
- Tier 2: Meaningful abnormality requiring scheduled investigation.
- Tier 3: Low-priority abnormality requiring review when convenient.

ALERT:

A defined abnormal condition confirmed by sufficient observable evidence.

- Tier 1: Urgent engineering investigation.
- Tier 2: Elevated investigation priority.
- Tier 3: Confirmed abnormality with relatively low urgency.

An Alert confirms that a defined abnormal condition exists. It does not necessarily establish its underlying mechanical cause.

Diagnostic certainty and investigation priority are separate dimensions.

The exact rule definition and triggering evidence must eventually be supplied to the LLM.

### Technical documentation

The eventual system must contain extensive, realistic synthetic aviation technical documentation.

Include system descriptions, engine maintenance documentation, fault isolation manuals, troubleshooting references, operating limits, instrumentation references, maintenance tasks and service bulletins.

Use stable identifiers, ATA-style chapter organization where appropriate, revisions, applicability and cross-references.

Documentation must remain consistent with the canonical engineering model.

### LLM capabilities

The eventual LLM must:

- Explain the observed diagnostic condition.
- Rank plausible fault hypotheses.
- Consider alternative explanations.
- Identify supporting and contradictory evidence.
- Identify missing information.
- Consider concurrent faults and cascading effects.
- Consider sensor failures and benign abnormalities.
- Connect relevant maintenance history.
- Retrieve and cite applicable technical documentation.
- Recommend applicable synthetic inspection pathways.
- Perform additional analysis through restricted computational tools.
- Support interactive follow-up questions.
- Provide clickable, resolvable evidence citations.
- Communicate uncertainty.

The model may use general engineering knowledge for hypothesis generation but must distinguish it from supplied evidence. It must not fabricate external citations.

The system must provide plausible hypotheses even when evidence is insufficient, while explicitly communicating limitations.

### Prognostics

Do not implement a dedicated remaining useful life prediction model.

Do not independently estimate remaining useful life.

Maintenance intervals or cycle-based recommendations may only be stated when explicitly supported by applicable synthetic technical documentation.

### Application

The eventual application must be a modern, minimal industrial engineering workstation.

The primary navigation hierarchy is:

Fleet → Aircraft → Engine → Diagnostic event or incident → Investigation.

Required capabilities include:

- Fleet overview.
- Aircraft and engine selection.
- Engine-specific diagnostic dashboards.
- Historical telemetry.
- Interactive synchronized multivariate charts.
- Raw and normalized measurements.
- Diagnostic event timelines.
- Maintenance history.
- Technical documentation viewer.
- AI investigation workspace.
- Cached initial AI assessments.
- Live regeneration of investigations.
- Interactive AI chatbot.
- Evidence citations.
- Fleet comparisons.
- Basic investigation acknowledgment and closure.

Do not implement:

- Live telemetry simulation.
- Fault injection controls in the application.
- Authentication.
- Enterprise user management.
- Report exports.
- Formal evaluation dashboard.
- Dedicated RUL prediction.
- User document uploads.
- Docker-based deployment.
- Unnecessary enterprise infrastructure.

### Deployment and resources

The target deployment machine is:

- AMD Ryzen 7 250 processor.
- 16 GB RAM.
- No discrete GPU.
- No dedicated VRAM.
- Localhost deployment.

The application must run using ordinary local Python and frontend processes.

The LLM will use Hugging Face hosted inference rather than local model execution.

An HF_TOKEN environment secret has been configured.

Do not print, expose, transmit unnecessarily or commit the token.

Phase 1 does not require hosted LLM inference.

The final application will require internet connectivity for live inference but should retain access to previously generated cached investigations without internet connectivity.

### Project timeline

The complete proof of concept is required within approximately one day.

Prioritize engineering credibility, functional completeness and demonstration quality.

Avoid unnecessary infrastructure, excessive abstraction and features unrelated to the core investigation workflow.

## 4. FOUR-PHASE IMPLEMENTATION ROADMAP

The project will be implemented in four sequential phases.

PHASE 1 — Dataset acquisition and engineering:

NASA data acquisition, canonical engine architecture, sensor engineering, environmental normalization, fault mechanisms, causal propagation, synthetic fleet histories, maintenance records and hidden ground truth.

PHASE 2 — Technical documentation engineering:

Extensive synthetic technical documentation, fault isolation pathways, maintenance tasks, operating limits, revisions, applicability and retrieval-ready document structures.

PHASE 3 — Diagnostic network engineering:

Exactly 100 deterministic diagnostic rules, advisory and alert classification, three priority tiers, persistence logic, historical rule execution, incident correlation and investigation evidence.

PHASE 4 — Application and complete integration:

Backend, frontend, engineering dashboards, telemetry visualization, document retrieval, Hugging Face inference, analytical tools, cached investigations, live regeneration, chatbot and end-to-end verification.

This task implements Phase 1 only.

Do not proceed to Phase 2 until explicitly instructed.

## 5. PERMANENT ENGINEERING PRINCIPLES

Maintain one canonical engineering specification governing all components, sensors, fault mechanisms, causal relationships, maintenance tasks, operating limits and identifiers.

Telemetry, technical documentation, maintenance records and diagnostic rules must not be independently generated from incompatible assumptions.

Apply the following principles throughout the project:

1. Single source of engineering truth.
2. Explicit data provenance.
3. Physical and statistical plausibility.
4. Temporal consistency.
5. Causal consistency.
6. Reproducibility.
7. Diagnostic ambiguity.
8. Numerical integrity.
9. Evidence traceability.
10. Stable identifiers and versioned schemas.
11. Ground-truth isolation.
12. Prevention of future-data leakage.
13. Efficient bounded-memory processing.
14. Automated validation.
15. Transparent reporting of limitations.

Never invent research results, data provenance, successful tests, implementation status or citations.

Distinguish established physical relationships from phenomenological models and synthetic assumptions.

All synthetic documentation, thresholds, maintenance procedures and operating recommendations must be clearly identified as unsuitable for real aircraft maintenance or airworthiness decisions.

Do not expose hidden fault labels, simulation state or evaluation ground truth to the eventual investigation assistant.

Do not fabricate LLM responses or manually authored diagnoses while representing them as genuine model inference.

Do not create placeholders and present them as completed functionality.

Where a requirement cannot be fulfilled, explicitly report the blocker and its implications.
