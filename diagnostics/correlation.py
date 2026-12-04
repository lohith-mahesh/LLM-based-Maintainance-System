"""Correlate overlapping flight events with a fixed first-event anchor.

Only observable inputs, canonical component metadata, and trigger times are
used. An incident is not proof of a common physical cause.
"""
from datetime import datetime
import hashlib


def signal_names(rule):
    return {name.split('_',1)[1] if name.startswith(('z_','measured_','expected_','residual_','relative_')) else name
            for name in rule['input_signals']}


def correlate(events, rule_map):
    groups=[]
    for event in sorted(events,key=lambda e:(e['trigger_time'],e['event_id'])):
        rule=rule_map[event['rule_id']]
        matched=None
        for group in groups:
            anchor=group['anchor']; reference=rule_map[anchor['rule_id']]
            if event['flight_id'] != anchor['flight_id']: continue
            elapsed=(datetime.fromisoformat(event['trigger_time'].replace('Z','+00:00'))-
                     datetime.fromisoformat(anchor['trigger_time'].replace('Z','+00:00'))).total_seconds()
            if not 0 <= elapsed <= 7200: continue
            shared_signals=sorted(signal_names(rule) & signal_names(reference))
            shared_components=sorted(set(rule['component_ids']) & set(reference['component_ids']))
            if not shared_signals and not shared_components: continue
            matched=group
            group['reasons'][event['event_id']]={'anchor_event_id':anchor['event_id'],
                'shared_signals':shared_signals,'shared_components':shared_components,
                'trigger_separation_seconds':elapsed}
            break
        if matched is None:
            groups.append({'anchor':event,'events':[event],'reasons':{}})
        else:
            matched['events'].append(event)
    incidents=[]
    for group in groups:
        anchor=group['anchor']; items=group['events']
        digest=hashlib.sha256((anchor['engine_id']+'|'+anchor['event_id']).encode()).hexdigest()[:20].upper()
        incident={'schema_version':'1.0','incident_id':'INC-'+digest,'engine_id':anchor['engine_id'],
                  'aircraft_id':anchor['aircraft_id'],'anchor_event_id':anchor['event_id'],
                  'event_ids':[item['event_id'] for item in items],
                  'onset_time':min(item['onset_time'] for item in items),
                  'first_trigger_time':anchor['trigger_time'],
                  'latest_trigger_time':max(item['trigger_time'] for item in items),
                  'subsystems':sorted({item['subsystem'] for item in items}),
                  'highest_priority_tier':min(item['tier'] for item in items),
                  'categories':sorted({item['category'] for item in items}),
                  'correlation_rationale':group['reasons'],
                  'interpretation':'Shared observable inputs or components within one flight and two hours of the fixed anchor; grouping does not establish a common cause.',
                  'provenance':'historical_5min_telemetry','synthetic':True}
        incidents.append(incident)
        for item in items:
            item['incident_id']=incident['incident_id']
    return incidents
