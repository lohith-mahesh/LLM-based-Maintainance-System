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

`documentation_tools.citations.resolve(citation, cutoff)` validates the shape and cutoff. Manual, maintenance and available telemetry references resolve in this phase. Diagnostic rule, diagnostic event and computational result shapes are defined for future phases and return an unavailable status until those sources exist.

For the three synthetic interval contracts, `documentation_tools.intervals.assess` expects two completed-flight summaries. A true `sensors_valid` means channel identity and data-quality checks are established. It does not assert that missing T30 samples were present. The function returns `applicable`, `not_applicable` or `insufficient_evidence`. The conditional cycle values are fictional inspection instructions and do not establish remaining life or safe continued operation.
