"""Evaluate restricted diagnostic conditions on ordered five-minute flights.

Sample persistence never crosses a flight boundary. Flight-level conditions use
completed consecutive flights only. No evaluation code reads hidden state.
"""
from datetime import datetime, timezone
import hashlib
import math

import numpy as np


def number(value):
    try:
        result=float(value)
        return result if math.isfinite(result) else None
    except (TypeError,ValueError):
        return None


def iso(value):
    if isinstance(value,np.datetime64):
        value=value.astype('datetime64[us]').astype(datetime)
    if value.tzinfo is None: value=value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace('+00:00','Z')


def compare(values, op, threshold):
    if op == '>': return values > threshold
    if op == '>=': return values >= threshold
    if op == '<': return values < threshold
    if op == '<=': return values <= threshold
    raise ValueError('unsupported operator')


def sample_condition(rule, flight):
    n=len(flight['timestamp']); valid=np.ones(n,dtype=bool); qualifies=np.ones(n,dtype=bool)
    values={}
    for test in rule['condition']['all']:
        signal=np.asarray(flight[test['signal']],dtype=float)
        usable=np.isfinite(signal)
        if test['metric']=='absolute':
            metric=np.abs(signal)
        elif test['metric']=='difference':
            other=np.asarray(flight[test['other']],dtype=float)
            usable &= np.isfinite(other)
            metric=np.abs(signal-other)
        else:
            raise ValueError('unsupported sample metric')
        valid &= usable
        qualifies &= compare(metric,test['operator'],test['threshold'])
        values[test['signal']]=metric
    if rule['reference_support']=='required': valid &= ~np.asarray(flight['reference_ood'],dtype=bool)
    return qualifies & valid, valid, values


def sample_evidence(flight, indexes, rule):
    observations=[]
    signals=rule['input_signals']
    for idx in indexes:
        inputs={name:number(flight[name][idx]) for name in signals}
        context={}
        for name in signals:
            if name.startswith('z_'):
                suffix=name[2:]
                for prefix in ('measured_','expected_','z_'):
                    col=prefix+suffix
                    if col in flight: context[col]=number(flight[col][idx])
            elif name.startswith('measured_') and name in flight:
                context[name]=number(flight[name][idx])
        observations.append({'timestamp':iso(flight['timestamp'][idx]),'flight_id':str(flight['flight_id'][idx]),
                             'inputs':inputs,'signal_context':context,
                             'reference_ood':bool(flight['reference_ood'][idx])})
    return observations


def identifier(rule, engine_id, trigger):
    digest=hashlib.sha256(f"{rule['rule_id']}|{rule['version']}|{engine_id}|{trigger}".encode()).hexdigest()[:20]
    return 'EVT-'+digest.upper()


def event_base(rule, flight, onset, trigger, evidence):
    engine_id=str(flight['engine_id'][0]); trigger_time=iso(trigger)
    return {'schema_version':'1.0','event_id':identifier(rule,engine_id,trigger_time),
        'rule_id':rule['rule_id'],'rule_version':rule['version'],'rule_fingerprint':rule['fingerprint'],
        'engine_id':engine_id,'aircraft_id':str(flight['aircraft_id'][0]),'flight_id':str(flight['flight_id'][0]),
        'category':rule['category'],'tier':rule['tier'],'subsystem':rule['subsystem'],'scope':rule['scope'],
        'title':rule['display_title'],'description':rule['description'],
        'onset_time':iso(onset),'trigger_time':trigger_time,'last_qualifying_time':trigger_time,
        'recovery_time':None,'recovery_evidence':None,'termination_time':None,'termination_reason':None,
        'flight_end_time':iso(flight['timestamp'][-1]),'evidence':evidence,
        'peak':None,
        'qualifying_count':len(evidence),'thresholds':rule['condition']['all'],
        'threshold_units':rule['threshold_units'], 'persistence':rule['persistence'], 'recovery_criteria':rule['recovery'],
        'data_quality_policy':rule['data_quality'],
        'expression':rule['expression'],'reference_support':rule['reference_support'],
        'manual_sections':rule['manual_sections'],'maintenance_tasks':rule['maintenance_tasks'],
        'provenance':'historical_5min_telemetry','synthetic':True}


