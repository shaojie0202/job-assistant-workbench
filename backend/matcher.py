# -*- coding: utf-8 -*-
"""匹配引擎：JD × 简历画像 → 0-100 匹配分 + 维度拆解。

v1 采用本地规则打分（零成本、可离线、可解释），AI 仅用于后续定制措辞。
"""

import re
from profile import SKILLS, INDUSTRIES, BASIC, EXPERIENCES

# 维度权重（总分 100）
WEIGHTS = {
    "技能匹配": 40,
    "经验年限": 20,
    "行业相关": 15,
    "薪资契合": 15,
    "地点契合": 10,
}

# 岗位级别关键词
SENIOR_KEYWORDS = ["总监", "负责人", "VP", "HRD", "总经理", "head", "director", "高级经理"]


def _salary_num(text: str):
    """从文本中提取薪资数字（K/万），返回 (min, max) 或 None。"""
    if not text:
        return None
    t = text.replace(" ", "")
    nums = re.findall(r"(\d+(?:\.\d+)?)\s*[-~—至]\s*(\d+(?:\.\d+)?)\s*[kK万]?", t)
    if not nums:
        nums2 = re.findall(r"(\d+(?:\.\d+)?)\s*[kK万]", t)
        if nums2:
            v = float(nums2[0])
            return (v, v)
        return None
    a, b = float(nums[0][0]), float(nums[0][1])
    if "万" in t:
        a, b = a * 10, b * 10
    return (a, b)


def _years_required(jd: str):
    m = re.search(r"(\d+)\s*年", jd or "")
    return int(m.group(1)) if m else None


def match(job: dict) -> dict:
    """对单个岗位打分。job 需含 title/company/jd/salary/city 等字段。"""
    title = job.get("title", "") or ""
    jd = job.get("jd", "") or ""
    salary = job.get("salary", "") or ""
    city = job.get("city", "") or ""

    full_text = f"{title} {jd}"
    detail = {}

    # 1. 技能匹配：统计命中技能标签
    hits = [s for s in SKILLS if s.lower() in full_text.lower()]
    skill_score = min(len(hits) / 8, 1.0) * WEIGHTS["技能匹配"]
    detail["技能匹配"] = {
        "score": round(skill_score, 1),
        "max": WEIGHTS["技能匹配"],
        "hits": hits[:12],
        "note": f"命中 {len(hits)} 个技能标签",
    }

    # 2. 经验年限：用户 20 年，岗位要求越低越容易满足；高职级岗位加分
    req = _years_required(jd)
    if req is None:
        exp_score = WEIGHTS["经验年限"] * 0.7
        exp_note = "JD 未明确年限要求"
    elif BASIC["years"] >= req:
        exp_score = WEIGHTS["经验年限"]
        exp_note = f"要求 {req} 年，用户 {BASIC['years']} 年，满足"
    else:
        exp_score = WEIGHTS["经验年限"] * 0.3
        exp_note = f"要求 {req} 年，用户 {BASIC['years']} 年，偏低"
    if any(k.lower() in title.lower() for k in SENIOR_KEYWORDS):
        exp_score += 0  # 高职级与本画像吻合，不额外加分也不扣
    detail["经验年限"] = {"score": round(exp_score, 1), "max": WEIGHTS["经验年限"], "note": exp_note}

    # 3. 行业相关
    ind_hits = [i for i in INDUSTRIES if i in full_text]
    ind_score = min(len(ind_hits) / 2, 1.0) * WEIGHTS["行业相关"]
    detail["行业相关"] = {
        "score": round(ind_score, 1),
        "max": WEIGHTS["行业相关"],
        "hits": ind_hits,
        "note": f"命中 {len(ind_hits)} 个行业标签",
    }

    # 4. 薪资契合：区间重叠度
    sr = _salary_num(salary) or _salary_num(jd)
    if sr is None:
        sal_score = WEIGHTS["薪资契合"] * 0.6
        sal_note = "未标明薪资"
    else:
        lo, hi = sr
        my_lo, my_hi = BASIC["salary_min"], BASIC["salary_max"]
        if hi >= my_lo and lo <= my_hi:
            sal_score = WEIGHTS["薪资契合"]
            sal_note = f"岗位 {lo}-{hi}K 与期望 {my_lo}-{my_hi}K 有重叠"
        elif lo > my_hi:
            sal_score = WEIGHTS["薪资契合"] * 0.8
            sal_note = f"岗位 {lo}-{hi}K 高于期望上限"
        else:
            sal_score = WEIGHTS["薪资契合"] * 0.4
            sal_note = f"岗位 {lo}-{hi}K 低于期望"
    detail["薪资契合"] = {"score": round(sal_score, 1), "max": WEIGHTS["薪资契合"], "note": sal_note}

    # 5. 地点契合：用户不限城市，统一满分
    detail["地点契合"] = {
        "score": WEIGHTS["地点契合"],
        "max": WEIGHTS["地点契合"],
        "note": f"岗位地点 {city or '未标明'}；用户不限城市",
    }

    total = round(sum(d["score"] for d in detail.values()), 1)
    return {
        "score": total,
        "level": "高" if total >= 75 else ("中" if total >= 55 else "低"),
        "detail": detail,
        "recommend_hits": hits[:8],
    }
