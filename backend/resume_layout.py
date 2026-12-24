# -*- coding: utf-8 -*-
"""简历文本排版清洗与结构化解析。

解决两类常见问题：
1. PDF / OCR 提取按版式自动换行，导致一个条目被拆成多行，导出时被当成多个段落；
2. 定制简历不应出现期望城市、期望薪资等求职意向字段。
"""

import copy
import re

# ==================== 过滤：城市 / 期望薪酬 ====================
_CITY_SALARY_KEY_RE = re.compile(
    r"期望(?:薪资|薪酬|工资|待遇|月薪|年薪|收入|工作城市|工作地点|城市|地点)"
    r"|薪资(?:要求|期望|范围|标准)"
    r"|薪酬(?:要求|期望|范围)"
    r"|意向(?:城市|地点|工作城市|工作地点|薪资|薪酬)"
    r"|工作(?:城市|地点)"
    r"|求职(?:城市|地点)"
    r"|待遇要求"
)
_CITY_SALARY_VALUE_RE = re.compile(
    r"(?:" + _CITY_SALARY_KEY_RE.pattern + r")\s*[:：]?\s*[^|｜;；\n]*"
)


def strip_city_salary(text: str) -> str:
    """删除期望城市、期望薪酬及其取值，保留同一行的其他字段。"""
    if not text:
        return ""
    out = []
    for line in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("|") and _CITY_SALARY_KEY_RE.search(s):
            continue
        s = _CITY_SALARY_VALUE_RE.sub("", s)
        s = re.sub(r"\s*[|｜]\s*(?=[|｜])", "", s)
        s = re.sub(r"^[|｜]\s*|\s*[|｜]$", "", s)
        s = re.sub(r"[|｜]\s*$", "", s)
        s = re.sub(r"\s{2,}", " ", s).strip()
        if s and not re.fullmatch(r"[|｜\s\-:：]+", s):
            out.append(s)
    return "\n".join(out)


# ==================== 合并：PDF / OCR 软换行 ====================
_SECTION_TITLES = {
    "基本信息", "个人信息", "个人概况", "求职意向", "个人优势", "核心优势", "自我评价",
    "优势", "个人简介", "工作经历", "工作经验", "职业经历", "履历", "项目经历",
    "项目经验", "项目", "教育经历", "教育背景", "学历", "资格证书", "证书",
    "资质证书", "专业技能", "技能", "技能关键词", "技能标签", "核心技能",
    "培训经历", "荣誉奖项", "其他信息", "其他",
}
_ITEM_START_RE = re.compile(
    r"^(?:#{1,4}\s|[一二三四五六七八九十]+、|\d{1,2}\s*[、.．)）]|[(（]\d{1,2}[)）]|[①②③④⑤⑥⑦⑧⑨⑩]|[•▪●*\-·])"
)
_TIME_PART = r"(?:19|20)\d{2}(?:[.\-/年]\d{1,2})?"
_TIME_RANGE_RE = re.compile(
    _TIME_PART + r"\s*(?:-|~|至|—|－)\s*(?:" + _TIME_PART + r"|至今)"
)
_TIME_TAIL_RE = re.compile(
    _TIME_PART + r"\s*(?:-|~|至|—|－)\s*(?:" + _TIME_PART + r"|至今)\s*$"
)
_EXP_LINE_RE = re.compile(
    r"^(.{2,40}?)\s+((?:[\u4e00-\u9fa5A-Za-z/]{2,24}"
    r"(?:总监|经理|主管|负责人|专员|专家|工程师|HRD|HRBP|总裁|总经理|主导人|助理|设计师|顾问)))"
    r"\s+(" + _TIME_PART + r"(?:\s*(?:-|~|至|—|－)\s*(?:" + _TIME_PART + r"|至今))?[^\s]{0,6})$"
)
_PROJ_HEAD_RE = re.compile(
    r"^(.{2,45}?)\s+(.{2,30}?)\s+(" + _TIME_PART
    + r"(?:\s*(?:-|~|至|—|－)\s*(?:" + _TIME_PART + r"|至今))?[^\s]{0,6})$"
)
_END_PUNCT_RE = re.compile(r"[，,、；;。！!？?：:）)]$")
_ACTION_START_RE = re.compile(
    r"^(?:负责|主导|建立|制定|组织|编制|推进|优化|统筹|完成|实施|协助|参与|审核|管理|"
    r"协调|推动|引入|开展|监督|分析|维护|搭建|设计|执行|跟进|落实|统计|汇总|完善|"
    r"深化|强化|依据|全面|根据|通过|独立|配合|指导|主导|主导人|业绩|项目)"
)


