"""Local engineering workstation API. All public data access is operational-only."""
from datetime import datetime, timezone, timedelta
from functools import lru_cache
import json, math, re
from pathlib import Path
import duckdb
import pyarrow.parquet as pq
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from dotenv import load_dotenv
from simulator.access import FleetAccess
from diagnostics.access import DiagnosticsAccess, read_records, timestamp
from diagnostics.evidence import assemble, clean
from documentation_tools.retrieval import DocumentationIndex
from documentation_tools.citations import resolve
from application import state, provider, investigation

ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')
app=FastAPI(title='Synthetic Engine Investigation Workstation',version='1.0')

@app.exception_handler(HTTPException)
def http_error(request,exc):
    return JSONResponse(status_code=exc.status_code,content={'error':{'code':'http_error','message':str(exc.detail)}})
@app.exception_handler(RequestValidationError)
def request_error(request,exc):
    return JSONResponse(status_code=422,content={'error':{'code':'invalid_request','message':'Request validation failed.',
        'fields':[{'location':list(e['loc']),'message':e['msg']} for e in exc.errors()]}})
@app.exception_handler(ValueError)
def value_error(request,exc): return JSONResponse(status_code=400,content={'error':{'code':'invalid_request','message':str(exc)}})
@app.exception_handler(FileNotFoundError)
def not_ready(request,exc): return JSONResponse(status_code=503,content={'error':{'code':'data_unavailable','message':'Required generated data are unavailable. Follow the preparation commands in README.md.'}})
@app.exception_handler(provider.ProviderError)
def inference_error(request,exc): return JSONResponse(status_code=503,content={'error':{'code':'inference_unavailable','message':str(exc)}})

