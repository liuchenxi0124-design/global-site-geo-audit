"""Discover public pages to a fixed point. Request tracking and URL aliases stay separate."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import re
from lxml import etree
from pages import ASSET, in_scope, kind, site, extract_page
from transport import clean_url

TRACKING = {"gclid", "fbclid", "msclkid", "dclid", "mc_eid", "mc_cid"}
def key(value):
    u = urlsplit(clean_url(value))
    parts = u.query.split('&') if u.query else []
    keep = [p for p in parts if not p.partition('=')[0].lower().startswith('utm_')
            and p.partition('=')[0].lower() not in TRACKING]
    return urlunsplit((u.scheme,u.netloc,u.path,'&'.join(keep),''))

def discover(reader, entry, root, seeds, progress, reject, render_batch=None, prior=None):
    pages = {key(entry['url']):entry}
    log = list(prior or [])
    queue = deque()
    scheduled = {key(entry['url'])} | {key(r['url']) for r in log}
    def schedule(url,label,source):
        try:
            u=key(url)
            if u in scheduled or not in_scope(u,root) or ASSET.search(urlsplit(u).path):return
        except (ValueError,UnicodeError):return
        scheduled.add(u)
        queue.append((u,label,source))
    def follow(p):
        for u,label in p['links'].items():schedule(u,label,p['url'])
        for u in p['canonicals']:schedule(u,'',p['url'])
        for _,u in p['alternates']:schedule(u,'',p['url'])
    def schedule_rendered(batch):
        if render_batch:render_batch(batch)
        for p in batch:
            for link in p.get('render',{}).get('links',[]):schedule(link,'',p['url'])
            p.pop('_response',None)
    log.append({'url':entry['url'],'final':entry['url'],'reason':'checked','chain':entry['chain'],'source':'entry'})
    follow(entry)
    for u in seeds:schedule(u,'','sitemap')
    def fetch(task):
        u,label,source=task
        r=reader.get(u)
        reason=reject(r)
        p=None
        if not in_scope(r.url,root):reason='outside_scope'
        if not reason:
            try:
                p=extract_page(r,kind(r.url,label));p['_response']=r
            except (ValueError,TypeError,etree.Error):reason='unreadable_html'
        return p,dict(url=u,final=r.url,chain=r.chain,reason=reason or 'checked',source=source)
    schedule_rendered([entry])
    with ThreadPoolExecutor(max_workers=4) as pool:
        while queue:
            reader.check()
            batch=[queue.popleft() for _ in range(min(12,len(queue)))]
            checked=[]
            for p,record in pool.map(fetch,batch):
                if p:
                    ident=key(p['url'])
                    if ident in pages: record['reason']='redirect_alias'
                    else:
                        pages[ident]=p
                        scheduled.add(ident)
                        follow(p);checked.append(p)
                log.append(record)
            schedule_rendered(checked)
            progress("全站逐页检查 / Inspecting site",f"已处理 {len(log)} 个地址 · 待查 {len(queue)}")
    return list(pages.values()),log
