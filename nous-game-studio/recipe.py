"""Build the original Tide Relay starter in a new, caller-owned directory."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys

TEMPLATES = Path(__file__).resolve().parent / 'templates'
ERROR = re.compile(r'(?:^|\s)(?:(?:SCRIPT|SHADER|USER) )?ERROR:|Traceback \(most recent call last\)', re.MULTILINE | re.IGNORECASE)


def _run(args, log, timeout):
    args = list(map(str, args))
    with log.open('w', encoding='utf-8') as stream:
        try:
            status = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=timeout, check=False).returncode
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f'{log.stem} timed out after {timeout}s; see {log}') from exc
    text = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', log.read_text(encoding='utf-8', errors='replace'))
    if status or ERROR.search(text):
        raise RuntimeError(f'{log.stem} failed ({status}); see {log}\n{text[-1800:]}')
    return text


def build(out: Path, blender: str, godot: str, *, jump_scale: float = 1.0) -> dict:
    if type(jump_scale) not in (int, float) or not .75 <= jump_scale <= 1.25:
        raise ValueError('jump_scale must be a number in [0.75, 1.25]')
    out = Path(out).resolve()
    if not out.is_dir() or any(out.iterdir()):
        raise ValueError('out must be an existing empty directory')
    src, game, qa = (out / name for name in ('source', 'game', 'evidence'))
    for folder in (src, game, qa):
        folder.mkdir()
    script = src / 'model_arena.py'
    shutil.copyfile(TEMPLATES / script.name, script)
    _run([blender, '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1', '--python', script, '--', out], qa/'blender.log', 120)
    for name in ('project.godot', 'shore.tscn', 'export_presets.cfg'):
        shutil.copyfile(TEMPLATES/name, game/name)
    controller = (TEMPLATES/'shore.gd').read_text(encoding='utf-8')
    (game/'shore.gd').write_text(controller.replace('@JUMP_SCALE@', repr(float(jump_scale))), encoding='utf-8')
    probe = qa/'playtest.gd'
    shutil.copyfile(TEMPLATES/probe.name, probe)
    engine = [godot, '--headless', '--path', game]
    _run([*engine, '--log-file', qa/'import-engine.log', '--import'], qa/'import.log', 120)
    output = _run([*engine, '--log-file', qa/'play-engine.log', '--fixed-fps', '60', '--quit-after', '650', '--script', probe], qa/'playtest.log', 40)
    match = re.search(r'^TIDE_RELAY_PASS (\{.+\})$', output, re.MULTILINE)
    if not match:
        raise RuntimeError(f'Gameplay verification did not finish; see {qa / "playtest.log"}')
    trace = json.loads(match[1])
    (qa/'playtest.json').write_text(json.dumps(trace, indent=2), encoding='utf-8')
    web = _export_web(engine, out, qa, output)
    guide = out/'PLAY.md'
    guide.write_text(f'''# Tide Relay — field station 07

Open `game/project.godot` in Godot 4, then press **F6** on `shore.tscn` or **F5** from the editor.
Or run this command directly (in PowerShell, prefix it with `& `):

```text
"{godot}" --path "{game}"
```

Walk with **A/D** or **←/→**. Jump the channel with **Space** and reach the amber survey beacon. **R** restarts; falling into the channel returns you to the west pier.

Edit `source/Tide Relay.blend` in Blender. Export back to `game/arena.glb` as glTF Binary (.glb) with modifiers applied. Keep the deck names `WestPier`, `EastPier` and beacon `SignalLens`; gameplay derives collision and goal position from them. `source/model_arena.py` is the original procedural source. The pilot, camera and HUD are editable in `game/shore.tscn`. No third-party assets or audio.

`evidence/playtest.json` records the real native engine run (simulated keyboard events on the main scene, not a human playtest).

## Browser

{('The single-thread Web export is in `web/`. From this output folder run `python -m http.server 8000 --bind 127.0.0.1 --directory web`, then open http://127.0.0.1:8000/ and click the game to focus it.' if web['exported'] else 'Web export skipped: the matching single-thread Godot release template was not found. Install the Godot export templates and use Project → Export → Web.')}
''', encoding='utf-8')
    return {'blend': str(src/'Tide Relay.blend'), 'glb': str(game/'arena.glb'), 'project': str(game/'project.godot'),
            'launch_instructions': str(guide), 'playtest': str(qa/'playtest.json'), 'evidence_dir': str(qa),
            'blender': str(blender), 'godot': str(godot), 'jump_scale': float(jump_scale), 'web': web}


def _export_web(engine, out, qa, banner):
    version = re.search(r'Godot Engine v(4\.\d+(?:\.\d+)?\.[a-z]+\d*)\.', banner)
    if not version:
        raise RuntimeError('A Godot 4 editor binary is required')
    if os.name == 'nt':
        data = Path(os.environ['APPDATA'])/'Godot'
    elif sys.platform == 'darwin':
        data = Path.home()/'Library/Application Support/Godot'
    else:
        data = Path(os.getenv('XDG_DATA_HOME', Path.home()/'.local/share'))/'godot'
    editor_dir = Path(engine[0]).resolve().parent
    if any((editor_dir/f).exists() for f in ('_sc_', '._sc_')):
        data = editor_dir/'editor_data'
    template = data/'export_templates'/version[1]/'web_nothreads_release.zip'
    result = {'template': str(template), 'exported': False, 'index': None}
    if not template.is_file():
        return result
    target = out/'web'/'index.html'
    target.parent.mkdir()
    _run([*engine, '--log-file', qa/'export-engine.log', '--export-release', 'Web', target], qa/'export.log', 180)
    if not all(target.with_suffix(ext).is_file() and target.with_suffix(ext).stat().st_size for ext in ('.html', '.wasm', '.pck', '.js')):
        raise RuntimeError(f'Incomplete web export: {target.parent}')
    return {**result, 'exported': True, 'index': str(target)}
