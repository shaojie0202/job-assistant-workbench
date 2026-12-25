# -*- coding: utf-8 -*-
"""SQLite 本地存储：一案一 JD + 一简历，匹配、定制简历、模拟面试与人工阶段判定。"""

import os
import sqlite3
import json
from datetime import datetime

import paths
DB_PATH = paths.data_path("jobs.db")

# 新流程三阶段 + 跳过（人工判定流转）
STAGES = ["待投递", "已投递待面试", "已面试"]
STAGE_SKIP = "已跳过"
ALL_STATUSES = STAGES + [STAGE_SKIP]

JSON_FIELDS = {"jd_info", "jd_files", "resume_files", "match_detail", "tailored", "interview"}
RESUME_JSON_FIELDS = {"info", "files"}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
    CREATE TABLE IF NOT EXISTS cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT, company TEXT, salary TEXT, city TEXT,
        jd_text TEXT, jd_info TEXT, jd_source TEXT, jd_files TEXT,
        resume_text TEXT, resume_source TEXT, resume_files TEXT,
        match_score REAL, match_level TEXT, match_detail TEXT,
        tailored TEXT, tailored_markdown TEXT,
        interview TEXT,
        status TEXT DEFAULT '待投递',
        stage_updated_at TEXT,
        created_at TEXT, updated_at TEXT
    )
    """)
    c.execute("""
    CREATE TABLE IF NOT EXISTS resumes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT, title TEXT, years TEXT,
        text TEXT, info TEXT, source TEXT, files TEXT,
        created_at TEXT, updated_at TEXT
    )
    """)
    conn.commit()
    conn.close()


def _decode(row, json_fields=None):
    d = dict(row)
    for k in (json_fields if json_fields is not None else JSON_FIELDS):
        if k in d and isinstance(d.get(k), str):
            try:
                d[k] = json.loads(d[k])
            except Exception:
                pass
    return d


def create_case(jd_text: str, jd_info: dict | None = None, jd_source: str = "", jd_files: list | None = None) -> int:
    """第一步：录入 JD，创建案卷。"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    now = _now()
    info = jd_info or {}
    c.execute("""
    INSERT INTO cases (title, company, salary, city, jd_text, jd_info, jd_source, jd_files,
                       status, stage_updated_at, created_at, updated_at)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        info.get("title", ""), info.get("company", ""), info.get("salary", ""), info.get("city", ""),
        jd_text, json.dumps(info, ensure_ascii=False), jd_source, json.dumps(jd_files or [], ensure_ascii=False),
        "待投递", now, now, now,
    ))
    cid = c.lastrowid
    conn.commit()
    conn.close()
    return cid


def get_case(case_id: int) -> dict | None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
    conn.close()
    return _decode(row) if row else None


def list_cases(status: str | None = None, limit: int = 100) -> list:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    q = "SELECT * FROM cases WHERE 1=1"
    args = []
    if status:
        q += " AND status=?"
        args.append(status)
    q += " ORDER BY created_at DESC, id DESC LIMIT ?"
    args.append(limit)
    rows = conn.execute(q, args).fetchall()
    conn.close()
    return [_decode(r) for r in rows]


def update_case(case_id: int, **fields):
    """更新案卷字段；JSON 字段自动序列化。"""
    if not fields:
        return
    fields = dict(fields)
    fields["updated_at"] = _now()
    sets, args = [], []
    for k, v in fields.items():
        sets.append(f"{k}=?")
        args.append(json.dumps(v, ensure_ascii=False) if k in JSON_FIELDS and v is not None else v)
    args.append(case_id)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(f"UPDATE cases SET {', '.join(sets)} WHERE id=?", args)
    conn.commit()
    conn.close()


def set_status(case_id: int, status: str):
    """人工判定流转阶段。"""
    if status not in ALL_STATUSES:
        raise ValueError("无效阶段")
    update_case(case_id, status=status, stage_updated_at=_now())


def delete_case(case_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM cases WHERE id=?", (case_id,))
    conn.commit()
    conn.close()


# ==================== 简历库（识别后独立存储，供匹配时任选） ====================
def create_resume(text: str, info: dict | None = None, source: str = "", files: list | None = None) -> int:
    info = info or {}
    now = _now()
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
    INSERT INTO resumes (name, title, years, text, info, source, files, created_at, updated_at)
    VALUES (?,?,?,?,?,?,?,?,?)
    """, (
        str(info.get("name", "") or ""), str(info.get("title", "") or ""), str(info.get("years", "") or ""),
        text, json.dumps(info, ensure_ascii=False), source, json.dumps(files or [], ensure_ascii=False), now, now,
    ))
    rid = c.lastrowid
    conn.commit()
    conn.close()
    return rid


def get_resume(resume_id: int) -> dict | None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM resumes WHERE id=?", (resume_id,)).fetchone()
    conn.close()
    return _decode(row, RESUME_JSON_FIELDS) if row else None


def list_resumes(limit: int = 200) -> list:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM resumes ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [_decode(r, RESUME_JSON_FIELDS) for r in rows]


def update_resume(resume_id: int, **fields):
    if not fields:
        return
    fields = dict(fields)
    fields["updated_at"] = _now()
    sets, args = [], []
    for k, v in fields.items():
        sets.append(f"{k}=?")
        args.append(json.dumps(v, ensure_ascii=False) if k in RESUME_JSON_FIELDS and v is not None else v)
    args.append(resume_id)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(f"UPDATE resumes SET {', '.join(sets)} WHERE id=?", args)
    conn.commit()
    conn.close()


def delete_resume(resume_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM resumes WHERE id=?", (resume_id,))
    conn.commit()
    conn.close()


def stats():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    total = c.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    matched = c.execute("SELECT COUNT(*) FROM cases WHERE match_score IS NOT NULL").fetchone()[0]
    stages = {s: c.execute("SELECT COUNT(*) FROM cases WHERE status=?", (s,)).fetchone()[0] for s in STAGES}
    skipped = c.execute("SELECT COUNT(*) FROM cases WHERE status=?", (STAGE_SKIP,)).fetchone()[0]
    conn.close()
    return {
        "total": total, "matched": matched, "skipped": skipped,
        "待投递": stages["待投递"], "已投递待面试": stages["已投递待面试"], "已面试": stages["已面试"],
    }


def funnel():
    """漏斗（累计到达口径，层层递减）：JD录入 → 简历匹配 → 待投递 → 已投递待面试 → 已面试。"""
    s = stats()
    base = s["total"] or 1
    waiting = s["待投递"] + s["已投递待面试"] + s["已面试"]
    delivered = s["已投递待面试"] + s["已面试"]
    interviewed = s["已面试"]
    stages = [
        {"key": "JD录入", "count": s["total"], "rate": 100.0},
        {"key": "简历匹配", "count": s["matched"], "rate": round(s["matched"] / base * 100, 1)},
        {"key": "待投递", "count": waiting, "rate": round(waiting / base * 100, 1)},
        {"key": "已投递待面试", "count": delivered, "rate": round(delivered / base * 100, 1)},
        {"key": "已面试", "count": interviewed, "rate": round(interviewed / base * 100, 1)},
    ]
    return {"stages": stages, "stats": s, "stage_counts": {
        "待投递": s["待投递"], "已投递待面试": s["已投递待面试"], "已面试": s["已面试"]
    }}
