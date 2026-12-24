# -*- coding: utf-8 -*-
"""联网调研招聘公司基本情况，并结合 JD 初步推断公司现状。

原则：
- 只采用公开搜索结果，严格校验公司名相关性，避免同名企业张冠李戴；
- 检索不到就如实标注「未检索到可确认的公开信息」，绝不编造公司事实；
- 公司现状属于「初步推断」，会标明依据来自公开信息还是 JD。
"""

import os
import re
import json
import time
import hashlib
import requests
from bs4 import BeautifulSoup

import paths
BASE_DIR = paths.APP_DIR
CACHE_DIR = paths.data_path("company_cache")
CACHE_TTL = 7 * 24 * 3600

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

_PROFILE_RULES = [
    ("业务与主营", r"主营|主要从事|业务涵盖|专注于|研发|生产|制造|销售|服务|产品|解决方案|项目"),
    ("规模与资质", r"成立于|注册资本|员工|人数|规模|占地|产能|产值|全资子公司|国有|高新|资质|上市"),
    ("近期动态", r"202[2-6]|近期|近日|新增|投产|开业|中标|签约|融资|扩张|布局|升级"),
    ("经营信号", r"经营异常|司法案件|风险|收缩|降本|增效|重组|整合|亏损|债务|诉讼|被执行|回款"),
]


def _core_name(company: str) -> str:
    s = re.sub(
        r"(有限责任公司|股份有限公司|有限公司|集团|公司|控股|实业|发展|科技|"
        r"投资|管理|（[^）]*）|\([^)]*\))", "", company or ""
    )
    return s.strip() or (company or "").strip()


def _bing_search(query: str, timeout: int = 8) -> list[dict]:
    try:
        r = requests.get(
            "https://cn.bing.com/search",
            params={"q": query, "mkt": "zh-CN", "setlang": "zh-CN"},
            headers=HEADERS,
            timeout=timeout,
        )
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.text, "html.parser")
        out = []
        for li in soup.select("li.b_algo"):
            a = li.select_one("h2 a")
            p = li.select_one(".b_caption p") or li.select_one("p")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            url = a.get("href", "")
            desc = p.get_text(" ", strip=True) if p else ""
            if title and desc and url.startswith("http"):
                out.append({"title": title, "url": url, "snippet": desc})
        return out
    except Exception:
        return []


def _so_search(query: str, timeout: int = 8) -> list[dict]:
    """360 搜索作为中文公司信息的补充源。"""
    try:
        r = requests.get("https://www.so.com/s", params={"q": query}, headers=HEADERS, timeout=timeout)
        if r.status_code != 200:
            return []
        r.encoding = r.apparent_encoding or r.encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        out = []
        for li in soup.select("li.res-list"):
            a = li.select_one("h3 a")
            p = li.select_one(".res-desc") or li.select_one("p")
            if not a:
                continue
            title = a.get_text(" ", strip=True).replace(" ", "")
            url = a.get("href", "")
            desc = p.get_text(" ", strip=True) if p else ""
            if re.search(r"短视频|视频大全|高清在线观看|搞笑|抖音|快手", title):
                continue
            if title and desc and url.startswith("http"):
                out.append({"title": title, "url": url, "snippet": desc.strip()})
        return out
    except Exception:
        return []


def _relevant(company: str, core: str, item: dict, city: str = "") -> bool:
    text = re.sub(r"\s+", "", item["title"] + " " + item["snippet"])
    name = re.sub(r"\s+", "", company or "")
    if name and name in text:
        return True
    if len(core) < 2 or core not in text:
        return False
    # 只有核心字号命中时，若已知城市则要求同城，降低同名企业误采纳风险
    return not city or city in text


def _extract_profile(sources: list[dict]) -> dict:
    """从相关摘要中按维度提炼简短事实线索（不改写、不推断）。"""
    profile = {}
    seen = set()
    for label, pattern in _PROFILE_RULES:
        hits = []
        for s in sources:
            for seg in re.split(r"[。；;]", s["snippet"]):
                seg = seg.strip()
                if 8 <= len(seg) <= 160 and re.search(pattern, seg) and seg not in seen:
                    seen.add(seg)
                    hits.append(seg)
                if len(hits) >= 3:
                    break
            if len(hits) >= 3:
                break
        if hits:
            profile[label] = hits
    return profile


