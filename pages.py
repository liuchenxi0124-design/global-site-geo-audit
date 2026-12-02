import json
import re
from urllib.parse import urljoin, urlsplit
from lxml import etree, html

TYPES = {
    "offer": r"(?:offer|promotion|pricing|prices|preis|tarif|oferta|料金|价格|优惠)",
    "policy": r"(?:warrant|garantie|garantía|garanzia|garantia|保証|보증|质保|保修)",
    "location": r"(?:find.us|store.locator|dealer|locations|filiale|店舗|门店|대리점)",
    "product": r"(?:/model/|/products?/|/solutions?/|/produkt|/produit|/producto|製品|产品|车型|제품)",
    "guide": r"(?:/insight|/blog|/guide|/article|/learn|/news|wissen|actualités|ブログ|指南|뉴스)",
    "service": r"(?:/charg|/service|/support|/help|/docs|/faq|/assistance|服务|サポート|지원)",
    "company": r"(?:/about|/company|/brand|/contact|/unternehmen|/entreprise|关于|会社|회사)",
}
KIND = {"entry":("入口","Entry"), "product":("产品或方案","Product / solution"), "offer":("价格或优惠","Pricing / offer"), "policy":("保障政策","Warranty / policy"), "location":("地点或门店","Locations"), "guide":("文章或指南","Editorial / guide"),"service":("服务或文档","Service / documentation"),"company":("企业信息","Company"),"other":("其他页面","Other page")}
ASSET = re.compile(r"\.(?:pdf|png|gif|jpe?g|svg|webp|avif|mp[34]|zip|css|js|xml|ico|woff2?|docx?|xlsx?)(?:$|[?#])", re.I)
SPACE = re.compile(r"\s+")
CLEAN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
SIGNED_QUERY = re.compile(r'([?&](?:ossaccesskeyid|awsaccesskeyid|signature|security-token|x-amz-[\w-]+|x-goog-[\w-]+|access_token|sig)=)[^&\s"<>\\]+', re.I)
def clean(s):
    return SPACE.sub(" ", CLEAN.sub("", str(s))).strip()
def neutral(s):
    text=re.sub(r"[\ud800-\udfff\ufffe\uffff]", "", CLEAN.sub("",str(s)))
    return SIGNED_QUERY.sub(r'\1REDACTED',text)
def kind(url, anchor=""):
    for name,pattern in TYPES.items():
        if re.search(pattern, urlsplit(url).path, re.I):
            return name
    for name,pattern in TYPES.items():
        if re.search(pattern,anchor,re.I):
            return name
    return "other"
def site(url):
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")
def locale_path(url):
    parts=urlsplit(url).path.strip("/").split("/")
    if re.fullmatch(r"[a-z]{2}(?:[-_][a-z]{2})?",parts[0],re.I):
        return "/"+parts[0]+"/"
    return "/"
def in_scope(url, root):
    scope=locale_path(root)
    path=urlsplit(url).path
    return site(url)==site(root) and (scope=="/" or path==scope[:-1] or path.startswith(scope))
def links(tree, base):
    result={}
    for a in tree.xpath(".//a[@href]"):
        h=a.get("href","").strip()
        if not h or h.startswith(("#","mailto:","tel:","javascript:","data:")):continue
        try:
            u=urljoin(base,h).split("#")[0]
            if urlsplit(u).scheme not in ("https","http"):continue
        except ValueError:continue
        label=clean(a.text_content()) or a.get("aria-label","")
        if u not in result or not result[u]:result[u]=label[:120]
    return result
def outline_nodes(data):
    if isinstance(data,list):
        for v in data: yield from outline_nodes(v)
    elif isinstance(data,dict):
        if "@type" in data:yield data
        for k,v in data.items():
            if k!="@context":yield from outline_nodes(v)
def pick_type(n):
    val=n.get("@type",[])
    return [str(x).split("/")[-1] for x in (val if isinstance(val,list) else [val])]
