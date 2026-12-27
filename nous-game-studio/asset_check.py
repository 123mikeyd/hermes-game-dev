"""Byte-only, static Godot 4 + glTF 2 review. Never opens the source project."""
from pathlib import Path
import html
import itertools
import json
import math
import re
import struct

MAX_SCENE = 1_048_576
MAX_GLB = 16 * 1024 * 1024
MAX_JSON = 1_048_576
MAX_POINTS = 350_000  # total transformed index references per version
EPS = 0.001  # one millimetre in a metre-based project

class Unsupported(ValueError):
    """Insufficient information, not evidence of a regression."""


def need(ok, reason):
    if not ok:
        raise Unsupported(reason)


def integer(value, lo, hi):
    need(type(value) is int and lo <= value <= hi, 'Index, count or offset outside supported range.')
    return value


def vector(seq, n):
    need(isinstance(seq, (list, tuple)) and len(seq) == n and all(type(x) in (float,int) and abs(x) <= 1e7 for x in seq), 'Invalid or out-of-range vector.')
    return seq


IDENT = ((1,0,0,0),(0,1,0,0),(0,0,1,0))

def compose(a,b):
    result = tuple(tuple(sum(a[i][k]*b[k][j] for k in range(3)) + (a[i][3] if j==3 else 0) for j in range(4)) for i in range(3))
    for row in result:
        vector(row,4)
    return result


def trs(t=(0,0,0), s=(1,1,1), q=(0,0,0,1)):
    vector(t,3); vector(s,3)
    x,y,z,w = vector(q,4)
    need(abs(x*x+y*y+z*z+w*w-1)<1e-4, 'Non-unit quaternion.')
    r = ((1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)),(2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)),(2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)))
    return tuple(tuple(row[j]*s[j] for j in range(3))+(t[i],) for i,row in enumerate(r))


def point(m,p):
    x,y,z = vector(p,3)
    return vector(tuple(a*x+b*y+c*z+t for a,b,c,t in m),3)


def bounds(points):
    lo, hi = [math.inf]*3, [-math.inf]*3
    for p in points:
        for i in range(3):
            lo[i] = min(lo[i], p[i]); hi[i] = max(hi[i], p[i])
    need(math.isfinite(lo[0]), 'No static triangle positions.')
    return [lo,hi]


def numbers(raw, ctor, n):
    match = re.fullmatch(ctor+r'\(([-+eE\d.,\s]+)\)', raw)
    need(match, 'Unsupported scene transform or size syntax.')
    return vector([float(x) for x in match[1].split(',')], n)


def scene_matrix(props):
    need(not ({'rotation','rotation_degrees','quaternion','basis','top_level','rotation_order'} & props.keys()), 'Unsupported scene rotation/top-level transform; use a baked Transform3D.')
    if 'transform' in props:
        need(not ({'position','scale'} & props.keys()), 'Mixed transform fields.')
        v = numbers(props['transform'],'Transform3D',12)
        # Godot serializes the nine basis elements in row-major order.
        return tuple(tuple(v[i*3:i*3+3])+(v[9+i],) for i in range(3))
    return trs(numbers(props.get('position','Vector3(0,0,0)'),'Vector3',3), numbers(props.get('scale','Vector3(1,1,1)'),'Vector3',3))


