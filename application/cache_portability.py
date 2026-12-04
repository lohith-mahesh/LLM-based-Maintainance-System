"""Export/import compatible completed investigations without secrets or raw datasets.

The SHA-256 checksum detects accidental changes; it is not a signature and does
not prove that an untrusted third party genuinely called an inference provider.
"""
from datetime import datetime,timezone
import hashlib,json,os
from application import investigation,state
from application import facts as fact_module
from documentation_tools.citations import resolve
from diagnostics.evidence import clean

VERSION='1.0'
BANNED={'fault_id','severity','onset_cycle','native_rul','remaining_fraction','root_cause','hf_token','authorization','api_key'}

def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()

def check_safe(value):
    if isinstance(value,dict):
        for key,v in value.items():
            if key.lower() in BANNED:raise ValueError('Cache contains an excluded hidden or credential field')
            check_safe(v)
    elif isinstance(value,list):
        for v in value:check_safe(v)
    elif isinstance(value,str):
        token=os.environ.get('HF_TOKEN')
        if token and token in value:raise ValueError('Cache contains the configured credential')

def _compatible(row):
    if row['status']!='completed' or not row.get('result') or not row['metadata'].get('model') or row['metadata'].get('model')=='test-mock':return None
    cutoff=datetime.fromisoformat(row['cutoff'].replace('Z','+00:00')).astimezone(timezone.utc)
    package,fp,key=investigation.prepare(row['engine_id'],row['event_id'],cutoff)
    if key!=row['cache_key'] or fp!=row['metadata'].get('evidence_fingerprint') or row['metadata'].get('prompt_version')!=investigation.PROMPT_VERSION:return None
    return package,cutoff

def build_bundle(include_messages=False):
    with state.connect() as db:
        ids=[r['id'] for r in db.execute("SELECT id FROM investigations WHERE status='completed' ORDER BY created")]
    entries=[];computations={};dynamic_facts={}
    for identifier in ids:
        row=state.get(identifier); compatible=_compatible(row)
        if not compatible:continue
        messages=state.messages(identifier) if include_messages else []
        citations=list(row['result'].get('citations',[]))
        activities=list(row['result'].get('tool_activity',[]))
        for message in messages:
            if isinstance(message['content'],dict):
                citations.extend(message['content'].get('citation_objects',[]))
                activities.extend(message['content'].get('tool_activity',[]))
        for activity in activities:
            value=activity.get('result',{})
            if isinstance(value,dict) and str(value.get('evidence_id','')).startswith('CALC-'):
                citations.append({'source_type':'application_computation','evidence_id':value['evidence_id'],'engine_id':row['engine_id']})
        for c in citations:
            if c.get('source_type')=='application_computation':
                value=state.get_computation(c['evidence_id'],row['engine_id'],row['cutoff'])
                if value is None:raise ValueError('A computation referenced by the cache is missing')
                computations[c['evidence_id']]={'engine_id':row['engine_id'],'cutoff':value['cutoff'],'payload':value}
        related=list(row['result'].get('fact_registry',{}).get('facts',[]))
        for message in messages:
            if isinstance(message['content'],dict):related.extend(message['content'].get('facts',[]))
        for activity in activities:
            value=activity.get('result',{})
            if isinstance(value,dict) and value.get('fact'):related.append(value['fact'])
        for fact in related:
            if fact['source_evidence_id'].startswith('CALC-'):
                saved=state.get_fact(fact['fact_id'],row['engine_id'],row['cutoff'])
                if not saved:raise ValueError('A dynamic fact referenced by the cache is missing')
                dynamic_facts[fact['fact_id']]=saved
        entries.append({'record':row,'messages':messages})
    content={'schema_version':VERSION,'investigations':entries,'computations':computations,'facts':dynamic_facts}
    check_safe(content)
    return {**content,'sha256':digest(content)}

