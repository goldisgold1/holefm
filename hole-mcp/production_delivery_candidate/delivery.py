"""Fixed original-image resource, backed by the owned batch ledger only.

No AssetStore constructor or _path/verify call occurs on this read path: those
APIs create directories. No caller path, URL, workspace or tenant is accepted.
"""
from contextlib import closing
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from urllib.parse import urlsplit

from generation_candidate.batch_mcp.assets import AssetStore
from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from hole_mcp.security import Fault

PREFIX = '/production/assets/'
SHA = re.compile(r'^[0-9a-f]{64}$')
MIMES = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp'}
STATES = ('qa_pending', 'qa_pass', 'qa_fail')


def fail(code, status=409):
    raise Fault(code, 'The saved original image is unavailable for this connection', status)


class NativeInputPreview:
    """Server-only hash proof over the actual owned native original reader.

    The expected digest must come from the frozen draft, never a cached upload
    URL. A browser route and session/grant bridge remain separate requirements.
    This factory records no acceptance and never uploads or transforms media.
    """
    def __init__(self, originals, *, enabled=False, max_bytes=64*1024*1024):
        self.originals, self.enabled, self.max_bytes = originals, enabled, max_bytes
        if type(enabled) is not bool or type(max_bytes) is not int or not 1<=max_bytes<=64*1024*1024:
            fail('invalid_native_preview_configuration',503)

    def _read(self, principal, native_asset_id, expected_sha):
        if self.enabled is not True: fail('native_input_preview_disabled',503)
        if not isinstance(expected_sha,str) or not SHA.fullmatch(expected_sha): fail('invalid_asset_digest',400)
        mime,chunks=self.originals.asset(principal,native_asset_id)
        if mime not in MIMES: fail('native_input_preview_requires_image',409)
        return mime,chunks

    def describe(self, principal, native_asset_id, expected_sha):
        mime,chunks=self._read(principal,native_asset_id,expected_sha)
        digest,size=hashlib.sha256(),0
        for chunk in chunks:
            if not isinstance(chunk,bytes): fail('native_input_original_changed')
            size+=len(chunk)
            if size>self.max_bytes: fail('native_input_preview_size_limit',413)
            digest.update(chunk)
        if not size or digest.hexdigest()!=expected_sha: fail('native_input_original_hash_mismatch')
        return {'native_asset_id':native_asset_id,'sha256':expected_sha,'size':size,'mime':mime}

    def chunks(self, principal, record):
        mime,chunks=self._read(principal,record['native_asset_id'],record['sha256'])
        if mime!=record['mime']: fail('native_input_original_changed')
        digest,size=hashlib.sha256(),0
        for chunk in chunks:
            size+=len(chunk)
            if size>record['size'] or size>self.max_bytes: fail('native_input_original_changed')
            digest.update(chunk)
            yield chunk
        if size!=record['size'] or digest.hexdigest()!=record['sha256']: fail('native_input_original_hash_mismatch')