def placement(data, ref, unknowns):
    lines = data.decode('utf-8-sig').splitlines()
    need(len(lines) <= 24000, 'Scene line limit exceeded.')
    sections = []; props = None
    for line in lines:
        line = line.strip()
        if not line or line.startswith(';'): continue
        if line.startswith('['):
            need(line.endswith(']') and len(line)<4096 and len(sections)<4096, 'Unsupported scene section or limit.')
            kind = line[1:].split(None,1)[0].rstrip(']')
            attrs = {k:v for k,v in re.findall(r'(\w+)=("[^"\\]*"|ExtResource\("[^"\\]+"\)|[^\s\]]+)',line)}
            attrs = {k:(v[1:-1] if v.startswith('"') else v) for k,v in attrs.items()}
            props = {}; sections.append((kind,attrs,props))
        elif '=' in line and props is not None:
            k,v=line.split('=',1); k=k.strip(); need(k not in props, 'Duplicate scene property.')
            props[k]=v.strip()
    need(sections and sections[0][0]=='gd_scene' and sections[0][1].get('format')=='3', 'Expected Godot 4 text scene format 3.')
    ids=[a['id'] for k,a,p in sections if k=='ext_resource' and a.get('type')=='PackedScene' and a.get('path')==ref]
    need(len(ids)==1,'Expected exactly one PackedScene resource for asset_ref.')
    boxes={a['id']:p for k,a,p in sections if k=='sub_resource' and a.get('type')=='BoxShape3D'}
    nodes={}; targets=[]
    for k,a,p in sections:
        if k!='node': continue
        parent=a.get('parent'); name=a['name']
        need('/' not in name and len(name)<=128 and (parent is None or parent in nodes),'Unsupported scene node name or hierarchy.')
        path='.' if parent is None else name if parent=='.' else parent+'/'+name
        need(len(path)<=1024 and path not in nodes,'Ambiguous or oversized node path.')
        nodes[path]=(a,p)
        if a.get('instance')==f'ExtResource("{ids[0]}")': targets.append(path)
    need(len(targets)==1,'Expected one placed instance; missing or multiple placements.')
    target=targets[0]; parent=nodes[target][0].get('parent')
    def world(path):
        chain=[]
        while path is not None:
            a,p=nodes[path]; need(len(chain)<64,'Scene hierarchy depth limit.')
            need(path==target or ('instance' not in a and a.get('type') in ('Node3D','StaticBody3D','CollisionShape3D')), 'Inherited or unsupported transform ancestor.')
            need(p.get('visible','true')=='true','Hidden placed geometry.')
            chain.append(scene_matrix(p)); path=a.get('parent')
        m=IDENT
        for local in reversed(chain): m=compose(m,local)
        return m
    if any('script' in p for a,p in nodes.values()):
        unknowns.append('Scene scripts were not opened or executed; runtime transforms, materials and collision are unknown.')
    mesh_world = world(target)
    nearby=[]
    for path,(a,p) in nodes.items():
        if a.get('type')!='CollisionShape3D': continue
        owner=a.get('parent'); ba,bp=nodes.get(owner,({},{}))
        if ba.get('type')=='StaticBody3D' and (owner==parent or ba.get('parent') in (target,parent)):
            nearby.append((path,p,bp))
    def collider():
        need(len(nearby)==1,'No unique associated static collider (same body or sibling body); cannot infer a collision union.')
        path,p,bp=nearby[0]
        shape=re.fullmatch(r'SubResource\("([^"\\]+)"\)',p.get('shape',''))
        need(shape and shape[1] in boxes and p.get('disabled','false')=='false' and bp.get('collision_layer','1')!='0','Expected one enabled local BoxShape3D on a collidable static body.')
        size=numbers(boxes[shape[1]].get('size','Vector3(1,1,1)'),'Vector3',3)
        need(min(size)>0, 'Invalid collision box size.')
        cm=world(path)
        axes=[tuple(row[i] for row in cm) for i in range(3)]
        lengths=[math.hypot(*axis) for axis in axes]
        need(min(lengths)>1e-7 and max(lengths)/min(lengths)<1.00001 and all(abs(sum(a*b for a,b in zip(axes[i],axes[j])))<1e-5*lengths[i]*lengths[j] for i,j in ((0,1),(1,2),(0,2))), 'Collapsed, sheared or nonuniformly scaled physics box; bake scale into BoxShape3D size.')
        cb=bounds(point(cm,q) for q in itertools.product(*[(-s/2,s/2) for s in size]))
        return {'node':path,'bounds':cb}
    try:
        cb=collider()
    except Unsupported as exc:
        unknowns.append(str(exc)); cb=None
    return target,mesh_world,cb