def validate_bundle(bundle):
    if not isinstance(bundle,dict) or set(bundle)!={'schema_version','investigations','computations','facts','sha256'} or bundle['schema_version']!=VERSION:raise ValueError('Unsupported cache bundle format')
    content={k:v for k,v in bundle.items() if k!='sha256'}
    if digest(content)!=bundle['sha256']:raise ValueError('Cache bundle checksum mismatch')
    check_safe(content)
    if len(bundle['investigations'])>100 or len(bundle['computations'])>1000 or len(bundle['facts'])>2000:raise ValueError('Cache bundle exceeds bounds')
    for cid,record in bundle['computations'].items():
        payload=record['payload']
        if not cid.startswith('CALC-') or cid!='CALC-'+digest(payload)[:20].upper():raise ValueError('Invalid computation fingerprint')
        if payload['engine_id']!=record['engine_id'] or payload['cutoff']!=record['cutoff']:raise ValueError('Computation scope mismatch')
        moment=datetime.fromisoformat(record['cutoff'].replace('Z','+00:00')).astimezone(timezone.utc)
        for flight in payload.get('flights',[]):
            citation=flight['citation']
            source=resolve(citation,moment)
            if citation['engine_id']!=record['engine_id'] or source['status']!='resolved':raise ValueError('Computation input unavailable at cutoff')
            if clean(source['table'].to_pylist())!=flight['inputs']:raise ValueError('Computation observations do not match current telemetry')
    for entry in bundle['investigations']:
        row=entry['record'];compatible=_compatible(row)
        if not compatible:raise ValueError('Incompatible investigation evidence, prompt, model or tool version')
        package,cutoff=compatible
        actual={f['fact_id']:f for f in package['fact_registry']['facts']}
        for f in row['result'].get('fact_registry',{}).get('facts',[]):
            if f['fact_id'] in actual:
                if actual[f['fact_id']]!=f:raise ValueError('Fact does not match current evidence')
            else:
                comp=bundle['computations'].get(f['source_evidence_id']); saved=bundle['facts'].get(f['fact_id'])
                raw_signal=comp['payload']['parameters'].get('signal') if comp else None
                expected_signal=fact_module.signal_metadata(raw_signal)[0] if raw_signal else None
                if not comp or saved!=f or comp['engine_id']!=row['engine_id'] or f['engine_id']!=row['engine_id'] or f['value']!=comp['payload']['result'] or f['units']!=comp['payload']['units'] or f['signal']!=expected_signal or f['details'].get('target_id')!=row['event_id']:
                    raise ValueError('Dynamic fact does not match its computation and scope')
        all_facts=row['result'].get('fact_registry',{}).get('facts',[])
        if row['result'].get('fact_registry',{}).get('engine_id')!=row['engine_id']:raise ValueError('Fact registry engine mismatch')
        if not set(actual).issubset({f['fact_id'] for f in all_facts}):raise ValueError('Cached fact registry omits current source facts')
        fact_module.validate_claims(row['result']['assessment'].get('claims',[]),{'facts':all_facts})
        investigation.Assessment.model_validate(row['result']['assessment'])
        investigation.validate_safety(row['result']['assessment'],package)
        for citation in row['result'].get('citations',[]):
            kind=citation['source_type']
            if citation.get('engine_id',row['engine_id'])!=row['engine_id']:raise ValueError('Cross-engine citation in cache')
            if kind=='application_computation':
                comp=bundle['computations'].get(citation['evidence_id'])
                if not comp or comp['engine_id']!=row['engine_id'] or datetime.fromisoformat(comp['cutoff'])>cutoff:raise ValueError('Unavailable or future computation')
            elif kind in ('engine_context','interval_assessment'):
                if citation not in package['citations']:raise ValueError('Context or interval citation mismatch')
            elif kind=='engineering_fact':
                fact=actual.get(citation['evidence_id']) or bundle['facts'].get(citation['evidence_id'])
                if not fact or citation.get('target_id')!=row['event_id'] or fact['engine_id']!=row['engine_id']:
                    raise ValueError('Fact citation scope mismatch')
            else:
                source=resolve(citation,cutoff)
                if source['status']!='resolved':raise ValueError('Unavailable source citation')
                if kind=='maintenance' and source['record']['engine_id']!=row['engine_id']:raise ValueError('Cross-engine maintenance citation')
        for message in entry['messages']:
            if message.get('role') not in ('user','assistant'):raise ValueError('Invalid message role')
            if isinstance(message.get('content'),dict):
                for fact in message['content'].get('facts',[]):
                    if fact['fact_id'] not in actual and bundle['facts'].get(fact['fact_id'])!=fact:raise ValueError('Conversation fact unavailable')
                for activity in message['content'].get('tool_activity',[]):
                    value=activity.get('result',{})
                    if isinstance(value,dict) and value.get('fact'):
                        fact=value['fact'];comp=bundle['computations'].get(fact['source_evidence_id'])
                        if bundle['facts'].get(fact['fact_id'])!=fact or not comp or comp['engine_id']!=row['engine_id'] or fact['details'].get('target_id')!=row['event_id'] or fact['value']!=comp['payload']['result']:
                            raise ValueError('Conversation tool fact does not match its scoped computation')
                fact_module.validate_claims(message['content'].get('claims',[]),{'facts':message['content'].get('facts',[])})
                for c in message['content'].get('citation_objects',[]):
                    if c.get('engine_id',row['engine_id'])!=row['engine_id']:raise ValueError('Cross-engine conversation citation')
                    if c['source_type']=='application_computation':
                        comp=bundle['computations'].get(c['evidence_id'])
                        if not comp or comp['engine_id']!=row['engine_id'] or datetime.fromisoformat(comp['cutoff'])>cutoff:raise ValueError('Conversation computation unavailable')
                    elif c['source_type'] in ('engine_context','interval_assessment'):
                        if c not in package['citations']:raise ValueError('Conversation context citation mismatch')
                    elif c['source_type']=='engineering_fact':
                        fact=actual.get(c['evidence_id']) or bundle['facts'].get(c['evidence_id'])
                        if not fact or c.get('target_id')!=row['event_id'] or fact['engine_id']!=row['engine_id']:raise ValueError('Conversation fact citation mismatch')
                    else:
                        source=resolve(c,cutoff)
                        if source['status']!='resolved' or (c['source_type']=='maintenance' and source['record']['engine_id']!=row['engine_id']):raise ValueError('Conversation citation unavailable')
    return bundle

