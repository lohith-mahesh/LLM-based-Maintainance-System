"""Validate evidence shapes and resolve evidence available in this phase."""
from datetime import datetime
import json
from pathlib import Path

import duckdb
import pyarrow.compute as pc
from jsonschema import Draft202012Validator, FormatChecker
from documentation_tools.retrieval import DocumentationIndex
from simulator.access import FleetAccess, _utc

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / 'engineering/schemas/evidence_citation.schema.json').read_text())
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


def resolve(citation, cutoff, *, index=None, fleet=None):
    VALIDATOR.validate(citation)
    kind = citation['source_type']
    if kind == 'manual':
        index = index or DocumentationIndex()
        section = index.get(citation['section_id'], cutoff, revision=citation['revision'])
        if section is None or section['document_id'] != citation['document_id']:
            raise ValueError('manual section or revision unavailable at cutoff')
        return {'status':'resolved', 'source_type':kind, 'section':section}
    if kind == 'maintenance':
        fleet = fleet or FleetAccess()
        moment = _utc(cutoff)
        with duckdb.connect() as con:
            rows = con.execute('SELECT * FROM read_parquet(?) WHERE record_id = ? AND timestamp <= ?',
                               [str(fleet.root / 'maintenance.parquet'),citation['record_id'],moment]).to_arrow_table().to_pylist()
        if len(rows) != 1:
            raise ValueError('maintenance record unavailable at cutoff')
        return {'status':'resolved', 'source_type':kind, 'record':rows[0]}
    if kind == 'telemetry':
        fleet = fleet or FleetAccess()
        start = datetime.fromisoformat(citation['start'].replace('Z','+00:00'))
        end = datetime.fromisoformat(citation['end'].replace('Z','+00:00'))
        # Only documented operational channels and their named derived fields are
        # eligible. Evaluation-only columns are never addressable as citations.
        catalogue=json.loads((ROOT/'engineering/sensors.json').read_text())['items']
        names={item['name'] for item in catalogue if item.get('normalization')}
        allowed={prefix+name for name in names for prefix in ('measured_','expected_','residual_','relative_','z_')}
        allowed.update(('op_alt','op_Mach','op_TRA','op_T2','reference_ood'))
        if not set(citation['sensors']).issubset(allowed):
            raise ValueError('telemetry citation contains an unsupported operational field')
        columns = ['flight_id','timestamp'] + citation['sensors']
        if 'window_id' in citation:
            if any(not name.startswith('measured_') for name in citation['sensors']):
                raise ValueError('scenario-window citations require measured sensor fields')
            if not _utc(start) < _utc(end) or _utc(end) > _utc(cutoff):
                raise ValueError('window bounds exceed the historical cutoff')
            table = fleet.investigation_window(citation['engine_id'], citation['window_id'], cutoff)
            if not set(columns).issubset(table.column_names):
                raise ValueError('unknown high-resolution measurement')
            end_condition = pc.less_equal(table['timestamp'], _utc(end)) if citation.get('end_inclusive', False) else pc.less(table['timestamp'], _utc(end))
            condition = pc.and_(pc.greater_equal(table['timestamp'], _utc(start)), end_condition)
            table = table.filter(condition).select(columns)
        else:
            table = fleet.telemetry(citation['engine_id'], start, end, cutoff, columns, include_end=citation.get('end_inclusive',False))
        if table.num_rows == 0 or set(table['flight_id'].to_pylist()) != {citation['flight_id']}:
            raise ValueError('telemetry window does not resolve to the cited flight')
        return {'status':'resolved', 'source_type':kind, 'table':table,
                'representation':'independent_synthetic_scenario' if 'window_id' in citation else 'historical_5min'}
    if kind in ('diagnostic_rule','diagnostic_event','incident','computational_result'):
        if kind in ('diagnostic_event','computational_result') and not citation.get('engine_id'):
            return {'status':'unavailable','source_type':kind,'reason':'An engine identifier is required for exact resolution.'}
        if kind=='computational_result' and not citation.get('event_id'):
            return {'status':'unavailable','source_type':kind,'reason':'The originating event identifier is required.'}
        from diagnostics.access import DiagnosticsAccess
        access=DiagnosticsAccess(fleet=fleet)
        if kind=='diagnostic_rule':
            rule=access.rule(citation['rule_id'],cutoff,citation['rule_version'])
            if rule is None:
                return {'status':'unavailable','source_type':kind,'reason':'Rule version is unavailable at cutoff.'}
            if citation.get('fingerprint') and citation['fingerprint'] != rule['fingerprint']:
                raise ValueError('rule fingerprint does not match')
            return {'status':'resolved','source_type':kind,'rule':rule}
        if kind=='incident':
            incident=access.incident(citation['engine_id'],citation['incident_id'],cutoff)
            if incident is None: raise ValueError('incident unavailable at cutoff')
            return {'status':'resolved','source_type':kind,'incident':incident}
        event=access.event(citation['engine_id'],citation['event_id'],cutoff)
        if event is None: raise ValueError('event unavailable at cutoff')
        if kind=='diagnostic_event': return {'status':'resolved','source_type':kind,'event':event}
        from diagnostics.evidence import computed_result
        rule=access.rule(event['rule_id'],cutoff,event['rule_version'])
        result=computed_result(event,rule)
        if result['result_id'] != citation['result_id']: raise ValueError('computed result identifier does not match inputs')
        return {'status':'resolved','source_type':kind,'result':result}
    return {'status':'unavailable','source_type':kind,'reason':'Evidence type is unavailable.'}
