"""Deterministic, source-bound investigation facts; no simulator ground truth."""
from __future__ import annotations
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

ROOT=Path(__file__).resolve().parents[1]
REGISTRY_VERSION='1.0'

class EngineeringFact(BaseModel):
    model_config=ConfigDict(extra='forbid')
    fact_id:str
    fact_type:str
    engine_id:str
    event_id:str|None=None
    signal:str|None=None
    component_id:str|None=None
    task_id:str|None=None
    timestamp:str|None=None
    time_range:dict[str,str]|None=None
    cutoff:str
    value:Any
    units:str|None=None
    operator:str|None=None
    threshold:float|None=None
    comparison_result:bool|None=None
    source_evidence_id:str
    limitations:list[str]=Field(default_factory=list)
    details:dict=Field(default_factory=dict)
    synthetic:Literal[True]=True
    schema_version:Literal['1.0']='1.0'

@lru_cache(maxsize=1)
def sensors():
    return {x['name']:x for x in json.loads((ROOT/'engineering/sensors.json').read_text())['items']}

@lru_cache(maxsize=1)
def components():
    systems=json.loads((ROOT/'engineering/components.json').read_text())['systems']
    return {c['id']:{'component_name':c['name'],'subsystem_id':s['id'],'subsystem_name':s['name']}
            for s in systems for c in s['components']}

def mentioned_signals(text):
    text=re.sub(r'\b(?:measured_|expected_|z_|residual_|relative_)','',str(text),flags=re.I)
    found=[]
    for name in sensors():
        pattern=r'(?<![A-Za-z0-9])'+re.escape(name).replace('_',r'[ _]')+r'(?![A-Za-z0-9])'
        if re.search(pattern,text,flags=re.I):found.append(name)
    return sorted(set(found))

def mentioned_components(text):
    found=[]
    for identifier,component in components().items():
        name=component['component_name'].strip().rstrip('.')
        if len(name)>=5 and re.search(r'(?<![A-Za-z0-9])'+re.escape(name)+r'(?![A-Za-z0-9])',str(text),flags=re.I):found.append(identifier)
    return sorted(set(found))

def signal_metadata(column):
    for prefix in ('measured_','expected_','residual_','relative_','z_'):
        if column.startswith(prefix):
            name=column[len(prefix):];sensor=sensors().get(name)
            if not sensor:return name,None,None
            unit='standardized residual' if prefix=='z_' else ('percent' if prefix=='relative_' else sensor['units'])
            return name,unit,sensor.get('component_id')
    return column,None,None

def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)