def parse_glb(raw):
    magic,ver,length=struct.unpack_from('<4sII',raw)
    need(magic==b'glTF' and ver==2 and length==len(raw),'Invalid GLB header.')
    n,tag=struct.unpack_from('<I4s',raw,12)
    need(tag==b'JSON' and n<=MAX_JSON and n%4==0,'Invalid or oversized GLB JSON chunk.')
    doc=json.loads(raw[20:20+n].decode('utf-8'))
    m,tag=struct.unpack_from('<I4s',raw,20+n)
    need(tag==b'BIN\0' and m%4==0 and 28+n+m==length,'Expected one embedded BIN chunk.')
    need(doc['asset']['version']=='2.0' and len(doc['buffers'])==1,'Expected one glTF 2 buffer.')
    need(not any('uri' in i for i in doc.get('images',[])+doc['buffers']), 'External or data URIs are not supported; nothing was fetched.')
    usable=integer(doc['buffers'][0]['byteLength'],max(0,m-3),m)
    return doc,memoryview(raw)[28+n:28+n+usable]


def inventory(raw, base):
    doc,binbuf=parse_glb(raw)
    need(not any(doc.get(k) for k in ('skins','animations','extensionsUsed','images','textures')),'Skins, animation, extensions and textures are outside this static comparison.')
    def get(table,index):
        arr=doc[table]; return arr[integer(index,0,len(arr)-1)]
    def accessor(index, position):
        a=get('accessors',index); v=get('bufferViews',a['bufferView'])
        fmt={5121:'B',5123:'H',5125:'I',5126:'fff'}.get(a['componentType'])
        need(fmt and ((fmt=='fff')==position) and a['type']==('VEC3' if position else 'SCALAR') and not ('sparse' in a or a.get('normalized')),'Unsupported position/index accessor.')
        reader=struct.Struct('<'+fmt); count=integer(a['count'],1,MAX_POINTS)
        idx=integer(a.get('byteOffset',0),0,len(binbuf)); start=integer(v.get('byteOffset',0),0,len(binbuf))
        length=integer(v['byteLength'],1,len(binbuf)-start); stride=integer(v.get('byteStride',reader.size),reader.size,252)
        need(v['buffer']==0 and idx+(count-1)*stride+reader.size<=length,'Accessor extends beyond its buffer view.')
        return count, lambda i:reader.unpack_from(binbuf,start+idx+i*stride)
    materials=[]; slots=[]; material_ids={}
    def bind(index):
        need(len(slots)<2048, 'Too many placed surfaces.')
        if index not in material_ids:
            need(len(materials)<128, 'Too many used materials.')
            mat={} if index is None else get('materials',index)
            pbr=mat.get('pbrMetallicRoughness',{})
            need(not any('Texture' in key for key in (*mat,*pbr)), 'Texture-dependent material.')
            rgba=list(vector(pbr.get('baseColorFactor',[1]*4),4))
            need(all(0<=c<=1 for c in rgba),'Invalid base color.')
            name=mat.get('name','(unnamed)' if index is not None else '(default)')
            need(isinstance(name,str) and len(name)<=160,'Invalid material name.')
            # Ignore opaque metadata and compare actual used core PBR values.
            rec={'name':name,'rgba':rgba,'roughness':pbr.get('roughnessFactor',1),'metallic':pbr.get('metallicFactor',1),'emissive':list(vector(mat.get('emissiveFactor',[0]*3),3)),'alpha_mode':mat.get('alphaMode','OPAQUE'),'double_sided':mat.get('doubleSided',False)}
            need(type(rec['double_sided']) is bool and rec['alpha_mode'] in ('MASK','BLEND','OPAQUE'),'Invalid material mode.')
            if rec['alpha_mode']=='MASK': rec['cutoff']=mat.get('alphaCutoff',.5)
            vector([rec['roughness'],rec['metallic'],rec.get('cutoff',.5)],3)
            material_ids[index]=len(materials); materials.append(rec)
        slots.append(material_ids[index])
    seen=set(); budget=MAX_POINTS
    def walk(ix, matrix,depth):
        nonlocal budget
        need(depth<64 and len(seen)<1024 and ix not in seen,'Cyclic, repeated, deep or oversized glTF node tree.')
        node=get('nodes',ix); seen.add(ix)
        if 'matrix' in node:
            v=vector(node['matrix'],16)
            need(v[3::4]==[0,0,0,1] and not {'translation','rotation','scale'}.intersection(node),'Invalid affine glTF matrix.')
            local=tuple(tuple(v[4*j+i] for j in range(4)) for i in range(3))
        else:
            local=trs(node.get('translation',(0,0,0)),node.get('scale',(1,1,1)),node.get('rotation',(0,0,0,1)))
        matrix=compose(matrix,local)
        if 'mesh' in node:
            mesh=get('meshes',node['mesh'])
            for prim in mesh['primitives']:
                need(prim.get('mode',4)==4 and not prim.get('targets'),'Only static triangle meshes are measured.')
                bind(prim.get('material'))
                n,pos=accessor(prim['attributes']['POSITION'],True)
                if 'indices' in prim:
                    count,index=accessor(prim['indices'],False)
                else:
                    count,index=n,None
                budget-=count; need(budget>=0 and count%3==0,'Triangle budget or index count unsupported.')
                for i in range(count):
                    j=integer(index(i)[0],0,n-1) if index else i
                    yield point(matrix,pos(j))
        for child in node.get('children',[]): yield from walk(child,matrix,depth+1)
    roots=get('scenes',doc.get('scene',0))['nodes']
    box=bounds(p for root in roots for p in walk(root,base,0))
    return {'bounds':box,'materials':materials,'surface_slots':slots}


