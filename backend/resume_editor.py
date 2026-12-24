# -*- coding: utf-8 -*-
"""JD 与简历匹配打分 + 针对 JD 要求的简历定向修改。

核心约束：只重组简历中的真实经历与数据，不虚构公司、职位、年限或数字。
"""

import re
import json
import unicodedata

import ai_client
import resume_layout
from interview import SKILL_DICT

LEVELS = [(75, "高匹配"), (55, "中匹配"), (0, "低匹配")]

# 技能同义/近义表述映射：简历未必照抄 JD 原词，按概念命中并给出命中依据
SKILL_ALIASES = {
    "组织发展": ["组织发展", "组织架构", "组织管控", "组织设计", "组织优化", "组织变革",
                 "组织调整", "组织规模", "组织搭建", "组织体系", "部门权责", "权责体系",
                 "岗位定编", "定岗定编", "组织战略规划", "OD"],
    "组织变革": ["组织变革", "组织调整", "组织转型", "架构调整", "事业部拆分", "阿米巴",
                 "利润中心", "流程变革", "收缩文旅", "合并部门"],
    "干部梯队": ["干部梯队", "干部晋升", "人才梯队", "梯队建设", "后备干部", "继任者计划",
                 "关键岗位人才画像", "人才晋升通道", "晋升通道", "人才盘点"],
    "梯队建设": ["梯队建设", "干部梯队", "人才梯队", "干部晋升", "晋升通道", "继任者计划"],
    "COE": ["COE", "专家中心", "三支柱"],
    "SSC": ["SSC", "共享服务中心", "三支柱"],
    "HRBP": ["HRBP", "HR BP", "业务伙伴", "三支柱"],
    "三支柱": ["三支柱", "COE", "SSC", "HRBP", "COE/BP/SSC"],
    "HR数字化": ["HR数字化", "HR 数字化", "eHR", "EHR", "HRIS", "人资信息化", "人事信息化",
                 "人事全流程线上化", "ERP/OA", "人资信息化体系", "数字化运营", "数据化管控"],
    "人才获取": ["人才获取", "核心人才", "寻访", "人才池", "人才供给", "人才画像", "人才地图",
                 "招聘体系", "主导员工招聘", "人员招聘", "团队组建", "批量引进"],
    "股权激励": ["股权激励", "员工持股", "期权", "限制性股票"],
    "全面预算": ["全面预算", "预算管控", "预算管理", "费用预算", "人力成本预算"],
    "用工合规": ["用工合规", "劳动法规", "劳资纠纷", "用工风险", "劳动合同", "劳动仲裁",
                 "仲裁处理", "员工关系风险"],
    "劳动法规": ["劳动法规", "劳动法", "用工合规", "劳资纠纷", "劳动合同"],
    "薪酬绩效": ["薪酬绩效", "薪酬体系", "绩效管理", "绩效考核", "薪酬核算", "提成", "激励机制"],
    "绩效管理": ["绩效管理", "绩效考核", "绩效体系", "绩效指标", "绩效管控", "绩效联动"],
    "人才发展": ["人才发展", "人才培养", "管理层培养", "培训体系", "继任者", "人才盘点", "人才梯队"],
    "人效": ["人效", "投入产出", "人均", "万元工资利润比", "人力成本占比"],
    "数据分析": ["数据分析", "数据看板", "分析报告", "数据汇总", "数据化管控"],
    "组织诊断": ["组织诊断", "组织盘点", "组织评估", "问题诊断", "人资数据分析"],
    "任职资格": ["任职资格", "职级体系", "岗位说明书", "岗位价值评估", "职级晋升"],
    "招聘": ["招聘", "寻访", "人才引进", "人员组建", "人才画像"],
    "培训": ["培训", "人才培养", "课件", "培训计划"],
    "沟通协调": ["沟通协调", "跨部门", "协调解决", "沟通", "协同"],
}

_STOP_WORDS = {
    "负责", "要求", "熟悉", "具备", "优先", "以上", "工作", "能力", "公司", "岗位",
    "根据", "设计", "搭建", "落地", "优化", "推进", "主导", "建立", "统筹", "制定",
    "实施", "参与", "完成", "组织", "以及", "相关", "经验", "管理", "体系", "流程",
    "制度", "方案", "支持", "支撑", "重点", "承担", "持续", "定期", "输出", "保证",
}


def _level(score):
    for th, name in LEVELS:
        if score >= th:
            return name
    return "低匹配"


def _norm(text: str) -> str:
    """归一化：去空白、全角转半角、英文小写，消除「HR 数字化」这类排版差异。"""
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = re.sub(r"\s+", "", s)
    return s.lower()


