"""Immutable run directories. Never open user-authored projects in an engine."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path


def allowed(ctx,p,write=False):
    p=p.resolve()
    denial=(ctx.services.policy.check_write if write else ctx.services.policy.check_read)(p)
    if denial: raise ValueError(denial)
    return p


def root(ctx): return Path(ctx.services.data_dir)/'runs'


def run_path(ctx,key):
    if not re.fullmatch('[0-9a-f]{16}',key): raise ValueError('Use a run_id from studio_runs.')
    base=root(ctx).resolve(); p=(base/key).resolve()
    if p.parent!=base: raise ValueError('Refusing redirected run directory.')
    return p


def child(ctx,base,path,write=False):
    p=(base/path).resolve()
    if not p.is_relative_to(base.resolve()): raise ValueError('Artifact outside the run.')
    return allowed(ctx,p,write)


def get(ctx,key):
    run=run_path(ctx,key); p=child(ctx,run,'receipt.json')
    if not p.is_file(): raise ValueError('No receipt for that run.')
    if p.stat().st_size>512_000: raise ValueError('Oversized receipt.')
    return json.loads(p.read_text(encoding='utf-8'))


def history(ctx,key):
    if key: return get(ctx,key)
    base=allowed(ctx,root(ctx)); rows=[]
    if base.is_dir():
        for p in base.iterdir():
            if not re.fullmatch('[0-9a-f]{16}',p.name): continue
            try: receipt=get(ctx,p.name)
            except (OSError,ValueError): continue
            rows.append({k:receipt.get(k) for k in ('run_id','created','kind','status','parent','jump_scale')})
    rows.sort(key=lambda x:str(x['created']),reverse=True)
    return {'runs':rows[:30],'total':len(rows)}


def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()


def execute(ctx,kind,params,operation):
    key=uuid.uuid4().hex[:16]; p=allowed(ctx,run_path(ctx,key),True); p.mkdir(exist_ok=False,parents=True)
    output=child(ctx,p,'files',True); output.mkdir()
    receipt=child(ctx,p,'receipt.json',True)
    data=dict(run_id=key,kind=kind,status='started',created=datetime.now(timezone.utc).isoformat(),directory=str(output),**params)
    def save():
        temp=child(ctx,p,'receipt.tmp',True); temp.write_text(json.dumps(data,indent=2),encoding='utf-8'); temp.replace(receipt)
    save()
    try:
        data['result']=operation(output)
        data['status']='completed'
    except Exception as exc:
        data.update(status='failed',error=f'{type(exc).__name__}: {exc}'[:1800])
    save(); return data


def build(ctx,engines,jump_scale,parent):
    if not 0.75<=jump_scale<=1.25: raise ValueError('jump_scale must be between 0.75 and 1.25.')
    if parent:
        prev=get(ctx,parent)
        if prev.get('kind')!='godot' or prev.get('status')!='completed': raise ValueError('Parent must be a completed starter build.')
    bins=engines(ctx)
    missing=[k for k in ('blender','godot') if not bins[k]]
    if missing: raise ValueError('Missing executable: '+', '.join(missing)+'. Configure the engine_path setting(s).')
    from . import recipe
    def op(out):
        data=recipe.build(out,bins['blender'],bins['godot'],jump_scale=jump_scale)
        if data.get('error') or data.get('success') is False: raise RuntimeError(str(data))
        glb=child(ctx,out,data['glb']); proj=child(ctx,out,data['project'])
        if not glb.is_file() or not proj.exists(): raise ValueError('Missing expected build output.')
        return {**data,'glb':str(glb),'project':str(proj),'asset_sha256':digest(glb)}
    return execute(ctx,'godot',{'jump_scale':jump_scale,'parent':parent or None},op)


def unreal(ctx,engines,key,verify):
    data=get(ctx,key)
    if data.get('kind') not in ('godot','prop') or data.get('status')!='completed': raise ValueError('Choose a completed Godot starter or prop export.')
    glb=child(ctx,run_path(ctx,key),data['result']['glb'])
    if digest(glb)!=data['result']['asset_sha256']: raise ValueError('Source asset changed since build. Make a new build before handoff.')
    editor=engines(ctx)['unreal'] if verify else None
    if verify and not editor: raise ValueError('Unreal editor not found. Use verify=false to stage without running.')
    from . import unreal_ops
    def op(out):
        staged=unreal_ops.stage(out,glb)
        verified=unreal_ops.verify(out,editor) if verify else None
        for r in (staged,verified):
            if r and (r.get('error') or r.get('success') is False or r.get('ok') is False): raise RuntimeError(str(r))
        return {'stage':staged,'editor_check':verified,'editor_requested':verify}
    return execute(ctx,'unreal',{'parent':key},op)
