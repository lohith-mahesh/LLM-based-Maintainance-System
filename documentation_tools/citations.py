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
        if any(not name.startswith('measured_') for name in citation['sensors']):
            raise ValueError('telemetry citations require measured sensor fields')
        columns = ['flight_id','timestamp'] + citation['sensors']
        if 'window_id' in citation:
            if not _utc(start) < _utc(end) or _utc(end) > _utc(cutoff):
                raise ValueError('window bounds exceed the historical cutoff')
            table = fleet.investigation_window(citation['engine_id'], citation['window_id'], cutoff)
            if not set(columns).issubset(table.column_names):
                raise ValueError('unknown high-resolution measurement')
            condition = pc.and_(pc.greater_equal(table['timestamp'], _utc(start)), pc.less(table['timestamp'], _utc(end)))
            table = table.filter(condition).select(columns)
        else:
            table = fleet.telemetry(citation['engine_id'], start, end, cutoff, columns)
        if table.num_rows == 0 or set(table['flight_id'].to_pylist()) != {citation['flight_id']}:
            raise ValueError('telemetry window does not resolve to the cited flight')
        return {'status':'resolved', 'source_type':kind, 'table':table,
                'representation':'independent_synthetic_scenario' if 'window_id' in citation else 'historical_5min'}
    return {'status':'unavailable', 'source_type':kind,
            'reason':'The requested evidence type has not been implemented in this phase.'}
