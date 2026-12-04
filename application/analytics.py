"""Bounded historical analyses over completed flights and recorded maintenance."""
from datetime import datetime,timezone
import hashlib,json,math
import numpy as np
import pyarrow.parquet as pq
from simulator.access import FleetAccess
from diagnostics.evidence import clean
from application import state
from application.facts import sensors,signal_metadata

FEATURES={'measured':'measured_','expected':'expected_','residual':'residual_','relative':'relative_','z':'z_'}

def _args(args,allowed):
    if not isinstance(args,dict) or set(args)-allowed:raise ValueError('invalid analytical arguments')

def _selection(engine,signal,feature):
    if signal not in sensors() or not sensors()[signal].get('normalization'):raise ValueError('unknown normalized sensor')
    if feature not in FEATURES:raise ValueError('unknown feature representation')
    fleet=FleetAccess();entry=fleet.engine_lookup(engine)
    if entry is None:raise ValueError('engine not found')
    col=FEATURES[feature]+signal
    if col not in pq.read_schema(fleet.root/'telemetry'/f'{engine}.parquet').names:raise ValueError('feature unavailable')
    _,units,_=signal_metadata(col)
    return fleet,entry,col,units

def _flight(fleet,engine,flight,col,cutoff,derived):
    start=flight['start_time'];end=flight['end_time']
    if start.tzinfo is None:start=start.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:end=end.replace(tzinfo=timezone.utc)
    fields=list(dict.fromkeys(['timestamp','flight_id',col,'op_TRA','reference_ood']))
    rows=clean(fleet.telemetry(engine,start,end,cutoff,fields,include_end=True).to_pylist())
    vals=[];demand=[]
    for row in rows:
        v=row.get(col)
        if row.get('op_TRA') is not None:demand.append(float(row['op_TRA']))
        if v is not None and math.isfinite(float(v)) and not (derived and row['reference_ood']):vals.append(float(v))
    mean=float(np.mean(vals)) if vals else None
    source={'source_type':'telemetry','evidence_id':'TEL-'+hashlib.sha256(json.dumps([engine,flight['flight_id'],col,start.isoformat(),end.isoformat()],separators=(',',':')).encode()).hexdigest()[:16].upper(),
            'engine_id':engine,'flight_id':flight['flight_id'],'start':clean(start),'end':clean(end),'end_inclusive':True,'sensors':list(dict.fromkeys([col,'op_TRA','reference_ood']))}
    return {'flight_id':flight['flight_id'],'cycle':flight['cycle'],'completed_at':clean(end),
            'sample_count':len(rows),'valid_count':len(vals),'missing_or_excluded_count':len(rows)-len(vals),
            'reference_ood_count':sum(bool(row['reference_ood']) for row in rows),
            'mean':mean,'median':float(np.median(vals)) if vals else None,
            'mean_tra':float(np.mean(demand)) if demand else None,'inputs':rows,'citation':source}

def _store(name,package,cutoff,args,units,flights,result,limitations):
    for f in flights:
        if f['citation']['evidence_id'] not in {c['evidence_id'] for c in package['citations']}:
            package['citations'].append(f['citation'])
    refs=[f['citation']['evidence_id'] for f in flights]
    if args.get('record_id'):refs.append(args['record_id'])
    payload={'type':name,'engine_id':package['engine_context']['engine_id'],'cutoff':cutoff.isoformat(),
             'target':package.get('target'),
             'input_references':refs,'parameters':args,'units':units,'flights':flights,'result':result,
             'limitations':limitations,'synthetic':True}
    identifier='CALC-'+hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()[:20].upper()
    state.put_computation(identifier,payload['engine_id'],cutoff.isoformat(),payload)
    package['citations'].append({'source_type':'application_computation','evidence_id':identifier,'engine_id':payload['engine_id']})
    return {'evidence_id':identifier,**payload}

