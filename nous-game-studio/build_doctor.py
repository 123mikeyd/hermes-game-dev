"""Local rules for one build per supplied log. No file, process, network or model access."""
import re

MAX_BYTES = 2 * 1024 * 1024
MAX_LINES = 40000
MAX_LINE = 16384
MAX_FINDINGS = 8

# Lower priority number wins. Confidence describes what the diagnostic says, not causation.
_RULES = {
    'godot.custom_release_template': (9, 'confirmed', 'Godot could not find the preset’s custom release template.',
        'In Project > Export, check this preset’s Custom Template > Release path (custom_template/release). Select the intended existing template, or clear the override to use the matching default. Re-export the same preset.'),
    'godot.template_missing': (10, 'confirmed', 'Export template not found.',
        'In Project > Export, clear the missing custom template override or select an existing one. Install export templates matching the editor version if using the default.'),
    'godot.missing_dependency': (11, 'confirmed', 'The referenced resource could not be opened.',
        'Check that the asset exists, its exact capitalization matches the reference, and it is included in the export. Update stale preload/load or scene references after a rename.'),
    'godot.script_parse': (15, 'confirmed', 'GDScript parser rejected the script.',
        'Open the indicated script at the reported source line; fix the syntax or invalid reference in the first parser error, save and repeat the same export.'),
    'godot.case_mismatch': (52, 'suspected', 'Filename case differs; this can break exported builds.',
        'Match the spelling and capitalization in the script or scene reference to the stored asset, including each directory. Re-export for the same target.'),
    'godot.resource_load': (65, 'suspected', 'A resource failed to load; its dependency may be the cause.',
        'Open the resource in the editor and check its referenced assets. Look earlier in the log for a missing file or script error.'),
    'unreal.include': (10, 'confirmed', 'Compiler cannot open an include file.',
        'Check the include spelling and header location, then verify the owning Unreal module is declared in the target module’s Build.cs dependencies.'),
    'unreal.sdk': (10, 'confirmed', 'The build tool reports a missing platform SDK.',
        'Install or select the SDK for the target platform and engine version; rerun the platform SDK check before packaging.'),
    'unreal.plugin': (10, 'confirmed', 'A referenced Unreal plugin was not found.',
        'Check the plugin entry in the .uproject or .uplugin and install the matching engine-version plugin, or remove the reference if unused.'),
    'unreal.package': (11, 'confirmed', 'Cooker could not resolve a package.',
        'Locate the reference in the Content Browser, repair renamed assets or redirectors, and ensure the package is included in the cook.'),
    'unreal.blueprint': (15, 'confirmed', 'Blueprint compilation failed.',
        'Open the affected Blueprint, compile it in the editor and follow the first Compiler Results link to the invalid node or pin. Save and cook again.'),
    'unreal.overload': (16, 'confirmed', 'C++ call has no matching overload.',
        'Compare the call at the source line with the engine API signature; check argument types, order and count before rebuilding the same target.'),
    'unreal.compile': (16, 'confirmed', 'C++ compilation failed.',
        'Open the source line in the compiler diagnostic. Fix the first reported declaration, type or syntax error, then rebuild the same target before packaging.'),
    'build.wrapper': (95, 'suspected', 'Build failed; this summary does not identify the cause.',
        'Read the earlier compiler, import or cook output before this line; capture the full failing step and rerun the same build.'),
}

# Basenames can themselves be credentials or personal names. Only common public asset
# words may cross the boundary. Refer readers to the original log line for all others.
_STEMS = frozenset('player main level scene icon sprite texture target character camera enemy map model world game lab missing template project export_presets controller pawn hero arena floor wall material tile mesh item input audio startup hud test sample'.split())
_EXT = r'gdshader|gd|tscn|scn|tres|res|png|jpg|svg|webp|glb|gltf|wav|ogg|zip|cpp|hpp|cc|h|uasset|umap|cs|uproject|cfg|godot'
_ASSET = re.compile(r'(?:^|[/\\(\s"\'])([A-Za-z0-9_-]{1,80})\.('+_EXT+r')(?=$|[^a-zA-Z0-9_.]|\.(?:$|\s))' , re.I)
_NUMBER = re.compile(r'(?:\(|:)([1-9][0-9]{0,6})(?:[,):]|\b)')

def _location(row):
    m = _ASSET.search(row)
    if not m:
        return None, None
    stem, ext = m.groups()
    name = (stem if stem.lower() in _STEMS else 'asset') + '.' + ext.lower()
    number = _NUMBER.match(row, m.end())
    return name, int(number[1]) if number else None

