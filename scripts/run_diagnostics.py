"""Execute the full catalogue on historical operational telemetry."""
import json
import os
from pathlib import Path
try:
    import resource
except ImportError:  # Windows has no resource module.
    resource = None
import sys
import time

import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from diagnostics.catalogue import load_rules,validate_catalogue
from diagnostics.correlation import correlate
from diagnostics.evaluator import evaluate_engine

FLEET=ROOT/'data/processed/fleet_v1'
OUT=ROOT/'data/processed/diagnostics_v1'


def main():
    if OUT.exists(): raise FileExistsError('diagnostics_v1 already exists; move it aside before regeneration')
    rules=load_rules(); validate_catalogue(rules)
    engines=json.loads((FLEET/'engines.json').read_text())
    output=OUT.with_name('.diagnostics_v1.building')
    if output.exists(): raise FileExistsError('diagnostic build staging directory already exists')
    output.mkdir(parents=True)
    (output/'events').mkdir(); (output/'incidents').mkdir()
    schema=pq.read_schema(FLEET/'telemetry/ENG-001.parquet').names
    cols={'engine_id','aircraft_id','flight_id','cycle','timestamp','reference_ood'}
    for rule in rules:
        for name in rule['input_signals']:
            cols.add(name)
            if name.startswith('z_'):
                cols.update(prefix+name[2:] for prefix in ('measured_','expected_') if prefix+name[2:] in schema)
    start=time.monotonic(); evaluation_time=0.; correlation_time=0.; event_count=0; incident_count=0
    rule_map={r['rule_id']:r for r in rules}
    for engine in engines:
        engine_id=engine['engine_id']
        table=pq.read_table(FLEET/'telemetry'/f'{engine_id}.parquet',columns=sorted(cols))
        clock=time.monotonic(); events=evaluate_engine(table,rules,engine_model=engine['model']); evaluation_time+=time.monotonic()-clock
        clock=time.monotonic(); incidents=correlate(events,rule_map); correlation_time+=time.monotonic()-clock
        for name,records in [('events',events),('incidents',incidents)]:
            with (output/name/f'{engine_id}.jsonl').open('w') as stream:
                for record in records:
                    stream.write(json.dumps(record,sort_keys=True,allow_nan=False)+'\n')
        event_count+=len(events); incident_count+=len(incidents)
    manifest={'schema_version':'1.0','rule_count':len(rules),'engines':len(engines),'events':event_count,'incidents':incident_count,
              'calibration_id':'CAL-SYNTHETIC-001','reference_model':'ncm-healthy-1',
              'historical_input':'fleet_v1 five-minute telemetry only',
              'feature_and_evaluation_seconds':round(evaluation_time,3),'correlation_seconds':round(correlation_time,3),
              'total_seconds':round(time.monotonic()-start,3),'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else None}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    os.rename(output,OUT)
    print(json.dumps(manifest,indent=2))


if __name__=='__main__': main()
