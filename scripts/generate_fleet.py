"""Generate a bounded, N-CMAPSS-informed synthetic fleet.

Each aircraft's two engines share sampled operating profiles and timestamps.
The model is synthetic and intended solely for engineering demonstration.
"""
import json
try:
    import resource
except ImportError:  # Windows has no resource module.
    resource = None
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from simulator.model import SYNTHETIC, fault_definitions, physical_response, observe, severity_curve
from fleet_inventory import inventory
from normalization_experiment import design

RAW = ROOT / 'data/raw/N-CMAPSS_DS02-006.h5'
OUT = ROOT / 'data/processed/fleet_v1'
TRUTH = ROOT / 'evaluation/ground_truth/fleet_v1'
SEED = 20261203
SAMPLES = 24


def reference_profiles():
    """Resample per-cycle native operating records, never copy NASA health labels."""
    profiles = []
    with h5py.File(RAW, 'r') as hdf:
        for split in ('dev', 'test'):
            aux = hdf[f'A_{split}'][::100]
            operations = hdf[f'W_{split}'][::100]
            keys = np.unique(aux[:, :2], axis=0)
            for unit, cycle in keys:
                values = operations[(aux[:, 0] == unit) & (aux[:, 1] == cycle)]
                if len(values) < 2:
                    continue
                source = np.linspace(0., 1., len(values))
                dest = np.linspace(0., 1., SAMPLES)
                profiles.append(np.column_stack([np.interp(dest, source, values[:, i]) for i in range(4)]))
    if not profiles:
        raise ValueError('No usable native operating profiles')
    return np.asarray(profiles)


def reference_model():
    from normalization_experiment import experiment
    report = experiment()
    model = report['models']['2']
    converted = {key: np.asarray(model[key]) for key in ('mean', 'scale', 'coefficients', 'minimum', 'maximum')}
    converted['sigma'] = np.maximum(np.asarray(model['reference_residual_std']), 1e-6)
    return converted, report['measured_variables'], report['operating_variables']


def save_table(path, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(columns), path, compression='zstd')


def ar_noise(rng, rows, dimensions):
    noise = rng.normal(0., 1., (rows, dimensions))
    for i in range(1, rows):
        noise[i] = 0.75 * noise[i - 1] + 0.6614378 * noise[i]
    return noise


