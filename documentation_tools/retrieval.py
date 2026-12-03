"""Version-aware, bounded SQLite FTS5 retrieval over authored section records."""
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'documentation/sections.jsonl'
DATABASE = ROOT / 'data/processed/documentation.sqlite'
MODEL = 'generic-high-bypass-twin-spool'


def _day(value):
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError('cutoff datetime must be timezone-aware')
        return value.astimezone(timezone.utc).date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raise ValueError('cutoff must be a date or timezone-aware datetime')


def build_index(source=SOURCE, destination=DATABASE):
    records = [json.loads(line) for line in Path(source).read_text().splitlines() if line.strip()]
    if not records:
        raise ValueError('empty documentation corpus')
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.docs-', suffix='.sqlite', dir=destination.parent)
    os.close(fd)
    try:
        with sqlite3.connect(name) as con:
            con.executescript('''
            CREATE TABLE sections (id INTEGER PRIMARY KEY, section_id TEXT NOT NULL, document_id TEXT NOT NULL,
                revision TEXT NOT NULL, effective_date TEXT NOT NULL, engine_model TEXT NOT NULL,
                family TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(section_id, revision));
            CREATE VIRTUAL TABLE section_fts USING fts5(title, content, keywords, sensor_names, concepts, tokenize="porter unicode61");
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            ''')
            for record in records:
                cursor = con.execute('INSERT INTO sections(section_id, document_id, revision, effective_date, engine_model, family, payload) VALUES (?,?,?,?,?,?,?)',
                    (record['section_id'], record['document_id'], record['revision'], record['effective_date'],
                     record['applicability']['engine_model'], record['family'], json.dumps(record)))
                con.execute('INSERT INTO section_fts(rowid,title,content,keywords,sensor_names,concepts) VALUES (?,?,?,?,?,?)',
                    (cursor.lastrowid, record['title'], record['content'], ' '.join(record['keywords']),
                     ' '.join(record['sensor_names']), ' '.join(record['concepts'])))
            con.execute('INSERT INTO metadata VALUES (?,?)', ('source_sha256', hashlib.sha256(Path(source).read_bytes()).hexdigest()))
        os.replace(name, destination)
    finally:
        if os.path.exists(name): os.unlink(name)
    return len(records)


class DocumentationIndex:
    def __init__(self, database=DATABASE, source=SOURCE):
        self.database = Path(database)
        if not self.database.is_file():
            raise FileNotFoundError('Documentation index not built')
        with sqlite3.connect(f'file:{self.database}?mode=ro', uri=True) as con:
            row = con.execute("SELECT value FROM metadata WHERE key = 'source_sha256'").fetchone()
        if row is None or row[0] != hashlib.sha256(Path(source).read_bytes()).hexdigest():
            raise ValueError('Documentation index is stale; rebuild it from the authored sections')

    def _at_cutoff(self, record, cutoff):
        """Hide supersession metadata until the successor is effective."""
        successor = record.get('superseded_by')
        if successor:
            with sqlite3.connect(f'file:{self.database}?mode=ro', uri=True) as con:
                row = con.execute('SELECT effective_date FROM sections WHERE section_id = ? AND revision = ?',
                                  [record['section_id'], successor]).fetchone()
            if row is None or row[0] > _day(cutoff):
                record = dict(record)
                record['status'] = 'active'
                record['superseded_by'] = None
        return record

    def search(self, cutoff, query=None, *, sensor_id=None, component_id=None, subsystem_id=None,
               task_id=None, family=None, revision=None, engine_model=MODEL, limit=10):
        if not 1 <= limit <= 100:
            raise ValueError('limit must be between 1 and 100')
        base_filters = ['engine_model = ?', 'effective_date <= ?']
        params = [engine_model, _day(cutoff)]
        if revision:
            base_filters.append('revision = ?')
            params.append(revision)
        post_filters = []
        post_params = []
        if family:
            post_filters.append('chosen.family = ?')
            post_params.append(family)
        for key, value in [('sensor_ids', sensor_id), ('component_ids', component_id),
                           ('subsystem_ids', subsystem_id), ('task_ids', task_id)]:
            if value:
                post_filters.append(f"EXISTS (SELECT 1 FROM json_each(chosen.payload, '$.{key}') WHERE value = ?)")
                post_params.append(value)
        join = ''
        order = ' ORDER BY chosen.section_id'
        if query:
            tokens = re.findall(r'[A-Za-z0-9]+', query)
            if not tokens:
                raise ValueError('query must contain search terms')
            match = ' AND '.join('"' + token + '"' for token in tokens[:12])
            join = ' JOIN section_fts ON section_fts.rowid = chosen.id'
            post_filters.insert(0, 'section_fts MATCH ?')
            post_params.insert(0, match)
            order = " ORDER BY CASE WHEN lower(replace(json_extract(chosen.payload, '$.title'), '_', ' ')) LIKE ? OR lower(json_extract(chosen.payload, '$.keywords')) LIKE ? THEN 0 ELSE 1 END, CASE WHEN chosen.family = 'FIM' THEN 0 ELSE 1 END, bm25(section_fts, 8.0, 1.0, 4.0, 3.0, 2.0), chosen.section_id"
        where = ' WHERE ' + ' AND '.join(post_filters) if post_filters else ''
        sql = f"""WITH candidates AS (SELECT *, row_number() OVER (PARTITION BY section_id ORDER BY effective_date DESC, revision DESC) AS rn
            FROM sections WHERE {' AND '.join(base_filters)}), chosen AS (SELECT * FROM candidates WHERE rn = 1)
            SELECT chosen.payload FROM chosen {join} {where} {order} LIMIT ?"""
        params.extend(post_params)
        if query:
            phrase = '%' + ' '.join(tokens).lower() + '%'
            params.extend([phrase, phrase])
        params.append(limit)
        with sqlite3.connect(f'file:{self.database}?mode=ro', uri=True) as con:
            results = [json.loads(row[0]) for row in con.execute(sql, params)]
        return [self._at_cutoff(record, cutoff) for record in results]

    def get(self, section_id, cutoff, *, revision=None, engine_model=MODEL):
        params = [section_id, engine_model, _day(cutoff)]
        rev_clause = ''
        if revision:
            rev_clause = ' AND revision = ?'; params.append(revision)
        sql = ('SELECT payload FROM sections WHERE section_id = ? AND engine_model = ? '
               'AND effective_date <= ?' + rev_clause + ' ORDER BY effective_date DESC, revision DESC LIMIT 1')
        with sqlite3.connect(f'file:{self.database}?mode=ro', uri=True) as con:
            row = con.execute(sql, params).fetchone()
        return self._at_cutoff(json.loads(row[0]), cutoff) if row else None

    def related(self, section_id, cutoff, *, revision=None, engine_model=MODEL):
        section = self.get(section_id, cutoff, revision=revision, engine_model=engine_model)
        if section is None:
            return []
        return [item for ref in section['related_section_ids']
                if (item := self.get(ref, cutoff, engine_model=engine_model)) is not None]