def registry(package):
    engine=package['engine_context']['engine_id'];cutoff=package['cutoff'];result=[]
    source_ids={c['evidence_id'] for c in package['citations']}
    def add(kind,source,value,**fields):
        if source not in source_ids: raise ValueError('Fact source evidence is unavailable')
        item={'fact_type':kind,'engine_id':engine,'cutoff':cutoff,'value':value,'source_evidence_id':source,**fields}
        digest=hashlib.sha256(_canonical(item).encode()).hexdigest()[:20].upper()
        fact=EngineeringFact(fact_id='FACT-'+digest,**item).model_dump()
        if fact not in result:result.append(fact)
    ctx=next(c for c in package['citations'] if c['source_type']=='engine_context')
    add('engine_context',ctx['evidence_id'],package['engine_context'],limitations=['Synthetic age and cycles at this cutoff; baseline differs from represented cycles.'])
    rules={r['rule_id']:r for r in package['rules']};computations={r['event_id']:r for r in package['computed_results']}
    for event in package['events']:
        eid=event['event_id'];rule=rules[event['rule_id']];rid=rule['rule_id']
        add('diagnostic_category',eid,event['category'],event_id=eid,timestamp=event['trigger_time'])
        add('diagnostic_tier',eid,event['tier'],event_id=eid,timestamp=event['trigger_time'])
        add('related_diagnostic_event',eid,{'title':event['title'],'category':event['category'],'tier':event['tier'],'subsystem':event['subsystem']},event_id=eid,timestamp=event['trigger_time'])
        add('diagnostic_rule',rid,rule['expression'],event_id=eid,details={'rule_version':rule['version'],'rule_fingerprint':rule['fingerprint']})
        add('persistence_observation',eid,{'qualifying_count':event['qualifying_count'],'observed_span_seconds':event['qualifying_observation_span_seconds'],'requirement':event['persistence']},event_id=eid,time_range={'start':event['onset_time'],'end':event['last_qualifying_time']},limitations=['Observations at sample times do not establish continuous persistence.'])
        for task in rule['maintenance_tasks']:
            add('applicable_task_reference',rid,task,event_id=eid,task_id=task,limitations=['A linked synthetic task is an investigation reference, not a confirmed diagnosis or maintenance authorization.'])
        for observation in event['evidence']:
            when=observation['timestamp'];context=observation.get('signal_context',{})
            for column,value in context.items():
                if value is None:continue
                name,unit,component=signal_metadata(column)
                if column.startswith(('measured_','expected_','z_')):
                    kind={'measured_':'measurement','expected_':'expected_reference','z_':'standardized_residual'}[next(x for x in ('measured_','expected_','z_') if column.startswith(x))]
                    add(kind,eid,value,event_id=eid,signal=name,units=unit,component_id=component,timestamp=when,details={'field':column,'flight_id':observation['flight_id']})
            for column,value in context.items():
                if not column.startswith('measured_') or value is None:continue
                name=column[len('measured_'):];expected=context.get('expected_'+name)
                if expected is None:continue
                _,unit,component=signal_metadata(column);absolute=float(value)-float(expected)
                add('absolute_residual',eid,absolute,event_id=eid,signal=name,component_id=component,units=unit,timestamp=when,details={'computation':'measured minus expected','flight_id':observation['flight_id']})
                if abs(float(expected))>1e-6:
                    add('relative_residual',eid,100*absolute/abs(float(expected)),event_id=eid,signal=name,component_id=component,units='percent',timestamp=when,details={'computation':'100 × (measured − expected) / |expected|','flight_id':observation['flight_id']})
            add('reference_support',eid,{'outside_reference_support':observation.get('reference_ood'),
                                         'out_of_support_observation_count':observation.get('reference_ood_count')},
                event_id=eid,timestamp=when,limitations=['Within support does not validate the model.'])
            add('data_quality',eid,{'missing_required_inputs':[key for key,val in observation.get('inputs',{}).items() if val is None]},event_id=eid,timestamp=when)
        computation=computations[eid]
        for observation in computation['results']:
            for index,metric in enumerate(observation['metrics']):
                name,_,component=signal_metadata(metric['signal']);unit=rule['threshold_units'][index]
                add('threshold_comparison',computation['result_id'],metric['value'],event_id=eid,signal=name,component_id=component,
                    timestamp=observation['timestamp'],units=unit,operator=metric['operator'],threshold=metric['threshold'],
                    comparison_result=metric['qualifies'],details={'metric':metric['metric'],'field':metric['signal'],'flight_id':observation['flight_id']},
                    limitations=['A satisfied condition does not identify a mechanical cause.'])
    for window in package['telemetry_windows']:
        source=next((c['evidence_id'] for c in package['citations'] if c['source_type']=='telemetry' and c['start']==window['start'] and c['end']==window['end']),None)
        if not source:continue
        for column,statistics in window['statistics'].items():
            name,unit,component=signal_metadata(column)
            add('signal_statistic',source,statistics,signal=name,units=unit,component_id=component,
                time_range={'start':window['start'],'end':window['end']},details={'field':column},
                limitations=['Statistics describe available sampled observations and are not fault probabilities.'])
    for rec in package['maintenance']:
        # No measurement is parsed from free-form prose. The recorded wording and entity identifiers remain intact.
        mentioned=mentioned_signals(rec['findings'])
        common={'component_id':rec['component_id'],'task_id':rec['task_id'],'timestamp':rec['timestamp'],
                'details':{'record_id':rec['record_id'],'observed_flight_id':rec.get('observed_flight_id'),'related_record_id':rec.get('related_record_id'),'record_status':rec['status'],**components().get(rec['component_id'],{})},
                'limitations':['The narrative is recorded evidence; it does not establish an unmodeled physical finding or intervention outcome.']}
        add('maintenance_reason',rec['record_id'],rec['reason'],**common)
        add('maintenance_observation',rec['record_id'],rec['findings'],signal=mentioned[0] if len(mentioned)==1 else None,**common)
        add('maintenance_action',rec['record_id'],rec['action'],**common)
        if rec.get('outcome')=='follow_up': add('maintenance_follow_up',rec['record_id'],rec['findings'],**common)
    for section in package['manual_sections']:
        add('manual_relationship',section['section_id'],section['title'],details={'document_id':section['document_id'],'section_id':section['section_id'],'revision':section['revision']},limitations=['Synthetic reference; applicability does not prove a cause.'])
    for interval in package['conditional_intervals']:
        value={k:interval[k] for k in ('status','reason','value','units','task_id','section_id','revision') if k in interval}
        add('conditional_interval_assessment',interval['interval_id'],value,limitations=['Synthetic inspection interval only; no safe continued-flight duration or remaining life.'])
    return {'schema_version':REGISTRY_VERSION,'engine_id':engine,'cutoff':cutoff,'facts':result}

