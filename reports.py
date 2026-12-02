"""Compose public-facing Word reports from audit evidence and a blank document."""
import csv
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from findings import findings
from pages import neutral
from scoring import CHECKS, DIMS


def document(title, url, date, market):
    doc = Document()
    doc.core_properties.author = "Global Site GEO Audit"
    doc.core_properties.last_modified_by = "Global Site GEO Audit"
    doc.core_properties.title = title
    doc.core_properties.comments = ""
    section = doc.sections[0]
    section.top_margin = section.bottom_margin = Cm(2)
    for name, size in (("Normal", 10), ("Title", 23), ("Heading 1", 16), ("Heading 2", 12)):
        style = doc.styles[name]
        style.font.size = Pt(size)
        style.font.name = "Calibri"
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.color.rgb = RGBColor.from_string("242741" if name != "Heading 1" else "383B91")
    doc.add_heading(title, 0)
    doc.add_paragraph(neutral(url))
    doc.add_paragraph(neutral("  ·  ".join(filter(None, (date, market)))))
    return doc


def table(doc, headers, rows):
    grid = doc.add_table(rows=1, cols=len(headers))
    grid.style = "Light Shading Accent 1"
    for cell, label in zip(grid.rows[0].cells, headers):
        cell.text = label
    for row in rows:
        for cell, value in zip(grid.add_row().cells, row):
            cell.text = neutral(value)


def score(value):
    return "—" if value is None else format(value, "g")


def save_reports(audit, folder):
    issues = findings(audit)
    for lang in (0, 1):
        def t(zh, en):
            return (zh, en)[lang]
        title = t("全球官网 GEO 诊断报告", "Global Website GEO Readiness Audit")
        doc = document(title, audit["url"], audit["date"], audit["market"])
        doc.add_heading(t("核查范围与结果", "Scope and results"), 1)
        pages = audit["pages"]
        total = score(audit["total"])
        coverage = score(audit["coverage"])
        doc.add_paragraph(t(f"已核查 {len(pages)} 个页面。综合评分 {total} / 100，证据覆盖率 {coverage}%。",
                            f"{len(pages)} pages inspected. Overall score {total} / 100, with {coverage}% evidence coverage."))
        doc.add_paragraph(t("综合分要求至少两页、75% 的加权证据覆盖率和全部维度可评分。逐页记录及每条证据见随附 CSV。",
                            "An overall score requires two pages, 75% weighted evidence coverage and a score in every dimension. See the CSV for individual URL results and evidence."))
        table(doc, [t("维度", "Dimension"), t("得分", "Score"), t("满分", "Maximum")],
              [(d[lang], score(result), d[2]) for d, result in zip(DIMS, audit["dim_scores"])])
        doc.add_heading(t("检查项", "Criteria"), 1)
        table(doc, [t("检查项", "Criterion"), t("跨页得分", "Page mean"), t("满分", "Maximum")],
              [(check[2 + lang], t("不适用", "N/A") if index in audit["all_na"] else score(result), check[1])
               for index, (check, result) in enumerate(zip(CHECKS, audit["criteria_scores"]))])

        doc.add_heading(t("需复核的问题", "Findings for review"), 1)
        seen = set()
        for issue in issues:
            key = issue["title"][lang]
            if key in seen:
                continue
            seen.add(key)
            doc.add_heading(neutral(issue["priority"] + " · " + key), 2)
            for paragraph in (issue["desc"][lang], issue["url"], issue["proof"], issue["fix"][lang]):
                doc.add_paragraph(neutral(paragraph))
        if not seen:
            doc.add_paragraph(t("本次规则未识别出可复现的问题。", "The checks produced no reproducible finding."))
        else:
            doc.add_paragraph(t("每类问题展示一个已观察到的页面。完整逐页检查结果可在 CSV 中筛选。",
                                "Each finding above includes one observed example. Filter the CSV for the underlying page-level checks."))

        doc.add_heading(t("AI 平台访问声明", "AI platform access declarations"), 1)
        doc.add_paragraph(t("以下结果取自各路径的 robots.txt 规则。平台实际访问、品牌推荐及引文需要独立记录。",
                            "These results describe robots.txt rules on the inspected paths. Visits, recommendations and citations require separate observations."))
        table(doc, [t("产品", "Product"), t("爬虫标记", "User agent"), t("规则匹配", "Rule match")],
              [(name, token, state) for name, token, _, state, _ in audit["platforms"]])
        doc.add_heading(t("实际回答与引文", "Observed answers and citations"), 1)
        if not audit.get("observations"):
            doc.add_paragraph(t("本次没有真实回答样本。", "No observed answers were available for this run."))
        for observation in audit.get("observations", []):
            doc.add_heading(neutral(observation["platform"]), 2)
            for key in ("observed_at", "market", "language", "question", "answer"):
                doc.add_paragraph(neutral(observation[key]))
            for url in observation["citations"]:
                doc.add_paragraph(neutral(url))
        if audit.get("api_error"):
            doc.add_paragraph(t("API 采集结果：", "API collection result: ") + neutral(audit["api_error"]))
        figures = [(p["url"], p["render"]["picture"]) for p in pages if p.get("render", {}).get("picture")]
        if figures:
            doc.add_heading(t("页面截图", "Captured pages"), 1)
            doc.add_paragraph(t(f"已归档 {len(figures)} 张截图，以下展示前 4 张。其余图片见核查资料目录。",
                                f"{len(figures)} captures archived. The first four appear here. Additional images are in the evidence directory."))
            for url, image in figures[:4]:
                doc.add_paragraph(neutral(url))
                doc.add_picture(str(image), width=Cm(14))
        doc.save(Path(folder) / (title + ".docx"))


def save_access(folder, url, response, policy, start, market, reason, attempts, maps):
    rows = [(r["url"], r["final"], r["source"], r["reason"]) for r in attempts]
    with (Path(folder) / "全站页面核查清单.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["发现地址", "最终地址", "来源", "结果"])
        for row in rows:
            writer.writerow(neutral(value) for value in row)
    for lang in (0, 1):
        def t(zh, en):
            return (zh, en)[lang]
        title = t("官网访问核验记录", "Website Access Record")
        doc = document(title, url, start.strftime("%Y-%m-%d %H:%M UTC"), market)
        doc.add_paragraph(t("本次未取得可分析的网页正文。没有生成评分，已尝试地址列在 CSV 内。",
                            "No analysable site HTML was obtained. No score was issued. The CSV lists attempted URLs."))
        results = [(url, reason), (policy["url"], f'{policy["code"]} · {policy["mode"]}')]
        results.extend((m["url"], f'{m["status"]} · {m["type"]}') for m in maps)
        table(doc, [t("资源", "Resource"), t("结果", "Result")], results)
        doc.save(Path(folder) / (title + ".docx"))
