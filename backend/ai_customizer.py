# -*- coding: utf-8 -*-
"""AI 定制措辞：用大模型按 JD 重写打招呼语、匹配亮点、简历侧重。

降级策略：AI 调用失败时回退到 resume_builder 的规则版本。
"""

import json
import re
from profile import BASIC, HIGHLIGHTS, EXPERIENCES, EDUCATION, CERTIFICATES
import ai_client
from resume_builder import build_custom_resume as rule_build, to_markdown as rule_markdown

# 内存缓存：同一岗位重复生成时直接返回，避免重复调用模型
_CACHE = {}


SYSTEM_PROMPT = """你是资深简历优化专家。根据岗位JD为候选人定制简历措辞。

铁律：绝不虚构经历/数据/技能，只能重组提供的素材；用中文；措辞精炼专业。

严格只输出如下JSON，不要任何解释：
{"greeting":"打招呼语，60-90字,突出最匹配的2-3个优势","highlights":["亮点1(25字内)","亮点2","亮点3"],"summary":"求职陈述50字内","skill_order":["技能1","技能2","技能3"]}"""


def build_prompt(job: dict, match: dict) -> str:
    jd = (job.get("jd") or "")[:1500]
    hits = match.get("recommend_hits", [])
    detail = match.get("detail", {})
    skill_note = "；".join(
        f"{k}:{v.get('note','')}" for k, v in detail.items()
    )
    # 只取与岗位最相关的前2段经历、前3条亮点，控制输入长度
    exp_text = "\n".join(
        f"- {e['company']} {e['title']}（{e['period']}）：{', '.join(e['tags'][:4])}"
        for e in EXPERIENCES[:3]
    )
    hl_text = "\n".join(f"- {h}" for h in HIGHLIGHTS[:4])

    return f"""【目标岗位】{job.get('title','')} @ {job.get('company','')}｜{job.get('salary','')}｜{job.get('city','')}

【JD】{jd}

【候选人素材（唯一事实来源，不得虚构）】
{BASIC['name']}，{BASIC['age']}岁，{BASIC['years']}年经验，{BASIC['degree']}，求职方向：{BASIC['target']}
经历：
{exp_text}
真实亮点：
{hl_text}
匹配技能：{', '.join(hits[:8]) if hits else '人力资源全模块'}

请生成定制措辞JSON。"""


def _parse_json(text: str) -> dict:
    """从模型输出中提取 JSON（兼容 ```json 包裹）。"""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    # 尝试直接解析
    try:
        return json.loads(text)
    except Exception:
        pass
    # 提取第一个 { ... } 块
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    return {}


def customize(job: dict, match: dict, force_ai: bool = True) -> dict:
    """生成 AI 定制简历。返回 (custom dict, markdown, meta)。

    meta = {'used_ai': bool, 'mode': str, 'error': str|None}
    """
    cfg = ai_client.load_config()
    base = rule_build(job, match)  # 规则版作为兜底与骨架
    if not force_ai:
        return base, rule_markdown(base), {"used_ai": False, "mode": "rule", "error": None}

    # 命中缓存：按岗位+模式+模型+匹配分
    cache_key = (
        job.get("job_id", job.get("title", "")),
        cfg.get("mode"),
        cfg.get("local", {}).get("model") if cfg.get("mode") == "local" else cfg.get("api", {}).get("model"),
        round(match.get("score", 0)),
    )
    if cache_key in _CACHE:
        cached = _CACHE[cache_key]
        meta = dict(cached["meta"])
        meta["cached"] = True
        return cached["custom"], cached["markdown"], meta

    try:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(job, match)},
        ]
        raw = ai_client.chat(messages, cfg)
        parsed = _parse_json(raw)
        if not parsed.get("greeting") and not parsed.get("highlights"):
            raise ValueError("模型输出格式无法解析")

        # 用 AI 结果覆盖规则版对应字段
        if parsed.get("greeting"):
            base["greeting"] = parsed["greeting"].strip()
        if parsed.get("highlights"):
            hs = parsed["highlights"]
            base["highlights"] = [str(x).strip() for x in hs if str(x).strip()][:5]
        if parsed.get("summary"):
            base["summary"] = str(parsed["summary"]).strip()
        if parsed.get("skill_order"):
            base["skills"] = [str(x).strip() for x in parsed["skill_order"] if str(x).strip()]

        markdown = to_markdown(base)
        meta = {
            "used_ai": True,
            "mode": cfg.get("mode"),
            "model": cfg.get("local", {}).get("model") if cfg.get("mode") == "local"
                     else cfg.get("api", {}).get("model"),
            "error": None,
            "cached": False,
        }
        _CACHE[cache_key] = {"custom": base, "markdown": markdown, "meta": meta}
        return base, markdown, meta
    except Exception as e:
        if cfg.get("fallback_to_rule", True):
            return base, rule_markdown(base), {
                "used_ai": False, "mode": "rule", "error": str(e), "fallback": True
            }
        raise


def to_markdown(custom: dict) -> str:
    """把 AI 定制简历渲染成 Markdown（含求职陈述）。"""
    b = custom["basic"]
    lines = [
        f"# {b['name']} — 应聘 {custom['target_title']}",
        f"{b['gender']}｜{b['age']}岁｜{b['years']}年经验｜{b['degree']}｜{b['phone']}",
        "",
    ]
    if custom.get("summary"):
        lines += ["## 求职陈述", custom["summary"], ""]
    lines += ["## 匹配亮点（针对本岗位）"]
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