def _skill_evidence(skill: str, norm_resume: str) -> str:
    """返回简历中命中该技能的具体表述；未命中返回空串。按别名优先级匹配。"""
    aliases = [skill] + [a for a in (SKILL_ALIASES.get(skill) or []) if a != skill]
    for a in dict.fromkeys(aliases):
        na = _norm(a)
        if len(na) >= 2 and na in norm_resume:
            return a
    return ""


def _years(text, pattern):
    m = re.search(pattern, text or "")
    return int(m.group(1)) if m else 0


def _resume_years(text: str) -> int:
    """从简历中读取工作年限，避免把教育经历年份误当成工作年限。"""
    s = str(text or "")
    for pat in (
        r"工作年限\s*[:：]?\s*(\d{1,2})\s*年",
        r"(\d{1,2})\s*年(?:以上)?(?:的)?(?:工作|相关|管理|人力|人力资源)?经验",
        r"(\d{1,2})\s*年以上",
        r"(\d{1,2})\s*年(?:以上)?(?:人力|人力资源|集团|行业)",
    ):
        m = re.search(pat, s)
        if m:
            val = int(m.group(1))
            if 1 <= val <= 50:
                return val
    return 0


def _bigrams(text: str) -> set:
    """中文二元组集合，用于衡量职责条目与简历的表述接近度。"""
    s = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", _norm(text))
    return {s[i:i + 2] for i in range(len(s) - 1)}


_JD_META_RE = re.compile(
    r"K[·\s]|地铁站|招聘者|今日回复|今日活跃|立即沟通|查看全部|职位详情|"
    r"奖金绩效|薪酬结构|工作时间|基础保障|团队活动|有意者|"
    r"\d{1,2}[-~]\d{1,2}\s*年|本科|大专|学历"
)


def _jd_reqs(jd_reflowed: str) -> list[str]:
    """从已合并断行的 JD 中抽取职责/任职要求条目，剔除招聘页头部元信息。"""
    out = []
    for line in jd_reflowed.splitlines():
        s = line.strip()
        if len(s) < 12 or _JD_META_RE.search(s[:40]):
            continue
        m = re.match(r"^(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十]+[)）]|\d{1,2}\s*[、.．)）]|[•·\-*])\s*(.+)$", s)
        item = m.group(1).strip() if m else s
        item = re.sub(r"^(?:岗位简介|岗位职责|任职要求)\s*", "", item)
        # 去掉条目开头的「组织发展：」这类小标题，作用已在关键词中体现
        item = re.sub(r"^[\u4e00-\u9fa5A-Za-z/]{2,12}[：:]\s*", "", item)
        if 12 <= len(item) <= 220:
            out.append(item)
        if len(out) >= 14:
            break
    return out


