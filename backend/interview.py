# -*- coding: utf-8 -*-
"""一对一模拟面试：JD（第一依据）+ 公司背景联网调研（第二依据）→ 出题。

- 问题从 JD 职责/要求与公司现状出发，不按候选人简历逐条追问；
- 修改后简历仅作为「模拟答案」的事实素材库，用于自然融入真实经历与数据；
- AI 模式调用 ai_client（默认本地 Ollama，兼容千问/DeepSeek/豆包/Kimi），
  规则兜底在无 AI 或解析失败时保证仍可出 8 题；
- 结果按案卷缓存，refresh=1 强制重调研并重生成。
"""

import re
import json
import hashlib

import ai_client
import company_research
import resume_layout

DIMENSIONS = [
    ("company", "公司现状与岗位定位", "🏢"),
    ("jd_core", "JD 核心职责落地", "🧩"),
    ("jd_challenge", "岗位关键挑战与能力验证", "⚡"),
    ("plan", "入职 90 天规划与风险应对", "📌"),
]

SKILL_DICT = [
    "组织发展", "组织变革", "人才盘点", "干部梯队", "薪酬绩效", "全面预算", "人效",
    "三支柱", "HRBP", "COE", "SSC", "HRIS", "EHR", "HR数字化", "招聘", "培训",
    "员工关系", "劳动法规", "行政管理", "数据分析", "数据看板", "任职资格",
    "岗位价值评估", "海氏", "美世", "阿米巴", "利润中心", "股权激励", "绩效管理",
    "组织诊断", "文化建设", "梯队建设", "劳动关系", "社保", "薪酬核算", "招聘体系",
]

_CACHE = {}


def _extract(jd_text, jd_info, tailored):
    jd = resume_layout.reflow_jd(jd_text)
    info = jd_info or {}
    t = tailored or {}
    skills = [s for s in SKILL_DICT if s in jd]
    for s in info.get("skills", []):
        s = str(s).strip()
        if s and s not in skills and len(s) <= 12:
            skills.append(s)
    skills = skills[:8]
    years = re.findall(r"(\d+)\s*年以上", jd)
    years = years[0] if years else ""
    # 从 JD 提取职责/任职要求条目
    duties = [x.strip(" ；;。") for x in re.findall(
        r"(?:^|\n)\s*(?:\d{1,2}\s*[、.．)）]|[•\-*]|[①②③④⑤⑥⑦⑧⑨⑩])\s*([^\n]{6,90})", jd
    )]
    duties = [d for d in duties if not re.search(r"^(?:薪资|待遇|福利|工作时间|地点)", d)][:8]
    if not duties:
        duties = [x.strip() for x in re.split(r"[。；;]", jd) if 8 <= len(x.strip()) <= 80][:6]
    evidences = []
    for e in (t.get("experiences") or []) + (t.get("projects") or []):
        for b in (e.get("bullets") or []):
            if re.search(r"\d", str(b)) and 10 <= len(str(b)) <= 160:
                evidences.append(str(b).strip())
    m_city = re.search(r"(北京|上海|广州|深圳|杭州|郑州|武汉|成都|南京|苏州|西安|重庆|天津|长沙|青岛|宁波|合肥|厦门|济南)", jd)
    return {
        "title": info.get("title", "") or t.get("target_title", "") or "该岗位",
        "company": info.get("company", "") or "贵公司",
        "city": info.get("city", "") or (m_city.group(1) if m_city else ""),
        "skills": skills, "years": years, "duties": duties,
        "evidences": evidences[:6],
        "summary": t.get("summary", ""),
    }


def _status_sentence(research: dict) -> str:
    """把公司现状推断转成一句话，供规则兜底出题使用。"""
    signals = ((research or {}).get("inference") or {}).get("signals") or []
    for s in signals:
        if s.get("basis") == "公开信息":
            return s.get("text", "")
    return ""


