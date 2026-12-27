"""Plan a byte-preserving edit of the v0.7.6 real Weaver match. No Godot process, writes or imports."""
from math import isfinite
from pathlib import Path
import re

STAGE = 'scripts/weaver_match_stage.gd'
INPUTS = (STAGE, 'scripts/main.gd', 'scripts/weaver_backdrop_art.gd',
          'scripts/weaver_stone_art.gd', 'scripts/weaver_gap_art.gd')


def _line(text, spelling):
    # Match statements, not occurrences in documentation/comments; tolerate a trailing note.
    pattern = r'^([ \t]*)' + re.escape(spelling) + r'(?=[ \t]*(?:#[^\r\n]*)?\r?$)'
    hits = list(re.finditer(pattern, text, re.M))
    if len(hits) != 1:
        raise ValueError('Unsupported or ambiguous Weaver statement: ' + spelling)
    return hits[0]


def _function(text, name):
    matches = list(re.finditer(r'^func ' + re.escape(name) + r'\(', text, re.M))
    if len(matches) != 1:
        raise ValueError('Unsupported or ambiguous Weaver function: ' + name)
    start = matches[0].start()
    end = re.search(r'^(?:func |class |const |var |@)', text[matches[0].end():], re.M)
    return text[start:matches[0].end() + end.start()] if end else text[start:]


def _ordered(text, statements):
    hits = [_line(text, line) for line in statements]
    if [h.start() for h in hits] != sorted(h.start() for h in hits):
        raise ValueError('Unsupported Weaver construction order')
    return hits


def plan(game: Path, width: float = 5.1) -> dict[str, bytes]:
    """Return replacements only. Preserve unrelated source bytes (including CRLF and comments)."""
    if isinstance(width, bool) or not isinstance(width, (int, float)) or not isfinite(width) or not 3.1 < width <= 8.0:
        raise ValueError('Left width must be greater than 3.1 and at most 8.0 (separate from the center deck).')
    game = Path(game).resolve(strict=True)
    files = []
    for rel in INPUTS:
        path = game / rel
        if path.resolve() != path or not path.is_file():
            raise ValueError('Missing or redirected Weaver input: ' + rel)
        files.append(path.read_bytes().decode('utf-8'))
    stage, main, backdrop, stone, gap = files
    _ordered(_function(main, 'apply_level'), ('if id == "weaver":', 'stage_theme = preload("res://scripts/weaver_match_stage.gd").new()'))
    _line(_function(stage, '_create_art'), 'return load("res://scripts/weaver_backdrop_art.gd").new()')
    _line(backdrop, 'extends "res://scripts/weaver_stone_art.gd"'); _line(stone, 'extends "res://scripts/weaver_gap_art.gd"')
    _ordered(_function(gap, '_ready'), ('for side in [-1,1]:', 'var mover = slab(3.1,2.2,side)', 'movers.append(mover)'))
    _line(_function(gap, 'slab'), 'mesh.material_override = platform_marble(width)')
    _ordered(_function(stone, 'sample_motion'), ('var s=-1.0 if i==0 else 1.0', 'movers[i].position=Vector3(s*12.1,2.85-1.7*fall*fall,1)'))
    _line(_function(stage, 'sync_surfaces'), 'side_decks[i].position=art.movers[i].position-Vector3(0,0.1,0)')
    for source in (stage, backdrop, stone, gap):
        if re.search(r'^\s*(?:art\.)?movers\[.*?\]\.(?:scale|transform|basis)\b', source, re.M):
            raise ValueError('Existing or custom mover resize; start from the original snapshot.')
    ready = _function(stage, '_ready')
    box = 'b.size=Vector3(3.1,0.2,2.2); c.shape=b; body.add_child(c)'
    edge = 'body.set_meta("half_width",1.55); body.set_meta("thickness",0.2)'
    created = 'var body=AnimatableBody3D.new(); body.name="WeaverSide"+str(i)'
    art_ready, body_hit = _ordered(ready, ('art=_create_art(); add_child(art); art.set_process(false)', created))
    # Find the enclosing loop of this *specific* body, not any other two-element loop in _ready.
    start = next((m for m in reversed(list(re.finditer(r'^([ \t]*)([^\s#].*)$',ready[:body_hit.start()],re.M)))
                  if len(m[1]) < len(body_hit[1])), None)
    if not start or start[2].partition('#')[0].strip() != 'for i in 2:' or start.start() < art_ready.end():
        raise ValueError('Unsupported Weaver deck loop')
    end = next((m.start() for m in re.finditer(r'^([ \t]*)([^\s#].*)$',ready,re.M)
                if m.start() > body_hit.start() and len(m[1]) <= len(start[1])),len(ready))
    loop = ready[start.start():end]
    required = (created, 'body.collision_layer=2; body.collision_mask=0; add_child(body)',
                'var c=CollisionShape3D.new(); var b=BoxShape3D.new()', box,
                'body.add_to_group("pass_through_platforms")', edge, 'side_decks.append(body)')
    hits = _ordered(loop,required)
    if any(h[1]!=body_hit[1] for h in hits): raise ValueError('Unsupported side-deck nesting')
    for line in loop.splitlines():
        code = line.partition('#')[0].strip()
        if re.search(r'\b(?:b|body|c|side_decks|movers|deck_width)\b',code) and code not in required:
            raise ValueError('Unsupported extra operation on the target side platform')
    box_hit, edge_hit = hits[3], hits[5]
    indent = box_hit[1]
    nl = '\r\n' if loop[box_hit.end():].split('\n',1)[0].endswith('\r') else '\n'
    # Scale the existing centered slab (including trim and face plates), not the body, shader, or shared slab builder.
    # A single width drives the physical box and the pass-through/ledge half-width on the same iteration.
    edited = loop[:edge_hit.start()] + edge_hit[0].replace('1.55', 'deck_width * 0.5') + loop[edge_hit.end():]
    edited = (edited[:box_hit.start()] + indent + f'var deck_width := {float(width)!r} if i == 0 else 3.1' + nl +
              indent + 'if i == 0: art.movers[i].scale.x = deck_width / 3.1' + nl +
              box_hit[0].replace('3.1', 'deck_width') + edited[box_hit.end():])
    return {STAGE: stage.replace(ready, ready[:start.start()] + edited + ready[end:], 1).encode('utf-8')}