def sample_events(rule, flight):
    qualifies, valid, metrics=sample_condition(rule,flight)
    times=flight['timestamp']; needed=rule['persistence']['consecutive_samples']
    events=[]; pending=[]; active=None; recover=0; recovery_indexes=[]; last_time=None
    for i, t in enumerate(times):
        if last_time is not None and (t-last_time).total_seconds()!=300:
            pending=[]; recover=0; recovery_indexes=[]
            if active is not None:
                active['termination_time']=iso(last_time)
                active['termination_reason']='sampling_gap_without_recovery'
                events.append(active); active=None
        last_time=t
        if not valid[i]:
            pending=[]; recover=0; recovery_indexes=[]
            continue
        if qualifies[i]:
            recover=0; recovery_indexes=[]
            if active is None:
                pending.append(i)
                if len(pending)==needed:
                    active=event_base(rule,flight,times[pending[0]],t,sample_evidence(flight,pending,rule))
                    key=rule['condition']['all'][0]['signal']
                    peak_index=max(pending, key=lambda j: metrics[key][j])
                    active['peak']={'signal':key,'value':number(metrics[key][peak_index]),'timestamp':iso(times[peak_index])}
                    active['qualifying_points']=[{'timestamp':iso(times[j]),'value':number(metrics[key][j]),'flight_id':str(flight['flight_id'][j])} for j in pending]
                    pending=[]
            else:
                active['last_qualifying_time']=iso(t)
                active['qualifying_count']+=1
                key=rule['condition']['all'][0]['signal']
                active['qualifying_points'].append({'timestamp':iso(t),'value':number(metrics[key][i]),'flight_id':str(flight['flight_id'][i])})
                if metrics[key][i] > active['peak']['value']:
                    active['peak']={'signal':key,'value':number(metrics[key][i]),'timestamp':iso(t)}
        else:
            pending=[]
            if active is not None:
                recover += 1; recovery_indexes.append(i)
                if recover >= rule['recovery']['consecutive_valid_samples']:
                    active['recovery_time']=iso(t); active['recovery_evidence']=sample_evidence(flight,recovery_indexes,rule); active['termination_time']=iso(t)
                    active['termination_reason']='observed_recovery'; events.append(active)
                    active=None; recover=0
    if active is not None:
        active['termination_reason']='flight_ended_without_recovery'
        events.append(active)
    return events


def flight_features(rule, flight, history):
    size=len(flight['timestamp']); tests=rule['condition']['all']; results=[]; valid_count=size
    for test in tests:
        metric=test['metric']; signal=np.asarray(flight[test['signal']],dtype=float)
        finite=np.isfinite(signal)
        if metric=='missing_fraction':
            value=float(np.mean(~finite)); count=int(finite.sum())
        elif metric=='true_fraction':
            value=float(np.mean(signal!=0)); count=size
        else:
            valid=finite.copy()
            if rule['reference_support']=='required': valid &= ~np.asarray(flight['reference_ood'],dtype=bool)
            if 'other' in test:
                other=np.asarray(flight[test['other']],dtype=float); valid &= np.isfinite(other)
            count=int(valid.sum())
            if count < rule['persistence']['minimum_valid_samples']:
                return None
            if metric=='absolute': value=abs(float(np.mean(signal[valid])))
            elif metric=='difference': value=float(np.mean(np.abs(signal[valid]-other[valid])))
            elif metric=='stuck':
                value=float(np.ptp(signal[valid])); other_range=float(np.ptp(other[valid]))
                results.append({'signal':test['signal'],'metric':metric,'value':value,'valid_samples':count,
                                'other_range':other_range,'condition':bool(value <= test['threshold'] and other_range >= test['minimum_other_range'])})
                continue
            elif metric=='trend':
                mean=float(np.mean(signal[valid]))
                if len(history)<2: return {'trend_mean':mean,'value':None}
                previous=history[-2:]
                cycle=int(flight['cycle'][0])
                if [x['cycle'] for x in previous] != [cycle-2,cycle-1]: return {'trend_mean':mean,'value':None}
                value=abs((mean-previous[0]['trend_mean'])/2.0)
                trend_inputs = previous + [{'cycle':cycle,'trend_mean':mean,'flight_id':str(flight['flight_id'][0]),'timestamp':iso(flight['timestamp'][-1])}]
            else: raise ValueError('unsupported flight metric')
        valid_count=min(valid_count,count)
        results.append({'signal':test['signal'],'metric':metric,'value':value,'valid_samples':count,
                        'condition':bool(compare(value,test['operator'],test['threshold']))})
    if size < rule['persistence']['minimum_valid_samples']: return None
    result={'flight_id':str(flight['flight_id'][0]),'cycle':int(flight['cycle'][0]),
            'timestamp':iso(flight['timestamp'][-1]),'valid_samples':valid_count,
            'sample_count':size,'conditions':results,'qualifies':all(x['condition'] for x in results),
            'reference_ood_count':int(np.count_nonzero(flight['reference_ood']))}
    if tests[0]['metric']=='trend':
        result['trend_mean']=float(np.mean(signal[valid]))
        result['conditions'][0]['input_flights']=trend_inputs
    return result


