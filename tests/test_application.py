from datetime import datetime,timezone,timedelta
import json
import re
import pytest
from fastapi.testclient import TestClient
from application.main import app
from application import state, provider, investigation, tools
from diagnostics.evidence import assemble

CUTOFF=datetime(2022,6,8,0,20,tzinfo=timezone.utc)
ENGINE='ENG-001'; EVENT='EVT-E9822B381F835CAD33B6'
@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(state,'DB',tmp_path/'state.sqlite')
    return TestClient(app)

def test_readiness_fleet_and_engine_context(client):
    ready=client.get('/api/readiness').json(); assert ready['data_ready']
    fleet=client.get('/api/fleet').json(); assert fleet['summary']['aircraft']==50 and fleet['summary']['engines']==100
    assert fleet['summary']['advisories']==328 and fleet['summary']['alerts']==39
    detail=client.get('/api/engines/ENG-001').json(); assert detail['context']['accumulated_cycles_at_cutoff']>detail['context']['baseline_accumulated_cycles']
    assert client.get('/api/aircraft/AC-001').json()['aircraft']['engine_ids']==['ENG-001','ENG-002']
    invalid=client.get('/api/engines/ENG-001/events',params={'cutoff':'bad'})
    assert invalid.status_code==422 and invalid.json()['error']['code']=='invalid_request'

def test_event_cutoff_category_and_workflow_isolation(client):
    q={'cutoff':CUTOFF.isoformat()};before={'cutoff':(CUTOFF-timedelta(minutes=1)).isoformat()}
    assert client.get(f'/api/engines/{ENGINE}/events/{EVENT}',params=before).status_code==404
    event=client.get(f'/api/engines/{ENGINE}/events/{EVENT}',params=q).json()
    assert event['event']['category']=='ADVISORY' and event['event']['recovery_time'] is None
    assert event['rule']['expression']==event['event']['expression']
    assert client.put(f'/api/engines/{ENGINE}/workflow/{EVENT}',json={'state':'closed',**q}).json()['state']=='closed'
    after=client.get(f'/api/engines/{ENGINE}/events/{EVENT}',params=q).json()
    assert after['event']==event['event'] and after['workflow']['state']=='closed'
    incident=event['incident']; incident_id=incident['incident_id']
    assert client.put(f'/api/engines/{ENGINE}/workflow/{incident_id}',json={'state':'acknowledged',**q}).json()['state']=='acknowledged'
    assert client.get(f'/api/engines/{ENGINE}/workflow/{incident_id}',params=q).json()['state']=='acknowledged'
    assert client.get(f'/api/engines/{ENGINE}/incidents/{incident_id}',params=q).json()==incident
    result=client.get(f'/api/engines/{ENGINE}/events',params={**q,'category':'ALERT','tier':1,'limit':2}).json()
    assert len(result['items'])<=2 and all(x['category']=='ALERT' and x['tier']==1 for x in result['items'])

def test_telemetry_bounds_docs_and_no_hidden_fields(client):
    args={'cutoff':CUTOFF.isoformat(),'start':'2022-06-08T00:00:00Z','end':CUTOFF.isoformat(),'signals':'oil_temperature'}
    result=client.get(f'/api/engines/{ENGINE}/telemetry',params=args).json()
    assert len(result['rows'])==5 and result['sampling_seconds']==300
    assert 'z_oil_temperature' in result['rows'][0] and 'relative_oil_temperature' in result['rows'][0]
    assert client.get(f'/api/engines/{ENGINE}/telemetry',params={**args,'end':'2022-06-09T00:00:00Z'}).status_code==400
    trends=client.get(f'/api/engines/{ENGINE}/flight-trend',params={'cutoff':CUTOFF.isoformat(),'signal':'oil_temperature'}).json()
    assert trends['rows'] and all(datetime.fromisoformat(x['timestamp'].replace('Z','+00:00'))<=CUTOFF for x in trends['rows'])
    assert trends['rows'][-1]['flight_id']=='AC-001-F0079'  # Current flight is not complete at cutoff.
    assert client.get('/api/manuals/SB-77-001',params={'cutoff':'2022-02-01T00:00:00Z','revision':'B'}).status_code==404
    package=client.get(f'/api/engines/{ENGINE}/events/{EVENT}/evidence',params={'cutoff':CUTOFF.isoformat()}).json()
    text=json.dumps(package,allow_nan=False)
    assert 'onset_cycle' not in text and 'native_rul' not in text and 'remaining_fraction' not in text
    assert all(row['timestamp']<=package['cutoff'] for w in package['telemetry_windows'] for row in w['rows'])
    c=package['citations'][0]; assert client.post('/api/citations/resolve',json={'citation':c,'cutoff':CUTOFF.isoformat()}).json()['status']=='resolved'

