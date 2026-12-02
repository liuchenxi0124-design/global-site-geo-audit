import asyncio
import concurrent.futures
import hashlib
from lxml import etree
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from pages import ASSET, clean, extract_page, in_scope, kind, site, site_map
from transport import Reader, clean_url
from scoring import evaluate

PLATFORMS = [
 ("ChatGPT Search","OAI-SearchBot","search","https://developers.openai.com/api/docs/bots"),
 ("ChatGPT","ChatGPT-User","user","https://developers.openai.com/api/docs/bots"),
 ("OpenAI","GPTBot","training","https://developers.openai.com/api/docs/bots"),
 ("Google AI Overviews / AI Mode","Googlebot","search","https://developers.google.com/search/docs/appearance/ai-features"),
 ("Gemini","Google-Extended","control","https://developers.google.com/crawling/docs/google-extended"),
 ("Perplexity","PerplexityBot","search","https://docs.perplexity.ai/docs/resources/perplexity-crawlers"),
 ("Perplexity","Perplexity-User","user","https://docs.perplexity.ai/docs/resources/perplexity-crawlers"),
 ("Microsoft Copilot / Bing","bingbot","search","https://blogs.bing.com/webmaster/2026/02/Introducing-AI-Performance-in-Bing-Webmaster-Tools-Public-Preview"),
 ("Claude","Claude-SearchBot","search","https://support.claude.com/en/articles/8896518"),
 ("Claude","Claude-User","user","https://support.claude.com/en/articles/8896518"),
 ("Anthropic","ClaudeBot","training","https://support.claude.com/en/articles/8896518"),
]

def reject(response):
    if response.error:return response.error
    if not 200<=response.code<300:return "HTTP "+str(response.code)
    if "html" not in response.headers.get("content-type","").lower() and b"<html" not in response.body[:1200].lower():return "non_html"
    if not response.body.strip():return "empty"
    head=response.body[:12000].lower()
    if any(t in head for t in (b"<title>just a moment",b"<title>access denied",b"<title>attention required",b'<title>captcha')):return "access_challenge"
    return ""

