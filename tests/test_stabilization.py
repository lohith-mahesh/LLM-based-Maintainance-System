from datetime import datetime,timedelta,timezone
import json,re
import pytest
from fastapi.testclient import TestClient
from application import analytics,cache_portability,facts,investigation,provider,state,tools
from application.main import app
from diagnostics.access import DiagnosticsAccess,read_records,timestamp

ENGINE='ENG-001'; EVENT='EVT-E9822B381F835CAD33B6'; CUTOFF=datetime(2022,6,8,0,20,tzinfo=timezone.utc)

@pytest.fixture
def isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(state,'DB',tmp_path/'source.sqlite')
    return tmp_path

def test_fact_integrity_and_associations(isolated):
    package,_,_=investigation.prepare(ENGINE,EVENT,CUTOFF);registry=package['fact_registry'];items=registry['facts']
    comparisons=[f for f in items if f['fact_type']=='threshold_comparison']
    assert len(comparisons)==3 and all(f['operator']=='>' and f['threshold']==0.8 and f['comparison_result'] for f in comparisons)
    assert comparisons[0]['value']==pytest.approx(0.8001469969749451) and comparisons[0]['signal']=='oil_temperature'
    maintenance=next(f for f in items if f['fact_type']=='maintenance_observation')
    assert maintenance['details']['record_id']=='MR-000002' and maintenance['signal']=='P2' and maintenance['component_id']=='CMP-001'
    def claim(f,**kw):return {'fact_ids':[f['fact_id']],'interpretation':'The recorded observation is relevant.','relationship':'context',**kw}
    facts.validate_claims([claim(comparisons[0],operator='>',comparison_result=True,signal='oil_temperature',units='standardized residual')],registry)
    for bad in [claim(comparisons[0],operator='<'),claim(comparisons[0],comparison_result=False),claim(comparisons[0],signal='P2'),claim(comparisons[0],units='degC'),claim(maintenance,maintenance_record_id='MR-000001'),claim(maintenance,signal='oil_temperature'),{'fact_ids':['FACT-FFFFFFFFFFFFFFFFFFFF'],'interpretation':'An unknown fact.','relationship':'context'}]:
        with pytest.raises(ValueError):facts.validate_claims([bad],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[maintenance['fact_id']],'interpretation':'The record measured oil temperature.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[comparisons[0]['fact_id']],'interpretation':'The measurement was below threshold.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[comparisons[0]['fact_id']],'interpretation':'No other channels were affected.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[comparisons[0]['fact_id']],'interpretation':'The prior flights were stable.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[comparisons[0]['fact_id']],'interpretation':'The result is exactly at threshold.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[maintenance['fact_id']],'interpretation':'No physical fault was found.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[maintenance['fact_id']],'interpretation':'Subsequent flights improved.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[comparisons[0]['fact_id']],'interpretation':'There was no trend.','relationship':'context'}],registry)
    with pytest.raises(ValueError):facts.validate_claims([{'fact_ids':[comparisons[0]['fact_id']],'interpretation':'This is statistically significant.','relationship':'context'}],registry)
    result,changed=investigation.filter_unbound_prose({'summary':'The advisory condition is observed. Recent maintenance resolved the fault.','claims':[]})
    assert changed and 'resolved the fault' not in result['summary']
    assert all(not f['timestamp'] or timestamp(f['timestamp'])<=CUTOFF for f in items)
    assert tools.dispatch('resolve_evidence',{'evidence_id':comparisons[0]['fact_id']},package,CUTOFF)==comparisons[0]
    client=TestClient(app);citation={'source_type':'engineering_fact','engine_id':ENGINE,'target_id':EVENT,'evidence_id':comparisons[0]['fact_id']}
    assert client.post('/api/citations/resolve',json={'citation':citation,'cutoff':CUTOFF.isoformat()}).json()['fact']==comparisons[0]
    assert client.post('/api/citations/resolve',json={'citation':{**citation,'engine_id':'ENG-002'},'cutoff':CUTOFF.isoformat()}).status_code==400
    assert client.post('/api/citations/resolve',json={'citation':citation,'cutoff':(CUTOFF-timedelta(minutes=1)).isoformat()}).status_code==400

def test_completed_flights_and_maintenance_comparison(isolated):
    cutoff=datetime(2023,2,19,1,55,tzinfo=timezone.utc);package,_,_=investigation.prepare(ENGINE,EVENT,cutoff)
    trend=tools.dispatch('completed_flight_trend',{'signal':'oil_temperature','feature':'z','max_flights':4},package,cutoff)
    assert len(trend['flights'])==4 and trend['fact']['source_evidence_id']==trend['evidence_id']
    assert all(timestamp(f['completed_at'])<=cutoff and f['sample_count']==24 for f in trend['flights'])
    assert trend['result']['slope_per_represented_cycle'] is not None
    comparison=tools.dispatch('maintenance_comparison',{'record_id':'MR-000001','signal':'oil_temperature','feature':'z','before_flights':2,'after_flights':2},package,cutoff)
    record_time=datetime(2022,10,16,4,tzinfo=timezone.utc)
    assert all(timestamp(x['completed_at'])<=record_time for x in comparison['flights'][:2])
    assert all(timestamp(x['inputs'][0]['timestamp'])>=record_time and timestamp(x['completed_at'])<=cutoff for x in comparison['flights'][2:])
    assert comparison['result']['absolute_change']==pytest.approx(comparison['result']['after_mean']-comparison['result']['before_mean'])
    assert 'caused' in comparison['limitations'][0]
    with pytest.raises(ValueError):tools.dispatch('completed_flight_trend',{'signal':'oil_temperature','feature':'z','max_flights':99},package,cutoff)
    with pytest.raises(ValueError):tools.dispatch('maintenance_comparison',{'record_id':'MR-000001','signal':'oil_temperature','feature':'z'},package,CUTOFF)
    with pytest.raises(ValueError):tools.dispatch('maintenance_comparison',{'record_id':'MR-000001','signal':'oil_temperature','feature':'z','engine_id':'ENG-002'},package,cutoff)
    c=TestClient(app);ref={'source_type':'engineering_fact','evidence_id':trend['fact']['fact_id'],'engine_id':ENGINE,'target_id':EVENT}
    assert c.post('/api/citations/resolve',json={'citation':ref,'cutoff':cutoff.isoformat()}).json()['status']=='resolved'
    assert c.post('/api/citations/resolve',json={'citation':{**ref,'target_id':'INC-1922FB2974F12E8C1164'},'cutoff':cutoff.isoformat()}).status_code==400

def test_incident_scope_and_future_members(isolated):
    access=DiagnosticsAccess();events={e['event_id']:e for e in read_records(access.root/'events'/f'{ENGINE}.jsonl')}
    incident=next(i for i in read_records(access.root/'incidents'/f'{ENGINE}.jsonl') if len(i['event_ids'])>1 and len({events[e]['trigger_time'] for e in i['event_ids']})>1)
    cutoff=timestamp(incident['first_trigger_time']);p,_,incident_key=investigation.prepare(ENGINE,incident['incident_id'],cutoff)
    assert p['target']['type']=='incident' and set(p['incident']['event_ids'])<set(incident['event_ids'])
    assert all(timestamp(e['trigger_time'])<=cutoff for e in p['events'])
    _,_,event_key=investigation.prepare(ENGINE,p['events'][0]['event_id'],cutoff)
    assert incident_key!=event_key
    client=TestClient(app);res=client.get(f"/api/engines/{ENGINE}/incidents/{incident['incident_id']}/evidence",params={'cutoff':cutoff.isoformat()})
    assert res.status_code==200 and set(res.json()['incident']['event_ids'])<set(incident['event_ids'])

def test_cache_portability_roundtrip_and_reject_tampering(isolated,monkeypatch):
    def mock_chat(messages,max_tokens=None):
        if not any('Tool result' in x['content'] for x in messages):
            return json.dumps({'type':'tool','name':'completed_flight_trend','arguments':{'signal':'oil_temperature','feature':'z','max_flights':3}}),{'model':'mock-fixture','provider':'test-only'}
        last=messages[-1]['content'];fact=re.search(r'FACT-[A-F0-9]{20}',last).group(0);calc=re.search(r'CALC-[A-F0-9]{20}',last).group(0)
        h={'title':'Sensor bias','explanation':'A measurement issue can mimic a physical deviation.','evidence_strength':'limited','supporting':[EVENT],'contradictory':[],'missing_information':['Independent sensor check'],'alternatives':['Physical deviation'],'inspection_considerations':[]}
        assessment={'summary':'The advisory records a persistent deviation.','observed_condition':'A residual deviation was observed.','rule_interpretation':'The rule condition was met.','measured_findings':['A deviation is present.'],
          'claims':[{'fact_ids':[fact],'interpretation':'The recorded trend provides context.','relationship':'context'}],
          'hypotheses':[h,{**h,'title':'Reference limitation'}],'maintenance_findings':[],'recommended_inspections':[],'uncertainties':['Cause is not established.'],'citations':[EVENT,calc]}
        return json.dumps({'type':'final','assessment':assessment}),{'model':'mock-fixture','provider':'test-only'}
    monkeypatch.setattr(provider,'chat',mock_chat)
    result=investigation.generate(ENGINE,EVENT,CUTOFF);assert result['result']['assessment']['claims']
    activity=result['result']['tool_activity'][0];dynamic=activity['result']['fact']
    state.add_message(result['id'],'assistant',{'answer':'The trend is contextual.','citations':[activity['result']['evidence_id']],
        'citation_objects':[{'source_type':'application_computation','evidence_id':activity['result']['evidence_id'],'engine_id':ENGINE}],
        'claims':[],'facts':[dynamic],'tool_activity':[activity]})
    bundle=cache_portability.build_bundle(include_messages=True);assert len(bundle['investigations'])==1
    monkeypatch.setattr(state,'DB',isolated/'destination.sqlite')
    assert cache_portability.import_bundle(bundle)==1
    assert state.cached(result['cache_key'])['id']==result['id']
    assert state.messages(result['id'])[0]['content']['facts'][0]['fact_id']==dynamic['fact_id']
    bad=json.loads(json.dumps(bundle));bad['investigations'][0]['record']['cache_key']='invalid';bad['sha256']=cache_portability.digest({k:v for k,v in bad.items() if k!='sha256'})
    with pytest.raises(ValueError):cache_portability.import_bundle(bad)
    monkeypatch.setenv('HF_TOKEN','test-only-secret-credentials')
    with pytest.raises(ValueError):cache_portability.check_safe({'message':'test-only-secret-credentials'})
    with pytest.raises(ValueError):cache_portability.check_safe({'fault_id':'hidden'})