def completed_flight_trend(args,package,cutoff):
    _args(args,{'signal','feature','max_flights'})
    signal=args.get('signal');feature=args.get('feature','z');limit=args.get('max_flights',6)
    if isinstance(limit,bool) or not isinstance(limit,int) or not 2<=limit<=12:raise ValueError('max_flights must be an integer from 2 to 12')
    engine=package['engine_context']['engine_id'];fleet,entry,col,unit=_selection(engine,signal,feature)
    flights=fleet.flights(entry['aircraft_id'],cutoff).to_pylist()[-limit:]
    summaries=[_flight(fleet,engine,f,col,cutoff,feature!='measured') for f in flights]
    valid=[f for f in summaries if f['mean'] is not None]
    slope=float(np.polyfit([f['cycle'] for f in valid],[f['mean'] for f in valid],1)[0]) if len(valid)>=2 else None
    result={'flight_count':len(summaries),'valid_flights':len(valid),'slope_per_represented_cycle':slope,
            'direction':('increasing' if slope>0 else 'decreasing' if slope<0 else 'flat') if slope is not None else 'insufficient_data'}
    return _store('completed_flight_trend',package,cutoff,args,unit,summaries,result,
       ['Completed historical flights only; no continuous observations between samples.','Reference-out-of-support samples are excluded from derived-feature summaries.','Trend does not establish causation or a fault diagnosis.'])

def maintenance_comparison(args,package,cutoff):
    _args(args,{'record_id','signal','feature','before_flights','after_flights'})
    record=args.get('record_id');signal=args.get('signal');feature=args.get('feature','z')
    before=args.get('before_flights',3);after=args.get('after_flights',3)
    if any(isinstance(x,bool) or not isinstance(x,int) or not 1<=x<=5 for x in (before,after)):raise ValueError('flight counts must be integers from 1 to 5')
    engine=package['engine_context']['engine_id'];fleet,entry,col,unit=_selection(engine,signal,feature)
    rows=clean(fleet.maintenance(engine,cutoff).to_pylist());rec=next((r for r in rows if r['record_id']==record),None)
    if not rec:raise ValueError('maintenance record not available for this engine and cutoff')
    at=datetime.fromisoformat(rec['timestamp'].replace('Z','+00:00'))
    flights=fleet.flights(entry['aircraft_id'],cutoff).to_pylist()
    def aware(t):return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    pre=[f for f in flights if aware(f['end_time'])<=at][-before:]
    post=[f for f in flights if aware(f['start_time'])>=at][:after]
    a=[_flight(fleet,engine,f,col,cutoff,feature!='measured') for f in pre]
    b=[_flight(fleet,engine,f,col,cutoff,feature!='measured') for f in post]
    means=lambda seq:[x['mean'] for x in seq if x['mean'] is not None]
    levels=lambda seq:[x['mean_tra'] for x in seq if x['mean_tra'] is not None]
    before_mean=float(np.mean(means(a))) if means(a) else None;after_mean=float(np.mean(means(b))) if means(b) else None
    delta=after_mean-before_mean if before_mean is not None and after_mean is not None else None
    relative=100*delta/abs(before_mean) if delta is not None and abs(before_mean)>1e-6 else None
    comparable=bool(levels(a) and levels(b) and abs(float(np.mean(levels(a)))-float(np.mean(levels(b))))<=5)
    if not any(c['evidence_id']==record for c in package['citations']):package['citations'].append({'source_type':'maintenance','evidence_id':record,'record_id':record})
    result={'record_id':record,'recorded_component_id':rec['component_id'],'recorded_task_id':rec['task_id'],
            'before_flight_ids':[x['flight_id'] for x in a],'after_flight_ids':[x['flight_id'] for x in b],
            'before_mean':before_mean,'after_mean':after_mean,'absolute_change':delta,'relative_change_percent':relative,
            'operating_conditions_comparable':comparable,'comparability_criterion':'Mean TRA difference <= 5 native-scale units; synthetic assumption.',
            'status':'available' if delta is not None else 'insufficient_evidence'}
    return _store('maintenance_comparison',package,cutoff,args,unit,a+b,result,
       ['Recorded work and later observations do not establish an intervention caused the change.','Mean TRA is an incomplete operating-condition comparison.','Derived-feature samples outside reference support are excluded.'])