def _rows(log):
    if type(log) is not bytes:
        raise TypeError('Supply log bytes.')
    if len(log) > MAX_BYTES:
        raise ValueError('Build log exceeds the 2 MiB limit.')
    encoding = 'utf-16' if log.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    try:
        text = log.decode(encoding)
    except UnicodeError:
        raise ValueError('Use a UTF-8 or BOM-marked UTF-16 text log.') from None
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if '\x00' in text or text.count('\n') >= MAX_LINES:
        raise ValueError('Unsupported binary log or too many lines.')
    rows = text.split('\n')
    if any(len(row) > MAX_LINE for row in rows):
        raise ValueError('Build log line too long; supply a shorter text log.')
    return [re.sub(r'\x1b\[[0-9;]{0,40}m', '', row).strip() for row in rows]

def _finding(code, log_line, where):
    _, confidence, title, remedy = _RULES[code]
    return dict(code=code, confidence=confidence, title=title, remedy=remedy,
                file=where[0], line=where[1], log_line=log_line)

def _godot(row, lower):
    if 'case mismatch opening requested file' in lower and 'stored as' in lower:
        return 'godot.case_mismatch'
    if 'error:' not in lower:
        return None
    if 'template file not found' in lower or 'no export template found' in lower:
        return 'godot.template_missing'
    if ('res://' in lower and any(x in lower for x in ('cannot open', "can't open", 'could not open', 'could not find', 'does not exist', 'not found', "doesn't exist", 'nonexistent resource'))):
        return 'godot.missing_dependency'
    if 'parse error:' in lower and ('script error:' in lower or 'res://' in lower):
        return 'godot.script_parse'
    if 'failed loading resource' in lower or 'failed to load script' in lower:
        return 'godot.resource_load'
    if 'project export for preset' in lower and 'failed' in lower:
        return 'build.wrapper'
    return None

def _unreal(lower):
    if ('error c1083:' in lower or 'fatal error:' in lower and 'file not found' in lower):
        return 'unreal.include'
    if 'error c2672:' in lower or 'error c2665:' in lower:
        return 'unreal.overload'
    if re.search(r'\berror (?:c|cs)[0-9]{4}:|\.(?:cpp|h):[0-9]+(?::[0-9]+)?: (?:fatal )?error:', lower):
        return 'unreal.compile'
    if ('sdk' in lower and any(s in lower for s in ('must be installed', 'sdk is not installed', 'sdk not installed', 'sdk was not found'))):
        return 'unreal.sdk'
    if 'unable to find plugin' in lower:
        return 'unreal.plugin'
    if 'logblueprint: error:' in lower or '[compiler]' in lower and ': error:' in lower:
        return 'unreal.blueprint'
    if ': error:' in lower and any(s in lower for s in ("couldn't find file for package", 'unable to find package', 'cannot find package', "can't find file for asset")):
        return 'unreal.package'
    if ('packagingresults: error:' in lower or 'unknown cook failure' in lower or lower.startswith('result: failed') or lower == 'build failed' or re.search(r'automationtool exiting with exitcode=[1-9]', lower)):
        return 'build.wrapper'
    return None

_UE_HINTS = ('unrealbuildtool', 'unreal build accelerator', 'automationtool', 'logblueprint:',
             'packagingresults:', 'logcook:', 'uathelper:', 'buildcookrun')

_GENERIC_ERROR = re.compile(r'(?:^|[\s:])(?:fatal error|script error|error)(?:\s+[a-z]{1,5}\d{3,6})?:|^build failed\.?$|^fatal error!|^godot export exit code: [1-9]\d*$|\buatexception\b')

def _build_result(engine, lines):
    """A command's success is not necessarily the build's success."""
    if engine == 'godot':
        exported = any(re.fullmatch(r'(?:project )?export(?: for preset "[^"\n]{1,100}")? (?:completed successfully|succeeded|successful)\.?', s) for s in lines)
        packing = any(re.fullmatch(r'\[\s*done\s*\]\s+savepack', s) for s in lines)
        is_export = exported or packing or any('project export for preset' in s or s.startswith('godot export exit code:') or 'template file not found' in s for s in lines)
        if exported:
            return 'export', 'export_completed'
        if packing and 'godot export exit code: 0' in lines:
            return 'export', 'export_process_zero_after_packing'
        return 'export' if is_export else 'unknown', None
    if engine == 'unreal':
        # Strip only the known editor packaging envelope; never match prose containing a marker.
        lines = [re.sub(r'^uathelper: packaging \([^)]{1,80}\):\s*', '', s) for s in lines]
        packaging = any('buildcookrun' in s or s.startswith(('logcook:', 'packagingresults:')) for s in lines)
        if packaging:
            phase = any(re.fullmatch(r'\*+\s*(?:stage|package|archive) command completed\s*\*+', s) for s in lines)
            positive = phase and 'build successful' in lines and 'automationtool exiting with exitcode=0 (success)' in lines
            return 'package', 'uat_build_completed' if positive else None
        compiler = any('unreal build accelerator' in s or s.startswith('building unreal') or 'othercompilationerror' in s or re.search(r'\berror c[0-9]{4}:', s) for s in lines)
        if compiler:
            action = any(re.match(r'^\[\d+/\d+\]\s+(?:compile|link)\b', s) for s in lines)
            return 'compile', 'ubt_compilation_succeeded' if action and 'result: succeeded' in lines else None
    return 'unknown', None

