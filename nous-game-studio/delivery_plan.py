"""Local operator approval for one trusted Windows Godot delivery. Does not launch it."""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path

if __package__:
    from .review_io import local_read
else:
    from review_io import local_read

MAX_FILES=4096
MAX_BYTES=8*1024**3

def path_ok(path):
    if (not path.is_absolute() or str(path).replace('\\','/').startswith('//') or '..' in path.parts or
        any(':' in part for part in path.parts[1:])):raise ValueError('Choose a local absolute path.')
    if os.name=='nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2,3,6):raise ValueError('Choose a local drive.')
    for item in (*reversed(path.parents),path):
        st=item.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:raise ValueError('Redirected paths are not supported.')

def inventory(folder,policy):
    path_ok(folder)
    if not folder.is_dir() or folder==Path(folder.anchor):raise ValueError('Select one exported delivery folder.')
    todo=[folder]; seen=0;size=0;files={}
    while todo:
        parent=todo.pop()
        if policy(parent):raise ValueError('Host policy denied access.')
        for p in parent.iterdir():
            seen+=1
            if seen>MAX_FILES:raise ValueError('Delivery has too many entries.')
            n=p.name.lower()
            if (n.startswith('.') or n in ('project.godot','export_presets.cfg','credentials','secrets','id_rsa','id_ed25519') or
                n.endswith(('.pfx','.p12','.pem','.key','.keystore','.jks','.env'))):raise ValueError('Select only player-facing files; no project, hidden or signing data.')
            if policy(p):raise ValueError('Host policy denied access.')
            st=p.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:raise ValueError('Linked delivery files are not supported.')
            if stat.S_ISDIR(st.st_mode):todo.append(p);continue
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:raise ValueError('Only regular independent files are supported.')
            size+=st.st_size
            if size>MAX_BYTES:raise ValueError('Delivery exceeds 8 GiB.')
            with p.open('rb') as f:
                opened=os.fstat(f.fileno());h=hashlib.sha256();left=st.st_size
                if not os.path.samestat(st,opened):raise ValueError('File changed while scanning.')
                while left:
                    block=f.read(min(1024**2,left));left-=len(block)
                    if not block:raise ValueError('File changed while scanning.')
                    h.update(block)
                if f.read(1) or os.fstat(f.fileno()).st_mtime_ns!=st.st_mtime_ns:raise ValueError('File changed while scanning.')
            files[p.relative_to(folder).as_posix()]=h.hexdigest()
    return files

def verify_args(exe,probe,timeout):
    if not isinstance(exe,str) or not re.fullmatch(r'[\w .-]+\.exe',exe,re.I) or exe.startswith('.'):raise ValueError('Choose one root-level Windows game executable.')
    if not isinstance(probe,str) or (probe and (not re.fullmatch(r'res://[\w ./-]+\.gd',probe) or any(x in ('.','..','') for x in probe[6:].split('/')))):raise ValueError('Choose a packaged res:// probe.')
    if type(timeout)!=int or not 1<=timeout<=120:raise ValueError('Use a timeout between 1 and 120 seconds.')

def create(folder,exe,probe,timeout,out):
    verify_args(exe,probe,timeout);folder=Path(folder);out=Path(out);path_ok(folder);path_ok(out.parent)
    if not out.is_absolute() or out.suffix.lower()!='.json' or out.resolve().is_relative_to(folder.resolve()):raise ValueError('Choose a new plan JSON outside the delivery.')
    files=inventory(folder,lambda p:None)
    if exe not in files or Path(exe).with_suffix('.pck').name not in files:raise ValueError('EXE and same-name PCK must be present.')
    raw=json.dumps(dict(version=1,folder=str(folder),exe=exe,probe=probe,timeout=timeout,files=files),sort_keys=True,indent=2).encode('utf-8')
    if len(raw)>2*1024**2:raise ValueError('Plan too large.')
    with out.open('xb') as f:f.write(raw)
    return hashlib.sha256(raw).hexdigest()

def load(name,pin,policy):
    if not name or not isinstance(pin,str) or not re.fullmatch('[0-9a-f]{64}',pin):raise ValueError('Set delivery_plan_path and delivery_plan_sha256 in local plugin settings first. No game was launched.')
    raw=local_read(name,('.json',),2*1024**2,policy)
    if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('Approval does not match the plan; nothing launched.')
    p=json.loads(raw)
    if not isinstance(p,dict) or set(p)!={'version','folder','exe','probe','timeout','files'} or type(p['version'])!=int or p['version']!=1:raise ValueError('Unsupported delivery plan.')
    verify_args(p['exe'],p['probe'],p['timeout']);actual=inventory(Path(p['folder']),policy)
    if actual!=p['files'] or p['exe'] not in actual or Path(p['exe']).with_suffix('.pck').name not in actual:raise ValueError('Delivery changed since local approval; nothing launched.')
    return p

def main():
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--folder',type=Path,required=True);cli.add_argument('--exe',required=True);cli.add_argument('--probe',default='');cli.add_argument('--timeout',type=int,default=60);cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args();pin=create(args.folder,args.exe,args.probe,args.timeout,args.out);print('delivery_plan_path:',args.out,'\ndelivery_plan_sha256:',pin)
if __name__=='__main__':main()
