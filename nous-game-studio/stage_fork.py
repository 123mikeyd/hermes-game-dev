"""Create two local project snapshots from disk. No VCS or engine is invoked."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat

CHUNK = 1024 * 1024
TEXT_LIMIT = 256 * 1024


def _policy(callback, path):
    denial = callback(path)
    if denial:
        raise PermissionError(f'Host policy denied {path}: {denial}')


# Export presets can contain legacy signing passwords; no export metadata is needed
# to play. Never traverse VCS/editor state or credential stores, even to hash them.
_PRIVATE_NAMES = set('''.git .hg .svn .ssh .gnupg .aws .azure .kube .docker
    .npmrc .pypirc .netrc _netrc .git-credentials .vscode .idea .vs certs
    certificates signing keystores .secrets secrets auth.json .envrc
    google-services.json googleservice-info.plist local.properties gradle.properties
    export_presets.cfg export_credentials.cfg .ds_store thumbs.db'''.split())
_PRIVATE_EXTS = set('pem key crt cer pfx p12 p8 der csr keystore jks gpg pgp ppk kdbx mobileprovision provisioningprofile'.split())
_CONFIG_EXTS = set('json yaml yml xml txt cfg ini properties toml env plist conf csv'.split())


def _excluded(key):
    parts = key.casefold().split('/')
    name = parts[-1]
    return (name in _PRIVATE_NAMES or name == '.env' or name.startswith(('.env.', 'id_rsa', 'id_ed25519', 'id_ecdsa', 'id_dsa'))
            or any(token in name for token in ('credential', 'client_secret', 'service-account', 'service_account', 'private_key'))
            or (('.' not in name or name.rsplit('.', 1)[-1] in _CONFIG_EXTS)
                and re.search(r'(?:^|[._-])(?:secrets?|tokens?|passwords?|api[_-]?keys?|signing)(?:[._-]|$)', name))
            or any(ext in _PRIVATE_EXTS for ext in name.split('.')[1:])
            or parts[-2:] in (['.godot', 'editor'], ['.godot', 'exported']))


def _key(key):
    if type(key) is not str:
        raise ValueError('Need a relative project path string.')
    for part in key.split('/'):
        if (not part or part.endswith((' ', '.')) or re.search(r'[<>:"\\|?*\x00-\x1f\x7f]', part)
                or re.fullmatch(r'(?i:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])', part.split('.')[0].rstrip())):
            raise ValueError(f'Unsafe project path: {key!r}')


def _stat(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
            or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
        raise ValueError(f'Refusing link or redirected path: {path}')
    return info


def _directory(path):
    # lstat each component; resolving first would hide a junction in a caller path.
    for part in (*reversed(path.parents), path):
        if not stat.S_ISDIR(_stat(part).st_mode):
            raise ValueError(f'Expected an ordinary directory: {part}')


def _local(path):
    path = Path(path)
    if not path.is_absolute() or str(path).startswith(('\\\\', '//')) or '..' in path.parts:
        raise ValueError('Use an absolute local path without traversal or device prefixes.')
    for part in path.parts[1:]:
        _key(part)
    if os.name == 'nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError('Only local filesystem drives are allowed.')
    return path


def _scan(root, read, *, exclude=True):
    dirs = {''}
    files = {}
    pending = [root]
    while pending:
        folder = pending.pop()
        _policy(read, folder)
        _directory(folder)
        for path in folder.iterdir():
            key = path.relative_to(root).as_posix()
            if exclude and _excluded(key):
                continue
            _key(key)
            _policy(read, path)
            s = _stat(path)
            if stat.S_ISDIR(s.st_mode):
                dirs.add(key)
                pending.append(path)
            elif stat.S_ISREG(s.st_mode):
                files[key] = s
            else:
                raise ValueError(f'Not an ordinary project file: {key}')
    return dirs, files


def _read(path, read):
    _policy(read, path)
    _directory(path.parent)
    info = _stat(path)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f'Not an ordinary file: {path}')
    stream = path.open('rb')
    if not os.path.samestat(info, os.fstat(stream.fileno())):
        stream.close()
        raise ValueError(f'File changed before opening: {path}')
    return stream


def _digest(path, read):
    with _read(path, read) as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class _HashWriter:
    def __init__(self, stream):
        self.stream = stream
        self.hash = hashlib.sha256()

    def write(self, data):
        self.stream.write(data)
        self.hash.update(data)


def _stamp(s):
    # Windows lstat can report creation in st_ctime while fstat reports change.
    # Cross-API checks use mtime + identity + size; rehashing catches same-size edits.
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def _verify_tree(root, files, rows, column, read, *, source=False):
    stamps = {}
    for key, initial in files.items():
        with _read(root / key, read) as stream:
            stamp = _stamp(os.fstat(stream.fileno()))
            if source and stamp != _stamp(initial):
                raise ValueError(f'Input changed: {key}')
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != rows[key][column] or stamp != _stamp(os.fstat(stream.fileno())):
                raise ValueError(f'Content verification failed in {root.name}: {key}')
            stamps[key] = stamp
    return stamps


def _seal(root, dirs, stamps, read, *, source=False):
    # Find additions, deletions, swaps and edits that took place during hashing.
    now_dirs, now_files = _scan(root, read, exclude=source)
    if now_dirs != dirs or {k: _stamp(v) for k, v in now_files.items()} != stamps:
        raise ValueError(f'File tree changed during verification: {root}')


def _diff(dst, key, old_path, new, old_size, old_hash, new_hash, read):
    # Don't load multi-GB assets into memory to make a review diff.
    if max(old_size, len(new)) <= TEXT_LIMIT:
        with _read(old_path, read) as stream:
            old = stream.read(TEXT_LIMIT + 1)
        if b'\0' not in old and b'\0' not in new:
            for line in difflib.diff_bytes(difflib.unified_diff, old.splitlines(True),
                                           new.splitlines(True), f'a/{key}'.encode(), f'b/{key}'.encode()):
                dst.write(line)
                if not line.endswith(b'\n'):
                    dst.write(b'\n\\ No newline at end of file\n')
            return
    dst.write(f'Binary or large file {key}: {old_hash} -> {new_hash}\n'.encode())


class _Outputs:
    """Exclusive creation and non-recursive, identity-checked rollback."""
    def __init__(self, write):
        self.write = write
        self.created = []

    def create(self, path, directory=False):
        _policy(self.write, path)
        _directory(path.parent)
        if directory:
            path.mkdir(mode=0o700)
            self.created.append((path, _stat(path), True))
        else:
            stream = open(path, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600))
            self.created.append((path, os.fstat(stream.fileno()), False))
            return stream

    def rollback(self):
        errors = []
        for path, identity, directory in reversed(self.created):
            try:
                _policy(self.write, path)
                _directory(path.parent)
                if not os.path.samestat(identity, _stat(path)):
                    raise ValueError('Output identity changed')
                (path.rmdir if directory else path.unlink)()
            except FileNotFoundError:
                continue
            except Exception as exc:
                errors.append(f'{path}: {exc}')
        if errors:
            raise OSError('Partial private outputs could not safely be removed: ' + errors[0])


def create(source: Path, out: Path, replacements: dict[str, bytes], *, check_read, check_write) -> dict:
    """Copy a trusted local Godot project into a private, existing empty directory.

    Replacements name existing, included regular files by exact POSIX-relative path.
    Pass host policy functions returning None or a denial string (or raising).
    No publication, engine invocation, revision-control query or hardlink creation.
    """
    source, out = _local(source), _local(out)
    _policy(check_read, source)
    _policy(check_write, out)
    _policy(check_read, out)
    _directory(source)
    _directory(out)
    if source.resolve() != source or out.resolve() != out:
        raise ValueError('Refusing redirected or aliased project paths.')
    if source.is_relative_to(out) or out.is_relative_to(source) or any(out.iterdir()):
        raise ValueError('Need disjoint source and empty output directories.')
    if type(replacements) is not dict:
        raise ValueError('Replacements must map relative path strings to bytes.')
    replacements = replacements.copy()
    for key, data in replacements.items():
        _key(key)
        if type(data) is not bytes:
            raise ValueError('Replacements must be bytes.')
    owned = _Outputs(check_write)
    try:
        return _fork(source, out, replacements, check_read, owned)
    except BaseException:
        owned.rollback()
        raise


def _fork(source, out, replacements, check_read, owned):
    original, revision = out / 'original', out / 'revision'
    diff, manifest = out / 'stage.diff', out / 'manifest.json'
    dirs, files = _scan(source, check_read)
    if 'project.godot' not in files or not replacements.keys() <= files.keys():
        raise ValueError('Need a Godot root and exact existing replacement paths.')
    size = sum(s.st_size for s in files.values()) * 2
    size += sum(len(data) - files[key].st_size for key, data in replacements.items())
    overhead = (len(files) + len(dirs)) * 16384 + 16 * CHUNK
    if shutil.disk_usage(out).free < size + overhead:
        raise OSError(f'Insufficient free space for two independent snapshots ({size + overhead} bytes needed).')
    rows, changed = {}, []
    new = owned.create
    for key in sorted(dirs):
        for root in (original, revision):
            new(root / key, directory=True)
    with new(diff) as raw_diff:
        review = _HashWriter(raw_diff)
        for key in sorted(files):
            a, b = original / key, revision / key
            old = hashlib.sha256()
            replacement = replacements.get(key)
            with _read(source / key, check_read) as src, new(a) as left, new(b) as right:
                if _stamp(os.fstat(src.fileno())) != _stamp(files[key]):
                    raise ValueError(f'Input changed before copying: {key}')
                remaining = files[key].st_size
                while remaining:
                    block = src.read(min(CHUNK, remaining))
                    if not block:
                        raise ValueError(f'Input truncated while copying: {key}')
                    remaining -= len(block)
                    old.update(block)
                    left.write(block)
                    if replacement is None:
                        right.write(block)
                if replacement is not None:
                    right.write(replacement)
                if _stamp(os.fstat(src.fileno())) != _stamp(files[key]):
                    raise ValueError(f'Input changed while copying: {key}')
            before = old.hexdigest()
            after = before if replacement is None else hashlib.sha256(replacement).hexdigest()
            rows[key] = {'original_sha256': before, 'revision_sha256': after,
                         'original_bytes': files[key].st_size,
                         'revision_bytes': files[key].st_size if replacement is None else len(replacement)}
            if before != after:
                changed.append(key)
                _diff(review, key, a, replacement, files[key].st_size, before, after, check_read)
    with new(manifest) as raw_receipt:
        receipt = _HashWriter(raw_receipt)
        diff_hash = review.hash.hexdigest()
        if _digest(diff, check_read) != diff_hash:
            raise ValueError('Diff verification failed.')
        trees = [(original, 'original_sha256'), (revision, 'revision_sha256'), (source, 'original_sha256')]
        seals = [_verify_tree(root, files, rows, column, check_read, source=root == source)
                 for root, column in trees]
        evidence = {'version': 1, 'source': str(source), 'files': rows, 'changed_files': changed,
                    'directories': sorted(dirs - {''}), 'diff_sha256': diff_hash}
        for chunk in json.JSONEncoder(indent=2).iterencode(evidence):
            receipt.write(chunk.encode())
        for (root, _), stamps in zip(trees, seals):
            _seal(root, dirs, stamps, check_read, source=root == source)
    manifest_hash = receipt.hash.hexdigest()
    if _digest(manifest, check_read) != manifest_hash:
        raise ValueError('Manifest verification failed.')
    return dict(original=str(original), revision=str(revision), diff=str(diff),
                manifest=str(manifest), manifest_sha256=manifest_hash, file_count=len(files),
                changed_files=changed)
