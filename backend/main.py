# -*- coding: utf-8 -*-
"""本地求职工作台：JD 导入/粘贴 → 简历匹配与定向修改 → PDF 导出 → 一对一模拟面试 → 人工判定流转。"""

import os
import sys
import base64

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import paths
import db
import ai_client
import baidu_ocr
import ingest
import resume_editor
import resume_pdf
import interview

BASE_DIR = paths.APP_DIR
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
EXPORT_DIR = paths.data_path("exports")

app = FastAPI(title="智能求职工作台")
db.init_db()
os.makedirs(EXPORT_DIR, exist_ok=True)


@app.middleware("http")
async def no_cache(request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith(("/static/", "/exports/")) or request.url.path == "/":
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


class UrlReq(BaseModel):
    url: str


class ImagesReq(BaseModel):
    images: list[str]


class FileB64Req(BaseModel):
    filename: str
    content: str


class IngestBeginReq(BaseModel):
    filename: str
    size: int = 0


class IngestChunkReq(BaseModel):
    task_id: str
    offset: int
    data: str


class IngestTaskReq(BaseModel):
    task_id: str


class LocalPathReq(BaseModel):
    path: str


class CaseReq(BaseModel):
    jd_text: str
    jd_info: dict | None = None
    jd_source: str = ""
    jd_files: list | None = None


class ResumeReq(BaseModel):
    resume_text: str
    resume_source: str = ""
    resume_files: list | None = None
    ai: bool = True


class ResumeCreateReq(BaseModel):
    text: str
    name: str = ""
    source: str = ""
    files: list | None = None
    ai: bool = True


class ResumeUpdateReq(BaseModel):
    name: str | None = None
    title: str | None = None
    years: str | None = None
    text: str | None = None
    info: dict | None = None


class MatchReq(BaseModel):
    resume_id: int | None = None
    resume_text: str = ""
    ai: bool = True


class StatusReq(BaseModel):
    status: str


class AIConfigReq(BaseModel):
    provider: str = "local"
    local: dict | None = None
    api: dict | None = None
    keys: dict | None = None
    ocr: dict | None = None
    temperature: float = 0.3


class OCRTestReq(BaseModel):
    api_key: str = ""
    secret_key: str = ""
    endpoint: str = "accurate"


class StorageReq(BaseModel):
    path: str = ""
    migrate: bool = True


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
app.mount("/exports", StaticFiles(directory=EXPORT_DIR), name="exports")


# ==================== 模型设置 ====================
@app.get("/api/providers")
def providers():
    cfg = ai_client.load_config()
    safe = dict(cfg)
    ocr = dict(cfg.get("ocr") or {})
    ocr["baidu_api_key"] = "已配置" if ocr.get("baidu_api_key") else ""
    ocr["baidu_secret_key"] = "已配置" if ocr.get("baidu_secret_key") else ""
    safe["ocr"] = ocr
    return {
        "providers": ai_client.list_providers(),
        "config": safe,
        "ocr_endpoints": [{"key": k, "name": v[0]} for k, v in baidu_ocr.ENDPOINTS.items()],
        "local_models": ai_client.list_local_models(),
        "has_vision": ai_client.has_vision(cfg),
    }


@app.get("/api/ai/config")
def get_ai_config():
    cfg = ai_client.load_config()
    safe = dict(cfg)
    safe["keys"] = {k: ("已配置" if v else "") for k, v in (cfg.get("keys") or {}).items()}
    if safe.get("api", {}).get("api_key"):
        safe["api"]["api_key_set"] = True
        safe["api"]["api_key"] = ""
    else:
        safe["api"]["api_key_set"] = False
    ocr = dict(cfg.get("ocr") or {})
    ocr["baidu_api_key_set"] = bool(ocr.get("baidu_api_key"))
    ocr["baidu_secret_key_set"] = bool(ocr.get("baidu_secret_key"))
    ocr["baidu_api_key"] = ""
    ocr["baidu_secret_key"] = ""
    safe["ocr"] = ocr
    safe["ocr_endpoints"] = [{"key": k, "name": v[0]} for k, v in baidu_ocr.ENDPOINTS.items()]
    safe["providers"] = ai_client.list_providers()
    safe["local_models"] = ai_client.list_local_models()
    safe["has_vision"] = ai_client.has_vision(cfg)
    return safe


@app.post("/api/ai/config")
def set_ai_config(req: AIConfigReq):
    if req.provider not in ai_client.PROVIDERS:
        raise HTTPException(400, "未知模型平台")
    cfg = ai_client.load_config()
    cfg["provider"] = req.provider
    if req.local:
        cfg["local"].update(req.local)
    if req.api:
        for k, v in req.api.items():
            if k == "api_key" and (v == "" or v is None or v == "已配置"):
                continue
            cfg["api"][k] = v
    if req.keys is not None:
        for k, v in req.keys.items():
            if v and v != "已配置":
                cfg.setdefault("keys", {})[k] = v
    if req.ocr:
        ocr = cfg.setdefault("ocr", {})
        for k, v in req.ocr.items():
            if k in ("baidu_api_key", "baidu_secret_key") and (not v or v == "已配置"):
                continue  # 留空或「已配置」时保留原密钥，避免覆盖
            ocr[k] = v
    cfg["temperature"] = req.temperature
    ai_client.save_config(cfg)
    safe = dict(cfg)
    api_safe = dict(cfg.get("api") or {})
    if api_safe.get("api_key"):
        api_safe["api_key"] = "已配置"
    safe["api"] = api_safe
    ocr_safe = dict(cfg.get("ocr") or {})
    ocr_safe["baidu_api_key"] = "已配置" if ocr_safe.get("baidu_api_key") else ""
    ocr_safe["baidu_secret_key"] = "已配置" if ocr_safe.get("baidu_secret_key") else ""
    safe["ocr"] = ocr_safe
    return {"ok": True, "config": safe, "has_vision": ai_client.has_vision(cfg)}


@app.post("/api/ai/test")
def test_ai():
    return ai_client.test_connection()


@app.post("/api/ocr/test")
def test_baidu_ocr(req: OCRTestReq):
    """测试百度 OCR 凭据与接口连通性；留空则使用已保存的配置。"""
    cfg = ai_client.load_config().get("ocr") or {}
    ak = (req.api_key or "").strip() or str(cfg.get("baidu_api_key") or "")
    sk = (req.secret_key or "").strip() or str(cfg.get("baidu_secret_key") or "")
    ep = (req.endpoint or "").strip() or str(cfg.get("baidu_endpoint") or "accurate")
    return baidu_ocr.test_connection(ak, sk, ep)


# ==================== 数据存储位置设置 ====================
@app.get("/api/storage")
def get_storage():
    """当前数据目录、默认目录、是否自定义等。"""
    return paths.storage_info()


@app.post("/api/storage")
def set_storage(req: StorageReq):
    """设置自定义数据目录（path 留空则恢复默认）；默认把现有数据复制到新目录。重启后生效。"""
    try:
        return paths.apply_storage_dir(req.path, migrate=req.migrate)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except OSError as e:
        raise HTTPException(500, f"写入设置失败：{e}")


@app.post("/api/storage/open")
def open_storage_dir(req: StorageReq):
    """在资源管理器中打开指定目录（留空打开当前数据目录）。"""
    target = (req.path or "").strip() or paths.data_dir()
    try:
        os.makedirs(target, exist_ok=True)
        if os.name == "nt":
            os.startfile(target)  # noqa: S606 - 本地应用，用户主动点击
        else:
            import subprocess
            subprocess.Popen(["xdg-open", target])
        return {"ok": True, "path": target}
    except Exception as e:
        raise HTTPException(400, f"无法打开目录：{type(e).__name__} {str(e)[:80]}")


# ==================== 内容导入 ====================
@app.post("/api/ingest/file")
def ingest_file(file: UploadFile = File(...)):
    # 使用同步路由，FastAPI 会在线程池执行 OCR，避免阻塞事件循环导致界面假死
    content = file.file.read()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(400, "文件超过 20MB")
    return ingest.extract_from_file(file.filename or "", content)


@app.post("/api/ingest/file_b64")
def ingest_file_b64(req: FileB64Req):
    """与粘贴图片共用 JSON/fetch 通道，绕开 WebView2 下 FormData/XHR 上传回调卡住的问题。"""
    try:
        content = base64.b64decode(req.content.split(",", 1)[-1] if "," in req.content else req.content)
    except Exception:
        raise HTTPException(400, "文件内容编码异常，请重新选择文件")
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(400, "文件超过 20MB")
    return ingest.extract_from_file(req.filename or "", content)


@app.post("/api/ingest/begin")
def ingest_begin(req: IngestBeginReq):
    """分块上传：第 1 步，创建任务并立即返回 task_id。"""
    if req.size > 20 * 1024 * 1024:
        raise HTTPException(400, "文件超过 20MB")
    return {"task_id": ingest.begin_task(req.filename, req.size)}


@app.post("/api/ingest/chunk")
def ingest_chunk(req: IngestChunkReq):
    """分块上传：第 2 步，追加一个小分片，立即返回累计字节数。"""
    try:
        data = base64.b64decode(req.data.split(",", 1)[-1] if "," in req.data else req.data)
        received = ingest.append_chunk(req.task_id, int(req.offset), data)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "分片编码异常")
    return {"received": received}


