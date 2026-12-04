# Evidence citation contract

This synthetic engineering demonstration is unsuitable for real aircraft maintenance or airworthiness decisions. Citation objects use the JSON Schema in `engineering/schemas/evidence_citation.schema.json`. They are structured references for future clickable evidence, not links to external authorities.

A manual citation identifies the exact document, section and revision.

```json
{"source_type":"manual","evidence_id":"EV-001","document_id":"SB-77-001","section_id":"SB-77-001","revision":"B"}
```

A maintenance citation identifies a record.

```json
{"source_type":"maintenance","evidence_id":"EV-002","record_id":"MR-000001"}
```

A historical telemetry citation identifies an engine, flight, UTC interval and measured fields. The end of the interval is exclusive.

```json
{"source_type":"telemetry","evidence_id":"EV-003","engine_id":"ENG-001","flight_id":"AC-001-F0001","start":"2022-01-01T00:00:00Z","end":"2022-01-01T00:30:00Z","sensors":["measured_T30"]}
```

For an independent ten-second synthetic scenario, add the exact `window_id` returned by `FleetAccess.investigation_windows`. This source is a resimulation and does not establish an observed historical transient. A future diagnostic event can be associated with candidate windows by engine, flight and time, while retaining the representation and sampling interval.

`documentation_tools.citations.resolve(citation, cutoff)` validates the shape and cutoff. Manual, maintenance, historical telemetry, exact diagnostic-rule versions, diagnostic events, incidents and computed trigger-comparison results can resolve when their underlying records are available. A computed result is recreated from the stored triggering inputs and checked against its content-derived identifier.

The following references resolve in the fixed-seed dataset at cutoff `2022-06-08T00:20:00Z`:

```json
{"source_type":"diagnostic_rule","evidence_id":"DIAG-028","rule_id":"DIAG-028","rule_version":"1.0.0","fingerprint":"520567e7cb2dbf5495b5abb51538b4273d234f327c605f038424cdf91e4b166c"}
{"source_type":"diagnostic_event","evidence_id":"EVT-E9822B381F835CAD33B6","engine_id":"ENG-001","event_id":"EVT-E9822B381F835CAD33B6"}
{"source_type":"incident","evidence_id":"INC-1922FB2974F12E8C1164","engine_id":"ENG-001","incident_id":"INC-1922FB2974F12E8C1164"}
{"source_type":"computational_result","evidence_id":"RES-C62C13A1C2465956BC1D","engine_id":"ENG-001","event_id":"EVT-E9822B381F835CAD33B6","result_id":"RES-C62C13A1C2465956BC1D"}
```

The event confirms only its declared observable condition. An incident groups related observations without establishing a common mechanical cause. Historical resolution hides observations, recovery, and incident members that are unavailable at the selected cutoff.

For the three synthetic interval contracts, `documentation_tools.intervals.assess` expects two completed-flight summaries. A true `sensors_valid` means channel identity and data-quality checks are established. It does not assert that missing T30 samples were present. The function returns `applicable`, `not_applicable` or `insufficient_evidence`. The conditional cycle values are fictional inspection instructions and do not establish remaining life or safe continued operation.
