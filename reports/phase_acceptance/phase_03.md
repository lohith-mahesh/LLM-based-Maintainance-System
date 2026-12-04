# Phase 3 diagnostic network engineering — acceptance report

## Executive summary and status

The repository now contains 100 executable, versioned deterministic rules and generated historical events, incidents and bounded investigation evidence. They are synthetic engineering demonstrations, not certified maintenance instructions, safety limits, real-world diagnoses or an independently validated engine digital twin. An alert confirms only its defined observable condition; category expresses evidence strength and tier expresses investigation priority independently. The present work is **partially complete against the full Phase 3 acceptance mandate**: the executable pipeline and specified operational interfaces are implemented and tested, but substantial overlap, incomplete cycle-level fault overlap, unresolved historical episodes, and unavailable independent sensor-validity evidence limit the strength of the engineering evaluation. Phase 4 frontend and LLM orchestration are not implemented.

The present fleet contains 50 aircraft, 100 engines, 7,872 paired-aircraft flights, 377,856 historical five-minute samples and 343 maintenance records. Phase 2 validation found 15 documents, 148 section revisions, 50 fault mechanisms and 43 maintenance tasks. These figures are measured from the existing artifacts, not inferred from this report.

## Repository implementation and reproducibility

`diagnostics/rules.json` is the committed rule catalogue; `diagnostics/calibration.json` records the independent synthetic calibration. The safe restricted condition evaluator, reusable features, lifecycle, anchored incident correlation, operational access and bounded evidence assembly are in `diagnostics/`. The contracts are in `engineering/schemas/diagnostic_{rule,event,incident}.schema.json` and `engineering/schemas/investigation_evidence.schema.json`. `documentation_tools/citations.py` resolves exact rule, event, incident, computation, maintenance, telemetry and revision-aware manual citations. `scripts/` provides calibration, rule generation, execution and full-fleet validation. The operational event/incident files and neutral case index are generated under the ignored `data/processed/diagnostics_v1/`; evaluation labels and validation results are separate under `evaluation/ground_truth/`. This separation is a workflow boundary, not a security sandbox.

The full execution generated **32,251 historical events and 14,430 incidents**. Each actual event and incident file was compared with a fresh independent reproduction: all 200 engine-level JSONL files were byte-identical. Timing metadata is intentionally excluded from that comparison. Generated events derive exclusively from historical five-minute operational telemetry, never from independent ten-second counterfactual windows or hidden state. Rules became effective on the explicit synthetic date 2021-12-31, before the generated fleet's represented history. This is a synthetic availability assumption, not a claim that a real rule existed at that date.

## Rules and feature architecture

There are exactly 100 distinct restricted declarative ASTs, validated against a versioned strict schema. Evaluation does not use unrestricted Python `eval`, arbitrary SQL, hidden fault assignments, latent severity, or native health/RUL labels. Human expressions are rendered from the same AST as the executable conditions. Each rule has a fingerprint, explicit sampling and applicability, thresholds and provenance, inputs, data-quality/reference-support handling, recovery, valid manual references, tasks, category and tier.

| Subsystem | Rules | Historical events |
|---|---:|---:|
| Fan and compressor | 19 | 5,233 |
| Turbine and thermal | 12 | 2,470 |
| Fuel and combustion | 16 | 3,919 |
| Lubrication | 20 | 10,405 |
| Mechanical | 10 | 6,649 |
| Pneumatic and control | 18 | 3,275 |
| Instrumentation and data quality | 5 | 300 |

This is a deliberate redistribution from the planning allocation. Cross-system corroborations occur within relevant subsystem rules rather than a separate quota. Forty-three distinct canonical components and 43 maintenance tasks remain available in the underlying documentation. Some modeled faults share observable responses and cannot be identified uniquely from them.

| Category and tier | Rules | Historical events | Current active events |
|---|---:|---:|---:|
| Advisory 1 | 6 | 9,239 | 72 |
| Advisory 2 | 27 | 13,964 | 90 |
| Advisory 3 | 36 | 1,588 | 166 |
| Alert 1 | 6 | 2,703 | 16 |
| Alert 2 | 21 | 4,535 | 20 |
| Alert 3 | 4 | 222 | 3 |

Implemented features include absolute standardized residuals, same-unit command-feedback differences, simultaneous corroborating signals, completed-flight means, missing fraction, reference-domain fraction, stuck-channel range against varying demand, two-flight recurrence and a three-completed-flight trend. The measured and expected values, z residuals, support flags and inputs are retained for recomputation. Threshold comparisons, Boolean conjunction, valid counts, per-flight persistence and time gaps are explicit. This is not a general feature framework: arbitrary rolling medians, median absolute deviation, all pairwise ratios and general change-after-maintenance rules are not implemented. Unverified native channel units remain labeled native scale; incompatible-unit arithmetic is rejected.

## Calibration, sampling and lifecycle