def utc(value):
    if value is None: return datetime(2025,1,1,tzinfo=timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None: raise ValueError('cutoff must include a timezone')
    return value.astimezone(timezone.utc)

def instance():
    f=FleetAccess();return f,DiagnosticsAccess(fleet=f)

def latest_dates(f):
    with duckdb.connect() as db:
        return {x[0]:x[1].replace(tzinfo=timezone.utc) for x in db.execute("SELECT aircraft_id,timezone('UTC', max(end_time)) FROM read_parquet(?) GROUP BY aircraft_id",[str(f.root/'flights.parquet')]).fetchall()}

def slim(e):
    return {k:e.get(k) for k in ('event_id','rule_id','title','category','tier','subsystem','status','onset_time','trigger_time','last_qualifying_time','incident_id','flight_id','engine_id','aircraft_id')}

@app.get('/api/health')
def health(): return {'status':'ok','synthetic':True}

@app.get('/api/readiness')
def readiness():
    paths={'fleet':ROOT/'data/processed/fleet_v1/aircraft.json','engines':ROOT/'data/processed/fleet_v1/engines.json',
        'flights':ROOT/'data/processed/fleet_v1/flights.parquet','maintenance':ROOT/'data/processed/fleet_v1/maintenance.parquet',
        'telemetry':ROOT/'data/processed/fleet_v1/telemetry/ENG-001.parquet','diagnostics':ROOT/'data/processed/diagnostics_v1/manifest.json',
        'documentation_records':ROOT/'documentation/sections.jsonl'}
    checks={k:p.is_file() for k,p in paths.items()}
    try: DocumentationIndex(); checks['documentation_index_fresh']=True
    except (ValueError,FileNotFoundError): checks['documentation_index_fresh']=False
    try:
        fleet=json.loads((ROOT/'data/processed/fleet_v1/manifest.json').read_text());diags=json.loads(paths['diagnostics'].read_text())
        checks['schema_versions']=diags.get('schema_version')=='1.0' and bool(fleet.get('schema_version'))
        checks['all_engine_telemetry']=len(list((ROOT/'data/processed/fleet_v1/telemetry').glob('ENG-*.parquet')))==100
        checks['all_engine_events']=len(list((ROOT/'data/processed/diagnostics_v1/events').glob('ENG-*.jsonl')))==100
        checks['all_engine_incidents']=len(list((ROOT/'data/processed/diagnostics_v1/incidents').glob('ENG-*.jsonl')))==100
    except (OSError,ValueError): checks['schema_versions']=False
    return {'data_ready':all(checks.values()),'checks':checks,'inference':provider.configuration(),
            'preparation':'Follow the Phase 4 preparation commands in README.md.', 'synthetic':True}

@lru_cache(maxsize=8)
def fleet_view(cutoff_key):
    f,d=instance(); dates=latest_dates(f); given=datetime.fromisoformat(cutoff_key) if cutoff_key else None
    aircraft=[]
    for a in f.aircraft:
        cutoff=given or dates[a['aircraft_id']]; engines=[]
        for engine in a['engine_ids']:
            latest=d._latest_flight(engine,cutoff); moment=utc(cutoff)
            active=[]
            for raw in read_records(d.root/'events'/f'{engine}.jsonl'):
                if timestamp(raw['trigger_time'])>moment: continue
                e=d._project(raw,moment,latest)
                if e['status']=='active':active.append(e)
            engines.append({'engine_id':engine,'active':len(active),'advisories':sum(x['category']=='ADVISORY' for x in active),
                            'alerts':sum(x['category']=='ALERT' for x in active),'highest_tier':min((x['tier'] for x in active),default=None),
                            'by_tier':{f"{c}_{t}":sum(x['category']==c and x['tier']==t for x in active) for c in ('ADVISORY','ALERT') for t in (1,2,3)},
                            'latest_observation':dates[a['aircraft_id']].isoformat()})
        aircraft.append({'aircraft_id':a['aircraft_id'],'engines':engines,'active':sum(e['active'] for e in engines),
                         'advisories':sum(e['advisories'] for e in engines),'alerts':sum(e['alerts'] for e in engines),
                         'highest_tier':min((e['highest_tier'] for e in engines if e['highest_tier']),default=None)})
    flat=[e for a in aircraft for e in a['engines']]
    return {'aircraft':aircraft,'summary':{'aircraft':len(aircraft),'engines':len(flat),'aircraft_with_conditions':sum(a['active']>0 for a in aircraft),
          'engines_with_conditions':sum(e['active']>0 for e in flat),'engines_without_conditions':sum(e['active']==0 for e in flat),
          'advisories':sum(e['advisories'] for e in flat),'alerts':sum(e['alerts'] for e in flat),
          'by_tier':{f'{c}_{t}':sum(e['by_tier'][f'{c}_{t}'] for e in flat) for c in ('ADVISORY','ALERT') for t in (1,2,3)}},
          'cutoff_semantics':'Each aircraft latest represented observation' if not given else given.isoformat()}

@app.get('/api/fleet')
def fleet(cutoff:datetime|None=None,search:str='',status:str='all',sort:str='id'):
    data=fleet_view(utc(cutoff).isoformat() if cutoff else '')
    rows=[a for a in data['aircraft'] if search.upper() in a['aircraft_id'] or any(search.upper() in e['engine_id'] for e in a['engines'])]
    if status=='active':rows=[a for a in rows if a['active']]
    elif status=='none':rows=[a for a in rows if not a['active']]
    elif status!='all':raise ValueError('invalid fleet status')
    if sort=='priority': rows.sort(key=lambda a:(a['highest_tier'] or 4,-a['active'],a['aircraft_id']))
    elif sort=='count':rows.sort(key=lambda a:(-a['active'],a['aircraft_id']))
    elif sort!='id':raise ValueError('invalid sort')
    return {**data,'aircraft':rows}

@app.get('/api/aircraft/{aircraft_id}')
def aircraft_detail(aircraft_id:str,cutoff:datetime|None=None):
    f,d=instance(); a=f.aircraft_lookup(aircraft_id)
    if not a: raise HTTPException(404,'Aircraft not found')
    dates=latest_dates(f);moment=utc(cutoff) if cutoff else dates[aircraft_id]
    return clean({'aircraft':a,'engines':[f.engine_lookup(i) for i in a['engine_ids']],
                  'summaries':d.aircraft_summary(aircraft_id,moment),'latest':dates[aircraft_id],
                  'cutoff':moment,'flights':f.flights(aircraft_id,moment).to_pylist()[-20:]})

@app.get('/api/engines/{engine_id}')
def engine_detail(engine_id:str,cutoff:datetime|None=None):
    f,d=instance();engine=f.engine_lookup(engine_id)
    if not engine: raise HTTPException(404,'Engine not found')
    latest=latest_dates(f)[engine['aircraft_id']];moment=utc(cutoff) if cutoff else latest
    events=d.events(engine_id,moment,status='active',limit=200)['items']
    return clean({'engine':engine,'context':f.engine_context_at(engine_id,moment),'summary':d.engine_summary(engine_id,moment),
                  'latest':latest,'cutoff':moment,'active_by_category':{c:sum(x['category']==c for x in events) for c in ('ADVISORY','ALERT')},
                  'recent_maintenance':f.maintenance(engine_id,moment).to_pylist()[-5:]})

@app.get('/api/engines/{engine_id}/flights')
def flights(engine_id:str,cutoff:datetime,limit:int=Query(50,ge=1,le=200)):
    f,_=instance();engine=f.engine_lookup(engine_id)
    return clean(list(reversed(f.flights(engine['aircraft_id'],utc(cutoff)).to_pylist()))[:limit])

@app.get('/api/sensors')
def sensors(): return json.loads((ROOT/'engineering/sensors.json').read_text())['items']

@app.get('/api/engines/{engine_id}/events')
def events(engine_id:str,cutoff:datetime,status:str|None=None,category:str|None=None,tier:int|None=None,
           subsystem:str|None=None,rule_id:str|None=None,workflow_status:str|None=None,sort:str='priority',start:datetime|None=None,end:datetime|None=None,limit:int=Query(50,ge=1,le=200),offset:int=Query(0,ge=0)):
    _,d=instance();kwargs=dict(status=status or None,category=category or None,tier=tier,rule_id=rule_id or None,sort=sort,
                 subsystem=subsystem or None,start=utc(start) if start else None,end=utc(end) if end else None)
    if not workflow_status: return clean(d.events(engine_id,utc(cutoff),limit=limit,offset=offset,**kwargs))
    if workflow_status not in ('unreviewed','acknowledged','in_progress','closed','reopened'): raise ValueError('invalid workflow status')
    with state.connect() as db:
        states={r['target_id']:r['state'] for r in db.execute('SELECT target_id,state FROM workflow WHERE engine_id=?',(engine_id,))}
    rows=[]; cursor=0
    while True:
        page=d.events(engine_id,utc(cutoff),limit=200,offset=cursor,**kwargs);rows.extend(page['items']);cursor+=len(page['items'])
        if cursor>=page['total']:break
    rows=[e for e in rows if states.get(e['event_id'],'unreviewed')==workflow_status]
    return clean({'items':rows[offset:offset+limit],'total':len(rows),'limit':limit,'offset':offset})

@app.get('/api/engines/{engine_id}/events/{event_id}')
def event(engine_id:str,event_id:str,cutoff:datetime):
    _,d=instance();moment=utc(cutoff);e=d.event(engine_id,event_id,moment)
    if not e:raise HTTPException(404,'Event not available at this cutoff')
    return clean({'event':e,'rule':d.rule(e['rule_id'],moment,e['rule_version']),
                  'incident':d.incident(engine_id,e['incident_id'],moment),'related':d.related_events(engine_id,event_id,moment,limit=20),
                  'workflow':state.workflow(engine_id,event_id)})

@app.get('/api/engines/{engine_id}/incidents')
def incidents(engine_id:str,cutoff:datetime,limit:int=Query(30,ge=1,le=200),offset:int=Query(0,ge=0)):
    _,d=instance();return clean(d.incidents(engine_id,utc(cutoff),limit=limit,offset=offset))

@app.get('/api/engines/{engine_id}/incidents/{incident_id}')
def incident(engine_id:str,incident_id:str,cutoff:datetime):
    _,d=instance();result=d.incident(engine_id,incident_id,utc(cutoff))
    if not result:raise HTTPException(404,'Incident not available at this cutoff')
    return clean(result)

@app.get('/api/rules/{rule_id}')
def rule(rule_id:str,cutoff:datetime,version:str|None=None):
    _,d=instance();result=d.rule(rule_id,utc(cutoff),version)
    if not result:raise HTTPException(404,'Rule version not available')
    return clean(result)

@app.get('/api/engines/{engine_id}/telemetry')
def telemetry(engine_id:str,cutoff:datetime,start:datetime,end:datetime,signals:str):
    f,_=instance();allowed={x['name'] for x in sensors() if x.get('normalization')}
    if not f.engine_lookup(engine_id): raise ValueError('engine not found')
    names=signals.split(',')
    if not names or len(names)>6 or any(n not in allowed for n in names):raise ValueError('Select up to six documented measurement channels')
    columns=['timestamp','flight_id','cycle','reference_ood']
    schema=set(pq.read_schema(f.root/'telemetry'/f'{engine_id}.parquet').names)
    for n in names:
        columns += [x for x in [f'measured_{n}',f'expected_{n}',f'residual_{n}',f'relative_{n}',f'z_{n}'] if x in schema]
    rows=f.telemetry(engine_id,utc(start),utc(end),utc(cutoff),columns,include_end=True).to_pylist()
    return clean({'rows':rows,'signals':names,'sampling_seconds':300,'representation':'historical_5min'})

@app.get('/api/engines/{engine_id}/flight-trend')
def flight_trend(engine_id:str,cutoff:datetime,signal:str,limit:int=Query(200,ge=1,le=250)):
    f,_=instance()
    if not f.engine_lookup(engine_id): raise ValueError('engine not found')
    if signal not in {x['name'] for x in sensors() if x.get('normalization')}: raise ValueError('invalid signal')
    columns=set(pq.read_schema(f.root/'telemetry'/f'{engine_id}.parquet').names)
    required=[f'measured_{signal}',f'expected_{signal}',f'z_{signal}']
    if not set(required).issubset(columns): raise ValueError('signal unavailable')
    # Identifiers are selected exclusively from the canonical sensor catalogue and Parquet schema.
    measured,expected,z=(f'"{name}"' for name in required)
    sql=f'''SELECT t.flight_id,t.cycle,max(t.timestamp) AS observed_at,
                  avg(t.{measured}) FILTER (WHERE isfinite(t.{measured})) AS measured,
                  avg(t.{expected}) FILTER (WHERE isfinite(t.{expected})) AS expected,
                  avg(t.{z}) FILTER (WHERE isfinite(t.{z})) AS z,
                  count(t.{measured}) FILTER (WHERE isfinite(t.{measured})) AS valid_count,
                  count(*) FILTER (WHERE t.reference_ood) AS reference_ood_count
             FROM read_parquet(?) t JOIN read_parquet(?) f ON t.flight_id=f.flight_id
             WHERE f.end_time<=? GROUP BY t.flight_id,t.cycle ORDER BY t.cycle DESC LIMIT ?'''
    with duckdb.connect() as db:
        records=db.execute(sql,[str(f.root/'telemetry'/f'{engine_id}.parquet'),str(f.root/'flights.parquet'),utc(cutoff).replace(tzinfo=None),limit]).fetchall()
    return clean({'signal':signal,'representation':'completed_flight_means',
        'rows':[{'flight_id':x[0],'cycle':x[1],'timestamp':x[2].replace(tzinfo=timezone.utc),
                 'measured':x[3],'expected':x[4],'z':x[5],'valid_count':x[6],'reference_ood_count':x[7]}
                for x in reversed(records)]})

@app.get('/api/engines/{engine_id}/maintenance')
def maintenance(engine_id:str,cutoff:datetime,component:str|None=None,limit:int=Query(100,ge=1,le=200)):
    f,_=instance();rows=f.maintenance(engine_id,utc(cutoff)).to_pylist()
    if component:rows=[r for r in rows if r['component_id']==component]
    return clean(list(reversed(rows))[:limit])

@app.get('/api/manuals')
def manuals(cutoff:datetime,query:str|None=None,sensor_id:str|None=None,component_id:str|None=None,
            subsystem_id:str|None=None,task_id:str|None=None,family:str|None=None,limit:int=Query(20,ge=1,le=100)):
    return clean(DocumentationIndex().search(utc(cutoff),query=query or None,sensor_id=sensor_id,component_id=component_id,
             subsystem_id=subsystem_id,task_id=task_id,family=family,limit=limit))

@app.get('/api/manuals/{section_id}')
def manual(section_id:str,cutoff:datetime,revision:str|None=None):
    doc=DocumentationIndex().get(section_id,utc(cutoff),revision=revision)
    if not doc:raise HTTPException(404,'Section unavailable at cutoff')
    return clean(doc)

@app.get('/api/engines/{engine_id}/events/{event_id}/evidence')
def evidence(engine_id:str,event_id:str,cutoff:datetime):return clean(assemble(engine_id,utc(cutoff),event_id=event_id,max_events=4))

@app.get('/api/engines/{engine_id}/incidents/{incident_id}/evidence')
def incident_evidence(engine_id:str,incident_id:str,cutoff:datetime):return clean(assemble(engine_id,utc(cutoff),incident_id=incident_id,max_events=4))

@app.get('/api/engines/{engine_id}/facts')
def verified_facts(engine_id:str,cutoff:datetime,event_id:str|None=None,incident_id:str|None=None):
    if bool(event_id)==bool(incident_id):raise ValueError('Choose exactly one event or incident')
    package,_,_=investigation.prepare(engine_id,event_id or incident_id,utc(cutoff))
    return clean({'fact_registry':package['fact_registry'],'citations':package['citations']})

class CitationRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    citation:dict
    cutoff:datetime
@app.post('/api/citations/resolve')
def citation(req:CitationRequest):
    moment=utc(req.cutoff); c=req.citation
    if c.get('source_type')=='engine_context':
        engine=c.get('engine_id','')
        if c.get('evidence_id')!='CTX-'+engine: raise ValueError('Invalid engine context citation')
        return clean({'status':'resolved','source':FleetAccess().engine_context_at(engine,moment)})
    if c.get('source_type')=='engineering_fact':
        engine=c.get('engine_id','');target=c.get('target_id','');identifier=c.get('evidence_id','')
        p,_,_=investigation.prepare(engine,target,moment)
        value=next((x for x in p['fact_registry']['facts'] if x['fact_id']==identifier),None)
        if value is None:
            value=state.get_fact(identifier,engine,moment.isoformat())
            if not value or value['details'].get('target_id')!=target or not state.get_computation(value['source_evidence_id'],engine,moment.isoformat()):
                raise ValueError('Fact is unavailable for this investigation and cutoff')
        return clean({'status':'resolved','fact':value})
    if c.get('source_type')=='application_computation':
        value=state.get_computation(c.get('evidence_id',''),c.get('engine_id',''),moment.isoformat())
        if not value:raise ValueError('Computation unavailable at cutoff')
        return {'status':'resolved','source':value}
    if c.get('source_type')=='interval_assessment':
        p=assemble(c.get('engine_id',''),moment,event_id=c.get('event_id',''),max_events=1,max_maintenance=0)
        value=next((x for x in p['conditional_intervals'] if x['interval_id']==c.get('interval_id')==c.get('evidence_id')),None)
        if not value:raise ValueError('Interval assessment unavailable at cutoff')
        return {'status':'resolved','source':clean(value)}
    return clean(resolve(c,moment))

class WorkflowRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    state:str
    cutoff:datetime
@app.get('/api/engines/{engine_id}/workflow/{target_id}')
def workflow_get(engine_id:str,target_id:str,cutoff:datetime):
    _,d=instance(); moment=utc(cutoff)
    target=d.event(engine_id,target_id,moment) if target_id.startswith('EVT-') else d.incident(engine_id,target_id,moment)
    if not target:raise HTTPException(404,'Event or incident not available')
    return state.workflow(engine_id,target_id)

@app.put('/api/engines/{engine_id}/workflow/{target_id}')
def workflow(engine_id:str,target_id:str,req:WorkflowRequest):
    if req.state not in ('unreviewed','acknowledged','in_progress','closed','reopened'):raise ValueError('invalid workflow state')
    _,d=instance(); moment=utc(req.cutoff)
    target=d.event(engine_id,target_id,moment) if target_id.startswith('EVT-') else d.incident(engine_id,target_id,moment)
    if not target:raise HTTPException(404,'Event or incident not available')
    return state.workflow(engine_id,target_id,req.state)

class InvestigationRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    engine_id:str
    event_id:str|None=None
    incident_id:str|None=None
    cutoff:datetime
    regenerate:bool=False
    @model_validator(mode='after')
    def target(self):
        if bool(self.event_id)==bool(self.incident_id): raise ValueError('Choose exactly one event or incident')
        return self
@app.post('/api/investigations')
def generate(req:InvestigationRequest):return clean(investigation.generate(req.engine_id,req.event_id or req.incident_id,utc(req.cutoff),req.regenerate))

@app.get('/api/investigations')
def inv_history(engine_id:str):
    f,_=instance();f.engine_lookup(engine_id);return clean(state.history(engine_id))

@app.get('/api/investigations/cache')
def inv_cache(engine_id:str,cutoff:datetime,event_id:str|None=None,incident_id:str|None=None):
    if bool(event_id)==bool(incident_id):raise ValueError('Choose exactly one event or incident')
    _,_,key=investigation.prepare(engine_id,event_id or incident_id,utc(cutoff))
    row=state.cached(key)
    return clean({**row,'cached':True}) if row else None

@app.get('/api/investigations/{inv_id}')
def inv_get(inv_id:str):
    if not re.fullmatch(r'INV-[0-9A-F]{16}',inv_id):raise ValueError('invalid investigation identifier')
    row=state.get(inv_id)
    if not row:raise HTTPException(404,'Investigation not found')
    return clean(row)

class QuestionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question:str=Field(min_length=1,max_length=2000)
@app.post('/api/investigations/{inv_id}/messages')
def question(inv_id:str,req:QuestionRequest):return clean(investigation.follow_up(inv_id,req.question))
@app.get('/api/investigations/{inv_id}/messages')
def messages(inv_id:str):
    if not state.get(inv_id):raise HTTPException(404,'Investigation not found')
    return clean(state.messages(inv_id))

DIST=ROOT/'web/dist'
if (DIST/'assets').exists():app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')
@app.get('/{path:path}',include_in_schema=False)
def frontend(path:str):
    if path.startswith('api/'):raise HTTPException(404,'Not found')
    if not (DIST/'index.html').is_file():raise HTTPException(503,'Frontend not built. Run npm --prefix web run build.')
    return FileResponse(DIST/'index.html')