@app.post("/api/ingest/finish")
def ingest_finish(req: IngestTaskReq):
    """分块上传：第 3 步，触发后台识别并立即返回（不等待 OCR）。"""
    try:
        return ingest.finish_task(req.task_id)
    except KeyError as e:
        raise HTTPException(400, str(e))


@app.get("/api/ingest/task/{task_id}")
def ingest_task(task_id: str):
    """分块上传：第 4 步，短 GET 轮询识别状态与结果。"""
    return ingest.task_state(task_id)


@app.post("/api/ingest/local_path")
def ingest_local_path(req: LocalPathReq):
    """原生文件对话框选中本地路径后，后端直接读取并后台识别，不经前端上传大文件。"""
    p = os.path.abspath(req.path)
    if not os.path.isfile(p):
        raise HTTPException(400, "文件不存在或无法访问")
    if os.path.getsize(p) > 20 * 1024 * 1024:
        raise HTTPException(400, "文件超过 20MB")
    return {"task_id": ingest.start_local_file_task(p)}


@app.get("/api/ingest/last")
def ingest_last():
    """返回服务端最近一次文件解析结果，用于前端页面异常后自动恢复。"""
    return ingest.last_ingest()


@app.post("/api/ingest/image")
def ingest_image(req: ImagesReq):
    return ingest.extract_from_images(req.images[:8])


