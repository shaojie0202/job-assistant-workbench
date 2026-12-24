# -*- coding: utf-8 -*-
"""多平台岗位抓取调度模块：Playwright 扫码登录 + 限速抓取 + 风控自愈。

平台差异由 platforms/ 下的适配器封装（BOSS直聘、智联招聘）。
本模块只负责通用调度：启动浏览器 → 登录 → 逐词搜索 → 翻页 → 抓 JD → 去重，
并在全流程接入 risk_guard 风控守护（触发即停，绝不重试或绕过）。
"""

import os
import random

from platforms import get_adapter

BASE_DIR = os.path.dirname(os.path.dirname(__file__))


async def _launch_chromium(pw, headless=False):
    """启动 Chromium：优先用系统 Edge，其次 Chrome，最后自带内核。"""
    errors = []
    for kwargs in (
        {"channel": "msedge", "headless": headless},
        {"channel": "chrome", "headless": headless},
        {"headless": headless},
    ):
        try:
            return await pw.chromium.launch(**kwargs)
        except Exception as e:
            errors.append(f"{kwargs.get('channel', 'bundled')}: {e}")
    raise RuntimeError("无法启动浏览器（Edge/Chrome/自带内核均不可用）：" + " | ".join(errors))


async def crawl(keywords: list, max_pages: int = 2, fetch_detail: bool = True,
                progress=None, platform: str = "boss"):
    """主抓取入口：按平台适配器执行，全程风控守护。

    Args:
        platform: 平台标识（boss / zhilian），未知平台回退到 boss。
    """
    from playwright.async_api import async_playwright
    import risk_guard

    adapter = get_adapter(platform)
    guard = risk_guard.RiskGuard(progress=progress)
    guard.check_cookie_freshness(adapter.state_path)

    jobs = []
    stopped_reason = None
    async with async_playwright() as pw:
        browser = await _launch_chromium(pw, headless=False)
        ctx_args = {}
        if os.path.exists(adapter.state_path):
            ctx_args["storage_state"] = adapter.state_path
        context = await browser.new_context(**ctx_args)
        page = await context.new_page()

        # 监听接口响应码：命中风控码立即熔断（按平台的 URL 特征过滤）
        def on_response(resp):
            if not guard.is_ok():
                return
            url = resp.url
            if not any(p in url for p in adapter.risk_api_patterns):
                return
            try:
                data = resp.json()
                code = data.get("code")
                if code is not None:
                    guard.check_code(code)
            except Exception:
                pass

        page.on("response", on_response)

        if not await adapter.ensure_login(context, page, progress):
            await browser.close()
            return {"ok": False, "error": "登录超时", "jobs": [], "platform": platform}

        for i, kw in enumerate(keywords):
            if not guard.is_ok():
                stopped_reason = guard.trip_reason
                break
            if not guard.check_quota("search") or not guard.pace("search"):
                stopped_reason = guard.trip_reason
                break
            if progress:
                progress(f"[{adapter.display_name}] 正在搜索：{kw}（{i+1}/{len(keywords)}）")

            found = []
            for p in range(1, max_pages + 1):
                if not guard.is_ok():
                    stopped_reason = guard.trip_reason
                    break
                await adapter.search_page(page, kw, p)
                try:
                    await page.wait_for_selector(adapter.selectors["job_card"], timeout=10000)
                except Exception:
                    break
                cards = await page.query_selector_all(adapter.selectors["job_card"])
                for card in cards:
                    try:
                        job = await adapter.parse_card(card, kw)
                        if job:
                            found.append(job)
                    except Exception:
                        continue
                # 翻页：适配器决定方式（BOSS 点击 / 智联 URL 页码由 search_page 处理）
                if p < max_pages:
                    if not await adapter.next_page(page):
                        # next_page 返回 False 表示由 search_page 用页码控制，继续下一轮循环
                        if adapter.name != "zhilian":
                            break
                    await page.wait_for_timeout(int(random.uniform(1.5, 3) * 1000))

            guard.record("search")
            guard.note_result(bool(found))

            # 页面风控特征检测
            try:
                body_text = await page.locator("body").inner_text()
                if not guard.check_text(body_text[:3000]):
                    stopped_reason = guard.trip_reason
                    break
            except Exception:
                pass

            if fetch_detail and guard.is_ok():
                for j, job in enumerate(found):
                    if not guard.is_ok():
                        stopped_reason = guard.trip_reason
                        break
                    if not guard.check_quota("detail") or not guard.pace("detail"):
                        stopped_reason = guard.trip_reason
                        break
                    if progress:
                        progress(f"  抓取JD：{job['title']}（{j+1}/{len(found)}）")
                    await adapter.fetch_jd(page, job)
                    guard.record("detail")
                    guard.note_result(bool(job.get("jd")))
            jobs.extend(found)

        try:
            await context.storage_state(path=adapter.state_path)
        except Exception:
            pass
        await browser.close()

    unique = adapter.dedupe(jobs)
    result = {"ok": True, "jobs": unique, "risk": guard.summary(), "platform": platform}
    if stopped_reason:
        result["stopped"] = stopped_reason
        result["ok"] = bool(unique)
    return result