def _analyze(rows):
    lowers = [row.lower() for row in rows]
    ue = any(any(h in s for h in _UE_HINTS) for s in lowers)
    gd = any(s.startswith('godot engine') for s in lowers)
    # Windows preset validation prints its actionable detail without a severity prefix.
    preset_failure = any(s.startswith('error: cannot export project with preset') or
                         (s.startswith('error: project export for preset') and 'failed' in s) for s in lowers)
    found = {}
    failed = False
    for n, (row, lower) in enumerate(zip(rows, lowers), 1):
        code = ('godot.custom_release_template' if preset_failure and lower == 'custom release template not found.'
                else _godot(row, lower))
        if code:
            gd = True
        elif ue:
            code = _unreal(lower)
        if not code and _GENERIC_ERROR.search(lower):
            code = 'build.wrapper'
        if code:
            if code != 'godot.case_mismatch':
                failed = True
            where = _location(row)
            asset = None
            if code in ('godot.missing_dependency', 'godot.script_parse') and n < len(rows):
                frame = rows[n]
                if frame.startswith('at:') and 'res://' in frame and '.gd:' in frame:
                    source = _location(frame)
                    if source[1]:
                        asset, where = where[0], source
            if code not in found:
                found[code] = _finding(code, n, where)
                if asset:
                    found[code]['asset'] = asset
    findings = sorted(found.values(), key=lambda f: (_RULES[f['code']][0], f['log_line']))[:MAX_FINDINGS]
    engine = 'mixed' if gd and ue else 'godot' if gd else 'unreal' if ue else 'unknown'
    scope, positive = _build_result(engine, lowers)
    status = 'failed' if failed else 'succeeded' if positive else 'unknown'
    return dict(engine=engine, scope=scope, status=status, success_evidence=positive,
                root=findings[0] if findings else None, findings=findings)


def diagnose(log: bytes) -> dict:
    """Rank detected causes and locate them without disclosing log text or private names."""
    return _analyze(_rows(log))

# These strings are compared in memory only. They never enter the public response.
_TARGETS = (
    re.compile(r'^(?:error: )?project export for preset "([^"\n]{1,160})"', re.I),
    re.compile(r'^(building unreal\w* - [^\n]{1,256})$', re.I),
    re.compile(r'\B-project=("[^"\n]{1,512}"|[^\s"]{1,512})', re.I),
)

def _different_targets(left, right):
    for pattern in _TARGETS:
        def ids(rows):
            return {m[1].strip('"').replace('\\', '/') for row in rows if (m := pattern.search(row))}
        a, b = ids(left), ids(right)
        if len(a) > 1 or len(b) > 1 or (a and b and a != b):
            return True
    return False

def compare(first: bytes, second: bytes) -> dict:
    """Compare two user-selected logs; does not authenticate or rerun the build."""
    left, right = _rows(first), _rows(second)
    before, after = _analyze(left), _analyze(right)
    code = before['root']['code'] if before['root'] else None
    reason = 'The later log reports a successful build of the same kind with no detected failures. Confirm both logs came from the same project and target.'
    verified = False
    if before['status'] != 'failed':
        reason = 'The original log does not establish a build failure.'
    elif before['engine'] not in ('godot', 'unreal') or before['engine'] != after['engine']:
        reason = 'The logs do not identify the same supported engine.'
    elif after['status'] == 'failed':
        reason = 'The later log still reports a failure. Inspect its first ranked diagnostic.'
    elif after['status'] != 'succeeded':
        reason = 'No positive build completion was established. Supply the complete build log, including the final export or build result.'
    elif before['scope'] == 'unknown' or before['scope'] != after['scope']:
        reason = 'The logs do not establish the same build step; an editor or compiler pass alone cannot verify packaging.'
    elif _different_targets(left, right):
        reason = 'The logs name different projects, presets or targets.'
    elif code in {f['code'] for f in after['findings']}:
        reason = 'The original diagnostic is still present.'
    else:
        verified = True
    return dict(verified=verified, reason=reason, scope=after['scope'], original=before, subsequent=after)
