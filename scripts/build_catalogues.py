"""Export machine-readable definitions from the simulation's canonical model."""
import json
import sys
from pathlib import Path

import h5py

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from simulator.model import SYNTHETIC, fault_definitions


def main():
    engineering = ROOT / 'engineering'
    components = json.loads((engineering / 'components.json').read_text())['systems']
    component_map = {c['id']: (system['name'], c['name']) for system in components for c in system['components']}
    tasks = [{'id':f'TASK-{int(cid[-3:]):03d}', 'component_id':cid, 'subsystem':system,
              'name':f'Inspect and restore {name.rstrip(".")}',
              'intervention':'inspection or phenomenological restoration',
              'applicability':'generic-high-bypass-twin-spool',
              'assumption':'Synthetic demonstration task, unsuitable for real maintenance.'}
             for cid, (system, name) in component_map.items()]
    defs = fault_definitions()
    with h5py.File(ROOT / 'data/raw/N-CMAPSS_DS02-006.h5') as f:
        native = [x.decode() for x in f['X_s_var'][:]]
        operations = [x.decode() for x in f['W_var'][:]]
    component_by_native = {'T2':'CMP-001', 'T24':'CMP-006', 'T30':'CMP-008',
        'T48':'CMP-013', 'T50':'CMP-015', 'P15':'CMP-005', 'P2':'CMP-001',
        'P21':'CMP-006', 'P24':'CMP-006', 'Ps30':'CMP-008', 'P40':'CMP-010',
        'P50':'CMP-015', 'Nf':'CMP-004', 'Nc':'CMP-024', 'Wf':'CMP-030'}
    sensors = []
    for i, name in enumerate(operations + native, 1):
        sensors.append({'id':f'SEN-{i:03d}', 'name':name, 'units':'native units unverified',
                        'component_id':component_by_native.get(name), 'provenance':'NASA-informed model output' if name in native else 'transformed NASA operating profile',
                        'normalization':name in native, 'sampling_seconds':300,
                        'bounds':'source reference support, not a certified operating limit',
                        'noise':'correlated residual noise for measurements' if name in native else 'no added noise in the shared resampled operating profile', 'missing':'simulated T30 dropout is represented by NaN' if name == 'T30' else 'no channel-specific dropout is modeled'})
    mapping = {'oil':'CMP-017','fuel':'CMP-030','fan':'CMP-004','core':'CMP-023',
               'bearing':'CMP-023','bleed':'CMP-031','actuator':'CMP-035'}
    for name, (unit, intercept, slope, minimum, maximum) in SYNTHETIC.items():
        cid = mapping[name.split('_')[0]]
        sensors.append({'id':f'SEN-{len(sensors)+1:03d}', 'name':name, 'units':unit,
                        'component_id':cid, 'provenance':'synthetic', 'normalization':True,
                        'bounds':[minimum, maximum], 'load_baseline':[intercept, slope],
                        'sampling_seconds':300, 'noise':'independent gaussian 0.01 plus shared load response',
                        'missing':'no channel-specific dropout is modeled'})
    causal = [{'source_fault':f['id'], 'target':key, 'coefficient':value,
               'coefficient_units':'reference sigma' if key in native else 'synthetic channel units',
               'load_multiplier':'0.6 + 0.4 * normalized demand'}
              for f in defs if f['category']=='physical' for key, value in f['effects'].items()]
    causal += [{'source':'reduced oil supply', 'target':'bearing_temperature', 'coefficient':25,
                'lag_kernel':[0.5,0.3,0.2]},
               {'source':'reduced oil supply', 'target':'core_vibration', 'coefficient':0.6,
                'lag_kernel':[0.5,0.3,0.2]}]
    for filename, value in [('fault_models.json', defs), ('sensors.json', sensors),
                            ('maintenance_tasks.json', tasks), ('causal_relationships.json', causal)]:
        (engineering / filename).write_text(json.dumps({'schema_version':'1.0','items':value}, indent=2) + '\n')
    print(f'{len(defs)} fault definitions, {len(sensors)} sensor definitions, {len(tasks)} tasks, {len(causal)} causal relationships')


if __name__ == '__main__':
    main()
