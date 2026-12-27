"""SDK boundary for the scoped Weaver stage edit. Copy existing files, don't regenerate."""
from pathlib import Path
import shutil
import sys
from . import workbench, stage_review

BASE=Path(__file__).resolve().parent

def reject_link(p):
    if any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in (p,*p.parents)):
        raise ValueError('Choose an actual project path, not a link or junction.')

def edit(ctx,engines,project,width):
    p=Path(project)
    if not p.is_absolute() or str(p).startswith(('\\\\','//')) or p.name!='project.godot': raise ValueError('Give the absolute local project.godot file of a trusted Legends v0.7.6 game.')
    reject_link(p);p=workbench.allowed(ctx,p); src=p.parent
    if not p.is_file() or p.stat().st_size>1_000_000 or 'Legends of Nous Research v0.7.6' not in p.read_text(encoding='utf-8-sig'): raise ValueError('This stage adapter requires the Legends v0.7.6 project.')
    from . import stage_adapter, stage_fork
    marks={}
    for name in stage_adapter.INPUTS:
        file=src/name; reject_link(file); workbench.child(ctx,src,name); marks[name]=workbench.digest(file)
    plan=stage_adapter.plan(src,width); godot=engines(ctx)['godot']
    if not godot:raise ValueError('Configure the installed Godot 4 editor before preparing a review.')
    def make(out):
        data=stage_fork.create(src,out,plan,check_read=ctx.services.policy.check_read,check_write=ctx.services.policy.check_write)
        for name,before in marks.items():
            if workbench.digest(workbench.child(ctx,out,Path(data['original'])/name))!=before: raise ValueError('A planned input changed while snapshotting; do not play this run.')
        data['width']=width
        for name in ('stage_review.py','review.html'):
            shutil.copyfile(workbench.allowed(ctx,BASE/name),workbench.child(ctx,out,name,True))
        for file in (BASE/'stage_templates').glob('*.gd'):
            shutil.copyfile(workbench.allowed(ctx,file),workbench.child(ctx,out,file.name,True))
        for name in ('review.json','choice.json'): workbench.child(ctx,out,name,True)
        stage_review.prepare(out,data)
        launcher=workbench.child(ctx,out,'Review platform.cmd',True)
        # Only operator-configured paths, not project names, enter this command file.
        def win_arg(v):
            if any(c in v for c in ('"','\r','\n','!')):raise ValueError('Unsupported launcher executable path.')
            return '"'+v.replace('%','%%')+'"'
        launcher.write_text('@echo off\nsetlocal DisableDelayedExpansion\n'+win_arg(sys.executable)+' -I "%~dp0stage_review.py" --godot '+win_arg(str(godot))+' --open\n',encoding='utf-8')
        data['review_launcher']=str(launcher);data['selected_project']=str(Path(data['original'])/'project.godot');data['evidence_scope']='Copied on-disk project and verified file changes; running a native game is a separate check.'
        return data
    return workbench.execute(ctx,'stage_edit',{'source_project':str(p),'stage':'Hermes Weaver','platform':'left side','width':width},make)

def select(ctx,key,choice):
    data=workbench.get(ctx,key)
    if data.get('kind')!='stage_edit' or data.get('status')!='completed': raise ValueError('Choose a completed stage edit from studio_runs.')
    root=workbench.child(ctx,workbench.run_path(ctx,key),'files'); workbench.child(ctx,root,'review.json');workbench.child(ctx,root,'choice.json',choice!='show');
    if choice not in ('show',*stage_review.VERSIONS): raise ValueError('Use show, original, or revision.')
    for k in stage_review.VERSIONS: workbench.child(ctx,root,Path(data['result'][k])/'project.godot')
    return {**stage_review.choice(root,None if choice=='show' else choice),'review_launcher':data['result']['review_launcher']}
