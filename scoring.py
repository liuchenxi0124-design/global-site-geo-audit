from decimal import Decimal, ROUND_HALF_UP
import re
from urllib.parse import urlsplit
from pages import clean, site

DIMS=[("结构化数据完整度","Structured data",25),("内容可读性与段落写作","Readability and clarity",30),("可作引用依据的内容资产","Answer-ready content assets",20),("品牌实体与可信依据","Brand identity and substantiation",15),("抓取与索引基础","Crawl and index foundations",10)]
# Dimension, available points, title, and a verifiable acceptance test.
CHECKS=[
(0,10,"实体标识与页面归属","Identity and page association","页面和发布实体的标识可解析，并与可见标题或品牌一致。","Page and publisher identifiers resolve and match the visible page or brand."),
(0,15,"主体的结构化描述","Structured description of the subject","使用适合该页的类型，逐项核对名称、属性及可见正文。","Use a type appropriate to the page and match its properties to visible content."),
(1,10,"初始 HTML 可读性","Content in initial HTML","在初始响应中重现主要回答，核对载入前后的具体数值。","Reproduce the main answer in the initial response and compare rendered values."),
(1,10,"主题与答案清晰度","Clarity of topic and answer","页面标题、可见主标题、正文以一致的主题回答用户问题。","Align the page title, visible heading and answer around the same subject."),
(1,10,"条件、单位与适用范围","Units and qualifying conditions","在数字或主张旁保留适用版本、单位、时间或地区，并回查原始来源。","Keep the variant, units, period or market next to the claim and verify the source."),
(2,10,"独立回答主要问题","Self-contained answer","为页面主问题提供可独立理解的回答，并与正式政策或参数一致。","Provide a standalone answer and reconcile it with the official policy or specification."),
(2,10,"比较、步骤或延伸入口","Comparison, steps or next action","用可访问的明细、条款、步骤或比较，支持读者继续核对。","Provide a reachable next step, comparison, procedure or terms page."),
(3,5,"品牌与地区归属","Brand and market attribution","明确品牌及适用市场；有区域版本时核对语言标记与地区入口。","Identify the publisher and applicable market; check language and regional references."),
(3,10,"重要主张的依据","Substantiation of material claims","引文、手册或条款能支持其对应的具体主张；清除公开占位字段。","Verify the supporting source for each material claim and remove placeholder fields."),
(4,5,"响应与规范网址","Response and canonical URL","链接最终到达可读取的规范页，重要页面没有冲突的索引指令。","Resolve navigation to readable canonical pages and check index directives."),
(4,5,"发现与链接一致性","Discovery and link consistency","站点地图或站内链接指向正式网址，并验证疑似重复路径。","Verify discovery through a sitemap or internal links and resolve duplicate URL paths.")
]
QUAL=re.compile(r"\b(?:subject to|conditions?|appl(?:ies|icable)|depending|under|according to|until|effective|as of|up to|from|excluding|including|version|variant|model|per|between|minimum|maximum|during|selon|jusqu|unter|gemäß|hasta|según)\b|条件|適用|截至|适用|版本|기준",re.I)
UNIT=re.compile(r"(?:[$€£¥]\s*\d|\d[\d.,]*\s*(?:%|km\b|mi\b|kwh\b|kw\b|mm\b|kg\b|years?\b|months?\b|minutes?\b|hours?\b|usd\b|aud\b|gbp\b|eur\b|年|公里|分钟|円|時間))",re.I)
SUPPORT=re.compile(r"warrant|manual|specification|specs\b|terms|datasheet|methodology|standard|source|reference|certific|policy|research|guarantee|garantie|ficha técnica|条件|手册|来源|規格|規約|保証|출처",re.I)
EXPECTED={"product":{"product","productgroup","vehicle","car","service","softwareapplication"},"guide":{"article","blogposting","newsarticle","techarticle","howto","report"},"offer":{"offer","aggregateoffer","product","service"},"location":{"localbusiness","autodealer","store","place","organization"}}
def half(n):
    return float((Decimal(str(n))*2).quantize(Decimal(1),rounding=ROUND_HALF_UP)/2)
def flag(points):
    return ("未验证","Unverified") if points is None else ("满足","Met") if points==1 else ("部分满足","Partial") if points==0.5 else ("问题","Issue")
