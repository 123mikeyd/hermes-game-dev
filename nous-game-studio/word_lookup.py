"""Suggest game-dev vocabulary. No project access, external requests, or engine calls."""
import json
import re
from pathlib import Path
from functools import lru_cache

BASE = Path(__file__).resolve().parent
SOURCES = {'lauren':'https://x.com/poteto/status/2131783153215766591', 'ziwen':'https://x.com/ziwenxu_/status/2132028116604178724', 'celeste':'https://www.mattmakesgames.com/articles/celeste_and_forgiveness/index.html'}
STOP = set('a an and as at be by can do for from i if in is it just like make me my of on or so some that the them then there they this to want when where with you'.split())

@lru_cache(maxsize=1)
def catalog():
    return json.loads((BASE/'words/catalog.json').read_text(encoding='utf-8-sig'))

def normal(text):
    return ' '.join(re.findall(r'[a-z0-9]+',text.casefold().replace('’',"'")))

def rank(row, q):
    words=set(q.split())-STOP
    score=0.0
    for label in [row['term'], row['id'], *row['cues']]:
        a=normal(label); keys=set(a.split())-STOP
        if q==a: return 10.0
        if (' '+a+' ') in (' '+q+' '): score=max(score,6.0 if label==row['term'] or label==row['id'] else 4.5)
        both=len(keys & words)
        if both>=2 and keys and words:
            score=max(score, 3.5*(both/len(keys))*(both/len(words))**0.4)
    return score

@lru_cache(maxsize=1)
def intents():
    return json.loads((BASE/'words/intents.json').read_text(encoding='utf-8'))

def contains(q,s):return (' '+s+' ') in (' '+q+' ')

@lru_cache(maxsize=1)
def recovery_rules():
    return json.loads((BASE/'words/recovery.json').read_text(encoding='utf-8'))

def recover(description, clarification):
    if not all(isinstance(x,str) and len(x)<=700 for x in (description,clarification)):
        return {'status':'invalid','message':'Use a short description and answer.','applied':False}
    rules=recovery_rules(); mode=next((p for p in rules['paths'] if re.search(p['cue'],normal(description))),rules['default'])
    if not clarification.strip():return {'status':'clarify','question':mode['question'],'applied':False}
    sentences=re.split(r'(?<=[.!?])\s+',clarification.strip()); lines=[]
    for n,s in enumerate(sentences):
        fine=re.fullmatch(rules['already_fine'],s,re.I); focus=re.fullmatch(rules['visual_fragment'],s,re.I)
        if fine:lines.append('Keep '+fine[1].lower()+' unchanged.')
        elif focus:lines.append('Draw attention to '+focus[1][0].lower()+focus[1][1:]+'.')
        else:lines.append((mode['lead']+' ' if n==0 and not re.match(rules['directive'],s,re.I) else '')+s)
    parts=[' '.join(lines)]
    if description.strip():parts.append(rules['scope']+' '+description.strip())
    parts.append(rules['guard'])
    return {'status':'draft','brief':'\n\n'.join(parts),'applied':False}

def protected(q,row):
    if row['id']=='knockback' and re.search(recovery_rules()['distance'],q):return True
    name=re.escape(normal(row['term']))
    return bool(re.search(r'\b(?:(?:no|avoid|without|without changing|don t add|don t change|do not change) (?:any |the )?'+name+r'|(?:keep|leave) (?:the )?'+name+r' (?:alone|unchanged|the same))\b',q))

def intent(q):
    return next((r for r in intents() if all(any(contains(q,p) for p in r[k].split('|')) for k in ('topic','feel'))),None)

def text_for(row,query,rule=None,guards=()):
    brief=row['brief']; actor=re.search(r"\b([A-Z][\w-]{1,28}(?: [A-Z][\w-]{1,24})?)[’']s\s+((?:heavy |light )?(?:punch|attack|kick|jump))\b",query)
    if actor:
        subject=f'{actor[1]}’s {actor[2]}'
        brief={
            'hit-stop':f'Pause the striker and target briefly when {subject} connects; leave misses, damage and knockback unchanged.',
            'anticipation':f'Show a clearer wind-up during the existing lead-in to {subject}; keep contact timing, reach and damage unchanged.',
            'knockback':f'Push the target slightly farther when {subject} connects; keep damage, contact timing and other moves unchanged.',
        }.get(row['id'],brief)
    if rule and not (actor and row['id'] in ('hit-stop','anticipation','knockback')):brief=rule['choices'].get(row['id'],brief)
    if guards:brief+=' Preserve '+', '.join(guards)+'.'
    return {'status':'draft',**{k:row[k] for k in ('id','term','meaning','before','after')},'brief':brief,'source_url':SOURCES.get(row['source']),'applied':False}