@app.post("/api/ingest/url")
def ingest_url(req: UrlReq):
    return ingest.extract_from_url(req.url)


# ==================== 案卷：JD → 简历 → 匹配 → 面试 → 人工判定 ====================
@app.post("/api/cases")
def create_case(req: CaseReq):
    text = (req.jd_text or "").strip()
    if len(text) < 10:
        raise HTTPException(400, "JD 内容太短，请导入或粘贴完整职位描述")
    info = ingest.parse_jd(text, use_ai=True)
    if req.jd_info:
        info.update({k: v for k, v in req.jd_info.items() if v})
    cid = db.create_case(text, info, req.jd_source, req.jd_files)
    return {"ok": True, "case": db.get_case(cid), "jd_info": info}


@app.get("/api/cases")
def list_cases(status: str = "", limit: int = 100):
    return {"cases": db.list_cases(status or None, limit), "stats": db.stats()}


@app.get("/api/case/{case_id}")
def get_case(case_id: int):
    c = db.get_case(case_id)
    if not c:
        raise HTTPException(404, "案卷不存在")
    return c


@app.put("/api/case/{case_id}")
def update_case_info(case_id: int, req: dict):
    """修改案卷的岗位结构化信息。"""
    c = db.get_case(case_id)
    if not c:
        raise HTTPException(404, "案卷不存在")
    info = dict(c.get("jd_info") or {})
    info.update({k: v for k, v in req.items() if v is not None})
    fields = {"jd_info": info}
    for k in ("title", "company", "salary", "city"):
        if k in req:
            fields[k] = str(req[k] or "")
    db.update_case(case_id, **fields)
    return {"ok": True, "case": db.get_case(case_id)}


