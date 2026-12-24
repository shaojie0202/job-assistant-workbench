# -*- coding: utf-8 -*-
"""简历定制模块：按 JD 关键词重组母版措辞，生成岗位定制版。

原则：只重组侧重与措辞，不虚构经历/数据。
v1 用本地规则（关键词加权 + 高亮匹配亮点），可无缝替换为 AI 生成。
"""

from profile import BASIC, HIGHLIGHTS, EXPERIENCES, EDUCATION, CERTIFICATES, SKILLS, ADVANTAGES, PROJECTS

README = """# 定制简历生成说明
- 依据岗位 JD 的关键词，从母版素材中挑选最相关的内容重新排序与侧重
- 所有经历与数据均来自母版，未虚构
"""


def build_custom_resume(job: dict, match: dict) -> dict:
    """生成定制简历：求职信/匹配亮点 + 定制版正文。"""
    title = job.get("title", "")
    jd = job.get("jd", "") or ""
    hits = match.get("recommend_hits", [])

    # 1. 打招呼语
    greeting = _build_greeting(job, hits)

    # 2. 匹配亮点（按 JD 命中排序）
    highlight_picks = _pick_highlights(jd, hits)

    # 3. 相关经历重排
    exp_picks = _pick_experiences(jd, hits)

    # 4. 技能标签（命中优先）
    skill_picks = hits[:10] if hits else SKILLS[:10]

    # 5. 项目经历（按 JD 命中排序）
    project_picks = _pick_projects(jd, hits)

    return {
        "target_title": title,
        "greeting": greeting,
        "highlights": highlight_picks,
        "advantages": _pick_advantages(hits),
        "experiences": exp_picks,
        "projects": project_picks,
        "skills": skill_picks,
        "basic": BASIC,
        "education": EDUCATION,
        "certificates": CERTIFICATES,
    }


def _pick_advantages(hits):
    kw = set(hits)
    def rel(a):
        return sum(1 for k in kw if k in a)
    return sorted(ADVANTAGES, key=rel, reverse=True)


def _pick_projects(jd, hits):
    kw = set(hits) | set(w for w in kw_split(jd))
    def rel(p):
        return sum(1 for k in kw if k in p["highlight"]) + sum(1 for t in p["tags"] if t in kw)
    return sorted(PROJECTS, key=rel, reverse=True)


def _build_greeting(job, hits):
    title = job.get("title", "")
    company = job.get("company", "")
    hs = "、".join(hits[:3]) if hits else "人力资源全模块"
    return (
        f"您好，看到贵司「{title}」岗位，我从事集团人力管理20年，"
        f"尤其在{hs}方面有实操落地经验；曾主导HR数字化转型，"
        f"实现薪酬核算错误率降为0、核算周期由7-8天缩短至半天。"
        f"期待与{company or '贵司'}进一步沟通。"
    )


def _pick_highlights(jd, hits):
    # 亮点与 JD 关键词的简单相关性排序
    kw = set(hits)
    def rel(h):
        return sum(1 for k in kw if k in h)
    return sorted(HIGHLIGHTS, key=rel, reverse=True)[:4]


def _pick_experiences(jd, hits):
    kw = set(hits) | set([w for w in kw_split(jd)])
    def rel(e):
        return sum(1 for t in e["tags"] if t in kw)
    return sorted(EXPERIENCES, key=rel, reverse=True)


def kw_split(text):
    # 粗粒度中文分词：按常见标点切分，供相关性排序用
    import re
    return [w for w in re.split(r"[，。、；：,.\s/]+", text or "") if len(w) >= 2]


def to_markdown(custom: dict) -> str:
    """把定制简历渲染成可读 Markdown。"""
    b = custom["basic"]
    lines = [
        f"# {b['name']} — 应聘 {custom['target_title']}",
        f"{b['gender']}｜{b['age']}岁｜{b['years']}年经验｜{b['degree']}｜{b['phone']}",
        "",
        "## 匹配亮点（针对本岗位）",
    ]
    for h in custom["highlights"]:
        lines.append(f"- {h}")
    lines += ["", "## 核心技能"]
    lines.append(" · ".join(custom["skills"]))
    if custom.get("advantages"):
        lines += ["", "## 个人优势"]
        for a in custom["advantages"]:
            lines.append(f"- {a}")
    lines += ["", "## 工作经历（按相关性排序）"]
    for e in custom["experiences"]:
        lines.append(f"**{e['company']} · {e['title']}（{e['period']}）**")
        for b in e.get("bullets", []):
            lines.append(f"  - {b}")
    if custom.get("projects"):
        lines += ["", "## 项目经历（按相关性排序）"]
        for p in custom["projects"]:
            lines.append(f"**{p['name']} · {p['role']}（{p['period']}）**")
            lines.append(f"  {p['highlight']}")
    lines += ["", "## 教育背景"]
    for e in custom["education"]:
        lines.append(f"- {e['school']} · {e['degree']} · {e['major']}（{e['period']}）")
    lines += ["", "## 证书"]
    lines.append(" · ".join(custom["certificates"]))
    lines += ["", "## 打招呼语", custom["greeting"]]
    return "\n".join(lines)