def review(scene:bytes,current:bytes,candidate:bytes,asset_ref:str)->dict:
    """Static measurements in Godot world units. Invalid/unsupported evidence is unknown."""
    r={'status':'unknown','asset_ref':'','before':None,'after':None,'collider':None,'findings':[],'unknowns':[]}
    try:
        need(all(type(x) is bytes and 0<len(x)<=cap for x,cap in ((scene,MAX_SCENE),(current,MAX_GLB),(candidate,MAX_GLB))), 'Missing, oversized or non-byte input.')
        need(isinstance(asset_ref,str) and len(asset_ref)<=512 and re.fullmatch(r'res://[\w ./-]+\.glb',asset_ref,re.I) and not any(x in ('','.','..') for x in asset_ref[6:].split('/')), 'Expected a local res:// GLB path without traversal.')
        r['asset_ref']=asset_ref
        r['placement'],world,r['collider']=placement(scene,asset_ref,r['unknowns'])
        r['before']=inventory(current,world)
        r['after']=inventory(candidate,world)
        before,after=r['before'],r['after']; findings=r['findings']
        if (before['materials'],before['surface_slots']) != (after['materials'],after['surface_slots']):
            def groups(v):
                result={}
                for mat in v['materials']:
                    result.setdefault(mat['name'],[]).append(mat)
                return result
            src,dst=groups(before),groups(after)
            removed=sorted(src.keys()-dst.keys()); added=sorted(dst.keys()-src.keys()); updated=[]; changes=[]
            if removed: changes.append('No longer used: '+', '.join(removed)+'.')
            if added: changes.append('Newly used: '+', '.join(added)+'.')
            for name in sorted(src.keys() & dst.keys()):
                if src[name]==dst[name]: continue
                updated.append(name)
                if len(src[name])==len(dst[name])==1:
                    keys=sorted(key for key in src[name][0].keys()|dst[name][0].keys() if src[name][0].get(key)!=dst[name][0].get(key))
                    changes.append(name+': '+', '.join('base color (RGBA)' if k=='rgba' else k.replace('_',' ') for k in keys)+' changed.')
                else: changes.append(name+': settings or number of same-named materials changed.')
            if not changes: changes.append('Ordered material bindings differ between placed surfaces.')
            findings.append({'kind':'material','removed':removed,'added':added,'updated':updated,'detail':' '.join(changes)})
        if r['collider'] is None: raise Unsupported('Collision-edge comparison unavailable.')
        for side,sign in enumerate((-1,1)):
            for axis,letter in enumerate('xyz'):
                collider=r['collider']['bounds'][side][axis]
                a,b=[sign*(v['bounds'][side][axis]-collider) for v in (before,after)]
                if abs(b-a)<=EPS: continue
                worse=abs(b)>abs(a)+EPS or (a*b<0 and abs(b)>EPS)
                detail=('Visible extent beyond box (possible overhang).' if b>EPS else 'Box extends beyond visible bounds.' if b<-EPS else 'Visible edge now aligns with box.')
                findings.append({'kind':'collision_edge','face':letter+('-','+')[side],'before':a,'after':b,'worse':worse,'detail':detail})
        r['status']='review' if any(f.get('worse') for f in findings) else ('unchanged' if current==candidate else 'changed')
        if current!=candidate and not findings:
            r['unknowns'].append('Files differ without a measured edge or core material change; other geometry or metadata may differ.')
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,struct.error,OverflowError,RecursionError) as exc:
        r['unknowns'].append(str(exc)[:240] if isinstance(exc,Unsupported) else 'Malformed or unsupported scene/GLB data.')
    r['limitations']=['World-axis bounding boxes, not mesh contact surfaces. One placed static GLB and one associated static box only; edge changes smaller than 0.001 world units are ignored.', 'Scene/resource scripts, importer settings, inherited overrides, shaders, other colliders and player behavior are not executed or verified. Geometry inside identical bounds can change.']
    return r