class FactClaim(BaseModel):
    model_config=ConfigDict(extra='forbid')
    fact_ids:list[str]=Field(min_length=1,max_length=6)
    interpretation:str=Field(min_length=5,max_length=1000)
    relationship:Literal['supports','contradicts','context','uncertain']
    hypothesis_title:str|None=None
    signal:str|None=None
    field:str|None=None
    component_id:str|None=None
    event_id:str|None=None
    category:Literal['ADVISORY','ALERT']|None=None
    tier:int|None=Field(default=None,ge=1,le=3)
    operator:Literal['<','<=','>','>=']|None=None
    comparison_result:bool|None=None
    units:str|None=None
    maintenance_record_id:str|None=None

def validate_claims(claims,reg):
    lookup={f['fact_id']:f for f in reg['facts']}
    for raw in claims:
        claim=FactClaim.model_validate(raw).model_dump(); facts=[]
        for fid in claim['fact_ids']:
            if fid not in lookup:raise ValueError('Unknown or unavailable fact identifier: '+fid[:80])
            facts.append(lookup[fid])
        def check(key,actual):
            value=claim[key]
            if value is not None and (not actual or any(x!=value for x in actual)):raise ValueError(f'Claim {key} conflicts with referenced facts')
        check('signal',[f['signal'] for f in facts if f['signal'] is not None])
        check('field',[f['details']['field'] for f in facts if f['details'].get('field')])
        check('component_id',[f['component_id'] for f in facts if f['component_id'] is not None])
        check('event_id',[f['event_id'] for f in facts if f['event_id'] is not None])
        check('units',[f['units'] for f in facts if f['units'] is not None])
        check('operator',[f['operator'] for f in facts if f['operator'] is not None])
        check('comparison_result',[f['comparison_result'] for f in facts if f['comparison_result'] is not None])
        check('category',[f['value'] for f in facts if f['fact_type']=='diagnostic_category'])
        check('tier',[f['value'] for f in facts if f['fact_type']=='diagnostic_tier'])
        check('maintenance_record_id',[f['details'].get('record_id') for f in facts if f['details'].get('record_id')])
        # Reject direct textual contradictions of a threshold comparison; other semantics require review.
        lower=claim['interpretation'].lower()
        if re.search(r'\bstatistically significant\b',lower):
            raise ValueError('No statistical significance test is established by this fact')
        if re.search(r'\bno (?:other|additional) (?:channels|sensors|signals)\b',lower):
            raise ValueError('A bounded fact set cannot establish that all other channels were unaffected')
        if re.search(r'\b(?:within|remain within|remains within) (?:the )?(?:expected|historical|normal) (?:bounds|range|limits)\b',lower):
            raise ValueError('No calibrated expected operating bounds are established by this fact')
        if re.search(r'\b(?:previous|prior|earlier) flights\b',lower) and not any(f['fact_type'] in ('trend_statistic','maintenance_comparison') for f in facts):
            raise ValueError('Historical flight comparison requires a computed historical fact')
        if re.search(r'\b(?:no|without|absence of) (?:a )?(?:physical|mechanical) (?:anomaly|fault|failure)\b',lower):
            raise ValueError('Absence of a physical fault is not established by the simulated evidence')
        if re.search(r'\b(?:proves|confirms|establishes)\s+(?:(?:a|the|an)\s+)?(?:mechanical|physical|component)\s+(?:fault|failure|degradation)\b',lower):
            raise ValueError('Observable diagnostic evidence does not confirm a mechanical cause')
        if re.search(r'\b(?:no|without|absence of|stable|flat)\s+(?:a\s+)?trend\b',lower) and not any(f['fact_type']=='trend_statistic' for f in facts):
            raise ValueError('A trend assertion requires a computed trend fact')
        if (re.search(r'\b(?:subsequent|later|following|after) (?:flight|flights|work|maintenance|intervention)\b',lower)
                or re.search(r'\b(?:improved|worsened|recovered)\b',lower)) and not any(f['fact_type'] in ('maintenance_follow_up','maintenance_comparison','trend_statistic') for f in facts):
            raise ValueError('A post-maintenance change requires an actual follow-up or comparison fact')
        named=mentioned_signals(claim['interpretation'])
        bound={f['signal'] for f in facts if f['signal']}
        if named and bound and re.search(r'\b(measured|recorded|observed|reading|measurement|residual)\b',lower) and not set(named).issubset(bound):
            raise ValueError('Interpretation associates a measurement with the wrong sensor')
        for fact in facts:
            if fact['fact_type'] in ('maintenance_observation','maintenance_follow_up') and re.search(r'\b(measured|recorded|observed|reading|measurement)\b',lower):
                names=mentioned_signals(claim['interpretation'])
                if names and (fact['signal'] is None or any(name!=fact['signal'] for name in names)):
                    raise ValueError('Maintenance observation does not support the asserted sensor association')
            if fact['fact_type'].startswith('maintenance_') and re.search(r'\b(record|recorded|inspection|inspected|action)\b',lower):
                ids=mentioned_components(claim['interpretation'])
                if ids and any(identifier!=fact['component_id'] for identifier in ids):
                    raise ValueError('Maintenance record does not support the asserted component association')
        for fact in facts:
            if fact['fact_type']=='threshold_comparison' and fact['comparison_result']:
                if re.search(r'\b(?:exactly|equal to|at) (?:the )?threshold\b',lower) and abs(fact['value']-fact['threshold'])>1e-10:
                    raise ValueError('The verified comparison is not equal to its threshold')
                if fact['operator'] in ('>','>=') and re.search(r'\b(below|less than|under)\b',lower):raise ValueError('Interpretation contradicts threshold direction')
                if fact['operator'] in ('<','<=') and re.search(r'\b(above|greater than|over)\b',lower):raise ValueError('Interpretation contradicts threshold direction')
    return [FactClaim.model_validate(x).model_dump() for x in claims]

