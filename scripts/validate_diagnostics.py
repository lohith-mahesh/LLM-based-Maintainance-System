"""Independently audit stored trigger observations and evaluate fleet behavior.

Only this evaluation script accesses simulation ground truth, and only after
operational execution has completed. It never feeds labels to the evaluator.
"""
from collections import Counter,defaultdict
from datetime import datetime,timedelta,timezone
import json
import math
import os
from pathlib import Path
import sys
import time

import numpy as np
import pyarrow.parquet as pq
from jsonschema import Draft202012Validator,FormatChecker

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from diagnostics.access import DiagnosticsAccess,timestamp
from diagnostics.catalogue import load_rules,validate_catalogue
from diagnostics.correlation import signal_names
from diagnostics.evaluator import iso,number,identifier,sample_condition,flight_features,split_flights
from diagnostics.evidence import computed_result,assemble

DIAG=ROOT/'data/processed/diagnostics_v1'
FLEET=ROOT/'data/processed/fleet_v1'
TRUTH=ROOT/'evaluation/ground_truth/fleet_v1'
OUT=ROOT/'evaluation/ground_truth/phase_03_validation.json'


def rows(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def validate_trace(trace, lookup, data, trigger):
    for item in trace:
        if timestamp(item['timestamp']) > timestamp(trigger): raise AssertionError('future trigger evidence')
        key=(item['flight_id'],item['timestamp'])
        if key not in lookup: raise AssertionError('trigger sample is not historical telemetry')
        i=lookup[key]
        if bool(data['reference_ood'][i]) != item['reference_ood']: raise AssertionError('reference flag mismatch')
        for name,value in {**item['inputs'],**item['signal_context']}.items():
            expected=number(data[name][i])
            if expected is None and value is None: continue
            if expected is None or value is None or not math.isclose(value,expected,rel_tol=1e-8,abs_tol=1e-9):
                raise AssertionError(f'trigger value mismatch: {name}')


def main():
    start=time.monotonic(); rules=load_rules(); validate_catalogue(rules)
    rule_map={r['rule_id']:r for r in rules}
    manifest=json.loads((DIAG/'manifest.json').read_text())
    event_validator=Draft202012Validator(json.loads((ROOT/'engineering/schemas/diagnostic_event.schema.json').read_text()),format_checker=FormatChecker())
    incident_validator=Draft202012Validator(json.loads((ROOT/'engineering/schemas/diagnostic_incident.schema.json').read_text()),format_checker=FormatChecker())
    schema=pq.read_schema(FLEET/'telemetry/ENG-001.parquet').names
    columns={'timestamp','flight_id','reference_ood'}
    for rule in rules:
        for name in rule['input_signals']:
            columns.add(name)
            if name.startswith('z_'):
                columns.update(prefix+name[2:] for prefix in ('measured_','expected_') if prefix+name[2:] in schema)
    states=pq.read_table(TRUTH/'fault_states.parquet').to_pylist()
    active=defaultdict(set)
    for state in states:
        if state['severity']>0: active[(state['engine_id'],state['cycle'])].add(state['fault_id'])
    assignments=json.loads((TRUTH/'assignments.json').read_text())
    faults={f['id']:set(f['effects']) for f in json.loads((ROOT/'engineering/fault_models.json').read_text())['items']}
    category=Counter(); subsystem=Counter(); by_rule=Counter(); healthy=Counter(); healthy_rules=Counter()
    event_sets=defaultdict(set); matched_faults=defaultdict(int); matched_fault_cycles=set(); event_ids=set(); incident_count=0; escalations=0; recurrences=0
    criteria=[('tier1_advisory',lambda e:e['category']=='ADVISORY' and e['tier']==1),
              ('tier3_advisory',lambda e:e['category']=='ADVISORY' and e['tier']==3),
              ('tier1_alert',lambda e:e['category']=='ALERT' and e['tier']==1),
              ('tier3_alert',lambda e:e['category']=='ALERT' and e['tier']==3),
              ('lubrication',lambda e:e['subsystem']=='lubrication'),
              ('mechanical',lambda e:e['subsystem']=='mechanical'),
              ('instrumentation',lambda e:e['subsystem']=='instrumentation'),
              ('recurrence_after_observed_recovery',lambda e:e['recurrence_after_recovery'])]
    chosen_scenarios={}
    sample_event=None
    for engine in sorted(assignments):
        table=pq.read_table(FLEET/'telemetry'/f'{engine}.parquet',columns=sorted(columns))
        data=table.to_pydict()
        lookup={(fid,iso(ts)):i for i,(fid,ts) in enumerate(zip(data['flight_id'],data['timestamp']))}
        events=rows(DIAG/'events'/f'{engine}.jsonl'); incidents=rows(DIAG/'incidents'/f'{engine}.jsonl')
        local={event['event_id']:event for event in events}
        for event in events:
            event_validator.validate(event)
            rule=rule_map[event['rule_id']]
            assert event['rule_version']==rule['version'] and event['rule_fingerprint']==rule['fingerprint']
            assert event['expression']==rule['expression'] and event['thresholds']==rule['condition']['all']
            assert event['engine_id']==engine and event['event_id'] not in event_ids
            assert event['event_id']==identifier(rule,engine,event['trigger_time'])
            assert event['evidence'][0]['timestamp']==event['onset_time']
            assert event['evidence'][-1]['timestamp']==event['trigger_time']
            event_ids.add(event['event_id']); assert event['provenance']=='historical_5min_telemetry'
            assert event['onset_time'] <= event['trigger_time'] <= event['last_qualifying_time']
            assert event['trigger_time'] >= rule['effective_from']
            if event['recovery_time']:
                assert event['recovery_time'] >= event['last_qualifying_time']
                assert event['termination_time']==event['recovery_time'] and event['recovery_evidence']
                recovery={**event,'evidence':event['recovery_evidence']}
                check=computed_result(recovery,rule)
                assert all(not item['qualifies'] for item in check['results'])
                assert event['recovery_evidence'][-1]['timestamp']==event['recovery_time']
                if rule['scope']=='sample':
                    assert len(event['recovery_evidence'])==rule['recovery']['consecutive_valid_samples']
                    assert all((timestamp(b['timestamp'])-timestamp(a['timestamp'])).total_seconds()==300
                               for a,b in zip(event['recovery_evidence'],event['recovery_evidence'][1:]))
            else:
                assert event['recovery_evidence'] is None
            assert computed_result(event,rule)['all_trigger_observations_qualify']
            for evidence in event['evidence']:
                if rule['scope']=='sample':
                    validate_trace([evidence],lookup,data,event['trigger_time'])
                else:
                    validate_trace(evidence['observations'],lookup,data,event['trigger_time'])
                    for feature in evidence['conditions']:
                        for previous in feature.get('input_flights',[]):
                            validate_trace(previous['observations'],lookup,data,event['trigger_time'])
            if rule['scope']=='sample':
                obs=event['evidence']
                assert len(obs)==rule['persistence']['consecutive_samples']
                assert all((timestamp(b['timestamp'])-timestamp(a['timestamp'])).total_seconds()==300 for a,b in zip(obs,obs[1:]))
                assert len({x['flight_id'] for x in obs})==1
            else:
                assert len(event['evidence'])==rule['persistence']['consecutive_flights']
                assert all(item['timestamp']<=event['trigger_time'] for item in event['evidence'])
            for evidence in event['recovery_evidence'] or []:
                if rule['scope']=='sample': validate_trace([evidence],lookup,data,event['recovery_time'])
                else:
                    validate_trace(evidence['observations'],lookup,data,event['recovery_time'])
                    for feature in evidence['conditions']:
                        for previous in feature.get('input_flights',[]):validate_trace(previous['observations'],lookup,data,event['recovery_time'])
            if event['previous_event_id']:
                previous=local[event['previous_event_id']]
                assert previous['rule_id']==event['rule_id'] and previous['trigger_time']<=event['trigger_time']
                assert event['occurrence_index']==previous['occurrence_index']+1
                if event['recurrence_after_recovery']:
                    assert previous['recovery_time'] and previous['recovery_time']<=event['onset_time']
                    recurrences+=1
            if event['escalates_event_id']:
                previous=local[event['escalates_event_id']]
                assert event['category']=='ALERT' and previous['category']=='ADVISORY'
                assert previous['flight_id']==event['flight_id'] and previous['trigger_time']<=event['trigger_time']
                assert rule_map[previous['rule_id']]['primary_signal']==rule['primary_signal']
                escalations+=1
            category[(event['category'],event['tier'])]+=1; subsystem[event['subsystem']]+=1; by_rule[event['rule_id']]+=1
            event_sets[event['rule_id']].add((engine,event['flight_id']))
            if sample_event is None:
                sample_event=event
            for label,predicate in criteria:
                if label not in chosen_scenarios and predicate(event):
                    chosen_scenarios[label]={'kind':label,'engine_id':event['engine_id'],
                        'event_id':event['event_id'],'incident_id':event['incident_id']}
            if not assignments[engine]:
                healthy[(event['category'],event['tier'])]+=1
                healthy_rules[event['rule_id']]+=1
            cycle=int(event['flight_id'].split('-F')[-1])
            signals=signal_names(rule)
            for fid in active.get((engine,cycle),set()):
                if signals & faults[fid]: matched_faults[fid]+=1
            for point in event['qualifying_points']:
                observed_cycle=int(point['flight_id'].split('-F')[-1])
                for fid in active.get((engine,observed_cycle),set()):
                    if signals & faults[fid]:
                        matched_fault_cycles.add((engine,observed_cycle,fid))
        linked=[]
        for incident in incidents:
            incident_validator.validate(incident)
            assert incident['engine_id']==engine and incident['anchor_event_id'] in incident['event_ids']
            anchor=local[incident['anchor_event_id']]
            for event_id in incident['event_ids']:
                item=local[event_id]; linked.append(event_id)
                assert item['incident_id']==incident['incident_id'] and item['flight_id']==anchor['flight_id']
                elapsed=(timestamp(item['trigger_time'])-timestamp(anchor['trigger_time'])).total_seconds()
                assert 0<=elapsed<=7200
                if event_id != anchor['event_id']:
                    reason=incident['correlation_rationale'][event_id]
                    actual_signals=signal_names(rule_map[item['rule_id']]) & signal_names(rule_map[anchor['rule_id']])
                    actual_components=set(rule_map[item['rule_id']]['component_ids']) & set(rule_map[anchor['rule_id']]['component_ids'])
                    assert actual_signals or actual_components
                    assert set(reason['shared_signals'])==actual_signals and set(reason['shared_components'])==actual_components
        assert len(linked)==len(events) and len(set(linked))==len(events)
        incident_count+=len(incidents)
        if int(engine[-3:])%20==0: print('audited',engine,flush=True)
    assert len(event_ids)==manifest['events'] and incident_count==manifest['incidents']
    access=DiagnosticsAccess(); current=[]; active_categories=Counter(); engine_cutoffs={}
    multi_incident_scenario=None
    for engine in sorted(assignments):
        last=pq.read_table(FLEET/'telemetry'/f'{engine}.parquet',columns=['timestamp']).column('timestamp')[-1].as_py()
        cutoff=last.replace(tzinfo=timezone.utc); engine_cutoffs[engine]=cutoff
        summary=access.engine_summary(engine,cutoff); current.append(summary)
        page=access.events(engine,cutoff,status='active',limit=200)
        if page['total']>200: raise AssertionError('active pagination limit exceeded')
        active_categories.update((e['category'],e['tier']) for e in page['items'])
        if multi_incident_scenario is None and len({e['incident_id'] for e in page['items']}) >= 2 and len({e['subsystem'] for e in page['items']}) >= 2:
            multi_incident_scenario={'kind':'multiple_active_incidents','engine_id':engine,
                'incident_ids':sorted({e['incident_id'] for e in page['items']})[:3]}
    overlaps=[]
    for i,a in enumerate(rules):
        for b in rules[i+1:]:
            left,right=event_sets[a['rule_id']],event_sets[b['rule_id']]
            if left and right:
                score=len(left & right)/len(left | right)
                if score>=0.9: overlaps.append({'rule_a':a['rule_id'],'rule_b':b['rule_id'],'jaccard_engine_flight':score,'left':len(left),'right':len(right)})
    overlaps.sort(key=lambda x:(-x['jaccard_engine_flight'],x['rule_a'],x['rule_b']))
    all_fault_cycles={(engine,cycle,fid) for (engine,cycle),fault_ids in active.items() for fid in fault_ids}
    without_overlap=sorted(all_fault_cycles-matched_fault_cycles)
    dependency_groups=defaultdict(list)
    for rule in rules:
        dependency_groups[tuple(rule['input_signals'])].append(rule['rule_id'])
    shared_dependencies=[members for members in dependency_groups.values() if len(members)>1]
    # Actual healthy-engine observations are evaluation-only; the fixed pre-fleet
    # calibration was generated independently and has not been tuned on these.
    healthy_ids=[engine for engine in sorted(assignments) if not assignments[engine]]
    calibration=json.loads((ROOT/'diagnostics/calibration.json').read_text())
    healthy_quantiles={}
    for channel,details in calibration['channels'].items():
        vals=[]
        for engine in healthy_ids:
            data=pq.read_table(FLEET/'telemetry'/f'{engine}.parquet',columns=['z_'+channel,'reference_ood']).to_pydict()
            a=np.asarray(data['z_'+channel],dtype=float);valid=np.isfinite(a)&~np.asarray(data['reference_ood'],dtype=bool)
            vals.extend(np.abs(a[valid]).tolist())
        healthy_quantiles[channel]={'samples':len(vals),'absolute_q999':float(np.quantile(vals,0.999)),
                                    'fixed_threshold':details['threshold']}
    # A neutral index is selected solely from operational event characteristics.
    scenarios=[]
    no_active=next((x for x in current if x['active_events']==0),None)
    if no_active: scenarios.append({'kind':'no_active_events','engine_id':no_active['engine_id']})
    scenarios.extend(chosen_scenarios[label] for label,_ in criteria if label in chosen_scenarios)
    if multi_incident_scenario:
        scenarios.append(multi_incident_scenario)
    two_or_three=next((entry for entry in current if entry['distinct_active_rules'] in (2,3)),None)
    if two_or_three:
        scenarios.append({'kind':'two_or_three_active_rules','engine_id':two_or_three['engine_id'],
                          'distinct_active_rules':two_or_three['distinct_active_rules']})
    # Assess real observed T30 missingness; the scenario metadata contains no
    # hidden fault assignments or evaluation labels.
    missing_ids={rule['rule_id'] for rule in rules if rule['kind']=='missing'}
    interval_found=None
    for engine in sorted(assignments):
        if interval_found:
            break
        for event in rows(DIAG/'events'/f'{engine}.jsonl'):
            if event['rule_id'] not in missing_ids:
                continue
            cutoff=timestamp(event['trigger_time'])+timedelta(days=2)
            package=assemble(engine,cutoff,event_id=event['event_id'],max_events=1,max_maintenance=1,access=access)
            status=next(item['status'] for item in package['conditional_intervals'] if item['interval_id']=='INT-77-001')
            if status=='applicable':
                interval_found={'kind':'conditional_interval_applicable','engine_id':engine,'event_id':event['event_id'],
                                'interval_id':'INT-77-001','cutoff':cutoff.isoformat()}
                scenarios.append(interval_found)
                immediate=assemble(engine,timestamp(event['trigger_time']),event_id=event['event_id'],max_events=1,max_maintenance=1,access=access)
                initial=next(item['status'] for item in immediate['conditional_intervals'] if item['interval_id']=='INT-77-001')
                if initial in ('not_applicable','insufficient_evidence'):
                    scenarios.append({'kind':'conditional_interval_'+initial,'engine_id':engine,'event_id':event['event_id'],
                                      'interval_id':'INT-77-001','cutoff':event['trigger_time']})
                break
    isolated_found=set()
    for entry in current:
        if entry['distinct_active_rules'] != 1:
            continue
        engine=entry['engine_id']; cutoff=engine_cutoffs[engine]
        active_events=access.events(engine,cutoff,status='active',limit=200)['items']
        for category_name in ('ADVISORY','ALERT'):
            choice=next((item for item in active_events if item['category']==category_name),None)
            label='isolated_'+category_name.lower()
            if choice and label not in isolated_found:
                scenarios.append({'kind':label,'engine_id':engine,'event_id':choice['event_id'],
                                  'incident_id':choice['incident_id'],'cutoff':cutoff.isoformat()})
                isolated_found.add(label)
        if len(isolated_found)==2:
            break
    correlated=None
    for engine in sorted(assignments):
        if correlated:
            break
        for incident in rows(DIAG/'incidents'/f'{engine}.jsonl'):
            if len(incident['event_ids']) >= 2:
                correlated={'kind':'correlated_observations','engine_id':engine,
                            'incident_id':incident['incident_id'],'event_id':incident['anchor_event_id']}
                scenarios.append(correlated)
                break
    # The relationship here is temporal only; it does not claim that the work
    # succeeded or caused the subsequent event.
    maintenance=pq.read_table(FLEET/'maintenance.parquet').to_pylist()
    records_by_engine=defaultdict(list)
    for record in maintenance:
        if record['outcome']=='follow_up': records_by_engine[record['engine_id']].append(record)
    after_work=None
    for engine in sorted(records_by_engine):
        if after_work:
            break
        for event in rows(DIAG/'events'/f'{engine}.jsonl'):
            prior=next((record for record in records_by_engine[engine] if record['timestamp'] <= timestamp(event['trigger_time'])),None)
            if prior:
                after_work={'kind':'event_after_maintenance_followup','engine_id':engine,
                            'event_id':event['event_id'],'record_id':prior['record_id']}
                scenarios.append(after_work)
                break
    target=min(current,key=lambda x:abs(x['distinct_active_rules']-15))
    scenarios.append({'kind':'multiple_active_rules','engine_id':target['engine_id'],'distinct_active_rules':target['distinct_active_rules']})
    (DIAG/'demonstration_scenarios.json').write_text(json.dumps({'schema_version':'1.0','scenarios':scenarios},indent=2)+'\n')
    first_table=pq.read_table(FLEET/'telemetry'/f"{sample_event['engine_id']}.parquet",columns=sorted(columns | {'engine_id','aircraft_id','cycle'}))
    first_flight=split_flights(first_table)[0]
    feature_times=[]
    for _ in range(5):
        tick=time.monotonic()
        for rule in rules:
            if rule['scope']=='sample': sample_condition(rule,first_flight)
            else: flight_features(rule,first_flight,[])
        feature_times.append((time.monotonic()-tick)*1000)
    query_times=[]; sample_engine=sample_event['engine_id'];cutoff=engine_cutoffs[sample_engine]
    for _ in range(5):
        tick=time.monotonic();access.events(sample_engine,cutoff,limit=25);query_times.append((time.monotonic()-tick)*1000)
    chosen=sample_event; event_cutoff=timestamp(chosen['trigger_time'])
    tick=time.monotonic(); package=assemble(sample_engine,event_cutoff,event_id=chosen['event_id'],access=access); package_ms=(time.monotonic()-tick)*1000
    assert package['provenance']=='historical_5min_telemetry'
    result={'schema_version':'1.0','events':len(event_ids),'incidents':incident_count,'event_counts_by_category_tier':{f'{k[0]}_T{k[1]}':v for k,v in category.items()},
            'events_by_subsystem':dict(subsystem),'events_by_rule':dict(by_rule),'rules_triggered':len(by_rule),
            'rules_scenario_only':[r['rule_id'] for r in rules if r['rule_id'] not in by_rule],
            'current_active_events':sum(x['active_events'] for x in current),'current_resolved_events':sum(x['resolved_events'] for x in current),
            'current_historical_unresolved_events':sum(x['historical_unresolved_events'] for x in current),
            'engines_without_active':sum(x['distinct_active_rules']==0 for x in current),
            'active_rule_distribution':dict(Counter(str(x['distinct_active_rules']) for x in current)),
            'maximum_active_rules':max(x['distinct_active_rules'] for x in current),
            'current_active_category_tier':{f'{k[0]}_T{k[1]}':v for k,v in active_categories.items()},
            'healthy_engine_count':len(healthy_ids),'healthy_engine_events':{f'{k[0]}_T{k[1]}':v for k,v in healthy.items()},
            'healthy_engine_events_by_rule':dict(healthy_rules),
            'healthy_engines_with_active':sum(x['active_events']>0 for x in current if x['engine_id'] in healthy_ids),
            'faults_with_observable_rule_overlap':sum(bool(matched_faults[fid]) for fid in faults),
            'faults_without_observable_rule_overlap':[fid for fid in faults if not matched_faults[fid]],
            'fault_event_overlap_counts':dict(matched_faults),
            'active_fault_engine_cycles':len(all_fault_cycles),
            'fault_engine_cycles_with_observable_event_overlap':len(matched_fault_cycles),
            'fault_engine_cycles_without_observable_event_overlap':len(without_overlap),
            'example_unmatched_fault_cycle':list(without_overlap[0]) if without_overlap else None,
            'shared_feature_dependency_groups':shared_dependencies,'high_overlap_pairs':overlaps,
            'escalation_links':escalations,'recurrences_after_observed_recovery':recurrences,
            'healthy_evaluation_quantiles':healthy_quantiles,'representative_flight_feature_ms':feature_times,
            'query_ms':query_times,'evidence_package_ms':package_ms,
            'operational_bytes':sum((Path(d)/f).stat().st_size for d,_,fs in os.walk(DIAG) for f in fs),
            'audit_seconds':round(time.monotonic()-start,2)}
    OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('events_by_rule','fault_event_overlap_counts','high_overlap_pairs','healthy_evaluation_quantiles','shared_feature_dependency_groups','example_unmatched_fault_cycle')},indent=2))
    print('high overlap pairs',len(overlaps),'top',overlaps[:5])


if __name__=='__main__': main()