def _rule_questions(jd_text, jd_info, tailored, research=None):
    k = _extract(jd_text, jd_info, tailored)
    title, company = k["title"], k["company"]
    skills = k["skills"] or ["岗位核心能力"]
    s1, s2 = (skills + ["综合管理"] * 2)[:2]
    duties = k["duties"] or [f"统筹{title}相关工作", f"推进{s1}与{s2}落地"]
    d1, d2 = duties[0], duties[1] if len(duties) > 1 else f"持续优化{s2}体系"
    ev = k["evidences"][0] if k["evidences"] else "我曾主导过相关体系搭建并取得可核验的量化结果"
    ev2 = k["evidences"][1] if len(k["evidences"]) > 1 else ev
    public_signal = _status_sentence(research)
    signals = ((research or {}).get("inference") or {}).get("signals") or []
    jd_signal = next((x["text"] for x in signals if x.get("basis") == "JD"), "")
    status_clause = f"从公开资料看，{public_signal}；" if public_signal else ""
    jd_clause = jd_signal or f"结合招聘信息，这个岗位重点在于把{s1}与{s2}落到业务结果上"

    return [
        {"key": "company", "label": DIMENSIONS[0][1], "icon": DIMENSIONS[0][2], "questions": [
            {"q": f"请用 1 分钟介绍自己，并说明为什么选择{company}的「{title}」岗位？",
             "point": "考察求职动机、岗位契合度与表达结构",
             "tip": "按「现在—过去—为什么来」组织，紧扣 JD 核心职责，不泛泛而谈。",
             "answer": f"{k['summary'] or f'我长期从事与{s1}、{s2}相关的工作'}。{status_clause}这个岗位要求的能力与我过往的主导经验一致，尤其能直接承接「{d1}」，所以我希望加入并尽快产出可验证的结果。"},
            {"q": (f"结合贵司当前阶段，您判断「{title}」这个岗位最需要优先解决什么问题？"
                   + (f"（公开资料显示：{public_signal}）" if public_signal else "（可结合招聘信息与行业常识作答）")),
             "point": "考察对公司现状与岗位定位的研判能力",
             "tip": "先说公司阶段与业务诉求，再落到岗位要解决的核心矛盾，避免只背 JD。",
             "answer": f"{status_clause}{jd_clause}。我认为首要任务是把「{d1}」做出可衡量的阶段性结果，同时把「{d2}」的机制搭起来，让后续工作不依赖个人推动。"},
        ]},
        {"key": "jd_core", "label": DIMENSIONS[1][1], "icon": DIMENSIONS[1][2], "questions": [
            {"q": f"JD 明确要求「{d1}」，如果入职由您负责，您会如何拆解并落地？用什么指标衡量成效？",
             "point": "考察对 JD 第一职责的拆解能力与结果意识",
             "tip": "按「目标与现状盘点—方案设计—试点推进—指标复盘」作答，指标要可量化。",
             "answer": f"我会先对齐管理层对这项工作的预期和当前基线，再分阶段推进：先锁定最影响结果的 1-2 个抓手，小范围验证后固化机制。我过往的做法有真实结果支撑：{ev}。衡量上会同时看过程节点达成率与最终的业务指标。"},
            {"q": f"JD 中「{d2}」与「{s1}」「{s2}」如何协同？您会怎样排优先级？",
             "point": "考察多职责统筹、优先级判断与资源协调能力",
             "tip": "说明取舍标准（业务紧迫度、影响面、可复用性），不要把 JD 复述一遍。",
             "answer": f"我会按「先解经营痛点、再建长效机制」排序：优先保证「{d1}」和「{d2}」中不阻塞业务的部分，再逐步把{s1}、{s2}沉淀为标准化流程。{ev2}，这类经验让我能较快判断哪些动作先做、哪些可以并入下一阶段。"},
        ]},
        {"key": "jd_challenge", "label": DIMENSIONS[2][1], "icon": DIMENSIONS[2][2], "questions": [
            {"q": f"结合贵司现状与 JD 要求，您预判「{title}」落地时最大的阻力是什么？会怎么化解？",
             "point": "考察风险预判、跨部门推动与问题解决能力",
             "tip": "给出 1-2 个具体阻力（如诉求不一致、数据口径不统一、执行惯性），再讲化解路径。",
             "answer": f"常见的阻力是业务节奏与规范落地之间的张力，以及跨部门口径不一致。我的处理方式是把争议拆成事实和数据，先争取关键方共识，再小范围试点用结果带动推广。{ev}，这段经历让我更重视前置沟通与过程留痕。"},
            {"q": f"JD 强调「{s1}」「{s2}」，请说明您会如何把这两项能力转化为可量化的业务结果？",
             "point": "考察关键能力与经营结果的连接度",
             "tip": "能力不要空谈，绑定到效率、成本、质量或人效等具体指标上。",
             "answer": f"我理解「{s1}」和「{s2}」不是独立动作，最终都要落到效率提升或成本可控。我会先定义基线指标，再选一个见效快的场景做出结果并固化。我的真实经历中：{ev2}，这说明我能在具体业务场景里把方法变成数字。"},
        ]},
        {"key": "plan", "label": DIMENSIONS[3][1], "icon": DIMENSIONS[3][2], "questions": [
            {"q": f"如果入职{company}担任「{title}」，前 90 天您会如何安排工作节奏？",
             "point": "考察上手路径、系统思维与落地节奏",
             "tip": "按「30 天诊断—60 天快赢—90 天固化」作答，每阶段给出具体交付物。",
             "answer": (f"前 30 天做访谈、数据盘点和关键方对齐，厘清「{d1}」的现状与基线；"
                        f"31-60 天选一个见效快的点先做出结果，建立信任；61-90 天把有效做法制度化，"
                        f"并与业务负责人对齐后续 roadmap。{status_clause}因此我也会把风险核查与合规前置放进第一阶段。")},
            {"q": f"入职后发现公司实际情况与 JD 描述存在落差，您会如何调整并向上沟通？",
             "point": "考察适应性、向上管理与预期管理能力",
             "tip": "先核实事实、区分落差类型，再带着方案沟通，不抱怨、不硬套旧经验。",
             "answer": (f"我会先用事实和数据确认落差来自信息偏差还是阶段变化，再把可行方案与所需资源一起向上沟通，"
                        f"必要时重新校准阶段目标。{jd_clause}。我过往在推进变化时也是先对齐口径、再分步落地，"
                        f"避免一上来就照搬经验。")},
        ]},
    ]


