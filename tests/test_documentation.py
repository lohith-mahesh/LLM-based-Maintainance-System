from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import duckdb
from jsonschema.exceptions import ValidationError
import pyarrow.parquet as pq
import pytest

from documentation_tools.retrieval import DocumentationIndex, SOURCE, build_index
from documentation_tools.validation import validate
from documentation_tools.citations import resolve
from simulator.access import ROOT as FLEET


@pytest.fixture
def index(tmp_path):
    path = tmp_path / 'documents.sqlite'
    build_index(destination=path)
    return DocumentationIndex(path)


def test_complete_corpus_and_retrieval(index):
    result = validate(index=index)
    assert result['section_revisions'] >= 100
    assert result['faults_covered'] == 50
    assert result['sensors_covered'] == 37
    assert result['tasks_covered'] == 43
    assert result['direct_causal_edges_covered'] == 131
    assert result['delayed_causal_edges_covered'] == 2
    assert index.get('SB-77-001',date(2022,3,1))['revision'] == 'A'
    historical = index.get('SB-77-001',date(2022,3,1))
    assert historical['status'] == 'active' and historical['superseded_by'] is None
    later_old = index.get('SB-77-001',date(2022,10,1),revision='A')
    assert later_old['status'] == 'superseded' and later_old['superseded_by'] == 'B'
    assert index.get('SB-77-001',date(2022,10,1))['revision'] == 'B'
    assert index.get('SB-77-001',date(2022,3,1),revision='B') is None
    assert index.get('DER-77-003',date(2022,10,1))['revision'] == 'B'
    assert any(s['section_id'] == 'FIM-77-024' for s in index.search(date(2023,1,1), sensor_id='SEN-019', family='FIM',limit=100))
    assert index.search(date(2023,1,1), component_id='CMP-018', task_id='TASK-018',limit=100)
    assert index.search(date(2023,1,1), subsystem_id='SYS-008',limit=100)
    assert index.related('FIM-77-024', date(2023,1,1))


def test_metadata_filters_do_not_revive_superseded_revision(tmp_path):
    records=[json.loads(line) for line in SOURCE.read_text().splitlines()]
    for item in records:
        if item['section_id']=='SB-77-001' and item['revision']=='B':
            item['sensor_ids'] = []
    source=tmp_path/'modified.jsonl'
    source.write_text(''.join(json.dumps(item)+'\n' for item in records))
    db=tmp_path/'index.sqlite'
    build_index(source, db)
    index=DocumentationIndex(db, source)
    before=index.search(date(2022,3,1),sensor_id='SEN-006',limit=100)
    after=index.search(date(2022,10,1),sensor_id='SEN-006',limit=100)
    assert any(r['section_id']=='SB-77-001' for r in before)
    assert not any(r['section_id']=='SB-77-001' for r in after)
    source.write_text(source.read_text()+'\n')
    with pytest.raises(ValueError,match='stale'):
        DocumentationIndex(db, source)


def test_exact_manual_citation_and_unavailable_future_evidence(index):
    c={'source_type':'manual','evidence_id':'EV-1','document_id':'SB-77-001','section_id':'SB-77-001','revision':'B'}
    now=datetime(2022,10,1,tzinfo=timezone.utc)
    assert resolve(c,now,index=index)['section']['revision']=='B'
    with pytest.raises(ValueError):
        resolve(c,datetime(2022,3,1,tzinfo=timezone.utc),index=index)
    with pytest.raises(ValueError):
        resolve({**c,'document_id':'SDM-ENG-001'},now,index=index)
    with pytest.raises(ValidationError):
        resolve({'source_type':'manual','evidence_id':'x','section_id':'SB-77-001'},now,index=index)
    assert resolve({'source_type':'diagnostic_event','evidence_id':'x','event_id':'future'},now)['status']=='unavailable'
    assert resolve({'source_type':'diagnostic_rule','evidence_id':'x','rule_id':'future','rule_version':'1'},now)['status']=='unavailable'
    assert resolve({'source_type':'computational_result','evidence_id':'x','result_id':'future'},now)['status']=='unavailable'


