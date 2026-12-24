# -*- coding: utf-8 -*-
"""智联招聘平台适配器。

搜索 URL：https://sou.zhaopin.com/?jl=530&kw=关键词&p=页码
（jl=530 表示全国；选择器基于公开页面结构，实际页面改版时集中在此调整。）
"""

import random
from urllib.parse import quote

from .base import PlatformAdapter


class ZhilianAdapter(PlatformAdapter):
    name = "zhilian"
    display_name = "智联招聘"
    home_url = "https://www.zhaopin.com/"
    # jl=530 全国 kw=关键词 p=页码
    search_url = "https://sou.zhaopin.com/?jl=530&kw={query}&p={page}"

    # 智联接口响应码位置与 BOSS 不同，主要靠页面文本检测风控
    risk_api_patterns = ["/api/", "/search/"]
    risk_texts = ["访问频繁", "操作频繁", "验证码", "滑块验证", "账号异常", "请求过于频繁", "您的访问过于频繁"]

    selectors = {
        "logged_in": ".userinfo, [class*='user-name'], .nav-user, [class*='avatar']",
        "job_card": "div.joblist-box__item, .joblist-box__item, .job-card",
        "job_title": "a.jobinfo__name, .jobinfo__name, [class*='jobinfo__name']",
        "job_salary": ".jobinfo__salary, [class*='salary']",
        "job_company": ".companyinfo__name, [class*='companyinfo__name']",
        "job_city": ".jobinfo__other-info-item, [class*='jobinfo__other-info']",
        "job_link": "a[href*='jobinfo'], a.jobinfo__name",
        "jd_detail": ".describtion__content, .job-detail__info, .position-description, [class*='job-detail']",
        "next_page": "",  # 智联用 URL 页码翻页，无需点击
        "recruiter": "[class*='recruiter'], [class*='boss-name']",
        "active": "[class*='time'], [class*='active']",
        "pub_date": "[class*='publish'], [class*='date']",
    }

    async def search_page(self, page, keyword: str, page_no: int):
        url = self.search_url.format(query=quote(keyword), page=page_no)
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(random.uniform(1200, 2200))

    def detail_url(self, href: str) -> str:
        if not href:
            return href
        if href.startswith("//"):
            return "https:" + href
        if href.startswith("/"):
            return "https://sou.zhaopin.com" + href
        return href

    async def next_page(self, page) -> bool:
        # 智联用 URL 页码翻页，由 search_page 处理，这里返回 False
        return False

    async def parse_card(self, card, keyword: str) -> dict | None:
        s = self.selectors
        title = await self._text(card, s["job_title"])
        if not title:
            return None
        salary = await self._text(card, s["job_salary"])
        company = await self._text(card, s["job_company"])
        city = await self._text(card, s["job_city"])
        recruiter = await self._text(card, s["recruiter"])
        active_text = await self._text(card, s["active"])
        pub_date = await self._text(card, s["pub_date"])
        link_el = await card.query_selector(s["job_link"])
        href = await link_el.get_attribute("href") if link_el else ""
        href = self.detail_url(href)
        return {
            "job_id": href or f"zhilian-{keyword}-{title}-{company}",
            "title": title.strip(), "company": company.strip(),
            "salary": salary.strip(), "city": city.strip(),
            "url": href, "source": "zhilian", "keyword": keyword,
            "recruiter": recruiter, "active_text": active_text,
            "pub_date": pub_date,
        }