def _research_brief(research: dict) -> str:
    if not research:
        return "未执行联网调研。"
    lines = [f"公司：{research.get('company', '')}", f"是否检索到可确认公开信息：{'是' if research.get('found') else '否'}"]
    if research.get("note"):
        lines.append("说明：" + research["note"])
    for label, segs in (research.get("profile") or {}).items():
        lines.append(f"【{label}】" + " / ".join(str(x)[:140] for x in segs[:2]))
    signals = ((research.get("inference") or {}).get("signals") or [])
    if signals:
        lines.append("现状初步推断：")
        for s in signals:
            lines.append(f"- [{s.get('basis', 'JD')}] {s.get('text', '')}")
    srcs = research.get("sources") or []
    if srcs:
        lines.append("公开信息片段（供参考，勿当作官方口径）：")
        for s in srcs[:4]:
            lines.append(f"- {s.get('title', '')[:80]}：{s.get('snippet', '')[:180]}")
    return "\n".join(lines)


def _build_prompt(jd_text, jd_info, tailored, research):
    k = _extract(jd_text, jd_info, tailored)
    meta = {"title": k["title"], "company": k["company"], "city": k["city"]}
    return (
        "你是资深面试官兼求职教练。请针对下面这个具体岗位设计一套一对一模拟面试问答。\n"
        "出题依据优先级：① 岗位 JD（第一依据）；② 联网调研到的公司基本情况与现状初步推断（第二依据）。\n"
        "硬性要求：\n"
        "1. 问题必须从 JD 职责/任职要求与公司现状出发，一律以「贵司现状 / 该岗位职责 / 入职后的业务场景」为主语；"
        "严禁按候选人简历逐条提问，严禁出现「你在XX公司的那段经历」「请介绍简历中的第X项工作」"
        "「请描述您以往的工作经历中如何…」「请举例说明您过去如何…」这类以过往经历为主语的盘问；\n"
        "2. 修改后简历仅作为撰写「模拟答案」的事实素材库：答案以候选人第一人称撰写，"
        "在回答岗位任务时自然带出简历中真实存在的项目、职责与数据来佐证胜任力，"
        "严禁虚构任何经历、数字、公司或技能；\n"
        "3. 若公司公开信息未检索到，禁止编造公司事实，问题只基于 JD 与岗位逻辑设计；\n"
        "4. 每题含 q / point / tip / answer，answer 为 120-180 字、可直接照读的第一人称话术；\n"
        "5. 固定 4 个维度、每维度 2 题共 8 题，维度含义：\n"
        "   company=公司现状与岗位定位；jd_core=JD 核心职责落地；"
        "   jd_challenge=岗位关键挑战与能力验证；plan=入职 90 天规划与风险应对；\n"
        "6. 不要把薪资当作已知事实写进问题；\n"
        "7. 只输出严格 JSON，不要任何额外文字：\n"
        '{"dimensions":[{"key":"company","label":"公司现状与岗位定位","icon":"🏢",'
        '"questions":[{"q":"...","point":"...","tip":"...","answer":"..."}]},'
        '{"key":"jd_core","label":"JD 核心职责落地","icon":"🧩","questions":[...]},'
        '{"key":"jd_challenge","label":"岗位关键挑战与能力验证","icon":"⚡","questions":[...]},'
        '{"key":"plan","label":"入职 90 天规划与风险应对","icon":"📌","questions":[...]}]}\n\n'
        f"【岗位信息】{json.dumps(meta, ensure_ascii=False)}\n\n"
        f"【公司背景调研】\n{_research_brief(research)}\n\n"
        f"【JD】\n{(jd_text or '')[:3500]}\n\n"
        f"【修改后简历（仅用于模拟答案素材，禁止逐条出题）】\n{json.dumps(tailored or {}, ensure_ascii=False)[:4500]}\n"
    )


