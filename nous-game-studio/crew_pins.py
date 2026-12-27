"""A creator-selected local file of review notes, never a gameplay project."""
import json
import os
import re
import stat
from pathlib import Path

from .review_io import local_read

FORMAT = 'nous-crew-pins/1'
FILE_LIMIT = 64 * 1024


def project_path(project):
    path = Path(project)
    suffix = '.crew-pins.json'
    if (not path.is_absolute() or '..' in path.parts or project.replace('\\', '/').startswith('//')
            or not path.name.lower().endswith(suffix) or len(path.name) == len(suffix)):
        raise ValueError('Choose an absolute local NAME.crew-pins.json file.')
    if os.name == 'nt':
        import ctypes
        if (any(':' in s or s.endswith(('.', ' ')) or os.path.isreserved(s) for s in path.parts[1:])
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6)):
            raise ValueError('Choose a regular file on a local drive.')
    return path


def check_parents(path):
    for parent in reversed(path.parents):
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Redirected directories are not supported.')


def clean_note(text):
    if (not isinstance(text, str) or any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in '\u2028\u2029' for c in text)
            or not 1 <= len(text.strip()) <= 240):
        raise ValueError('A pin must be one nonempty line of at most 240 characters.')
    text.encode('utf-8')  # Reject unpaired surrogates, not Unicode characters.
    return text.strip()


def read_notes(path, policy):
    raw = local_read(str(path), ('.json',), FILE_LIMIT, policy.check_read)
    def unique_keys(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate key.')
        return obj

    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_keys)
        if (not isinstance(doc, dict) or set(doc) != {'format', 'notes'} or doc['format'] != FORMAT
                or not isinstance(doc['notes'], list) or len(doc['notes']) > 16):
            raise ValueError
        notes = doc['notes']
        if any(clean_note(n) != n for n in notes) or len(set(notes)) != len(notes):
            raise ValueError
    except (ValueError, RecursionError):
        raise ValueError('Not a valid version 1 crew pins file.') from None
    return notes


def identity(path):
    check_parents(path)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & 0x400):
        raise ValueError('Select a regular, unlinked pins file.')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def save(path, notes, original, policy):
    # Exclusive staging doubles as a per-notebook writer lock. Never reuse an
    # existing stage, even after a crash. The rename releases it at commit.
    dest = path if original is None else path.with_suffix('.pending')
    raw = (json.dumps({'format': FORMAT, 'notes': notes}, ensure_ascii=False) + '\n').encode('utf-8')
    if policy.check_write(dest):
        raise ValueError('Host denied write access.')
    check_parents(dest)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
    with_cleanup = False
    fd = os.open(dest, flags, 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            info = os.fstat(fd)
            with_cleanup = True
            stream.write(raw)
            stream.flush()
            os.fsync(fd)
        if identity(dest)[:2] != (info.st_dev, info.st_ino):
            raise ValueError('Pins file changed; retry.')
        if original is not None:
            if policy.check_write(path) or policy.check_write(dest):
                raise ValueError('Host denied write access.')
            if identity(path) != original:
                raise ValueError('Pins file changed; retry.')
            os.replace(dest, path)
        with_cleanup = False
    finally:
        if with_cleanup and not policy.check_write(dest):
            if identity(dest)[:2] == (info.st_dev, info.st_ino):
                dest.unlink()


def conflicting_notes(notes, change, policy):
    rules_path = Path(__file__).with_name('words') / 'pin_rules.json'
    rules = json.loads(local_read(str(rules_path), ('.json',), FILE_LIMIT, policy.check_read))
    def normalized(text):
        return ' '.join(re.findall('[a-z0-9]+', text.lower()))
    requested = normalized(change)
    opposing = [rule['keep'] for rule in rules if re.search(rule['oppose'], requested, re.I)]
    return [n for n in notes if any(re.search(pattern, normalized(n), re.I) for pattern in opposing)]


def operate(policy, action, project, note='', replacement='', change=''):
    path = project_path(project)
    if action in ('show', 'review') and (note or replacement or (change and action == 'show')):
        raise ValueError('Unexpected arguments for this action.')
    if action == 'review':
        if not isinstance(change, str) or not change.strip() or len(change) > 1000:
            raise ValueError('Describe the change in 1 to 1000 characters.')
        notes = read_notes(path, policy)
        conflicts = conflicting_notes(notes, change, policy)
        if conflicts:
            return {'status': 'conflict', 'notes': notes, 'conflicts': conflicts,
                    'message': 'Clarify the change or explicitly revise the pin before drafting.'}
        keep = '\n'.join('- ' + text for text in notes) or '(No pinned notes)'
        return {'status': 'review', 'notes': notes, 'change': change,
                'brief': 'Keep:\n' + keep + '\n\nChange:\n' + change,
                'message': 'No known conflict detected. This is not proof of compatibility; review every pin.'}
    if action == 'show':
        return {'status': 'shown', 'notes': read_notes(path, policy)}
    if policy.check_write(path):
        raise ValueError('Host denied write access.')
    check_parents(path)
    if change or (action != 'replace' and replacement) or (action == 'create' and note):
        raise ValueError('Unexpected arguments for this action.')
    original = None
    if action == 'create':
        notes = []
    elif action in ('pin', 'replace', 'remove'):
        if policy.check_read(path):
            raise ValueError('Host denied read access.')
        original = identity(path)
        notes = read_notes(path, policy)
        if action == 'pin':
            new = clean_note(note)
            if len(notes) >= 16 or new in notes:
                raise ValueError('Choose a new pin; up to 16 distinct pins fit.')
            notes.append(new)
        else:
            if note not in notes:
                raise ValueError('Use the exact existing note.')
            if action == 'remove':
                notes.remove(note)
            else:
                new = clean_note(replacement)
                if new in notes:
                    raise ValueError('Choose a distinct replacement.')
                notes[notes.index(note)] = new
    else:
        raise ValueError('Unknown pin action.')
    save(path, notes, original, policy)
    return {'status': 'created' if action == 'create' else 'updated', 'notes': notes}