def play_files(report:dict)->dict[str,str]:
    """Files for a NEW private Godot project. Never copy any supplied scene, script or GLB."""
    if report['status']=='unknown': return {}
    data={}
    for k in ('before','after','collider'):
        box=report[k]['bounds']; need(len(box)==2,'Invalid bounds.')
        data[k]=[list(vector(v,3)) for v in box]
        need(all(a<=b for a,b in zip(*box)), 'Reversed bounds.')
        if k!='collider': data[k+'_rgba']=list(vector(report[k]['materials'][0]['rgba'],4))
    folder=Path(__file__).with_name('asset_check_templates')
    files={k:(folder/k).read_text(encoding='utf-8') for k in ('project.godot','lab.tscn','lab.gd')}
    files['measurements.json']=json.dumps(data,allow_nan=False)
    return files


def swatch(rgb):
    def srgb(v):
        v=min(1,max(0,float(v)))
        return round(255*(12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055))
    return '#'+''.join(f'{srgb(v):02x}' for v in rgb[:3])


def render(report:dict)->str:
    """Self-contained script-free front/plan bounds comparison. Same scale in both versions."""
    esc=lambda v:html.escape(str(v),quote=True)
    r=report
    style='''*{box-sizing:border-box}body{margin:0;background:#101b22;color:#deecea;font:16px/1.55 system-ui,sans-serif}main{max-width:1080px;margin:auto;padding:4vw}h1{font-size:clamp(30px,5vw,52px);line-height:1.12;margin:.3em 0}h2{margin:.1em 0;font-size:23px}small,b{letter-spacing:.1em;color:#aed3cf}header{border-bottom:1px solid #34434b;margin-bottom:20px}code{overflow-wrap:anywhere}article{background:#192932;border:1px solid #394b55;border-radius:12px;padding:18px}.panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:12px;margin-top:14px}svg{display:block;background:#14212a;width:100%;border-radius:8px}.axis{stroke:#32434e;stroke-dasharray:3 4}.hit{stroke:#ffe39b;stroke-width:2;stroke-dasharray:6 3;fill:none}#hit:not(:checked)~.panels .hit{display:none}label{cursor:pointer;color:#ffe39b}.chip{display:inline-block;width:1em;height:1em;border:1px solid #a6b5bb;border-radius:3px;margin-right:.4em;vertical-align:middle}li{margin:.4em 0}details{padding:.7em 0}'''
    page=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>Quayside · Asset review</title><style>'+style+'</style><main><header><small>QUAYSIDE &nbsp; / &nbsp; PRIVATE ASSET REVIEW</small><h1>Do the visual and collision edges still match?</h1><p><code>'+esc(r.get('asset_ref',''))+'</code> · '+esc(r.get('placement','Placement unknown'))+' · <b>'+esc(r['status']).upper()+'</b></p></header>']
    if r['status']!='unknown':
        boxes=[r[k]['bounds'] for k in ('before','after','collider')]
        page.append('<h2>Schematic comparison</h2><p>Solid: placed mesh bounds, tinted by the first used material. Dashed gold: static collision bounds. Both panels use the same world-space scale.</p><input type="checkbox" id="hit" checked> <label for="hit">Show collision</label><div class="panels">')
        for n,version in enumerate(('before','after')):
            mats=r[version]['materials']; col=swatch(mats[0]['rgba'])
            page.append(f'<article><small>0{n+1} / {("CURRENT","CANDIDATE")[n]}</small><h2>{version.title()}</h2>')
            for axis,title in ((1,'Front · X / Y'),(2,'Plan · X / Z')):
                lo=[min(b[0][i] for b in boxes) for i in (0,axis)]; hi=[max(b[1][i] for b in boxes) for i in (0,axis)]
                scale=min(330/max(hi[0]-lo[0],.001),100/max(hi[1]-lo[1],.001)); cx=(lo[0]+hi[0])/2; cy=(lo[1]+hi[1])/2
                def rect(box,attrs):
                    a,b=box; x=190+(a[0]-cx)*scale; y=64+((cy-b[axis]) if axis==1 else (a[axis]-cy))*scale
                    return f'<rect {attrs} x="{x:.3f}" y="{y:.3f}" width="{max(.5,(b[0]-a[0])*scale):.3f}" height="{max(.5,(b[axis]-a[axis])*scale):.3f}"/>'
                page.append(f'<p>{title}</p><svg role="img" aria-label="{version} {title} bounds" viewBox="0 0 380 128"><path class="axis" d="M12 64 H368 M190 4 V124"/>'+rect(boxes[n],f'fill="{col}" stroke="#deecea"')+rect(boxes[2],'class="hit"')+'</svg>')
            for m in mats:
                page.append(f'<p><i class="chip" style="background:{swatch(m["rgba"])}"></i>{esc(m["name"])} · metal {m["metallic"]:.3g} · rough {m["roughness"]:.3g}</p>')
            page.append('</article>')
        page.append('</div>')
    page.append('<h2>What changed</h2><ul>')
    for f in r['findings']:
        prefix=(f'{esc(f["face"])}: {f["before"]:+.4g} → {f["after"]:+.4g} units. ' if f['kind']=='collision_edge' else '')
        page.append('<li>'+prefix+esc(f['detail'])+'</li>')
    if not r['findings']: page.append('<li>'+('No comparable measurement.' if r['status']=='unknown' else 'No measured material or collision-edge change.')+'</li>')
    page.append('</ul><h2>Scope &amp; unknowns</h2><ul>')
    page.extend('<li>'+esc(s)+'</li>' for s in [*r['unknowns'],*r['limitations']])
    return ''.join(page)+'</ul></main></html>'