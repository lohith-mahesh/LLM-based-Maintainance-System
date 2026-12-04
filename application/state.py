"""Local SQLite application state, separate from diagnostic evidence."""
import json
import os
from pathlib import Path
import sqlite3
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
DB=Path(os.environ.get('ENGINE_APP_DB',ROOT/'data/processed/application.sqlite'))

def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB, timeout=30)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''CREATE TABLE IF NOT EXISTS investigations (
       id TEXT PRIMARY KEY, cache_key TEXT NOT NULL, engine_id TEXT NOT NULL,
       event_id TEXT NOT NULL, cutoff TEXT NOT NULL, status TEXT NOT NULL,
       result TEXT, error TEXT, metadata TEXT NOT NULL, created TEXT NOT NULL);
       CREATE INDEX IF NOT EXISTS idx_cache ON investigations(cache_key,status,created DESC);
       CREATE INDEX IF NOT EXISTS idx_inv_engine ON investigations(engine_id,created DESC);
       CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT,
       investigation_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL);
       CREATE TABLE IF NOT EXISTS computations (id TEXT PRIMARY KEY, engine_id TEXT NOT NULL,
       cutoff TEXT NOT NULL, payload TEXT NOT NULL);
       CREATE TABLE IF NOT EXISTS engineering_facts (id TEXT PRIMARY KEY, engine_id TEXT NOT NULL,
       cutoff TEXT NOT NULL, payload TEXT NOT NULL);
       CREATE TABLE IF NOT EXISTS workflow (engine_id TEXT NOT NULL, target_id TEXT NOT NULL,
       state TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(engine_id,target_id));''')
    return db

def now(): return datetime.now(timezone.utc).isoformat()

def save_investigation(row):
    with connect() as db:
        db.execute('INSERT INTO investigations VALUES (?,?,?,?,?,?,?,?,?,?)',
          (row['id'],row['cache_key'],row['engine_id'],row['event_id'],row['cutoff'],row['status'],
           json.dumps(row.get('result'),allow_nan=False),row.get('error'),json.dumps(row['metadata'],allow_nan=False),row['created']))

def finish(id,status,result=None,error=None,metadata=None):
    with connect() as db:
        db.execute('UPDATE investigations SET status=?,result=?,error=?,metadata=? WHERE id=?',
                   (status,json.dumps(result,allow_nan=False),error,json.dumps(metadata or {},allow_nan=False),id))

def get(id):
    with connect() as db: row=db.execute('SELECT * FROM investigations WHERE id=?',(id,)).fetchone()
    if row is None: return None
    out=dict(row);out['result']=json.loads(out['result']) if out['result'] else None;out['metadata']=json.loads(out['metadata']);return out

def cached(key):
    with connect() as db: row=db.execute("SELECT id FROM investigations WHERE cache_key=? AND status='completed' ORDER BY created DESC LIMIT 1",(key,)).fetchone()
    return get(row['id']) if row else None

def history(engine):
    with connect() as db: rows=db.execute('SELECT id FROM investigations WHERE engine_id=? ORDER BY created DESC LIMIT 100',(engine,)).fetchall()
    return [get(r['id']) for r in rows]

def add_message(id,role,content):
    with connect() as db: db.execute('INSERT INTO messages(investigation_id,role,content,created) VALUES (?,?,?,?)',(id,role,json.dumps(content,allow_nan=False),now()))

def messages(id):
    with connect() as db: rows=db.execute('SELECT role,content,created FROM messages WHERE investigation_id=? ORDER BY id',(id,)).fetchall()
    return [{**dict(r),'content':json.loads(r['content'])} for r in rows]

def put_computation(id,engine,cutoff,payload):
    with connect() as db: db.execute('INSERT OR REPLACE INTO computations VALUES (?,?,?,?)',(id,engine,cutoff,json.dumps(payload,allow_nan=False)))

def get_computation(id,engine,cutoff):
    with connect() as db: row=db.execute('SELECT * FROM computations WHERE id=? AND engine_id=? AND cutoff<=?',(id,engine,cutoff)).fetchone()
    return json.loads(row['payload']) if row else None

def put_fact(fact):
    stamp=datetime.fromisoformat(fact['cutoff'].replace('Z','+00:00')).astimezone(timezone.utc).isoformat()
    with connect() as db: db.execute('INSERT OR REPLACE INTO engineering_facts VALUES (?,?,?,?)',
        (fact['fact_id'],fact['engine_id'],stamp,json.dumps(fact,allow_nan=False)))

def get_fact(id,engine,cutoff):
    with connect() as db: row=db.execute('SELECT payload FROM engineering_facts WHERE id=? AND engine_id=? AND cutoff<=?',(id,engine,cutoff)).fetchone()
    return json.loads(row['payload']) if row else None

def workflow(engine,target,state=None):
    with connect() as db:
        if state: db.execute('INSERT OR REPLACE INTO workflow VALUES (?,?,?,?)',(engine,target,state,now()))
        row=db.execute('SELECT state,updated FROM workflow WHERE engine_id=? AND target_id=?',(engine,target)).fetchone()
    return dict(row) if row else {'state':'unreviewed','updated':None}
