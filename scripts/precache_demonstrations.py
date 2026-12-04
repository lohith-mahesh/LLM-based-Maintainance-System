"""Generate up to eight genuine, neutral demonstration investigations.

Each request may incur Hugging Face inference charges. Existing compatible
results are reused. No hidden evaluation labels are loaded.
"""
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from diagnostics.access import DiagnosticsAccess,read_records,timestamp
from application.investigation import generate

p=argparse.ArgumentParser();p.add_argument('--max-cases',type=int,default=8);p.add_argument('--workers',type=int,default=2);args=p.parse_args()
if not 1<=args.max_cases<=8 or not 1<=args.workers<=2:raise SystemExit('max-cases must be 1–8 and workers 1–2')
index=json.loads((ROOT/'data/processed/diagnostics_v1/demonstration_scenarios.json').read_text())['scenarios']
a=DiagnosticsAccess()

def scenario(kind):
    x=next(x for x in index if x['kind']==kind)
    record=next(e for e in read_records(a.root/'events'/f"{x['engine_id']}.jsonl") if e['event_id']==x['event_id'])
    return {'kind':kind,'engine':x['engine_id'],'target':x['event_id'],'cutoff':timestamp(x.get('cutoff',record['trigger_time']))}

cases=[scenario(k) for k in ('lubrication','isolated_advisory','isolated_alert','instrumentation','conditional_interval_applicable','event_after_maintenance_followup')]
engine=a.fleet.engine_lookup('ENG-014');latest=a.fleet.flights(engine['aircraft_id'],datetime(2025,1,1,tzinfo=timezone.utc)).to_pylist()[-1]['end_time']
active=a.events('ENG-014',latest,status='active',limit=100,sort='priority')['items']
cases.append({'kind':'complex_active','engine':'ENG-014','target':active[0]['event_id'],'cutoff':latest})
incident=a.incident('ENG-008','INC-B964CBCA20A871E71A19',datetime(2022,3,19,1,55,tzinfo=timezone.utc))
if not incident:raise SystemExit('Representative incident unavailable')
cases.append({'kind':'tier1_correlated_incident','engine':'ENG-008','target':incident['incident_id'],'cutoff':datetime(2022,3,19,1,55,tzinfo=timezone.utc)})

def run(case):
    try:
        result=generate(case['engine'],case['target'],case['cutoff']);assessment=result['result']['assessment']
        return {'kind':case['kind'],'engine_id':case['engine'],'target_id':case['target'],'cutoff':case['cutoff'].isoformat(),
                'status':'completed','id':result['id'],'cached':result['cached'],'claim_count':len(assessment['claims']),
                'fact_count':len(result['result']['fact_registry']['facts']),'summary':assessment['summary'],
                'tool_names':[x['tool'] for x in result['result']['tool_activity']]}
    except Exception as exc:
        return {'kind':case['kind'],'engine_id':case['engine'],'target_id':case['target'],'cutoff':case['cutoff'].isoformat(),
                'status':'failed','error':str(exc)[:300]}

results=[]
with ThreadPoolExecutor(max_workers=args.workers) as pool:
    for item in as_completed([pool.submit(run,c) for c in cases[:args.max_cases]]):
        result=item.result();results.append(result);print(json.dumps(result),flush=True)
print('Completed',sum(r['status']=='completed' for r in results),'of',len(results),'requested cases')
