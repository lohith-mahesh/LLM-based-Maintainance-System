"""Replace generic operational notes with evidence available at each record time.

Intervention outcomes from the generator are moved to evaluation-only storage.
Follow-up entries use later telemetry only when those entries are created.
"""
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
FLEET = ROOT / 'data/processed/fleet_v1'
TRUTH = ROOT / 'evaluation/ground_truth/fleet_v1'


def main():
    path = FLEET / 'maintenance.parquet'
    original = pq.read_table(path)
    if 'narrative_version' in original.column_names:
        manifest_path = FLEET / 'manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['maintenance_records'] = len(original)
        manifest['maintenance_narrative_version'] = '2.0'
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
        print('Maintenance narratives already enriched')
        return
    hidden_copy = TRUTH / 'maintenance_events_original.parquet'
    if hidden_copy.exists():
        if hashlib.sha256(hidden_copy.read_bytes()).digest() != hashlib.sha256(path.read_bytes()).digest():
            raise FileExistsError('Existing original maintenance-event backup differs')
    else:
        shutil.copy2(path, hidden_copy)
    components = json.loads((ROOT / 'engineering/components.json').read_text())['systems']
    names = {c['id']:c['name'].rstrip('.') for s in components for c in s['components']}
    sensors = json.loads((ROOT / 'engineering/sensors.json').read_text())['items']
    faults = json.loads((ROOT / 'engineering/fault_models.json').read_text())['items']
    signals = {s['name']:s for s in sensors if s['normalization']}
    component_signals = {}
    for sensor in sensors:
        if sensor['component_id'] and sensor['name'] in signals:
            component_signals.setdefault(sensor['component_id'], set()).add(sensor['name'])
    for fault in faults:
        component_signals.setdefault(fault['component_id'], set()).update(fault['effects'])
    enriched = []
    followups = []
    next_id = len(original) + 1
    for record in original.to_pylist():
        engine_id = record['engine_id']
        candidates = sorted(component_signals.get(record['component_id'], set()) & signals.keys())
        if not candidates:
            candidates = ['T30']
        available = set(pq.read_schema(FLEET / 'telemetry' / f'{engine_id}.parquet').names)
        candidates = [s for s in candidates if 'z_'+s in available and 'measured_'+s in available]
        cols = ['cycle','flight_id','timestamp'] + [item for s in candidates for item in ('measured_'+s, 'z_'+s)]
        table = pq.read_table(FLEET / 'telemetry' / f'{engine_id}.parquet', columns=cols).to_pydict()
        cycle_values = np.asarray(table['cycle'])
        pre = np.flatnonzero(cycle_values == record['cycle'])
        scores = {}
        for signal in candidates:
            array = np.asarray(table['z_'+signal], dtype=float)[pre]
            finite = array[np.isfinite(array)]
            if len(finite): scores[signal] = float(np.mean(finite))
        if not scores:
            raise ValueError(f'No available signal in record {record["record_id"]}')
        signal = max(scores, key=lambda x:abs(scores[x]))
        observed = np.asarray(table['measured_'+signal], dtype=float)[pre]
        finite = observed[np.isfinite(observed)]
        avg = float(np.mean(finite)) if len(finite) else None
        label = names[record['component_id']]
        unit = signals[signal]['units']
        magnitude = 'a modeled deviation' if abs(scores[signal]) >= 2 else 'no large reference deviation'
        reason = f"Inspect {label} after flight {table['flight_id'][pre[0]]}; {signal} showed {magnitude}."
        findings = (f"The recorded flight mean for {signal} was {avg:.3f} ({unit}); "
                    f"mean standardized residual was {scores[signal]:.2f}. "
                    'This is a telemetry observation; no physical inspection finding is simulated.')
        revised = dict(record)
        revised.update({'reason':reason, 'findings':findings,
                        'action':f"Performed synthetic inspection and, when applicable, restoration of {label} under {record['task_id']}.",
                        'outcome':'inspection' if record['outcome']=='inspection' else 'verification_pending',
                        'status':'closed' if record['outcome']=='inspection' else 'follow_up',
                        'narrative_version':'2.0', 'observed_flight_id':table['flight_id'][pre[0]],
                        'related_record_id':None})
        enriched.append(revised)
        if record['outcome'] == 'inspection': continue
        for offset in (1,10):
            post = np.flatnonzero(cycle_values == record['cycle'] + offset)
            if not len(post): continue
            values = np.asarray(table['z_'+signal], dtype=float)[post]
            values = values[np.isfinite(values)]
            post_score = float(np.mean(values)) if len(values) else None
            reading = np.asarray(table['measured_'+signal], dtype=float)[post]
            reading = reading[np.isfinite(reading)]
            post_mean = float(np.mean(reading)) if len(reading) else None
            if post_score is None or post_mean is None:
                summary = f"{signal} was unavailable for a reliable comparison."
            else:
                comparison = ('closer to its reference' if abs(post_score) < abs(scores[signal]) * 0.8
                              else 'not clearly closer to its reference')
                summary = (f"Flight {table['flight_id'][post[0]]} mean {signal} was {post_mean:.3f} ({unit}), "
                           f"with mean standardized residual {post_score:.2f} versus {scores[signal]:.2f} before the work. "
                           f"The measurement was {comparison}; this comparison alone does not establish the cause or effectiveness of the work.")
            entry = dict(revised)
            entry.update({'record_id':f'MR-{next_id:06d}', 'cycle':record['cycle']+offset,
                          'timestamp':table['timestamp'][post[-1]].replace(tzinfo=record['timestamp'].tzinfo)+timedelta(minutes=30),
                          'reason':f"Follow-up after {record['record_id']} on {label}.", 'findings':summary,
                          'action':'Reviewed the subsequent recorded flight data.', 'outcome':'follow_up',
                          'status':'review', 'observed_flight_id':table['flight_id'][post[0]],
                          'related_record_id':record['record_id']})
            next_id += 1
            followups.append(entry)
    result = pa.Table.from_pylist(enriched + followups)
    tmp = path.with_suffix('.parquet.part')
    pq.write_table(result, tmp, compression='zstd')
    os.replace(tmp, path)
    manifest_path = FLEET / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['maintenance_records'] = len(enriched) + len(followups)
    manifest['maintenance_narrative_version'] = '2.0'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Enriched {len(enriched)} events and created {len(followups)} timestamped follow-up records')


if __name__ == '__main__': main()
