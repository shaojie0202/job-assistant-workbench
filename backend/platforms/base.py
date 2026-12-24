# -*- coding: utf-8 -*-
"""平台适配器基类：定义抓取平台的统一接口与通用实现。

新增平台只需继承 PlatformAdapter，实现：
- 类属性：name / display_name / home_url / login_url / search_url / selectors
- _logged_in(page)：判断是否已登录
- search_page(page, keyword, page_no)：跳转到搜索结果页
- parse_card(card, keyword)：解析单个岗位卡片
- detail_url(href)：补全详情页绝对地址

通用逻辑（登录等待、风控守护、翻页、限速、JD抓取、去重）在本类实现。
"""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paths

BASE_DIR = paths.APP_DIR


class PlatformAdapter:
    # ---- 子类必须覆盖 ----
    name = "base"
    display_name = "基础平台"
    home_url = ""
    login_url = ""
    search_url = ""
    selectors = {}
    # 风控检测：接口响应码黑名单
    risk_codes = {36, 32, 37, 1006}
    # 风控检测：需要检查响应码的接口 URL 特征（BOSS 为 /wapi/）
    risk_api_patterns = ["/wapi/"]
    # 风控检测：页面文本特征
    risk_texts = ["访问频繁", "操作频繁", "验证码", "滑块验证", "账号异常", "请求过于频繁"]

    # ---- 登录态文件（按平台隔离）----
    @property
    def state_path(self):
        return os.path.join(BASE_DIR, "data", f"browser_state_{self.name}.json")

    async def _logged_in(self, page) -> bool:
        """判断当前页面是否已登录。子类可覆盖。"""
        sel = self.selectors.get("logged_in", "")
        if not sel:
            return True
        try:
            await page.wait_for_selector(sel, timeout=3000)
            return True
        except Exception:
            return False

    async def ensure_login(self, context, page, progress=None) -> bool:
        """检测登录态，未登录则等待用户扫码。登录态按平台隔离保存。"""
        await page.goto(self.home_url, wait_until="domcontentloaded")
        await page.wait_for_timeout(1500)
        if await self._logged_in(page):
            return True
        if progress:
            progress(f"[{self.display_name}] 请在弹出的浏览器中扫码登录...")
        print(f"[scraper:{self.name}] 未检测到登录态，请扫码登录...")
        try:
            await page.wait_for_selector(
                self.selectors.get("logged_in", "body"), timeout=180000
            )
            await context.storage_state(path=self.state_path)
            print(f"[scraper:{self.name}] 登录成功，会话已保存")
            return True
        except Exception:
            print(f"[scraper:{self.name}] 登录超时")
            return False

    async def search_page(self, page, keyword: str, page_no: int):
        """跳转到关键词搜索结果页（子类实现）。"""
        raise NotImplementedError

    async def parse_card(self, card, keyword: str) -> dict | None:
        """解析单个岗位卡片（子类实现）。"""
        raise NotImplementedError

    def detail_url(self, href: str) -> str:
        """补全详情页绝对地址（子类实现）。"""
        return href

    async def next_page(self, page) -> bool:
        """翻到下一页，成功返回 True（子类可覆盖）。默认点击下一页按钮。"""
        sel = self.selectors.get("next_page")
        if not sel:
            return False
        try:
            nxt = await page.query_selector(sel)
            if nxt:
                await nxt.click()
                await page.wait_for_timeout(random.uniform(1500, 2500))
                return True
        except Exception:
            pass
        return False

    async def fetch_jd(self, page, job: dict) -> dict:
        """进入详情页抓取 JD 正文（通用实现）。"""
        if not job.get("url"):
            return job
        try:
            await page.goto(job["url"], wait_until="domcontentloaded")
            await page.wait_for_timeout(random.uniform(1000, 1800))
            sel = self.selectors.get("jd_detail")
            if sel:
                el = await page.query_selector(sel)
                if el:
                    job["jd"] = (await el.inner_text()).strip()
        except Exception:
            job["jd"] = ""
        return job

    async def _text(self, el, selector):
        if not selector:
            return ""
        try:
            node = await el.query_selector(selector)
            return (await node.inner_text()).strip() if node else ""
        except Exception:
            return ""

    @staticmethod
    def dedupe(jobs: list) -> list:
        seen = set()
        unique = []
        for j in jobs:
            key = j.get("job_id") or j.get("url") or j.get("title", "")
            if key in seen:
                continue
            seen.add(key)
            unique.append(j)
        return unique