@app.delete("/api/case/{case_id}")
def delete_case(case_id: int):
    db.delete_case(case_id)
    return {"ok": True}


# ==================== 简历库（导入 → 识别 → 供匹配任选） ====================
@app.get("/api/resumes")
def list_resumes():
    return {"resumes": db.list_resumes()}


@app.post("/api/resumes")
def create_resume(req: ResumeCreateReq):
    text = (req.text or "").strip()
    if len(text) < 20:
        raise HTTPException(400, "简历内容太短，请导入或粘贴完整简历")
    info = ingest.parse_resume(text, use_ai=req.ai)
    if req.name.strip():
        info["name"] = req.name.strip()
    rid = db.create_resume(text, info, req.source, req.files)
    return {"ok": True, "resume": db.get_resume(rid)}


@app.get("/api/resumes/{resume_id}")
def get_resume(resume_id: int):
    r = db.get_resume(resume_id)
    if not r:
        raise HTTPException(404, "简历不存在")
    return {"resume": r}


@app.put("/api/resumes/{resume_id}")
def update_resume(resume_id: int, req: ResumeUpdateReq):
    r = db.get_resume(resume_id)
    if not r:
        raise HTTPException(404, "简历不存在")
    fields = {k: v for k, v in req.model_dump().items() if v is not None}
    if "info" in fields:
        info = dict(r.get("info") or {})
        info.update(fields.pop("info"))
        fields["info"] = info
        for k in ("name", "title", "years"):
            if k in info:
                fields[k] = str(info[k] or "")
    db.update_resume(resume_id, **fields)
    return {"ok": True, "resume": db.get_resume(resume_id)}


@app.delete("/api/resumes/{resume_id}")
def delete_resume(resume_id: int):
    db.delete_resume(resume_id)
    return {"ok": True}


def _run_match(case_id: int, text: str, source: str = "", files: list | None = None, ai: bool = True):
    """匹配打分 → 针对 JD 定向修改 → 落到案卷。"""
    c = db.get_case(case_id)
    if not c:
        raise HTTPException(404, "案卷不存在")
    text = (text or "").strip()
    if len(text) < 20:
        raise HTTPException(400, "简历内容太短，请导入或粘贴完整简历")
    m = resume_editor.match(c["jd_text"], c.get("jd_info") or {}, text)
    t = resume_editor.tailor(c["jd_text"], c.get("jd_info") or {}, text, m, use_ai=ai)
    db.update_case(
        case_id,
        resume_text=text, resume_source=source, resume_files=files or [],
        match_score=m["score"], match_level=m["level"], match_detail=m["detail"],
        tailored=t["tailored"], tailored_markdown=t["markdown"],
    )
    return {
        "ok": True, "case": db.get_case(case_id), "match": m,
        "tailored": t["tailored"], "markdown": t["markdown"],
        "used_ai": t["used_ai"], "ai_error": t.get("ai_error"),
    }


@app.post("/api/case/{case_id}/resume")
def apply_resume(case_id: int, req: ResumeReq):
    """兼容旧流程：直接在案卷中导入简历并匹配。"""
    return _run_match(case_id, req.resume_text, req.resume_source, req.resume_files, req.ai)


@app.post("/api/case/{case_id}/match")
def match_case_with_resume(case_id: int, req: MatchReq):
    """新流程：选择「已抽取岗位（案卷）」+「已识别简历（简历库）」进行匹配。"""
    if req.resume_id:
        r = db.get_resume(req.resume_id)
        if not r:
            raise HTTPException(404, "所选简历不存在")
        return _run_match(case_id, r["text"], "resume_library:" + str(req.resume_id),
                          r.get("files"), req.ai)
    return _run_match(case_id, req.resume_text, "manual", [], req.ai)


