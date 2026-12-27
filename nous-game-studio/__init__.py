"""Profile-local game authoring tools. Importing the plugin starts no engines."""
import os
from pathlib import Path
import re
from hermes_sdk import Plugin, ToolCall

from .lens import inspect_file
from . import workbench

plugin = Plugin()
plugin.skill('studio-session', 'guide/SKILL.md', 'Turn one gameplay idea or a Blender prop into a private engine-tested prototype.')

def checked(fn,*args):
    try: return fn(*args)
    except (OSError,ValueError,KeyError,TypeError) as exc: return {'error': str(exc)[:800]}

@plugin.tool
def studio_pins(ctx: ToolCall, action: str, project: str, note: str = '', replacement: str = '', change: str = '') -> dict:
    """Manage creator-approved project notes in one explicit absolute local *.crew-pins.json file (not a game folder). Create a fresh file, show notes, pin a note, remove or replace the exact old note only when directed, or review proposed change text without writing. A detected conflict has no brief; otherwise review all pins before acting. Never edits gameplay."""
    from . import crew_pins
    return checked(crew_pins.operate, ctx.services.policy, action, project, note, replacement, change)

@plugin.tool
def studio_words(ctx: ToolCall, description: str = '', term_id: str = '', none_of_these: bool = False, clarification: str = '') -> dict:
    """What's that called? Translate a short creator description into game-dev terms and a reviewable brief. With no arguments return the offline illustrated workbook. For a choice, ask the creator before passing their chosen term_id and the original description. If the creator rejects suggestions, pass none_of_these with the original description. Ask the returned question once; pass their answer as clarification with none_of_these to draft without choosing any term. Draft only; no game edits."""
    from . import word_lookup
    if (none_of_these and term_id) or (clarification and not none_of_these):
        return {'status':'invalid','message':'Choose a term or clarify a rejected suggestion, not both.','applied':False}
    answer=word_lookup.recover(description,clarification) if none_of_these else word_lookup.lookup(description,term_id)
    if not none_of_these and description and answer.get('status') in ('choose','unknown','draft'):answer['can_reject']=True
    page=Path(__file__).with_name('studio-words.html')
    if page.is_file():answer['workbook']=str(page)
    q=description.lower() if isinstance(description,str) else ''
    if (not none_of_these and re.search(r'\b(doorway|entrance|door)\b',q) and re.search(r'\b(dim|dimmer|darken|darker)\b',q)
            and not re.search(r'\b(blender|unreal|unity)\b',q)):
        practice=page.with_name('doorway-practice.html'); answer['engine_card']={'engine':'Godot 4','node':'DoorwayLight','property':'light_energy','before':2.0,'after':0.5,'applied':False,'scope':'Editable practice scene only; not your project.'}
        if practice.is_file():answer['engine_card']['url']=practice.as_uri()
    ids=[o['id'] for o in answer.get('options',[])] or ([answer['id']] if 'id' in answer else [])
    if ids and set(ids)<= {'low-key-lighting','rim-lighting','volumetric-fog'}:
        from urllib.parse import urlencode
        study={'look_ids':ids,'applied':False}
        if page.is_file():study['url']=page.as_uri()+'#'+urlencode({'lighting':description})
        answer['visual_study']=study
    return answer

@plugin.tool
def studio_delivery_check(ctx: ToolCall) -> dict:
    """Launch only the operator-approved Windows Godot player delivery in a temporary copy. Runs a packaged gameplay check only when pinned by the local creator. No chat-provided executable, arguments or scripts. Report artifact, startup, action and shutdown separately. A completed receipt is not a passed delivery."""
    from . import delivery_plan
    def run():
        cfg=ctx.services.settings
        plan=delivery_plan.load(cfg.get('delivery_plan_path',''),cfg.get('delivery_plan_sha256',''),ctx.services.policy.check_read)
        from . import delivery_check
        editor=engines(ctx)['godot'] if plan['probe'] else None
        if plan['probe'] and not editor:raise ValueError('Configure the matching trusted Godot editor to run the approved action.')
        deps={}
        if editor:
            delivery_plan.path_ok(Path(editor)); workbench.allowed(ctx,Path(editor))
        if plan['probe']=='res://AcceptanceTest.gd':
            for key,arg in [('delivery_node_path','collection_node'),('delivery_showdown_path','collection_showdown')]:
                value=cfg.get(key,'')
                if value:
                    dep=Path(value); delivery_plan.path_ok(dep); deps[arg]=workbench.allowed(ctx,dep)
        def execute(out):
            report=delivery_check.check(Path(plan['folder']),plan['exe'],editor=Path(editor) if editor else None,probe=plan['probe'],timeout=plan['timeout'],expected_files=plan['files'],work_root=out,**deps)
            return report
        receipt=workbench.execute(ctx,'delivery',{},execute)
        receipt['delivery_verdict']=receipt.get('result',{}).get('overall','incomplete')
        return receipt
    return checked(run)