`CAL-SYNTHETIC-001` uses a fixed seed and a separate set of 256 healthy synthetic engines, 40 flights each, 24 samples per flight: 245,760 calibration observations per applicable channel. Each calibrated standardized-residual threshold uses 1.5 times the 99.9th absolute-residual quantile, with recorded floors of 2.0 for native-scale gas-path channels and 0.8 for synthetic subsystem channels. Other threshold classes and assumptions are in individual rule definitions. Calibration represents an assumed pre-fleet synthetic baseline and is independent of operational event counts. Holdout statistics from fault-unassigned engines are retained in the internal validation file; global residual scales and quantiles are not fault probabilities or physical safety limits. Native units and the acquired mirror's provenance/licensing limitations remain unresolved as in Phase 1.

Sample rules require three consecutive valid observations at 300-second spacing within a flight: the first and third observations span ten minutes. This establishes observations at sample times, not uninterrupted exceedance. Missing/unsupported observations, irregular time gaps and flight boundaries cannot bridge a streak. Two valid nonqualifying observations establish sample-rule recovery; flight-level rules use completed flights, their specified valid-count criteria and their recorded recovery. Data becoming unavailable without recovery terminates a historical episode as unresolved. Per-flight event boundaries are deliberate: a condition persisting across flights may produce separate episodes, so neither historical episode counts nor incident counts should be presented as counts of independent mechanical failures. An active sample event means the latest represented flight has an unresolved observation; it does not establish continuous behavior between flights. As-of projection hides future qualifying points, last-flight identifiers, recovery and incident members, and reports observed spans without implying continuous persistence.

Related lower- and higher-evidence rules retain their own identities; 7,433 observed past-to-present escalation links and 8,709 recurrences after observed recovery were generated. Correlation requires the same flight, triggers within two hours of a fixed incident anchor and shared observable inputs or canonical components; each member must directly relate to the anchor, preventing weak transitive chains. Incidents are observation groups, not proof of a common cause. This conservative rule does not automatically correlate incidents across flights or infer causation.

## Fleet distribution and engineering evaluation

At each engine's own last represented observation cutoff, there are **367 active events**, **9,091 resolved events**, and **22,793 historical unresolved episodes**. Thus 23 engines have no currently active event and 77 have at least one; absence of active evidence is not evidence of a healthy engine. The current distinct-active-rule distribution is:

| Distinct active rules | Engines |
|---:|---:|
| 0 | 23 |
| 1 | 12 |
| 2 | 18 |
| 3 | 10 |
| 4 | 11 |
| 5 | 1 |
| 6 | 4 |
| 7 | 8 |
| 8 | 4 |
| 10 | 1 |
| 11 | 2 |
| 13 | 2 |
| 14 | 2 |
| 17 | 1 |
| 25 | 1 |

The maximum is 25 distinct rule conditions, not 25 independent faults; 14- and 17-condition cases also demonstrate approximately 15. Ninety-seven rules trigger in historical fleet telemetry; DIAG-044, DIAG-048 and DIAG-049 trigger only in dedicated synthetic rule scenarios. No event was inserted to target these distributions. Each of the 100 rules has actual executable positive and negative tests, for 200 rule scenarios, and 30 additional isolated-primary negatives for corroborated rules.

An isolated internal evaluation compared observed input signals with simulator fault effects and timing. All **50/50** fault mechanisms have at least one event overlapping an affected observable signal and fault-active period, which establishes coverage of modeled observable relationships only. Among 11,544 fault-active engine-cycle combinations, 9,995 have such overlap and **1,549 do not**; this is not a diagnostic sensitivity estimate and includes threshold, persistence, severity and observability effects. For example, an internal unmatched case is engine ENG-001, cycle 76, mechanism F032; that label must not enter operational evidence. Simulator-generated truth cannot establish external accuracy.

All 12 engines without assigned faults have no current active event. Across their history they have 18 advisories: 16 reference-support limitations (DIAG-095) and two trend conditions (DIAG-098). A satisfied reference-support advisory identifies a data limitation, not a mechanical false alarm. The trend examples may represent benign variability or potential false positives relative to a physical-deterioration interpretation; their cause is not established. Other assigned-fault engines also have no active event, including after possible intervention or below-threshold effects. Instrumentation, multiple simultaneous conditions and modeled oil-to-bearing cascade effects were inspected through the same observable-event overlap mechanism; no rule assumes these effects prove a single physical cause. Individual-cycle misses, the holdout advisories and the effect of recurring noisy or marginal deviations are material limitations.

Five event-set pairs have engine-flight Jaccard overlap above 0.9. DIAG-042/043 and DIAG-085/088 overlap 1.0 on this finite fleet; DIAG-084/087 0.996, DIAG-086/089 0.915 and DIAG-027/054 0.904. DIAG-042/043 use different bleed observations with Ps30; DIAG-085/088 distinguish an isolated feedback discrepancy from additional bleed-pressure corroboration. Dedicated tests show those pairs can differ when inputs differ. These are nevertheless empirical redundancies in this fleet and may inflate presentation workload; a future design should evaluate suppression or additional independent observations rather than treating them as separate failures. Sample-versus-flight rules intentionally share feature dependencies but answer different persistence questions. No ASTs are identical.