@app.post("/api/case/{case_id}/rematch")
def rematch(case_id: int):
    """按当前匹配算法重新计算该案卷的匹配分与命中依据。"""
    c = db.get_case(case_id)
    if not c or not c.get("resume_text"):
        raise HTTPException(400, "请先导入简历")
    m = resume_editor.match(c["jd_text"], c.get("jd_info") or {}, c["resume_text"])
    db.update_case(case_id, match_score=m["score"], match_level=m["level"], match_detail=m["detail"])
    return {"ok": True, "case": db.get_case(case_id), "match": m}


@app.post("/api/case/{case_id}/retailor")
def retailor(case_id: int, ai: bool = True):
    c = db.get_case(case_id)
    if not c or not c.get("resume_text"):
        raise HTTPException(400, "请先导入简历")
    m = {"score": c.get("match_score"), "level": c.get("match_level"), "detail": c.get("match_detail") or {}}
    t = resume_editor.tailor(c["jd_text"], c.get("jd_info") or {}, c["resume_text"], m, use_ai=ai)
    db.update_case(case_id, tailored=t["tailored"], tailored_markdown=t["markdown"])
    return {"ok": True, "case": db.get_case(case_id), "used_ai": t["used_ai"], "ai_error": t.get("ai_error")}


@app.get("/api/case/{case_id}/pdf")
def export_pdf(case_id: int):
    c = db.get_case(case_id)
    if not c or not c.get("tailored"):
        raise HTTPException(400, "请先完成简历匹配与修改")
    return {"ok": True, **resume_pdf.export_pdf(c["tailored"], case_id)}


@app.get("/api/case/{case_id}/interview")
def get_interview(case_id: int, ai: bool = True, refresh: bool = False, company: str = ""):
    """JD（主）+ 联网公司现状（辅）+ 修改后简历素材 → 一对一模拟面试。"""
    c = db.get_case(case_id)
    if not c:
        raise HTTPException(404, "案卷不存在")
    if not c.get("tailored") and not c.get("resume_text"):
        raise HTTPException(400, "请先导入简历完成匹配")
    info = dict(c.get("jd_info") or {})
    if company and company.strip():
        info["company"] = company.strip()
        db.update_case(case_id, company=company.strip(), jd_info=info)
    tailored = c.get("tailored") or {"target_title": c.get("title", ""), "summary": "", "advantages": [], "experiences": []}
    result = interview.generate(
        c["jd_text"], info, tailored, case_id,
        use_ai=ai, refresh=refresh, force_research=refresh,
    )
    db.update_case(case_id, interview=result)
    return result


class AskReq(BaseModel):
    question: str
    case_id: int | None = None
    history: list[dict] = []
    use_context: bool = True


@app.post("/api/interview/ask")
def custom_interview_ask(req: AskReq):
    """模拟面试自定义问答：用当前配置的本地模型或 API 直接回答个性化问题。"""
    q = (req.question or "").strip()
    if not q:
        raise HTTPException(400, "请输入问题")
    c = db.get_case(req.case_id) if req.case_id else None
    if req.case_id and not c:
        raise HTTPException(404, "案卷不存在")
    try:
        if c:
            info = dict(c.get("jd_info") or {})
            tailored = c.get("tailored") or {
                "target_title": c.get("title", ""), "summary": "", "advantages": [], "experiences": [],
            }
            research = (c.get("interview") or {}).get("company_research")
            return interview.answer_custom_question(
                q, req.history, c.get("jd_text", ""), info, tailored, research, req.use_context,
            )
        return interview.answer_custom_question(q, req.history, use_context=False)
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/case/{case_id}/status")
def update_status(case_id: int, req: StatusReq):
    """人工判定是否进入下一阶段。"""
    if req.status not in db.ALL_STATUSES:
        raise HTTPException(400, "无效阶段")
    db.set_status(case_id, req.status)
    return {"ok": True, "case": db.get_case(case_id), "stats": db.stats()}


# ==================== 看板 ====================
@app.get("/api/dashboard")
def dashboard():
    return {"funnel": db.funnel(), "stats": db.stats(), "cases": db.list_cases(limit=100)}