def _parse_ai_json(text):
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
        data = json.loads(text[a:b + 1])
        dims = data.get("dimensions")
        if not isinstance(dims, list) or not dims:
            return None
        by_key = {}
        for d in dims:
            if not isinstance(d, dict):
                continue
            qs = d.get("questions")
            if not isinstance(qs, list):
                continue
            valid = []
            for q in qs:
                if isinstance(q, dict) and q.get("q"):
                    valid.append({
                        "q": str(q.get("q", "")).strip(),
                        "point": str(q.get("point", "")).strip(),
                        "tip": str(q.get("tip", "")).strip(),
                        "answer": str(q.get("answer", "")).strip(),
                    })
            if valid:
                by_key[str(d.get("key", ""))] = valid
        clean = []
        for key, label, icon in DIMENSIONS:
            if by_key.get(key):
                clean.append({"key": key, "label": label, "icon": icon, "questions": by_key[key][:2]})
        return clean if len(clean) >= 3 else None
    except Exception:
        return None


def generate(jd_text, jd_info, tailored, case_id=None, use_ai=True, refresh=False,
             research=None, force_research=False):
    """生成一对一面试问答。返回 {job, company_research, dimensions, meta}。"""
    key = str(case_id or hashlib.md5(((jd_text or "") + (json.dumps(tailored or {}, ensure_ascii=False))).encode("utf-8")).hexdigest()[:12])
    if not refresh and not force_research and key in _CACHE:
        cached = _CACHE[key]
        if research is not None:
            cached["company_research"] = research
        return cached

    if research is None:
        company = (jd_info or {}).get("company", "")
        research = company_research.research_company(company, jd_text, force=force_research)

    dims, used_ai, model, fallback, error = None, False, "", False, ""
    if use_ai:
        try:
            cfg = ai_client.load_config()
            cfg = dict(cfg)
            cfg["num_predict"] = 2600
            reply = ai_client.chat([{"role": "user", "content": _build_prompt(jd_text, jd_info, tailored, research)}], cfg)
            dims = _parse_ai_json(reply)
            if dims:
                used_ai = True
                provider = cfg.get("provider", "local")
                model = (cfg.get("local") or {}).get("model", "") if provider == "local" else (cfg.get("api") or {}).get("model", "")
            else:
                fallback, error = True, "AI 返回格式无法解析"
        except Exception as e:
            fallback, error = True, str(e)

    if not dims:
        dims = _rule_questions(jd_text, jd_info, tailored, research)

    count = sum(len(d.get("questions", [])) for d in dims)
    k = _extract(jd_text, jd_info, tailored)
    result = {
        "job": {
            "id": case_id, "title": k["title"], "company": k["company"],
            "match_score": None,
        },
        "company_research": research,
        "dimensions": dims,
        "meta": {
            "used_ai": used_ai, "mode": ai_client.load_config().get("provider", "local") if used_ai else "rule",
            "model": model, "fallback": fallback, "error": error, "count": count,
            "company_researched": bool((research or {}).get("found")),
            "approach": "JD 主导 + 公司现状推断 + 简历素材作答",
        },
    }
    _CACHE[key] = result
    return result