def main():
    if OUT.exists() or TRUTH.exists():
        raise FileExistsError('fleet_v1 output already exists; move it aside before regenerating')
    started = time.monotonic()
    rng = np.random.default_rng(SEED)
    profiles = reference_profiles()
    reference, native, operations = reference_model()
    definitions = fault_definitions()
    aircraft, engines = inventory()
    by_engine = {item['engine_id']: item for item in engines}
    # Randomizing fault placement makes identifiers independent of health category.
    engine_order = list(rng.permutation([item['engine_id'] for item in engines]))
    assignments = {engine: [] for engine in engine_order}
    for i, fault in enumerate(definitions):
        assignments[engine_order[i]].append(fault)
    for i in range(50, 88):
        assignments[engine_order[i]].append(definitions[(i * 13) % 50])
    for i in range(8):
        for offset in (7, 19, 31):
            fault = definitions[(i * 5 + offset) % 50]
            if fault not in assignments[engine_order[i]]:
                assignments[engine_order[i]].append(fault)
    OUT.mkdir(parents=True)
    TRUTH.mkdir(parents=True)
    flights, maintenance, hidden = [], [], []
    epoch = datetime(2022, 1, 1, tzinfo=timezone.utc)
    for aircraft_index, craft in enumerate(aircraft):
        engine_ids = craft['engine_ids']
        max_history = min(by_engine[e]['accumulated_cycles'] for e in engine_ids)
        cycles = int(rng.integers(100, min(221, max_history + 1)))
        # A two-day cadence and five-minute sample spacing are synthetic.
        starts = [epoch + timedelta(days=aircraft_index % 20 + 2 * c) for c in range(cycles)]
        stamps = np.array([np.datetime64(t.replace(tzinfo=None), 'us') + np.timedelta64(5 * j, 'm')
                           for t in starts for j in range(SAMPLES)])
        selections = rng.integers(0, len(profiles), size=cycles)
        operating = profiles[selections].reshape(-1, 4).copy()
        load = np.clip((operating[:, 2] - 23.55) / (87.63 - 23.55), 0., 1.)
        cycle_numbers = np.repeat(np.arange(1, cycles + 1), SAMPLES)
        flight_ids = [f"{craft['aircraft_id']}-F{c:04d}" for c in range(1, cycles + 1)]
        for i, (start, flight_id) in enumerate(zip(starts, flight_ids)):
            flights.append({'schema_version':'1.0', 'flight_id':flight_id, 'aircraft_id':craft['aircraft_id'],
                            'cycle':i + 1, 'start_time':start, 'end_time':start + timedelta(minutes=115),
                            'sampling_interval_seconds':300, 'provenance':'synthetic_timing_native_operating_profile'})
        standardized = (operating - reference['mean']) / reference['scale']
        expected = design(standardized, 2) @ reference['coefficients']
        ood = np.any((operating < reference['minimum']) | (operating > reference['maximum']), axis=1)
        for engine_id in engine_ids:
            engine_rng = np.random.default_rng(int(rng.integers(0, 2**32)))
            sample_count = len(operating)
            noise = ar_noise(engine_rng, sample_count, len(native))
            offset = engine_rng.normal(0., 0.3, len(native))
            measured_baseline = expected + (0.35 * noise + offset) * reference['sigma']
            base = {name: measured_baseline[:, i] for i, name in enumerate(native)}
            for name, (_, intercept, slope, _, _) in SYNTHETIC.items():
                base[name] = intercept + slope * load + engine_rng.normal(0., 0.01, sample_count)
            severity_map = {}
            for fault in assignments[engine_id]:
                onset = int(engine_rng.integers(max(5, cycles // 8), max(6, cycles // 2)))
                strength = float(engine_rng.uniform(0.45, 0.95))
                intervention = None
                if engine_rng.random() < 0.72:
                    event_cycle = min(cycles - 8, max(onset + 10, int(cycles * 0.70)))
                    outcome = engine_rng.choice(['successful', 'partial', 'unsuccessful'], p=[0.5, 0.25, 0.25])
                    remaining = {'successful':0.08, 'partial':0.5, 'unsuccessful':1.0}[outcome]
                    intervention = (event_cycle, remaining)
                    maintenance.append({'schema_version':'1.0', 'record_id':f'MR-{len(maintenance)+1:06d}',
                        'aircraft_id':craft['aircraft_id'], 'engine_id':engine_id, 'cycle':event_cycle,
                        'timestamp':starts[event_cycle - 1] + timedelta(hours=4),
                        'component_id':fault['component_id'], 'task_id':fault['task_id'],
                        'reason':'Abnormal trend under review',
                        'findings':'Inspection identified an indication requiring follow-up.',
                        'action':'Inspect and restore the affected assembly.',
                        'outcome':outcome, 'status':'closed' if outcome == 'successful' else 'follow_up',
                        'provenance':'synthetic'})
                cycle_severity = severity_curve(np.arange(1, cycles + 1), onset, fault['mode'], strength, intervention)
                severity_map[fault['id']] = np.repeat(cycle_severity, SAMPLES)
                for c, value in enumerate(cycle_severity, 1):
                    if value > 0:
                        hidden.append({'engine_id':engine_id, 'cycle':c, 'fault_id':fault['id'],
                                       'severity':float(value), 'onset_cycle':onset,
                                       'intervention_cycle':intervention[0] if intervention else None,
                                       'remaining_fraction':intervention[1] if intervention else None})
            scales = {name: float(reference['sigma'][i]) for i, name in enumerate(native)}
            physical, lagged = physical_response(base, severity_map, definitions, scales, load)
            measured = observe(physical, severity_map, scales)
            columns = {'schema_version': np.repeat('1.0', sample_count),
                       'engine_id':np.repeat(engine_id, sample_count), 'aircraft_id':np.repeat(craft['aircraft_id'], sample_count),
                       'flight_id':np.repeat(flight_ids, SAMPLES), 'cycle':cycle_numbers,
                       'timestamp':stamps, 'sample_in_flight':np.tile(np.arange(SAMPLES), cycles),
                       'reference_version':np.repeat('ncm-healthy-1', sample_count), 'reference_ood':ood}
            for i, name in enumerate(operations):
                columns[f'op_{name}'] = operating[:, i].astype('float32')
            for i, name in enumerate(native):
                observed = measured[name]
                residual = observed - expected[:, i]
                columns[f'measured_{name}'] = observed.astype('float32')
                columns[f'expected_{name}'] = expected[:, i].astype('float32')
                columns[f'residual_{name}'] = residual.astype('float32')
                columns[f'z_{name}'] = (residual / reference['sigma'][i]).astype('float32')
                columns[f'relative_{name}'] = np.divide(100 * residual, np.abs(expected[:, i]),
                    out=np.full(sample_count, np.nan), where=np.abs(expected[:, i]) > 1e-6).astype('float32')
            for name, (_, intercept, slope, minimum, maximum) in SYNTHETIC.items():
                nominal = np.clip(intercept + slope * load, minimum, maximum)
                residual = measured[name] - nominal
                sigma = max((maximum - minimum) * 0.015, 0.01)
                columns[f'measured_{name}'] = measured[name].astype('float32')
                columns[f'expected_{name}'] = nominal.astype('float32')
                columns[f'residual_{name}'] = residual.astype('float32')
                columns[f'z_{name}'] = (residual / sigma).astype('float32')
                columns[f'relative_{name}'] = np.divide(100 * residual, np.abs(nominal),
                    out=np.full(sample_count, np.nan), where=np.abs(nominal) > 1e-6).astype('float32')
            columns['quality_T30_missing'] = ~np.isfinite(measured['T30'])
            save_table(OUT / 'telemetry' / f'{engine_id}.parquet', columns)
            # Separate evaluation-only causal secondary state.
            save_table(TRUTH / 'secondary' / f'{engine_id}.parquet', {
                'engine_id':np.repeat(engine_id, sample_count), 'timestamp':stamps,
                'oil_loss_lag':lagged.astype('float32')})
            maintenance.append({'schema_version':'1.0', 'record_id':f'MR-{len(maintenance)+1:06d}',
                'aircraft_id':craft['aircraft_id'], 'engine_id':engine_id, 'cycle':1,
                'timestamp':starts[0] + timedelta(hours=4), 'component_id':'CMP-001', 'task_id':'TASK-001',
                'reason':'Scheduled inspection', 'findings':'No specific abnormality recorded.',
                'action':'Inspect the assembly.', 'outcome':'inspection', 'status':'closed', 'provenance':'synthetic'})
    save_table(OUT / 'flights.parquet', pa.Table.from_pylist(flights).to_pydict())
    save_table(OUT / 'maintenance.parquet', pa.Table.from_pylist(maintenance).to_pydict())
    save_table(TRUTH / 'fault_states.parquet', pa.Table.from_pylist(hidden).to_pydict())
    (OUT / 'aircraft.json').write_text(json.dumps(aircraft, indent=2) + '\n')
    (OUT / 'engines.json').write_text(json.dumps(engines, indent=2) + '\n')
    (TRUTH / 'assignments.json').write_text(json.dumps({k:[f['id'] for f in v] for k,v in assignments.items()}, indent=2) + '\n')
    manifest = {'schema_version':'1.0','seed':SEED,'reference_model':'ncm-healthy-1',
                'synthetic_time_origin':'2022-01-01T00:00:00Z','sample_interval_seconds':300,
                'native_operating_profiles':len(profiles),'aircraft':len(aircraft),'engines':len(engines),
                'flights':len(flights),'telemetry_rows':len(flights)*SAMPLES*2,
                'maintenance_records':len(maintenance),'maintenance_narrative_version':'pending', 'generation_seconds':round(time.monotonic()-started,2),
                'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else None}
    reference_record = {key: value.tolist() for key, value in reference.items()}
    reference_record.update({'version':'ncm-healthy-1', 'available_from':'2021-12-31T00:00:00Z',
        'availability_note':'Synthetic scenario assumption; reference fitted offline using external NASA development units.',
        'native_channels':native, 'operating_channels':operations})
    (OUT / 'reference_model.json').write_text(json.dumps(reference_record, indent=2) + '\n')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    from enrich_maintenance import main as enrich_maintenance
    enrich_maintenance()
    print((OUT / 'manifest.json').read_text())


if __name__ == '__main__':
    main()
