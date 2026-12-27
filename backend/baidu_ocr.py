# -*- coding: utf-8 -*-
"""百度智能云文字识别（OCR）接口封装。

仅在用户于设置页选择「百度 OCR」并填写 API Key / Secret Key 时调用；
凭据保存在本地 data/config/ai_config.json，不随源码分发。
"""

import base64
import time

import requests

TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
BASE_OCR_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/"

ENDPOINTS = {
    "accurate": ("通用文字识别（高精度含位置版）", "accurate"),
    "accurate_basic": ("通用文字识别（高精度版）", "accurate_basic"),
    "general_basic": ("通用文字识别（标准版）", "general_basic"),
}

_ERROR_HINTS = {
    110: "Access Token 无效，请检查 API Key / Secret Key",
    111: "Access Token 已过期，请重新保存设置",
    112: "Access Token 不存在，请重新保存设置",
    100: "请求参数有误，请检查接口选择与图片",
    101: "图片内容为空或格式不支持",
    17: "当日免费调用额度已用完，请明日重试或开通百度云套餐",
    216630: "百度云账户余额不足或套餐已到期",
    216631: "百度云账户欠费，请充值后重试",
    216611: "该接口未开通，请在百度智能云控制台开通文字识别",
}

# token 缓存：key -> (access_token, expire_ts)
_TOKENS = {}


def _error_text(code, raw=""):
    hint = _ERROR_HINTS.get(code)
    if hint:
        return f"百度 OCR 错误 {code}：{hint}"
    detail = str(raw or code or "未知错误")[:120]
    return f"百度 OCR 失败：{detail}"


def get_token(api_key: str, secret_key: str, force: bool = False) -> str:
    """获取并缓存 access_token（默认提前 5 分钟过期）。"""
    api_key = (api_key or "").strip()
    secret_key = (secret_key or "").strip()
    if not api_key or not secret_key:
        raise RuntimeError("尚未填写百度 OCR 的 API Key / Secret Key")
    cached = _TOKENS.get(api_key)
    if not force and cached and cached[1] > time.time() + 300:
        return cached[0]
    try:
        r = requests.post(
            TOKEN_URL,
            params={"grant_type": "client_credentials", "client_id": api_key, "client_secret": secret_key},
            timeout=15,
        )
        data = r.json()
    except Exception as e:
        raise RuntimeError(f"连接百度 OCR 鉴权服务失败：{str(e)[:120]}")
    if data.get("error"):
        raise RuntimeError(_error_text(data.get("error_code"), data.get("error_description") or data.get("error")))
    token = data.get("access_token") or ""
    if not token:
        raise RuntimeError("百度 OCR 未返回 access_token，请核对密钥")
    _TOKENS[api_key] = (token, time.time() + int(data.get("expires_in") or 2592000))
    return token


def recognize(image_bytes: bytes, api_key: str, secret_key: str, endpoint: str = "accurate") -> str:
    """识别单张图片，返回按版面行序排列的文本。"""
    ep = ENDPOINTS.get(endpoint, ENDPOINTS["accurate"])[1]
    if len(image_bytes) > 4 * 1024 * 1024:
        raise RuntimeError("单张图片超过百度 OCR 4MB 限制，请缩小后重试")
    token = get_token(api_key, secret_key)
    b64 = base64.b64encode(image_bytes).decode("ascii")
    try:
        r = requests.post(
            BASE_OCR_URL + ep,
            params={"access_token": token},
            data={"image": b64, "detect_direction": "true", "paragraph": "false"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=40,
        )
        data = r.json()
    except Exception as e:
        raise RuntimeError(f"调用百度 OCR 失败：{str(e)[:120]}")
    if data.get("error_code"):
        raise RuntimeError(_error_text(data["error_code"], data.get("error_msg")))
    words = data.get("words_result") or []
    items = []
    for i, w in enumerate(words):
        txt = str(w.get("words") or "").strip()
        if not txt:
            continue
        loc = w.get("location") or {}
        yc = float(loc.get("top", 0)) + float(loc.get("height", 0)) / 2
        x0 = float(loc.get("left", 0))
        items.append((yc, x0, i, txt))
    if not items:
        return ""
    if all(it[0] == 0 and it[1] == 0 for it in items):
        return "\n".join(it[3] for it in items)
    heights = [float(w.get("location", {}).get("height", 0)) for w in words if w.get("location")]
    tol = max(8.0, (sorted(heights)[len(heights) // 2] if heights else 16.0) * 0.55)
    items.sort(key=lambda t: t[0])
    lines, cur_y, cur = [], None, []
    for yc, x0, idx, txt in items:
        if cur_y is None or abs(yc - cur_y) > tol:
            if cur:
                cur.sort(key=lambda t: t[1])
                lines.append(" ".join(t[3] for t in cur))
            cur_y, cur = yc, [(yc, x0, idx, txt)]
        else:
            cur.append((yc, x0, idx, txt))
    if cur:
        cur.sort(key=lambda t: t[1])
        lines.append(" ".join(t[3] for t in cur))
    return "\n".join(lines)


def test_connection(api_key: str, secret_key: str, endpoint: str = "accurate") -> dict:
    """用一张极小的合法 PNG 做真实接口连通性测试。"""
    try:
        token = get_token(api_key, secret_key, force=True)
        # 1x1 白色 PNG，仅用于验证鉴权与接口可用性
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (255, 255, 255)).save(buf, format="PNG")
        ep = ENDPOINTS.get(endpoint, ENDPOINTS["accurate"])[1]
        r = requests.post(
            BASE_OCR_URL + ep,
            params={"access_token": token},
            data={"image": base64.b64encode(buf.getvalue()).decode("ascii")},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=20,
        )
        data = r.json()
        if data.get("error_code"):
            return {"ok": False, "error": _error_text(data["error_code"], data.get("error_msg"))}
        return {"ok": True, "message": f"✓ 百度 OCR 连通正常（{ENDPOINTS.get(endpoint, ENDPOINTS['accurate'])[0]}）"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}
