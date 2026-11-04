"""Read real native Generate originals without constructing/mutating its app."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from production_native_candidate.contracts import fail, identifier

SOURCE_PINS = {
    'server/generate.ts': 'ab985dc6a66c969c2d48e53c1045dcf5f8acb5cf6dafc240ea9d866f7cd5ac31',
    'server/store.ts': 'e208a80b1a0a494ab7dfe7f292a19aef4cdad1d5ca69afc9d27a2b701a5f7332',
}
MIMES = {'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp',
         'mp4':'video/mp4','webm':'video/webm','mp3':'audio/mpeg','wav':'audio/wav'}


class NativeOriginals:
    """Exact main owner's gen_asset indexed row + native generate/media layout.

    Trusted constructor paths are fixed deployment configuration, never tool
    arguments. Every read rechecks native Generate/owner rights through the real
    NativeImageAuthority. No Store/createGenerate constructors, WS URL shortcut,
    native write, upload, media transformation or provider access occurs.
    """
    def __init__(self, authority, database, media_directory, native_source, *, enabled=False,
                 max_bytes=64*1024*1024):
        self.authority = authority
        self.database = Path(database).absolute()
        self.media_directory = Path(media_directory).absolute()
        self.native_source = Path(native_source).absolute()
        self.enabled, self.max_bytes = enabled, max_bytes
        if type(enabled) is not bool or type(max_bytes) is not int or not 1 <= max_bytes <= 512*1024*1024:
            fail('invalid_original_reader_configuration', 503)
        if (self.database.name!='workspace.sqlite' or
                self.media_directory!=self.database.parent/'generate'/'media'):
            fail('native_generate_layout_required',503)

    @staticmethod
    def _safe(path):
        # Reject even an ancestor symlink; resolve() alone would hide it.
        if any(p.is_symlink() for p in (path, *path.parents)):
            fail('native_original_path_not_allowed', 503)
        return path.resolve(strict=True)

    def _owner(self, principal):
        if not self.enabled: fail('native_original_reader_disabled', 503)
        p = self.authority._owner(principal, 'generation.plan')
        if p.tenant != 'main' or p.owner != 'Vincent' or p.role != 'owner':
            fail('native_original_not_found', 404)
        prefix = p.tenant + '.'
        if not p.subject.startswith(prefix): fail('native_original_not_found', 404)
        user_id = p.subject[len(prefix):]
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,96}', user_id): fail('native_original_not_found', 404)
        for name, expected in SOURCE_PINS.items():
            path = self._safe(self.native_source/name)
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                fail('native_original_source_changed', 503)
        return p, user_id

    def _row(self, principal, asset_id):
        p, user_id = self._owner(principal)
        database = self._safe(self.database)
        with closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
            db.execute('PRAGMA query_only=ON')
            row = db.execute("SELECT data FROM records WHERE kind='gen_asset' AND id=? AND creator_id=? AND length(data)<=16000",
                             (asset_id, user_id)).fetchone()
        if row is None: fail('native_original_not_found', 404)
        try: value = json.loads(row[0])
        except (ValueError, TypeError): fail('native_original_record_invalid', 503)
        if not isinstance(value, dict) or (value.get('id'), value.get('userId')) != (asset_id, user_id):
            fail('native_original_not_found', 404)
        ext, mime, size = value.get('ext'), value.get('mime'), value.get('size')
        if ext not in MIMES or mime != MIMES[ext] or type(size) is not int or not 1 <= size <= self.max_bytes:
            fail('native_original_media_not_supported', 409)
        directory = self._safe(self.media_directory)
        path = self._safe(directory/(asset_id+'.'+ext))
        if path.parent != directory: fail('native_original_path_not_allowed', 503)
        return p, value, path

    def asset(self, principal, asset_id):
        identifier(asset_id)
        p, value, path = self._row(principal, asset_id)
        # Opening is deferred until iteration: an abandoned unused iterator
        # cannot leak a file handle. Recheck everything before the first byte.
        def chunks():
            size = 0
            fd = None
            try:
                _, latest, latest_path = self._row(principal, asset_id)
                if latest != value or latest_path != path: fail('native_original_changed',409)
                before = path.stat()
                flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
                fd = os.open(path, flags)
                opened = os.fstat(fd)
                if (not stat.S_ISREG(opened.st_mode) or opened.st_size != value['size'] or
                        (before.st_dev,before.st_ino)!=(opened.st_dev,opened.st_ino)):
                    fail('native_original_changed',409)
                with os.fdopen(fd, 'rb') as stream:
                    while True:
                        self._owner(principal)
                        data = stream.read(256*1024)
                        if not data: break
                        size += len(data)
                        if size > value['size']: fail('native_original_changed', 409)
                        yield data
                    final = os.fstat(stream.fileno())
                _, latest, latest_path = self._row(principal, asset_id)
                current_file = latest_path.stat()
                if (size != value['size'] or latest != value or latest_path != path or
                        (current_file.st_dev,current_file.st_ino)!=(opened.st_dev,opened.st_ino) or
                        (final.st_size, final.st_mtime_ns, final.st_ino, final.st_dev) !=
                        (opened.st_size, opened.st_mtime_ns, opened.st_ino, opened.st_dev)):
                    fail('native_original_changed', 409)
            finally:
                if fd is not None:
                    try: os.close(fd)
                    except OSError: pass
        return value['mime'], chunks()
