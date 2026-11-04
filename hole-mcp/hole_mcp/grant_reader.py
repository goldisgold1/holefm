"""Read-only active-grant validation for a private worker; no signing key access."""
from contextlib import closing
from pathlib import Path
import sqlite3,time


class GrantReader:
    def __init__(self,path,sso,clock=time.time):
        self.path=Path(path).resolve();self.sso=sso;self.clock=clock
        if not self.path.is_file():raise ValueError('An existing approved grant journal is required')

    def active(self,claims):
        try:
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=1.5)) as db:
                db.row_factory=sqlite3.Row
                row=db.execute('SELECT subject,binding,resource,scope,expires,revoked FROM grants WHERE id=?',(claims.get('grant_id',''),)).fetchone()
            if not row or row['revoked'] or row['expires']<=self.clock() or row['subject']!=claims['sub'] or row['resource']!=claims['aud']:
                return False
            token_scopes=set(claims.get('scope','').split());grant_scopes=set(row['scope'].split())
            live=self.sso.current(row['subject'],row['binding'])
            return bool(live and token_scopes<=grant_scopes<=set(live['scopes']))
        except Exception:
            return False
