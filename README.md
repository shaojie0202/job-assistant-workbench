# 智能求职工作台

本地运行的求职工作台（Windows）：**JD 导入与重点抽取 → 简历导入与识别 → 任选岗位与简历匹配打分 → 按 JD 定向修改简历 → 导出 PDF → 模拟面试 → 人工推进投递阶段**。

- 默认使用本地 Ollama 模型（`qwen2.5:7b`），兼容通义千问 / DeepSeek / 豆包 / Kimi / 自定义 OpenAI 兼容接口
- 岗位库（JD 重点抽取结果）与简历库（识别后的简历）分别独立存储，匹配时可任意组合；所有数据保存在本机 SQLite，源码与安装包不包含任何真实简历、JD 或 API Key
- 支持 Word / PDF / 网址 / 图片导入，图片识别内置离线 OCR（RapidOCR）
- 模拟面试会先联网调研公司公开信息、推断公司现状，再结合 JD 出题（4 维度 8 题，含考察点、回答提示与模拟答案）；另设「💬 自定义问答」，可用当前配置的本地模型或 API 直接回答个性化问题，支持多轮对话与结合案卷上下文
- 可设置文件存储位置（默认程序同级 `data/`），支持一键迁移现有数据

## 下载安装包

- 百度网盘：[智能招聘平台.zip](https://pan.baidu.com/s/1CvS3h9w68h8URmMUnwnr-A?pwd=jeyj)，提取码：`jeyj`

## 快速开始

```bash
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8899
```

打开 http://127.0.0.1:8899 。

## 目录结构

| 路径 | 说明 |
|------|------|
| `backend/` | FastAPI 后端：案卷库、导入解析、匹配/定向修改、PDF 导出、公司调研、模拟面试、模型接入 |
| `frontend/` | 单页前端（原生 HTML/CSS/JS） |
| `client_launcher.py` | Windows 客户端启动器（内嵌服务 + pywebview 原生窗口） |
| `build_client.py` | PyInstaller 打包脚本，产物 `客户端/JobAssistant/` |
| `installer/JobAssistant.iss` | Inno Setup 安装包脚本 |
| `installer/build_installer.py` | 一键生成安装包（自动准备干净暂存目录），产物 `发布/智能求职工作台-Setup-1.0.0.exe` |
| `方案设计.md` / `启动说明.md` | 设计说明与安装使用说明 |

## 数据与隐私

- 所有案卷、简历、JD、导出 PDF、模型配置均保存在本机数据目录，不随仓库或安装包分发；
- 数据目录可在「模型设置 → 文件存储位置」修改，也可用环境变量 `JOB_ASSISTANT_DATA` 指定；
- 使用云端模型时，相关文本会发送至对应厂商 API；本地 Ollama 模式下不出本机。

详细说明见 [启动说明.md](启动说明.md)。
