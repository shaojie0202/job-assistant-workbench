# -*- coding: utf-8 -*-
"""一键生成不含任何用户数据的 Windows 安装程序。

前置：先运行 python build_client.py 生成 客户端/JobAssistant/。
本脚本会把程序文件复制到全新的暂存目录（不沿用旧目录，避免残留数据），
再调用 Inno Setup 编译安装包到 发布/智能求职工作台-Setup-*.exe。
"""
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "客户端", "JobAssistant")
ISS = os.path.join(ROOT, "installer", "JobAssistant.iss")
OUT = os.path.join(ROOT, "发布")


def find_iscc() -> str:
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 7", "ISCC.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    raise FileNotFoundError("未找到 Inno Setup 编译器 ISCC.exe，请先安装 Inno Setup 7")


def main():
    if not os.path.isfile(os.path.join(SRC, "JobAssistant.exe")):
        raise FileNotFoundError("未找到 客户端/JobAssistant/JobAssistant.exe，请先运行 python build_client.py")

    stage = os.path.join(OUT, "stages", time.strftime("%Y%m%d_%H%M%S"), "JobAssistant")
    os.makedirs(os.path.dirname(stage), exist_ok=True)
    shutil.copytree(SRC, stage, ignore=shutil.ignore_patterns("data", "logs", "*.db", "*.pdf"))

    # 确认分发目录不含任何案卷/简历/配置数据
    leaked = []
    for root, dirs, files in os.walk(stage):
        for f in files:
            if f.lower().endswith((".db", ".pdf", ".md", ".json")) and "_internal" not in root.replace("/", "\\").split("\\"):
                leaked.append(os.path.join(root, f))
    if leaked:
        raise RuntimeError("暂存目录含私人数据，已中止打包：" + ", ".join(leaked[:5]))

    # 用临时脚本指定本次全新暂存目录，避免写死 stage2/stage3
    iss_text = open(ISS, encoding="utf-8-sig").read()
    rel_stage = os.path.relpath(stage, os.path.dirname(ISS)).replace("/", "\\")
    import re
    iss_text = re.sub(r'(?m)^#define MyStage .*$', lambda _m: '#define MyStage "%s"' % rel_stage, iss_text)
    tmp_iss = os.path.join(os.path.dirname(ISS), "_build_tmp.iss")
    open(tmp_iss, "w", encoding="utf-8-sig").write(iss_text)
    try:
        r = subprocess.run([find_iscc(), tmp_iss], capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout[-1200:])
        if r.returncode != 0:
            print(r.stderr[-1200:], file=sys.stderr)
            raise RuntimeError("ISCC 编译失败，返回码 %d" % r.returncode)
    finally:
        if os.path.exists(tmp_iss):
            os.remove(tmp_iss)

    print("INSTALLER OK:", os.path.join(OUT, "智能求职工作台-Setup-1.0.0.exe"))


if __name__ == "__main__":
    main()