## Investigation packages, intervals and citations

`FleetAccess.diagnostics()` exposes bounded event and incident listing, exact rule/event lookup, historical statuses, relationships and engine/aircraft/fleet summaries. `diagnostics.evidence.assemble(engine_id, cutoff, event_id=...)` or the `incident_id` alternative returns bounded engine context, rule definitions and fingerprints, exact input observations and computed predicate results, historical neighboring five-minute telemetry, maintenance, past incident members, available manual revisions and all three interval assessments. Inputs and results are reproducibly hashed. `documentation_tools.citations.resolve` rejects invalid or future evidence and resolves exact document revisions, maintenance, telemetry, rules, events, incidents and computed results. The explicit citation examples are in `documentation/evidence_citations.md`. JSON serialization rejects nonfinite numbers and packages normalize them to null.

The three existing manual-defined conditional intervals are assessed using completed flights and their actual observable summaries. For INT-77-001, ENG-054 event EVT-D61ACB8EE55A2268AC52 is `not_applicable` at 2022-04-23T01:55:00Z and `applicable` at 2022-04-25T01:55:00Z, after the additional completed-flight evidence becomes available. For oil and actuator intervals, the simulator does not independently establish sensor validity; assessment conservatively returns insufficient evidence rather than assuming an exclusion is absent. A documented synthetic TRA comparability assumption is used. No interval establishes remaining useful life or safe continued-flight duration.

The neutral generated scenario index includes ENG-002 without active events; ENG-007 isolated advisory; ENG-054 isolated alert and interval evidence; ENG-008 tier-1 advisory and alert plus multiple incidents; ENG-033 tier-3 alert; ENG-001 lubrication, instrumentation and recurrence examples; and ENG-014 with 14 active rules. It also records an event after a maintenance follow-up, without asserting the hidden cause or an independently established failed intervention. Some requested clinically distinct demonstrations, including a uniquely established cascade and failed intervention, cannot be established from the neutral index alone and remain internal engineering-review topics. No hidden diagnosis is included in operational scenario metadata.

## Validation and measured performance

The full diagnostic auditor validates every event and incident schema, rule fingerprint and reference, incident anchor relationships, exact stored triggering and recovery observations against the source five-minute telemetry, trigger predicates and applicable cutoff, as well as separate internal fault-overlap analysis. It ran successfully in 53.8 seconds in this environment. Historical tests exercise future recovery and future incident-member exclusion, flight completion and persistence, cutoff-aware manual/maintenance/telemetry citations, interval status changes, missing and irregular observations, boundary comparisons, reference support and contradictory corroboration. Operational evidence was checked for evaluation-only keys. Filesystem separation is not an authorization mechanism and must not be treated as one by a future service.

Actual executed checks:

```sh
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python scripts/validate_documentation.py
.venv/bin/python scripts/validate_diagnostics.py
.venv/bin/python -m pytest -q
```

The first three completed successfully; pytest reported **189 passed in 1.89 seconds**. Fleet validation reported 50/50 fault coverage, 468 missing T30 rows and 343 maintenance records. Documentation validation confirmed 15 documents, 148 section revisions, 37,867 words, 50 faults, 37 documented sensor/operating channels, 43 tasks, 131 direct and two delayed causal relationships. These are regression checks, not evidence of independent real-world validity.

The original fleet diagnostic run recorded 32.849 seconds feature/evaluation time, 0.443 seconds incident correlation and 35.707 seconds total, with peak process RSS 187,748 KiB. Diagnostic operational artifacts occupy 214,772,418 bytes (including the generated scenario index). Five representative engine event queries took 56.9–92.7 ms; an evidence package took 218.4 ms and representative flight feature evaluations 0.51–1.01 ms. Measurements depend on machine load and are not production service-level guarantees. The separate full reproduction took 36.185 seconds and peaked at 188,596 KiB.

## Exact regeneration and Phase 4 integration

With Phase 1 fleet and Phase 2 documentation/index already generated, run the following from the repository root. Choose a non-existing backup name before moving existing generated diagnostics; the generator intentionally refuses to overwrite them.

```sh
.venv/bin/python scripts/calibrate_diagnostics.py
.venv/bin/python scripts/build_diagnostic_rules.py
mv data/processed/diagnostics_v1 data/processed/diagnostics_v1.previous
.venv/bin/python scripts/run_diagnostics.py
.venv/bin/python scripts/validate_diagnostics.py
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python scripts/validate_documentation.py
.venv/bin/python -m pytest -q
```

For a new environment first follow the complete acquisition, fleet and documentation commands in the root README. The raw dataset and large generated artifacts are not committed. The diagnostic validator writes its neutral operational scenario index and a separate ground-truth evaluation report; do not expose the latter to application users or an LLM. Build Phase 4 endpoints on `DiagnosticsAccess`, `assemble`, and the citation resolver, enforce authorization separately, provide an explicit cutoff and pagination, and preserve category, evidence, uncertainty, and conditional-interval status. No hosted inference was used in Phase 3.