def extract_page(response, page_kind):
    parser=html.HTMLParser(recover=True,no_network=True)
    content_type=response.headers.get("content-type","").lower()
    enc=re.search(r"charset=[\"']?([\w-]+)",content_type)
    if enc:
        try:parser=html.HTMLParser(encoding=enc[1],recover=True,no_network=True)
        except LookupError:pass
    elif b'charset' not in response.body[:3000].lower():
        try:response.body.decode("utf-8");parser=html.HTMLParser(encoding="utf-8",no_network=True)
        except UnicodeDecodeError:pass
    tree=html.fromstring(response.body,parser=parser)
    def first(expr):
        a=tree.xpath(expr)
        if isinstance(a,str):return a.strip()
        return str(a[0]).strip() if a else ""
    page={"url":response.url, "chain":response.chain, "status":response.code, "kind":page_kind,
          "title":clean(first('string(//title[1])')), "lang":first("string(//html/@lang)"),
          "canonicals":[urljoin(response.url,v) for v in tree.xpath('//link[contains(concat(" ",normalize-space(@rel)," ")," canonical ")]/@href')],
          "alternates":[(n.get("hreflang",""),urljoin(response.url,n.get("href",""))) for n in tree.xpath('//link[@hreflang][@href]')],
          "directives": [response.headers.get("x-robots-tag","")] + [a.get("content","") for a in tree.xpath('//meta[@name]') if a.get("name","").lower() in ("robots","googlebot","bingbot")],
          "links":links(tree,urljoin(response.url,first('string(//base[@href][1]/@href)'))), "types":[], "fields":[], "bad_json":0}
    types, fields, schema_names=set(),set(),[]
    for el in tree.xpath('//script[@type="application/ld+json"]'):
        try:
            source=json.loads(el.text or "")
            for n in outline_nodes(source):
                types.update(pick_type(n)); fields.update(n.keys())
                if isinstance(n.get("name"),str):schema_names.append(n["name"])
        except (ValueError, RecursionError):page["bad_json"]+=1
    types.update(v.split("/")[-1] for a in tree.xpath('//*[@itemtype]/@itemtype') for v in a.split())
    fields.update(v for a in tree.xpath('//*[@itemprop]/@itemprop') for v in a.split())
    types.update(v.split(":")[-1] for a in tree.xpath('//*[@typeof]/@typeof') for v in a.split())
    page.update(types=sorted(types),fields=sorted(fields),schema_names=schema_names[:12])
    page["contacts"]=[]
    for n in tree.xpath('//*[@itemprop]'):
        key=n.get("itemprop","").lower()
        if key in ("email","telephone","address"):
            v=clean(n.get("content") or n.text_content())
            if re.search(r"^(?:tba|tbc|tbd|n/?a|placeholder)(?:@|$|\s)",v,re.I):page["contacts"].append((key,v[:60]))
    for n in tree.xpath("//script|//style|//svg|//template|//noscript|//header|//footer|//nav"):
        n.drop_tree()
    page["declared_h1"]=[clean(n.text_content()) for n in tree.xpath('//h1')]
    for n in tree.xpath('//*[@hidden or @aria-hidden="true" or @style]'):
        if n.getparent() is not None and (n.get("hidden") is not None or n.get("aria-hidden")=="true" or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)",n.get("style",""),re.I)):
            n.drop_tree()
    body=(tree.xpath('//main') or tree.xpath('//body') or [tree])[0]
    page['h1']=[s for n in body.xpath('.//h1') if (s:=clean(n.text_content()))]
    page['headings']=[s for n in body.xpath('.//h2|.//h3|.//h4') if (s:=clean(n.text_content()))][:32]
    page['lines']=[clean(v) for v in body.itertext() if clean(v)][:10000]
    page['paragraphs']=[s[:500] for n in body.xpath('.//p|.//li|.//tr|.//dd|.//figcaption') if len(s:=clean(n.text_content()))>=20][:120]
    page['body_links']=links(body,response.url)
    page['text']=clean(" ".join(page["lines"]))[:240000]
    page['table']=bool(body.xpath('.//table[.//tr]'))
    page['steps']=bool(body.xpath('.//ol[.//li]'))
    return page
def site_map(reader, root, log):
    from io import BytesIO
    import gzip
    from collections import deque
    p=reader.policy(root)
    origin=urlsplit(root)
    market=locale_path(root)
    urls=list(p["rules"].sitemaps)
    if market!="/":urls.insert(0,urljoin(root,market+"sitemap.xml"))
    urls.append(f"{origin.scheme}://{origin.netloc}/sitemap.xml")
    pending=deque(dict.fromkeys(urls))
    seen, records, locs=set(),[],[]
    while pending:
        reader.check()
        url=pending.popleft()
        if url in seen:continue
        seen.add(url)
        r=reader.get(url,limit=52_428_800,timeout=12)
        log("读取站点地图 / Reading sitemap",url)
        status="unknown"
        if r.code==200:
            try:
                data=r.body
                if data.startswith(b'\x1f\x8b'):
                    with gzip.GzipFile(fileobj=BytesIO(data)) as stream:data=stream.read(52_428_801)
                if len(data)>52_428_800:raise ValueError('oversize sitemap')
                doc=etree.fromstring(data,etree.XMLParser(resolve_entities=False,no_network=True))
                tag=etree.QName(doc).localname
                if tag in ("sitemapindex","urlset"):
                    status=tag
                    values=[s.strip() for s in doc.xpath('/*/*/*[local-name()="loc"]/text()') if s.strip().startswith(('https://','http://'))]
                    if tag=="sitemapindex":
                        kids=values
                        kids.sort(key=lambda a:market!="/" and market not in urlsplit(a).path)
                        pending.extendleft(reversed(kids))
                    else:locs.extend(v for v in values if in_scope(v,root))
            except (ValueError,OSError,EOFError,etree.XMLSyntaxError):pass
        records.append({"url":r.url,"status":r.code,"type":status})
    return list(dict.fromkeys(locs)), records