def add_computation(package,computed):
    """Bind an analytical result to its stored computation citation."""
    result_id=computed['evidence_id']; params=computed['parameters']
    kinds={'completed_flight_trend':'trend_statistic','compute_signal_trend':'trend_statistic',
           'compute_signal_statistics':'signal_statistic','compare_signals':'cross_sensor_comparison',
           'compare_fleet_baseline':'fleet_comparison','maintenance_comparison':'maintenance_comparison'}
    raw_signal=params.get('signal');signal=signal_metadata(raw_signal)[0] if raw_signal else None
    item={'fact_type':kinds[computed['type']],
          'engine_id':package['engine_context']['engine_id'],'cutoff':package['cutoff'],
          'value':computed['result'],'source_evidence_id':result_id,
          'signal':signal,'units':computed.get('units'),
          'component_id':computed['result'].get('recorded_component_id'),
          'task_id':computed['result'].get('recorded_task_id'),
          'time_range':computed.get('time_range'),
          'limitations':computed['limitations'],'details':{'record_id':params.get('record_id'),'field':raw_signal,'other_signal':params.get('other_signal'),'computation_type':computed['type'],
                                                            'target_id':(package.get('target') or {}).get('id')}}
    identifier='FACT-'+hashlib.sha256(_canonical(item).encode()).hexdigest()[:20].upper()
    fact=EngineeringFact(fact_id=identifier,**item).model_dump()
    if not any(f['fact_id']==identifier for f in package['fact_registry']['facts']):package['fact_registry']['facts'].append(fact)
    if not any(c['evidence_id']==identifier for c in package['citations']):
        package['citations'].append({'source_type':'engineering_fact','evidence_id':identifier,'engine_id':fact['engine_id'],'target_id':package['target']['id']})
    from application import state
    state.put_fact(fact)
    return fact
