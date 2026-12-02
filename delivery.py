"""Portable evidence for the detailed report and its editorial review."""
import csv
import gzip
import json
import shutil
from pathlib import Path
from pages import neutral
from scoring import CHECKS,DIMS,half

def page_scores(p):
    result=[]
    for i,d in enumerate(DIMS):
        vals=[(c[1],r['v']) for c,r in zip(CHECKS,p['checks']) if c[0]==i and not r.get('na')]
        result.append(None if not vals or any(v is None for _,v in vals) else half(sum(m*v for m,v in vals)*d[2]/sum(m for m,_ in vals)))
    return result

def write_evidence(a,folder):
    folder=Path(folder)
    store=folder/'核查资料'
    store.mkdir(exist_ok=True)
    pages={p['url']:p for p in a['pages']}
    def excel(v):
        s=neutral(str(v))
        return "'"+s if s.startswith(('=','+','-','@','\t','\r')) else s
    with (folder/'全站页面核查清单.csv').open('w',encoding='utf-8-sig',newline='') as f:
        sheet=csv.writer(f)
        sheet.writerow(['发现地址','最终地址','发现来源','检查状态','HTTP 链','标题','语言','浏览器对照','首个可见 H1','canonical','结构化 /25','可读性 /30','内容资产 /20','信任 /15','抓取 /10']+[c[2]+' · 证据' for c in CHECKS])
        for r in a['ledger']:
            p=pages.get(r['final'],{}) if r['reason']=='checked' else {}
            comparative='完成' if 'render' in p else p.get('render_error','未验证')
            row=[r['url'],r['final'],r['source'],r['reason'],' → '.join(str(code) for _,code in r['chain']),p.get('title',''),p.get('lang',''),comparative,' / '.join(p.get('h1',[])),' | '.join(p.get('canonicals',[]))]
            if p:row.extend('—' if v is None else v for v in page_scores(p));row.extend(c['proof'] for c in p['checks'])
            sheet.writerow(map(excel,row))
    data={**a,'pages':[]}
    for p in a['pages']:
        copy={k:v for k,v in p.items() if k not in ('_response','lines','text','links','body_links')}
        if 'render' in copy:
            rr=copy['render']={k:v for k,v in copy['render'].items() if k not in ('links','picture')}
            picture=p['render'].get('picture')
            if picture and Path(picture).is_file():
                figs=store/'figures';figs.mkdir(exist_ok=True)
                name=Path(picture).name
                if not (figs/name).is_file():shutil.copy2(picture,figs/name)
                rr['picture']='figures/'+name
        data['pages'].append(copy)
    with gzip.open(store/'facts.json.gz','wt',encoding='utf-8') as f:
        f.write(neutral(json.dumps(data,ensure_ascii=False,default=lambda v:list(v))))

def load_evidence(folder):
    store=Path(folder)/'核查资料'
    with gzip.open(store/'facts.json.gz','rt',encoding='utf-8') as f:data=json.load(f)
    for p in data['pages']:
        r=p.get('render',{})
        if r.get('picture'):
            file=(store/r['picture']).resolve()
            if file.parent!=(store/'figures').resolve():raise ValueError('图片路径无效。')
            r['picture']=str(file)
    return data
