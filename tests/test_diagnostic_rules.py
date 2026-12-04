from datetime import datetime, timedelta

import numpy as np
import pyarrow as pa
import pytest

from diagnostics.catalogue import load_rules, validate_catalogue
from diagnostics.evaluator import evaluate_engine
from diagnostics.evidence import computed_result

RULES=load_rules()


def scenario(rule, positive=True, only_primary=False):
    samples=24; flights=4; count=samples*flights
    timestamps=[datetime(2022,1,1)+timedelta(days=2*f,minutes=5*i) for f in range(flights) for i in range(samples)]
    values={'engine_id':['ENG-001']*count,'aircraft_id':['AC-001']*count,
            'flight_id':[f'AC-001-F{f+1:04d}' for f in range(flights) for _ in range(samples)],
            'cycle':[f+1 for f in range(flights) for _ in range(samples)],
            'timestamp':timestamps,'reference_ood':np.zeros(count,dtype=bool)}
    for name in rule['input_signals']:
        if name not in values: values[name]=np.zeros(count,dtype=float)
    for position,test in enumerate(rule['condition']['all']):
        active=positive and (not only_primary or position==0)
        name=test['signal']; threshold=test['threshold']; kind=test['metric']
        if kind=='absolute': values[name][:]=threshold+1 if active else 0
        elif kind=='difference':
            values[name][:]=threshold+1 if active else 0
            values[test['other']][:]=0
        elif kind=='missing_fraction':
            if active:
                for f in range(flights):values[name][f*samples:f*samples+6]=np.nan
        elif kind=='true_fraction': values[name][:]=active
        elif kind=='stuck':
            values[name][:]=0 if active else np.tile(np.linspace(0,2,samples),flights)
            values[test['other']][:]=np.tile(np.linspace(0,10,samples),flights)
        elif kind=='trend':
            values[name][:]=np.repeat(np.arange(flights)*(threshold*2+1),samples) if active else 0
        else: raise ValueError(kind)
    return pa.table(values)


@pytest.mark.parametrize('rule', RULES, ids=lambda rule:rule['rule_id'])
def test_rule_positive_and_negative(rule):
    positive=evaluate_engine(scenario(rule,True),[rule])
    negative=evaluate_engine(scenario(rule,False),[rule])
    assert positive, rule['rule_id']
    assert not negative, rule['rule_id']
    assert all(event['rule_fingerprint']==rule['fingerprint'] for event in positive)
    assert all(event['trigger_time'] >= event['onset_time'] for event in positive)
    assert computed_result(positive[0],rule)['all_trigger_observations_qualify']
    if len(rule['condition']['all'])>1:
        assert not evaluate_engine(scenario(rule,True,only_primary=True),[rule])


def test_catalogue_schema_and_signatures():
    assert validate_catalogue(RULES)==100
    bad=[dict(x) for x in RULES]
    bad[0]=dict(bad[0], expression='unrelated text')
    with pytest.raises(ValueError): validate_catalogue(bad)


def test_persistence_boundaries_missingness_and_recovery():
    from diagnostics.evaluator import sample_events
    rule=RULES[0]
    data=scenario(rule,False).slice(0,24).to_pydict()
    signal=rule['condition']['all'][0]['signal']
    threshold=rule['condition']['all'][0]['threshold']
    data[signal]=[threshold]*24
    assert not sample_events(rule,data)  # Strict threshold boundary.
    data[signal]=[threshold+1,threshold+1,float('nan'),threshold+1,threshold+1]+[0]*19
    assert not sample_events(rule,data)  # A missing reading breaks the streak.
    data[signal]=[threshold+1]*3+[0]*21
    events=sample_events(rule,data)
    assert len(events)==1
    assert events[0]['onset_time']=='2022-01-01T00:00:00Z'
    assert events[0]['trigger_time']=='2022-01-01T00:10:00Z'
    assert events[0]['recovery_time']=='2022-01-01T00:20:00Z'
    assert len(events[0]['evidence'])==3


def test_flight_boundaries_and_irregular_times_do_not_form_streaks():
    from diagnostics.evaluator import sample_events
    rule=RULES[0]; data=scenario(rule,False).to_pydict()
    signal=rule['condition']['all'][0]['signal']; threshold=rule['condition']['all'][0]['threshold']
    for i in (22,23,24,25): data[signal][i]=threshold+1
    assert not evaluate_engine(pa.table(data),[rule])
    flight={key:np.asarray(value[:24]) for key,value in data.items()}
    flight[signal][:]=0
    flight[signal][:4]=threshold+1
    flight['timestamp'][2:]=[t+timedelta(minutes=5) for t in flight['timestamp'][2:]]
    assert not sample_events(rule,flight)


