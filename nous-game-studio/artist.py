"""Export one trusted static Blender mesh; exercise a new Godot scene, not the user's game."""
from pathlib import Path
import re
import shutil
import subprocess
from .lens import inspect_file
from .workbench import allowed, digest, execute

TEMPLATES=Path(__file__).parent/'prop_templates'

def step(out,label,argv):
    log=out/(label+'.log')
    with log.open('wb') as f: run=subprocess.run(argv,cwd=out,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=150,check=False)
    with log.open('rb') as f:
        f.seek(max(log.stat().st_size-128_000,0)); text=f.read().decode('utf-8','replace')
    if run.returncode or re.search(r'^(SCRIPT ERROR|ERROR|Traceback)\b',text,re.M):
        raise ValueError(f'{label} failed: {text[-1400:]} (log: {log})')
    return text


def export(ctx,engines,blend_path,name):
    p=Path(blend_path)
    if str(p).startswith(('\\\\','//')) or not p.is_absolute() or p.suffix.lower()!='.blend': raise ValueError('Select an absolute local trusted .blend file.')
    p=allowed(ctx,p)
    if not p.is_file(): raise ValueError('Blend file not found.')
    if not name or len(name)>240 or '\x00' in name: raise ValueError('Give an exact Blender mesh object name.')
    bins=engines(ctx)
    if not bins['blender'] or not bins['godot']: raise ValueError('Blender and Godot are required.')
    def op(out):
        scene=out/'preview'; scene.mkdir(); glb=scene/'prop.glb'
        step(out,'blender',[bins['blender'],'--background','--factory-startup','--disable-autoexec',str(p),'--python-exit-code','1','--python',str(TEMPLATES/'export_mesh.py'),'--',name,str(glb)])
        stats=inspect_file(glb)
        if stats['external_files'] or stats['meshes']!=1: raise ValueError('Expected one self-contained rigid mesh; export did not meet contract.')
        project=scene/'project.godot'; project.write_text('config_version=5\n[application]\nconfig/name="Studio Prop Review"\nrun/main_scene="res://view.tscn"\n[rendering]\nrenderer/rendering_method="gl_compatibility"\n',encoding='utf-8')
        (scene/'view.tscn').write_text('[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://view.gd" id="1"]\n[node name="Review" type="Node3D"]\nscript = ExtResource("1")\n',encoding='utf-8')
        shutil.copyfile(TEMPLATES/'view.gd',scene/'view.gd')
        cmd=[bins['godot'],'--headless','--path',str(scene)]
        step(out,'import',cmd+['--import']); text=step(out,'preview',cmd+['--quit-after','4'])
        m=re.search(r'^STUDIO_MESH_INSTANCES=(\d+)',text,re.M)
        if not m or int(m[1])<1: raise ValueError('Godot did not instantiate the exported mesh.')
        return {'glb':str(glb),'project':str(project),'asset_sha256':digest(glb),'stats':stats,'godot_mesh_instances':int(m[1]),'evidence':'Imported and instantiated headlessly in Godot; appearance not approved.'}
    return execute(ctx,'prop',{'mesh':name,'source':str(p)},op)
