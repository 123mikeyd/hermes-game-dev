"""Private two-build review. Only a deliberate local POST can start either match."""
import argparse
import html
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import uuid
import webbrowser

VERSIONS=('original','revision')

def inside(root,value):
    p=(root/value).resolve()
    if p==root or not p.is_relative_to(root.resolve()): raise ValueError('Outside review directory.')
    return p

def save(p,data):
    tmp=p.with_name(uuid.uuid4().hex+'.tmp')
    with tmp.open('x',encoding='utf-8') as f: json.dump(data,f,indent=2)
    tmp.replace(p)

def spec(root): return json.loads(inside(root,'review.json').read_text('utf-8'))

def choice(root,selected=None):
    info=spec(root); path=inside(root,'choice.json')
    if selected is None: selected=json.loads(path.read_text('utf-8'))['selected'] if path.exists() else 'original'; change=False
    else: change=True
    if selected not in VERSIONS: raise ValueError('Choose original or revision.')
    project=inside(root,Path(info[selected])/'project.godot');
    if not project.is_file(): raise ValueError('Private project is missing.')
    value={'selected':selected,'project':str(project)}
    if change: save(path,value)
    return value

def prepare(root,result):
    config={k:str(inside(root,result[k]).relative_to(root)) for k in (*VERSIONS,'diff')}
    config.update(width=float(result['width']),changed_files=list(result['changed_files']))
    save(inside(root,'review.json'),config);choice(root,'original')

def serve(root,godot,port=0):
    root=Path(root).resolve(); info=spec(root)
    class Review(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send_body(self,status,data,kind='application/json'):
            if not isinstance(data,bytes): data=json.dumps(data).encode()
            self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors 'self'");self.end_headers();self.wfile.write(data)
        def host_ok(self): return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
        def do_GET(self):
            if not self.host_ok():return self.send_body(403,{'error':'Local host required.'})
            if self.path=='/':
                tmpl=(Path(__file__).with_name('review.html')).read_text('utf-8');diff=inside(root,info['diff']); text=diff.read_text('utf-8',errors='replace')[:100000]
                for key in VERSIONS:
                    image=inside(root,'review-images/'+key+'.png');tag=f'<img class="shot" src="/{key}.png" alt="{key.capitalize()} platform in the native match">' if image.is_file() else ''
                    tmpl=tmpl.replace('@@'+key.upper()+'IMAGE@@',tag)
                tmpl=tmpl.replace('@@TOKEN@@',self.server.review_token).replace('@@WIDTH@@',f"{info['width']:g}").replace('@@DIFF@@',html.escape(text));return self.send_body(200,tmpl.encode(),'text/html; charset=utf-8')
            if self.path=='/state':return self.send_body(200,choice(root))
            if self.path in ('/original.png','/revision.png'):
                p=inside(root,'review-images'+self.path)
                if p.is_file():return self.send_body(200,p.read_bytes(),'image/png')
            return self.send_body(404,{'error':'Not found.'})
        def do_POST(self):
            if not self.host_ok() or self.headers.get('Origin')!='http://'+self.headers['Host'] or not secrets.compare_digest(self.headers.get('X-Studio-Review',''),self.server.review_token):return self.send_body(403,{'error':'Use the private review page.'})
            parts=self.path.strip('/').split('/')
            if len(parts)!=2 or parts[1] not in VERSIONS:return self.send_body(404,{'error':'Unknown action.'})
            action,key=parts
            try:
                if action=='choose':return self.send_body(200,choice(root,key))
                if action!='play':return self.send_body(404,{'error':'Unknown action.'})
                if self.server.player is not None and self.server.player.poll() is None:return self.send_body(409,{'error':'Close the open review match before starting another.'})
                if not godot or not Path(godot).is_file():raise ValueError('Godot executable missing. Reopen with your local Godot editor path.')
                project=inside(root,info[key]); launch=inside(root,'play_stage.gd');
                if not (project/'project.godot').is_file() or not launch.is_file():raise ValueError('Missing project or review launcher.')
                local=inside(root,'play-data/'+key); local.mkdir(exist_ok=True,parents=True);env=os.environ.copy();
                for var in ('APPDATA','LOCALAPPDATA','XDG_DATA_HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME'):
                    folder=inside(root,local/var);folder.mkdir(exist_ok=True);env[var]=str(folder)
                self.server.player=subprocess.Popen([str(godot),'--windowed','--resolution','1280x720','--path',str(project),'--log-file',str(local/'match.log'),'--script',str(launch)],cwd=project,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                return self.send_body(200,{'started':key,'pid':self.server.player.pid})
            except (ValueError,OSError,KeyError) as exc:return self.send_body(400,{'error':str(exc)})
    server=HTTPServer(('127.0.0.1',port),Review);server.review_token=secrets.token_hex(24);server.player=None;return server

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--folder',default=str(Path(__file__).resolve().parent));parser.add_argument('--godot',required=True);parser.add_argument('--port',type=int,default=0);parser.add_argument('--open',action='store_true');args=parser.parse_args()
    http=serve(Path(args.folder),args.godot,args.port);url=f'http://127.0.0.1:{http.server_port}/';print(url,flush=True)
    if args.open:webbrowser.open(url)
    try:http.serve_forever()
    finally:http.server_close()
if __name__=='__main__':main()
