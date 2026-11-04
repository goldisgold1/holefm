"""Preprovisioned append-only intent/phase/origin journal; no schema creation."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
from .contracts import canonical,digest,fail

TABLES=('meta','intents','phases','receipts','item_origins','plan_origins')
SCHEMA="""
CREATE TABLE meta(name TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO meta VALUES('schema','native-plan-authoring.v1');
CREATE TABLE intents(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,subject TEXT NOT NULL,client_id TEXT NOT NULL,
 grant_binding TEXT NOT NULL,request_id TEXT NOT NULL,request_digest TEXT NOT NULL,payload_json TEXT NOT NULL,payload_digest TEXT NOT NULL,
 UNIQUE(tenant,subject,client_id,request_id));
CREATE TABLE phases(intent_id TEXT NOT NULL,phase INTEGER NOT NULL,after_digest TEXT NOT NULL,at REAL NOT NULL,PRIMARY KEY(intent_id,phase));
CREATE TABLE receipts(intent_id TEXT PRIMARY KEY,payload_json TEXT NOT NULL,payload_digest TEXT NOT NULL,at REAL NOT NULL);
CREATE TABLE item_origins(sequence INTEGER PRIMARY KEY,intent_id TEXT NOT NULL,tenant TEXT NOT NULL,subject TEXT NOT NULL,
 queue_id TEXT NOT NULL,task_key TEXT NOT NULL,item_digest TEXT NOT NULL,payload_json TEXT NOT NULL);
CREATE TABLE plan_origins(plan_id TEXT PRIMARY KEY,intent_id TEXT NOT NULL,tenant TEXT NOT NULL,subject TEXT NOT NULL,
 payload_json TEXT NOT NULL,payload_digest TEXT NOT NULL);
"""+'\n'.join('CREATE TRIGGER '+table+'_no_'+op.lower()+' BEFORE '+op+' ON '+table+" BEGIN SELECT RAISE(ABORT,'immutable'); END;" for table in TABLES for op in ('UPDATE','DELETE'))


class OriginJournal:
    def __init__(self,database,*,admission=None):
        self.path=Path(database).absolute();self.admission=admission
        if (not self.path.is_file() or self.path!=self.path.resolve() or any(p.is_symlink() for p in [self.path,*self.path.parents])):fail('plan_origin_store_not_provisioned',503)
        try:
            with self.read() as db:
                tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
                if set(TABLES)!=tables or not {t+'_no_'+op for t in TABLES for op in ('update','delete')}<=triggers:raise ValueError()
                if db.execute("SELECT value FROM meta WHERE name='schema'").fetchone()[0]!='native-plan-authoring.v1':raise ValueError()
        except Exception:fail('plan_origin_schema_not_provisioned',503)
    @contextmanager
    def read(self,write=False):
        if not self.path.is_file() or any(p.is_symlink() for p in [self.path,*self.path.parents]) or self.path!=self.path.resolve():fail('plan_origin_store_unavailable',503)
        db=sqlite3.connect(self.path.as_uri()+'?mode='+('rw' if write else 'ro'),uri=True,isolation_level=None,timeout=2)
        db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA synchronous=FULL' if write else 'PRAGMA query_only=ON')
            if write:db.execute('BEGIN IMMEDIATE')
            yield db
            if write:db.commit()
        except Exception:
            if write:db.rollback()
            raise
        finally:db.close()
    @contextmanager
    def transaction(self):
        if not callable(self.admission):fail('plan_origin_shared_admission_missing',503)
        with self.admission():
            with self.read(True) as db:yield db
    def prior(self,p,client,request_id):
        with self.read() as db:return db.execute('SELECT * FROM intents WHERE tenant=? AND subject=? AND client_id=? AND request_id=?',(p.tenant,p.subject,client,request_id)).fetchone()
    def payload(self,row):
        try:
            result=json.loads(row['payload_json'])
            if canonical(result)!=row['payload_json'] or digest(result)!=row['payload_digest']:raise ValueError()
            return result
        except Exception:fail('plan_origin_integrity_failed',503)
    def insert(self,p,grant,request_id,request_digest,payload):
        identifier='intent_'+digest({'tenant':p.tenant,'subject':p.subject,'client':grant.client_id,'request_id':request_id})
        binding=digest({'grant':grant.grant_reference,'session':grant.session_binding,'client':grant.client_id})
        with self.transaction() as db:
            db.execute('INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,?)',(identifier,p.tenant,p.subject,grant.client_id,binding,request_id,request_digest,canonical(payload),digest(payload)))
        return self.prior(p,grant.client_id,request_id)
    def phase(self,intent,index,after):
        with self.transaction() as db:
            old=db.execute('SELECT after_digest FROM phases WHERE intent_id=? AND phase=?',(intent,index)).fetchone()
            if old and old[0]!=after:fail('plan_phase_integrity_failed',503)
            if not old:db.execute('INSERT INTO phases VALUES(?,?,?,?)',(intent,index,after,time.time()))
    def phases(self,intent):
        with self.read() as db:return {r['phase']:r['after_digest'] for r in db.execute('SELECT * FROM phases WHERE intent_id=?',(intent,))}
    def receipt(self,intent):
        with self.read() as db:row=db.execute('SELECT * FROM receipts WHERE intent_id=?',(intent,)).fetchone()
        return None if row is None else self.payload(row)
    def item(self,p,queue_id):
        with self.read() as db:
            row=db.execute('SELECT * FROM item_origins WHERE tenant=? AND subject=? AND queue_id=? ORDER BY sequence DESC LIMIT 1',(p.tenant,p.subject,queue_id)).fetchone()
            intent=db.execute('SELECT * FROM intents WHERE id=?',(row['intent_id'],)).fetchone() if row is not None else None
        if row is None:return None
        value=json.loads(row['payload_json'])
        original=self.payload(intent) if intent is not None else None
        if (original is None or value['queue_id']!=queue_id or digest(value['item'])!=row['item_digest']
                or value['task']!=original['task'] or row['task_key']!=value['task']['canonical_task_key']
                or value['item']!=next((r for r in original['stage']['final']['queue']['items'] if r.get('id')==queue_id),None)
                or value['assets']!=original['assets'].get(queue_id)):fail('item_origin_integrity_failed',503)
        return value
    def plan(self,p,plan_id):
        with self.read() as db:row=db.execute('SELECT * FROM plan_origins WHERE plan_id=? AND tenant=? AND subject=?',(plan_id,p.tenant,p.subject)).fetchone()
        return None if row is None else self.payload(row)
    def finish(self,p,intent,receipt,items,plan=None):
        with self.transaction() as db:
            if db.execute('SELECT 1 FROM receipts WHERE intent_id=?',(intent,)).fetchone():return
            for item in items:
                db.execute('INSERT INTO item_origins(intent_id,tenant,subject,queue_id,task_key,item_digest,payload_json) VALUES(?,?,?,?,?,?,?)',
                    (intent,p.tenant,p.subject,item['queue_id'],item['task']['canonical_task_key'],digest(item['item']),canonical(item)))
            if plan is not None:db.execute('INSERT INTO plan_origins VALUES(?,?,?,?,?,?)',(plan['native_plan']['id'],intent,p.tenant,p.subject,canonical(plan),digest(plan)))
            db.execute('INSERT INTO receipts VALUES(?,?,?,?)',(intent,canonical(receipt),digest(receipt),time.time()))
