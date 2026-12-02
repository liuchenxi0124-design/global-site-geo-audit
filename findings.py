import re
from urllib.parse import urlsplit
from pages import clean
from scoring import CHECKS

def findings(a):
    rows=[]
    def add(priority,title,en,desc,eng,source,proof,fix,engfix):
        rows.append(dict(priority=priority,title=(title,en),desc=(desc,eng),url=source,proof=proof,fix=(fix,engfix)))
    for d in a['duplicates']:
        if d['confirmed']:
            u,v=d['pair']
            add('P1','同一正文的两个地址各自声明为规范页','Two self-canonical URLs serve the same main text','站内链接指向两个大小写版本，两者均直接可读；正文摘要与页面标题匹配。','Internal links lead to two case variants. Their main-text digests and titles match, and each declares itself canonical.',d['source'],u['requested']+' ↔ '+v['requested'],'确定主版本；替换站内入口，复测旧址直达主版本且规范声明一致。','Choose one version, update internal links and verify the old address redirects directly to the canonical destination.')
    for f in a['documents']:
        if f['code'] in (403,404,410):
            add('P1','正文引用的资料未能读取','A referenced document could not be read','本次普通采集返回以下状态。不同用户或平台的访问结果仍需另行核实。','This ordinary HTTP request returned the status below. Other visitors or crawlers may receive a different result.',f['page'],f"{f['url']} → HTTP {f['code']}",'从来源页再次点击该资料，确认公开访问可取得正确文档。','Follow the link from its source and verify it serves the intended public document.')
    for p in a['pages']:
        u=p['url']
        if p['contacts']:
            add('P1','联系字段发布了占位值','Contact markup contains a placeholder','页面把占位文本标记为真实联系字段，按字段读取会保留该值。','The page encodes placeholder text as contact information. A field-based extractor can reproduce it.',u,' · '.join(k+' = '+v for k,v in p['contacts'][:3]),'核实正式值后发布，待定的联系字段应省略。','Publish the verified contact detail or omit the pending field.')
        for c in p.get('render',{}).get('changes',[])[:1]:
            add('P1','关键数字在浏览器载入后变化','A numeric field changes after rendering','同一页面中相同元素位置的初始值和浏览器值不同，纯 HTML 提取可能读到初值。','At the same element path, the initial and rendered values differ. HTML-only extraction may retain the initial value.',u,c['before']+' → '+c['after']+' | '+c['context'],'对照正式参数，将真实数值及单位同时输出到初始 HTML，再对照浏览器。','Check the official specification, include the value and unit in the initial HTML, and repeat the DOM comparison.')
        if not p['h1'] and p['declared_h1']:
            add('P2','初始标记中的 H1 为空或显式隐藏','No usable H1 remains after filtering explicit hiding','页面含 H1 标签，剔除空文本、hidden 或内联隐藏标记后未读到主标题。','The initial markup contains an H1, but no non-empty heading remains after filtering explicit hiding.',u,'H1: '+(' / '.join(p['declared_h1']) or '∅'),'在正常布局中显示与本页主题一致的主标题，并复测可见性。','Expose a meaningful heading in the normal layout and verify it is visible.')
        if p['bad_json'] or len(set(p['canonicals']))>1:
            j=bool(p['bad_json'])
            add('P1','结构化字段解析异常' if j else '页面声明多个规范地址','Invalid JSON-LD' if j else 'Conflicting canonical URLs','相同响应中取得可复核的标记异常。','The retained response contains a reproducible markup inconsistency.',u,('invalid JSON-LD: '+str(p['bad_json'])) if j else ' | '.join(p['canonicals']), '修复输出模板后重新读取原始 HTML。','Repair the template and inspect the new source response.')
        if re.search(r'\bnoindex\b',','.join(p['directives']),re.I):
            add('P1','页面声明 noindex','Page declares noindex','目标响应包含索引限制；其适用对象和业务意图需要结合站点设置确认。','An index directive is present. Check the affected agent and the intended site policy.',u,', '.join(filter(None,p['directives'])),'核对该页是否应当公开索引；复测 HTTP 头与页面元信息。','Confirm the intended index policy and retest response headers and page metadata.')
    for p in a['pages']:
        for i in (1,2,4,6,8,9):
            test=p['checks'][i]
            if test['v']!=0:continue
            c=CHECKS[i]
            if any(x['url']==p['url'] and x['priority']=='P1' for x in rows) and i in (1,8,9):continue
            add('P2',c[2]+'存在可观察缺口','Observable gap in '+c[3].lower(),test['zh'],test['en'],p['url'],test['proof'],c[4],c[5])
    return sorted(rows,key=lambda f:f['priority'])
