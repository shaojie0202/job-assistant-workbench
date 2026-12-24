# -*- coding: utf-8 -*-
"""平台适配器注册表。新增平台：实现适配器类并在 REGISTRY 中登记。"""

from .base import PlatformAdapter
from .boss import BossAdapter
from .zhilian import ZhilianAdapter

REGISTRY = {
    "boss": BossAdapter,
    "zhilian": ZhilianAdapter,
}


def get_adapter(platform: str) -> PlatformAdapter:
    """按平台标识返回适配器实例，未知平台回退到 BOSS。"""
    cls = REGISTRY.get(platform, BossAdapter)
    return cls()


def list_platforms() -> list[dict]:
    """列出所有可用平台（供前端下拉框使用）。"""
    return [
        {"id": key, "name": cls.display_name}
        for key, cls in REGISTRY.items()
    ]
