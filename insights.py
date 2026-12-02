"""Optional first-party API observation, isolated from the audit score."""
import csv
import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from pages import clean, neutral, site

def real_url(v):
    try:
        p=urlsplit(v)
        return p.scheme in ("https","http") and bool(p.hostname) and not p.username and not p.password
    except ValueError:return False

def load_observations(file, target):
    if not file:return []
    if Path(file).stat().st_size>4_000_000:raise ValueError("回答证据文件过大 / Evidence file too large")
    rows=[]
    with open(file,encoding="utf-8-sig",newline="") as f:
        csvrows=csv.DictReader(f)
        needed={"target_url","platform","market","language","question","observed_at","answer","citation_url"}
        if not needed.issubset(csvrows.fieldnames or []):raise ValueError("回答记录 CSV 缺少字段 / Missing CSV columns: "+", ".join(sorted(needed-set(csvrows.fieldnames or []))))
        for n,r in enumerate(csvrows,2):
            if not all(clean(r.get(k,'')) for k in needed-{'citation_url'}):raise ValueError(f"第 {n} 行缺少回答或基本信息 / Incomplete evidence row {n}")
            if not real_url(r['target_url']) or site(target)!=site(r['target_url']):continue
            try:datetime.fromisoformat(r['observed_at'].strip().replace('Z','+00:00'))
            except ValueError:raise ValueError(f"第 {n} 行需要 ISO 日期 / Invalid date in row {n}")
            cites=[u.strip() for u in (r['citation_url'] or '').split('|') if u.strip()]
            if any(not real_url(u) for u in cites):raise ValueError(f"第 {n} 行引文网址无效 / Invalid citation URL")
            rows.append({**{k:neutral(clean(r[k])) for k in ('platform','market','language','question','observed_at','answer')},'citations':cites,'source':'import'})
    return rows

def annotate(audit,question):
    key=os.environ.get('OPENAI_API_KEY','').strip()
    if not key:raise ValueError("已启用 API 样本，但未设置 OPENAI_API_KEY。")
    if not question.strip():raise ValueError("API 样本需要一条待测问题。")
    model=os.environ.get('GEO_OPENAI_MODEL','gpt-6.2-astra')
    prompt={"model":model,"tools":[{"type":"web_search"}],"tool_choice":"required","store":False,
            "input":("Market context: "+audit['market']+"\n" if audit['market'] else "")+question.strip(),"max_output_tokens":2000}
    req=urllib.request.Request("https://api.openai.com/v1/responses",data=json.dumps(prompt).encode(),
        headers={"Content-Type":"application/json","Authorization":"Bearer "+key},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=65) as res:data=json.load(res)
        answer=[];cites=[]
        for item in data.get('output',[]):
            if item.get('type')!='message':continue
            for c in item.get('content',[]):
                if c.get('type')=='output_text':answer.append(c['text'])
                for a in c.get('annotations',[]):
                    if a.get('type')=='url_citation' and real_url(a.get('url','')):cites.append(a['url'])
        if not answer:raise ValueError('missing_output')
        audit['observations'].append({'platform':f'OpenAI Responses API ({model}, web search)','market':audit['market'] or '—','language':'—','question':neutral(question),'observed_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),'answer':neutral('\n'.join(answer)),'citations':list(dict.fromkeys(cites)),'source':'api'})
    except Exception as exc:
        audit['api_error']=f"HTTP {exc.code}" if hasattr(exc,'code') else type(exc).__name__
