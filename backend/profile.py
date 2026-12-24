# -*- coding: utf-8 -*-
"""简历数据结构占位模块。

说明：本文件不包含任何真实简历内容，仅保留空结构（字段名与旧版兼容），
供 matcher / resume_builder / ai_customizer 等模块导入使用。
真实简历由用户在页面中导入，运行时存放在本地 data/ 目录，不进入源码仓库。
"""

# 基本信息（占位）
BASIC = {
    "name": "",
    "gender": "",
    "age": 0,
    "phone": "",
    "years": 0,
    "target": "",
    "salary_min": 0,
    "salary_max": 0,
    "city": "",
    "degree": "",
}

# 个人优势
ADVANTAGES = []

# 技能关键词
SKILLS = []

# 行业
INDUSTRIES = []

# 经历亮点
HIGHLIGHTS = []

# 工作经历：[{company, title, period, tags, bullets}]
EXPERIENCES = []

# 项目经历：[{name, role, period, tags, highlight}]
PROJECTS = []

# 教育背景：[{school, degree, major, period, tag}]
EDUCATION = []

# 证书
CERTIFICATES = []