def match(jd_text: str, jd_info: dict, resume_text: str) -> dict:
    """多维度规则打分：技能覆盖 / 职责关键词 / 经验年限 / 量化成果 / 岗位契合。"""
    jd = resume_layout.reflow_jd(jd_text)
    resume = (resume_text or "").strip()
    if not jd or not resume:
        return {"score": 0, "level": "低匹配", "detail": {"reason": "缺少 JD 或简历内容"}}

    norm_jd, norm_resume = _norm(jd), _norm(resume)
    skills = [s for s in SKILL_DICT if _norm(s) in norm_jd]
    # 也纳入 AI 解析出的具体技能词，剔除「经营意识/逻辑思考」这类软素质
    soft_quality = re.compile(r"意识|思维|理念|操守|逻辑|态度|精神|素养|原则性|保密")
    for s in (jd_info or {}).get("skills", []):
        s = str(s).strip()
        if s and s not in skills and len(s) <= 12 and not soft_quality.search(s):
            skills.append(s)
    skills = skills[:16]
    hit_map = {}
    for s in skills:
        ev = _skill_evidence(s, norm_resume)
        if ev:
            hit_map[s] = ev
    hit_skills = [s for s in skills if s in hit_map]
    miss_skills = [s for s in skills if s not in hit_map]
    skill_rate = len(hit_skills) / len(skills) if skills else 0.5

    # 职责/要求条目命中率（基于合并断行后的完整条目，二元组相似度 + 概念命中）
    reqs = _jd_reqs(jd)
    resume_bigrams = _bigrams(resume)
    req_hits = 0
    for r in reqs:
        rb = _bigrams(r)
        sim = len(rb & resume_bigrams) / len(rb) if rb else 0.0
        concepts = [s for s in SKILL_DICT if _norm(s) in _norm(r)]
        concept_hit = sum(1 for s in concepts if _skill_evidence(s, norm_resume))
        if sim >= 0.35 or (len(concepts) >= 2 and concept_hit / len(concepts) >= 0.5):
            req_hits += 1
    req_rate = req_hits / len(reqs) if reqs else skill_rate

    # 经验年限
    jd_years = _years(jd, r"(\d+)\s*年以上") or _years(jd, r"(\d+)\s*年及以上")
    resume_years = _resume_years(resume)
    year_ok = 1.0 if (not jd_years or resume_years >= jd_years) else (0.5 if resume_years >= jd_years * 0.7 else 0.2)

    # 量化成果
    quant = len(re.findall(r"\d+(?:\.\d+)?\s*(?:%|万|亿|人|家|倍|个|天|小时|元|：\d|:\d)", resume))
    quant_score = min(1.0, quant / 6)

    # 岗位契合
    title = (jd_info or {}).get("title", "")
    title_hit = 1.0 if (title and _norm(title) in norm_resume) else (
        0.7 if title and any(w in norm_resume for w in re.findall(r"[\u4e00-\u9fa5]{2,4}", title)) else 0.4)

    part_skill, part_req, part_year, part_quant, part_title = (
        round(skill_rate * 34, 1), round(req_rate * 26, 1), round(year_ok * 15, 1),
        round(quant_score * 10, 1), round(title_hit * 15, 1)
    )
    score = round(part_skill + part_req + part_year + part_quant + part_title, 1)
    score = max(0, min(100, score))

    suggestions = []
    if miss_skills:
        suggestions.append(f"JD 中的「{'、'.join(miss_skills[:5])}」在简历中未体现，若确有相关经历建议补充说明")
    if quant < 3:
        suggestions.append("简历量化成果偏少，建议补充效率提升、成本下降、人数/规模等数据")
    if jd_years and resume_years < jd_years:
        suggestions.append(f"JD 要求 {jd_years} 年以上经验，简历中需突出更长的相关管理年限")
    if not suggestions:
        suggestions.append("整体契合度较好，建议按 JD 职责顺序调整经历重点与技能排序")

    return {
        "score": score,
        "level": _level(score),
        "detail": {
            "hit_skills": hit_skills, "miss_skills": miss_skills,
            "hit_evidence": hit_map,
            "skill_rate": round(skill_rate * 100), "req_rate": round(req_rate * 100),
            "jd_years": jd_years, "resume_years": resume_years, "quant": quant,
            "breakdown": {"技能": part_skill, "职责": part_req, "年限": part_year,
                          "量化": part_quant, "岗位": part_title},
            "suggestions": suggestions,
        },
    }


TAILOR_PROMPT = """你是资深简历顾问。请依据【目标岗位 JD】对【原始简历】做定向优化。

硬性要求：
1. 只能使用原始简历中真实存在的公司、职位、时间、项目、数据与事实，严禁虚构任何经历、数字、证书或技能；
2. 不要重写整份简历，只输出针对 JD 的定向优化建议，总长度控制在 900 字以内；
3. 禁止输出期望城市、期望薪资、薪酬要求、工作地点等求职意向字段；
4. line_rewrites 中 replace 只替换 find 对应的片段，必须保留同条内的全部数据、百分比与结果，不要把长句压缩成短句；
5. 输出严格 JSON，不要任何额外文字，结构如下：
{
  "target_title": "目标岗位名称",
  "summary": "3句针对该JD的求职概述，只用真实信息",
  "advantages": ["与JD最相关的3-5条核心优势"],
  "skills": ["按JD相关度排序的技能标签，不超过12个"],
  "change_notes": ["针对JD做了哪些具体调整，2-4条"],
  "line_rewrites": [{"find":"原文中确实存在的短片段(不少于6字)","replace":"按JD重点改写后的条目，保留原数据"}]
}
line_rewrites 最多 6 条，每条必须对应原文真实片段，只调整措辞与重点顺序，不新增事实与数字。

【目标岗位 JD】
{jd}

【JD 结构化信息】
{jd_info}

【原始简历】
{resume}
"""


def _parse_json(text):
    if not text:
        return None
    text = text.strip()
    if "```" in text:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if m:
            text = m.group(1).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(text[a:b + 1])
    except Exception:
        return None


def _clean_str(s) -> str:
    return resume_layout.strip_city_salary(str(s or "").strip())


