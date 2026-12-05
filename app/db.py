import os, sqlite3, json, time
from pathlib import Path
from contextlib import contextmanager
from .models import Invoice
from .validation import validate
from decimal import Decimal

SCHEMA='''
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, filename TEXT NOT NULL, ext TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, error TEXT, created REAL NOT NULL, updated REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS documents_status ON documents(status,created);
CREATE INDEX IF NOT EXISTS documents_hash ON documents(sha256);
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE, source TEXT NOT NULL, text TEXT NOT NULL, invoice TEXT NOT NULL, evidence TEXT NOT NULL, method TEXT NOT NULL, notes TEXT NOT NULL, issues TEXT NOT NULL, invoice_key TEXT, version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS records_invoice_key ON records(invoice_key);
CREATE INDEX IF NOT EXISTS records_document ON records(document_id);
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,document_id TEXT NOT NULL REFERENCES documents(id),created REAL NOT NULL,event TEXT NOT NULL,detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS corrections(id INTEGER PRIMARY KEY,record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,created REAL NOT NULL,reason TEXT NOT NULL,previous TEXT NOT NULL,current TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(record_id UNINDEXED, content, tokenize='unicode61');
'''

def dumps(v):return json.dumps(v,ensure_ascii=False)
class DB:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);(self.root/'uploads').mkdir(exist_ok=True);self.path=self.root/'docintel.sqlite3'
        with self.connect() as c:c.executescript(SCHEMA)
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=30);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA journal_mode=WAL')
        try:yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def event(self,c,id,event,detail=''):
        c.execute('INSERT INTO history(document_id,created,event,detail) VALUES (?,?,?,?)',(id,time.time(),event,detail))
    def row(self,id):
        with self.connect() as c:r=c.execute('SELECT * FROM documents WHERE id=?',(id,)).fetchone();return dict(r) if r else None
    def update(self,id,progress):
        with self.connect() as c:c.execute('UPDATE documents SET progress=?,updated=? WHERE id=? AND status=\'processing\'',(progress,time.time(),id))
    def claim(self):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute("SELECT * FROM documents WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
            if not r:return None
            c.execute("UPDATE documents SET status='processing',attempts=attempts+1,updated=?,error=NULL WHERE id=?",(time.time(),r['id']));self.event(c,r['id'],'processing');return dict(r)
    def fail(self,id,error):
        with self.connect() as c:
            c.execute("UPDATE documents SET status='failed',error=?,updated=? WHERE id=?",(error,time.time(),id));self.event(c,id,'failed',error)
    @staticmethod
    def key(inv):
        if inv.invoice_number and inv.supplier_name:return '|'.join(' '.join(x.casefold().split()) for x in (inv.supplier_name,inv.invoice_number))
        return None
    def refresh_duplicates(self,c,keys):
        for key in set(k for k in keys if k):
            rows=c.execute('SELECT * FROM records WHERE invoice_key=?',(key,)).fetchall()
            for r in rows:
                issues=[i for i in json.loads(r['issues']) if i['code']!='duplicate_invoice']
                if len(rows)>1:issues.append({'code':'duplicate_invoice','field':'invoice_number','message':f'{len(rows)} records share supplier and invoice number; compare copies'})
                c.execute('UPDATE records SET issues=? WHERE id=?',(dumps(issues),r['id']))
    def index(self,c,id,text,invoice):
        c.execute('DELETE FROM search_index WHERE record_id=?',(id,));c.execute('INSERT INTO search_index(record_id,content) VALUES (?,?)',(id,text+'\n'+invoice))
    def finish(self,id,results):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');keys=[]
            for source,text,inv,evidence,method,notes in results:
                key=self.key(inv);keys.append(key);payload=inv.model_dump_json();issues=validate(inv)+[{'code':'uncertain','field':'document','message':n} for n in notes]
                r=c.execute('INSERT INTO records(document_id,source,text,invoice,evidence,method,notes,issues,invoice_key) VALUES (?,?,?,?,?,?,?,?,?)',(id,source,text,payload,dumps(evidence),method,dumps(notes),dumps(issues),key));self.index(c,r.lastrowid,text,payload)
            self.refresh_duplicates(c,keys);c.execute("UPDATE documents SET status='completed',progress=100,updated=? WHERE id=?",(time.time(),id));self.event(c,id,'completed',f'{len(results)} records')
    def records(self,id):
        with self.connect() as c:return [self.record(r) for r in c.execute('SELECT * FROM records WHERE document_id=? ORDER BY id',(id,))]
    @staticmethod
    def record(r):
        d=dict(r)
        for k in ('invoice','evidence','notes','issues'):d[k]=json.loads(d[k])
        d['review_required']=bool(d['issues']);return d
    def correct(self,id,record_id,body):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM records WHERE id=? AND document_id=?',(record_id,id)).fetchone()
            if not r:return None
            if r['version']!=body.version:raise ValueError('Version conflict; reload the record')
            inv=body.invoice;payload=inv.model_dump_json();key=self.key(inv);issues=validate(inv)
            evidence=json.loads(r['evidence']);old=json.loads(r['invoice']);new=json.loads(payload)
            for field,v in new.items():
                if old.get(field)!=v:evidence[field]='Manual correction: '+body.reason
            c.execute('INSERT INTO corrections(record_id,created,reason,previous,current) VALUES (?,?,?,?,?)',(record_id,time.time(),body.reason,r['invoice'],payload))
            c.execute('UPDATE records SET invoice=?,evidence=?,issues=?,notes=?,invoice_key=?,version=version+1 WHERE id=?',(payload,dumps(evidence),dumps(issues),'[]',key,record_id));self.index(c,record_id,r['text'],payload);self.refresh_duplicates(c,[r['invoice_key'],key]);self.event(c,id,'corrected',f'Record {record_id}: {body.reason}');return self.record(c.execute('SELECT * FROM records WHERE id=?',(record_id,)).fetchone())
