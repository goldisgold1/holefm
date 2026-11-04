"""Owned local-RV originals and browser-cookie preview, fixed IDs only."""
import hashlib
import json
import os
import re
import stat

from production_approval_candidate.contracts import ApprovalError
from production_approval_candidate.http_component import ReviewHTTPComponent
from production_delivery_candidate.delivery import Response
from generation_candidate.batch_mcp.validation import digest
from .contracts import require
from .rv_review import PURPOSE,PREVIEW_PREFIX

ASSET=re.compile(r"^rvoutput_(rv_[a-f0-9]{64})_([ABC])$")
PREVIEW=re.compile(r"^/production/local-rv-original/(review_[a-f0-9]{32})/([a-f0-9]{64})$")
REF_FIELDS={"native_asset_id","sha256","bytes","mime","kind","metadata_revision"}


class RVOriginals:
    def __init__(self,worker,*,enabled=False):self.worker,self.enabled=worker,enabled
    def _row(self,p,asset_id):
        require(self.enabled is True,"local_rv_original_reader_disabled")
        found=ASSET.fullmatch(asset_id) if isinstance(asset_id,str) else None
        require(found is not None,"local_rv_original_not_found")
        run_id,label=found.groups();status=self.worker.status(p,run_id)
        require(status["state"]=="rendered","local_rv_original_not_rendered")
        with self.worker.store.read() as db:
            run=db.execute("SELECT plan FROM runs WHERE id=? AND tenant=? AND subject=?",(run_id,p.tenant,p.subject)).fetchone()
        selected=[r for r in status["variants"] if r["label"]==label]
        require(run is not None and len(selected)==1,"local_rv_original_not_found")
        row=selected[0]
        ref={"native_asset_id":asset_id,"sha256":row["sha256"],"bytes":row["size"],"mime":"video/mp4","kind":"video",
             "metadata_revision":digest({"run_id":run_id,"plan":json.loads(run[0]),"label":label,"rv_id":row["rv_id"],"sha256":row["sha256"],"bytes":row["size"]})}
        return ref,run_id,label
    def describe(self,p,asset_id):
        handle=self.open_original(p,asset_id)
        try:return {k:handle.receipt[k] for k in REF_FIELDS}
        finally:handle.close()
    def open_original(self,p,asset_id):
        ref,run_id,label=self._row(p,asset_id)
        path=self.worker.store.root/run_id/(label+".mp4")
        require(path.is_file() and not path.is_symlink(),"local_rv_original_changed")
        fd=os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0))
        try:
            before=os.fstat(fd)
            require(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size==ref["bytes"],"local_rv_original_changed")
            h=hashlib.sha256()
            while True:
                block=os.read(fd,256*1024)
                if not block:break
                h.update(block)
            require(h.hexdigest()==ref["sha256"] and self._row(p,asset_id)[0]==ref,"local_rv_original_changed")
            os.lseek(fd,0,os.SEEK_SET)
        except BaseException:os.close(fd);raise
        reader=self
        class Original:
            receipt={"schema":"native-vault-original.v1","tenant":p.tenant,"subject":p.subject,"user_id":p.subject[5:],**ref,
                "original_bytes_verified":True,"ownership_verified":True,"provider_called":False,"upload_authorized":False,
                "duration_seconds":None,"duration_verified":False,"provenance":"recorded_local_rv_output"}
            closed=False
            consumed=False
            def close(s):
                if not s.closed:s.closed=True;os.close(fd)
            def chunks(s):
                require(not s.closed and not s.consumed,"local_rv_original_already_consumed");s.consumed=True
                h=hashlib.sha256();size=0
                try:
                    while True:
                        require(reader._row(p,asset_id)[0]==ref,"local_rv_original_changed")
                        block=os.read(fd,64*1024)
                        if not block:break
                        h.update(block);size+=len(block);require(size<=ref["bytes"],"local_rv_original_changed")
                        yield block
                    after=os.fstat(fd);present=path.stat()
                    require(size==ref["bytes"] and h.hexdigest()==ref["sha256"] and
                        (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) and
                        (before.st_dev,before.st_ino)==(present.st_dev,present.st_ino),"local_rv_original_changed")
                finally:s.close()
        return Original()
    def asset(self,p,asset_id):
        h=self.open_original(p,asset_id)
        def chunks():
            try:yield from h.chunks()
            finally:h.close()
        return h.receipt["mime"],chunks()


class RVWorkflowOriginals:
    """Reviewed optional mux; preserves the frozen native/output reader bytes."""
    def __init__(self,other_originals,rv_originals):self.other,self.rvs=other_originals,rv_originals
    def open_original(self,p,asset_id):
        return (self.rvs if isinstance(asset_id,str) and asset_id.startswith("rvoutput_") else self.other).open_original(p,asset_id)
    def describe(self,p,asset_id):
        handle=self.open_original(p,asset_id)
        try:return {k:handle.receipt[k] for k in REF_FIELDS}
        finally:handle.close()
    def asset(self,p,asset_id):
        handle=self.open_original(p,asset_id)
        def chunks():
            try:yield from handle.chunks()
            finally:handle.close()
        return handle.receipt["mime"],chunks()


