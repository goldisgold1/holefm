"""Preserve an existing atomic target's metadata; never add a new permission.

Linux access ACLs are inode xattrs. A new temporary inode must receive the exact
existing ACL after chown/chmod, and preservation failure must abort replacement.
This helper neither changes the source file nor grants an extra user/group.
"""
import errno,os,stat
from pathlib import Path

ACL='system.posix_acl_access'

def _acl(path):
    try:return os.getxattr(path,ACL,follow_symlinks=False)
    except OSError as error:
        if error.errno in {errno.ENODATA,getattr(errno,'ENOATTR',errno.ENODATA),errno.ENOTSUP}:return None
        raise


def preserve_atomic_metadata(source,temporary):
    source,temporary=Path(source),Path(temporary)
    if not source.exists():return
    if source.is_symlink() or temporary.is_symlink():raise PermissionError('Atomic metadata does not follow symbolic links')
    previous=source.stat();current=temporary.stat()
    if not stat.S_ISREG(previous.st_mode) or not stat.S_ISREG(current.st_mode):raise PermissionError('Atomic metadata requires regular files')
    if (previous.st_uid,previous.st_gid)!=(current.st_uid,current.st_gid):os.chown(temporary,previous.st_uid,previous.st_gid,follow_symlinks=False)
    os.chmod(temporary,stat.S_IMODE(previous.st_mode),follow_symlinks=False)
    if hasattr(os,'getxattr'):
        existing=_acl(source)
        if existing is not None:os.setxattr(temporary,ACL,existing,follow_symlinks=False)
        elif _acl(temporary) is not None:os.removexattr(temporary,ACL,follow_symlinks=False)
        if _acl(temporary)!=existing:raise PermissionError('Existing access ACL could not be preserved')
    after=temporary.stat()
    if (after.st_uid,after.st_gid,stat.S_IMODE(after.st_mode))!=(previous.st_uid,previous.st_gid,stat.S_IMODE(previous.st_mode)):
        raise PermissionError('Existing atomic file ownership or mode could not be preserved')
