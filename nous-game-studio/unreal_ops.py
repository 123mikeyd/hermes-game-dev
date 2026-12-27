"""Stage an isolated content-only UE project. Never discover or open existing games."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import stat

TEMPLATE = Path(__file__).resolve().with_name('templates_unreal')
FILES = ('StudioPreview.uproject', 'Config/DefaultEngine.ini', 'Automation/build_preview.py', 'README.md')
SOURCE = 'SourceArt/Studio.glb'
RECEIPT = 'unreal-receipt.json'


def _source(glb):
    glb = Path(glb)
    if glb.suffix.lower() != '.glb' or not glb.is_file() or glb.stat().st_size > 128 * 1024**2:
        raise ValueError('Expected a local studio GLB (at most 128 MiB)')
    data = glb.read_bytes()
    if len(data) < 28 or struct.unpack_from('<4sII', data) != (b'glTF', 2, len(data)):
        raise ValueError('Not a complete GLB version 2 file')
    n, tag = struct.unpack_from('<I4s', data, 12)
    end = 20+n
    if tag != b'JSON' or n%4 or end+8 > len(data):
        raise ValueError('Invalid GLB JSON chunk')
    size, tag = struct.unpack_from('<I4s', data, end)
    if tag != b'BIN\x00' or not size or size%4 or end+8+size != len(data):
        raise ValueError('Expected one embedded binary mesh buffer')
    try:
        doc = json.loads(data[20:end].decode('utf-8'))
        if doc['asset']['version'] != '2.0' or not doc['meshes'] or not 0 <= size-doc['buffers'][0]['byteLength'] <= 3:
            raise ValueError('Expected a glTF 2.0 scene with mesh data')
        if any('uri' in resource for resource in doc['buffers'] + doc.get('images', [])):
            raise ValueError('Only self-contained GLBs with embedded buffers and images are accepted')
    except (TypeError, AttributeError, IndexError, KeyError) as exc:
        raise ValueError('Invalid GLB scene description') from exc
    return data


def _linked(p):
    return p.is_symlink() or bool(getattr(p.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _root(out):
    out = Path(out).absolute()
    if any(_linked(p) for p in (out, *out.parents) if p.exists() or p.is_symlink()):
        raise ValueError('Linked project paths are not supported')
    return out.resolve()


def stage(out: Path, glb: Path) -> dict:
    out = _root(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError('Expected a new empty project directory')
    data = _source(glb)
    out.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        (out/name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEMPLATE/name, out/name)
    (out/SOURCE).parent.mkdir()
    (out/SOURCE).write_bytes(data)
    receipt = {'status':'staged', 'editor_verified':False, 'project_file':FILES[0],
               'source_file':SOURCE, 'source_sha256':hashlib.sha256(data).hexdigest()}
    (out/RECEIPT).write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return receipt


def verify(out: Path, editor: str) -> dict:
    """Only launch a fixed editor script in an unchanged, freshly staged project."""
    out = _root(out)
    names = set(FILES) | {SOURCE, RECEIPT, 'Config', 'Automation', 'SourceArt'}
    for p in out.rglob('*'):
        if _linked(p) or (not p.is_dir() and p.stat().st_nlink > 1) or p.relative_to(out).as_posix() not in names:
            raise ValueError('Verification requires a fresh, unmodified staged project')
    if any(not (out/f).is_file() or (out/f).read_bytes() != (TEMPLATE/f).read_bytes() for f in FILES):
        raise ValueError('Project template is missing or modified; stage a fresh project')
    r = json.loads((out/RECEIPT).read_text(encoding='utf-8'))
    if r.get('status') != 'staged' or r.get('source_sha256') != hashlib.sha256(_source(out/SOURCE)).hexdigest():
        raise ValueError('Staged source or receipt modified')
    exe = Path(editor)
    allowed = {'unrealeditor-cmd.exe','unrealeditor.exe','unrealeditor-cmd','unrealeditor'}
    if not exe.is_absolute() or not exe.is_file() or exe.name.lower() not in allowed:
        raise ValueError('Expected absolute path to installed UnrealEditor or UnrealEditor-Cmd')
    args = [str(exe), str(out/FILES[0]), '-run=pythonscript', '-script='+(out/FILES[2]).as_posix(),
            '-unattended', '-nop4', '-nosplash', '-nullrhi', '-nosound', '-stdout', '-NoCrashDialog']
    report = out/'editor-result.json'
    r.update(status='verification_failed', editor_verified=False, log='Saved/Logs/StudioPreview.log')
    try:
        # Engine-owned log: Unreal child processes must not inherit a project file handle.
        run = subprocess.run(args, cwd=out, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, timeout=600, check=False)
        result = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
        r.update(returncode=run.returncode, result=result)
        level = out/'Content/Studio/Maps/StudioPreview.umap'
        if (run.returncode == 0 and result.get('status') == 'verified' and result.get('map_reloaded')
                and result.get('mesh_instances') and level.is_file() and level.stat().st_size
                and any((out/'Content/Studio/Imported').rglob('*.uasset'))):
            r.update(status='verified', editor_verified=True, map_file=level.relative_to(out).as_posix())
        else:
            r['error'] = result.get('error', 'Editor did not confirm saved packages and reloaded scene; see Saved/Logs/StudioPreview.log')
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        r['error'] = str(exc)
    (out/RECEIPT).write_text(json.dumps(r, indent=2), encoding='utf-8')
    return r