def sample(lines,pattern=None):
    for line in lines:
        if line and (pattern is None or pattern.search(line)):return clean(line)[:185]
    return ""
def measure(p, audit, brand):
    t=p['text']; paras=p['paragraphs']; types={x.lower() for x in p['types']}; fields=set(p['fields'])
    subj=' / '.join(p['types'][:9]) or '—'
    checks=[]
    def add(v,zh,en,proof):
        checks.append({'v':v,'zh':zh,'en':en,'proof':str(proof)[:340]})
    identity=bool(types & {'organization','corporation','localbusiness','website','brand','autodealer'} or fields & {'publisher','isPartOf','brand'})
    add(0 if p['bad_json'] else 1 if identity and (p['schema_names'] or 'name' in fields) else .5 if types else 0,
        "核对可解析的实体类型、名称与归属字段。","Parsed entity types, names and publisher relationships were checked.",subj+'; '+', '.join(p['schema_names'][:3])[:150])
    applicable=EXPECTED.get(p['kind'])
    core=bool(types & applicable) if applicable else bool(types & {'webpage','website','faqpage','aboutpage','contactpage','collectionpage','organization','service','article','product'})
    add(0 if not types or p['bad_json'] else 1 if core and ('name' in fields or 'headline' in fields) else .5,
        "对照页面用途与已声明类型；类型存在仅证明已标注。","Declared types were compared with the purpose of this page; their presence establishes markup only.",subj+("; invalid JSON-LD" if p['bad_json'] else ""))
    rendered=p.get('render',{});changes=rendered.get('changes',[])
    quote=sample(paras) or sample(p['lines'])
    body=bool(paras or p['table'] or len(p['headings'])>=2)
    add(.5 if changes and t else 1 if t and body else .5 if t else 0,
        "比较初始正文与已取得的浏览器画面；未渲染页只评价初始响应。" if not changes else "同一元素位置从零更新为另一数值，正文抽取可能保留初值。",
        "Inspects initial content; browser comparisons apply only where captured." if not changes else "The same element changes from zero after rendering; initial extraction can retain the placeholder.",
        (changes[0]['before']+" → "+changes[0]['after']+" | "+changes[0]['context']) if changes else quote)
    add(1 if p['title'] and len(p['h1'])==1 and body else .5 if p['title'] or p['h1'] else 0,
        "按初始 HTML 中的标题、未被显式隐藏的 H1 与正文组织判定。","Based on the title, H1 not explicitly hidden in initial markup, and body organisation.",
        f"title = {p['title'][:100]} | H1 = {', '.join(p['h1'])[:105] or '—'}")
    facts=[x for x in paras if UNIT.search(x)]
    if not facts:
        facts=[x for x in p['lines'] if UNIT.search(x)]
    qualified=[x for x in facts if QUAL.search(x)]
    add(1 if qualified else .5 if facts else None,
        "核对数字与限定语是否在同一陈述中；无可判定的量化主张时保留未验证。",
        "Tests for a quantity and qualifier in the same statement. Without an identifiable numeric claim this item remains unverified.",
        sample(qualified) or sample(facts) or "—")
    if not facts and body and p['kind'] in ('entry','company','location'):
        checks[-1].update(na=True,zh="本入口或机构页的可读正文中未观察到带单位的量化陈述，本项不适用。",en="No measured claim with units was found in the readable entry, company or location copy. This criterion is inapplicable.")
    strong=[x for x in paras if (QUAL.search(x) or UNIT.search(x) or SUPPORT.search(x)) and len(x.split())>=4]
    add(1 if strong and (p['h1'] or p['headings']) else .5 if paras or p['table'] else 0,
        "查找可引用的正文陈述及其问题语境；仍需专业核实事实。","Looks for a citable statement in its topical context; factual accuracy needs independent verification.",sample(strong) or quote)
    refs=[(u,l) for u,l in p['body_links'].items() if SUPPORT.search(l+' '+urlsplit(u).path)]
    nextlinks=[(u,l) for u,l in p['body_links'].items() if l and u!=p['url']]
    broken=[d for d in audit['documents'] if p['url'] in d.get('sources',[d['page']]) and d['code'] in (403,404,410)]
    add(.5 if broken else 1 if p['table'] or p['steps'] or refs else .5 if nextlinks else 0,
        "正文内查找对照表、步骤和相关明细入口；访问异常另列。","Checks tables, steps and supporting links in the body; observed access failures are reported separately.",
        (broken[0]['url']+' HTTP '+str(broken[0]['code'])) if broken else (refs or nextlinks or [('—','')])[0][0])
    reg=next((lang for lang,url in p['alternates'] if url.rstrip('/')==p['url'].rstrip('/')), '')
    brandseen=bool(brand and (brand in t.lower() or brand in p['title'].lower())) or identity
    add(1 if brandseen and (p['lang'] or reg) else .5 if brandseen or p['lang'] else None,
        "核对可观察的机构与语言信息；地区声明不代表当地实测访问。","Checks identifiable organisation and language signals. Regional declarations do not verify access from that location.",
        f"lang={p['lang'] or '—'} | hreflang={reg or '—'} | {p['title'][:98]}")
    verified=[d for d in audit['documents'] if p['url'] in d.get('sources',[d['page']]) and d['pdf'] and d['code']==200]
    add(0 if p['contacts'] else .5 if broken else 1 if verified and strong else .5 if refs or strong else None,
        "检查证据入口与公开占位信息；来源可达性不等于主张属实。","Checks supporting links and obvious placeholder fields. A reachable document does not verify the claim itself.",
        str(p['contacts'][:2]) if p['contacts'] else verified[0]['url'] if verified else (refs[0][0] if refs else sample(strong) or "—"))
    noindex=bool(re.search(r'\b(?:noindex|none)\b',','.join(p['directives']),re.I))
    canon=p['canonicals']
    add(0 if noindex or len(set(canon))>1 else 1 if canon==[p['url']] else .5,
        "记录规范地址、响应及索引指令；索引选择需平台记录核实。","Records canonical, response and index directives. Actual index selection requires platform evidence.",
        f"HTTP {p['status']} | canonical={', '.join(canon) or '—'} | robots={','.join(x for x in p['directives'] if x) or '—'}")
    dupe=any(d['confirmed'] and d['source']==p['url'] for d in audit['duplicates'])
    inbound=p['url'] in audit['_incoming']
    add(.5 if dupe else 1 if (p['in_sitemap'] or inbound) and audit['robots']!='unavailable' else .5 if p['in_sitemap'] or inbound else None,
        "在已读地图、全部受检页面的内链中核对入口。未公开的链接无法验证。","Checks publicly discovered sitemaps and incoming links across the inspected pages.",
        f"Sitemap={'yes' if p['in_sitemap'] else 'unconfirmed'} | inbound={'observed' if inbound else 'unconfirmed'} | case-pair={'confirmed' if dupe else '—'}")
    return checks

