from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from diagnostics.access import DiagnosticsAccess, ROOT, timestamp
from diagnostics.evidence import assemble
from documentation_tools.citations import resolve


def require_data():
    if not (ROOT/'manifest.json').exists(): pytest.skip('generated diagnostics not available')


def first_event(engine='ENG-001'):
    require_data()
    with (ROOT/'events'/f'{engine}.jsonl').open() as stream:
        return json.loads(next(stream))


def test_event_projection_does_not_expose_future_and_evidence_resolves():
    raw=first_event(); cutoff=timestamp(raw['trigger_time']); access=DiagnosticsAccess()
    assert access.event('ENG-001',raw['event_id'],cutoff-timedelta(microseconds=1)) is None
    projected=access.event('ENG-001',raw['event_id'],cutoff)
    assert projected['trigger_time']==raw['trigger_time']
    assert all(timestamp(x['timestamp'])<=cutoff for x in projected['qualifying_points'])
    assert projected['qualifying_observation_span_seconds'] >= 0
    assert projected['recovery_time'] is None
    assert projected['flight_end_time'] is None
    package=assemble('ENG-001',cutoff,event_id=raw['event_id'],access=access)
    json.dumps(package,allow_nan=False)
    assert package['computed_results'][0]['all_trigger_observations_qualify']
    root=Path(__file__).parents[1]/'engineering/schemas'
    package_schema=json.loads((root/'investigation_evidence.schema.json').read_text())
    Draft202012Validator(package_schema,format_checker=FormatChecker()).validate(package)
    event_schema=json.loads((root/'diagnostic_event.schema.json').read_text())
    for event in package['events']:
        Draft202012Validator(event_schema,format_checker=FormatChecker()).validate(event)
    assert all(row['timestamp'] <= package['events'][0]['as_of'] for w in package['telemetry_windows'] for row in w['rows'])
    assert all(w['representation']=='historical_5min' for w in package['telemetry_windows'])
    assert not any('fault_id' in row for w in package['telemetry_windows'] for row in w['rows'])
    for citation in package['citations']:
        assert resolve(citation,cutoff)['status']=='resolved'
    result_citation=next(c for c in package['citations'] if c['source_type']=='computational_result')
    with pytest.raises(ValueError): resolve({**result_citation,'result_id':'RES-00000000000000000000'},cutoff)


def test_incident_projection_excludes_future_associations():
    require_data(); access=DiagnosticsAccess(); engine='ENG-001'
    events={e['event_id']:e for e in map(json.loads,(ROOT/'events'/f'{engine}.jsonl').read_text().splitlines())}
    incidents=map(json.loads,(ROOT/'incidents'/f'{engine}.jsonl').read_text().splitlines())
    incident=next(i for i in incidents if len(i['event_ids'])>1 and
                  len({events[e]['trigger_time'] for e in i['event_ids']})>1)
    cutoff=timestamp(incident['first_trigger_time'])
    projected=access.incident(engine,incident['incident_id'],cutoff)
    assert set(projected['event_ids']) < set(incident['event_ids'])
    assert all(timestamp(events[e]['trigger_time']) <= cutoff for e in projected['event_ids'])
    assert set(projected['correlation_rationale']) <= set(projected['event_ids'])


def test_raw_event_and_incident_contracts_and_filters():
    raw=first_event(); access=DiagnosticsAccess(); cutoff=timestamp(raw['trigger_time'])
    schema=json.loads((Path(__file__).parents[1]/'engineering/schemas/diagnostic_event.schema.json').read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(raw)
    incident=access.incident('ENG-001',raw['incident_id'],cutoff)
    ischema=json.loads((Path(__file__).parents[1]/'engineering/schemas/diagnostic_incident.schema.json').read_text())
    Draft202012Validator(ischema,format_checker=FormatChecker()).validate(incident)
    result=access.events('ENG-001',cutoff,category=raw['category'],tier=raw['tier'],limit=1)
    assert result['total'] >= 1
    with pytest.raises(ValueError): access.events('ENG-001',cutoff,limit=201)
    with pytest.raises(ValueError): access.event('ENG-001','../../secret',cutoff)
    with pytest.raises(ValueError): resolve({'source_type':'diagnostic_event','evidence_id':'x','engine_id':'ENG-001','event_id':'invalid'},cutoff)


def test_operational_evidence_contains_no_hidden_state_keys():
    raw=first_event(); cutoff=timestamp(raw['trigger_time'])
    package=assemble('ENG-001',cutoff,event_id=raw['event_id'])
    def keys(value):
        if isinstance(value,dict):
            return set(value).union(*(keys(x) for x in value.values()))
        if isinstance(value,list):
            return set().union(*(keys(x) for x in value))
        return set()
    assert not ({'fault_id','severity','onset_cycle','remaining_fraction','root_cause','native_rul'} & keys(package))
    assert all(window['representation']=='historical_5min' for window in package['telemetry_windows'])


def test_documented_t30_interval_is_assessed_from_completed_flights():
    require_data()
    event_id='EVT-D61ACB8EE55A2268AC52'
    immediate=datetime(2022,4,23,1,55,tzinfo=timezone.utc)
    later=immediate+timedelta(days=2)
    early=assemble('ENG-054',immediate,event_id=event_id,max_events=1,max_maintenance=1)
    later_package=assemble('ENG-054',later,event_id=event_id,max_events=1,max_maintenance=1)
    def t30(package):
        return next(x for x in package['conditional_intervals'] if x['interval_id']=='INT-77-001')
    assert t30(early)['status']=='not_applicable'
    assert t30(later_package)['status']=='applicable'
    assert t30(later_package)['section_id']=='OLR-77-002'
    assert all(x['completed_at'] <= later_package['cutoff'] for x in t30(later_package)['flight_summaries'])