@plugin.tool
def studio_stage_edit(ctx: ToolCall, project: str, width: float = 5.1) -> dict:
    """Fork an existing trusted Legends v0.7.6 Godot project on disk, then widen only Hermes Weaver's left side platform in the revision. Supply the absolute project.godot path. Copies both entire playable projects locally (needs disk space), preserves manual edits, returns a diff and private A/B launcher; does not run game code or edit the source."""
    from . import stage_tools
    return checked(stage_tools.edit,ctx,engines,project,width)

@plugin.tool
def studio_stage_choice(ctx: ToolCall, run_id: str, choice: str = 'show') -> dict:
    """Read or change the selected private stage project for a completed stage edit. Supply original or revision only after the director decides; show returns the current editable project. Reversible, no deletion, no publishing or merge."""
    from . import stage_tools
    return checked(stage_tools.select,ctx,run_id,choice)

@plugin.tool
def studio_runs(ctx: ToolCall, run_id: str = '') -> dict:
    """List the latest private studio builds or read one run's receipt, file paths and evidence. No engine launch."""
    return checked(workbench.history,ctx,run_id)

@plugin.tool
def studio_build(ctx: ToolCall, jump_scale: float = 1.0, parent_run: str = '') -> dict:
    """Create a new editable Blender prop and playable Godot 2.5D starter in private storage. Use jump_scale 0.75–1.25 to tune jump speed. Optional parent_run links a fresh recipe variant to an earlier run; it does not copy manual edits. Starts local Blender and Godot. Never publishes or edits the parent."""
    return checked(workbench.build,ctx,engines,jump_scale,parent_run)

@plugin.tool
def studio_unreal(ctx: ToolCall, run_id: str, verify: bool = False) -> dict:
    """Stage a fresh Unreal project using a studio build's original GLB. Set verify=true to run a local Unreal Editor import and level check; staging alone is not an editor test. Never converts GDScript or publishes."""
    return checked(workbench.unreal,ctx,engines,run_id,verify)

@plugin.tool
def studio_export_prop(ctx: ToolCall, blend_path: str, mesh_name: str) -> dict:
    """Export one named static mesh from a trusted local .blend to a fresh GLB and test a new Godot preview. Never save the original. Not a character-rig or animation exporter. Use a local artist-owned file, not an untrusted download."""
    from .artist import export
    return checked(export,ctx,engines,blend_path,mesh_name)

@plugin.tool
def studio_inspect(ctx: ToolCall, path: str) -> dict:
    """Inspect one absolute local project.godot, .uproject or .glb file without starting an editor. For GLB, count triangles per mesh definition, not drawn instances, plus skins, materials, images and animation names."""
    try:
        p=Path(path)
        if not p.is_absolute(): raise ValueError('Use an absolute local file path.')
        p=p.resolve(); denial=ctx.services.policy.check_read(p)
        if denial: return {'error':denial}
        return inspect_file(p)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        return {'error':str(exc)[:512]}

def engines(ctx):
    pf = Path(os.environ.get('ProgramFiles', 'C:/Program Files'))
    base = Path.home()
    patterns = {
        'blender': [(pf, 'Blender Foundation/Blender */blender.exe'), (Path('/'), 'Applications/Blender.app/Contents/MacOS/Blender'), (Path('/usr'), 'bin/blender')],
        'godot': [(base, 'Godot/*/Godot*console.exe'), (Path('/'), 'Applications/Godot.app/Contents/MacOS/Godot'), (Path('/usr'), 'bin/godot*')],
        'unreal': [(pf, 'Epic Games/UE_5.*/Engine/Binaries/Win64/UnrealEditor-Cmd.exe')],
    }
    found = {}
    for name, candidates in patterns.items():
        override = ctx.services.settings.get(name+'_path', '')
        if override:
            paths = [Path(override)]
        else:
            paths = [p for root, mask in candidates for p in root.glob(mask)]
        def ver(p): return tuple(map(int, re.findall(r'\d+', str(p))))
        found[name] = next((str(p.resolve()) for p in sorted(paths, key=ver, reverse=True) if p.is_absolute() and p.is_file() and not ctx.services.policy.check_read(p.resolve())), None)
    return found

