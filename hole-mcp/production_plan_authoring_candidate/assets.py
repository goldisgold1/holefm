"""Resolve only existing indexed native Generate assets belonging to this owner."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import stat
import re
from .contracts import digest,fail

MIMES={'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp','mp4':'video/mp4','webm':'video/webm','mp3':'audio/mpeg','wav':'audio/wav'}


class SavedNativeAssets:
    def __init__(self,database,media_directory,native_source,source_pins,*,enabled=False):
        self.database,self.directory,self.source=map(lambda p:Path(p).absolute(),(database,media_directory,native_source))
        self.pins,self.enabled=dict(source_pins),enabled
        if (type(enabled) is not bool or self.database.name!='workspace.sqlite' or self.directory!=self.database.parent/'generate/media'
                or set(self.pins)!={'server/generate.ts','server/store.ts'}):fail('exact_native_asset_layout_required',503)
    @staticmethod
    def safe(path):
        if not path.is_file() or any(p.is_symlink() for p in [path,*path.parents]) or path!=path.resolve():fail('native_asset_unavailable',404)
        return path
    def resolve(self,p,asset_id,role):
        if not self.enabled:fail('native_asset_reader_disabled',503)
        if not isinstance(asset_id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}',asset_id):fail('invalid_native_asset_id',400)
        if (p.tenant,p.owner,p.role,p.task_owner_id)!=('main','Vincent','owner','ceo'):fail('native_asset_unavailable',404)
        for name,expected in self.pins.items():
            if hashlib.sha256(self.safe(self.source/name).read_bytes()).hexdigest()!=expected:fail('native_asset_source_changed',503)
        database=self.safe(self.database)
        with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True,timeout=1.5)) as db:
            db.execute('PRAGMA query_only=ON')
            row=db.execute("SELECT data FROM records WHERE kind='gen_asset' AND id=? AND creator_id=? AND length(data)<=16000",(asset_id,p.subject[5:])).fetchone()
        if row is None:fail('native_asset_unavailable',404)
        try:value=json.loads(row[0])
        except ValueError:fail('native_asset_invalid',503)
        if (value.get('id'),value.get('userId'))!=(asset_id,p.subject[5:]):fail('native_asset_unavailable',404)
        ext,mime,size=value.get('ext'),value.get('mime'),value.get('size')
        if ext not in MIMES or MIMES[ext]!=mime or type(size) is not int or not 0<size<=64*1024*1024:fail('native_asset_unsupported')
        if (role=='motion' and not mime.startswith('video/')) or (role=='audio' and not mime.startswith('audio/')) or (role not in {'motion','audio'} and not mime.startswith('image/')):fail('native_asset_role_mismatch')
        path=self.safe(self.directory/(asset_id+'.'+ext)); before=path.stat()
        if path.parent!=self.directory:fail('native_asset_unavailable',404)
        if not stat.S_ISREG(before.st_mode) or before.st_size!=size:fail('native_asset_changed')
        hashed=hashlib.sha256();total=0
        with path.open('rb') as stream:
            while True:
                chunk=stream.read(262144)
                if not chunk:break
                total+=len(chunk)
                if total>size:fail('native_asset_changed')
                hashed.update(chunk)
        after=path.stat()
        if total!=size or (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):fail('native_asset_changed')
        return {'native_asset_id':asset_id,'role':role,'mime':mime,'bytes':size,'sha256':hashed.hexdigest(),
            'native_record_digest':digest(value),'location':str(path),
            'identity':digest({'device':after.st_dev,'inode':after.st_ino,'size':size,'mtime_ns':after.st_mtime_ns}),
            'human_accepted':False,'paid_approval':False}
