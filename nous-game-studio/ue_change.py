"""Compare two artist-exported UE snapshots offline. No project or GLB execution."""
import json
import math
import re

MAX_BYTES = 256 * 1024


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate snapshot keys')
    return result


def _decode(blob):
    if not isinstance(blob, bytes) or len(blob) > MAX_BYTES:
        raise ValueError('Expected snapshot bytes (at most 256 KiB)')
    try:
        d = json.loads(blob.decode('utf-8'), object_pairs_hook=_unique)
    except (RecursionError, UnicodeError, ValueError) as exc:
        raise ValueError('Invalid snapshot JSON') from exc
    keys = 'schema engine actor_id mesh_id placement collision slots bounds triangles'.split()
    def ident(v): return isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v)
    def label(v): return isinstance(v, str) and 0 < len(v) <= 128
    def count(v): return type(v) is int and 0 <= v <= 2**31-1
    def vector(v, n):
        return isinstance(v, list) and len(v) == n and all(type(x) in (int,float) and abs(x) < 1e30 and math.isfinite(x) for x in v)
    if not isinstance(d, dict) or set(d) != set(keys) or d['schema'] != 'studio.ue.placed-mesh/1':
        raise ValueError('Expected complete studio.ue.placed-mesh/1 snapshot')
    c = d['collision']
    if not (label(d['engine']) and ident(d['actor_id']) and ident(d['mesh_id']) and
            vector(d['placement'],10) and vector(d['bounds'],6) and count(d['triangles']) and
            isinstance(d['slots'], list) and len(d['slots']) <= 1024 and all(map(ident,d['slots'])) and
            isinstance(c,dict) and set(c) == set('simple convex shape_hash trace profile enabled responses'.split()) and
            all(count(c[k]) for k in ('simple','convex')) and ident(c['shape_hash']) and ident(c['responses']) and
            all(label(c[k]) for k in ('trace','profile','enabled'))):
        raise ValueError('Invalid snapshot field type or range')
    return d


def compare(before: bytes, after: bytes) -> dict:
    def fields(blob):
        data = _decode(blob)
        return {**{k:v for k,v in data.items() if k not in ('schema', 'collision')},
                **{'collision.'+k:v for k,v in data['collision'].items()}}
    a, b = fields(before), fields(after)
    diff = {k for k in a if a[k] != b[k]}
    geometry = {'triangles', 'bounds'}
    changed = sorted(diff - geometry)
    return {'status': 'changed' if changed else 'geometry_changed' if diff else 'match',
            'report_kind': 'placed_mesh_snapshot_parity', 'reimport_verified': False,
            'next_step': ('Inspect changed collision, binding, placement or slot fields in the test level; do not promote this asset.'
                          if changed else 'Inspect the candidate silhouette and test collision in Play In Editor; matching fields do not prove runtime behavior.'),
            'measurements': {k:{'before':a[k],'after':b[k]} for k in ('collision.simple','collision.convex','bounds','triangles')},
            'changed': changed, 'geometry_changes': sorted(diff & geometry),
            'matched': sorted(a.keys() - diff)}


if __name__ == '__main__':
    import argparse
    from pathlib import Path
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('before', type=Path)
    cli.add_argument('after', type=Path)
    args = cli.parse_args()
    def local_json(path):
        if path.suffix.lower() != '.json' or path.as_posix().startswith('//'):
            raise ValueError('Choose a local snapshot .json file')
        path = path.resolve(strict=True)
        if path.as_posix().startswith('//') or not path.is_file():
            raise ValueError('Choose a local regular file')
        with path.open('rb') as file:
            return file.read(MAX_BYTES+1)
    try:
        print(json.dumps(compare(local_json(args.before), local_json(args.after)), indent=2))
    except (OSError, ValueError) as exc:
        cli.exit(2, 'Cannot compare: ' + str(exc) + '\n')
