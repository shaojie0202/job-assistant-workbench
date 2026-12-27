# -*- coding: utf-8 -*-
"""生成单文件图文安装使用说明（HTML，图片 base64 内嵌）。"""
import base64
import os

ROOT = "F:/WORKBUDDY/2026-12-20-09-36-15"
OUT = os.path.join(ROOT, "智能求职工作台-安装使用说明.html")

IMGS = {
    "cover": "F:/录屏/智能求职工作台-封面.png",
    "01": os.path.join(ROOT, "说明配图/01-工作台看板.png"),
    "02": os.path.join(ROOT, "说明配图/02-JD导入与重点抽取.png"),
    "03": os.path.join(ROOT, "说明配图/03-简历导入与识别.png"),
    "04": os.path.join(ROOT, "说明配图/04-简历匹配.png"),
    "05": os.path.join(ROOT, "说明配图/05-模拟面试速查.png"),
    "06": os.path.join(ROOT, "说明配图/06-投递反馈.png"),
    "07": os.path.join(ROOT, "说明配图/07-设置-存储位置与模型平台.png"),
    "08": os.path.join(ROOT, "说明配图/08-设置-模型与OCR引擎.png"),
}

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>智能求职工作台 · 安装与使用说明</title>
<style>
:root{--ink:#172033;--sub:#5c6b85;--line:#e3e9f2;--blue:#2563eb;--cyan:#0891b2;--bg:#f6f8fc;--card:#fff;--soft:#eef4ff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC",-apple-system,sans-serif;line-height:1.75;font-size:15px}
.layout{display:flex;max-width:1440px;margin:0 auto}
aside{width:230px;flex:0 0 230px;position:sticky;top:0;height:100vh;padding:28px 18px;background:#0e1730;color:#c9d6f0}
aside .brand{font-size:17px;font-weight:700;color:#fff;margin-bottom:4px}
aside .brand small{display:block;color:#7fa2d8;font-size:12px;font-weight:400;margin-top:2px}
aside nav{margin-top:24px}
aside a{display:block;color:#a9bcdb;text-decoration:none;padding:7px 10px;border-radius:8px;font-size:13.5px;margin:2px 0}
aside a:hover{background:#1b2a4d;color:#fff}
main{flex:1;min-width:0;padding:0 44px 80px}
.hero{position:relative;border-radius:0 0 20px 20px;overflow:hidden;margin:0 -44px 32px;background:#0b1330}
.hero img{width:100%;display:block}
.hero .cap{position:absolute;left:44px;bottom:26px;color:#fff;text-shadow:0 2px 12px rgba(0,0,0,.6)}
.hero .cap h1{margin:0;font-size:30px;letter-spacing:1px}
.hero .cap p{margin:6px 0 0;color:#cfe0ff;font-size:14px}
h2{font-size:22px;margin:42px 0 14px;padding-left:12px;border-left:4px solid var(--blue)}
h3{font-size:17px;margin:26px 0 10px;color:#1e3a6d}
p{margin:8px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px 24px;margin:16px 0;box-shadow:0 2px 10px rgba(20,40,90,.04)}
.flow{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:14px 0}
.flow span{background:var(--soft);color:#1d4ed8;border:1px solid #cfe0ff;border-radius:999px;padding:5px 14px;font-size:13px;font-weight:600}
.flow i{color:#94a3b8;font-style:normal}
figure{margin:16px 0 22px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px;box-shadow:0 4px 16px rgba(20,40,90,.06)}
figure img{width:100%;display:block;border-radius:8px}
figcaption{font-size:13px;color:var(--sub);text-align:center;margin-top:10px}
table{width:100%;border-collapse:collapse;margin:12px 0;font-size:14px}
th,td{border:1px solid var(--line);padding:9px 12px;text-align:left}
th{background:#f0f5ff;color:#1e3a6d;font-weight:600}
code{background:#eef2f8;color:#0f2a5c;padding:2px 6px;border-radius:5px;font-family:Consolas,Monaco,monospace;font-size:13px}
pre{background:#0f172a;color:#e2e8f0;padding:14px 16px;border-radius:10px;overflow:auto;font-size:13px}
pre code{background:none;color:inherit;padding:0}
ul,ol{margin:8px 0;padding-left:24px}
li{margin:5px 0}
.tag{display:inline-block;background:#e0f2fe;color:#0369a1;border-radius:6px;padding:1px 8px;font-size:12px;font-weight:600;margin-right:6px}
.warn{background:#fffbeb;border-left:4px solid #f59e0b;border-radius:0 10px 10px 0;padding:12px 16px;margin:14px 0}
.ok{background:#ecfdf5;border-left:4px solid #10b981;border-radius:0 10px 10px 0;padding:12px 16px;margin:14px 0}
.step{display:flex;gap:14px;align-items:flex-start;margin:14px 0}
.step .n{flex:0 0 30px;height:30px;border-radius:50%;background:var(--blue);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px}
.step .t{flex:1}
.step .t b{display:block;font-size:16px;margin-bottom:2px}
.qa{border-bottom:1px solid var(--line);padding:10px 0}
.qa b{color:#1d4ed8}
footer{margin-top:50px;text-align:center;color:#94a3b8;font-size:12px}
@media print{aside{display:none}main{padding:0}.hero{margin:0 0 20px;border-radius:0}figure{break-inside:avoid}}
@media(max-width:900px){aside{display:none}main{padding:0 18px 50px}.hero{margin:0 -18px 24px}.hero .cap{left:18px}}
</style>
</head>
<body>
<div class="layout">
<aside>
  <div class="brand">智能求职工作台<small>Windows 桌面版 · v1.0.0</small></div>
  <nav>
    <a href="#intro">一、产品简介</a>
    <a href="#install">二、安装指南</a>
    <a href="#start">三、启动与界面总览</a>
    <a href="#flow">四、五步使用流程</a>
    <a href="#settings">五、设置详解</a>
    <a href="#data">六、数据与隐私</a>
    <a href="#faq">七、常见问题</a>
  </nav>
</aside>
<main>
<div class="hero">
  <img src="{{IMG:cover}}" alt="智能求职工作台封面">
  <div class="cap"><h1>安装与使用说明</h1><p>本地运行 · 数据不出本机 · 从读懂岗位到跟进投递的一站式桌面工具</p></div>
</div>

<h2 id="intro">一、产品简介</h2>
<div class="card">
<p>「智能求职工作台」是一款<strong>本地运行的 Windows 桌面程序</strong>，把求职过程中散落的 JD、简历、匹配、面试与投递进度收进同一个窗口。默认使用本机模型，所有数据保存在本机，安装包与源码不包含任何真实简历、JD 或 API Key。</p>
<div class="flow">
  <span>JD 重点抽取</span><i>→</i><span>简历识别</span><i>→</i><span>自由组合匹配</span><i>→</i><span>定向优化简历</span><i>→</i><span>模拟面试</span><i>→</i><span>投递跟进</span>
</div>
<ul>
  <li><strong>双库独立</strong>：「已抽取岗位库」与「已识别简历库」分别管理，匹配时可任意组合，一份简历反复复用。</li>
  <li><strong>多种导入</strong>：Word / PDF / 网址 / 图片 / 粘贴文字 / Ctrl+V 截图，图片默认走本地离线 OCR。</li>
  <li><strong>真实优先</strong>：定向修改只重组真实经历与数据，不虚构公司、经历或数字。</li>
</ul>
</div>

<h2 id="install">二、安装指南</h2>
<h3>2.1 环境要求</h3>
<div class="card">
<table>
<tr><th>项目</th><th>要求</th></tr>
<tr><td>操作系统</td><td>Windows 10 / 11（64 位）</td></tr>
<tr><td>管理员权限</td><td><strong>不需要</strong>，安装到当前用户目录即可</td></tr>
<tr><td>AI 模型</td><td>可选：本地 Ollama（默认 <code>qwen2.5:7b</code>）；也可在设置中切换通义千问 / DeepSeek / 豆包 / Kimi / 自定义 OpenAI 兼容 API</td></tr>
<tr><td>说明</td><td>不装模型也能完成导入、抽取、匹配、导出等基础功能；AI 定向改写与问答需配置模型</td></tr>
</table>
</div>
<h3>2.2 方式一：Windows 安装包（推荐）</h3>
<div class="card">
<ol>
  <li>双击 <code>智能求职工作台-Setup-1.0.0.exe</code>，按提示点击「下一步」完成安装。</li>
  <li>默认安装到 <code>%LOCALAPPDATA%\Programs\JobAssistant</code>，自动创建开始菜单与桌面快捷方式（安装时可取消勾选桌面快捷方式）。</li>
  <li>在「设置 → 应用」中可卸载；卸载时会询问是否一并删除用户数据。</li>
  <li>覆盖安装 / 升级<strong>不会删除已有数据</strong>。</li>
</ol>
<div class="ok">安装过程无需管理员权限，也不需要手动配置环境变量或端口。</div>
</div>
<h3>2.3 方式二：绿色版（免安装）</h3>
<div class="card">
<p>解压 <code>JobAssistant</code> 文件夹，双击 <code>JobAssistant.exe</code> 即可运行；数据默认保存在程序同级 <code>data/</code> 目录，适合放在移动硬盘或自定义目录使用。</p>
</div>
<h3>2.4 方式三：源码运行（开发者）</h3>
<div class="card">
<pre><code>pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8899
# 或原生窗口模式
python client_launcher.py</code></pre>
<p>源码模式启动后也可访问 <code>http://127.0.0.1:8899</code>。重新打包客户端执行 <code>python build_client.py</code>；安装包由 Inno Setup 编译 <code>installer/JobAssistant.iss</code> 生成。</p>
</div>

<h2 id="start">三、启动与界面总览</h2>
<div class="card">
<ul>
  <li>双击桌面「智能求职工作台」快捷方式，弹出<strong>原生桌面窗口</strong>（QtWebEngine 内嵌），<strong>不启动浏览器、无地址栏</strong>。</li>
  <li>默认监听 <code>127.0.0.1:8899</code>，端口被占用时自动顺延；程序带单实例保护，重复双击不会开出多个主窗口。</li>
  <li><strong>关闭窗口即自动退出后台服务</strong>，无需手动结束进程。</li>
  <li>左侧导航共 7 项：看板、JD 导入、简历导入、简历匹配、模拟面试、投递反馈、设置；左下角实时显示案卷数、待投递数与当前模型状态。</li>
</ul>
</div>
<figure><img src="{{IMG:01}}" alt="工作台看板"><figcaption>图 1 · 工作台看板：求职转化漏斗、阶段概览与最近案卷</figcaption></figure>

<h2 id="flow">四、五步使用流程</h2>

<h3>步骤 1 · JD 导入与重点抽取</h3>
<div class="step"><div class="n">1</div><div class="t">
<p>进入「JD 导入」，可通过「导入文件 / 网址」上传 Word、PDF、图片、txt/md，或切到「粘贴文字 / 图片」直接粘贴（支持 Ctrl+V 截图）；也可粘贴招聘网址后点「读取网址」。</p>
<p>确认右侧 JD 文本无误后，点击<strong>「抽取岗位重点并保存」</strong>，系统自动提取岗位名称、公司、薪资、城市、核心技能、关键任职要求与一句话概述。<strong>「读取已识别结果」</strong>可复用上次识别内容；结果汇入下方「已抽取岗位库」，可随时查看修改。</p>
</div></div>
<figure><img src="{{IMG:02}}" alt="JD导入与重点抽取"><figcaption>图 2 · JD 导入：文件/网址/粘贴导入，抽取岗位重点并存入岗位库</figcaption></figure>

<h3>步骤 2 · 简历导入与识别</h3>
<div class="step"><div class="n">2</div><div class="t">
<p>进入「简历导入」，导入方式同上。点击<strong>「识别简历并保存」</strong>，自动梳理姓名、求职岗位、工作年限、技能、任职公司、教育背景与量化亮点。</p>
<p>识别结果可人工核对修改后保存进「已识别简历库」。一份简历可反复复用，不必每投一个岗位重传一次。</p>
</div></div>
<figure><img src="{{IMG:03}}" alt="简历导入与识别"><figcaption>图 3 · 简历导入：识别关键信息并存入简历库</figcaption></figure>

<h3>步骤 3 · 简历匹配与定向优化</h3>
<div class="step"><div class="n">3</div><div class="t">
<p>进入「简历匹配」，在上方下拉框<strong>任选已抽取岗位</strong>，在下方下拉框<strong>任选已识别简历</strong>，两者自由组合：一份简历试多个岗位，一个岗位比对多份简历。</p>
<p>点击<strong>「匹配打分并针对 JD 修改简历」</strong>，系统从技能、职责、年限、量化成果、岗位契合五个维度打分并逐条展示命中依据；随后按 JD 定向优化简历，<strong>只重组真实经历与数据，不虚构</strong>。满意后导出 PDF 版本，案卷自动进入「待投递」。</p>
</div></div>
<figure><img src="{{IMG:04}}" alt="简历匹配"><figcaption>图 4 · 简历匹配：岗位与简历分别选择、自由组合匹配</figcaption></figure>

<h3>步骤 4 · 模拟面试与自定义问答</h3>
<div class="step"><div class="n">4</div><div class="t">
<p>系统联网调研招聘公司的公开信息，结合 JD 生成<strong>四个维度八道题</strong>，每题附考察点、回答提示与第一人称模拟答案，支持一页速查 / 打印或存为 PDF。</p>
<p>页首<strong>「自定义问答」</strong>可直接向当前配置的本地模型或 API 提出个性化问题（薪资怎么谈、一分钟自我介绍、如何反问面试官等），支持多轮追问；可勾选结合当前案卷的 JD / 公司调研 / 简历作答。</p>
</div></div>
<figure><img src="{{IMG:05}}" alt="模拟面试速查"><figcaption>图 5 · 模拟面试：四维度八题速查 + 自定义问答</figcaption></figure>

<h3>步骤 5 · 投递反馈与漏斗更新</h3>
<div class="step"><div class="n">5</div><div class="t">
<p>进入「投递反馈」，按实际进度人工将案卷在<strong>待投递 → 已投递待面试 → 已面试</strong>三栏之间推进。简历、匹配结果和面试速查始终跟随案卷流转，回到「看板」即可看到转化漏斗同步更新。</p>
</div></div>
<figure><img src="{{IMG:06}}" alt="投递反馈"><figcaption>图 6 · 投递反馈：三栏人工推进阶段</figcaption></figure>

<h2 id="settings">五、设置详解</h2>
<h3>5.1 文件存储位置</h3>
<div class="card">
<p>「设置」页首张卡片即<strong>📁 文件存储位置</strong>，同时显示当前目录与默认目录：</p>
<ul>
  <li>点「浏览…」选择新目录，或直接输入绝对路径；</li>
  <li>勾选「同时把现有数据（案卷库、导出文件、配置）复制到新目录」，点<strong>「保存位置」</strong>，<strong>重启应用生效</strong>；</li>
  <li>「恢复默认位置」清除自定义设置（不会删除旧目录里的文件）；「打开当前目录」在资源管理器中直接打开；</li>
  <li>高级用法：设置环境变量 <code>JOB_ASSISTANT_DATA=&lt;目录&gt;</code> 可强制指定数据目录，优先级最高。</li>
</ul>
<p>目录优先级：<code>JOB_ASSISTANT_DATA</code> ＞ <code>%LOCALAPPDATA%\JobAssistant\storage.json</code> 中的自定义目录 ＞ 程序同级 <code>data/</code>（不可写时回退到 <code>%LOCALAPPDATA%\JobAssistant\data</code>）。</p>
</div>
<figure><img src="{{IMG:07}}" alt="设置-存储位置与模型平台"><figcaption>图 7 · 设置：文件存储位置与模型平台选择</figcaption></figure>

<h3>5.2 模型平台与图片识别引擎（OCR）</h3>
<div class="card">
<p><strong>模型平台</strong>：默认本地 Ollama（<code>qwen2.5:7b</code>），可选通义千问、DeepSeek、豆包（火山方舟）、Kimi（月之暗面）及自定义 OpenAI 兼容 API。填写模型与 API Key 后点「保存设置」，可用「测试连接」验证。API Key 仅保存在本机，界面脱敏回显，留空保存不会覆盖已有密钥。</p>
<p><strong>图片识别引擎（OCR）</strong>：用于图片 / PDF 中的文字识别，可选：</p>
<ul>
  <li><span class="tag">免费</span><strong>本地高清 OCR（RapidOCR）</strong>：完全离线，无需密钥，适合常规清晰图片；</li>
  <li><span class="tag">可选</span><strong>百度 OCR</strong>：在卡片中切换引擎并填入百度智能云 API Key / Secret Key，点「测试百度 OCR」验证，适合复杂版式、低清晰度截图；</li>
  <li>若配置了视觉模型，系统会优先调用视觉模型，失败时自动回退本地 OCR。</li>
</ul>
<div class="warn">切换到云端模型或云端 OCR 时，相关文本 / 图片会发送至对应厂商 API；本地 Ollama + 本地 OCR 模式下，简历与 JD 不出本机。</div>
</div>
<figure><img src="{{IMG:08}}" alt="设置-模型与OCR引擎"><figcaption>图 8 · 设置：当前平台配置、温度参数与图片识别引擎切换</figcaption></figure>

<h2 id="data">六、数据与隐私</h2>
<div class="card">
<table>
<tr><th>路径（相对于数据目录）</th><th>用途</th></tr>
<tr><td><code>jobs.db</code></td><td>案卷库：JD、简历、匹配、定向简历、模拟面试、投递阶段</td></tr>
<tr><td><code>config/ai_config.json</code></td><td>模型厂商、OCR 引擎与 API Key 配置（仅保存在本机）</td></tr>
<tr><td><code>exports/</code></td><td>导出的定向简历 PDF</td></tr>
<tr><td><code>company_cache/</code></td><td>公司背景联网调研缓存（7 天）</td></tr>
<tr><td><code>uploads/</code></td><td>导入的原始附件</td></tr>
</table>
<p><strong>备份与迁移</strong>：直接复制整个数据目录即可备份；换电脑时在新机安装后，于「设置 → 文件存储位置」指定该目录并重启，或用 <code>JOB_ASSISTANT_DATA</code> 指向它。</p>
</div>

<h2 id="faq">七、常见问题</h2>
<div class="card">
<div class="qa"><b>Q：安装需要管理员权限吗？会弹浏览器吗？</b><br>A：都不需要。安装包写入当前用户目录；启动后是原生桌面窗口，不弹浏览器、无地址栏，关闭窗口即退出后台服务。</div>
<div class="qa"><b>Q：没有安装 Ollama，可以使用吗？</b><br>A：可以。JD/简历导入、图片本地 OCR、岗位重点抽取、简历识别、匹配打分、导出等基础流程可用；AI 定向改写、模拟面试出题与自定义问答需要配置本地模型或云端 API。</div>
<div class="qa"><b>Q：导入图片或 PDF 识别很慢 / 识别有错字怎么办？</b><br>A：优先确认使用「本地高清 OCR」且图片清晰；复杂版式或低清截图可在「设置 → 图片识别引擎」切换百度 OCR 并填入密钥，也可配置视觉模型获得更高识别精度。PDF 会按 200dpi 逐页识别，页数较多时耗时略长属正常。</div>
<div class="qa"><b>Q：双击快捷方式开不出窗口，或提示端口被占用？</b><br>A：程序带单实例保护，重复双击只会唤起已有窗口；默认端口被占用时会自动顺延，无需手动处理。若仍异常，可先检查任务管理器中是否有残留的 <code>JobAssistant.exe</code> 并结束它。</div>
<div class="qa"><b>Q：升级或卸载会丢数据吗？</b><br>A：覆盖安装不会删除数据；卸载时会询问是否一并删除用户数据，选择「否」即可保留，日后重装仍可继续使用。</div>
<div class="qa"><b>Q：修改的简历会虚构经历吗？</b><br>A：不会。定向优化只重组你提供的真实经历与量化数据，并逐条展示命中依据；模拟面试中的公司现状为公开信息初步推断，仅供练习参考。</div>
</div>

<footer>智能求职工作台 · 安装与使用说明 · 所有界面截图均来自空白数据目录，不含真实简历、JD 或个人隐私信息</footer>
</main>
</div>
</body>
</html>
"""

for key, path in IMGS.items():
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    HTML = HTML.replace("{{IMG:" + key + "}}", "data:image/png;base64," + b64)

with open(OUT, "w", encoding="utf-8") as f:
    f.write(HTML)
print("saved", OUT, len(HTML) // 1024, "KB")