def _apply_rewrites(lines: list, rewrites: list, applied: set) -> list:
    """按子串定向改写，保留同条内的其他数据与数字。"""
    out = []
    for line in lines:
        hit, find = None, ""
        for i, rw in enumerate(rewrites):
            if i in applied:
                continue
            f = str(rw.get("find") or "").strip()
            if len(f) >= 5 and f in line:
                hit, find = i, f
                break
        if hit is None:
            out.append(line)
            continue
        applied.add(hit)
        rep = _clean_str(rewrites[hit].get("replace"))
        if not rep:
            out.append(line)
        elif line.strip() == find:
            out.append(rep)
        else:
            out.append(line.replace(find, rep, 1))
    return out


def _rule_tailored(jd_text, jd_info, resume_text, match_result, ai_error=None):
    """AI 不可用时的规则兜底：保留原文事实，按 JD 关键词提取优势与技能排序。"""
    base = resume_layout.parse_structured_resume(resume_text)
    skills = [s for s in SKILL_DICT if s in jd_text and s in resume_text]
    advantages = base["advantages"] or [f"具备 JD 要求的「{s}」相关经验" for s in skills[:4]]
    if not advantages:
        advantages = ["已按 JD 要求整理简历，请核对并补充量化成果"]
    if ai_error:
        note = f"AI 定向修改未成功（{str(ai_error)[:90]}），已保留原始简历内容并按 JD 关键词提取优势；可点「重新修改」重试或检查模型设置"
    else:
        note = "未启用 AI，已保留原始简历内容并按 JD 关键词提取优势；开启 AI 后可获得逐条改写版本"
    return {
        "target_title": (jd_info or {}).get("title", ""),
        "header": base["header"],
        "summary": "依据目标岗位 JD 从原始简历整理，保留全部真实经历与数据。",
        "advantages": advantages,
        "skills": skills or base["skills"] or [s for s in SKILL_DICT if s in resume_text][:10],
        "experiences": base["experiences"],
        "projects": base["projects"],
        "education": base["education"],
        "certificates": base["certificates"],
        "change_notes": [note],
    }


def normalize(tailored: dict, jd_info: dict, resume_text: str) -> dict:
    """补齐字段、清洗结构，保证渲染稳定。"""
    d = tailored if isinstance(tailored, dict) else {}
    out = {
        "target_title": _clean_str(d.get("target_title") or (jd_info or {}).get("title") or ""),
        "header": _clean_str(d.get("header") or ""),
        "summary": _clean_str(d.get("summary") or ""),
        "advantages": [_clean_str(x) for x in (d.get("advantages") or []) if _clean_str(x)],
        "skills": [_clean_str(x) for x in (d.get("skills") or []) if _clean_str(x)],
        "experiences": [], "projects": [], "education": [],
        "certificates": [_clean_str(x) for x in (d.get("certificates") or []) if _clean_str(x)],
        "change_notes": [str(x) for x in (d.get("change_notes") or []) if str(x).strip()],
    }
    for e in (d.get("experiences") or []):
        if not isinstance(e, dict):
            continue
        out["experiences"].append({
            "company": _clean_str(e.get("company")), "title": _clean_str(e.get("title")),
            "period": _clean_str(e.get("period")),
            "bullets": [_clean_str(b) for b in (e.get("bullets") or []) if _clean_str(b)],
        })
    for p in (d.get("projects") or []):
        if not isinstance(p, dict):
            continue
        bullets = [_clean_str(b) for b in (p.get("bullets") or []) if _clean_str(b)]
        desc = _clean_str(p.get("desc"))
        if not bullets and desc:
            bullets = [desc]
        out["projects"].append({
            "name": _clean_str(p.get("name")), "role": _clean_str(p.get("role")),
            "period": _clean_str(p.get("period")), "desc": desc, "bullets": bullets,
        })
    for e in (d.get("education") or []):
        if not isinstance(e, dict):
            continue
        out["education"].append({
            "school": _clean_str(e.get("school")), "major": _clean_str(e.get("major")),
            "degree": _clean_str(e.get("degree")), "period": _clean_str(e.get("period")),
        })
    if not out["experiences"] and resume_text:
        out["experiences"] = [{"company": "原始简历", "title": "经历摘录", "period": "",
                               "bullets": [l.strip() for l in resume_text.splitlines() if l.strip()][:30]}]
    return out


