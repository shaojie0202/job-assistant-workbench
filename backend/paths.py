# -*- coding: utf-8 -*-
"""运行时路径统一入口 + 数据存储位置设置。

数据目录解析优先级：
1. 环境变量 JOB_ASSISTANT_DATA（客户端启动器/高级用户可强制指定）；
2. 用户设置的自定义目录（记录在 %LOCALAPPDATA%/JobAssistant/storage.json）；
3. 默认目录：客户端为 exe 同级 data/（不可写则回退 %LOCALAPPDATA%/JobAssistant/data）；
   源码运行为项目根目录 data/。

修改存储位置后需要重启应用生效；apply_storage_dir() 可把旧目录数据迁移到新目录。
"""

import json
import os
import shutil
import sqlite3
import sys
import time

APP_NAME = "JobAssistant"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 需要迁移的数据项（目录 / 文件）
DATA_ITEMS = ("jobs.db", "config", "resume", "exports", "company_cache", "uploads",
              "browser_state_zhilian.json", "risk_state.json")


def _local_appdata() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, APP_NAME)


def storage_config_path() -> str:
    """存储位置设置文件（放在用户目录下，程序目录只读时也能保存）。"""
    return os.path.join(_local_appdata(), "storage.json")


def _writable_dir(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def default_data_dir() -> str:
    """未自定义时的默认数据目录。"""
    if getattr(sys, "frozen", False):
        local = os.path.join(os.path.dirname(sys.executable), "data")
        if _writable_dir(local):
            return local
        return os.path.join(_local_appdata(), "data")
    return os.path.join(APP_DIR, "data")


def get_custom_dir() -> str:
    """读取用户自定义的数据目录；未设置或无效返回空串。"""
    try:
        with open(storage_config_path(), "r", encoding="utf-8") as f:
            cfg = json.load(f)
        path = str(cfg.get("data_dir") or "").strip()
        if path and os.path.isabs(path):
            return path
    except Exception:
        pass
    return ""


def _save_custom_dir(path: str) -> None:
    os.makedirs(_local_appdata(), exist_ok=True)
    if path:
        with open(storage_config_path(), "w", encoding="utf-8") as f:
            json.dump({"data_dir": path, "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")},
                      f, ensure_ascii=False, indent=2)
    else:
        try:
            os.remove(storage_config_path())
        except FileNotFoundError:
            pass


def resolve_data_dir() -> str:
    """按优先级解析数据目录，不创建目录。"""
    env = os.environ.get("JOB_ASSISTANT_DATA")
    if env:
        return env
    custom = get_custom_dir()
    if custom:
        return custom
    return default_data_dir()


def data_dir() -> str:
    d = resolve_data_dir()
    os.makedirs(d, exist_ok=True)
    return d


def data_path(*parts: str) -> str:
    return os.path.join(data_dir(), *parts)


def storage_info() -> dict:
    """当前存储位置信息，供设置页展示。"""
    cur = data_dir()
    custom = get_custom_dir()
    env = os.environ.get("JOB_ASSISTANT_DATA") or ""
    return {
        "current": cur,
        "default": default_data_dir(),
        "custom": custom,
        "config_file": storage_config_path(),
        "env_override": env,
        "using_custom": bool(custom) and os.path.normcase(custom) == os.path.normcase(cur),
        "frozen": bool(getattr(sys, "frozen", False)),
    }


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _is_sub(parent: str, child: str) -> bool:
    p = os.path.normcase(os.path.abspath(parent))
    c = os.path.normcase(os.path.abspath(child))
    return c.startswith(p.rstrip("\\/") + os.sep)


def _looks_nonempty(path: str) -> bool:
    try:
        return any(os.scandir(path))
    except Exception:
        return False


def _copy_item(src: str, dst: str) -> None:
    name = os.path.basename(src)
    if name == "jobs.db" and os.path.isfile(src):
        # 数据库用 SQLite 在线备份，避免运行中复制到半写状态
        d = sqlite3.connect(dst)
        s = sqlite3.connect(src)
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
    elif os.path.isdir(src):
        if name == "logs":
            return
        shutil.copytree(src, dst, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("*.tmp", "__pycache__", "*.lock"))
    elif os.path.isfile(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def apply_storage_dir(new_path: str, migrate: bool = True) -> dict:
    """设置/恢复数据目录。

    new_path 为空则恢复默认目录；非空必须是绝对路径。migrate=True 时把当前数据复制到新目录。
    返回 {ok, restart_required, migrated:[...], ...storage_info}；校验失败抛 ValueError。
    """
    current = data_dir()
    target = (new_path or "").strip().strip('"')

    # 恢复默认
    if not target:
        _save_custom_dir("")
        return {"ok": True, "restart_required": True, "reset": True, "migrated": [],
                "pending_dir": default_data_dir(), **storage_info()}

    target = os.path.abspath(os.path.expanduser(target))
    if not os.path.isabs(target) or (len(target) < 3 and os.name == "nt"):
        raise ValueError("请输入完整的绝对路径，例如 D:\\JobAssistantData")
    if _same(target, current):
        raise ValueError("新路径与当前存储位置相同")
    if _is_sub(target, current) or _is_sub(current, target):
        raise ValueError("新目录不能与当前数据目录互相包含，请选择其他位置")
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        if _is_sub(exe_dir, target) and _same(target, exe_dir):
            raise ValueError("不能直接使用程序安装目录，请选择其下的子目录或其它磁盘")
    if os.path.exists(target) and _looks_nonempty(target):
        raise ValueError("目标目录非空，请选择一个空目录或不存在的路径，避免覆盖已有文件")
    if not _writable_dir(target):
        raise ValueError("目标目录不可写，请检查权限或换一个位置")

    migrated, errors = [], []
    if migrate:
        for name in DATA_ITEMS:
            src = os.path.join(current, name)
            if not os.path.exists(src):
                continue
            try:
                _copy_item(src, os.path.join(target, name))
                migrated.append(name)
            except Exception as e:
                errors.append(f"{name}: {type(e).__name__} {str(e)[:60]}")
        if "jobs.db" not in migrated and os.path.exists(os.path.join(current, "jobs.db")):
            raise ValueError("案卷数据库迁移失败：" + "；".join(errors)[:120])

    _save_custom_dir(target)
    return {"ok": True, "restart_required": True, "reset": False,
            "migrated": migrated, "errors": errors,
            "pending_dir": target, **storage_info()}