def test_maintenance_and_telemetry_citations_obey_cutoff():
    if not (FLEET/'maintenance.parquet').exists(): pytest.skip('generated fleet not available')
    maintenance=pq.read_table(FLEET/'maintenance.parquet').to_pylist()[0]
    record_time=maintenance['timestamp']
    citation={'source_type':'maintenance','evidence_id':'EV-2','record_id':maintenance['record_id']}
    assert resolve(citation,record_time)['record']['record_id']==maintenance['record_id']
    with pytest.raises(ValueError): resolve(citation,record_time-timedelta(seconds=1))
    telemetry={'source_type':'telemetry','evidence_id':'EV-3','engine_id':'ENG-001',
        'flight_id':'AC-001-F0001','start':'2022-01-01T00:00:00Z',
        'end':'2022-01-01T00:30:00Z','sensors':['measured_T30']}
    cutoff=datetime(2022,1,1,0,30,tzinfo=timezone.utc)
    assert resolve(telemetry,cutoff)['table'].num_rows == 6
    with pytest.raises(ValueError): resolve({**telemetry,'flight_id':'AC-001-F0002'},cutoff)
    with pytest.raises(ValueError): resolve(telemetry,cutoff-timedelta(seconds=1))
    with pytest.raises(ValidationError): resolve({**telemetry,'end':'bad date'},cutoff)


def test_maintenance_narratives_only_cite_completed_flights():
    if not (FLEET/'maintenance.parquet').exists(): pytest.skip('generated fleet not available')
    with duckdb.connect() as con:
        failures=con.execute('''SELECT count(*) FROM read_parquet(?) m
          LEFT JOIN read_parquet(?) f ON m.observed_flight_id = f.flight_id
          WHERE f.flight_id IS NULL OR f.end_time > m.timestamp OR f.aircraft_id <> m.aircraft_id''',
          [str(FLEET/'maintenance.parquet'),str(FLEET/'flights.parquet')]).fetchone()[0]
        leaked=con.execute("SELECT count(*) FROM read_parquet(?) WHERE regexp_matches(reason || ' ' || findings || ' ' || action, '(^|[^A-Za-z0-9])F[0-9]{3}([^A-Za-z0-9]|$)')",[str(FLEET/'maintenance.parquet')]).fetchone()[0]
    assert failures == 0
    assert leaked == 0


def test_exact_high_resolution_window_citation():
    from simulator.access import FleetAccess
    if not (FLEET/'investigation_windows/manifest.json').exists(): pytest.skip('generated windows not available')
    cutoff=datetime(2025,1,1,tzinfo=timezone.utc)
    window=FleetAccess().investigation_windows('ENG-001',cutoff)[0]
    start=datetime.fromisoformat(window['start']).replace(tzinfo=timezone.utc)
    citation={'source_type':'telemetry','evidence_id':'EV-HR','engine_id':'ENG-001',
              'flight_id':window['flight_id'],'window_id':window['window_id'],
              'start':start.isoformat(), 'end':(start+timedelta(seconds=30)).isoformat(),
              'sensors':['measured_T30']}
    result=resolve(citation,cutoff)
    assert result['representation']=='independent_synthetic_scenario'
    assert result['table'].num_rows == 3
    with pytest.raises(ValueError): resolve({**citation, 'window_id':'WIN-ENG-002-0001-01'},cutoff)


def test_enriched_measurements_match_the_recorded_flight():
    import numpy as np
    import re
    if not (FLEET/'maintenance.parquet').exists(): pytest.skip('generated fleet not available')
    records=pq.read_table(FLEET/'maintenance.parquet').to_pylist()
    checked=0
    for record in records[::17]:
        pattern = (r'recorded flight mean for ([A-Za-z0-9_]+) was (-?[0-9.]+)' if record['related_record_id'] is None
                   else r'mean ([A-Za-z0-9_]+) was (-?[0-9.]+)')
        match=re.search(pattern,record['findings'])
        if not match:
            continue
        signal, reported=match.group(1),float(match.group(2))
        table=pq.read_table(FLEET/'telemetry'/f"{record['engine_id']}.parquet",
                            columns=['cycle',f'measured_{signal}'], filters=[('cycle','=',record['cycle'])])
        actual=np.asarray(table[f'measured_{signal}'].to_pylist(),dtype=float)
        actual=actual[np.isfinite(actual)]
        assert len(actual)>0
        assert abs(float(actual.mean()) - reported) <= 0.00051
        checked+=1
    assert checked >= 15


def test_all_high_resolution_windows_have_neutral_metadata_and_sampling():
    path=FLEET/'investigation_windows/manifest.json'
    if not path.exists(): pytest.skip('generated windows not available')
    windows=json.loads(path.read_text())['windows']
    assert len(windows)==100 and len({x['engine_id'] for x in windows})==100
    assert all(x['samples']==121 and x['sampling_interval_seconds']==10 for x in windows)
    assert all('fault_id' not in x and 'severity' not in x for x in windows)