def test_repeated_flight_event_requires_two_completed_flights():
    rule=next(r for r in RULES if r['kind']=='repeat')
    data=scenario(rule,True)
    assert not evaluate_engine(data.slice(0,24),[rule])
    events=evaluate_engine(data.slice(0,48),[rule])
    assert len(events)==1
    assert events[0]['onset_time']=='2022-01-01T01:55:00Z'
    assert events[0]['trigger_time']=='2022-01-03T01:55:00Z'
    assert len(events[0]['evidence'])==2


def test_missing_fraction_reports_finite_sample_count():
    rule=next(r for r in RULES if r['kind']=='missing')
    events=evaluate_engine(scenario(rule,True).slice(0,24),[rule])
    assert len(events)==1
    assert events[0]['evidence'][0]['sample_count']==24
    assert events[0]['evidence'][0]['valid_samples']==18
    assert events[0]['evidence'][0]['conditions'][0]['value']==0.25


def test_asof_projection_hides_later_recovery_and_points():
    from diagnostics.access import DiagnosticsAccess, timestamp
    from diagnostics.evaluator import sample_events
    rule=RULES[0]; data=scenario(rule,False).slice(0,24).to_pydict()
    signal=rule['condition']['all'][0]['signal']; threshold=rule['condition']['all'][0]['threshold']
    data[signal]=[threshold+1]*3+[0]*21
    raw=sample_events(rule,data)[0]
    access=object.__new__(DiagnosticsAccess); access.rules={rule['rule_id']:rule}
    initial=access._project(raw,timestamp(raw['trigger_time']),raw['flight_id'])
    assert initial['status']=='active'
    assert initial['recovery_time'] is None and initial['recovery_evidence'] is None
    assert initial['flight_end_time'] is None
    recovered=access._project(raw,timestamp(raw['recovery_time']),raw['flight_id'])
    assert recovered['status']=='resolved'
    assert len(recovered['recovery_evidence'])==2


def test_multiflight_projection_hides_future_last_flight():
    from diagnostics.access import DiagnosticsAccess, timestamp
    rule=next(r for r in RULES if r['kind']=='repeat')
    raw=evaluate_engine(scenario(rule,True),[rule])[0]
    assert raw['last_flight_id']=='AC-001-F0004'
    access=object.__new__(DiagnosticsAccess);access.rules={rule['rule_id']:rule}
    projected=access._project(raw,timestamp(raw['trigger_time']),'AC-001-F0002')
    assert projected['last_flight_id']=='AC-001-F0002'
    assert projected['qualifying_count']==2
    assert all(item['timestamp']<=projected['as_of'] for item in projected['qualifying_points'])


def test_bleed_feedback_and_pressure_corroboration_are_distinct():
    first=next(r for r in RULES if r['rule_id']=='DIAG-042')
    second=next(r for r in RULES if r['rule_id']=='DIAG-043')
    assert first['primary_signal']=='bleed_feedback'
    assert second['primary_signal']=='bleed_pressure'
    table=scenario(first,True)
    data=table.to_pydict()
    data['z_bleed_pressure']=[0.0]*len(table)
    assert evaluate_engine(pa.table(data),[first])
    assert not evaluate_engine(pa.table(data),[second])


def test_engine_model_applicability_and_unrestricted_expression_rejected():
    import copy
    from jsonschema.exceptions import ValidationError
    rule=RULES[0]
    assert not evaluate_engine(scenario(rule,True),[rule],engine_model='unsupported-model')
    bad=copy.deepcopy(RULES)
    bad[0]['condition']['all'][0]['metric']='eval'
    with pytest.raises(ValidationError):
        validate_catalogue(bad)


def test_correlated_flight_evidence_recomputes_from_samples():
    import copy
    rule=next(r for r in RULES if r['kind']=='repeat')
    event=evaluate_engine(scenario(rule,True),[rule])[0]
    assert computed_result(event,rule)['all_trigger_observations_qualify']
    changed=copy.deepcopy(event)
    signal=rule['input_signals'][0]
    changed['evidence'][0]['observations'][0]['inputs'][signal]=0.0
    with pytest.raises(ValueError,match='does not match'):
        computed_result(changed,rule)


def test_repeated_flight_recovery_and_insufficient_data_are_distinct():
    rule=next(r for r in RULES if r['kind']=='repeat')
    signal=rule['condition']['all'][0]['signal']
    data=scenario(rule,True).to_pydict()
    data[signal][48:]=[0.0]*48
    recovered=evaluate_engine(pa.table(data),[rule])[0]
    assert recovered['recovery_time']=='2022-01-05T01:55:00Z'
    assert recovered['termination_reason']=='observed_recovery'
    assert len(recovered['recovery_evidence'][0]['observations'])==24
    data=scenario(rule,True).to_pydict()
    data[signal][48:72]=[float('nan')]*24
    uncertain=evaluate_engine(pa.table(data),[rule])[0]
    assert uncertain['recovery_time'] is None
    assert uncertain['termination_reason']=='insufficient_data'
