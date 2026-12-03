"""Create independent, short synthetic scenarios from the frozen cycle state.

The operating profile is interpolated to 10 s, but every measurement is newly
calculated with the existing simulator and independent noise. These are
counterfactual model runs, not recovered historical measurements.
"""
from datetime import timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from simulator.model import SYNTHETIC, fault_definitions, physical_response, observe
from normalization_experiment import design

FLEET = ROOT / 'data/processed/fleet_v1'
TRUTH = ROOT / 'evaluation/ground_truth/fleet_v1/fault_states.parquet'
OUT = FLEET / 'investigation_windows'


def main():
    if OUT.exists():
        raise FileExistsError('investigation_windows already exists; move it aside before regeneration')
    metadata = json.loads((FLEET / 'reference_model.json').read_text())
    ref = {key: np.asarray(metadata[key]) for key in ('mean','scale','coefficients','sigma')}
    native = metadata['native_channels']
    ops = metadata['operating_channels']
    faults = fault_definitions()
    hidden = pq.read_table(TRUTH).to_pylist()
    state_by_cycle = {}
    for item in hidden:
        state_by_cycle.setdefault((item['engine_id'], item['cycle']), {})[item['fault_id']] = item['severity']
    engines = json.loads((FLEET / 'engines.json').read_text())
    OUT.mkdir(parents=True)
    inventory = []
    for engine in engines:
        engine_id = engine['engine_id']
        file = FLEET / 'telemetry' / f'{engine_id}.parquet'
        names = ['flight_id', 'cycle', 'timestamp', 'sample_in_flight'] + [f'op_{x}' for x in ops]
        data = pq.read_table(file, columns=names).to_pydict()
        maximum = max(data['cycle'])
        chosen = max(1, int(maximum * 0.65))
        indices = [i for i, cycle in enumerate(data['cycle']) if cycle == chosen]
        flight_id = data['flight_id'][indices[0]]
        start = data['timestamp'][indices[0]] + timedelta(minutes=30)
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        # 20 minutes sampled every 10 seconds. Inputs use the existing profile,
        # and physical/measurement outputs are recomputed at the new cadence.
        coarse_time = np.arange(24) * 300
        seconds = np.arange(121) * 10 + 1800
        operating = np.column_stack([np.interp(seconds, coarse_time,
                    np.asarray(data[f'op_{name}'])[indices]) for name in ops])
        load = np.clip((operating[:, 2] - 23.55) / (87.63 - 23.55), 0., 1.)
        expected = design((operating - ref['mean']) / ref['scale'], 2) @ ref['coefficients']
        seed = int.from_bytes(hashlib.sha256((engine_id + flight_id).encode()).digest()[:8], 'big')
        rng = np.random.default_rng(seed)
        innovations = rng.normal(size=(len(seconds), len(native)))
        for i in range(1, len(seconds)):
            innovations[i] = 0.90 * innovations[i-1] + 0.4358899 * innovations[i]
        baseline = expected + innovations * ref['sigma'] * 0.35
        base = {name:baseline[:, i] for i, name in enumerate(native)}
        for name, (_, intercept, slope, _, _) in SYNTHETIC.items():
            base[name] = intercept + slope * load + rng.normal(0, 0.01, len(seconds))
        # Provide ten minutes of steady prehistory so the original 0/5/10-minute
        # causal taps remain at those times when the sampling cadence is 10 s.
        padding = 60
        padded = {key:np.r_[np.repeat(value[0], padding), value] for key,value in base.items()}
        severity = {fid:np.full(len(seconds) + padding, value)
                    for fid,value in state_by_cycle.get((engine_id, chosen), {}).items()}
        scales = dict(zip(native, ref['sigma']))
        physical, _ = physical_response(padded, severity, faults, scales, np.r_[np.repeat(load[0], padding), load], lag_step=30)
        sampled = observe(physical, severity, scales, dropout_period=24, dropout_width=3)
        window_id = f'WIN-{engine_id}-{chosen:04d}-01'
        times = np.array([np.datetime64((start + timedelta(seconds=int(s))).replace(tzinfo=None), 'us') for s in np.arange(121)*10])
        columns = {'schema_version':np.repeat('1.0', len(seconds)), 'window_id':np.repeat(window_id, len(seconds)), 'engine_id':np.repeat(engine_id,len(seconds)),
                   'flight_id':np.repeat(flight_id,len(seconds)), 'timestamp':times,
                   'sample_interval_seconds':np.full(len(seconds),10,dtype=np.int16),
                   'provenance':np.repeat('independent_synthetic_scenario',len(seconds))}
        for i,name in enumerate(ops): columns['op_'+name] = operating[:,i].astype('float32')
        for name in native + list(SYNTHETIC): columns['measured_'+name] = sampled[name][padding:].astype('float32')
        pq.write_table(pa.table(columns), OUT / f'{engine_id}.parquet', compression='zstd')
        inventory.append({'window_id':window_id, 'engine_id':engine_id, 'flight_id':flight_id,
                          'start':start.isoformat(), 'end':(start+timedelta(seconds=1200)).isoformat(),
                          'sampling_interval_seconds':10, 'samples':121,
                          'provenance':'independent_synthetic_scenario'})
    (OUT / 'manifest.json').write_text(json.dumps({'schema_version':'1.0', 'timestamp_semantics':'UTC; synthetic scenario time', 'windows':inventory,
        'limitations':'Synthetic resimulation with fixed cycle-level state and interpolated operating inputs. Noise is illustrative; dropout uses an assumed 30-second gap every 240 seconds when active. The oil causal taps retain their original 0, 5, and 10 minute spacing. This is not reconstructed observation or a validated subminute physical model.'}, indent=2)+'\n')
    print(f'Generated {len(inventory)} independent synthetic windows, {len(inventory)*121} samples')


if __name__ == '__main__': main()
