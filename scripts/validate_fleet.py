"""Validate generated fleet consistency and create internal inspection plots."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import duckdb
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from simulator.model import SYNTHETIC, fault_definitions

OUT = ROOT / 'data/processed/fleet_v1'
TRUTH = ROOT / 'evaluation/ground_truth/fleet_v1'


def main():
    start = time.monotonic()
    manifest = json.loads((OUT / 'manifest.json').read_text())
    assignments = json.loads((TRUTH / 'assignments.json').read_text())
    aircraft = json.loads((OUT / 'aircraft.json').read_text())
    engines = json.loads((OUT / 'engines.json').read_text())
    assert len(aircraft) == 50 and len(engines) == 100
    assert len({e['engine_id'] for e in engines}) == 100
    assert all(len(a['engine_ids']) == 2 for a in aircraft)
    assert len(set().union(*(set(v) for v in assignments.values()))) == 50
    assert sum(not x for x in assignments.values()) > 0
    conn = duckdb.connect()
    conn.from_parquet(str(OUT / 'telemetry/*.parquet')).create_view('telemetry')
    conn.from_parquet(str(OUT / 'flights.parquet')).create_view('flights')
    conn.from_parquet(str(OUT / 'maintenance.parquet')).create_view('maintenance')
    conn.from_parquet(str(TRUTH / 'fault_states.parquet')).create_view('truth')
    rows, distinct_engines = conn.execute('SELECT count(*), count(DISTINCT engine_id) FROM telemetry').fetchone()
    assert rows == manifest['telemetry_rows'] and distinct_engines == 100
    assert conn.execute('SELECT count(*) FROM (SELECT engine_id, flight_id, count(*) n FROM telemetry GROUP BY 1,2 HAVING n <> 24)').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM telemetry t JOIN flights f USING (flight_id) WHERE t.timestamp < f.start_time OR t.timestamp > f.end_time OR t.aircraft_id <> f.aircraft_id').fetchone()[0] == 0
    assert conn.execute('''SELECT count(*) FROM (
        SELECT flight_id, sample_in_flight, count(*) n, min(op_alt) lo, max(op_alt) hi,
               min(op_Mach) ml, max(op_Mach) mh, min(op_TRA) tl, max(op_TRA) th,
               min(op_T2) t2l, max(op_T2) t2h, min(timestamp) ts1, max(timestamp) ts2
        FROM telemetry GROUP BY 1,2 HAVING n <> 2 OR lo <> hi OR ml <> mh OR tl <> th OR t2l <> t2h OR ts1 <> ts2)''').fetchone()[0] == 0
    assert conn.execute('''SELECT count(*) FROM maintenance m JOIN flights f ON m.aircraft_id=f.aircraft_id AND m.cycle=f.cycle
        WHERE m.timestamp <= f.end_time OR m.timestamp >= f.start_time + INTERVAL '2 days' ''').fetchone()[0] == 0
    ids = {t['id'] for t in json.loads((ROOT / 'engineering/maintenance_tasks.json').read_text())['items']}
    assert {r[0] for r in conn.execute('SELECT DISTINCT task_id FROM maintenance').fetchall()} <= ids
    for name, (_, _, _, lo, hi) in SYNTHETIC.items():
        # Measured vibration may exceed physical bounds under instrument bias.
        if name == 'fan_vibration':
            continue
        assert conn.execute(f'SELECT count(*) FROM telemetry WHERE measured_{name} < ? OR measured_{name} > ?', [lo, hi]).fetchone()[0] == 0
    names = pq.read_schema(OUT / 'telemetry/ENG-001.parquet').names
    assert not {'fault_id','severity','onset_cycle','health_state','RUL'} & set(names)
    assert conn.execute('SELECT count(DISTINCT fault_id) FROM truth').fetchone()[0] == 50
    missing = conn.execute('SELECT count(*) FROM telemetry WHERE isnan(measured_T30)').fetchone()[0]
    assert missing > 0
    maintenance_outcomes = dict(conn.execute('SELECT outcome,count(*) FROM maintenance GROUP BY outcome').fetchall())
    expected_outcomes = ('inspection', 'verification_pending', 'follow_up') if 'maintenance_narrative_version' in manifest else ('successful', 'partial', 'unsuccessful', 'inspection')
    assert all(maintenance_outcomes.get(x, 0) > 0 for x in expected_outcomes)
    effects = conn.execute('''SELECT a.remaining_fraction, count(*), avg(b.severity/a.severity)
        FROM truth a JOIN truth b ON a.engine_id=b.engine_id AND a.fault_id=b.fault_id AND b.cycle=a.cycle+1
        WHERE a.cycle=a.intervention_cycle AND a.severity > 0 GROUP BY 1 ORDER BY 1''').fetchall()
    print('observed maintenance response', effects)
    assert any(fraction == 0.08 and ratio < 0.3 for fraction, _, ratio in effects)
    assert any(fraction == 1.0 and ratio >= 0.95 for fraction, _, ratio in effects)
    # Compare raw/normalized residual on healthy and degraded scenarios using hidden
    # state only inside this evaluation process.
    healthy_engines = [engine for engine, faults in assignments.items() if not faults]
    faulty_engines = [engine for engine, faults in assignments.items() if faults]
    healthy_z = conn.execute('SELECT avg(abs(z_T30)) FROM telemetry WHERE engine_id IN (SELECT unnest(?))', [healthy_engines]).fetchone()[0]
    fault_z = conn.execute('SELECT avg(abs(z_T30)) FROM telemetry t JOIN truth h ON t.engine_id=h.engine_id AND t.cycle=h.cycle WHERE h.fault_id IN (\'F008\',\'F010\',\'F045\') AND h.severity > 0.3').fetchone()[0]
    assert fault_z is not None and fault_z > healthy_z
    timings = []
    for _ in range(5):
        tick = time.monotonic()
        conn.execute('SELECT timestamp, measured_T30 FROM read_parquet(?) WHERE timestamp >= ? AND timestamp < ?',
                     [str(OUT / 'telemetry/ENG-001.parquet'), '2022-01-01', '2022-01-04']).fetchall()
        timings.append((time.monotonic() - tick) * 1000)
    # Only evaluation artifacts contain the scenario labels and selection.
    chosen = {'healthy':healthy_engines[0], 'concurrent':max(assignments, key=lambda x:len(assignments[x]))}
    chosen['instrument'] = next(e for e, faults in assignments.items() if 'F045' in faults)
    chosen['oil_cascade'] = next(e for e, faults in assignments.items() if 'F028' in faults)
    chosen['isolated'] = next(e for e, faults in assignments.items() if len(faults) == 1)
    restoration_engine, restoration_fault, restoration_cycle = conn.execute(
        'SELECT engine_id, fault_id, intervention_cycle FROM truth WHERE remaining_fraction = 0.08 ORDER BY engine_id, fault_id LIMIT 1').fetchone()
    chosen['restoration'] = restoration_engine
    definitions = {item['id']: item for item in fault_definitions()}
    for label, engine in chosen.items():
        if label == 'restoration':
            signal_names = list(definitions[restoration_fault]['effects'])
            plotted = [f'measured_{name}' for name in signal_names[:2]]
            plotted += [name for name in ('measured_oil_pressure','measured_core_vibration') if name not in plotted]
            plotted = plotted[:3]
        elif label == 'isolated':
            signal_names = list(definitions[assignments[engine][0]]['effects'])
            plotted = [f'measured_{name}' for name in signal_names[:2]]
            plotted += [name for name in ('measured_oil_pressure','measured_core_vibration') if name not in plotted]
            plotted = plotted[:3]
        else:
            plotted = ['z_T30', 'measured_oil_pressure', 'measured_core_vibration']
        table = pq.read_table(OUT / 'telemetry' / f'{engine}.parquet', columns=['cycle'] + plotted)
        series = table.to_pydict()
        cycles = np.asarray(series['cycle'])
        fig, axes = plt.subplots(3, 1, figsize=(9, 6), sharex=True, constrained_layout=True)
        for ax, name in zip(axes, plotted):
            values = np.asarray(series[name], dtype=float).reshape(-1, 24)
            ax.plot(cycles[::24], np.nanmean(values, axis=1), lw=0.8)
            if label == 'restoration':
                ax.axvline(restoration_cycle, color='tab:red', linestyle='--', linewidth=0.8)
            ax.set_ylabel(name)
        axes[-1].set_xlabel('Synthetic flight cycle')
        fig.suptitle(f'Internal evaluation scenario: {label} ({engine})')
        fig.savefig(TRUTH / f'{label}.png', dpi=120)
        plt.close(fig)
    def size(path):
        return sum((Path(parent) / name).stat().st_size for parent, _, files in os.walk(path) for name in files)
    previous = Path('/tmp/fleet_v1_previous_final')
    reproducible = None
    if previous.exists() and json.loads((previous / 'manifest.json').read_text()).get('maintenance_narrative_version') == manifest.get('maintenance_narrative_version'):
        paths = [Path('flights.parquet'), Path('maintenance.parquet'), Path('aircraft.json'), Path('engines.json'), Path('reference_model.json')]
        paths.extend(p.relative_to(OUT) for p in sorted((OUT / 'telemetry').glob('*.parquet')))
        reproducible = all(hashlib.sha256((previous / p).read_bytes()).digest() ==
                           hashlib.sha256((OUT / p).read_bytes()).digest() for p in paths)
        assert reproducible
    result = {'fleet':{'aircraft':len(aircraft),'engines':len(engines),'healthy_engines':len(healthy_engines),
                       'fault_assigned_engines':len(faulty_engines),'max_assigned_faults':max(map(len,assignments.values())),
                       'flights':manifest['flights'],'telemetry_rows':rows,'maintenance_records':manifest['maintenance_records']},
              'fault_coverage':50,'maintenance_outcomes':maintenance_outcomes,
              'maintenance_effects':effects,'missing_t30_rows':missing,
              'mean_abs_z_t30_healthy':healthy_z,'mean_abs_z_t30_selected_faults':fault_z,
              'operational_bytes':size(OUT),'evaluation_bytes':size(TRUTH),
              'window_query_ms':timings,'selected_scenarios':chosen,
              'operational_artifacts_reproducible':reproducible,'validation_seconds':round(time.monotonic()-start,3)}
    (TRUTH / 'validation.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