class OwnedImageReader:
    def __init__(self, database, asset_root, native_authority, *, enabled=False, max_bytes=64*1024*1024):
        self.database, self.root = Path(database).absolute(), Path(asset_root).absolute()
        self.authority, self.enabled, self.max_bytes = native_authority, enabled, max_bytes
        if type(enabled) is not bool or type(max_bytes) is not int or not 1 <= max_bytes <= 64*1024*1024:
            fail('invalid_image_reader_configuration', 503)

    @staticmethod
    def _safe(path):
        if any(p.is_symlink() for p in (path, *path.parents)): fail('original_image_storage_unavailable', 503)
        try: return path.resolve(strict=True)
        except OSError: fail('original_image_not_found', 404)

    def _owner(self, principal):
        if self.enabled is not True: fail('original_image_delivery_disabled', 503)
        p = self.authority._owner(principal, 'generation.read')
        if (p.tenant, p.owner, p.role, p.task_owner_id) != ('main', 'Vincent', 'owner', 'ceo'):
            fail('original_image_not_found', 404)
        return p

    def _row(self, principal, sha):
        if not isinstance(sha, str) or not SHA.fullmatch(sha): fail('invalid_asset_digest', 400)
        p = self._owner(principal)
        database = self._safe(self.database)
        with closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True, timeout=1.5)) as db:
            db.execute('PRAGMA query_only=ON')
            row = db.execute('SELECT a.size,a.mime,j.request,j.state,j.id FROM assets a '
                             'JOIN job_assets ja ON ja.sha256=a.sha256 '
                             'JOIN jobs j ON j.id=ja.job_id AND j.tenant=a.tenant AND j.subject=a.subject '
                             "WHERE a.tenant=? AND a.subject=? AND a.sha256=? AND j.state IN ('qa_pending','qa_pass','qa_fail') "
                             'AND length(j.request)<=100000 ORDER BY j.position,j.id LIMIT 1',
                             (p.tenant, p.subject, sha)).fetchone()
        if row is None: fail('original_image_not_found', 404)
        size, mime, request, state, job_id = row
        try: request = json.loads(request)
        except (ValueError, TypeError): fail('original_image_record_invalid', 503)
        if (mime not in MIMES or type(size) is not int or not 1 <= size <= self.max_bytes or
                not isinstance(request, dict) or request.get('stage') != 'first_frame' or
                request.get('route') != 'image_composite' or request.get('model') != 'openai/gpt-image-2.5-sunburst/edit'):
            fail('original_image_not_supported', 409)
        root = self._safe(self.root)
        directory = self._safe(root/AssetStore.partition(p.tenant, p.subject))
        path = self._safe(directory/sha)
        if path.parent != directory or directory.parent != root: fail('original_image_storage_unavailable', 503)
        return {'sha256': sha, 'size': size, 'mime': mime, 'job_id': job_id, 'qa_state': state}, path

    @staticmethod
    def _signature(value):
        return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_nlink)

    def _open(self, path, size):
        before = path.stat()
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
        fd = os.open(path, flags)
        opened = os.fstat(fd)
        if (not stat.S_ISREG(opened.st_mode) or opened.st_size != size or opened.st_nlink != 1 or
                self._signature(before) != self._signature(opened)):
            os.close(fd)
            fail('original_image_changed')
        return os.fdopen(fd, 'rb'), opened

    def describe(self, principal, sha):
        record, path = self._row(principal, sha)
        stream, opened = self._open(path, record['size'])
        digest, size = hashlib.sha256(), 0
        with stream:
            for chunk in iter(lambda: stream.read(256*1024), b''):
                self._owner(principal)
                size += len(chunk)
                if size > record['size']: fail('original_image_changed')
                digest.update(chunk)
            final = os.fstat(stream.fileno())
        latest, latest_path = self._row(principal, sha)
        if (size != record['size'] or digest.hexdigest() != sha or latest != record or latest_path != path or
                self._signature(final) != self._signature(opened) or self._signature(path.stat()) != self._signature(opened)):
            fail('original_image_integrity_failure')
        return record

    def chunks(self, principal, record):
        # Deferred opening keeps an abandoned response from holding a descriptor.
        current, path = self._row(principal, record['sha256'])
        if current != record: fail('original_image_changed')
        stream, opened = self._open(path, record['size'])
        digest, size = hashlib.sha256(), 0
        with stream:
            while True:
                self._owner(principal)
                chunk = stream.read(256*1024)
                if not chunk: break
                size += len(chunk)
                if size > record['size']: fail('original_image_changed')
                digest.update(chunk)
                yield chunk
            final = os.fstat(stream.fileno())
        latest, latest_path = self._row(principal, record['sha256'])
        if (size != record['size'] or digest.hexdigest() != record['sha256'] or latest != record or latest_path != path or
                self._signature(final) != self._signature(opened) or self._signature(path.stat()) != self._signature(opened)):
            fail('original_image_integrity_failure')


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: tuple[tuple[str, str], ...] = field(repr=False)
    body: bytes = field(default=b'', repr=False)