def test_restricted_tools_statistics_units_and_scope(client):
    package=assemble(ENGINE,CUTOFF,event_id=EVENT,max_events=1,max_maintenance=2)
    stat=tools.dispatch('compute_signal_statistics',{'signal':'z_oil_temperature'},package,CUTOFF)
    assert stat['result']['valid_count']==5 and stat['result']['minimum']<=stat['result']['mean']<=stat['result']['maximum']
    fraction=tools.dispatch('compute_signal_statistics',{'signal':'z_oil_temperature','operator':'>','threshold':0.8},package,CUTOFF)
    assert 0<=fraction['result']['fraction_satisfying']<=1
    assert tools.dispatch('resolve_evidence',{'evidence_id':EVENT},package,CUTOFF)['status']=='resolved'
    resolved=client.post('/api/citations/resolve',json={'citation':{'source_type':'application_computation','evidence_id':stat['evidence_id'],'engine_id':ENGINE},'cutoff':CUTOFF.isoformat()})
    assert resolved.status_code==200 and resolved.json()['status']=='resolved'
    with pytest.raises(ValueError): tools.dispatch('shell',{'cmd':'id'},package,CUTOFF)
    with pytest.raises(ValueError): tools.dispatch('compute_signal_statistics',{'signal':'z_oil_temperature','engine_id':'ENG-002'},package,CUTOFF)
    with pytest.raises(ValueError): tools.dispatch('compare_signals',{'signal':'measured_oil_temperature','other_signal':'z_oil_temperature'},package,CUTOFF)
    with pytest.raises(ValueError): tools.dispatch('compute_signal_statistics',{'signal':'hidden_fault'},package,CUTOFF)

def mock_final(messages):
    prefix='Return final'
    if not any('Tool result' in m['content'] for m in messages):
        return json.dumps({'type':'tool','name':'compute_signal_statistics','arguments':{'signal':'z_oil_temperature'}}),{'model':'test-mock','provider':'test'}
    tool_id=re.search(r'CALC-[A-F0-9]{20}',messages[-1]['content']).group(0)
    if any('follow-up' in m['content'] for m in messages if m['role']=='user'):
        return json.dumps({'type':'final','answer':'The sampled trend does not establish a mechanical cause.','citations':[tool_id,EVENT]}),{'model':'test-mock','provider':'test'}
    h={'title':'Sensor offset','explanation':'A measurement offset could mimic a physical deviation.','evidence_strength':'limited','supporting':[EVENT],
       'contradictory':[],'missing_information':['Independent sensor check'],'alternatives':['Reference limitation'],'inspection_considerations':['Verify sensor']}
    result={'summary':'An advisory recorded an observable temperature residual.','observed_condition':'The residual exceeded the defined threshold.',
      'rule_interpretation':'The repeated observations satisfy the selected rule.','measured_findings':['The observations show a positive residual.'],
      'hypotheses':[h,{**h,'title':'Reference limitation'}],'maintenance_findings':['A historical inlet inspection was recorded.'],
      'recommended_inspections':['Review sensor verification.'],'uncertainties':['Underlying cause is unresolved.'],'citations':[EVENT,tool_id]}
    return json.dumps({'type':'final','assessment':result}),{'model':'test-mock','provider':'test'}

def test_mocked_inference_cache_followup_and_regeneration(client,monkeypatch):
    monkeypatch.setattr(provider,'chat',lambda messages,max_tokens=None:mock_final(messages))
    data={'engine_id':ENGINE,'event_id':EVENT,'cutoff':CUTOFF.isoformat()}
    r=client.post('/api/investigations',json=data);assert r.status_code==200,r.text
    first=r.json(); assert first['status']=='completed' and not first['cached'] and first['result']['tool_activity'][0]['tool']=='compute_signal_statistics'
    cached=client.post('/api/investigations',json=data).json();assert cached['cached'] and cached['id']==first['id']
    chat=client.post('/api/investigations/'+first['id']+'/messages',json={'question':'Explain the observed trend.'}); assert chat.status_code==200,chat.text
    assert chat.json()['tool_activity'] and len(client.get('/api/investigations/'+first['id']+'/messages').json())==2
    new=client.post('/api/investigations',json={**data,'regenerate':True}).json();assert new['id']!=first['id'] and not new['cached']
    assert client.get('/api/investigations/cache',params={**data,'cutoff':(CUTOFF+timedelta(minutes=5)).isoformat()}).json() is None
    monkeypatch.setattr(provider,'chat',lambda *a,**k: (_ for _ in ()).throw(provider.ProviderError('Provider unavailable.')))
    failed=client.post('/api/investigations',json={**data,'regenerate':True});assert failed.status_code==503
    assert client.get('/api/investigations/'+new['id']).json()['status']=='completed'

def test_invalid_citation_and_model_numerical_or_category_claim(client):
    package=assemble(ENGINE,CUTOFF,event_id=EVENT,max_events=1,max_maintenance=2)
    with pytest.raises(provider.ProviderError): investigation.validate_ids(['FAKE-123'],package,CUTOFF)
    with pytest.raises(provider.ProviderError): investigation.validate_safety({'answer':'The diagnostic alert occurred.'},package)
    with pytest.raises(provider.ProviderError): investigation.validate_safety({'answer':'Measured 88.4 degrees.'},package)
    investigation.validate_safety({'answer':'The advisory condition warrants investigation.'},package)
    redacted,changed=investigation.redact_numerical_prose({'answer':'The slope is 0.058 per hour. This does not establish a mechanical cause.'})
    assert changed and '0.058' not in redacted['answer'] and 'does not establish a mechanical cause' in redacted['answer']
