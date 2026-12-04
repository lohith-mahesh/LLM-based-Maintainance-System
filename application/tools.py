"""Read-only scoped tool dispatcher. Arguments never contain paths, SQL or code."""
from datetime import datetime
import hashlib,json,math
import numpy as np
from simulator.access import FleetAccess
from documentation_tools.retrieval import DocumentationIndex
from documentation_tools.citations import resolve
from diagnostics.evidence import clean
from application.facts import signal_metadata
from application import state

TOOL_NAMES={'get_engine_context','get_diagnostic_event','get_diagnostic_rule','get_related_events','get_telemetry_window',
            'compute_signal_statistics','compute_signal_trend','compare_signals','get_maintenance_history',
            'search_manuals','get_manual_section','assess_maintenance_intervals','compare_fleet_baseline',
            'get_applicable_limits','resolve_evidence','completed_flight_trend','maintenance_comparison'}

def _object(args,allowed):
    if not isinstance(args,dict) or set(args)-allowed: raise ValueError('invalid tool arguments')

def dispatch(name,args,package,cutoff):
    if name not in TOOL_NAMES: raise ValueError('tool is not allowed')
    if name in ('completed_flight_trend','maintenance_comparison'):
        from application import analytics,facts
        result=(analytics.completed_flight_trend(args,package,cutoff) if name=='completed_flight_trend'
                else analytics.maintenance_comparison(args,package,cutoff))
        if 'fact_registry' in package: result['fact']=facts.add_computation(package,result)
        return result
    engine=package['engine_context']['engine_id']; windows=package['telemetry_windows']; rows=[]
    for w in windows:
        for row in w['rows']:
            if not any(x['timestamp']==row['timestamp'] and x['flight_id']==row['flight_id'] for x in rows): rows.append(row)
    rows.sort(key=lambda x:x['timestamp']); available={k for x in rows for k in x if k.startswith(('measured_','expected_','z_'))}
    references=[x['evidence_id'] for x in package['citations'] if x['source_type']=='telemetry']
    citation=None
    if name=='get_engine_context': _object(args,set()); result=package['engine_context']
    elif name=='get_diagnostic_event': _object(args,set()); result=package['events'][0]
    elif name=='get_diagnostic_rule': _object(args,set()); result=package['rules'][0]
    elif name=='get_related_events': _object(args,set()); result={'incident':package['incident'],'events':package['events']}
    elif name=='get_telemetry_window':
        _object(args,set()); result={'windows':windows,'citations':references}
    elif name=='get_maintenance_history': _object(args,set()); result=package['maintenance']
    elif name=='assess_maintenance_intervals': _object(args,set()); result=package['conditional_intervals']
    elif name=='get_applicable_limits':
        _object(args,set())
        result=package['conditional_intervals']
    elif name=='resolve_evidence':
        _object(args,{'evidence_id'}); identifier=args.get('evidence_id')
        citation=next((c for c in package['citations'] if c['evidence_id']==identifier),None)
        if not citation: raise ValueError('citation is outside the investigation evidence')
        if citation['source_type']=='application_computation':
            result=state.get_computation(identifier,engine,cutoff.isoformat())
        elif citation['source_type']=='engineering_fact':
            result=next((f for f in package.get('fact_registry',{}).get('facts',[]) if f['fact_id']==identifier),None)
        elif citation['source_type']=='engine_context':
            result=package['engine_context'] if citation.get('engine_id')==engine else None
        elif citation['source_type']=='interval_assessment':
            result=next((i for i in package['conditional_intervals'] if i['interval_id']==identifier),None)
        else: result=resolve(citation,cutoff)
        if result is None: raise ValueError('citation unavailable at cutoff')
    elif name=='search_manuals':
        _object(args,{'query'}); query=args.get('query')
        if not isinstance(query,str) or not 1<=len(query)<=120: raise ValueError('invalid query')
        docs=DocumentationIndex().search(cutoff,query=query,limit=5)
        result=[{k:d.get(k) for k in ('document_id','section_id','revision','title','content')} for d in docs]
        for d in docs:
            c={'source_type':'manual','evidence_id':d['section_id'],'document_id':d['document_id'],'section_id':d['section_id'],'revision':d['revision']}
            if not any(x['evidence_id']==c['evidence_id'] for x in package['citations']): package['citations'].append(c)
    elif name=='get_manual_section':
        _object(args,{'section_id'}); section=args.get('section_id')
        if not isinstance(section,str) or len(section)>40: raise ValueError('invalid section')
        d=DocumentationIndex().get(section,cutoff)
        if not d: raise ValueError('section not available at cutoff')
        result={k:d.get(k) for k in ('document_id','section_id','revision','title','content')}
        c={'source_type':'manual','evidence_id':d['section_id'],'document_id':d['document_id'],'section_id':d['section_id'],'revision':d['revision']}
        if not any(x['evidence_id']==c['evidence_id'] for x in package['citations']): package['citations'].append(c)
    elif name=='compare_fleet_baseline':
        _object(args,{'signal'}); signal=args.get('signal')
        if signal not in available or not signal.startswith('measured_'):
            raise ValueError('select an available measured signal')
        if len(rows)<2: raise ValueError('not enough observations in the scoped window')
        first=datetime.fromisoformat(rows[0]['timestamp'].replace('Z','+00:00'))
        last=datetime.fromisoformat(rows[-1]['timestamp'].replace('Z','+00:00'))
        fleet=FleetAccess()
        demand=fleet.telemetry(engine,first,last,cutoff,['timestamp','op_TRA'],include_end=True).to_pylist()
        levels=[float(x['op_TRA']) for x in demand if x['op_TRA'] is not None and math.isfinite(float(x['op_TRA']))]
        if not levels: raise ValueError('operating demand unavailable')
        lower=min(levels)-5; upper=max(levels)+5
        reference=clean(fleet.fleet_reference(signal,first,last,cutoff,lower,upper).to_pylist()[0])
        payload={'type':name,'engine_id':engine,'cutoff':cutoff.isoformat(),'target':package.get('target'),
                 'units':signal_metadata(signal)[1],'input_references':references,
                 'time_range':{'start':first.isoformat(),'end':last.isoformat()},
                 'parameters':{'signal':signal,'demand_min':lower,'demand_max':upper},'result':reference,
                 'limitations':['Observable demand-matched fleet sample; includes the selected engine and may include degraded engines. It is not a healthy baseline.']}
        identifier='CALC-'+hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20].upper()
        state.put_computation(identifier,engine,cutoff.isoformat(),payload)
        citation={'source_type':'application_computation','evidence_id':identifier,'engine_id':engine}
        package['citations'].append(citation);result={'evidence_id':identifier,**payload}
    else:
        _object(args,{'signal','other_signal','operator','threshold'})
        signal=args.get('signal');other=args.get('other_signal')
        if signal not in available: raise ValueError('signal is not available in the scoped telemetry window')
        values=[(r['timestamp'],float(r[signal])) for r in rows if r.get(signal) is not None and math.isfinite(float(r[signal]))]
        if len(values)<2: raise ValueError('at least two valid observations required')
        arr=np.asarray([v for _,v in values]); unit=signal_metadata(signal)[1]
        if name=='compute_signal_statistics':
            result={'signal':signal,'units':unit,'valid_count':len(arr),'missing_count':len(rows)-len(arr),
              'mean':float(np.mean(arr)),'median':float(np.median(arr)),'minimum':float(np.min(arr)),
              'maximum':float(np.max(arr)),'standard_deviation':float(np.std(arr,ddof=1)),
              'q05':float(np.quantile(arr,.05)),'q95':float(np.quantile(arr,.95))}
            if 'operator' in args or 'threshold' in args:
                op=args.get('operator'); threshold=args.get('threshold')
                if op not in ('<','<=','>','>=') or isinstance(threshold,bool) or not isinstance(threshold,(int,float)) or not math.isfinite(threshold):
                    raise ValueError('fraction requires a finite threshold and a supported comparison')
                test={'<':np.less,'<=':np.less_equal,'>':np.greater,'>=':np.greater_equal}[op]
                result['fraction_satisfying']=float(np.mean(test(arr,threshold)))
        elif name=='compute_signal_trend':
            xs=np.array([(datetime.fromisoformat(t.replace('Z','+00:00'))-datetime.fromisoformat(values[0][0].replace('Z','+00:00'))).total_seconds()/3600 for t,_ in values])
            if np.ptp(xs)==0: raise ValueError('timestamps do not span time')
            result={'signal':signal,'units':unit,'valid_count':len(arr),'observed_change':float(arr[-1]-arr[0]),
                    'linear_slope_per_hour':float(np.polyfit(xs,arr,1)[0]),'limitation':'Association over sampled observations, not causation.'}
        elif name=='compare_signals':
            if other not in available: raise ValueError('second signal unavailable')
            # Only same-channel measured vs expected or standardized vs standardized can be compared.
            if not ((signal.startswith('z_') and other.startswith('z_')) or
                    (signal.startswith(('measured_','expected_')) and other.startswith(('measured_','expected_')) and
                     signal.split('_',1)[1]==other.split('_',1)[1])):
                raise ValueError('incompatible units or unverified transformation')
            pairs=[(float(r[signal]),float(r[other])) for r in rows if r.get(signal) is not None and r.get(other) is not None]
            if len(pairs)<3: raise ValueError('insufficient paired observations')
            x,y=np.array(pairs).T
            result={'signals':[signal,other],'paired_count':len(x),'mean_difference':float(np.mean(x-y)),
                    'correlation':float(np.corrcoef(x,y)[0,1]) if np.std(x)>0 and np.std(y)>0 else None,'units':unit}
        else: raise ValueError('unsupported tool')
        payload={'type':name,'engine_id':engine,'cutoff':cutoff.isoformat(),'target':package.get('target'),'units':unit,'input_references':references,
                 'time_range':{'start':values[0][0],'end':values[-1][0]},'parameters':args,'result':result,
                 'limitations':['Five-minute sampled synthetic data; no continuous persistence or causal claim.']}
        identifier='CALC-'+hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20].upper()
        state.put_computation(identifier,engine,cutoff.isoformat(),payload)
        citation={'source_type':'application_computation','evidence_id':identifier,'engine_id':engine}
        package['citations'].append(citation);result={'evidence_id':identifier,**payload}
    if isinstance(result,dict) and str(result.get('evidence_id','')).startswith('CALC-') and 'fact_registry' in package:
        from application import facts
        result['fact']=facts.add_computation(package,result)
    return clean(result)