@dataclass(frozen=True)
class Response:
    status: int
    headers: tuple[tuple[str, str], ...]
    body: object = field(repr=False)


class ImageHTTPComponent:
    """Bearer-only first delivery slice; no cookie fallback or signed public URL.

    A browser SSO resource needs its own explicit reviewed grant bridge. This
    component does not silently reuse another browser/client's broader grant.
    """
    def __init__(self, access, reader, *, public_origin, enabled=False):
        p = urlsplit(public_origin)
        if (p.scheme != 'https' or not p.hostname or p.netloc != p.hostname or p.path or p.query or p.fragment or
                not re.fullmatch(r'[a-z0-9.-]+', p.hostname) or type(enabled) is not bool):
            fail('exact_image_resource_origin_required', 503)
        self.access, self.reader = access, reader
        self.origin, self.host, self.enabled = public_origin, p.hostname, enabled

    @staticmethod
    def headers(request):
        if not isinstance(request.headers, (tuple,list)) or len(request.headers) > 32: fail('invalid_headers', 400)
        result, total = {}, 0
        for key, value in request.headers:
            if not isinstance(key, str) or not isinstance(value, str): fail('invalid_headers', 400)
            key = key.lower()
            total += len(key)+len(value)
            if key in result or len(key)>64 or len(value)>16384 or total>24576 or any(c in key+value for c in '\r\n\x00'):
                fail('invalid_headers', 400)
            result[key] = value
        return result

    @staticmethod
    def error(status):
        body = b'Original image unavailable'
        return Response(status, (('Content-Type','text/plain; charset=utf-8'),('Content-Length',str(len(body))),
                                 ('Cache-Control','no-store'),('X-Content-Type-Options','nosniff')), (body,))

    def handle(self, request):
        if self.enabled is not True: return self.error(404)
        try:
            if not isinstance(request, Request): fail('invalid_request', 400)
            if not request.path.startswith(PREFIX) or not SHA.fullmatch(request.path[len(PREFIX):]): fail('not_found', 404)
            if request.method not in {'GET','HEAD'}: fail('method_not_allowed', 405)
            h = self.headers(request)
            if h.get('host') != self.host: fail('invalid_host', 403)
            if h.get('origin') not in {None,self.origin} or h.get('sec-fetch-site') not in {None,'none','same-origin'}:
                fail('invalid_origin', 403)
            if request.body or any(k in h for k in ('transfer-encoding','range')) or h.get('content-length','0') != '0':
                fail('invalid_request', 400)
            authorization = h.get('authorization', '')
            sha = request.path[len(PREFIX):]
            with self.access.bind(authorization) as native:
                grant = self.access.for_principal(native)
                if 'generation.read' not in native.scopes: fail('insufficient_scope', 403)
                principal = BatchPrincipal(native.tenant, native.subject, native.scopes, True, grant.actor, grant.client_id)
                record = self.reader.describe(principal, sha)
            headers = (('Content-Type', record['mime']), ('Content-Length', str(record['size'])),
                       ('Content-Disposition', 'attachment; filename="'+sha+'.'+MIMES[record['mime']]+'"'),
                       ('Cache-Control','private, no-store'), ('Pragma','no-cache'), ('Referrer-Policy','no-referrer'),
                       ('X-Content-Type-Options','nosniff'), ('Cross-Origin-Resource-Policy','same-origin'),
                       ('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'; sandbox"),
                       ('X-Asset-SHA256', sha))
            def body():
                with self.access.bind(authorization) as latest:
                    if (latest.subject, latest.tenant, latest.scopes) != (native.subject, native.tenant, native.scopes):
                        fail('current_access_required', 403)
                    yield from self.reader.chunks(principal, record)
            return Response(200, headers, () if request.method == 'HEAD' else body())
        except Fault as error: return self.error(error.status)
        except Exception: return self.error(503)
