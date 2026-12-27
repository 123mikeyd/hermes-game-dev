"""Bounded, read-only metadata lens. Never follows glTF URIs or editor plugins."""
import json
import re
import struct
from pathlib import Path

LIMIT = 8 * 1024**2

def inspect_file(p: Path):
    if not p.is_file(): raise ValueError('Select a single local asset or manifest file.')
    n = p.stat().st_size
    report = {'path': str(p), 'bytes': n, 'evidence': 'Static metadata only; no editor or game was run.'}
    if p.suffix.lower() == '.glb':
        with p.open('rb') as f:
            if f.read(7) == b'version': raise ValueError('Looks like a Git LFS pointer; supply the actual GLB.')
            f.seek(0); header = f.read(20)
            if len(header)!=20: raise ValueError('Truncated GLB header.')
            magic, version, total, chunk, tag = struct.unpack('<4sIIII',header)
            if (magic, version, total, tag) != (b'glTF', 2, n, 0x4E4F534A) or chunk>min(n-20,LIMIT) or chunk%4: raise ValueError('Invalid GLB 2 header, length or JSON budget.')
            doc = json.loads(f.read(chunk))
        meshes = doc.get('meshes',[]); access = doc.get('accessors',[]); tris=0
        for mesh in meshes:
            for prim in mesh['primitives']:
                idx=prim.get('indices',prim['attributes'].get('POSITION'))
                if not isinstance(idx,int) or not 0<=idx<len(access): raise ValueError('Invalid mesh accessor.')
                count=access[idx]['count']; mode=prim.get('mode',4)
                if not isinstance(count,int) or count<0: raise ValueError('Invalid mesh primitive count.')
                tris+=count//3 if mode==4 else max(count-2,0) if mode in (5,6) else 0
        anims=doc.get('animations',[])
        report.update(kind='glb', meshes=len(meshes), mesh_triangles=tris, skins=len(doc.get('skins',[])), materials=len(doc.get('materials',[])), images=len(doc.get('images',[])), animation_count=len(anims), animations=[str(a.get('name','(unnamed)'))[:120] for a in anims[:64]], external_files=sum(bool(x.get('uri')) and not x['uri'].startswith('data:') for k in ('images','buffers') for x in doc.get(k,[])))
    elif p.name=='project.godot' or p.suffix.lower()=='.uproject':
        if n>LIMIT: raise ValueError('Manifest exceeds 8 MiB.')
        text=p.read_text(encoding='utf-8-sig')
        if p.name=='project.godot':
            def field(k):
                m=re.search('^'+re.escape(k)+r'\s*=\s*"([^"\n]*)"',text,re.M); return m[1][:256] if m else None
            report.update(kind='godot',name=field('config/name'),main_scene=field('run/main_scene'),rendering_method=field('renderer/rendering_method'))
        else:
            doc=json.loads(text); report.update(kind='unreal', name=p.stem, engine=doc.get('EngineAssociation'), enabled_plugins=[str(x['Name'])[:128] for x in doc.get('Plugins',[]) if x.get('Enabled')][:128])
    else: raise ValueError('Supported: project.godot, .uproject or .glb.')
    return report
