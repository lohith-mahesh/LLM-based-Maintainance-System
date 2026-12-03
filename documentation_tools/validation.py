"""Check corpus integrity, coverage, references, chronology and retrieval."""
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, FormatChecker
from documentation_tools.retrieval import DocumentationIndex, SOURCE

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'documentation'


def read(path): return json.loads((ROOT / path).read_text())


def validate(index=None):
    source = SOURCE.read_bytes()
    records = [json.loads(line) for line in source.decode().splitlines() if line]
    manifest = read('documentation/manifest.json')
    Draft202012Validator(read('engineering/schemas/document_manifest.schema.json'), format_checker=FormatChecker()).validate(manifest)
    section_schema = read('engineering/schemas/manual_section.schema.json')
    validator = Draft202012Validator(section_schema, format_checker=FormatChecker())
    systems = read('engineering/components.json')['systems']
    sensors = read('engineering/sensors.json')['items']
    tasks = read('engineering/maintenance_tasks.json')['items']
    faults = read('engineering/fault_models.json')['items']
    edges = read('engineering/causal_relationships.json')['items']
    intervals = read('documentation/maintenance_intervals.json')['intervals']
    sources = read('documentation/sources.json')['sources']
    valid = {'component_ids':{c['id'] for x in systems for c in x['components']},
             'subsystem_ids':{x['id'] for x in systems}, 'sensor_ids':{x['id'] for x in sensors},
             'fault_ids':{x['id'] for x in faults}, 'task_ids':{x['id'] for x in tasks},
             'related_section_ids':{x['section_id'] for x in records}, 'source_ids':{x['id'] for x in sources}}
    assert hashlib.sha256(source).hexdigest() == manifest['sections_sha256']
    assert len(records) == manifest['section_revisions']
    assert len({x['document_id'] for x in records}) == manifest['document_count']
    assert len({(x['section_id'],x['revision']) for x in records}) == len(records)
    by_id = defaultdict(list)
    for item in records:
        validator.validate(item)
        for key, allowed in valid.items():
            assert set(item[key]) <= allowed, (item['section_id'], key, set(item[key]) - allowed)
        assert item['issue_date'] <= item['effective_date']
        path = (DOC / item['path']).resolve()
        assert path.is_relative_to(DOC.resolve())
        content = path.read_text()
        assert content == item['content']
        assert hashlib.sha256(content.encode()).hexdigest() == item['sha256']
        assert 'Unsuitable for real aircraft maintenance' in content
        assert not re.search(r'(?<![A-Z0-9-])(?:ENG|AC)-\d{3}(?!\d)', content)
        assert 'remaining useful life is' not in content.lower()
        by_id[item['section_id']].append(item)
    listed={(item['section_id'], item['revision'], item['path'], item['sha256'])
            for entries in manifest['documents'].values() for item in entries}
    assert listed == {(r['section_id'],r['revision'],r['path'],r['sha256']) for r in records}
    for sid, versions in by_id.items():
        versions.sort(key=lambda x:(x['effective_date'],x['revision']))
        assert len({x['effective_date'] for x in versions}) == len(versions), sid
        for old,new in zip(versions,versions[1:]):
            assert old['superseded_by'] == new['revision'] and old['status'] == 'superseded'
        assert versions[-1]['status'] == 'active' and versions[-1]['superseded_by'] is None
    fim=[r for r in records if r['family']=='FIM']
    isr=[r for r in records if r['family']=='ISR']
    emm=[r for r in records if r['family']=='EMM']
    assert set.union(*(set(x['fault_ids']) for x in fim)) == valid['fault_ids']
    assert set.union(*(set(x['sensor_ids']) for x in isr)) == valid['sensor_ids']
    for sensor in sensors:
        matching = [record for record in isr if sensor['id'] in record['sensor_ids']]
        assert len(matching) == 1
        assert sensor['name'] in matching[0]['sensor_names']
        assert sensor['units'] in matching[0]['content']
        assert sensor['provenance'] in matching[0]['content']
        assert sensor['noise'] in matching[0]['content']
    assert set.union(*(set(x['task_ids']) for x in emm)) == valid['task_ids']
    assert all(all(task in record['content'] for task in record['task_ids']) for record in emm)
    assert set.union(*(set(x['component_ids']) for x in records)) == valid['component_ids']
    assert set.union(*(set(x['subsystem_ids']) for x in records)) == valid['subsystem_ids']
    fault_names = {fault['id']:fault['name'] for fault in faults}
    covered_edges = 0
    direct_edges = 0
    for edge in edges:
        if 'source_fault' not in edge:
            continue
        direct_edges += 1
        matches = [r for r in fim if r['title'] == f"Investigating {edge['target']} abnormalities"
                   and edge['source_fault'] in r['fault_ids'] and edge['target'] in r['sensor_names']]
        assert matches and fault_names[edge['source_fault']] in matches[0]['content'], edge
        direction = 'increase' if edge['coefficient'] > 0 else 'decrease'
        table_row = next(line for line in matches[0]['content'].splitlines() if line.startswith('| ' + fault_names[edge['source_fault']] + ' |'))
        assert '| ' + direction + ' |' in table_row, edge
        covered_edges += 1
    assert covered_edges == direct_edges
    cascade=by_id['FIM-72-103'][0]
    assert {'oil_supply','bearing_temperature','core_vibration'} <= set(cascade['sensor_names'])
    assert 'three-sample' in cascade['content']
    interval_validator=Draft202012Validator(read('engineering/schemas/maintenance_interval.schema.json'))
    task_components = {item['id']:item['component_id'] for item in tasks}
    assert len({(item['component_id'], item['condition']) for item in intervals}) == len(intervals)
    for interval in intervals:
        interval_validator.validate(interval)
        assert interval['required_observations'] and interval['exclusions']
        assert task_components[interval['task_id']] == interval['component_id']
        assert interval['component_id'] in valid['component_ids'] and interval['task_id'] in valid['task_ids']
        source_section=next(x for x in by_id[interval['section_id']] if x['revision']==interval['revision'])
        assert interval['id'] in source_section['content'] and interval['condition'] in source_section['content']
        assert str(interval['value']) in source_section['content']
        assert interval['task_id'] in source_section['task_ids']
    assert len({x['id'] for x in intervals}) == len(intervals)
    index=index or DocumentationIndex()
    for section_id, versions in by_id.items():
        latest = index.get(section_id, date(2023, 1, 1))
        assert latest is not None and latest['revision'] == versions[-1]['revision']
        assert latest['sha256'] == versions[-1]['sha256']
    assert index.get('SB-77-001',date(2022,3,1))['revision']=='A'
    assert index.get('SB-77-001',date(2022,10,1))['revision']=='B'
    assert index.get('SB-77-001',date(2022,3,1),revision='B') is None
    assert index.get('DER-77-003',date(2022,3,1))['revision']=='A'
    assert index.get('DER-77-003',date(2022,10,1))['revision']=='B'
    assert index.get('FIM-77-024',date(2023,1,1),engine_model='unknown') is None
    cases = {'oil pressure':'FIM-77-024', 'gas path temperature':'EPR-72-001',
             'compressor deterioration':'FIM-77-009', 'turbine deterioration':'FIM-77-006',
             'mechanical vibration':'FIM-77-019','instrumentation drift':'FIM-77-007',
             'sensor dropout':'FIM-77-101','concurrent abnormalities':'FIM-72-103',
             'recurring maintenance':'SB-79-003','ambiguous symptom':'FIM-72-103'}
    retrieval = {}
    for query, expected in cases.items():
        matches = index.search(date(2023,1,1),query,limit=5)
        assert expected in {m['section_id'] for m in matches}, (query, expected)
        retrieval[query] = [m['section_id'] for m in matches[:3]]
    oil=index.get('FIM-77-024',date(2023,1,1))
    assert len(oil['fault_ids']) >= 3 and len(oil['task_ids']) >= 3
    assert index.related('FIM-77-024',date(2023,1,1))
    family_counts = dict(Counter(r['family'] for r in records))
    word_count = sum(len(re.findall(r"\b[\w'-]+\b", r['content'])) for r in records)
    return {'documents':manifest['document_count'],'section_revisions':len(records),'unique_sections':len(by_id),
            'words':word_count,'families':family_counts,'faults_covered':len(valid['fault_ids']),
            'components_covered':len(valid['component_ids']),'subsystems_covered':len(valid['subsystem_ids']),
            'sensors_covered':len(valid['sensor_ids']),'tasks_covered':len(valid['task_ids']),
            'direct_causal_edges_covered':covered_edges,'delayed_causal_edges_covered':len(edges)-direct_edges,
            'intervals':len(intervals),'bulletins':len({x['document_id'] for x in records if x['family']=='SB'}),
            'revision_scenarios':sum(len(x)>1 for x in by_id.values()),'retrieval':retrieval}
