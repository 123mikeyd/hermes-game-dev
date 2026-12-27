"""Offline front door for Studio checks; Python standard library, no Hermes or model required."""
import argparse
import importlib
import json
import sys
from pathlib import Path


def module(name):
    return importlib.import_module('.'+name, __package__) if __package__ else importlib.import_module(name)


def check(mode,args,policy=None):
    read=module('review_io').local_read
    def load(key,ext,mib):return read(args[key],ext,mib*1024*1024,policy)
    if mode=='doctor':
        log=load('log_path',('.log','.txt'),16)
        later=load('followup_log',('.log','.txt'),16) if args.get('followup_log') else None
        doctor=module('build_doctor')
        return doctor.diagnose(log) if later is None else doctor.compare(log,later)
    if mode=='unreal':
        a=load('before',('.json',),4); b=load('after',('.json',),4)
        return module('ue_change').compare(a,b)
    if mode=='godot':
        scene=load('scene_path',('.tscn',),4); a=load('current',('.glb',),64); b=load('candidate',('.glb',),64)
        return module('asset_check').review(scene,a,b,args['asset_ref'])
    raise ValueError('Unknown local check.')


def present(mode,report):
    if mode=='godot':return module('asset_check').render(report)
    from html import escape
    def fmt(x):
        if isinstance(x,dict):return '<dl>'+''.join('<dt>'+escape(str(k).replace('_',' ').capitalize())+'</dt><dd>'+fmt(v)+'</dd>' for k,v in x.items())+'</dl>'
        if isinstance(x,list):return '<ul>'+''.join('<li>'+fmt(v)+'</li>' for v in x)+'</ul>' if x else 'None reported'
        if x is None:return 'Not provided'
        return escape(str(x))
    title={'doctor':'Build diagnosis','unreal':'Unreal asset comparison'}[mode]
    return ('''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>'''+title+''' · Nous Game Studio</title><style>*{box-sizing:border-box}body{font:17px/1.5 system-ui,sans-serif;background:#101a22;color:#e6f1f4;margin:0}main{max-width:57rem;margin:auto;padding:clamp(1rem,4vw,3rem)}header{border-bottom:2px solid #79debc}small{letter-spacing:.08em;color:#79debc}h1{margin:.25em 0}dl,ul{margin:.3rem 0;padding:.6rem 1rem;border-left:2px solid #435762}dt{color:#a2d5d5;font-weight:650}dd{margin:0 0 .65rem;overflow-wrap:anywhere}footer{color:#b4c6ca;margin-top:2rem}</style><main><header><small>NOUS GAME STUDIO / PRIVATE REVIEW</small><h1>'''+title+'''</h1></header>'''+fmt(report)+'''<footer>Local report. No project files were changed by this check.</footer></main></html>''')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='mode',required=True)
    d=sub.add_parser('doctor',help='Explain a build log, or compare with a subsequent build.');d.add_argument('log_path');d.add_argument('followup_log',nargs='?')
    u=sub.add_parser('unreal',help='Compare two editor snapshots.');u.add_argument('before');u.add_argument('after')
    g=sub.add_parser('godot',help='Compare a Blender GLB edit against a placed prop in a Godot text scene.');g.add_argument('scene_path');g.add_argument('current');g.add_argument('candidate');g.add_argument('asset_ref',help='Exact res:// path to the current GLB in the scene')
    for parser in (d,u,g):parser.add_argument('--html',action='store_true',help='Print an offline visual report instead of JSON.')
    args=vars(p.parse_args(argv))
    try:
        report=check(args['mode'],args)
        print(present(args['mode'],report) if args.get('html') else json.dumps(report,indent=2,ensure_ascii=True,allow_nan=False))
    except (ValueError,KeyError,TypeError,OSError,RecursionError,OverflowError) as exc:
        print(f'Check not completed: {str(exc)[:240]}',file=sys.stderr);return 2
    return 0

if __name__=='__main__':raise SystemExit(main())
