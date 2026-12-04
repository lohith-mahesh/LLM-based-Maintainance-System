"""Bounded read-only access to operational fleet data."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import duckdb
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1] / 'data/processed/fleet_v1'
ENGINE_PATTERN = re.compile(r'^ENG-(?:00[1-9]|0[1-9][0-9]|100)$')
AIRCRAFT_PATTERN = re.compile(r'^AC-(?:00[1-9]|0[1-4][0-9]|050)$')


def _utc(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('timestamp must be timezone-aware')
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class FleetAccess:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        manifest = self.root / 'manifest.json'
        if manifest.exists() and json.loads(manifest.read_text()).get('maintenance_narrative_version') == 'pending':
            raise RuntimeError('maintenance enrichment is incomplete')
        self.aircraft = json.loads((self.root / 'aircraft.json').read_text())
        self.engines = json.loads((self.root / 'engines.json').read_text())

    def aircraft_lookup(self, aircraft_id):
        if not AIRCRAFT_PATTERN.fullmatch(aircraft_id):
            raise ValueError('invalid aircraft ID')
        return next((x for x in self.aircraft if x['aircraft_id'] == aircraft_id), None)

    def engine_lookup(self, engine_id):
        if not ENGINE_PATTERN.fullmatch(engine_id):
            raise ValueError('invalid engine ID')
        return next((x for x in self.engines if x['engine_id'] == engine_id), None)

    def engine_context_at(self, engine_id, cutoff):
        """Return baseline metadata and completed represented cycles as of cutoff.

        Age advances in elapsed tropical years from the first represented flight.
        The baseline is undefined before that flight in the synthetic timeline.
        """
        engine = self.engine_lookup(engine_id)
        if engine is None:
            raise ValueError('engine not found')
        moment = _utc(cutoff)
        with duckdb.connect() as con:
            first, completed = con.execute(
                "SELECT timezone('UTC', min(start_time)), count(*) FILTER (WHERE end_time <= ?) FROM read_parquet(?) WHERE aircraft_id = ?",
                [moment, str(self.root / 'flights.parquet'), engine['aircraft_id']]).fetchone()
        if first is None:
            raise ValueError('no represented flights for aircraft')
        first = first.replace(tzinfo=None)
        if moment < first:
            raise ValueError('engine baseline is not defined before the first represented flight')
        age = engine['age_years'] + (moment - first).total_seconds() / (365.2425 * 86400)
        return {'engine_id': engine_id, 'aircraft_id': engine['aircraft_id'],
                'cutoff_utc': moment.replace(tzinfo=timezone.utc).isoformat(),
                'baseline_date_utc': first.replace(tzinfo=timezone.utc).isoformat(),
                'baseline_age_years': engine['age_years'],
                'baseline_accumulated_cycles': engine['accumulated_cycles'],
                'represented_completed_cycles': completed,
                'accumulated_cycles_at_cutoff': engine['accumulated_cycles'] + completed,
                'age_years_at_cutoff': age}

    def flights(self, aircraft_id, cutoff):
        if self.aircraft_lookup(aircraft_id) is None:
            raise ValueError('aircraft not found')
        cutoff = _utc(cutoff)
        with duckdb.connect() as con:
            return con.execute('SELECT * FROM read_parquet(?) WHERE aircraft_id = ? AND end_time <= ? ORDER BY start_time',
                               [str(self.root / 'flights.parquet'), aircraft_id, cutoff]).to_arrow_table()

    def maintenance(self, engine_id, cutoff):
        if self.engine_lookup(engine_id) is None:
            raise ValueError('engine not found')
        cutoff = _utc(cutoff)
        with duckdb.connect() as con:
            return con.execute('SELECT * FROM read_parquet(?) WHERE engine_id = ? AND timestamp <= ? ORDER BY timestamp',
                               [str(self.root / 'maintenance.parquet'), engine_id, cutoff]).to_arrow_table()

    def telemetry(self, engine_id, start, end, cutoff, columns, *, include_end=False):
        if self.engine_lookup(engine_id) is None:
            raise ValueError('engine not found')
        start, end, cutoff = _utc(start), _utc(end), _utc(cutoff)
        if not start < end or end - start > timedelta(days=31) or end > cutoff:
            raise ValueError('window must be positive, at most 31 days, and end at or before cutoff')
        path = self.root / 'telemetry' / f'{engine_id}.parquet'
        allowed = set(pq.read_schema(path).names)
        if not columns or len(columns) > 50 or not set(columns).issubset(allowed):
            raise ValueError('unknown columns or too many columns')
        selected = ', '.join('"' + col.replace('"', '""') + '"' for col in columns)
        if not isinstance(include_end, bool):
            raise ValueError('include_end must be boolean')
        end_operator = '<=' if include_end else '<'
        with duckdb.connect() as con:
            return con.execute(f'SELECT {selected} FROM read_parquet(?) WHERE timestamp >= ? AND timestamp {end_operator} ? ORDER BY timestamp LIMIT 20000',
                               [str(path), start, end]).to_arrow_table()

    def fleet_reference(self, sensor, start, end, cutoff, demand_min, demand_max):
        start, end, cutoff = _utc(start), _utc(end), _utc(cutoff)
        if not start < end or end > cutoff or end - start > timedelta(days=31):
            raise ValueError('reference window must be positive, at most 31 days, and end at or before cutoff')
        if not demand_min < demand_max:
            raise ValueError('invalid demand range')
        first_engine = self.engines[0]['engine_id']
        allowed = set(pq.read_schema(self.root / 'telemetry' / f'{first_engine}.parquet').names)
        if sensor not in allowed or not sensor.startswith('measured_'):
            raise ValueError('unknown measured sensor')
        name = '"' + sensor.replace('"', '""') + '"'
        sql = (f'SELECT count({name}) AS samples, avg({name}) AS mean, '
               f'stddev_samp({name}) AS standard_deviation '
               f'FROM read_parquet(?) WHERE timestamp >= ? AND timestamp < ? '
               f'AND op_TRA >= ? AND op_TRA <= ? AND isfinite({name})')
        with duckdb.connect() as con:
            return con.execute(sql, [str(self.root / 'telemetry' / '*.parquet'), start, end,
                                     demand_min, demand_max]).to_arrow_table()

    def investigation_windows(self, engine_id, cutoff):
        """List completed synthetic resimulation windows visible by cutoff."""
        if self.engine_lookup(engine_id) is None:
            raise ValueError('engine not found')
        moment = _utc(cutoff)
        manifest_path = self.root / 'investigation_windows' / 'manifest.json'
        if not manifest_path.exists():
            return []
        windows = json.loads(manifest_path.read_text())['windows']
        return [window for window in windows if window['engine_id'] == engine_id
                and _utc(datetime.fromisoformat(window['end'])) <= moment]

    def investigation_window(self, engine_id, window_id, cutoff):
        """Retrieve one exact visible window; data are simulated, not observed history."""
        visible = self.investigation_windows(engine_id, cutoff)
        if window_id not in {window['window_id'] for window in visible}:
            raise ValueError('window not available at cutoff')
        path = self.root / 'investigation_windows' / f'{engine_id}.parquet'
        with duckdb.connect() as con:
            return con.execute('SELECT * FROM read_parquet(?) WHERE window_id = ? ORDER BY timestamp',
                               [str(path), window_id]).to_arrow_table()

    def diagnostics(self):
        """Open the generated operational diagnostic interface."""
        from diagnostics.access import DiagnosticsAccess
        return DiagnosticsAccess(fleet=self)
