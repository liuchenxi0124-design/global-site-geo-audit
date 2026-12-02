"""Isolated page rendering. Network reads go through the same checked HTTP client."""
import asyncio
import base64
import os
import shutil
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
from PIL import Image, ImageStat
from pages import SIGNED_QUERY, clean

PROBE = """source => {
 const raw=new DOMParser().parseFromString(source,'text/html');
 const main=document.querySelector('main')||document.body;
 const text=main?.innerText||'';
 const changes=[];
 for(const e of main.querySelectorAll('span,strong,b,em,div')){
   if(changes.length>=5)break;
   if(e.children.length||!e.checkVisibility()||!/^\\d+(?:[.,]\\d+)?$/.test(e.textContent.trim())||Number(e.textContent.trim())===0)continue;
   let node=e, path=[];
   while(node&&node.nodeType===1){let n=1,s=node;while(s.previousElementSibling){s=s.previousElementSibling;n++}path.unshift(node.tagName.toLowerCase()+':nth-child('+n+')');node=node.parentElement}
   const orig=raw.querySelector(path.join('>'));
   if(orig && /^0(?:[.,]0+)?$/.test(orig.textContent.trim()) && orig.className===e.className){
    changes.push({before:orig.textContent.trim(),after:e.textContent.trim(),context:(e.parentElement.parentElement.innerText||'').replace(/\\s+/g,' ').trim().slice(0,160)});
   }
 }
 return {title:document.title,state:document.readyState,chars:text.trim().length,
    excerpt:text.replace(/\\s+/g,' ').slice(0,320),
    h1:[...main.querySelectorAll('h1')].filter(e=>e.checkVisibility()).map(e=>e.innerText.trim()).filter(Boolean),
    links:[...new Set([...document.querySelectorAll("a[href]")].map(a=>a.href).filter(h=>/^https?:/.test(h)))],redactionText:text,changes};
}"""

def executable():
    configured = os.environ.get('GEO_BROWSER_PATH')
    if configured and Path(configured).is_file():
        return configured
    for var, suffix in [('PROGRAMFILES(X86)','Microsoft/Edge/Application/msedge.exe'),('PROGRAMFILES','Microsoft/Edge/Application/msedge.exe'),('PROGRAMFILES','Google/Chrome/Application/chrome.exe'),('LOCALAPPDATA','Google/Chrome/Application/chrome.exe')]:
        p=Path(os.environ.get(var,'/nonexistent'))/suffix
        if p.is_file():return str(p)
    mac_chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    if mac_chrome.is_file():
        return str(mac_chrome)
    return shutil.which('chromium') or shutil.which('google-chrome') or shutil.which('chromium-browser')

async def observe(pages, reader, out, shots, progress):
    exe=executable()
    if not exe:return "browser_missing"
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path=exe,headless=True,args=['--disable-background-networking','--disable-features=WebRtcHideLocalIpsWithMdns','--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
        try:
            async def one(p):
                reader.check()
                progress("浏览器对照 / Rendering", p['url'])
                ctx=await browser.new_context(viewport={"width":1280,"height":820},device_scale_factor=1,service_workers="block",accept_downloads=False)
                page=await ctx.new_page()
                visiting=p['url']; budget=time.monotonic()+22; count=0
                async def route(rt):
                    nonlocal count
                    req=rt.request
                    try:
                        if req.method!="GET" or not req.url.startswith(('https://','http://')) or time.monotonic()>budget or count>=90 or reader.cancel.is_set():
                            return await rt.abort()
                        if req.resource_type=='document':
                            if req.url!=visiting or req.frame!=page.main_frame:return await rt.abort()
                            return await rt.fulfill(status=200,content_type=p['_response'].headers.get('content-type','text/html'),body=p['_response'].body)
                        if req.resource_type not in ('script','stylesheet','image','font','xhr','fetch') or (req.resource_type in ('image','font') and not shots):return await rt.abort()
                        count+=1
                        res=await asyncio.to_thread(reader.get,req.url,3*1024*1024,4)
                        if res.code!=200:return await rt.abort()
                        hdrs={k:v for k,v in res.headers.items() if k in ('content-type','access-control-allow-origin','content-encoding','cross-origin-resource-policy')}
                        await rt.fulfill(status=200,headers=hdrs,body=res.body)
                    except Exception:
                        try:await rt.abort()
                        except Exception:pass
                await ctx.route("**/*",route)
                if hasattr(ctx,'route_web_socket'):
                    await ctx.route_web_socket("**/*",lambda ws: ws.close())
                try:
                    await page.goto(visiting,wait_until="commit",timeout=18000)
                    await page.wait_for_function("document.body && (document.body.innerText || '').trim().length >= 40",timeout=14000)
                    await page.wait_for_timeout(1600)
                    await page.evaluate("""() => {
                      const root=document.querySelector('main')||document.body;
                      const nodes=[...root.querySelectorAll('h2,h3,p,td,span,strong')];
                      const metric=nodes.find(e=>e.children.length===0 && /^0([.,]0+)?$/.test(e.textContent.trim()) && e.getBoundingClientRect().width>0);
                      const passage=nodes.find(e=>e.checkVisibility() && (e.innerText||'').trim().length>45 && e.getBoundingClientRect().width>150);
                      const target=metric||passage;
                      if(target)target.scrollIntoView({block:'center',behavior:'instant'});
                    }""")
                    await page.wait_for_timeout(1400)
                    result=await page.evaluate(PROBE,p['_response'].body.decode('utf-8','replace'))
                    sensitive=SIGNED_QUERY.search(result.pop('redactionText','')) or SIGNED_QUERY.search(visiting)
                    if result['chars']<40:raise ValueError("insufficient_rendered_text")
                    p['render']=result
                    p.pop('render_error',None)
                    if shots and not sensitive:
                        picture=out/("page-"+__import__("hashlib").sha256(visiting.encode()).hexdigest()[:20]+".png")
                        cdp=await ctx.new_cdp_session(page)
                        capture=await asyncio.wait_for(cdp.send("Page.captureScreenshot",{"format":"png","captureBeyondViewport":False}),timeout=7)
                        data=base64.b64decode(capture["data"])
                        with Image.open(BytesIO(data)) as im:
                            central=im.crop((0,im.height//6,im.width,im.height*5//6)).convert('L')
                            if ImageStat.Stat(central).stddev[0]>9:
                                picture.write_bytes(data);result['picture']=str(picture)
                except Exception as exc:
                    p['picture_error' if 'render' in p else 'render_error']=type(exc).__name__
                finally:
                    await ctx.close()
            semaphore=asyncio.Semaphore(3)
            async def limited(p):
                async with semaphore:
                    await one(p)
                    if 'render' not in p and p.get('render_error')=='TimeoutError':
                        reader.check()
                        await one(p)
            await asyncio.gather(*(limited(p) for p in pages))
        finally:
            await browser.close()
    return "complete"