def local_review(ctx,mode,args,share):
    from . import studio_local
    import json
    try:
        report=studio_local.check(mode,args,ctx.services.policy.check_read)
    except (OSError,ValueError,KeyError,TypeError,OverflowError,RecursionError) as exc:
        # External input may appear verbatim in a parser exception. Keep it out of the conversation.
        if str(exc) in ('Host denied read access.','Could not read the selected local file.','File is too large for this check.'):
            return {'error':str(exc)}
        return {'error':'Could not check these inputs. Use supported local files. The offline CLI gives parser details privately.'}
    def save(out):
        dest=workbench.child(ctx,out,'report.json',True)
        with dest.open('x',encoding='utf-8') as stream:json.dump(report,stream,indent=2,allow_nan=False)
        result={'report':str(dest),'input_files_modified':False}
        visual=workbench.child(ctx,out,'comparison.html' if mode=='godot' else 'report.html',True)
        with visual.open('x',encoding='utf-8') as stream:stream.write(studio_local.present(mode,report))
        result['comparison' if mode=='godot' else 'readable_report']=str(visual)
        if mode=='godot':
            from .asset_check import play_files
            lab=play_files(report)
            if lab:
                if set(lab)!={'project.godot','lab.tscn','lab.gd','measurements.json'}:raise ValueError('Unexpected lab template set.')
                dest=workbench.child(ctx,out,'bounds-proxy',True);dest.mkdir()
                for name,text in lab.items():
                    with workbench.child(ctx,dest,name,True).open('x',encoding='utf-8') as f:f.write(text)
                result['bounds_proxy']=str(dest/'project.godot')
        return result
    receipt=workbench.execute(ctx,'local_'+mode,{},save)
    if share and receipt['status']=='completed':receipt={**receipt,'shared_findings':report}
    return receipt

@plugin.tool
def studio_asset_check(ctx: ToolCall, scene_path: str, current: str, candidate: str, asset_ref: str, share_findings: bool = False) -> dict:
    """Compare one existing Godot .tscn and two static Blender GLBs on this computer. Use absolute file paths and the scene's res:// path to the current mesh. Writes a new private report only, never runs project scripts. Set share_findings only if the creator wants report contents in model context."""
    return checked(local_review,ctx,'godot',dict(scene_path=scene_path,current=current,candidate=candidate,asset_ref=asset_ref),share_findings)

@plugin.tool
def studio_unreal_change(ctx: ToolCall, before: str, after: str, share_findings: bool = False) -> dict:
    """Compare two local JSON snapshots made by the supplied Unreal editor script. Does not open or change an Unreal project. Absolute input paths; detailed report stays on disk unless the creator opts to share_findings with the model."""
    return checked(local_review,ctx,'unreal',dict(before=before,after=after),share_findings)

@plugin.tool
def studio_build_doctor(ctx: ToolCall, log_path: str, followup_log: str = '', share_findings: bool = False) -> dict:
    """Diagnose a local Godot or Unreal build log; optionally compare a subsequent build log for success evidence. Absolute .log or .txt paths. Does not run builds or change files in the project. Only set share_findings if the creator wants the diagnostic report in model context."""
    return checked(local_review,ctx,'doctor',dict(log_path=log_path,followup_log=followup_log),share_findings)

@plugin.tool
def studio_status(ctx: ToolCall) -> dict:
    """Locate Blender, Godot and Unreal editor executables without launching or installing anything. Null means configure the corresponding engine_path setting."""
    return {'engines': engines(ctx), 'evidence': 'Paths only; engines not launched.', 'local_checks': {'offline_cli':str(Path(__file__).with_name('studio_local.py')), 'chat':'Paths and tool receipts are visible to your configured model. Detailed findings stay on disk unless you opt in. For no model use the Python CLI directly.'}, 'output_root': str(Path(ctx.services.data_dir)/'runs')}