def _is_new_line(line: str, prev: str) -> bool:
    """判断当前物理行是否应作为新条目，而非上一行的续行。"""
    s = line.strip()
    if not s:
        return True
    if _ITEM_START_RE.match(s):
        return True
    if s.rstrip("：:") in _SECTION_TITLES:
        return True
    if len(s) <= 18 and re.search(r"[：:]$", s):
        return True
    if re.match(r"^\|[\s\-:|]+\|$", s):
        return True
    if _EXP_LINE_RE.match(s) or _PROJ_HEAD_RE.match(s):
        return True
    if prev and re.search(r"1[3-9]\d{9}$", prev) and re.match(r"^\d+\s*年", s):
        return True
    if prev:
        if _EXP_LINE_RE.match(prev) or _PROJ_HEAD_RE.match(prev):
            return True
        if len(prev) <= 14 and not re.search(r"[，,、。；;：:]", prev):
            return True
        if re.search(r"[：:]$", prev) and len(prev) <= 22:
            return True
        if _END_PUNCT_RE.search(prev):
            return True
        if len(prev) <= 60 and _TIME_TAIL_RE.search(prev):
            return True
    if len(s) <= 60 and _TIME_RANGE_RE.search(s) and not _END_PUNCT_RE.search(s):
        return True
    if prev and len(prev) >= 18 and _ACTION_START_RE.match(s):
        return True
    return False


def reflow_lines(text: str) -> str:
    """把版式自动换行合并回同一个条目，避免每行被渲染成一个独立段落。"""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for line in raw:
        s = line.strip()
        if not s:
            if out and out[-1] != "":
                out.append("")
            continue
        if s.startswith("|") and s.endswith("|"):
            out.append(s)
            continue
        if out and out[-1] != "" and not _is_new_line(s, out[-1]):
            prev = out[-1]
            joiner = " " if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s) else ""
            out[-1] = prev + joiner + s
        else:
            out.append(s)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def clean_resume_text(text: str) -> str:
    """简历文本进入匹配与定制前的统一清洗：先去城市/薪酬，再合并断行。"""
    return reflow_lines(strip_city_salary(text))


_JD_NEWLINE_RE = re.compile(
    r"^\s*(?:[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十\d]+[)）]"
    r"|\d{1,2}\s*[、.．)）]|[•·\-*]|[①②③④⑤⑥⑦⑧⑨⑩])"
)
_JD_TITLE_RE = re.compile(
    r"^\s*(?:岗位简介|岗位职责|任职要求|职位要求|必备要求|优先加分项|加分项|职位详情|"
    r"公司介绍|公司简介|薪酬福利|薪资福利|一、薪酬与福利|工作时间|基础保障|团队活动|人才成长)"
)
_JD_END_RE = re.compile(r"[。；;：:！!？?）)]$")


def reflow_jd(text: str) -> str:
    """合并 JD（PDF/截图 OCR）造成的硬换行，保留章节与编号条目边界。"""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for line in raw:
        s = line.strip()
        if not s or set(s) <= set("*=-_ "):
            if out and out[-1] != "":
                out.append("")
            continue
        new_item = bool(_JD_NEWLINE_RE.match(s) or _JD_TITLE_RE.match(s))
        if out and out[-1] != "" and not new_item and not _JD_END_RE.search(out[-1]):
            prev = out[-1]
            joiner = " " if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s) else ""
            out[-1] = prev + joiner + s
        else:
            out.append(s)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