def flight_rule_step(rule, flight, state):
    history=state.setdefault('history',[])
    feature=flight_features(rule,flight,history)
    cycle=int(flight['cycle'][0])
    if feature is not None and 'trend_mean' in feature:
        observations=sample_evidence(flight,range(len(flight['timestamp'])),rule)
        if 'conditions' in feature:
            feature['conditions'][0]['input_flights'][-1]['observations']=observations
        history.append({'cycle':cycle,'trend_mean':feature['trend_mean'], 'flight_id':str(flight['flight_id'][0]),
                        'timestamp':iso(flight['timestamp'][-1]),'observations':observations})
        history[:]=history[-3:]
    elif feature is None:
        history.clear()
    if feature is None or feature.get('value','sentinel') is None:
        state['pending']=[]
        active=state.get('active')
        if active is not None:
            active['termination_time']=iso(flight['timestamp'][-1])
            active['termination_reason']='insufficient_data'
            state['active']=None
            return [active]
        return []
    if feature['qualifies']:
        feature['observations']=sample_evidence(flight,range(len(flight['timestamp'])),rule)
    pending=state.setdefault('pending',[]); active=state.get('active'); closed=[]
    if feature['qualifies']:
        if active is None:
            if pending and feature['cycle'] != pending[-1]['cycle']+1: pending.clear()
            pending.append(feature)
            need=rule['persistence']['consecutive_flights']
            if len(pending)>=need:
                first=pending[-need:]
                active=event_base(rule,flight,datetime.fromisoformat(first[0]['timestamp'].replace('Z','+00:00')),
                                  flight['timestamp'][-1],first.copy())
                active['first_flight_id']=first[0]['flight_id']
                active['peak']={'signal':first[-1]['conditions'][0]['signal'], 'value':first[-1]['conditions'][0]['value'], 'timestamp':first[-1]['timestamp']}
                active['qualifying_count']=len(first)
                active['qualifying_points']=[{'timestamp':item['timestamp'],'value':item['conditions'][0]['value'],'flight_id':item['flight_id']} for item in first]
                state['active']=active; pending.clear()
        else:
            active['last_qualifying_time']=feature['timestamp']
            active['flight_end_time']=feature['timestamp']
            active['last_flight_id']=feature['flight_id']
            active['qualifying_count']+=1
            active['qualifying_points'].append({'timestamp':feature['timestamp'],'value':feature['conditions'][0]['value'],'flight_id':feature['flight_id']})
            is_higher = feature['conditions'][0]['value'] > active['peak']['value']
            is_lower = feature['conditions'][0]['value'] < active['peak']['value']
            if (rule['condition']['all'][0]['operator'] in ('>','>=') and is_higher) or (rule['condition']['all'][0]['operator'] in ('<','<=') and is_lower):
                active['peak']={'signal':feature['conditions'][0]['signal'],'value':feature['conditions'][0]['value'],'timestamp':feature['timestamp']}
    else:
        pending.clear()
        if active is not None:
            feature['observations']=sample_evidence(flight,range(len(flight['timestamp'])),rule)
            active['recovery_time']=feature['timestamp']; active['recovery_evidence']=[feature]; active['termination_time']=feature['timestamp']
            active['termination_reason']='observed_recovery'; closed.append(active); state['active']=None
    return closed


def split_flights(table):
    data=table.to_pydict()
    ids=np.asarray(data['flight_id'])
    if not len(ids): return []
    boundaries=np.r_[0,np.flatnonzero(ids[1:]!=ids[:-1])+1,len(ids)]
    return [{key:np.asarray(value[start:end]) for key,value in data.items()}
            for start,end in zip(boundaries[:-1],boundaries[1:])]


def evaluate_engine(table, rules, engine_model='generic-high-bypass-twin-spool'):
    rules=[rule for rule in rules if rule['applicability']['engine_model'] == engine_model]
    flights=split_flights(table); states={}; events=[]
    last_cycle=0
    for flight in flights:
        if int(flight['cycle'][0]) <= last_cycle: raise ValueError('flights are not in ascending cycle order')
        last_cycle=int(flight['cycle'][0])
        times=flight['timestamp']
        if any(b<=a for a,b in zip(times,times[1:])): raise ValueError('timestamps not strictly increasing')
        for rule in rules:
            if iso(times[-1]) < rule['effective_from']: continue
            if rule['scope']=='sample':
                # The effective time also applies to individual samples.
                if iso(times[0]) < rule['effective_from']: continue
                events.extend(sample_events(rule,flight))
            else:
                events.extend(flight_rule_step(rule,flight,states.setdefault(rule['rule_id'],{})))
    for state in states.values():
        if state.get('active') is not None:
            state['active']['termination_reason']='last_completed_flight_without_recovery'
            events.append(state['active'])
    events.sort(key=lambda e:(e['trigger_time'],e['rule_id'],e['event_id']))
    previous={}
    advisories={}
    rule_map={rule['rule_id']:rule for rule in rules}
    for event in events:
        earlier=previous.get(event['rule_id'])
        event['occurrence_index']=earlier['occurrence_index']+1 if earlier else 1
        event['previous_event_id']=earlier['event_id'] if earlier else None
        event['recurrence_after_recovery']=bool(earlier and earlier['recovery_time'] and earlier['recovery_time'] <= event['onset_time'])
        event['escalates_event_id']=None
        key=(event['flight_id'],rule_map[event['rule_id']]['primary_signal'])
        if event['category']=='ADVISORY':
            advisories[key]=event
        elif rule_map[event['rule_id']]['kind'] in ('corroborated','difference') and key in advisories:
            candidate=advisories[key]
            if (rule_map[candidate['rule_id']]['kind'] in ('residual','difference') and
                (not candidate['recovery_time'] or candidate['recovery_time'] >= event['trigger_time'])):
                event['escalates_event_id']=candidate['event_id']
        previous[event['rule_id']]=event
    return events
