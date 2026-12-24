import json,re,sys,pathlib
r=pathlib.Path(sys.argv[1]);p=r/'package';E=[]
J=lambda n:json.load(open(p/n))
D,R,X,B=J('decisions.json'),J('requirements.json'),J('explore/compare.json'),J('acceptance.json');P=J('plan.json');C=J('commands.json')
def fm(f):
    t=f.read_text().split('---')[1];return {k.strip():v.strip() for k,v in (l.split(':',1) for l in t.strip().splitlines())}
L=lambda s:[x.strip() for x in re.split('[,，]',s) if x.strip()]
pg={fm(f)['id']:fm(f) for f in sorted((p/'design/pages').glob('P-*.md'))}
tk={fm(f)['id']:fm(f) for f in sorted((p/'tasks').glob('T-*.md'))}
rid={x['id']:x for x in R};did={x['id'] for x in D};bid={x['id']:x for x in B}
for n,s in (('R',R),('D',D),('B',B),('X',X)):
    i=[x['id'] for x in s]; 
    if len(i)!=len(set(i)):E.append('dup '+n)
for x in R+D:
    for s in x['source']:
        m=re.match(r'(.+):(\d+)(?:-(\d+))?$',s)
        if not m: E.append(f"{x['id']} src {s}");continue
        f=r/'sources'/m[1]
        if not f.exists(): E.append(f"{x['id']} nofile {s}");continue
        ls=f.read_text().splitlines()
        for k in range(int(m[2]),int(m[3] or m[2])+1):
            if k>len(ls) or not ls[k-1].strip():E.append(f"{x['id']} empty {s}")
for x in X:
    if x['class'] not in 'must enhance base configurable future unrelated'.split():E.append(x['id']+' class')
    for g in x['goes_to']:
        if g not in rid:E.append(x['id']+' -> '+g)
    if x.get('decided') and x['decided'] not in did:E.append(x['id']+' decided')
api=J('design/api.json');ops={}
for path,ms in api['paths'].items():
    for m,o in ms.items():
        if m in('get','post','put','patch','delete'):
            ops[o['operationId']]=o
            for k in('x-requirements','x-tables','x-caller'):
                if k not in o:E.append(o['operationId']+' no '+k)
sql=(p/'design/data.sql').read_text();tb=set(re.findall(r'(?i)create table (?:if not exists )?"?(\w+)',sql))
internal=set(re.findall(r'(?im)^-- internal:.*\n\s*create table (?:if not exists )?"?(\w+)',sql))
used=set(t for o in ops.values() for k in('read','write') for t in o['x-tables'].get(k,[]))
E+=[f'api unknown table {t}' for t in used-tb]+[f'table unused {t}' for t in tb-used-internal]
js=set(re.findall(r'(?m)^### (J-\d+)',(p/'model.md').read_text()))
cov=set();rc=set()
for b in B:
    if b['layer'] not in C['test']:E.append(b['id']+' layer')
    for x in b['requirements']:
        rc.add(x)
        if x not in rid:E.append(b['id']+' req '+x)
    for c in b.get('covers',[]):
        o,s=c.split(':');cov.add(c)
        if o not in ops or s not in ops[o]['responses']:E.append(b['id']+' covers '+c)
    if b.get('page') and b['page'] not in pg:E.append(b['id']+' page')
    if b['layer']=='a11y' and b.get('state') not in L(pg[b['page']]['states']):E.append(b['id']+' state '+str(b.get('state')))
    if b.get('journey') and b['journey'] not in js:E.append(b['id']+' journey')
for x in R:
    if x['scope']=='in' and x['id'] not in rc:E.append(x['id']+' no behavior')
for o in ops:
    ss=[c.split(':')[1] for c in cov if c.split(':')[0]==o]
    if not any(s[0]in'23' for s in ss):E.append(o+' no success')
    if not any(s[0]in'45' for s in ss):E.append(o+' no reject')
for i,x in pg.items():
    for s in L(x['states']):
        if not any(b['layer']=='a11y' and b.get('page')==i and b.get('state')==s for b in B):E.append(f'{i} state {s} no a11y')
    if not any(b['layer']=='e2e' and b.get('page')==i for b in B):E.append(i+' no e2e')
    E+=[f'{i} op {o}' for o in L(x['operations']) if o not in ops]
for j in js:
    if not any(b['layer']=='e2e' and b.get('journey')==j for b in B):E.append(j+' no e2e')
own={};pt=[t for s in P['starts'] for u in s['units'] for t in u['tasks']]
E+=[f'plan/task diff {t}' for t in set(pt)^set(tk)]
for t,x in tk.items():
    for b in L(x['behaviors']):
        if b in own:E.append(f'{b} two cards')
        own[b]=t
        if b not in bid:E.append(f'{t} {b}?')
    n=len(L(x['behaviors']))
    if n>12:E.append(f'warn {t} has {n} behaviors')
    for k,s in(('requirements',rid),('pages',pg),('operations',ops),('tables',tb),('depends',tk)):
        for v in L(x.get(k,'')):
            if v not in s:E.append(f'{t} {k} {v}')
E+=[f'{b} no card' for b in bid if b not in own]
for k,s in(('requirements',[i for i in rid if rid[i]['scope']=='in']),('pages',pg),('operations',ops),('tables',tb)):
    a={v for x in tk.values() for v in L(x.get(k,''))};E+=[f'{v} no card ({k})' for v in s if v not in a]
print(dict(R=len(R),D=len(D),X=len(X),B=len(B),P=len(pg),T=len(tk),ops=len(ops),tables=len(tb),J=len(js)));print(len(E));print('\n'.join(E))
