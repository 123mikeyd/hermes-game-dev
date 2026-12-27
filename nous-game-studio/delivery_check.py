"""Local checks for an already built, creator-trusted Windows Godot delivery."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import tempfile

MAX_BYTES = 4 * 1024**3
MAX_FILE = 2 * 1024**3
MAX_ENTRIES = 16000
MAX_LOG = 8 * 1024**2


class Rejected(ValueError):
    """Only constant, public error codes may be used here."""


def need(condition, code):
    if not condition:
        raise Rejected(code)


def _component(s):
    return (isinstance(s, str) and bool(s) and s not in ('.', '..') and len(s) <= 180
            and not re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', s) and not s.endswith(('.', ' '))
            and not re.fullmatch(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])(?:\..*)?', s, re.I))


def _safe_name(s):
    n = s.lower()
    return (_component(s) and not n.startswith('.') and n not in ('project.godot', 'project.binary', 'override.cfg', 'export_presets.cfg', '_sc_', '._sc_', '_cl_', 'editor_data', 'id_rsa', 'id_ed25519', 'node_modules')
            and not re.search(r'secret|credential|password|private[_-]?key|(?:^|[_.-])(?:token|apikey|api[_-]key)(?:[_.-]|$)', n)
            and Path(n).suffix not in {'.gd', '.gdc', '.gde', '.remap', '.tscn', '.tres', '.cs', '.godot', '.pem', '.key', '.pfx', '.p12', '.kdbx', '.env', '.keystore', '.jks', '.ssh', '.lnk', '.url'})


def _stat(path):
    s = path.lstat()
    need(not stat.S_ISLNK(s.st_mode) and not getattr(s, 'st_file_attributes', 0) & 0x400, 'linked_path')
    need(stat.S_ISDIR(s.st_mode) or (stat.S_ISREG(s.st_mode) and s.st_nlink == 1), 'unsafe_file')
    return s


def _path(path, *, directory):
    path = Path(path)
    need(path.is_absolute() and not str(path).replace('\\', '/').startswith('//') and all(_component(p) for p in path.parts[1:]), 'unsafe_path')
    need(not any(s.lower() in {'.ssh', '.aws', '.gnupg', '.git', '.azure', '.kube', '.config', 'credentials', 'secrets'} for s in path.parts), 'sensitive_path')
    if os.name == 'nt':
        import ctypes
        need(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6), 'nonlocal_path')
    for parent in reversed(path.parents):
        _stat(parent)
    s = _stat(path)
    need((stat.S_ISDIR if directory else stat.S_ISREG)(s.st_mode), 'wrong_path_type')
    return path.resolve(strict=True)


def _copy(folder, cwd, expected):
    # Preflight all names, links and declared sizes before reading file contents.
    entries = 0
    total = 0
    files = []
    dirs = []
    def walk(directory, depth):
        nonlocal entries, total
        need(depth <= 24, 'tree_limit')
        with os.scandir(directory) as it:
            for entry in it:
                entries += 1
                need(entries <= MAX_ENTRIES, 'tree_limit')
                need(_safe_name(entry.name), 'unsafe_shipping_entry')
                path = Path(entry.path)
                s = _stat(path)
                if stat.S_ISDIR(s.st_mode):
                    dirs.append(path.relative_to(folder))
                    walk(path, depth+1)
                else:
                    total += s.st_size
                    need(s.st_size <= MAX_FILE and total <= MAX_BYTES, 'size_limit')
                    files.append((path, s))
    walk(folder, 0)
    if expected is not None:
        need(type(expected) is dict and set(expected) == {p.relative_to(folder).as_posix() for p, _ in files}, 'inventory_mismatch')
    cwd.mkdir()
    for rel in dirs:
        (cwd / rel).mkdir()
    hashes = {}
    for p, before in files:
        rel = p.relative_to(folder).as_posix()
        _path(p, directory=False)
        target = cwd / rel
        with p.open('rb') as src, target.open('xb') as dst:
            opened = os.fstat(src.fileno())
            need(os.path.samestat(opened, before) and opened.st_size == before.st_size, 'source_changed')
            remaining = before.st_size
            while remaining:
                chunk = src.read(min(1024**2, remaining))
                need(bool(chunk), 'source_changed')
                dst.write(chunk)
                remaining -= len(chunk)
            need(not src.read(1) and os.fstat(src.fileno()).st_mtime_ns == before.st_mtime_ns, 'source_changed')
        with target.open('rb') as f:
            hashes[rel] = hashlib.file_digest(f, 'sha256').hexdigest()
        if expected is not None:
            need(hashes[rel] == expected[rel], 'inventory_mismatch')
    return hashes


def _version(exe):
    with exe.open('rb') as f:
        need(f.read(2) == b'MZ', 'invalid_exe')
        f.seek(60)
        offset = f.read(4)
        need(len(offset) == 4, 'invalid_exe')
        f.seek(int.from_bytes(offset, 'little'))
        need(f.read(4) == b'PE\x00\x00', 'invalid_exe')
    with exe.with_suffix('.pck').open('rb') as f:
        header = f.read(96)
        need(len(header) == 96 and header[:4] == b'GDPC', 'invalid_pack')
    fmt, major, minor, revision = struct.unpack_from('<IIII', header, 4)
    need(major == 4 and fmt in (2, 3, 4), 'unsupported_pack')
    return (major, minor, revision)


def _run(argv, cwd, env, timeout, log):
    if __package__:
        from .delivery_process import run
    else:
        from delivery_process import run
    return run(argv, cwd, env, timeout, log)


def _env(root):
    env = {k: os.environ[k] for k in ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'SYSTEMDRIVE') if k in os.environ}
    if 'SYSTEMROOT' in env:
        env['PATH'] = str(Path(env['SYSTEMROOT']) / 'System32')
    for k in ('APPDATA', 'LOCALAPPDATA', 'USERPROFILE', 'TEMP'):
        dest = root / k.lower()
        dest.mkdir()
        env[k] = str(dest)
    env.update(HOME=env['USERPROFILE'], TMP=env['TEMP'], TMPDIR=env['TEMP'])
    return env


def _receipt():
    return dict(schema_version=1, exported=dict(status='skipped', provenance='unverified'),
                launched=dict(status='skipped', runner='release_exe'),
                action=dict(status='skipped', runner='editor_main_pack'),
                cleanup=dict(status='pass', tree_removed=True, processes_clean=True, forced=False), overall='fail')


# Identity of the 84 ordered criterion labels in the creator's Beach acceptance suite.
# This is not a version or content hash of the shipped game.
FISHING_CRITERIA_SHA256 = 'ece9566c4fe3623bb293a420b79ec3ac62302327a91ad35db07b8abe4a5ab344'
FISHING_OUTPUT = Path('evidence/fishing-checks.json')
ENGINE = re.compile(r'^Godot Engine v([0-9][A-Za-z0-9._+\-]*)\b', re.M)
DIAGNOSTIC = re.compile(r'^\s*(?:(?:SCRIPT |USER )?(?:ERROR|WARNING):|(?:Parse|Compile|Syntax|Type|Reference)Error:|Error:|FATAL:|CRASH HANDLER|ERROR\s+\d+)', re.I | re.M)


def _read(path, cap=MAX_LOG):
    _path(path, directory=False)
    with path.open('rb') as f:
        data = f.read(cap + 1)
    need(len(data) <= cap, 'evidence_limit')
    return re.sub(r'\x1b\[[0-9;]*m', '', data.decode('utf-8-sig', 'replace'))


def _invoke(r, stage, argv, cwd, env, timeout, outdir, has_engine_log=True):
    log = outdir / 'process.log'
    engine_log = outdir / 'engine.log'
    if has_engine_log:
        split = argv.index('--') if '--' in argv else len(argv)
        argv[split:split] = ['--log-file', str(engine_log)]
    cleanup = r['cleanup']
    cleanup.update(processes_clean=False, status='unverified')
    proc = _run(argv, cwd, env, timeout, log)
    clean = proc.get('clean') is True
    forced = proc.get('forced') is not False
    cleanup.update(processes_clean=clean, status='pass' if clean else 'fail', forced=cleanup['forced'] or forced)
    gate = r[stage]
    gate.update(graceful=clean and not forced and proc.get('timed_out') is False)
    if proc.get('timed_out'):
        gate['status'] = 'timeout'
        raise Rejected('deadline_exceeded')
    need(clean and not forced, 'forced_or_unverified_teardown')
    need(not proc.get('truncated', False), 'evidence_limit')
    texts = [_read(log)]
    if has_engine_log and os.path.lexists(engine_log):
        texts.append(_read(engine_log))
    # Inspect evidence even after nonzero exit; retain only coarse counts.
    gate['diagnostics'] = sum(bool(DIAGNOSTIC.search(t)) for t in texts)
    gate['exit_ok'] = type(proc.get('exit_code')) is int and proc['exit_code'] == 0
    return texts


def _healthy(gate):
    need(gate.get('exit_ok'), 'nonzero_exit')
    need(gate.get('diagnostics') == 0, 'engine_diagnostic')


def _engine(texts):
    versions = {v for t in texts for v in ENGINE.findall(t)}
    need(len(versions) == 1, 'startup_unconfirmed')
    return versions.pop()


def _action(gate, texts, cwd, probe):
    streams = [[l for l in t.splitlines() if l.startswith(('FISHING_CHECK', 'DELIVERY_CHECK'))] for t in texts]
    streams = [rows for rows in streams if rows]
    if not streams:
        gate['status'] = 'no_rows'
        raise Rejected('no_action_evidence')
    rows = streams[0]
    need(all(x == rows for x in streams), 'conflicting_evidence')
    if any(l.startswith('FISHING_CHECK') for l in rows):
        gate['contract'] = 'beach_fishing'
        need(probe == 'res://AcceptanceTest.gd', 'unexpected_fishing_probe')
        yes = sum(l.startswith('FISHING_CHECK true ') for l in rows)
        gate.update(rows=len(rows), passed=yes, failed=sum(l.startswith('FISHING_CHECK false ') for l in rows))
        need(len(rows) == 84, 'fishing_criteria_incomplete')
        if not os.path.lexists(cwd / FISHING_OUTPUT):
            gate['status'] = 'missing_terminal'
            raise Rejected('missing_final_result')
        data = json.loads(_read(cwd / FISHING_OUTPUT, 512*1024))
        need(type(data) is list and len(data) == len(rows), 'final_result_mismatch')
        labels = []
        for row, obj in zip(rows, data):
            need(isinstance(obj, dict) and type(obj.get('pass')) is bool and isinstance(obj.get('test'), str)
                 and isinstance(obj.get('player'), str), 'final_result_mismatch')
            labels.append(obj['test'])
            need(row == 'FISHING_CHECK ' + str(obj['pass']).lower() + ' ' + obj['test'] + ' ' + obj['player'], 'final_result_mismatch')
        need(hashlib.sha256('\n'.join(labels).encode()).hexdigest() == FISHING_CRITERIA_SHA256, 'wrong_fishing_criteria')
        gate.update(terminal=True, failed_indices=[i for i,obj in enumerate(data,1) if not obj['pass']])
        need(yes == 84, 'fishing_criteria_failed')
    else:
        need(probe != 'res://AcceptanceTest.gd', 'missing_fishing_criteria')
        gate['contract'] = 'delivery_check_v1'
        yes, no = rows.count('DELIVERY_CHECK PASS'), rows.count('DELIVERY_CHECK FAIL')
        gate.update(rows=yes+no, passed=yes, failed=no)
        need(len(rows) == yes + no + rows.count('DELIVERY_CHECK END'), 'invalid_marker')
        if not (yes or no):
            gate['status'] = 'no_rows'
            raise Rejected('no_action_evidence')
        need(no == 0, 'negative_action_row')
        if 'DELIVERY_CHECK END' not in rows:
            gate['status'] = 'missing_terminal'
            raise Rejected('missing_final_result')
        need(rows.count('DELIVERY_CHECK END') == 1 and rows[-1] == 'DELIVERY_CHECK END', 'invalid_terminal')
    gate['terminal'] = True


def _fixture_args(probe, cwd):
    if probe != 'res://AcceptanceTest.gd':
        return []
    store = cwd.parent / 'store'
    store.mkdir()
    evidence = cwd / 'evidence'
    evidence.mkdir(exist_ok=True)
    return ['--fixed-fps', '60', '--', '--evidence=' + evidence.as_posix() + '/', '--store=' + store.as_posix()]


def _same_build(tool, banner):
    if tool == banner:
        return True
    # Console --version may retain the full commit while the banner abbreviates it.
    lhs, _, full = tool.rpartition('.')
    rhs, _, short = banner.rpartition('.')
    return (lhs == rhs and re.fullmatch('[0-9a-f]{40}', full) is not None
            and re.fullmatch('[0-9a-f]{9,39}', short) is not None and full.startswith(short))


def _remove(workspace):
    def readonly(fn, raw, error):
        # Only retry deletion on a private, regular, singly linked readonly entry.
        path = Path(raw)
        if not isinstance(error, PermissionError) or fn not in (os.unlink, os.remove, os.rmdir):
            raise error
        need(path.is_relative_to(workspace), 'unsafe_cleanup')
        for parent in reversed(path.parents):
            if parent.is_relative_to(workspace):
                _stat(parent)
        info = _stat(path)
        need(info.st_mode & stat.S_IWRITE == 0, 'cleanup_denied')
        path.chmod(info.st_mode | stat.S_IWRITE)
        fn(path)
    import sys
    if sys.version_info >= (3, 12):
        shutil.rmtree(workspace, onexc=readonly)
    else:
        shutil.rmtree(workspace, onerror=lambda fn, path, exc: readonly(fn, path, exc[1]))


def _external(path, folder, *, directory):
    p = _path(path, directory=directory)
    need(not p.is_relative_to(folder), 'external_tool_in_package')
    if not directory:
        need(p.suffix.lower() == '.exe', 'invalid_external_tool')
    return p


def check(folder: Path, exe_name: str, *, editor: Path | None = None, probe: str = '', timeout: int = 60,
          collection_node: Path | None = None, collection_showdown: Path | None = None,
          expected_files: dict[str, str] | None = None, work_root: Path | None = None) -> dict:
    """Operator-trusted inputs only. Not a sandbox or a command-dispatch API."""
    r = _receipt()
    workspace = None
    stage = 'exported'
    try:
        folder = _path(folder, directory=True)
        need(folder != Path(folder.anchor) and _safe_name(folder.name), 'unsafe_path')
        base = _path(work_root if work_root is not None else tempfile.gettempdir(), directory=True)
        need(not base.is_relative_to(folder), 'workspace_in_delivery')
        need(_component(exe_name) and exe_name.lower().endswith('.exe'), 'unsafe_exe_name')
        need(type(timeout) is int and 1 <= timeout <= 300, 'invalid_timeout')
        need(isinstance(probe, str) and (editor is not None) == bool(probe), 'incomplete_action_opt_in')
        extra = {}
        if editor is not None:
            editor = _external(editor, folder, directory=False)
            need(probe.startswith('res://') and probe.endswith('.gd') and all(_component(s) and not s.startswith('.') for s in probe[6:].split('/')), 'unsafe_probe')
        for name, value, directory in [('COLLECTION_NODE', collection_node, False), ('COLLECTION_SHOWDOWN', collection_showdown, True)]:
            if value is not None:
                need(editor is not None, 'runtime_without_probe')
                extra[name] = str(_external(value, folder, directory=directory))
        r['action']['external_runtime'] = sorted(extra)
        workspace = Path(tempfile.mkdtemp(prefix='delivery-', dir=base))
        release = workspace / 'release'
        release.mkdir()
        cwd = release / 'shipping'
        pins = _copy(folder, cwd, expected_files)
        exe = cwd / exe_name
        version = _version(exe)
        r['exported'].update(status='pass', pinned=expected_files is not None)
        stage = 'launched'
        release_env = _env(release)
        texts = _invoke(r, stage, [str(exe), '--headless', '--quit-after', '30'] + _fixture_args(probe, cwd), cwd, release_env, timeout, release)
        _healthy(r[stage])
        build = _engine(texts)
        if probe == 'res://AcceptanceTest.gd':
            saves = {Path(line.removeprefix('ISOLATED_USER_DATA ').strip()) for text in texts for line in text.splitlines() if line.startswith('ISOLATED_USER_DATA ')}
            need(len(saves) == 1 and all(p.is_relative_to(Path(release_env['APPDATA'])) and '..' not in p.parts for p in saves), 'game_startup_unconfirmed')
            r[stage]['game_ready'] = True
        numbers = re.match(r'^(\d+)\.(\d+)(?:\.(\d+))?(?:\.|$)', build)
        need(numbers and tuple(int(n or 0) for n in numbers.groups()) == version, 'release_pack_version_mismatch')
        r[stage]['status'] = 'pass'
        if editor is None:
            r['overall'] = 'incomplete'
        else:
            stage = 'action'
            gate = r[stage]
            tool = workspace / 'version'
            tool.mkdir()
            text = _invoke(r, stage, [str(editor), '--headless', '--version'], tool, _env(tool), timeout, tool, False)[0]
            _healthy(gate)
            need(_same_build(text.strip(), build), 'editor_version_mismatch')
            action = workspace / 'action'
            action.mkdir()
            cwd = action / 'shipping'
            _copy(folder, cwd, pins)  # Never use files mutated by the release smoke test.
            if probe == 'res://AcceptanceTest.gd':
                target = cwd / FISHING_OUTPUT
                target.parent.mkdir(exist_ok=True)
                target.unlink(missing_ok=True)  # Stale evidence is never a completion signal.
            pack = (cwd / exe_name).with_suffix('.pck')
            gate.pop('exit_ok', None)  # Version-query success is not a gameplay process exit.
            gate.pop('diagnostics', None)
            env = _env(action) | extra
            if 'COLLECTION_NODE' in extra:
                node = Path(extra['COLLECTION_NODE'])
                need(node.name.lower() == 'node.exe', 'invalid_node_name')
                env['PATH'] = os.pathsep.join([env['PATH'], str(node.parent)])
            texts = _invoke(r, stage, [str(editor), '--headless', '--main-pack', str(pack), '--script', probe] + _fixture_args(probe, cwd), cwd, env, timeout, action)
            need(_engine(texts) == build, 'editor_version_mismatch')
            try:
                _action(gate, texts, cwd, probe)
            finally:
                if not gate.get('failed_indices') and (not gate['exit_ok'] or gate['diagnostics']):
                    gate['status'] = 'fail'
                    _healthy(gate)
            gate['status'] = 'pass'
            r['overall'] = 'pass'
    except (Exception, KeyboardInterrupt) as e:
        # Public API boundary: never return child exception text, filenames or logs.
        gate = r[stage]
        if gate['status'] not in ('timeout', 'no_rows', 'missing_terminal'):
            gate['status'] = 'fail'
        gate['reason'] = str(e) if isinstance(e, Rejected) else ('interrupted' if isinstance(e, KeyboardInterrupt) else 'operation_failed')
    finally:
        if workspace is not None:
            try:
                _remove(workspace)
            except (OSError, Rejected):
                pass
            if os.path.lexists(workspace):
                r['cleanup'].update(status='fail', tree_removed=False)
                r['overall'] = 'fail'
    return r

def main(argv=None):
    parser = argparse.ArgumentParser(description='Check a trusted Windows Godot 4 delivery locally. This is not a sandbox or proof of export provenance.', allow_abbrev=False)
    parser.add_argument('--trusted-run', action='store_true', help='I trust the creator-built executables, package and optional test/dependencies')
    parser.add_argument('--folder', type=Path, required=True, help='absolute shipping directory, not a source project')
    parser.add_argument('--exe', required=True, help='shipped .exe basename; same-stem .pck must be adjacent')
    parser.add_argument('--receipt', type=Path, required=True, help='new absolute .json file outside the delivery; parent must exist')
    parser.add_argument('--editor', type=Path, help='opt in with --probe: trusted matching local Godot editor .exe')
    parser.add_argument('--probe', default='', help='opt in with --editor: shipped res://path/to/Test.gd')
    parser.add_argument('--timeout', default='60', help='per-process deadline, integer seconds 1..300 (default 60)')
    parser.add_argument('--expected-files', type=Path, help='absolute JSON file: exact relative POSIX filenames to lowercase SHA-256')
    parser.add_argument('--collection-node', type=Path, help='optional trusted node.exe exposed only to the action as COLLECTION_NODE')
    parser.add_argument('--collection-showdown', type=Path, help='optional trusted offline Showdown directory exposed only as COLLECTION_SHOWDOWN')
    parser.add_argument('--work-root', type=Path, help='existing absolute private directory for disposable workspaces')
    a = parser.parse_args(argv)
    r = _receipt()
    try:
        dest = a.receipt
        parent = _path(dest.parent, directory=True)
        need(_safe_name(dest.name) and dest.suffix.lower() == '.json', 'unsafe_receipt')
        dest = parent / dest.name
        # Validate the destination before reserving it, even when the source is missing.
        # Never resolve an arbitrary UNC/device input or follow a redirected parent.
        source = a.folder
        need(source.is_absolute() and not str(source).replace('\\','/').startswith('//') and all(_component(x) for x in source.parts[1:]), 'unsafe_folder')
        ancestor = source
        while not os.path.lexists(ancestor) and ancestor != ancestor.parent:
            ancestor = ancestor.parent
        _path(ancestor, directory=stat.S_ISDIR(_stat(ancestor).st_mode))
        need(not dest.is_relative_to(source.resolve(strict=False)), 'receipt_in_delivery')
        with dest.open('x', encoding='utf-8', newline='\n') as receipt:
            try:
                need(a.trusted_run, 'explicit_trust_required')
                pins = None
                if a.expected_files is not None:
                    need(a.expected_files.suffix.lower() == '.json' and _safe_name(a.expected_files.name), 'unsafe_pin_file')
                    pins = json.loads(_read(a.expected_files, 4 * 1024**2))
                    need(type(pins) is dict, 'invalid_pin_file')
                r = check(source, a.exe, editor=a.editor, probe=a.probe, timeout=int(a.timeout),
                          collection_node=a.collection_node, collection_showdown=a.collection_showdown,
                          expected_files=pins, work_root=a.work_root)
            except (OSError, ValueError, TypeError, RecursionError) as e:
                r['exported'].update(status='fail', reason=str(e) if isinstance(e, Rejected) else 'invalid_input')
            except KeyboardInterrupt:
                r['exported'].update(status='fail', reason='interrupted')
                r['cleanup'].update(status='unverified', tree_removed=None, processes_clean=None)
            json.dump(r, receipt, indent=2)
            receipt.write('\n')
    except (OSError, ValueError):
        print('Could not safely write a new receipt outside the delivery.')
        return 3
    print('Delivery check:', r['overall'])
    return {'pass':0, 'fail':1, 'incomplete':2}[r['overall']]


if __name__ == '__main__':
    raise SystemExit(main())