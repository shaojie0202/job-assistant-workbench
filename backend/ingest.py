# -*- coding: utf-8 -*-
"""内容导入与提取：Word / PDF / 网址 / 图片 / 粘贴文字与图片。

统一输出纯文本，供 JD 解析与简历匹配使用。
图片识别优先视觉模型；无视觉模型或调用失败时自动回退本地离线 OCR（RapidOCR）。
"""

import os
import io
import re
import json
import time
import base64
import threading
import uuid
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

import ai_client
import baidu_ocr
import paths

UPLOAD_DIR = paths.data_path("uploads")

TEXT_EXTS = {".txt", ".md", ".markdown", ".csv"}
DOC_EXTS = {".docx", ".doc"}
PDF_EXTS = {".pdf"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

OCR_PROMPT = (
    "请准确识别图片中的全部文字内容，按原有排版顺序输出纯文本，"
    "保留标题、列表编号、公司名称、职位、薪资、要求、工作经历等原始信息。"
    "不要总结、不要改写、不要添加解释，只输出识别出的文字。"
)


def _save_upload(content: bytes, filename: str) -> str:
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    safe = re.sub(r"[^\w.\-一-龥]", "_", os.path.basename(filename or "upload.bin"))
    path = os.path.join(UPLOAD_DIR, f"{os.urandom(4).hex()}_{safe}")
    with open(path, "wb") as f:
        f.write(content)
    return path


OCR_MAX_SIDE = 3200        # 视觉模型通道的长边上限（仅真正超大图才缩放）
OCR_STRIP_HEIGHT = 2200    # 本地 OCR 长图切条高度：保持原宽度，绝不压缩汉字
OCR_STRIP_OVERLAP = 100    # 相邻条带重叠，防止切断行
PDF_OCR_DPI = 200          # 扫描件/图片型 PDF 渲染精度（130dpi 汉字太小易错）
PDF_OCR_MAX_PAGES = 10

# 内存缓存最近一次文件解析结果（不落盘）：前端页面异常时重开可自动恢复
_LAST_INGEST = {}


def last_ingest() -> dict:
    return dict(_LAST_INGEST)


def _record_last_ingest(result: dict):
    if result.get("text"):
        _LAST_INGEST.clear()
        _LAST_INGEST.update({
            "filename": result.get("filename", ""),
            "text": result.get("text", ""),
            "note": result.get("note", ""),
            "time": time.time(),
        })


# ==================== 分块上传 + 后台识别任务 ====================
# WebView2 对大 POST 请求存在响应回调不触发的问题：拆成每次 <=256KB 小块，
# 服务端后台线程做 OCR，前端用短 GET 轮询结果。任务仅存内存，不落盘私人数据。
_UPLOAD_TASKS = {}
_TASK_LOCK = threading.Lock()


def _purge_old_tasks():
    now = time.time()
    for tid, t in list(_UPLOAD_TASKS.items()):
        if now - t["started"] > 3600:
            try:
                os.remove(t["path"])
            except Exception:
                pass
            _UPLOAD_TASKS.pop(tid, None)


def begin_task(filename: str, size: int = 0) -> str:
    """开始一次分块上传，返回 task_id。"""
    _purge_old_tasks()
    tid = uuid.uuid4().hex
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    path = os.path.join(UPLOAD_DIR, f"task_{tid}.bin")
    with _TASK_LOCK:
        _UPLOAD_TASKS[tid] = {
            "id": tid, "filename": filename or "", "size": int(size or 0),
            "path": path, "received": 0, "status": "uploading",
            "text": "", "note": "", "image_count": 0, "time": 0, "error": "",
            "started": time.time(),
        }
    return tid


def append_chunk(task_id: str, offset: int, data: bytes) -> int:
    """按 offset 顺序追加分片，返回累计已接收字节数。"""
    with _TASK_LOCK:
        t = _UPLOAD_TASKS.get(task_id)
        if not t:
            raise KeyError("上传任务不存在或已过期")
        if offset != t["received"]:
            raise ValueError("分片顺序不正确，请重新选择文件")
        if len(data) > 1024 * 1024:
            raise ValueError("分片过大")
        with open(t["path"], "ab") as f:
            f.write(data)
        t["received"] += len(data)
        return t["received"]


def task_state(task_id: str) -> dict:
    with _TASK_LOCK:
        t = _UPLOAD_TASKS.get(task_id)
    if not t:
        return {"status": "expired"}
    return {k: t[k] for k in ("id", "filename", "size", "received", "status",
                              "text", "note", "image_count", "time", "error")}


def _process_task(t: dict):
    try:
        with open(t["path"], "rb") as f:
            content = f.read()
        res = extract_from_file(t["filename"], content)
        with _TASK_LOCK:
            t.update({
                "status": "done", "text": res.get("text", ""),
                "note": res.get("note", ""), "image_count": res.get("image_count", 0),
                "time": time.time(),
            })
    except Exception as e:
        with _TASK_LOCK:
            t.update({"status": "error", "error": str(e)[:200]})
    finally:
        try:
            os.remove(t["path"])
        except Exception:
            pass


def finish_task(task_id: str) -> dict:
    """文件接收完毕，后台线程开始识别，立即返回当前状态。"""
    with _TASK_LOCK:
        t = _UPLOAD_TASKS.get(task_id)
        if not t:
            raise KeyError("上传任务不存在或已过期")
        if t["status"] == "uploading":
            t["status"] = "processing"
        else:
            return task_state(task_id)
    threading.Thread(target=_process_task, args=(t,), daemon=True).start()
    return task_state(task_id)


def start_local_file_task(path: str) -> str:
    """由原生文件对话框选中的本地路径直接创建后台识别任务，无需前端上传文件内容。"""
    _purge_old_tasks()
    tid = uuid.uuid4().hex
    name = os.path.basename(path)
    with _TASK_LOCK:
        _UPLOAD_TASKS[tid] = {
            "id": tid, "filename": name, "size": os.path.getsize(path),
            "path": "", "received": 0, "status": "processing",
            "text": "", "note": "", "image_count": 0, "time": 0, "error": "",
            "started": time.time(),
        }

    def _run():
        try:
            with open(path, "rb") as f:
                content = f.read()
            res = extract_from_file(name, content)
            with _TASK_LOCK:
                _UPLOAD_TASKS[tid].update({
                    "status": "done", "text": res.get("text", ""),
                    "note": res.get("note", ""),
                    "image_count": res.get("image_count", 0),
                    "time": time.time(),
                })
        except Exception as e:
            with _TASK_LOCK:
                _UPLOAD_TASKS[tid].update({"status": "error", "error": str(e)[:200]})

    threading.Thread(target=_run, daemon=True).start()
    return tid


def _fit_ocr_size(im):
    """把超长图等比缩到长边不超过 OCR_MAX_SIDE；普通图片保持原样。"""
    from PIL import Image
    longest = max(im.size)
    if longest > OCR_MAX_SIDE:
        ratio = OCR_MAX_SIDE / longest
        im = im.resize((max(1, int(im.width * ratio)), max(1, int(im.height * ratio))), Image.LANCZOS)
    return im


def _img_to_jpeg_b64(content: bytes) -> str:
    """把任意图片统一转 JPEG base64，超大图等比缩小，便于视觉模型与 OCR 处理。"""
    from PIL import Image
    im = Image.open(io.BytesIO(content))
    if im.mode in ("RGBA", "P", "LA"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    im = _fit_ocr_size(im)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode("ascii")


_OCR_ENGINE = None


def _get_local_ocr():
    """懒加载本地离线 OCR 引擎（RapidOCR，中英文，无需 API Key）。"""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _to_rgb(im):
    """透明/调色板图统一铺白底转 RGB。"""
    from PIL import Image
    if im.mode in ("RGBA", "P", "LA"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return im.convert("RGB")


def _split_tall_image(im):
    """长图按原宽度横向切条，绝不等比缩小汉字；宽度过大时才等比收窄。"""
    from PIL import Image
    if im.width > 2000:
        r = 2000 / im.width
        im = im.resize((2000, int(im.height * r)), Image.LANCZOS)
    if im.height <= OCR_STRIP_HEIGHT + 200:
        return [im]
    strips, y, step = [], 0, OCR_STRIP_HEIGHT - OCR_STRIP_OVERLAP
    while y < im.height:
        bottom = min(im.height, y + OCR_STRIP_HEIGHT)
        strips.append(im.crop((0, y, im.width, bottom)))
        if bottom >= im.height:
            break
        y += step
    return strips


def _enhance_for_ocr(im):
    """轻度对比度提升与锐化，改善截图/拍照中文字笔画清晰度。"""
    from PIL import Image, ImageEnhance, ImageFilter
    if im.width < 900 and im.height < 600:
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.12)
    return im.filter(ImageFilter.UnsharpMask(radius=1.0, percent=130, threshold=3))


def _order_lines(res) -> list:
    """按 OCR 检测框高度自适应行聚类，行内按横坐标排序，避免固定 14px 阈值误断行。"""
    items, heights = [], []
    for box, txt, _ in res or []:
        if not txt or not str(txt).strip():
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        heights.append(max(ys) - min(ys))
        items.append((sum(ys) / len(ys), min(xs), str(txt).strip()))
    if not items:
        return []
    heights.sort()
    tol = max(8.0, heights[len(heights) // 2] * 0.55)
    items.sort(key=lambda t: t[0])
    lines, cur_y, cur = [], None, []
    for yc, x0, txt in items:
        if cur_y is None or abs(yc - cur_y) > tol:
            if cur:
                cur.sort(key=lambda t: t[1])
                lines.append(" ".join(t[2] for t in cur))
            cur_y, cur = yc, [(yc, x0, txt)]
        else:
            cur.append((yc, x0, txt))
    if cur:
        cur.sort(key=lambda t: t[1])
        lines.append(" ".join(t[2] for t in cur))
    return lines


def _as_image_bytes(images: list) -> list:
    """统一把原始 bytes 或 base64 字符串转成原始图片字节。"""
    out = []
    for it in images:
        if isinstance(it, bytes):
            out.append(it)
        else:
            s = str(it).split(",", 1)[-1] if "," in str(it) else str(it)
            try:
                out.append(base64.b64decode(s))
            except Exception:
                pass
    return out


def _merge_wrapped_lines(text: str) -> str:
    """合并截图宽度造成的正文硬折行，保留头部标签、编号条目与小标题。"""
    END_PUNCT = set("。！？；：!?;:）)】》」』\"'…")
    START_MARK = re.compile(r"^(?:\d{1,2}\s*[.、)]|[•\-*·]|[一二三四五六七八九十]+[、.])")
    SHORT_HEAD = re.compile(r"^[\u4e00-\u9fa5A-Za-z0-9 /·]{2,14}[:：]$")
    SECTION = re.compile(r"^(?:工作职责|岗位职责|任职要求|岗位要求|职位描述|职位亮点|公司信息|"
                         r"公司介绍|福利待遇|工作内容|工作内容及要求|应聘要求|薪资福利)")
    out = []
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if out:
            prev = out[-1]
            last = prev[-1] if prev else ""
            is_item = bool(START_MARK.match(prev)) or last in "，、,；;"
            label_like = ("：" in prev or "·" in prev or "：" in s or "·" in s
                          or len(prev) <= 16 or len(s) <= 3)
            need_space = re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s)
            if (is_item and last not in END_PUNCT and not label_like
                    and not START_MARK.match(s) and not SHORT_HEAD.match(s)
                    and not SECTION.match(s) and len(prev) + len(s) <= 240):
                out[-1] = prev + (" " if need_space else "") + s
                continue
        out.append(s)
    return "\n".join(out)


def _append_unique_lines(all_lines: list, new_lines: list):
    """去除相邻条带重叠区造成的重复行。"""
    for line in new_lines:
        if all_lines and (line == all_lines[-1] or
                          (len(line) >= 8 and (line in all_lines[-1] or all_lines[-1] in line))):
            continue
        all_lines.append(line)


def _local_ocr(images: list) -> str:
    """本地离线 OCR：长图切条保持原始字号 + 轻度增强 + 自适应行排序。"""
    import numpy as np
    from PIL import Image

    ocr = _get_local_ocr()
    all_lines = []
    for raw in _as_image_bytes(images):
        im = _to_rgb(Image.open(io.BytesIO(raw)))
        for strip in _split_tall_image(im):
            res, _ = ocr(np.array(_enhance_for_ocr(strip)))
            _append_unique_lines(all_lines, _order_lines(res))
    return _merge_wrapped_lines("\n".join(all_lines))


def _baidu_ocr(images: list, cfg: dict) -> str:
    """百度 OCR：长图按原宽度切条逐条送云端识别，失败时抛错由上层回退。"""
    from PIL import Image

    ocfg = cfg.get("ocr") or {}
    ak = str(ocfg.get("baidu_api_key") or "").strip()
    sk = str(ocfg.get("baidu_secret_key") or "").strip()
    ep = str(ocfg.get("baidu_endpoint") or "accurate")
    all_lines = []
    for raw in images:
        im = _to_rgb(Image.open(io.BytesIO(raw)))
        for strip in _split_tall_image(im):
            buf = io.BytesIO()
            strip.save(buf, format="JPEG", quality=92)
            text = baidu_ocr.recognize(buf.getvalue(), ak, sk, ep)
            _append_unique_lines(all_lines, [x.strip() for x in text.splitlines() if x.strip()])
    return _merge_wrapped_lines("\n".join(all_lines))


def _ocr_images(images: list, cfg=None) -> tuple[str, str]:
    """按设置选择 OCR 引擎：百度 OCR（可选）→ 视觉模型 → 高清分块本地 OCR。返回 (text, note)。"""
    cfg = cfg or ai_client.load_config()
    raws = _as_image_bytes(images)
    if not raws:
        return "", "未识别到图片"

    ocr_cfg = cfg.get("ocr") or {}
    baidu_err = ""
    if ocr_cfg.get("engine") == "baidu":
        try:
            text = _baidu_ocr(raws, cfg)
            if text and text.strip():
                return text.strip(), "ℹ️ 已使用百度 OCR 识别，可核对后编辑。"
            baidu_err = "百度 OCR 未识别到文字"
        except Exception as e:
            baidu_err = str(e)[:160]

    if ai_client.has_vision(cfg):
        try:
            b64s = [_img_to_jpeg_b64(r) for r in raws]
            text = ai_client.vision_chat(OCR_PROMPT, b64s, cfg)
            if text and text.strip():
                note = f"ℹ️ 百度 OCR 不可用（{baidu_err}），已改用视觉模型识别。" if baidu_err else ""
                return text.strip(), note
        except Exception:
            pass  # 视觉模型不可用时自动回退本地 OCR

    try:
        text = _local_ocr(raws)
    except Exception as e:
        return "", f"图片识别失败：{str(e)[:160]}。请尝试重新截图或直接粘贴文字。"

    if text:
        note = (f"ℹ️ 百度 OCR 不可用（{baidu_err}），已自动回退本地高清 OCR。" if baidu_err
                else "ℹ️ 已使用高清分块本地 OCR 识别（长图不压缩），可核对后编辑；切换视觉模型可进一步提升复杂排版识别精度。")
        return text, note
    return "", "未从图片中识别到文字，请换一张更清晰的截图，或直接粘贴文字。"


def _read_docx(content: bytes) -> str:
    import docx
    d = docx.Document(io.BytesIO(content))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pdf(content: bytes) -> tuple[str, list]:
    """读取 PDF 文本；文本层稀薄（扫描件/截图型 PDF）时按 200dpi 渲染页码图供 OCR。"""
    import pdfplumber
    texts = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            texts.append(page.extract_text() or "")
    text = "\n".join(texts).strip()
    # 平均每页 >= 40 字才认为文本层完整，避免图文混排时漏掉正文图片
    if len(text) >= 120 and len(text) / max(len(texts), 1) >= 40:
        return text, []
    import pymupdf
    images = []
    doc = pymupdf.open(stream=content, filetype="pdf")
    for i in range(min(len(doc), PDF_OCR_MAX_PAGES)):
        pix = doc[i].get_pixmap(dpi=PDF_OCR_DPI)
        images.append(pix.tobytes("png"))
    doc.close()
    return ("" if len(text) < 120 else text), images


def extract_from_file(filename: str, content: bytes) -> dict:
    """从上传文件提取文本。返回 {text, note, filename, ext, saved_path}。"""
    ext = os.path.splitext(filename or "")[1].lower()
    saved = _save_upload(content, filename or "upload.bin")
    text, note, images = "", "", []

    try:
        if ext in TEXT_EXTS:
            text = content.decode("utf-8", errors="replace")
        elif ext == ".docx":
            text = _read_docx(content)
        elif ext == ".doc":
            # 老版 .doc 无 python-docx 支持，尝试按文本粗提取
            text = content.decode("utf-8", errors="ignore")
            text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)
            if len(text.strip()) < 30:
                note = "旧版 .doc 解析有限，建议另存为 .docx 后再导入，或直接粘贴文字。"
        elif ext in PDF_EXTS:
            text, images = _read_pdf(content)
        elif ext in IMG_EXTS:
            images = [content]
        else:
            note = f"暂不支持 {ext or '未知'} 格式，支持 Word(.docx)、PDF、图片及文字粘贴。"
    except Exception as e:
        note = f"文件解析失败：{str(e)[:160]}"

    if images:
        ocr_text, ocr_note = _ocr_images(images)
        if ocr_text:
            text = (text + "\n" + ocr_text).strip()
        if ocr_note:
            note = (note + " " + ocr_note).strip()

    result = {
        "text": text.strip(),
        "note": note,
        "filename": filename or "",
        "ext": ext,
        "saved_path": saved,
        "image_count": len(images),
    }
    _record_last_ingest(result)
    return result


def extract_from_images(images: list) -> dict:
    """从粘贴/上传的图片列表提取文本（base64 字符串列表）。"""
    b64s = []
    for img in images:
        s = img.split(",", 1)[-1] if "," in img else img
        b64s.append(s)
    text, note = _ocr_images(b64s)
    return {"text": text.strip(), "note": note, "image_count": len(b64s)}


def extract_from_url(url: str) -> dict:
    """从网址抓取正文（招聘页 / 在线简历页）。"""
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return {"text": "", "note": "请输入有效的 http/https 网址", "url": url}
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}
        r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or r.encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
            tag.decompose()
        # 优先正文容器
        body = None
        for sel in ["article", "main", ".job-detail", ".job_desc", ".description", ".content", "#content"]:
            body = soup.select_one(sel)
            if body and len(body.get_text(" ", strip=True)) > 80:
                break
            body = None
        body = body or soup.body or soup
        text = body.get_text("\n", strip=True)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return {"text": text.strip()[:20000], "note": "", "url": url}
    except Exception as e:
        return {"text": "", "note": f"网址读取失败：{str(e)[:160]}。该站点可能需要登录或动态加载，建议复制正文粘贴。", "url": url}


def _parse_json_reply(text: str):
    if not text:
        return None
    text = text.strip()
    if "```" in text:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if m:
            text = m.group(1).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(text[a:b + 1])
    except Exception:
        return None


def parse_jd(text: str, use_ai: bool = True) -> dict:
    """从 JD 文本提取结构化岗位信息。"""
    text = (text or "").strip()
    if not text:
        return {"title": "", "company": "", "salary": "", "city": "", "skills": [], "requirements": [], "summary": ""}

    info = {"title": "", "company": "", "salary": "", "city": "", "skills": [], "requirements": [], "summary": text[:300]}
    # 规则快速提取
    m = re.search(
        r"(?:^|[\n:：\s])((?:[\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z0-9+#/\.]{1,11}"
        r"(?:总监|经理|主管|负责人|HRD|HRBP|专员|专家|工程师|架构师|设计师|分析师|顾问|助理|会计|出纳|运营|开发|测试|运维|策划|编辑))"
        r"|[A-Z]{2,6}(?:总监|经理))", text)
    if m:
        info["title"] = m.group(1)
    m = re.search(r"(?<![\d.])(\d{1,3}(?:\.\d)?\s*[-~]\s*\d{1,3}(?:\.\d)?\s*[Kk万]|面议|\d{1,3}\s*[Kk]\s*以上)", text)
    if m:
        info["salary"] = m.group(1)
    m = re.search(r"工作地点\s*[:：]\s*([^\n，,；;]{2,30})", text)
    if m:
        city = m.group(1).strip()
        # 去掉图标被误识别成的开头单字噪声（如「厂 原阳县·葛埠口乡」）
        city = re.sub(r"^[^\s]{1,2}\s+(?=[^\s]*[县市区乡镇省])", "", city).strip()
        info["city"] = city
    else:
        m = re.search(r"(北京|上海|广州|深圳|杭州|郑州|武汉|成都|南京|苏州|西安|重庆|天津|长沙|青岛|宁波|合肥|厦门|济南|全国)", text)
        if m:
            info["city"] = m.group(1)
    reqs = re.findall(r"(?:^|\n)\s*(?:\d{1,2}\s*[.、)]|[•\-*])\s*([^\n]{6,200})", text)
    info["requirements"] = [r.strip() for r in reqs[:12]]

    if use_ai:
        try:
            cfg = ai_client.load_config()
            cfg = dict(cfg)
            cfg["num_predict"] = 500
            prompt = (
                "请从下面招聘 JD 中提取结构化信息，只输出 JSON，不要任何额外文字：\n"
                '{"title":"岗位名称","company":"公司名称(未提及填空字符串)","salary":"薪资","city":"城市",'
                '"skills":["核心技能关键词1","关键词2",...],"requirements":["关键任职要求1","2",...],'
                '"summary":"一句话岗位概述"}\n\n'
                f"JD：\n{text[:4000]}"
            )
            data = _parse_json_reply(ai_client.chat([{"role": "user", "content": prompt}], cfg))
            if data:
                for k in ("title", "company", "salary", "city", "summary"):
                    if data.get(k):
                        info[k] = str(data[k]).strip()
                if isinstance(data.get("skills"), list):
                    info["skills"] = [str(s).strip() for s in data["skills"] if str(s).strip()][:15]
                if isinstance(data.get("requirements"), list) and data["requirements"]:
                    info["requirements"] = [str(s).strip() for s in data["requirements"] if str(s).strip()][:12]
        except Exception:
            pass

    if not info["skills"]:
        from interview import SKILL_DICT
        extra = ["后勤管理", "综合行政", "接待统筹", "会务管理", "物业管理", "员工餐厅",
                 "供应链协同", "成本管控", "跨部门协同", "标准化建设", "应急处置", "安全管理",
                 "工会运营", "员工关怀", "团队管理", "预算管理", "流程优化", "项目管理",
                 "客户沟通", "体系搭建", "巡检机制", "政企接待", "行政全模块"]
        pool = list(dict.fromkeys(SKILL_DICT + extra))
        hits = [s for s in pool if s in text]
        hits.sort(key=lambda s: text.find(s))
        info["skills"] = hits[:12]
    return info


def parse_resume(text: str, use_ai: bool = True) -> dict:
    """简历识别：从简历文本抽取结构化信息，供简历库展示与匹配时选择。"""
    text = (text or "").strip()
    info = {"name": "", "title": "", "years": "", "skills": [], "companies": [],
            "education": [], "summary": "", "highlights": []}
    if not text:
        return info

    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for line in lines[:4]:
        m = re.match(r"^(?:姓名\s*[:：]\s*)?([\u4e00-\u9fa5]{2,4})$", line)
        if m and not any(k in m.group(1) for k in ("简历", "个人", "求职", "应聘", "基本")):
            info["name"] = m.group(1)
            break
    m = re.search(r"(\d{1,2}\s*年(?:以上)?(?:工作|相关|行业)?经验)", text)
    if m:
        info["years"] = m.group(1)
    m = re.search(r"(?:求职意向|应聘岗位|目标岗位|现任职位)\s*[:：]\s*([^\n，,；;]{2,30})", text)
    if m:
        info["title"] = m.group(1).strip()
    if not info["title"]:
        m = re.search(r"((?:[\u4e00-\u9fa5]{2,10}(?:总监|经理|主管|负责人|HRD|HRBP|专员|专家|工程师|设计师|顾问))|CEO|CTO|CFO)", text)
        if m:
            info["title"] = m.group(1)
    from interview import SKILL_DICT
    info["skills"] = [s for s in SKILL_DICT if s in text][:12]
    comps = re.findall(r"([\u4e00-\u9fa5A-Za-z0-9]{2,18}(?:有限公司|集团|股份|科技|实业|地产|建材|制造|研究院))", text)
    seen = set()
    info["companies"] = [c for c in comps if not (c in seen or seen.add(c))][:8]
    edus = re.findall(r"([\u4e00-\u9fa5]{2,12}(?:大学|学院)[^\n]{0,30})", text)
    info["education"] = [e.strip()[:60] for e in edus[:4]]
    hl = [x.strip() for x in re.split(r"[\n。；;]", text)
          if re.search(r"\d+(?:\.\d+)?\s*(?:%|万|亿|人|个|倍|天|小时)", x) and 10 <= len(x.strip()) <= 160]
    info["highlights"] = hl[:5]
    info["summary"] = re.sub(r"\s+", " ", text[:220])

    if use_ai:
        try:
            cfg = dict(ai_client.load_config())
            cfg["num_predict"] = 700
            cfg["json_mode"] = False
            prompt = (
                "请从下面简历文本中识别并抽取结构化信息，只输出 JSON，不要任何额外文字，严禁编造未出现的内容：\n"
                '{"name":"姓名(未提及填空字符串)","title":"岗位/职位","years":"工作年限",'
                '"skills":["技能关键词"],"companies":["出现过的公司名称"],"education":["教育经历"],'
                '"summary":"一句话概述","highlights":["带可量化结果的业绩短句"]}\n\n'
                f"简历：\n{text[:4500]}"
            )
            data = _parse_json_reply(ai_client.chat([{"role": "user", "content": prompt}], cfg))
            if isinstance(data, dict):
                for k in ("name", "title", "years", "summary"):
                    if data.get(k):
                        info[k] = str(data[k]).strip()
                for k in ("skills", "companies", "education", "highlights"):
                    if isinstance(data.get(k), list):
                        vals = [str(x).strip() for x in data[k] if str(x).strip()]
                        if vals:
                            info[k] = vals[:12]
        except Exception:
            pass
    return info