# ==================== 结构化解析 ====================
SECTION_ALIASES = {
    "header": ("基本信息", "个人信息", "个人概况"),
    "advantages": ("个人优势", "核心优势", "自我评价", "优势", "个人简介"),
    "experiences": ("工作经历", "工作经验", "职业经历", "履历"),
    "projects": ("项目经历", "项目经验", "项目"),
    "education": ("教育经历", "教育背景", "学历"),
    "certificates": ("资格证书", "证书", "资质证书", "认证"),
    "skills": ("专业技能", "技能", "技能关键词", "技能标签", "核心技能"),
}
_SECTION_NAME_MAP = {name: key for key, names in SECTION_ALIASES.items() for name in names}

_EDU_LINE_RE = re.compile(
    r"^([\u4e00-\u9fa5A-Za-z()（）]{2,30}?)\s+"
    r"(?:(博士|硕士|本科|大专|专科|MBA|学士)\s+)?"
    r"(.{2,40}?)\s+(" + _TIME_RANGE_RE.pattern + r")$"
)
_NUM_PREFIX_RE = re.compile(r"^(?:\d{1,2}\s*[、.．)）]|[①②③④⑤⑥⑦⑧⑨⑩]|[•▪●*\-·])\s*")


def _strip_num(s: str) -> str:
    return _NUM_PREFIX_RE.sub("", s).strip()


def _split_sections(lines: list[str]) -> dict:
    """按章节标题把清洗后的行归入各区；未识别章节保留在末尾。"""
    sections: dict[str, list[str]] = {}
    cur = "header"
    for line in lines:
        s = line.strip()
        if not s:
            continue
        key = _SECTION_NAME_MAP.get(s.rstrip("：:"))
        if key:
            cur = key
            sections.setdefault(cur, [])
            continue
        sections.setdefault(cur, []).append(s)
    return sections


def _parse_experiences(lines: list[str]) -> list[dict]:
    blocks, cur = [], None
    for line in lines:
        m = _EXP_LINE_RE.match(line)
        if m:
            if cur:
                blocks.append(cur)
            cur = {"company": m.group(1).strip(), "title": m.group(2).strip(),
                   "period": m.group(3).strip(), "bullets": []}
        elif cur is not None:
            cur["bullets"].append(line)
        else:
            cur = {"company": "", "title": "", "period": "", "bullets": [line]}
    if cur:
        blocks.append(cur)
    return [b for b in blocks if b["bullets"] or b["company"]]


def _parse_projects(lines: list[str]) -> list[dict]:
    blocks, cur = [], None
    for line in lines:
        m = _PROJ_HEAD_RE.match(line)
        if m and not _END_PUNCT_RE.search(line) and "：" not in line[:12]:
            if cur:
                blocks.append(cur)
            cur = {"name": m.group(1).strip(), "role": m.group(2).strip(),
                   "period": m.group(3).strip(), "bullets": []}
        elif cur is not None:
            cur["bullets"].append(line)
        else:
            cur = {"name": "", "role": "", "period": "", "bullets": [line]}
    if cur:
        blocks.append(cur)
    return [b for b in blocks if b["bullets"] or b["name"]]


def _parse_education(lines: list[str]) -> list[dict]:
    out = []
    for line in lines:
        m = _EDU_LINE_RE.match(line)
        if m:
            out.append({"school": (m.group(1) or "").strip(),
                        "degree": (m.group(2) or "").strip(),
                        "major": (m.group(3) or "").strip(),
                        "period": (m.group(4) or "").strip()})
        else:
            out.append({"school": line, "degree": "", "major": "", "period": ""})
    return out


