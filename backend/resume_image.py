# -*- coding: utf-8 -*-
"""定制简历图片导出：把定制简历数据渲染成竖版长图 PNG。

方案：构造内联 HTML（系统字体、无外部依赖）→ Playwright(Edge) 打开 →
设置竖版视口 → 整页截图。服务环境已装 Playwright + Edge。
"""

import os
import html
import asyncio

import paths

BASE_DIR = paths.APP_DIR
EXPORT_DIR = paths.data_path("exports")


def _e(s):
    """HTML 转义，防止简历文本里的特殊符号破坏结构。"""
    return html.escape(str(s or ""))


def build_html(custom: dict) -> str:
    """根据定制简历数据生成竖版长图 HTML。"""
    b = custom.get("basic", {})
    target = custom.get("target_title", "")
    summary = custom.get("summary", "")
    highlights = custom.get("highlights", [])
    advantages = custom.get("advantages", [])
    skills = custom.get("skills", [])
    experiences = custom.get("experiences", [])
    projects = custom.get("projects", [])
    education = custom.get("education", [])
    certificates = custom.get("certificates", [])

    summary_html = ""
    if summary:
        summary_html = f"""
        <section>
          <h2>求职陈述</h2>
          <p class="summary">{_e(summary)}</p>
        </section>"""

    highlights_html = "".join(f"<li>{_e(h)}</li>" for h in highlights)
    advantages_html = "".join(f"<li class=\"adv\">{_e(a)}</li>" for a in advantages)
    skills_html = "".join(f'<span class="chip">{_e(s)}</span>' for s in skills)
    exp_html = "".join(
        f"""<div class="exp-item">
          <div class="exp-head"><b>{_e(e['company'])} · {_e(e['title'])}</b><span>{_e(e['period'])}</span></div>
          <ul class="bullets">{''.join(f'<li>{_e(bul)}</li>' for bul in e.get('bullets', []))}</ul>
        </div>"""
        for e in experiences
    )
    proj_html = "".join(
        f"""<div class="exp-item">
          <div class="exp-head"><b>{_e(p['name'])} · {_e(p['role'])}</b><span>{_e(p['period'])}</span></div>
          <p class="proj-desc">{_e(p['highlight'])}</p>
        </div>"""
        for p in projects
    )
    edu_html = "".join(
        f"<li><b>{_e(e['school'])}</b> · {_e(e['degree'])} · {_e(e['major'])} <span>（{_e(e['period'])}）</span></li>"
        for e in education
    )
    cert_html = " · ".join(_e(c) for c in certificates)

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{
    width: 750px; background:#f5f6f8; color:#1f2937;
    font-family: "Microsoft YaHei","PingFang SC","Hiragino Sans GB",sans-serif;
    padding: 40px; -webkit-font-smoothing:antialiased;
  }}
  .card {{ background:#fff; border-radius:16px; padding:44px 40px; box-shadow:0 2px 12px rgba(0,0,0,.06); }}
  .header {{ border-bottom:3px solid #2563eb; padding-bottom:24px; margin-bottom:28px; }}
  .name {{ font-size:40px; font-weight:800; color:#111827; letter-spacing:2px; }}
  .target {{ font-size:19px; color:#2563eb; font-weight:600; margin-top:8px; }}
  .contact {{ font-size:15px; color:#6b7280; margin-top:14px; line-height:1.7; }}
  .contact b {{ color:#374151; }}
  section {{ margin-bottom:26px; }}
  h2 {{ font-size:19px; color:#2563eb; font-weight:700; margin-bottom:14px;
        padding-left:12px; border-left:4px solid #2563eb; }}
  p.summary {{ font-size:15px; line-height:1.9; color:#374151; background:#eff6ff;
               padding:16px 18px; border-radius:8px; }}
  ul {{ list-style:none; }}
  ul li {{ font-size:15px; line-height:1.8; color:#374151; padding:7px 0 7px 24px; position:relative; }}
  ul li::before {{ content:"▸"; color:#2563eb; position:absolute; left:4px; font-weight:bold; }}
  .chip {{ display:inline-block; font-size:14px; color:#1d4ed8; background:#eff6ff;
           border:1px solid #dbeafe; border-radius:20px; padding:6px 14px; margin:0 8px 8px 0; }}
  .exp-item {{ padding:12px 0; border-bottom:1px dashed #e5e7eb; }}
  .exp-item:last-child {{ border-bottom:none; }}
  .exp-head {{ display:flex; justify-content:space-between; align-items:center; }}
  .exp-head b {{ font-size:16px; color:#1f2937; }}
  .exp-head span {{ font-size:14px; color:#6b7280; }}
  .exp-tags {{ font-size:14px; color:#9ca3af; margin-top:6px; line-height:1.6; }}
  ul.bullets {{ margin:8px 0 2px 0; }}
  ul.bullets li {{ font-size:14px; line-height:1.75; color:#4b5563; padding:3px 0 3px 20px; position:relative; }}
  ul.bullets li::before {{ content:"·"; color:#2563eb; position:absolute; left:6px; font-size:20px; line-height:1; top:2px; }}
  ul li.adv {{ font-size:14.5px; line-height:1.8; color:#374151; }}
  .proj-desc {{ font-size:14px; line-height:1.75; color:#4b5563; margin-top:8px; }}
  .edu li span {{ color:#9ca3af; font-size:14px; }}
  .cert {{ font-size:15px; color:#374151; line-height:1.8; }}
  .footer {{ text-align:center; color:#9ca3af; font-size:12px; margin-top:30px; }}
</style></head>
<body>
  <div class="card">
    <div class="header">
      <div class="name">{_e(b.get('name',''))}</div>
      <div class="target">应聘：{_e(target)}</div>
      <div class="contact">
        {_e(b.get('gender',''))} · {_e(b.get('age',''))}岁 · <b>{_e(b.get('years',''))}年经验</b> · {_e(b.get('degree',''))}<br>
        电话：<b>{_e(b.get('phone',''))}</b> · 求职意向：{_e(target)} · 期望薪资：{_e(b.get('salary_min',''))}-{_e(b.get('salary_max',''))}K · 地点：{_e(b.get('city',''))}
      </div>
    </div>
    {summary_html}
    <section>
      <h2>核心亮点</h2>
      <ul>{highlights_html}</ul>
    </section>
    <section>
      <h2>个人优势</h2>
      <ul>{advantages_html}</ul>
    </section>
    <section>
      <h2>核心技能</h2>
      <div>{skills_html}</div>
    </section>
    <section>
      <h2>工作经历（按岗位相关性排序）</h2>
      {exp_html}
    </section>
    <section>
      <h2>项目经历（按岗位相关性排序）</h2>
      {proj_html}
    </section>
    <section>
      <h2>教育背景</h2>
      <ul class="edu">{edu_html}</ul>
    </section>
    <section>
      <h2>证书</h2>
      <div class="cert">{cert_html}</div>
    </section>
    <div class="footer">— 本简历由「智能求职助手」按岗位定制生成 · 所有内容均来自本人真实经历 —</div>
  </div>
</body></html>"""


async def export_image(custom: dict, job_id: str = "0") -> str:
    """渲染并保存图片，返回相对访问路径（如 /exports/resume_1.png）。"""
    from playwright.async_api import async_playwright
    from scraper import _launch_chromium

    os.makedirs(EXPORT_DIR, exist_ok=True)
    filename = f"resume_{job_id}.png"
    out_path = os.path.join(EXPORT_DIR, filename)
    page_html = build_html(custom)

    async with async_playwright() as pw:
        browser = await _launch_chromium(pw, headless=True)
        context = await browser.new_context(
            viewport={"width": 750, "height": 1200},
            device_scale_factor=2,
        )
        page = await context.new_page()
        # 用 data URL 加载内联 HTML，避免文件路径/编码问题
        import base64
        data_url = "data:text/html;base64," + base64.b64encode(
            page_html.encode("utf-8")
        ).decode("ascii")
        await page.goto(data_url, wait_until="load")
        await page.wait_for_timeout(400)
        await page.screenshot(path=out_path, full_page=True)
        await browser.close()

    return f"/exports/{filename}"
