# -*- coding: utf-8 -*-
"""多平台 AI 客户端：默认本地 Ollama，兼容千问 / DeepSeek / 豆包 / Kimi 等 OpenAI 兼容 API。

配置保存在 data/config/ai_config.json，前端可随时切换。
也支持视觉模型识别图片（JD / 简历图片导入）。
"""

import os
import json
import base64
import requests

import paths
BASE_DIR = paths.APP_DIR
CONFIG_PATH = paths.data_path("config", "ai_config.json")

# 主流厂商预设（OpenAI 兼容接口）
PROVIDERS = {
    "local": {
        "name": "本地模型（Ollama）",
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b",
        "vision_model": "qwen2.5vl:7b",
        "need_key": False,
        "note": "免费、离线可用；图片识别需安装视觉模型 qwen2.5vl",
    },
    "qwen": {
        "name": "通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "vision_model": "qwen-vl-max",
        "need_key": True,
        "note": "阿里云百炼，支持文本与视觉模型",
    },
    "deepseek": {
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "vision_model": "",
        "need_key": True,
        "note": "性价比高，当前仅文本模型",
    },
    "doubao": {
        "name": "豆包（火山方舟）",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-1-5-pro-32k-250115",
        "vision_model": "doubao-1-5-vision-pro-32k-250328",
        "need_key": True,
        "note": "需填模型 ID 或 Endpoint ID，支持视觉模型",
    },
    "kimi": {
        "name": "Kimi（月之暗面）",
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-8k",
        "vision_model": "moonshot-v1-8k-vision-preview",
        "need_key": True,
        "note": "长文本，支持视觉预览模型",
    },
    "custom": {
        "name": "自定义 API（OpenAI 兼容）",
        "base_url": "",
        "model": "",
        "vision_model": "",
        "need_key": True,
        "note": "自行填写 Base URL 与模型名",
    },
}

DEFAULT_CONFIG = {
    "provider": "local",  # local | qwen | deepseek | doubao | kimi | custom
    "mode": "local",      # 兼容旧字段：local | api
    "local": {
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b",
        "vision_model": "qwen2.5vl:7b",
    },
    "api": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "vision_model": "",
        "api_key": "",
    },
    "keys": {},           # provider -> api_key，切换厂商互不覆盖
    "ocr": {
        "engine": "local",        # local（视觉模型/本地离线）| baidu（百度 OCR）
        "baidu_endpoint": "accurate",
        "baidu_api_key": "",
        "baidu_secret_key": "",
    },
    "temperature": 0.3,
    "fallback_to_rule": True,
}


def list_providers():
    """给前端展示的厂商预设列表（不含密钥）。"""
    return [
        {"key": k, "name": v["name"], "base_url": v["base_url"], "model": v["model"],
         "vision_model": v["vision_model"], "need_key": v["need_key"], "note": v["note"]}
        for k, v in PROVIDERS.items()
    ]


def load_config():
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        for k, v in DEFAULT_CONFIG.items():
            if k not in cfg:
                cfg[k] = v
            elif isinstance(v, dict):
                for kk, vv in v.items():
                    cfg[k].setdefault(kk, vv)
        # 兼容旧配置：mode=api 但无 provider 时映射到 deepseek
        if cfg.get("provider") not in PROVIDERS:
            cfg["provider"] = "local" if cfg.get("mode", "local") == "local" else "deepseek"
        cfg["mode"] = "local" if cfg["provider"] == "local" else "api"
        return cfg
    except Exception:
        return dict(DEFAULT_CONFIG)


def save_config(cfg: dict):
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    cfg = dict(cfg)
    cfg["mode"] = "local" if cfg.get("provider", "local") == "local" else "api"
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _resolve(cfg: dict):
    """解析出 (mode, base_url, model, api_key, vision_model)。"""
    provider = cfg.get("provider", "local")
    if provider == "local":
        loc = cfg.get("local", {})
        return ("local", loc.get("base_url", PROVIDERS["local"]["base_url"]).rstrip("/"),
                loc.get("model", PROVIDERS["local"]["model"]), "",
                loc.get("vision_model", PROVIDERS["local"]["vision_model"]))
    preset = PROVIDERS.get(provider, PROVIDERS["custom"])
    api = cfg.get("api", {})
    base = (api.get("base_url") or preset["base_url"] or "").rstrip("/")
    model = api.get("model") or preset["model"]
    vision = api.get("vision_model") or preset["vision_model"]
    key = (cfg.get("keys") or {}).get(provider) or api.get("api_key", "")
    return ("api", base, model, key, vision)


