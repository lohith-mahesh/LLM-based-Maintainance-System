"""Internal engineering review. Hidden state is used only for case selection."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

import numpy as np
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from simulator.access import FleetAccess
from documentation_tools.retrieval import DocumentationIndex

FLEET=ROOT/'data/processed/fleet_v1'
TRUTH=ROOT/'evaluation/ground_truth/fleet_v1'


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def main():
    assignments=json.loads((TRUTH/'assignments.json').read_text())
    states=pq.read_table(TRUTH/'fault_states.parquet').to_pylist()
    original=pq.read_table(TRUTH/'maintenance_events_original.parquet').to_pylist()
    by_fault=defaultdict(list)
    by_cycle=defaultdict(list)
    for row in states:
        if row['severity'] >= 0.3:
            by_fault[row['fault_id']].append(row)
            by_cycle[(row['engine_id'],row['cycle'])].append(row)
    def fault(fid):
        return by_fault[fid][0]['engine_id'],by_fault[fid][0]['cycle']
    success=next(x for x in original if x['outcome']=='successful')
    failure=next(x for x in original if x['outcome']=='unsuccessful')
    healthy=next(e for e,v in assignments.items() if not v)
    concurrent=next(k for k,v in by_cycle.items() if len(v)>=2)
    cases=[('healthy',healthy,30,'reference uncertainty','T30'),
           ('gas_path',*fault('F008'),'compressor deterioration','T30'),
           ('lubrication',*fault('F028'),'oil pressure','oil_pressure'),
           ('mechanical',*fault('F034'),'mechanical vibration','core_vibration'),
           ('instrumentation',*fault('F045'),'T30','T30'),
           ('concurrent',*concurrent,'concurrent abnormalities','core_vibration'),
           ('cascade',*fault('F028'),'ambiguous symptom','oil_supply'),
           ('successful_intervention',success['engine_id'],success['cycle']+1,'recurring maintenance','oil_scavenge'),
           ('unsuccessful_intervention',failure['engine_id'],failure['cycle']+1,'bleed feedback','bleed_feedback'),
           ('recurring',success['engine_id'],success['cycle']+10,'recurring maintenance','oil_scavenge')]
    flights=pq.read_table(FLEET/'flights.parquet').to_pylist()
    lookup={(f['aircraft_id'],f['cycle']):f for f in flights}
    access=FleetAccess(); index=DocumentationIndex(); results=[]
    for label,engine,cycle,query,signal in cases:
        craft=access.engine_lookup(engine)['aircraft_id']
        flight=lookup[(craft,cycle)]
        start=aware(flight['start_time']); end=aware(flight['end_time']); cutoff=end+timedelta(minutes=35)
        table=access.telemetry(engine,start,end+timedelta(seconds=1),cutoff,
                               ['timestamp','flight_id',f'measured_{signal}',f'z_{signal}','reference_ood'])
        measured=np.asarray(table[f'measured_{signal}'].to_pylist(),dtype=float)
        z=np.asarray(table[f'z_{signal}'].to_pylist(),dtype=float)
        maintenance=access.maintenance(engine,cutoff).to_pylist()
        sections=index.search(cutoff,query,limit=5)
        task = success['task_id'] if label in ('successful_intervention','recurring') else failure['task_id'] if label == 'unsuccessful_intervention' else None
        if task:
            task_sections=index.search(cutoff, task_id=task, family='EMM', limit=1)
            sections=task_sections + [item for item in sections if item['section_id'] not in {part['section_id'] for part in task_sections}]
        expected_sections = {
            'healthy':'EPR-77-003', 'gas_path':'FIM-77-009', 'lubrication':'FIM-77-024',
            'mechanical':'FIM-77-018', 'instrumentation':'FIM-77-009',
            'concurrent':'FIM-72-103', 'cascade':'FIM-72-103',
            'successful_intervention':'EMM-79-021', 'unsuccessful_intervention':'EMM-75-031',
            'recurring':'EMM-79-021'}
        if expected_sections[label] not in {item['section_id'] for item in sections[:3]}:
            raise RuntimeError(f'Relevant documentation missing from the first three results for {label}')
        if table.num_rows != 24:
            raise RuntimeError(f'Expected a complete sampled flight for {label}')
        if label in ('successful_intervention','unsuccessful_intervention','recurring') and len(maintenance) < 2:
            raise RuntimeError(f'Expected prior maintenance evidence for {label}')
        finite=measured[np.isfinite(measured)]; finite_z=z[np.isfinite(z)]
        results.append({'case':label, 'engine_id':engine,'flight_id':flight['flight_id'],
            'cutoff':cutoff.isoformat(),'observed_signal':signal,'samples':table.num_rows,
            'measurement_mean':float(np.mean(finite)) if len(finite) else None,
            'standardized_mean':float(np.mean(finite_z)) if len(finite_z) else None,
            'ood_samples':sum(table['reference_ood'].to_pylist()),
            'maintenance_records_visible':len(maintenance),
            'most_recent_maintenance':maintenance[-1]['record_id'] if maintenance else None,
            'query':query,'sections':[{'section_id':r['section_id'],'revision':r['revision'],'title':r['title']} for r in sections[:3]],
            'review':{'healthy':'Healthy reference and uncertainty material provides a baseline; compare operating support before drawing conclusions.',
                'gas_path':'The compressor pathway provides physical, control and measurement alternatives; corroborating Ps30 and Wf require review.',
                'lubrication':'The oil-pressure pathway distinguishes pump, filter, leakage and measurement alternatives; oil supply and differential evidence remain necessary.',
                'mechanical':'The vibration pathway covers fan, bearing, alignment and sensor alternatives; no physical inspection finding is generated.',
                'instrumentation':'The temperature pathway includes a sensor-bias alternative and competing gas-path effects; the cause cannot be determined from T30 alone.',
                'concurrent':'The cross-system section supports common-cause and independent-fault explanations; cause attribution needs additional signals.',
                'cascade':'The oil-to-bearing section explains the implemented lag while treating the timing as a synthetic kernel.',
                'successful_intervention':'The component task and post-work record provide an observable comparison; the manual does not independently confirm effectiveness.',
                'unsuccessful_intervention':'The bleed-valve task and feedback pathway provide an unresolved post-work comparison; a physical finding is not established.',
                'recurring':'The task and recurrence bulletin support comparison of separately timestamped observations; recurrence alone does not prove a root cause.'}[label]})
    out=ROOT/'evaluation/ground_truth/phase_02_engineering_review.json'
    out.write_text(json.dumps({'schema_version':'1.0','case_selection':'evaluation-only hidden state','cases':results},indent=2)+'\n')
    print(f'Reviewed {len(results)} cases; wrote {out}')
    for r in results:
        print(r['case'],r['observed_signal'],'samples',r['samples'],'z',round(r['standardized_mean'],2) if r['standardized_mean'] is not None else None,
              'maintenance',r['maintenance_records_visible'],'sections',','.join(x['section_id'] for x in r['sections']))


if __name__=='__main__':main()
