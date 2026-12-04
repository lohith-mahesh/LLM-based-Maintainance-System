"""Cutoff-aware, bounded access to generated diagnostic evidence."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import duckdb
from diagnostics.catalogue import load_rules
from simulator.access import FleetAccess, _utc

ROOT=Path(__file__).resolve().parents[1]/'data/processed/diagnostics_v1'
ID=re.compile(r'^EVT-[0-9A-F]{20}$')
INCIDENT=re.compile(r'^INC-[0-9A-F]{20}$')


def timestamp(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)


def read_records(path):
    if not path.exists(): raise FileNotFoundError('diagnostics have not been generated')
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


class DiagnosticsAccess:
    def __init__(self, fleet=None, root=ROOT):
        self.fleet=fleet or FleetAccess(); self.root=Path(root)
        self.rules={r['rule_id']:r for r in load_rules()}
        if not (self.root/'manifest.json').is_file(): raise FileNotFoundError('diagnostics have not been generated')

    def rule(self, rule_id, cutoff, version=None):
        moment=_utc(cutoff).replace(tzinfo=timezone.utc)
        rule=self.rules.get(rule_id)
        if rule is None or timestamp(rule['effective_from']) > moment or (version and version != rule['version']):
            return None
        return deepcopy(rule)

    def _latest_flight(self, engine_id, cutoff):
        engine=self.fleet.engine_lookup(engine_id)
        if engine is None: raise ValueError('engine not found')
        with duckdb.connect() as con:
            row=con.execute('SELECT flight_id FROM read_parquet(?) WHERE aircraft_id=? AND start_time<=? ORDER BY start_time DESC LIMIT 1',
                [str(self.fleet.root/'flights.parquet'),engine['aircraft_id'],_utc(cutoff)]).fetchone()
        return row[0] if row else None

    def _project(self, event, cutoff, latest_flight):
        moment=_utc(cutoff).replace(tzinfo=timezone.utc)
        if timestamp(event['trigger_time']) > moment: return None
        result=deepcopy(event)
        points=[x for x in event['qualifying_points'] if timestamp(x['timestamp']) <= moment]
        if not points: raise ValueError('event has no trigger evidence at cutoff')
        result['qualifying_points']=points
        result['qualifying_count']=len(points)
        result['last_qualifying_time']=points[-1]['timestamp']
        result['qualifying_observation_span_seconds']=(timestamp(points[-1]['timestamp'])-timestamp(points[0]['timestamp'])).total_seconds()
        result['trigger_observation_span_seconds']=(timestamp(event['trigger_time'])-timestamp(event['onset_time'])).total_seconds()
        if 'last_flight_id' in result:
            result['last_flight_id']=points[-1]['flight_id']
        op=self.rules[event['rule_id']]['condition']['all'][0]['operator']
        peak=(min if op in ('<','<=') else max)(points,key=lambda x:x['value'])
        result['peak']={'signal':self.rules[event['rule_id']]['condition']['all'][0]['signal'],
                        'value':peak['value'],'timestamp':peak['timestamp']}
        recovered=event['recovery_time'] and timestamp(event['recovery_time']) <= moment
        terminated=event['termination_time'] and timestamp(event['termination_time']) <= moment
        if recovered:
            result['status']='resolved'
        elif terminated:
            result['status']='historical_unresolved'
        elif event['scope']=='sample' and latest_flight and event['flight_id'] != latest_flight:
            result['status']='historical_unresolved'
        else:
            result['status']='active'
        if not recovered:
            result['recovery_time']=None
            result['recovery_evidence']=None
        if not terminated: result['termination_time']=None
        if (not terminated and event['termination_reason'] not in (None, 'last_completed_flight_without_recovery')):
            result['termination_reason']=None
        if event['termination_reason']=='last_completed_flight_without_recovery':
            result['termination_reason']=None
        if timestamp(event['flight_end_time']) > moment:
            result['flight_end_time']=None
        result['as_of']=moment.isoformat().replace('+00:00','Z')
        return result

    def events(self, engine_id, cutoff, *, category=None, tier=None, subsystem=None,
               start=None, end=None, status=None, rule_id=None, sort='recency', limit=100, offset=0):
        self.fleet.engine_lookup(engine_id)
        if not 1 <= limit <= 200 or offset < 0: raise ValueError('invalid pagination')
        if category and category not in ('ADVISORY','ALERT'): raise ValueError('invalid category')
        if tier is not None and tier not in (1,2,3): raise ValueError('invalid tier')
        if status and status not in ('active','resolved','historical_unresolved'): raise ValueError('invalid status')
        if rule_id and rule_id not in self.rules: raise ValueError('invalid rule ID')
        if sort not in ('recency','priority'): raise ValueError('invalid sort')
        moment=_utc(cutoff).replace(tzinfo=timezone.utc)
        lower=_utc(start).replace(tzinfo=timezone.utc) if start else None
        upper=_utc(end).replace(tzinfo=timezone.utc) if end else moment
        if upper > moment or (lower and lower >= upper): raise ValueError('invalid historical range')
        latest=self._latest_flight(engine_id,cutoff)
        result=[]
        for raw in read_records(self.root/'events'/f'{engine_id}.jsonl'):
            trigger=timestamp(raw['trigger_time'])
            if trigger > moment or trigger > upper or (lower and trigger < lower): continue
            if category and raw['category'] != category: continue
            if tier is not None and raw['tier'] != tier: continue
            if subsystem and raw['subsystem'] != subsystem: continue
            if rule_id and raw['rule_id'] != rule_id: continue
            record=self._project(raw,cutoff,latest)
            if status and record['status'] != status: continue
            result.append(record)
        result.sort(key=lambda item:(item['trigger_time'],item['event_id']),reverse=True)
        if sort=='priority': result.sort(key=lambda item:item['tier'])
        return {'items':result[offset:offset+limit], 'total':len(result), 'limit':limit,'offset':offset}

    def event(self, engine_id, event_id, cutoff):
        if not ID.fullmatch(event_id): raise ValueError('invalid event ID')
        self.fleet.engine_lookup(engine_id)
        latest=self._latest_flight(engine_id,cutoff)
        for raw in read_records(self.root/'events'/f'{engine_id}.jsonl'):
            if raw['event_id']==event_id: return self._project(raw,cutoff,latest)
        return None

    def _project_incident(self, raw, cutoff, latest, event_map):
        moment=_utc(cutoff).replace(tzinfo=timezone.utc)
        if timestamp(raw['first_trigger_time']) > moment:
            return None
        visible=[self._project(event_map[eid],cutoff,latest) for eid in raw['event_ids']
                 if timestamp(event_map[eid]['trigger_time']) <= moment]
        if not visible:
            return None
        result={key:raw[key] for key in ('schema_version','incident_id','engine_id','aircraft_id','anchor_event_id','interpretation','provenance','synthetic')}
        result.update({'event_ids':[x['event_id'] for x in visible], 'onset_time':min(x['onset_time'] for x in visible),
                       'first_trigger_time':min(x['trigger_time'] for x in visible),
                       'latest_trigger_time':max(x['trigger_time'] for x in visible),
                       'subsystems':sorted({x['subsystem'] for x in visible}),
                       'highest_priority_tier':min(x['tier'] for x in visible),
                       'categories':sorted({x['category'] for x in visible}),
                       'correlation_rationale':{key:value for key,value in raw['correlation_rationale'].items() if key in {x['event_id'] for x in visible}},
                       'status':'active' if any(x['status']=='active' for x in visible) else
                                ('resolved' if all(x['status']=='resolved' for x in visible) else 'historical_unresolved'),
                       'as_of':moment.isoformat().replace('+00:00','Z')})
        return result

    def incident(self, engine_id, incident_id, cutoff):
        if not INCIDENT.fullmatch(incident_id): raise ValueError('invalid incident ID')
        self.fleet.engine_lookup(engine_id)
        raw=next((x for x in read_records(self.root/'incidents'/f'{engine_id}.jsonl') if x['incident_id']==incident_id),None)
        if raw is None: return None
        latest=self._latest_flight(engine_id,cutoff)
        event_map={e['event_id']:e for e in read_records(self.root/'events'/f'{engine_id}.jsonl')}
        return self._project_incident(raw,cutoff,latest,event_map)

    def incidents(self, engine_id, cutoff, *, limit=100, offset=0):
        self.fleet.engine_lookup(engine_id)
        if not 1<=limit<=200 or offset<0: raise ValueError('invalid pagination')
        raw=read_records(self.root/'incidents'/f'{engine_id}.jsonl')
        moment=_utc(cutoff).replace(tzinfo=timezone.utc)
        candidates=[x for x in raw if timestamp(x['first_trigger_time'])<=moment]
        candidates.sort(key=lambda x:(x['first_trigger_time'],x['incident_id']),reverse=True)
        latest=self._latest_flight(engine_id,cutoff)
        event_map={e['event_id']:e for e in read_records(self.root/'events'/f'{engine_id}.jsonl')}
        return {'items':[self._project_incident(x,cutoff,latest,event_map) for x in candidates[offset:offset+limit]],
                'total':len(candidates),'limit':limit,'offset':offset}

    def related_events(self, engine_id, event_id, cutoff, *, limit=50):
        if not 1 <= limit <= 200:
            raise ValueError('invalid related-event limit')
        event=self.event(engine_id,event_id,cutoff)
        if event is None:
            return []
        incident=self.incident(engine_id,event['incident_id'],cutoff)
        event_map={item['event_id']:item for item in read_records(self.root/'events'/f'{engine_id}.jsonl')}
        latest=self._latest_flight(engine_id,cutoff)
        others=[other for other in incident['event_ids'] if other!=event_id][:limit]
        return [self._project(event_map[other],cutoff,latest) for other in others]

    def engine_summary(self, engine_id, cutoff):
        self.fleet.engine_lookup(engine_id)
        latest=self._latest_flight(engine_id,cutoff)
        visible=[self._project(x,cutoff,latest) for x in read_records(self.root/'events'/f'{engine_id}.jsonl')
                 if timestamp(x['trigger_time'])<=_utc(cutoff).replace(tzinfo=timezone.utc)]
        active=[x for x in visible if x['status']=='active']
        return {'engine_id':engine_id, 'as_of':cutoff.isoformat(), 'events':len(visible),
                'active_events':len(active),'distinct_active_rules':len({x['rule_id'] for x in active}),
                'resolved_events':sum(x['status']=='resolved' for x in visible),
                'historical_unresolved_events':sum(x['status']=='historical_unresolved' for x in visible)}

    def aircraft_summary(self, aircraft_id, cutoff):
        aircraft=self.fleet.aircraft_lookup(aircraft_id)
        if aircraft is None: raise ValueError('aircraft not found')
        return {'aircraft_id':aircraft_id,'engines':[self.engine_summary(e,cutoff) for e in aircraft['engine_ids']]}

    def fleet_summary(self, cutoff):
        return [self.engine_summary(engine['engine_id'],cutoff) for engine in self.fleet.engines]
