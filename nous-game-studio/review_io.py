"""Bounded reads of explicitly selected regular files. Never traverses a project."""
from pathlib import Path
import os
import stat


def local_read(name, extensions, cap, policy=None):
    if not isinstance(name,str) or not name or '\x00' in name or name.replace('\\','/').startswith('//'):
        raise ValueError('Choose a local file, not a network share or URL.')
    p=Path(name)
    if not p.is_absolute() or '..' in p.parts or p.suffix.lower() not in extensions or '://' in name:
        raise ValueError('Choose an absolute local '+ ' or '.join(extensions)+' file.')
    if os.name=='nt':
        import ctypes
        reserved=getattr(os.path,'isreserved',lambda name: Path(name).is_reserved())
        if any(':' in s or s.endswith((' ','.')) or reserved(s) for s in p.parts[1:]) or ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) not in (2,3,6):
            raise ValueError('Choose a regular file on a local drive.')
    if policy and policy(p): raise ValueError('Host denied read access.')
    try:
        for parent in (*reversed(p.parents),p):
            st=parent.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
                raise ValueError('Linked or redirected inputs are not supported.')
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise ValueError('Choose a regular, unlinked local file.')
        if st.st_size>cap:raise ValueError('File is too large for this check.')
        with p.open('rb') as f:
            opened=os.fstat(f.fileno())
            if not os.path.samestat(st,opened):raise ValueError('Input changed; run again.')
            data=f.read(cap+1); after=os.fstat(f.fileno())
        if len(data)>cap: raise ValueError('File is too large for this check.')
        if len(data)!=st.st_size or after.st_mtime_ns!=st.st_mtime_ns:raise ValueError('Input changed; run again.')
        return data
    except OSError: raise ValueError('Could not read the selected local file.') from None
