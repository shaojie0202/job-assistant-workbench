# -*- coding: utf-8 -*-
"""BOSS 直聘平台适配器（迁移自原 scraper.py）。"""

import random
from urllib.parse import quote

from .base import PlatformAdapter


class BossAdapter(PlatformAdapter):
    name = "boss"
    display_name = "BOSS直聘"
    home_url = "https://www.zhipin.com/"
    search_url = "https://www.zhipin.com/web/geek/job?query={query}&city=100010000"

    selectors = {
        "logged_in": ".nav-figure, .user-nav, [class*='user-name']",
        "job_card": "li.job-card-wrapper, .job-card-wrapper, li.card-item",
        "job_title": ".job-name, .job-title, [class*='job-name']",
        "job_salary": ".salary, .job-salary, [class*='salary']",
        "job_company": ".company-name, [class*='company-name']",
        "job_city": ".job-area, [class*='job-area']",
        "job_link": "a[href*='/job_detail/']",
        "jd_detail": ".job-detail-section, .job-sec-text, [class*='job-detail']",
        "next_page": ".next, .btn-next, [class*='next']",
        "recruiter": "[class*='boss-name'], .boss-name, [class*='recruiter']",
        "active": "[class*='active'], .job-card-wrapper [class*='time'], [class*='last-active']",
        "pub_date": "[class*='publish'], [class*='pub-date']",
    }

    async def search_page(self, page, keyword: str, page_no: int):
        url = self.search_url.format(query=quote(keyword))
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(random.uniform(1200, 2200))

    def detail_url(self, href: str) -> str:
        if href and href.startswith("/"):
            return "https://www.zhipin.com" + href
        return href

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
            "job_id": href or f"{keyword}-{title}-{company}",
            "title": title.strip(), "company": company.strip(),
            "salary": salary.strip(), "city": city.strip(),
            "url": href, "source": "boss", "keyword": keyword,
            "recruiter": recruiter, "active_text": active_text,
            "pub_date": pub_date,
        }