def answer_custom_question(question, history=None, jd_text="", jd_info=None,
                           tailored=None, research=None, use_context=True):
    """模拟面试自定义问答：直接用当前配置的本地模型或 API 回答用户个性化问题。

    返回 {"ok": True, "answer": ..., "provider": ..., "model": ..., "used_context": ...}。
    """
    q = (question or "").strip()
    if not q:
        raise ValueError("请输入问题")

    cfg = dict(ai_client.load_config())
    cfg["json_mode"] = False
    cfg["num_predict"] = 1200
    provider = cfg.get("provider", "local")
    model = ((cfg.get("local") or {}).get("model", "") if provider == "local"
             else (cfg.get("api") or {}).get("model", ""))

    system = (
        "你是资深面试官兼求职教练，正在陪用户做一对一模拟面试准备。\n"
        "请直接、清楚地回答用户的个性化问题；不要复述问题，不要输出 JSON，不要加无意义的开场白。\n"
        "要求：\n"
        "1. 若用户要求「帮我回答 / 怎么写 / 怎么答 / 模拟回答」，用候选人第一人称给出可直接照读的话术"
        "（150-250 字），结合已提供的真实简历素材，但严禁虚构经历、数字、公司或技能；\n"
        "2. 若用户询问岗位、公司或面试策略，基于提供的 JD 与公司调研作答；没有依据的信息要明确说明"
        "「资料中未见」，不得编造公司事实；\n"
        "3. 回答条理清晰，必要时用短标题或分点；语气专业、务实，避免空泛鸡汤；\n"
        "4. 若上下文与问题无关，就按通用求职与面试常识回答，不要强行套用案卷信息。\n"
    )

    has_context = bool(use_context and (jd_text or tailored or research))
    if has_context:
        k = _extract(jd_text, jd_info, tailored)
        ctx = [
            "\n【当前案卷上下文（仅作参考，回答须忠于事实）】",
            f"岗位：{k['title']}｜公司：{k['company']}｜城市：{k['city']}",
        ]
        if (jd_text or "").strip():
            ctx.append("【JD】\n" + resume_layout.reflow_jd(jd_text)[:2200])
        if tailored:
            ctx.append("【候选人修改后简历（真实素材）】\n" + json.dumps(tailored, ensure_ascii=False)[:2600])
        if research:
            ctx.append("【公司背景调研】\n" + _research_brief(research)[:1400])
        system += "\n".join(ctx)

    messages = [{"role": "system", "content": system}]
    for item in (history or [])[-10:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:2500]})
    messages.append({"role": "user", "content": q[:2000]})

    answer = ai_client.chat(messages, cfg).strip()
    if not answer:
        raise RuntimeError("模型返回为空，请重试或检查模型配置")
    return {
        "ok": True,
        "answer": answer,
        "provider": provider,
        "model": model,
        "used_context": has_context,
    }