def _parse_skills(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        for s in re.split(r"[|｜·、,，;；\t]+", line):
            s = _strip_num(s).strip()
            if s and s not in out:
                out.append(s)
    return out


def parse_structured_resume(text: str) -> dict:
    """把原始简历解析成排版清晰的结构，保留全部真实内容（城市/期望薪酬除外）。"""
    cleaned = clean_resume_text(text)
    sections = _split_sections(cleaned.splitlines())

    header_parts = []
    for line in sections.get("header", []):
        for seg in re.split(r"[|｜]", line):
            seg = seg.strip()
            if seg and seg not in header_parts:
                header_parts.append(seg)
    header = " | ".join(header_parts)

    advantages = [_strip_num(l) for l in sections.get("advantages", []) if _strip_num(l)]
    experiences = _parse_experiences(sections.get("experiences", []))
    projects = _parse_projects(sections.get("projects", []))
    education = _parse_education(sections.get("education", []))
    certificates = [_strip_num(l) for l in sections.get("certificates", []) if _strip_num(l)]
    skills = _parse_skills(sections.get("skills", []))

    if not experiences and not projects:
        experiences = _parse_experiences(cleaned.splitlines())
        if len(experiences) <= 1:
            experiences = [{"company": "原始简历内容", "title": "经历摘录", "period": "",
                            "bullets": [l for l in cleaned.splitlines() if l]}]

    return {
        "header": header,
        "advantages": advantages,
        "skills": skills,
        "experiences": experiences,
        "projects": projects,
        "education": education,
        "certificates": certificates,
        "cleaned_text": cleaned,
    }


def clean_tailored(d: dict) -> dict:
    """对已生成的定制简历做防御性清洗（兼容旧案卷数据）。"""
    out = copy.deepcopy(d or {})
    for k in ("target_title", "summary", "header"):
        if out.get(k):
            out[k] = strip_city_salary(reflow_lines(out[k]))
    if out.get("header"):
        out["header"] = re.sub(r"(1[3-9]\d{9})\s+(?=\d+\s*年)", r"\1 | ", out["header"])
    for k in ("advantages", "skills", "certificates", "change_notes"):
        if isinstance(out.get(k), list):
            out[k] = [strip_city_salary(reflow_lines(x)) for x in out[k]
                      if strip_city_salary(str(x)).strip()]
    for k in ("experiences", "projects"):
        if isinstance(out.get(k), list):
            for item in out[k]:
                if not isinstance(item, dict):
                    continue
                for f in ("company", "title", "period", "name", "role", "desc"):
                    if item.get(f):
                        item[f] = strip_city_salary(reflow_lines(item[f]))
                if isinstance(item.get("bullets"), list):
                    merged = []
                    for b in item["bullets"]:
                        b = strip_city_salary(reflow_lines(b)).strip()
                        if not b:
                            continue
                        is_subhead = ((len(b) <= 20 and re.search(r"[：:]$", b))
                                      or (len(b) <= 10 and not re.search(r"[，,、。；;：:！!？?]", b)))
                        if (merged and len(merged[-1]) >= 20 and not _END_PUNCT_RE.search(merged[-1])
                                and not _ITEM_START_RE.match(b) and not _ACTION_START_RE.match(b)
                                and not is_subhead and "|" not in b
                                and not _SECTION_NAME_MAP.get(b.rstrip("：:"))
                                and 4 <= len(b) < 60 and not _EXP_LINE_RE.match(b)
                                and not _PROJ_HEAD_RE.match(b)):
                            merged[-1] = merged[-1] + b
                        else:
                            merged.append(b)
                    item["bullets"] = merged
    if isinstance(out.get("education"), list):
        for e in out["education"]:
            if isinstance(e, dict):
                for f in ("school", "major", "degree", "period"):
                    if e.get(f):
                        e[f] = strip_city_salary(str(e[f]))
    return out
