"""Existing private storage; missing-asset reads never create a partition."""
import hashlib
import os
from pathlib import Path
import stat

from generation_candidate.batch_mcp.assets import AssetStore,HEX
from generation_candidate.batch_mcp.engine import BatchError
from .storage import existing_file


class ExistingWorkflowAssets(AssetStore):
    def __init__(self,root,max_bytes=512*1024*1024):
        self.root=Path(root).absolute()
        if (not self.root.is_dir() or self.root.resolve()!=self.root or
                any(p.is_symlink() for p in [self.root,*self.root.parents]) or
                type(max_bytes)is not int or not 1<=max_bytes<=512*1024*1024):
            raise BatchError('preprovisioned_workflow_asset_root_required')
        self.max_bytes=max_bytes

    def verify(self,tenant,subject,sha256):
        if not isinstance(sha256,str) or not HEX.fullmatch(sha256):raise BatchError('invalid_asset_hash')
        target=self.root/self.partition(tenant,subject)/sha256
        path=existing_file(target)
        flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0)
        fd=os.open(path,flags)
        try:
            before=os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or not 0<before.st_size<=self.max_bytes:
                raise BatchError('bounded_workflow_asset_required')
            hashed=hashlib.sha256()
            while True:
                block=os.read(fd,1024*1024)
                if not block:break
                hashed.update(block)
            after=os.fstat(fd);present=path.stat()
            if (hashed.hexdigest()!=sha256 or
                    (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) or
                    (before.st_dev,before.st_ino)!=(present.st_dev,present.st_ino)):
                raise BatchError('workflow_asset_integrity_failure')
        finally:os.close(fd)
        return path
