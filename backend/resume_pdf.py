# -*- coding: utf-8 -*-
"""把定制简历渲染为 A4 PDF（Playwright + 系统 Edge，无额外字体依赖）。

排版约束：
- 每条经历/描述独占一个条目，不因 PDF/OCR 软换行碎成多个段落；
- 不显示期望城市、期望薪酬等求职意向字段。
"""

import os
import re
import html
import asyncio
from playwright.async_api import async_playwright

import resume_layout
import paths

BASE_DIR = paths.APP_DIR
EXPORT_DIR = paths.data_path("exports")


def _e(s):
    return html.escape(str(s or ""))


def _is_subhead(s: str) -> bool:
    return (len(s) <= 20 and bool(re.search(r"[：:]$", s))) or (
        len(s) <= 10 and not re.search(r"[，,、。；;：:！!？?]", s)
    )


def _render_bullets(items) -> str:
    """把条目渲染为规范列表；小标题单独成行，不混进 <ul>。"""
    out, buf = [], []

    def flush():
        if buf:
            out.append("<ul>" + "".join(buf) + "</ul>")
            buf.clear()

    for b in (items or []):
        s = str(b or "").strip()
        if not s:
            continue
        if _is_subhead(s):
            flush()
            out.append(f"<div class='subhead'>{_e(s)}</div>")
        else:
            buf.append(f"<li>{_e(s)}</li>")
    flush()
    return "".join(out)


def _item_head(left: str, right: str = "") -> str:
    left = str(left or "").strip()
    right = str(right or "").strip()
    if not left and not right:
        return ""
    return f"<div class='item-head'><span>{_e(left)}</span><span class='period'>{_e(right)}</span></div>"


def build_html(d: dict, title: str = "定制简历") -> str:
    d = resume_layout.clean_tailored(d)
    adv = "".join(f"<li>{_e(a)}</li>" for a in (d.get("advantages") or []))
    skills = "".join(f"<span class='tag'>{_e(s)}</span>" for s in (d.get("skills") or []))
    exps = ""
    for e in (d.get("experiences") or []):
        left = " · ".join(x for x in [e.get("company"), e.get("title")] if x)
        exps += (f"<div class='sec-item'>{_item_head(left, e.get('period'))}"
                 f"{_render_bullets(e.get('bullets'))}</div>")
    projs = ""
    for p in (d.get("projects") or []):
        left = " · ".join(x for x in [p.get("name"), p.get("role")] if x)
        bullets = p.get("bullets") or ([p["desc"]] if p.get("desc") else [])
        projs += (f"<div class='sec-item'>{_item_head(left, p.get('period'))}"
                  f"{_render_bullets(bullets)}</div>")
    edus = "".join(
        "<div class='edu'>"
        + " · ".join(x for x in [e.get("school"), e.get("degree"), e.get("major"), e.get("period")] if x)
        + "</div>"
        for e in (d.get("education") or [])
    )
    certs = "".join(f"<li>{_e(c)}</li>" for c in (d.get("certificates") or []))
    header = _e(d.get("header") or "")

    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<style>
@page {{ size: A4; margin: 12mm 14mm; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: "Microsoft YaHei", "PingFang SC", "SimSun", sans-serif; color: #1f2937; font-size: 10pt; line-height: 1.55; }}
.resume-head {{ border-bottom: 2pt solid #0a66c2; padding-bottom: 6pt; margin-bottom: 7pt; }}
h1 {{ font-size: 16pt; color: #0a66c2; margin-bottom: 3pt; }}
.header-line {{ font-size: 9pt; color: #4b5563; }}
h2 {{ font-size: 11pt; color: #0a66c2; border-left: 3pt solid #0a66c2; padding-left: 7pt; margin: 10pt 0 5pt; break-after: avoid; }}
p {{ margin-bottom: 4pt; text-align: justify; }}
ul {{ margin: 2pt 0 5pt 15pt; padding: 0; }}
li {{ margin-bottom: 2.5pt; text-align: justify; break-inside: avoid; }}
.subhead {{ font-weight: 700; color: #111827; margin: 5pt 0 2pt; break-after: avoid; }}
.tag {{ display: inline-block; font-size: 9pt; background: #eff6ff; color: #084b8f; border: 1px solid #bfdbfe;
        border-radius: 10pt; padding: 1pt 8pt; margin: 2pt 4pt 2pt 0; }}
.sec-item {{ margin-bottom: 7pt; }}
.item-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8pt;
              font-weight: 700; font-size: 10.5pt; color: #111827; margin-bottom: 2pt; break-after: avoid; }}
.item-head .period {{ font-weight: 400; color: #6b7280; font-size: 9pt; white-space: nowrap; }}
.edu {{ margin-bottom: 3pt; }}
</style></head><body>
<div class="resume-head">
  <h1>{_e(d.get('target_title') or title)}</h1>
  {f'<div class="header-line">{header}</div>' if header else ''}
</div>
{'<h2>求职概述</h2><p>' + _e(d.get('summary')) + '</p>' if d.get('summary') else ''}
{'<h2>核心优势</h2><ul>' + adv + '</ul>' if adv else ''}
{'<h2>技能关键词</h2><div>' + skills + '</div>' if skills else ''}
{'<h2>工作经历</h2>' + exps if exps else ''}
{'<h2>项目经历</h2>' + projs if projs else ''}
{'<h2>教育背景</h2>' + edus if edus else ''}
{'<h2>证书</h2><ul>' + certs + '</ul>' if certs else ''}
</body></html>"""


async def _export(d: dict, filename: str) -> str:
    os.makedirs(EXPORT_DIR, exist_ok=True)
    path = os.path.join(EXPORT_DIR, filename)
    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch(channel="msedge", headless=True)
        except Exception:
            browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(build_html(d), wait_until="load")
        await page.pdf(path=path, format="A4", print_background=True)
        await browser.close()
    return path


def export_pdf(d: dict, case_id) -> dict:
    """导出 PDF，返回路径与访问 URL。"""
    filename = f"resume_case_{case_id}.pdf"
    path = asyncio.run(_export(d, filename))
    return {"path": path, "url": f"/exports/{filename}", "filename": filename,
            "size": os.path.getsize(path)}