def _merge_resume(ai_data: dict, resume_text: str) -> dict:
    """把 AI 定向建议合并到完整原始简历：全文保留，仅按 line_rewrites 定向改写片段。"""
    base = resume_layout.parse_structured_resume(resume_text)
    data = dict(ai_data)
    rewrites = [r for r in (ai_data.get("line_rewrites") or [])
                if isinstance(r, dict) and len(str(r.get("find") or "").strip()) >= 5
                and str(r.get("replace") or "").strip()]
    applied = set()
    for key in ("advantages", "certificates"):
        base[key] = _apply_rewrites(base[key], rewrites, applied)
    for group in ("experiences", "projects"):
        for item in base[group]:
            item["bullets"] = _apply_rewrites(item.get("bullets") or [], rewrites, applied)
            if item.get("desc"):
                item["desc"] = _apply_rewrites([item["desc"]], rewrites, applied)[0]
    ai_adv = [_clean_str(x) for x in (ai_data.get("advantages") or []) if _clean_str(x)]
    merged_adv = []
    for a in ai_adv + base["advantages"]:
        if a and a not in merged_adv and len(merged_adv) < 8:
            merged_adv.append(a)
    data["advantages"] = merged_adv or base["advantages"]
    ai_skills = [_clean_str(x) for x in (ai_data.get("skills") or []) if _clean_str(x)]
    data["skills"] = ai_skills[:12] or base["skills"][:12]
    data["header"] = base["header"]
    data["experiences"] = base["experiences"]
    data["projects"] = base["projects"]
    data["education"] = base["education"]
    data["certificates"] = base["certificates"]
    data["summary"] = _clean_str(ai_data.get("summary"))
    data["target_title"] = _clean_str(ai_data.get("target_title"))
    data.pop("line_rewrites", None)
    notes = [str(n) for n in (data.get("change_notes") or []) if str(n).strip()]
    notes.append(f"已按 JD 重点定向改写 {len(applied)} 处表述，保留原始经历与数据")
    data["change_notes"] = notes
    return data


def tailor(jd_text, jd_info, resume_text, match_result, use_ai=True) -> dict:
    """针对 JD 修改简历，返回 {tailored, markdown, used_ai, ai_error}。"""
    cleaned = resume_layout.clean_resume_text(resume_text)
    data = None
    used_ai = False
    ai_error = None
    if use_ai:
        try:
            cfg = ai_client.load_config()
            cfg = dict(cfg)
            cfg["num_predict"] = 1000
            cfg["num_ctx"] = 8192
            cfg["json_mode"] = True
            prompt = (TAILOR_PROMPT
                      .replace("{jd}", resume_layout.reflow_jd(jd_text)[:3500])
                      .replace("{jd_info}", json.dumps(jd_info or {}, ensure_ascii=False))
                      .replace("{resume}", cleaned[:5500]))
            prompt += "\n\n再次强调：只输出上述结构的 JSON 对象，禁止输出 Markdown 简历或任何解释文字。"
            reply = ai_client.chat([{"role": "user", "content": prompt}], cfg)
            data = _parse_json(reply)
            if data:
                used_ai = True
                data = _merge_resume(data, cleaned)
            else:
                ai_error = "模型未返回合法 JSON"
        except Exception as e:
            ai_error = f"{type(e).__name__}: {str(e)[:80]}"
    if not data:
        data = _rule_tailored(jd_text, jd_info, cleaned, match_result, ai_error)
    tailored = normalize(data, jd_info, cleaned)
    return {"tailored": tailored, "markdown": to_markdown(tailored), "used_ai": used_ai, "ai_error": ai_error}


def to_markdown(d: dict) -> str:
    lines = []
    if d.get("target_title"):
        lines.append(f"# 定制简历 · {d['target_title']}\n")
    if d.get("header"):
        lines.append(d["header"] + "\n")
    if d.get("summary"):
        lines.append("## 求职概述\n" + d["summary"] + "\n")
    if d.get("advantages"):
        lines.append("## 核心优势\n" + "\n".join(f"- {a}" for a in d["advantages"]) + "\n")
    if d.get("skills"):
        lines.append("## 技能关键词\n" + " · ".join(d["skills"]) + "\n")
    if d.get("experiences"):
        lines.append("## 工作经历\n")
        for e in d["experiences"]:
            lines.append(f"### {e.get('title','')} | {e.get('company','')} {e.get('period','')}")
            for b in e.get("bullets", []):
                lines.append(f"- {b}")
            lines.append("")
    if d.get("projects"):
        lines.append("## 项目经历\n")
        for p in d["projects"]:
            lines.append(f"### {p.get('name','')}（{p.get('role','')} {p.get('period','')}）")
            for b in (p.get("bullets") or ([p["desc"]] if p.get("desc") else [])):
                lines.append(f"- {b}")
            lines.append("")
    if d.get("education"):
        lines.append("## 教育背景\n")
        for e in d["education"]:
            lines.append(f"- {e.get('school','')} {e.get('degree','')} {e.get('major','')} {e.get('period','')}")
        lines.append("")
    if d.get("certificates"):
        lines.append("## 证书\n" + "\n".join(f"- {c}" for c in d["certificates"]) + "\n")
    return "\n".join(lines)
