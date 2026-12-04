"""Assemble bounded, cutoff-safe evidence without hosted inference."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math

import numpy as np

from diagnostics.access import DiagnosticsAccess, timestamp
from diagnostics.evaluator import compare
from documentation_tools.intervals import assess
from documentation_tools.retrieval import DocumentationIndex


def clean(value):
    if isinstance(value,dict): return {key:clean(item) for key,item in value.items()}
    if isinstance(value,(list,tuple)): return [clean(item) for item in value]
    if isinstance(value,datetime):
        if value.tzinfo is None: value=value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace('+00:00','Z')
    if isinstance(value,np.generic): return clean(value.item())
    if isinstance(value,float) and not math.isfinite(value): return None
    return value


def _flight_metric(test, feature, observation, rule):
    def valid_values(rows, signal, other=None):
        selected=[]
        for row in rows:
            value=row['inputs'].get(signal)
            second=row['inputs'].get(other) if other else None
            if value is None or (other and second is None):
                continue
            if rule['reference_support']=='required' and row['reference_ood']:
                continue
            selected.append((float(value),float(second) if other else None))
        return selected
    metric=test['metric']; signal=test['signal']; rows=observation['observations']
    if metric=='missing_fraction':
        return sum(row['inputs'].get(signal) is None for row in rows)/len(rows), None
    if metric=='true_fraction':
        return sum(bool(row['inputs'].get(signal)) for row in rows)/len(rows), None
    if metric=='trend':
        means=[]
        for flight in feature['input_flights']:
            values=valid_values(flight['observations'],signal)
            if len(values)<rule['persistence']['minimum_valid_samples']:
                raise ValueError('insufficient historical trend inputs')
            means.append(float(np.mean([item[0] for item in values])))
        return abs((means[-1]-means[0])/2.0), None
    values=valid_values(rows,signal,test.get('other'))
    if len(values)<rule['persistence']['minimum_valid_samples']:
        raise ValueError('insufficient valid flight inputs')
    first=np.asarray([item[0] for item in values],dtype=float)
    if metric=='absolute': return abs(float(np.mean(first))), None
    second=np.asarray([item[1] for item in values],dtype=float)
    if metric=='difference': return float(np.mean(np.abs(first-second))), None
    if metric=='stuck': return float(np.ptp(first)), float(np.ptp(second))
    raise ValueError('unsupported flight computation')


def computed_result(event, rule):
    """Recompute each trigger predicate from recorded triggering values."""
    observations=event['evidence']; rows=[]
    for observation in observations:
        results=[]
        if rule['scope']=='sample':
            inputs=observation['inputs']
            for test in rule['condition']['all']:
                raw=inputs[test['signal']]
                if raw is None: raise ValueError('missing trigger input')
                if test['metric']=='absolute': value=abs(raw)
                elif test['metric']=='difference': value=abs(raw-inputs[test['other']])
                else: raise ValueError('unsupported sample computation')
                results.append({'signal':test['signal'],'metric':test['metric'],'value':value,
                                'threshold':test['threshold'],'operator':test['operator'],
                                'qualifies':bool(compare(value,test['operator'],test['threshold']))})
        else:
            for test,feature in zip(rule['condition']['all'],observation['conditions']):
                value, other_range=_flight_metric(test,feature,observation,rule)
                if not math.isclose(value,feature['value'],rel_tol=1e-10,abs_tol=1e-10):
                    raise ValueError('stored flight feature does not match triggering samples')
                passed=bool(compare(value,test['operator'],test['threshold']))
                if test['metric']=='stuck':
                    if not math.isclose(other_range,feature['other_range'],rel_tol=1e-10,abs_tol=1e-10):
                        raise ValueError('stored demand range does not match triggering samples')
                    passed=passed and other_range >= test['minimum_other_range']
                results.append({'signal':test['signal'],'metric':test['metric'],'value':value,
                                'threshold':test['threshold'],'operator':test['operator'],'qualifies':passed})
        rows.append({'timestamp':observation['timestamp'],'flight_id':observation['flight_id'],'metrics':results,
                     'qualifies':all(r['qualifies'] for r in results)})
    input_times=[item['timestamp'] for item in observations]
    for observation in observations:
        for feature in observation.get('conditions',[]):
            input_times.extend(flight['timestamp'] for flight in feature.get('input_flights',[]))
    payload={'schema_version':'1.0','event_id':event['event_id'],'engine_id':event['engine_id'],
             'rule_id':rule['rule_id'],'rule_version':rule['version'],'rule_fingerprint':rule['fingerprint'],
             'computation':'restricted predicate comparison at recorded trigger observations',
             'definition':rule['condition'],'input_observations':observations,'results':rows,
             'time_range':{'start':min(input_times),'end':max(input_times)},
             'all_trigger_observations_qualify':all(row['qualifies'] for row in rows)}
    canonical=json.dumps(payload,sort_keys=True,separators=(',',':'),allow_nan=False)
    payload['result_id']='RES-'+hashlib.sha256(canonical.encode()).hexdigest()[:20].upper()
    return payload


def interval_assessments(fleet, engine_id, cutoff):
    engine=fleet.engine_lookup(engine_id)
    flights=fleet.flights(engine['aircraft_id'],cutoff).to_pylist()[-2:]
    if len(flights)<2:
        return [{'interval_id':name,**assess(name,[],cutoff)} for name in ('INT-79-001','INT-77-001','INT-76-001')]
    summaries=[]
    fields=['timestamp','flight_id','op_TRA','reference_ood','measured_T30','z_oil_pressure','z_oil_supply',
            'measured_actuator_command','measured_actuator_feedback']
    for flight in flights:
        start=flight['start_time']; end=flight['end_time']
        if start.tzinfo is None: start=start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None: end=end.replace(tzinfo=timezone.utc)
        values=fleet.telemetry(engine_id,start,end,cutoff,fields,include_end=True).to_pydict()
        times=values['timestamp']; ts_valid=len(times)==24 and all((b-a).total_seconds()==300 for a,b in zip(times,times[1:]))
        t30=np.asarray(values['measured_T30'],dtype=float)
        oilp=np.asarray(values['z_oil_pressure'],dtype=float); oils=np.asarray(values['z_oil_supply'],dtype=float)
        cmd=np.asarray(values['measured_actuator_command'],dtype=float); feedback=np.asarray(values['measured_actuator_feedback'],dtype=float)
        summaries.append({'flight_id':flight['flight_id'],'completed_at':end,'sample_count':len(times),
            'timestamps_valid':ts_valid,'sensors_valid':True,'reference_ood':any(values['reference_ood']),
            'mean_tra':float(np.mean(values['op_TRA'])) if times else None,
            'mean_z_oil_pressure':float(np.mean(oilp)) if len(oilp) and np.isfinite(oilp).all() else None,
            'mean_z_oil_supply':float(np.mean(oils)) if len(oils) and np.isfinite(oils).all() else None,
            't30_missing_fraction':float(np.mean(~np.isfinite(t30))) if len(t30) else None,
            'mean_abs_actuator_difference':float(np.mean(np.abs(cmd-feedback))) if len(cmd) and np.isfinite(cmd).all() and np.isfinite(feedback).all() else None})
    # This bounded matching tolerance is a documented synthetic assumption.
    comparable=all(x['mean_tra'] is not None for x in summaries) and abs(summaries[0]['mean_tra']-summaries[1]['mean_tra'])<=5
    for row in summaries: row['comparable']=comparable
    output=[]
    for name in ('INT-79-001','INT-77-001','INT-76-001'):
        rows=[dict(x) for x in summaries]
        # No independent oil/position sensor verification is recorded in this
        # simulation. Do not assert that the exclusion is absent.
        if name != 'INT-77-001':
            for row in rows: row['sensors_valid']=False
        result={'interval_id':name, **assess(name,rows,cutoff),
                'flight_summaries':clean(rows),
                'comparability_method':'Mean TRA difference <= 5 native-scale units; synthetic assumption.',
                'validity_note':'Channel identity and timestamps are checked; oil and actuator sensor validity is not independently established.'}
        output.append(result)
    return output


def assemble(engine_id, cutoff, *, event_id=None, incident_id=None, max_events=10, max_maintenance=20, minutes=30, access=None):
    if (event_id is None)==(incident_id is None): raise ValueError('choose exactly one event or incident')
    if not 1<=max_events<=20 or not 0<=max_maintenance<=50 or not 1<=minutes<=120:
        raise ValueError('evidence bounds exceeded')
    access=access or DiagnosticsAccess(); fleet=access.fleet; index=DocumentationIndex()
    incident=None
    if event_id:
        primary=access.event(engine_id,event_id,cutoff)
        if primary is None: raise ValueError('event unavailable at cutoff')
        incident=access.incident(engine_id,primary['incident_id'],cutoff)
        candidates=[primary]+[x for x in access.related_events(engine_id,event_id,cutoff,limit=max_events) if x]
    else:
        incident=access.incident(engine_id,incident_id,cutoff)
        if incident is None: raise ValueError('incident unavailable at cutoff')
        candidates=[access.event(engine_id,eid,cutoff) for eid in incident['event_ids'][:max_events+1]]
    events=candidates[:max_events]
    context=fleet.engine_context_at(engine_id,cutoff)
    maintenance=fleet.maintenance(engine_id,cutoff).to_pylist()
    maintenance=maintenance[-max_maintenance:] if max_maintenance else []
    rules=[]; manuals={}; results=[]; telemetry=[]; citations=[]
    for event in events:
        rule=access.rule(event['rule_id'],cutoff,event['rule_version'])
        if rule is None or rule['fingerprint'] != event['rule_fingerprint']: raise ValueError('rule version or fingerprint mismatch')
        rules.append(rule)
        for section_id in rule['manual_sections']:
            section=index.get(section_id,cutoff)
            if section:
                manuals[(section_id,section['revision'])]=section
        result=computed_result(event,rule); results.append(result)
        citations.extend([{'source_type':'diagnostic_event','evidence_id':event['event_id'],'engine_id':engine_id,'event_id':event['event_id']},
                          {'source_type':'diagnostic_rule','evidence_id':rule['rule_id'],'rule_id':rule['rule_id'],'rule_version':rule['version'],'fingerprint':rule['fingerprint']},
                          {'source_type':'computational_result','evidence_id':result['result_id'],'result_id':result['result_id'],'engine_id':engine_id,'event_id':event['event_id']}])
        signal_names=[]
        for signal in rule['input_signals']:
            if signal.startswith('z_'): signal_names.append(signal[2:])
            elif signal.startswith('measured_'): signal_names.append(signal[len('measured_'):])
        columns=['timestamp','flight_id','reference_ood']
        schema=__import__('pyarrow.parquet',fromlist=['read_schema']).read_schema(fleet.root/'telemetry'/f'{engine_id}.parquet').names
        for name in sorted(set(signal_names)):
            columns.extend(c for c in ('measured_'+name,'expected_'+name,'z_'+name) if c in schema and c not in columns)
        for anchor in dict.fromkeys((event['onset_time'],event['trigger_time'])):
            anchor_time=timestamp(anchor)
            start=anchor_time-timedelta(minutes=minutes)
            end=min(cutoff,anchor_time+timedelta(minutes=minutes))
            if end < start: continue
            data=fleet.telemetry(engine_id,start,end,cutoff,columns,include_end=True).to_pylist()
            # Only actual historical observations, never scenario windows.
            if data:
                statistics={}
                for column in columns:
                    if not column.startswith(('measured_','expected_','z_')):
                        continue
                    values=[float(row[column]) for row in data if row[column] is not None and math.isfinite(float(row[column]))]
                    statistics[column]={'valid_count':len(values),'missing_count':len(data)-len(values),
                                        'mean':float(np.mean(values)) if values else None,
                                        'minimum':min(values) if values else None,
                                        'maximum':max(values) if values else None}
                telemetry.append({'anchor':anchor,'start':clean(start),'end':clean(end),'sampling_seconds':300,
                                  'representation':'historical_5min','statistics':statistics,'rows':clean(data)})
    if incident:
        citations.append({'source_type':'incident', 'evidence_id':incident['incident_id'],
                          'engine_id':engine_id, 'incident_id':incident['incident_id']})
    for section in list(manuals.values())[:10]:
        citations.append({'source_type':'manual','evidence_id':section['section_id'], 'document_id':section['document_id'],
                          'section_id':section['section_id'],'revision':section['revision']})
    for item in maintenance:
        citations.append({'source_type':'maintenance','evidence_id':item['record_id'],'record_id':item['record_id']})
    for window in telemetry:
        flights={row['flight_id'] for row in window['rows']}
        sensors=[name for name in window['rows'][0] if name.startswith(('measured_','expected_','z_'))]
        if len(flights)==1 and sensors:
            citations.append({'source_type':'telemetry','evidence_id':'TEL-'+hashlib.sha256(json.dumps(window,sort_keys=True).encode()).hexdigest()[:16].upper(),
                              'engine_id':engine_id,'flight_id':next(iter(flights)),'start':window['start'],'end':window['end'],
                              'end_inclusive':True,'sensors':sensors})
    prior_flights=fleet.flights(context['aircraft_id'],cutoff).to_pylist()[-2:]
    incident_view=dict(incident) if incident else None
    if incident_view:
        included={item['event_id'] for item in events}
        incident_view['total_event_count']=len(incident['event_ids'])
        incident_view['event_ids']=[item for item in incident['event_ids'] if item in included]
        incident_view['correlation_rationale']={key:value for key,value in incident['correlation_rationale'].items() if key in included}
    result={'schema_version':'1.0','engine_context':context,'cutoff':cutoff,
            'prior_completed_flights':prior_flights,
            'events':events,'rules':rules,'incident':incident_view,'maintenance':maintenance,
            'manual_sections':list(manuals.values())[:10], 'computed_results':results,
            'telemetry_windows':telemetry,'conditional_intervals':interval_assessments(fleet,engine_id,cutoff),
            'citations':citations,'truncated_events':len(incident['event_ids'])>max_events,
            'provenance':'historical_5min_telemetry', 'synthetic':True}
    return clean(result)