def extra_checks(reader,entry,pages,progress=lambda *_:None):
    by_url={p['url']:p for p in pages}
    groups={}; refs={}; backlinks=[]; locales=[]
    for page in pages:
        for url in page['links']:
            if url in by_url:groups.setdefault(url.lower(),{}).setdefault(url,page['url'])
        for u,label in page['body_links'].items():
            if re.search(r'\.pdf(?:$|[?#])',u,re.I) or re.search(r'manual|handbook|datasheet',label,re.I):
                ref=refs.setdefault(u,{'page':page['url'],'sources':[],'url':u,'label':label})
                ref['sources'].append(page['url'])
        for lang,u in page['alternates']:
            if site(u)==site(entry['url']) and u.rstrip('/')!=page['url'].rstrip('/'):
                backlinks.append((page['url'],lang,u))
    def support(u):
        reader.check()
        r=reader.get(u,limit=16*1024*1024,timeout=8)
        return {'final':r.url,'code':r.code,'error':r.error,'pdf':r.body[:5]==b'%PDF-'}
    def alternate(u):
        reader.check()
        if u in by_url:other=by_url[u];status=other['status']
        else:
            r=reader.get(u);status=r.code
            if reject(r):return status,None
            try:other=extract_page(r,'other')
            except (ValueError,TypeError,etree.Error):return status,None
        return status,{h.rstrip('/') for _,h in other['alternates']}
    targets=list(dict.fromkeys(u for _,_,u in backlinks))
    lookup={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for i,(url,record) in enumerate(zip(refs,pool.map(support,refs)),1):
            refs[url].update(record)
            progress("核验关联资料 / Supporting documents",str(i)+"/"+str(len(refs)))
        for i,(url,record) in enumerate(zip(targets,pool.map(alternate,targets)),1):
            lookup[url]=record
            if i==len(targets) or i%10==1:progress("核验地区回链 / Alternate language links",str(i)+"/"+str(len(targets)))
    for source,lang,u in backlinks:
        status,alts=lookup[u]
        locales.append({'source':source,'tag':lang,'url':u,'code':status,'return':source.rstrip('/') in alts if alts is not None else None})
    duplicates=[]
    from itertools import combinations
    for variants in groups.values():
        for u,v in combinations(variants,2):
            pair=[]
            for address in (u,v):
                p=by_url[address]
                pair.append({'requested':address,'final':p['url'],'canonical':p['canonicals'],'status':p['status'],'title':p['title'],'sha':hashlib.sha256(p['text'].encode()).hexdigest() if p['text'] else None})
            x,y=pair
            confirmed=bool(x['sha'] and x['sha']==y['sha'] and x['title']==y['title'] and x['canonical']==[u] and y['canonical']==[v])
            duplicates.append({'source':variants[u],'other_source':variants[v],'pair':pair,'confirmed':confirmed})
    return duplicates,list(refs.values()),locales

def run(url,out,progress=lambda *_:None,render=True,shots=False,cancel=None,market="",ai=False,question="",observations=None):
    from reports import save_reports
    from pathlib import Path
    import shutil, uuid
    url=clean_url(url)
    from insights import load_observations
    imported=load_observations(observations,url)
    reader=Reader(cancel)
    start=datetime.now(timezone.utc)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    stage=out/(".geo-"+uuid.uuid4().hex)
    stage.mkdir()
    try:
        progress("读取入口 / Reading entry",url)
        first=reader.get(url)
        from crawl import discover
        from reports import save_access
        requested=urlsplit(url)
        root=(first.url if requested.path not in ('','/') else urlsplit(first.url)._replace(path='/',query='',fragment='').geturl())
        denied=reject(first)
        sitemap,maps=site_map(reader,root,progress)
        previous=[]; entry_response=first
        if denied:
            previous.append({'url':url,'final':first.url,'reason':denied,'chain':first.chain,'source':'entry'})
            for candidate in sitemap:
                if candidate==url or ASSET.search(urlsplit(candidate).path):continue
                r=reader.get(candidate)
                failure=reject(r) or ('outside_scope' if not in_scope(r.url,root) else '')
                if not failure:entry_response=r;break
                previous.append({'url':candidate,'final':r.url,'reason':failure,'chain':r.chain,'source':'sitemap'})
            else:
                save_access(stage,url,first,reader.policy(url),start,market,denied,previous,maps)
                reader.check()
                from pages import neutral
                folder=out/(neutral(site(url))+" "+start.strftime('%Y%m%d-%H%M%S')+" "+uuid.uuid4().hex[:5])
                stage.rename(folder)
                return folder
        entry=extract_page(entry_response,'entry' if not denied else kind(entry_response.url))
        entry['_response']=entry_response
        browser_status="off"
        if render or shots:
            from rendering import executable
            browser_status="active" if executable() else "browser_missing"
        def render_batch(batch):
            nonlocal browser_status
            if browser_status!="active" or not batch:return
            from rendering import observe
            try:asyncio.run(observe(batch,reader,stage,shots,progress))
            except InterruptedError:raise
            except Exception as error:browser_status="unavailable: "+type(error).__name__
        pages,ledger=discover(reader,entry,root,sitemap,progress,reject,render_batch,previous)
        skipped=[{'skipped':r['url'],**r} for r in ledger if r['reason'] not in ('checked','redirect_alias')]
        sitemap=set(sitemap)
        for p in pages:p['in_sitemap']=p['url'] in sitemap
        progress("核对链接 / Verifying links",first.url)
        duplicates,documents,locales=extra_checks(reader,entry,pages,progress)
        reader.check()
        platforms=[]
        for platform,token,activity,doc in PLATFORMS:
            allow=deny=unknown=0
            for p in pages:
                policy=reader.policy(p['url'])
                if policy['mode']=='unavailable':unknown+=1
                elif policy['rules'].can_fetch(p['url'],token):allow+=1
                else:deny+=1
            state='unknown' if unknown else 'mixed' if allow and deny else 'disallow' if deny else 'allow'
            platforms.append((platform,token,activity,state,doc))
        result={'ledger':ledger,'scope_root':root,'url':first.url,'requested':url,'date':start.strftime('%Y-%m-%d %H:%M UTC'),'market':market,'pages':pages,'skipped':skipped,'sitemaps':maps,'sitemap_urls':set(sitemap),'duplicates':duplicates,'documents':documents,'platforms':platforms,'browser':browser_status,'robots':reader.policy(first.url)['mode'],'robots_url':reader.policy(first.url)['url'],'robots_code':reader.policy(first.url)['code']}
        progress("计算评分 / Evaluating evidence",first.url)
        evaluate(result)
        result['locales']=locales
        result['observations']=imported
        if ai:
            from insights import annotate
            progress("API 复核 / API review",first.url)
            annotate(result,question)
        reader.check()
        progress("导出中英文 Word / Writing reports",first.url)
        from delivery import write_evidence
        write_evidence(result,stage)
        save_reports(result,stage)
        reader.check()
        for png in stage.glob("page-*.png"):png.unlink()
        folder=out/(site(first.url)+" "+start.strftime('%Y%m%d-%H%M%S')+" "+uuid.uuid4().hex[:5])
        stage.rename(folder)
        return folder
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True)
        raise