def evaluate(audit):
    pages=audit['pages']; brand=site(audit['url']).split('.')[0]
    audit['_incoming']={url for p in pages for url in p['links'] if url!=p['url']}
    for p in pages:p['checks']=measure(p,audit,brand)
    del audit['_incoming']
    stats=[]
    for i,c in enumerate(CHECKS):
        vals=[p['checks'][i]['v'] for p in pages if p['checks'][i]['v'] is not None]
        stats.append(half(sum(vals)*c[1]/len(vals)) if vals else None)
    audit['criteria_scores']=stats
    all_na={i for i in range(len(CHECKS)) if all(p['checks'][i].get('na') for p in pages)}
    audit['all_na']=all_na
    audit['dim_scores']=[]
    for d,dimension in enumerate(DIMS):
        ids=[i for i,c in enumerate(CHECKS) if c[0]==d and i not in all_na]
        points=None
        if ids and all(stats[i] is not None for i in ids):
            points=half(sum(stats[i] for i in ids)*dimension[2]/sum(CHECKS[i][1] for i in ids))
        audit['dim_scores'].append(points)
    available=sum(c[1] for p in pages for c,k in zip(CHECKS,p['checks']) if not k.get('na'))
    coverage=sum(c[1] for p in pages for c,k in zip(CHECKS,p['checks']) if k['v'] is not None)/max(1,available)
    audit['coverage']=round(coverage*100,1)
    audit['total']=sum(audit['dim_scores']) if None not in audit['dim_scores'] and coverage>=.75 and len(pages)>=2 else None
