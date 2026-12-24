# -*- coding: utf-8 -*-
"""风控自愈模块：保护 BOSS 账号，防止触发风控导致封号。

五层保护：
1. 请求节奏控制（pace）：每次请求强制随机延时 + 最低间隔
2. 风控码/页面特征检测（熔断）：命中即停止整个任务，不重试不绕过
3. Cookie 健康检查：抓取前验证登录态与新鲜度
4. 每日配额：搜索/详情按日限额，超限停止
5. 连续失败兜底：连续 N 次失败自动停止

设计原则：宁可少抓，不可封号。所有熔断都"停止当前任务"，绝不自动重试。
"""

import os
import json
import time
import random
from datetime import date

import paths
BASE_DIR = paths.APP_DIR
STATE_PATH = paths.data_path("risk_state.json")

# 每日配额（保守值，参考开源项目逆向文档：搜索 API 每天不超过 100 次）
DAILY_LIMITS = {"search": 100, "detail": 200}

# 节奏控制最低间隔（秒）
PACE = {"search": (3.0, 5.0), "detail": (2.0, 4.0)}

# 风控码 → 说明（来自 BOSS wapi 返回）
RISK_CODES = {
    36: "账号异常，需要人工验证",
    32: "请求过于频繁，触犯风控",
    37: "触发安全验证",
    1006: "服务暂不可用/需稍后重试",
}

# 页面风控特征文本
RISK_TEXTS = [
    "安全验证", "访问频繁", "操作过于频繁", "请稍后再试",
    "账号异常", "登录已失效", "请重新登录", "滑块验证",
    "验证码", "异常行为", "IP异常",
]

MAX_CONSECUTIVE_FAILS = 5


class RiskGuard:
    def __init__(self, progress=None):
        self.progress = progress or (lambda msg: None)
        self.state = self._load()
        self.tripped = False
        self.trip_reason = ""
        self._last_request_ts = 0
        self._consec_fails = 0

    # ---------- 持久化 ----------
    def _load(self):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            d = {}
        today = date.today().isoformat()
        if d.get("date") != today:
            d = {"date": today, "counts": {"search": 0, "detail": 0}}
        d.setdefault("counts", {"search": 0, "detail": 0})
        return d

    def _save(self):
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)

    def _log(self, msg):
        self.progress(msg)

    # ---------- 每日配额 ----------
    def check_quota(self, action):
        if self.tripped:
            return False
        used = self.state["counts"].get(action, 0)
        limit = DAILY_LIMITS.get(action, 9999)
        if used >= limit:
            self.trip(f"每日{action}配额已用完（{used}/{limit}），请明天再抓取")
            return False
        return True

    def record(self, action):
        self.state["counts"][action] = self.state["counts"].get(action, 0) + 1
        self._save()

    # ---------- 熔断 ----------
    def trip(self, reason):
        if not self.tripped:
            self.tripped = True
            self.trip_reason = reason
            self._log(f"🛑 风控熔断：{reason}（任务已停止，保护账号）")

    def reset(self):
        """手动解除熔断（如已重新扫码/人工验证后）。"""
        self.tripped = False
        self.trip_reason = ""
        self._consec_fails = 0
        self._log("✅ 已手动解除熔断")

    def is_ok(self):
        return not self.tripped

    # ---------- 节奏控制 ----------
    def pace(self, action):
        """阻塞式等待，保证请求间隔与最低节奏。熔断时返回 False。"""
        if self.tripped:
            return False
        lo, hi = PACE.get(action, (1.0, 2.0))
        elapsed = time.time() - self._last_request_ts
        need = lo - elapsed
        if need > 0:
            time.sleep(need)
        time.sleep(random.uniform(0, max(0, hi - lo)))
        self._last_request_ts = time.time()
        return True

    # ---------- 风控检测 ----------
    def check_code(self, code):
        """检查 wapi 返回码；命中风控码立即熔断。"""
        if code in RISK_CODES:
            self.trip(f"风控码 {code}：{RISK_CODES[code]}")
            return False
        return True

    def check_text(self, text):
        """检查页面文本是否出现风控特征。"""
        if not text:
            return True
        for kw in RISK_TEXTS:
            if kw in text:
                self.trip(f"页面出现风控特征「{kw}」")
                return False
        return True

    def note_result(self, ok):
        """记录单次请求成败，连续失败达阈值自动熔断。"""
        if ok:
            self._consec_fails = 0
        else:
            self._consec_fails += 1
            if self._consec_fails >= MAX_CONSECUTIVE_FAILS:
                self.trip(f"连续 {self._consec_fails} 次请求失败，自动停止")

    # ---------- Cookie 健康 ----------
    def check_cookie_freshness(self, state_path, max_age_days=2):
        """检查登录态文件新鲜度，超期提示重新扫码（仅警告，不熔断）。"""
        if not os.path.exists(state_path):
            return True
        age_days = (time.time() - os.path.getmtime(state_path)) / 86400
        if age_days > max_age_days:
            self._log(f"⚠️ 登录态已 {age_days:.1f} 天未刷新，建议重新扫码（__zp_stoken__ 约2.67天过期）")
            return False
        return True

    # ---------- 状态输出 ----------
    def summary(self):
        return {
            "date": self.state["date"],
            "counts": self.state["counts"],
            "limits": DAILY_LIMITS,
            "tripped": self.tripped,
            "trip_reason": self.trip_reason,
        }


def get_status():
    """供 API 查询当前风控状态（不依赖抓取实例）。"""
    guard = RiskGuard()
    return guard.summary()