def import_bundle(bundle):
    validate_bundle(bundle)
    with state.connect() as db:
        for identifier,obj in bundle['computations'].items():
            old=db.execute('SELECT payload FROM computations WHERE id=?',(identifier,)).fetchone()
            payload=canonical(obj['payload'])
            if old and json.loads(old['payload'])!=obj['payload']:raise ValueError('Existing computation conflicts with import')
            db.execute('INSERT OR IGNORE INTO computations VALUES (?,?,?,?)',(identifier,obj['engine_id'],obj['cutoff'],payload))
        for identifier,fact in bundle['facts'].items():
            old=db.execute('SELECT payload FROM engineering_facts WHERE id=?',(identifier,)).fetchone()
            if old and json.loads(old['payload'])!=fact:raise ValueError('Existing fact conflicts with import')
            stamp=datetime.fromisoformat(fact['cutoff'].replace('Z','+00:00')).astimezone(timezone.utc).isoformat()
            db.execute('INSERT OR IGNORE INTO engineering_facts VALUES (?,?,?,?)',(identifier,fact['engine_id'],stamp,canonical(fact)))
        for entry in bundle['investigations']:
            r=entry['record'];old=db.execute('SELECT id FROM investigations WHERE id=?',(r['id'],)).fetchone()
            if old:
                if state.get(r['id'])!=r:raise ValueError('Existing investigation conflicts with import')
                continue
            db.execute('INSERT INTO investigations VALUES (?,?,?,?,?,?,?,?,?,?)',(r['id'],r['cache_key'],r['engine_id'],r['event_id'],r['cutoff'],r['status'],canonical(r['result']),r['error'],canonical(r['metadata']),r['created']))
            for m in entry['messages']:db.execute('INSERT INTO messages(investigation_id,role,content,created) VALUES (?,?,?,?)',(r['id'],m['role'],canonical(m['content']),m['created']))
    return len(bundle['investigations'])