def lookup(description='',term_id=''):
    if not isinstance(description,str) or len(description)>700 or not isinstance(term_id,str) or len(term_id)>80:
        return {'status':'invalid','message':'Use one short description or a listed term.'}
    rows=catalog(); ids={r['id']:r for r in rows}; q=normal(description)
    def choose(keys, question):
        return {'status':'choose','question':question,'options':[{'id':k,'term':ids[k]['term'],'meaning':ids[k]['meaning']} for k in keys if k in ids]}
    guards=[r for r in rows if protected(q,r)]
    rows=[r for r in rows if r not in guards]; rule=intent(q)
    if term_id:
        return text_for(ids[term_id],description,rule,[r['term'] for r in guards]) if term_id in ids and ids[term_id] not in guards else {'status':'unknown','message':'Choose an eligible listed term.'}
    if not q:
        return {'status':'browse','terms':len(rows),'groups':sorted({r['group'] for r in rows}),'prompt':'What should the player see, hear, or feel differently?'}
    tokens=set(q.split()); neg=bool(tokens & {'not','never','without','avoid','unchanged'} or 'don t' in q)
    specific=any(contains(q,normal(r['term'])) or any(normal(c)==q for c in r['cues']) for r in rows)
    if rule and not specific:
        options=[k for k in rule['choices'] if ids[k] in rows]
        if options:return choose(options,rule['question'] if len(options)==len(rule['choices']) else 'Which of these remaining effects should change?')
    if not rows:return {'status':'unknown','question':'What should change rather than stay the same?'}
    if (tokens & {'punch','hit','attack','kick','punches','hits'}) and tokens & {'weight','weighty','heavier','heft','weak','heavy','impactful'} and not any(normal(ids[k]['term']) in q for k in ('anticipation','hit-stop','knockback')):
        return choose([k for k in ('anticipation','hit-stop','knockback') if ids[k] in rows],'Which part of the strike should change?')
    if 'jump' in q and not neg:
        if re.search(r'(?:before|early).*land|land.*(?:too early|pressed early)',q):return text_for(ids['jump-buffering'],description)
        if re.search(r'(?:after|late).*(?:ledge|edge|platform)|(?:ledge|edge|platform).*too late',q):return text_for(ids['coyote-time'],description)
    hits=sorted(((rank(r,q),r['id']) for r in rows),key=lambda h:-h[0]); top=hits[0][0]
    if top<1.3:return {'status':'unknown','question':'What should the player see, hear, or feel, and at what moment?','applied':False}
    nearby=[k for score,k in hits if score>=max(1.3,top-0.48)][:3]
    if not neg and len(nearby)==1 and top>=2.05:return text_for(ids[nearby[0]],description)
    return choose(nearby,'Which effect do you actually want to change? Leave effects you want to preserve unselected.')

def render_page(root):
    import base64
    root=Path(root); shell=(root/'words/shell.html').read_text(encoding='utf-8-sig'); data=json.loads((root/'words/catalog.json').read_text(encoding='utf-8-sig'))
    if shell.count('__CATALOG_JSON__')!=1:raise ValueError('Missing or repeated catalog slot')
    encoded=json.dumps(data,ensure_ascii=True,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    rules=json.loads((root/'words/intents.json').read_text(encoding='utf-8'))
    plates={}
    for key in ('neutral','low-key-lighting','rim-lighting','volumetric-fog'):
        jpg=(root/'words/plates'/f'{key}.jpg').read_bytes()
        if not jpg.startswith(b'\xff\xd8') or not jpg.endswith(b'\xff\xd9'):raise ValueError(f'Missing JPEG data for {key}')
        plates[key]='data:image/jpeg;base64,'+base64.b64encode(jpg).decode('ascii')
    if '__PIN_RULES_JSON__' in shell:
        pin_rules=json.loads((root/'words/pin_rules.json').read_text(encoding='utf-8'))
        shell=shell.replace('__PIN_RULES_JSON__',json.dumps(pin_rules,ensure_ascii=True).replace('<',r'\u003c'))
    return shell.replace('__RECOVERY_JSON__',json.dumps(recovery_rules(),ensure_ascii=True).replace('<',r'\u003c')).replace('__CATALOG_JSON__',encoded).replace('__INTENT_JSON__',json.dumps(rules,ensure_ascii=True).replace('<',r'\u003c')).replace('__PLATES_JSON__',json.dumps(plates))