def _infer_status(jd_text: str, sources: list[dict], profile: dict) -> dict:
    """结合公开信息与 JD 初步推断公司现状，逐条标明依据。"""
    public_text = " ".join(s["title"] + " " + s["snippet"] for s in sources)
    signals = []

    def add(basis, text):
        if text not in [x["text"] for x in signals]:
            signals.append({"basis": basis, "text": text})

    if re.search(r"扩张|新增|投产|新建|布局|增员|提速|增长|新厂|新项目", public_text):
        add("公开信息", "公开资料出现扩张、投产或新增业务迹象，岗位可能服务于业务增量与组织扩容")
    if re.search(r"降本|增效|收缩|优化|重组|整合|控费|回款|处置", public_text):
        add("公开信息", "公开资料出现降本增效或业务整合信号，岗位重心可能偏向效率与成本管控")
    if re.search(r"国有|国资|上市|集团|全资子公司|合规|高新", public_text):
        add("公开信息", "具备国资/集团化或规范化特征，对制度合规、流程管控与汇报规范要求较高")
    if re.search(r"经营异常|司法案件|被执行|诉讼|风险", public_text):
        add("公开信息", "公开资料含经营或司法风险提示，面试可关注合规与风险前置管理")

    jd = jd_text or ""
    if re.search(r"从0到1|搭建|建立|体系|重构|变革|梳理|优化", jd):
        add("JD", "JD 强调体系搭建或流程变革，推断当前存在制度/能力缺口，面试官可能重点追问落地路径")
    if re.search(r"降本|成本|预算|人效|回款|现金流|费用", jd):
        add("JD", "JD 突出成本、预算或回款指标，推断经营精细化与现金安全诉求较强")
    if re.search(r"数字化|信息化|系统|EHR|ERP|AI|数据|看板", jd):
        add("JD", "JD 强调数字化/数据化，推断公司期望通过工具与数据提升管理效率")
    if re.search(r"扩张|新厂|开店|分公司|多地|子公司|集团|跨区域", jd):
        add("JD", "JD 涉及多业务单元或跨区域协同，推断统筹与横向推动是核心难点")
    if re.search(r"团队|带教|梯队|干部|人才|招聘", jd):
        add("JD", "JD 重视团队与人才建设，推断该岗位需同时交付业务结果与组织能力")
    if not signals:
        add("JD", "公开信息有限，暂按 JD 职责推断：该岗位重点在于稳定承接核心职责并快速产出可验证结果")

    return {
        "signals": signals[:6],
        "public_basis": bool(sources),
        "disclaimer": "以上为基于公开摘要与 JD 的初步推断，供面试准备参考，不等同于公司官方口径。",
    }


def _cache_path(company: str) -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    h = hashlib.md5(company.strip().encode("utf-8")).hexdigest()[:16]
    return os.path.join(CACHE_DIR, f"{h}.json")


def research_company(company: str, jd_text: str = "", force: bool = False) -> dict:
    """联网调研公司基本情况；失败或信息不足时返回可解释的空结果，不阻塞面试生成。"""
    name = str(company or "").strip()
    if not name or name in ("贵公司", "未知公司", "某公司", "未填公司"):
        return {
            "company": name, "found": False, "cached": False,
            "sources": [], "profile": {},
            "inference": _infer_status(jd_text, [], {}),
            "note": "JD 中未标明公司全名，无法联网检索；以下推断仅基于 JD。",
        }

    path = _cache_path(name)
    if not force and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if cached.get("company") == name and time.time() - cached.get("fetched_at", 0) < CACHE_TTL:
                cached["cached"] = True
                cached["inference"] = _infer_status(jd_text, cached.get("sources", []), cached.get("profile", {}))
                return cached
        except Exception:
            pass

    core = _core_name(name)
    city = ""
    m = re.search(r"(北京|上海|广州|深圳|杭州|郑州|武汉|成都|南京|苏州|西安|重庆|天津|长沙|青岛|宁波|合肥|厦门|济南)", jd_text or "")
    if m:
        city = m.group(1)
    prefix = city + " " if city and city not in name else ""
    queries = [
        f"{prefix}{name} 公司简介 主营业务",
        f"{prefix}{name} 近期动态 经营状况",
    ]
    if len(core) >= 2 and core != name:
        queries.append(f"{prefix}{core} 公司 官网 招聘")

    collected, seen = [], set()
    for q in queries:
        for item in _bing_search(q) + _so_search(q):
            if not _relevant(name, core, item, city):
                continue
            key = re.sub(r"\s+", "", item["title"])
            if key in seen:
                continue
            seen.add(key)
            collected.append(item)
        if len(collected) >= 8:
            break

    sources = collected[:6]
    profile = _extract_profile(sources) if sources else {}
    found = bool(sources)
    result = {
        "company": name,
        "found": found,
        "cached": False,
        "fetched_at": time.time(),
        "sources": sources,
        "profile": profile,
        "inference": _infer_status(jd_text, sources, profile),
        "note": "" if found else "未检索到可确认的公司公开信息（可能为非公开企业或名称不完全一致），不编造公司事实，问题仅依据 JD 设计。",
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return result