def list_local_models():
    """列出本机 Ollama 已安装的对话模型。"""
    cfg = load_config()
    base = cfg["local"]["base_url"].rstrip("/")
    try:
        r = requests.get(f"{base}/api/tags", timeout=5)
        r.raise_for_status()
        names = [m["name"] for m in r.json().get("models", [])]
        return [n for n in names if "embed" not in n.lower() and "bge" not in n.lower()]
    except Exception:
        return []


def chat(messages: list, cfg: dict | None = None) -> str:
    """统一对话接口。messages=[{'role','content'}, ...] → 返回文本。"""
    cfg = cfg or load_config()
    mode, base, model, key, _ = _resolve(cfg)
    temp = cfg.get("temperature", 0.3)

    json_mode = bool(cfg.get("json_mode"))

    if mode == "local":
        num_predict = int(cfg.get("num_predict", 280))
        num_ctx = int(cfg.get("num_ctx", 8192))
        body = {"model": model, "messages": messages, "stream": False,
                "options": {"temperature": temp, "num_predict": num_predict, "num_ctx": num_ctx}}
        if json_mode:
            body["format"] = "json"  # Ollama 强制 JSON 输出，避免小模型改写为 Markdown
        resp = requests.post(f"{base}/api/chat", json=body, timeout=300 if json_mode else 180)
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")

    if not base or not model:
        raise ValueError("API 模式未填写 Base URL 或模型名")
    if not key:
        raise ValueError(f"{PROVIDERS.get(cfg.get('provider'), {}).get('name', 'API')} 未配置 API Key")
    body = {"model": model, "messages": messages, "temperature": temp}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    resp = requests.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=body,
        timeout=180 if json_mode else 120,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def vision_chat(prompt: str, images: list, cfg: dict | None = None, use_vision_model: bool = True) -> str:
    """图片识别：images 为 base64 字符串列表（不含 data: 前缀）。"""
    cfg = cfg or load_config()
    mode, base, model, key, vision_model = _resolve(cfg)
    temp = cfg.get("temperature", 0.3)
    if use_vision_model and vision_model:
        model = vision_model

    if mode == "local":
        resp = requests.post(
            f"{base}/api/chat",
            json={"model": model, "messages": [{"role": "user", "content": prompt, "images": images}],
                  "stream": False, "options": {"temperature": temp, "num_predict": 1500}},
            timeout=180,
        )
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")

    if not base or not model:
        raise ValueError("API 模式未填写 Base URL 或视觉模型名")
    if not key:
        raise ValueError(f"{PROVIDERS.get(cfg.get('provider'), {}).get('name', 'API')} 未配置 API Key")
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}"}} for img in images
    ]
    resp = requests.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": model, "messages": [{"role": "user", "content": content}], "temperature": temp},
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def has_vision(cfg: dict | None = None) -> bool:
    """当前配置是否具备可用视觉模型。"""
    cfg = cfg or load_config()
    mode, _, _, _, vision = _resolve(cfg)
    if mode == "local":
        return bool(vision) and vision in list_local_models()
    return bool(vision) and bool((cfg.get("keys") or {}).get(cfg.get("provider")) or cfg.get("api", {}).get("api_key"))


def test_connection(cfg: dict | None = None) -> dict:
    """测试当前配置能否正常调用。"""
    cfg = cfg or load_config()
    try:
        reply = chat([{"role": "user", "content": "回复\"OK\"两个字母即可"}], cfg)
        return {"ok": True, "reply": reply[:50], "provider": cfg.get("provider")}
    except Exception as e:
        return {"ok": False, "error": str(e), "provider": cfg.get("provider")}