class RVReviewPreviewHTTP:
    def __init__(self,service,master_originals,*,public_origin,enabled=False):
        checked=ReviewHTTPComponent(service,public_origin=public_origin,enabled=enabled)
        self.service,self.originals,self.origin,self.host,self.enabled=service,master_originals,public_origin,checked.host,enabled
    @staticmethod
    def error(status):
        data=b"Local RV original unavailable"
        return Response(status,(("Content-Type","text/plain; charset=utf-8"),("Content-Length",str(len(data))),("Cache-Control","no-store")),(data,))
    def handle(self,request):
        if self.enabled is not True:return self.error(404)
        handle=None
        try:
            m=PREVIEW.fullmatch(request.path)
            if not m:raise ApprovalError("local_rv_preview_not_found",404)
            if request.method not in {"GET","HEAD"}:raise ApprovalError("method_not_allowed",405)
            headers=ReviewHTTPComponent._headers(request)
            if headers.get("host")!=self.host or headers.get("origin") not in {None,self.origin} or headers.get("sec-fetch-site") not in {None,"same-origin","none"}:
                raise ApprovalError("same_origin_required",403)
            if request.body or any(k in headers for k in ("authorization","transfer-encoding")) or headers.get("content-length","0")!="0":raise ApprovalError("invalid_local_rv_preview_request",400)
            # Browser video elements commonly request bytes=0-. Validate only
            # one ordinary bounded range, then legally ignore it and stream the
            # complete original200. This preserves complete hash verification;
            # no partial-range/seek/path authority is introduced.
            if "range" in headers and not re.fullmatch(r"bytes=(?:[0-9]{1,12}-[0-9]{0,12}|-[0-9]{1,12})",headers["range"]):
                raise ApprovalError("invalid_local_rv_preview_range",400)
            rid,expected=m.groups();s=self.service;row=s._pending(rid);cookie=headers.get("cookie","")
            if row["purpose"]!=PURPOSE:raise ApprovalError("local_rv_preview_not_found",404)
            def live():
                access=s.access.for_browser(cookie,row["client_id"],PURPOSE);s._live_access(row,access)
                with s.store.read() as db:
                    decision=db.execute("SELECT decision FROM decisions WHERE review_id=?",(rid,)).fetchone()
                    if s.store.revoked(db,rid) or decision and decision[0]=="deny":raise ApprovalError("local_rv_preview_denied",403)
                    if not decision and s.clock()>=row["expires"]:raise ApprovalError("review_expired",410)
                return access
            def check():
                access=live()
                # No _fresh: stale preview must not write a revocation/audit row.
                package=s.store.package(row).validate(access)
                with s.source.guard(access,PURPOSE,json.loads(row["target_json"]),phase="current") as fresh:
                    if package.package_digest!=fresh.package_digest:raise ApprovalError("local_rv_preview_source_changed",409)
                    ref=json.loads(fresh.proposal_json)["original"]
                    if ref["sha256"]!=expected:raise ApprovalError("local_rv_preview_not_found",404)
                    return s.native_access.principal(access),ref
            with s._browser_context(row,cookie):
                p,ref=check();handle=self.originals.open_original(p,ref["native_asset_id"])
                r=handle.receipt
                if any(r.get(k)!=v for k,v in ref.items()) or r.get("original_bytes_verified") is not True or r.get("ownership_verified") is not True or (r.get("tenant"),r.get("subject"))!=(p.tenant,p.subject):
                    raise ApprovalError("local_rv_preview_original_changed",409)
            out_headers=(("Content-Type",ref["mime"]),("Content-Length",str(ref["bytes"])),("Accept-Ranges","none"),("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),("X-Content-Type-Options","nosniff"),("Cross-Origin-Resource-Policy","same-origin"))
            if request.method=="HEAD":handle.close();return Response(200,out_headers,())
            original=handle
            def chunks():
                try:
                    with s._browser_context(row,cookie):
                        _,current=check()
                        if current!=ref:raise ApprovalError("local_rv_preview_original_changed",409)
                        for block in original.chunks():
                            # The held original reader rechecks its FD/hash/owner
                            # per chunk. Keep exact grant/consent live without
                            # rehashing the whole master for every 64KiB.
                            live();yield block
                        _,current=check()
                        if current!=ref:raise ApprovalError("local_rv_preview_original_changed",409)
                finally:original.close()
            return Response(200,out_headers,chunks())
        except ApprovalError as error:
            if handle is not None:handle.close()
            return self.error(error.status)
        except Exception:
            if handle is not None:handle.close()
            return self.error(503)
