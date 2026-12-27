// ==================== 智能求职工作台 · 新流程 ====================
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

let casesCache = [];
let resumesCache = [];
let currentCaseId = null;
let currentResumeId = null;
let aiConfig = null;
let providersMeta = [];
let localModels = [];
let hasVision = false;
let ocrEndpoints = [];
let interviewCaseId = null;

const PAGE_TITLES = {
  dashboard: ['工作台看板', '录入 JD → 匹配简历 → 定向修改 → 模拟面试 → 人工判定'],
  jd: ['JD 导入与重点抽取', '导入 JD → 抽取岗位重点 → 存入岗位库'],
  resume: ['简历导入与识别', '导入简历 → 识别关键信息 → 存入简历库'],
  match: ['简历匹配', '任选「已抽取岗位」与「已识别简历」→ 匹配打分与定向修改'],
  interview: ['模拟面试速查', 'JD + 修改后简历一对一问答与模拟答案'],
  feedback: ['投递反馈', '人工判定：待投递 → 已投递待面试 → 已面试'],
  settings: ['模型设置', '默认本地模型，兼容千问 / DeepSeek / 豆包 / Kimi'],
};

async function api(path, opts = {}, timeoutMs = 120000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch(path, {...opts, signal: ctrl.signal});
    if (!r.ok) {
      let msg = `HTTP ${r.status}`;
      try { const d = await r.json(); msg = d.detail || msg; } catch (e) {}
      throw new Error(msg);
    }
    return await r.json();
  } catch (e) {
    if (e.name === 'AbortError') throw new Error('请求超时（约 2 分钟），请重试或改用粘贴文字/图片');
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

// 统一把识别结果写入文本框与提示
function applyIngestResult(prefix, r, silent = false) {
  const textId = prefix + 'Text';
  if (r && r.text) {
    $(textId).value = r.text;
    syncChars(textId, prefix + 'Chars');
  }
  const note = (r && r.note) || `✓ 已提取 ${r && r.text ? r.text.length : 0} 字${r && r.image_count ? `（${r.image_count} 张图片）` : ''}`;
  setNote(prefix + 'FileNote', note, !!r && !!r.note && !r.text);
  if (!silent && r && r.note) toast(r.note, true);
  try { sessionStorage.removeItem('ja_pending_ingest'); } catch (e) {}
}

// 轮询后台识别任务
async function pollIngestTask(taskId) {
  const t0 = Date.now();
  while (Date.now() - t0 < 180000) {
    const st = await api('/api/ingest/task/' + encodeURIComponent(taskId), {}, 10000);
    if (st.status === 'done') return st;
    if (st.status === 'error') throw new Error(st.error || '识别失败');
    if (st.status === 'expired') throw new Error('任务已过期，请重新选择文件');
    await new Promise(res => setTimeout(res, 800));
  }
  throw new Error('识别超时（3 分钟），请重试');
}

// 自动兜底：每 2 秒核对服务端最近一次已完成结果，文件名匹配即自动显示，避免回调丢失导致「识别了却不显示」
const _watchTimers = {};
function watchLastIngest(prefix, filename, my) {
  if (_watchTimers[prefix]) clearInterval(_watchTimers[prefix]);
  let tries = 0;
  _watchTimers[prefix] = setInterval(async () => {
    tries++;
    if (my !== _ingestSeq[prefix] || tries > 120) {
      clearInterval(_watchTimers[prefix]);
      _watchTimers[prefix] = null;
      return;
    }
    try {
      const last = await api('/api/ingest/last', {}, 5000);
      if (last && last.text && last.filename &&
          (last.filename === filename || last.filename.endsWith('_' + filename)) &&
          Date.now() - last.time * 1000 < 5 * 60 * 1000) {
        clearInterval(_watchTimers[prefix]);
        _watchTimers[prefix] = null;
        applyIngestResult(prefix, {text: last.text, note: `✓ 已自动显示识别结果：${last.filename}（${last.text.length} 字）`}, true);
      }
    } catch (e) {}
  }, 2000);
}

// 首选：由 Python 原生对话框选文件，后端直接读取本地路径识别，绕开 WebView2 文件框冻结
async function pickNativeFile(prefix) {
  const bridge = window.pywebview && window.pywebview.api;
  if (!bridge || typeof bridge.pick_file !== 'function') {
    $(prefix + 'File').click();
    return;
  }
  let path = '';
  try { path = await bridge.pick_file(); } catch (e) { path = ''; }
  if (!path) return;
  const fname = String(path).split(/[\\/]/).pop();
  const my = ++_ingestSeq[prefix];
  _ingestPending[prefix] = true;
  try { sessionStorage.setItem('ja_pending_ingest', prefix + '|' + fname); } catch (e) {}
  setNote(prefix + 'FileNote', `正在识别 ${fname} ...`);
  watchLastIngest(prefix, fname, my);
  const started = Date.now();
  const beatTimer = setInterval(() => {
    if (my !== _ingestSeq[prefix]) return;
    const sec = Math.round((Date.now() - started) / 1000);
    setNote(prefix + 'FileNote', `正在识别 ${fname}（${sec} 秒）…${sec >= 8 ? ' 首次加载本地识别引擎可能需十几秒' : ''}`);
  }, 3000);
  try {
    const r = await api('/api/ingest/local_path', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({path}),
    }, 15000);
    const res = await pollIngestTask(r.task_id);
    if (my !== _ingestSeq[prefix]) return;
    applyIngestResult(prefix, res);
  } catch (e) {
    if (my === _ingestSeq[prefix]) setNote(prefix + 'FileNote', '解析失败：' + e.message + '（可点「读取已识别结果」）', true);
  } finally {
    clearInterval(beatTimer);
    if (my === _ingestSeq[prefix]) _ingestPending[prefix] = false;
  }
}

// 备用：拖拽或原生桥接不可用时的分块上传（256KB/次 + 后台识别 + 短 GET 轮询）
async function apiUpload(path, file, onProgress) {
  if (file.size > 20 * 1024 * 1024) throw new Error('文件超过 20MB，请精简后重试');
  const CHUNK = 256 * 1024;
  const begin = await api('/api/ingest/begin', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({filename: file.name, size: file.size}),
  }, 15000);
  const taskId = begin.task_id;
  let offset = 0;
  while (offset < file.size) {
    const slice = file.slice(offset, Math.min(offset + CHUNK, file.size));
    const b64 = await new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result || '').split(',')[1] || '');
      r.onerror = () => reject(new Error('读取本地文件失败'));
      r.readAsDataURL(slice);
    });
    if (!b64) throw new Error('读取本地文件为空');
    const r = await api('/api/ingest/chunk', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({task_id: taskId, offset, data: b64}),
    }, 30000);
    offset = r.received;
    if (onProgress) onProgress(Math.round(100 * offset / Math.max(file.size, 1)));
  }
  await api('/api/ingest/finish', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({task_id: taskId}),
  }, 15000);
  if (onProgress) onProgress(100);
  return await pollIngestTask(taskId);
}

// 从服务端取回最近一次已完成的识别结果并填入文本框（manual=true 时无条件载入）
async function recoverLastIngest(prefix, manual = false) {
  try {
    const last = await api('/api/ingest/last', {}, 10000);
    if (!last || !last.text || !last.time) {
      if (manual) toast('服务端暂无已完成的识别结果', true);
      return false;
    }
    if (!manual && Date.now() - last.time * 1000 > 30 * 60 * 1000) return false;
    const textId = prefix + 'Text';
    if (!manual && $(textId).value.trim()) return false;
    $(textId).value = last.text;
    syncChars(textId, prefix + 'Chars');
    setNote(prefix + 'FileNote', `✓ 已载入服务端识别结果：${last.filename || '文件'}（${last.text.length} 字）`);
    try { sessionStorage.removeItem('ja_pending_ingest'); } catch (e) {}
    return true;
  } catch (e) {
    if (manual) toast('读取识别结果失败：' + e.message, true);
    return false;
  }
}

// 页面异常/重开后，自动恢复服务端最近一次已完成的解析结果
async function restoreLastIngest() {
  let pending = '';
  try { pending = sessionStorage.getItem('ja_pending_ingest') || ''; } catch (e) {}
  const prefix = pending.split('|')[0] || 'jd';
  if (pending) await recoverLastIngest(prefix, false);
}

let toastTimer = null;
function toast(msg, err = false) {
  const t = $('toast');
  if (!t) return;
  t.textContent = msg;
  t.className = 'toast show' + (err ? ' err' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.className = 'toast', 3200);
}

function switchPage(page) {
  document.querySelectorAll('.nav-item').forEach(n => n.classList.toggle('active', n.dataset.page === page));
  document.querySelectorAll('.page').forEach(p => p.classList.toggle('active', p.id === 'page-' + page));
  const t = PAGE_TITLES[page] || [''];
  $('pageTitle').textContent = t[0];
  $('pageSub').textContent = t[1] || '';
  if (page === 'dashboard') loadDashboard();
  if (page === 'jd') loadCases(true);
  if (page === 'resume') loadResumePage();
  if (page === 'match') loadMatchPage();
  if (page === 'interview') loadInterviewSheet();
  if (page === 'feedback') loadFeedback();
  if (page === 'settings') loadProviders();
}

function switchTab(group, tab) {
  const root = document.getElementById('tabgroup-' + group) || document.getElementById('page-' + group);
  if (!root) return;
  root.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  root.querySelectorAll('.tab-pane').forEach(p => p.classList.toggle('active', p.id === tab));
}

function setNote(id, msg, err = false) {
  const el = $(id);
  if (!el) return;
  el.textContent = msg || '';
  el.className = 'note' + (err ? ' err' : '');
}

function syncChars(textId, charsId) {
  const el = $(charsId);
  if (el) el.textContent = `${$(textId).value.trim().length} 字`;
}

// ==================== 通用导入绑定 ====================
function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

const _ingestSeq = {};
const _ingestPending = {};
function cancelIngest(prefix) {
  _ingestSeq[prefix] = (_ingestSeq[prefix] || 0) + 1;
  _ingestPending[prefix] = false;
}

function bindIngest(prefix) {
  const textId = prefix + 'Text';
  const charsId = prefix + 'Chars';
  $(textId).addEventListener('input', () => syncChars(textId, charsId));
  $(prefix + 'ClearBtn').onclick = () => { $(textId).value = ''; syncChars(textId, charsId); };
  const recoverBtn = $(prefix + 'RecoverBtn');
  if (recoverBtn) recoverBtn.onclick = () => recoverLastIngest(prefix, true);

  const startChunkUpload = async (f) => {
    if (!f) return;
    const my = ++_ingestSeq[prefix];
    _ingestPending[prefix] = true;
    try { sessionStorage.setItem('ja_pending_ingest', prefix + '|' + f.name); } catch (e) {}
    setNote(prefix + 'FileNote', `正在上传 ${f.name} ...`);
    watchLastIngest(prefix, f.name, my);
    const started = Date.now();
    const beatTimer = setInterval(() => {
      if (my !== _ingestSeq[prefix]) return;
      const sec = Math.round((Date.now() - started) / 1000);
      setNote(prefix + 'FileNote', `正在处理 ${f.name}（${sec} 秒）…${sec >= 8 ? ' 首次加载本地识别引擎可能需十几秒' : ''}`);
    }, 3000);
    try {
      const r = await apiUpload('/api/ingest/file_b64', f, (pct) => {
        if (my === _ingestSeq[prefix]) {
          setNote(prefix + 'FileNote', pct < 100 ? `正在上传 ${f.name} （${pct}%）...` : `正在识别 ${f.name} ...`);
        }
      });
      if (my !== _ingestSeq[prefix]) return;
      applyIngestResult(prefix, r);
    } catch (e) {
      if (my !== _ingestSeq[prefix]) return;
      let recovered = false;
      try {
        const last = await api('/api/ingest/last', {}, 8000);
        if (last && last.text && last.filename &&
            (last.filename === f.name || last.filename.endsWith('_' + f.name)) &&
            Date.now() - last.time * 1000 < 10 * 60 * 1000) {
          applyIngestResult(prefix, {text: last.text, note: `✓ 已从服务端恢复识别结果：${last.filename}（${last.text.length} 字）`}, true);
          recovered = true;
        }
      } catch (_) {}
      if (!recovered) setNote(prefix + 'FileNote', '解析失败：' + e.message + '（可点「读取已识别结果」取回服务端结果）', true);
    } finally {
      clearInterval(beatTimer);
      if (my === _ingestSeq[prefix]) _ingestPending[prefix] = false;
    }
  };

  const fileInput = $(prefix + 'File');
  fileInput.onchange = async () => {
    const f = fileInput.files[0];
    fileInput.value = '';
    await startChunkUpload(f);
  };

  // 支持拖拽文件到上传区（不弹系统文件对话框）
  const dropZone = fileInput && fileInput.previousElementSibling;
  if (dropZone && dropZone.classList.contains('upload-zone')) {
    dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.style.borderColor = '#2563eb'; });
    dropZone.addEventListener('dragleave', () => { dropZone.style.borderColor = ''; });
    dropZone.addEventListener('drop', e => {
      e.preventDefault();
      dropZone.style.borderColor = '';
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) startChunkUpload(f);
    });
  }

  $(prefix + 'UrlBtn').onclick = async () => {
    const url = $(prefix + 'Url').value.trim();
    if (!url) return toast('请输入网址', true);
    const my = ++_ingestSeq[prefix];
    _ingestPending[prefix] = true;
    setNote(prefix + 'UrlNote', '正在读取网址...');
    try {
      const r = await api('/api/ingest/url', {
        method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({url})
      });
      if (my !== _ingestSeq[prefix]) return;
      if (r.text) {
        $(textId).value = r.text;
        syncChars(textId, charsId);
      }
      setNote(prefix + 'UrlNote', r.note || `✓ 已读取 ${r.text.length} 字`, !!r.note && !r.text);
    } catch (e) {
      if (my === _ingestSeq[prefix]) setNote(prefix + 'UrlNote', '读取失败：' + e.message, true);
    } finally {
      if (my === _ingestSeq[prefix]) _ingestPending[prefix] = false;
    }
  };

  const zone = $(prefix + 'PasteZone');
  const pasteNote = prefix + 'PasteNote';
  zone.addEventListener('paste', async (e) => {
    const items = e.clipboardData?.items || [];
    const imgs = [];
    for (const it of items) {
      if (it.type.startsWith('image/')) {
        const file = it.getAsFile();
        if (file) imgs.push(await fileToBase64(file));
      }
    }
    if (imgs.length) {
      e.preventDefault();
      setNote(pasteNote, `正在识别 ${imgs.length} 张图片...`);
      try {
        const r = await api('/api/ingest/image', {
          method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({images: imgs})
        });
        if (r.text) zone.innerText = (zone.innerText.trim() ? zone.innerText.trim() + '\n\n' : '') + r.text;
        setNote(pasteNote, r.note || `✓ 图片识别完成，提取 ${r.text.length} 字`, !!r.note && !r.text);
      } catch (err) {
        setNote(pasteNote, '图片识别失败：' + err.message, true);
      }
    }
  });

  const imgInput = $(prefix + 'PasteImg');
  imgInput.onchange = async () => {
    const files = [...imgInput.files];
    if (!files.length) return;
    setNote(pasteNote, `正在识别 ${files.length} 张图片...`);
    const imgs = await Promise.all(files.map(fileToBase64));
    try {
      const r = await api('/api/ingest/image', {
        method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({images: imgs})
      });
      if (r.text) zone.innerText = (zone.innerText.trim() ? zone.innerText.trim() + '\n\n' : '') + r.text;
      setNote(pasteNote, r.note || `✓ 图片识别完成，提取 ${r.text.length} 字`, !!r.note && !r.text);
    } catch (err) {
      setNote(pasteNote, '图片识别失败：' + err.message, true);
    }
    imgInput.value = '';
  };

  $(prefix + 'PasteToText').onclick = () => {
    const t = zone.innerText.trim();
    if (!t) return toast('粘贴区为空', true);
    $(textId).value = t;
    syncChars(textId, charsId);
    toast('✓ 已同步到文本区');
  };
}

// ==================== 案卷数据 ====================
async function loadCases(silent = false) {
  try {
    const d = await api('/api/cases');
    casesCache = d.cases || [];
    renderFoot(d.stats);
    renderJdLibrary();
    return casesCache;
  } catch (e) {
    toast('加载案卷失败：' + e.message, true);
    return [];
  }
}

function renderFoot(stats) {
  if (!stats) return;
  $('footTotal').textContent = stats.total || 0;
  $('footWaiting').textContent = stats['待投递'] || 0;
  $('stats').innerHTML = `
    <div class="stat"><b>${stats.total || 0}</b><span>案卷</span></div>
    <div class="stat"><b>${stats.matched || 0}</b><span>已匹配</span></div>
    <div class="stat"><b>${stats['待投递'] || 0}</b><span>待投递</span></div>
    <div class="stat"><b>${stats['已投递待面试'] || 0}</b><span>待面试</span></div>
    <div class="stat"><b>${stats['已面试'] || 0}</b><span>已面试</span></div>`;
}

function caseOptions(list, placeholder = '请选择案卷') {
  if (!list.length) return '<option value="">暂无案卷</option>';
  return `<option value="">${placeholder}</option>` + list.map(c =>
    `<option value="${c.id}">#${c.id} ${esc(c.title || '未命名岗位')} · ${esc(c.company || '')}（${c.match_score ?? '未匹配'}分）</option>`
  ).join('');
}

// ==================== 看板 ====================
async function loadDashboard() {
  try {
    const d = await api('/api/dashboard');
    renderFoot(d.stats);
    const f = d.funnel;
    const max = Math.max(...f.stages.map(s => s.count), 1);
    const colors = ['#0a66c2', '#2563eb', '#7c3aed', '#db2777', '#dc2626'];
    $('funnelBox').innerHTML = f.stages.map((s, i) => `
      <div class="funnel-row">
        <div class="funnel-label">${s.key}</div>
        <div class="funnel-track"><div class="funnel-bar" style="width:${Math.max(12, s.count / max * 100)}%;background:${colors[i]}"><span>${s.count}</span></div></div>
        <div class="funnel-rate">${i === 0 ? '基准' : s.rate + '%'}</div>
      </div>`).join('');
    const sc = d.stats;
    $('stageCards').innerHTML = `
      <div class="stage-card" onclick="goStage('')"><div class="stage-icon">📥</div><div class="stage-num">${sc.total}</div><div class="stage-label">全部案卷</div></div>
      <div class="stage-card" onclick="goStage('待投递')"><div class="stage-icon">📮</div><div class="stage-num">${sc['待投递']}</div><div class="stage-label">待投递</div></div>
      <div class="stage-card" onclick="goStage('已投递待面试')"><div class="stage-icon">🗓️</div><div class="stage-num">${sc['已投递待面试']}</div><div class="stage-label">已投递待面试</div></div>
      <div class="stage-card" onclick="goStage('已面试')"><div class="stage-icon">✅</div><div class="stage-num">${sc['已面试']}</div><div class="stage-label">已面试</div></div>`;
    const cases = d.cases || [];
    $('recentCases').innerHTML = cases.length ? cases.slice(0, 12).map(c => `
      <div class="recent-item" onclick="openCase(${c.id})">
        <span class="recent-dot"></span><b>${esc(c.title || '未命名岗位')}</b> · ${esc(c.company || '未填公司')}
        <span class="stage-pill">${esc(c.status)}</span>
        <small>匹配 ${c.match_score ?? '-'} 分 · ${esc((c.created_at || '').slice(0, 16))} ${c.tailored ? '· 已定制简历' : ''}</small>
      </div>`).join('') : '<div class="empty small">暂无案卷，先到「JD 导入」录入一份职位描述</div>';
  } catch (e) { toast('看板加载失败：' + e.message, true); }
}

function goStage(status) { window._stageFilter = status; switchPage('feedback'); }
function openCase(id) { currentCaseId = id; switchPage('match'); }

// ==================== JD 导入与重点抽取 ====================
$('createCaseBtn').onclick = async () => {
  if ($('jd-paste').classList.contains('active')) $('jdPasteToText').click();
  const text = $('jdText').value.trim();
  if (text.length < 10) return toast('请先导入或粘贴 JD 内容', true);
  setNote('jdResult', '正在抽取岗位重点...');
  try {
    const r = await api('/api/cases', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({jd_text: text, jd_source: 'manual', jd_files: []})
    });
    currentCaseId = r.case.id;
    setNote('jdResult', `✓ 岗位重点已抽取并保存（#${r.case.id}）`);
    toast(`✓ 岗位重点已保存（#${r.case.id}）`);
    renderJdInfo(r.case);
    await loadCases(true);
  } catch (e) {
    setNote('jdResult', '抽取失败：' + e.message, true);
    toast('抽取失败：' + e.message, true);
  }
};

function renderJdInfo(c) {
  $('jdInfoCard').style.display = 'block';
  $('jdInfoCard').dataset.id = c.id;
  const info = c.jd_info || {};
  $('jdInfoGrid').innerHTML = `
    <div class="field"><label>岗位名称</label><input id="infoTitle" value="${esc(info.title || '')}"></div>
    <div class="field"><label>公司名称</label><input id="infoCompany" value="${esc(info.company || '')}"></div>
    <div class="field"><label>薪资</label><input id="infoSalary" value="${esc(info.salary || '')}"></div>
    <div class="field"><label>城市</label><input id="infoCity" value="${esc(info.city || '')}"></div>
    <div class="field" style="grid-column:1/-1"><label>核心技能关键词</label><input id="infoSkills" value="${esc((info.skills || []).join('、'))}"></div>
    <div class="field" style="grid-column:1/-1"><label>一句话概述</label><input id="infoSummary" value="${esc(info.summary || '')}"></div>`;
  const skills = info.skills || [];
  const reqs = info.requirements || [];
  $('jdInfoExtra').innerHTML = `
    <div><b>核心技能关键词：</b>${skills.length ? skills.map(s => `<span class="tag hit">${esc(s)}</span>`).join(' ') : '—'}</div>
    ${reqs.length ? `<div style="margin-top:8px"><b>关键任职要求：</b><ul>${reqs.slice(0, 8).map(r => `<li>${esc(r)}</li>`).join('')}</ul></div>` : ''}
    ${info.summary ? `<div style="margin-top:8px"><b>一句话概述：</b>${esc(info.summary)}</div>` : ''}`;
  renderJdLibrary();
}

$('saveJdInfoBtn').onclick = async () => {
  const id = $('jdInfoCard').dataset.id;
  if (!id) return;
  const info = {
    title: $('infoTitle').value.trim(), company: $('infoCompany').value.trim(),
    salary: $('infoSalary').value.trim(), city: $('infoCity').value.trim(),
    skills: $('infoSkills').value.split(/[、,，\s]+/).filter(Boolean),
    summary: $('infoSummary').value.trim(),
  };
  try {
    await api(`/api/case/${id}`, {
      method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify(info)
    });
    toast('✓ 岗位重点已保存');
    await loadCases(true);
  } catch (e) { toast('保存失败：' + e.message, true); }
};

function renderJdLibrary() {
  const box = $('jdLibrary');
  if (!box) return;
  const list = casesCache || [];
  if (!list.length) { box.innerHTML = '<div class="empty small">暂无已抽取岗位，请先在上方导入 JD</div>'; return; }
  const active = Number($('jdInfoCard').dataset.id);
  box.innerHTML = list.map(c => {
    const info = c.jd_info || {};
    const skills = (info.skills || []).slice(0, 5).join('、');
    return `<div class="library-item ${active === c.id ? 'selected' : ''}" data-id="${c.id}">
      <div class="lib-main">
        <div class="lib-title">🎯 ${esc(c.title || '未命名岗位')} ${c.company ? `<span class="tag">${esc(c.company)}</span>` : ''} <span class="tag">${esc(c.status || '待投递')}</span></div>
        <div class="lib-sub">${esc([c.city, c.salary, skills].filter(Boolean).join(' · ') || '未提取到重点，可点开补充')}</div>
      </div>
      <button class="lib-del" data-del="${c.id}" title="删除该岗位">删除</button>
    </div>`;
  }).join('');
  box.querySelectorAll('.library-item').forEach(el => el.onclick = (e) => {
    if (e.target.dataset.del) return;
    const c = casesCache.find(x => x.id === parseInt(el.dataset.id));
    if (c) { currentCaseId = c.id; renderJdInfo(c); toast(`已载入岗位 #${c.id} 的重点`); }
  });
  box.querySelectorAll('.lib-del').forEach(btn => btn.onclick = async (e) => {
    e.stopPropagation();
    const id = parseInt(btn.dataset.del);
    if (!confirm(`确定删除岗位 #${id} 及其匹配记录？`)) return;
    try {
      await api(`/api/case/${id}`, {method: 'DELETE'});
      if (Number($('jdInfoCard').dataset.id) === id) $('jdInfoCard').style.display = 'none';
      await loadCases(true);
      toast('✓ 已删除');
    } catch (err) { toast('删除失败：' + err.message, true); }
  });
}

// ==================== 简历导入与识别 ====================
async function loadResumes(silent = false) {
  try {
    const d = await api('/api/resumes');
    resumesCache = d.resumes || [];
    renderResumeLibrary();
    return resumesCache;
  } catch (e) {
    if (!silent) toast('加载简历库失败：' + e.message, true);
    return [];
  }
}

async function loadResumePage() {
  await loadResumes(true);
  cancelIngest('res');
}

$('parseResumeBtn').onclick = async () => {
  if (_ingestPending.res) return toast('简历正在导入解析中，请稍候', true);
  if ($('res-paste').classList.contains('active')) $('resPasteToText').click();
  const text = $('resText').value.trim();
  if (text.length < 20) return toast('请先导入或粘贴简历内容', true);
  setNote('resParseResult', '正在识别简历关键信息...');
  try {
    const r = await api('/api/resumes', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({text, source: 'manual', files: [], ai: true})
    });
    currentResumeId = r.resume.id;
    setNote('resParseResult', `✓ 简历 #${r.resume.id} 已识别并保存`);
    toast(`✓ 简历已识别并保存（#${r.resume.id}）`);
    renderResumeInfo(r.resume);
    await loadResumes(true);
  } catch (e) {
    setNote('resParseResult', '识别失败：' + e.message, true);
    toast('识别失败：' + e.message, true);
  }
};

function renderResumeInfo(r) {
  $('resumeInfoCard').style.display = 'block';
  $('resumeInfoCard').dataset.id = r.id;
  const i = r.info || {};
  $('resumeInfoGrid').innerHTML = `
    <div class="field"><label>姓名 / 称呼</label><input id="rInfoName" value="${esc(i.name || '')}" placeholder="未识别可手动填写"></div>
    <div class="field"><label>岗位 / 职位</label><input id="rInfoTitle" value="${esc(i.title || '')}"></div>
    <div class="field"><label>工作年限</label><input id="rInfoYears" value="${esc(i.years || '')}"></div>
    <div class="field"><label>技能关键词</label><input id="rInfoSkills" value="${esc((i.skills || []).join('、'))}"></div>`;
  const ul = arr => arr && arr.length ? `<ul>${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '—';
  $('resumeInfoExtra').innerHTML = `
    <div><b>一句话概述：</b>${esc(i.summary || '') || '—'}</div>
    <div style="margin-top:6px"><b>识别到的公司：</b>${esc((i.companies || []).join('、') || '—')}</div>
    <div style="margin-top:6px"><b>教育背景：</b>${esc((i.education || []).join('；') || '—')}</div>
    ${(i.highlights || []).length ? `<div style="margin-top:6px"><b>量化亮点：</b>${ul(i.highlights)}</div>` : ''}
    <details style="margin-top:8px"><summary>查看识别后的简历全文（${(r.text || '').length} 字）</summary><div class="jd-box">${esc(r.text || '').replace(/\n/g, '<br>')}</div></details>`;
  renderResumeLibrary();
}

$('saveResumeInfoBtn').onclick = async () => {
  const id = $('resumeInfoCard').dataset.id;
  if (!id) return;
  const info = {
    name: $('rInfoName').value.trim(), title: $('rInfoTitle').value.trim(),
    years: $('rInfoYears').value.trim(),
    skills: $('rInfoSkills').value.split(/[、,，\s]+/).filter(Boolean),
  };
  try {
    await api(`/api/resumes/${id}`, {
      method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify({info})
    });
    toast('✓ 简历识别信息已保存');
    await loadResumes(true);
  } catch (e) { toast('保存失败：' + e.message, true); }
};

function renderResumeLibrary() {
  const box = $('resumeLibrary');
  if (!box) return;
  if (!resumesCache.length) { box.innerHTML = '<div class="empty small">暂无已识别简历，请先在上方导入简历</div>'; return; }
  const active = Number($('resumeInfoCard').dataset.id);
  box.innerHTML = resumesCache.map(r => {
    const i = r.info || {};
    return `<div class="library-item ${active === r.id ? 'selected' : ''}" data-id="${r.id}">
      <div class="lib-main">
        <div class="lib-title">📝 ${esc(i.name || '未命名简历')} ${i.title ? `<span class="tag">${esc(i.title)}</span>` : ''} ${i.years ? `<span class="tag">${esc(i.years)}</span>` : ''}</div>
        <div class="lib-sub">${esc([(i.skills || []).slice(0, 5).join('、'), (r.text || '').length + ' 字'].filter(Boolean).join(' · '))}</div>
      </div>
      <button class="lib-del" data-del="${r.id}" title="删除该简历">删除</button>
    </div>`;
  }).join('');
  box.querySelectorAll('.library-item').forEach(el => el.onclick = (e) => {
    if (e.target.dataset.del) return;
    const r = resumesCache.find(x => x.id === parseInt(el.dataset.id));
    if (r) {
      currentResumeId = r.id;
      $('resText').value = r.text || '';
      syncChars('resText', 'resChars');
      renderResumeInfo(r);
      toast(`已载入简历 #${r.id}`);
    }
  });
  box.querySelectorAll('.lib-del').forEach(btn => btn.onclick = async (e) => {
    e.stopPropagation();
    const id = parseInt(btn.dataset.del);
    if (!confirm(`确定删除简历 #${id}？`)) return;
    try {
      await api(`/api/resumes/${id}`, {method: 'DELETE'});
      if (Number($('resumeInfoCard').dataset.id) === id) { $('resumeInfoCard').style.display = 'none'; currentResumeId = null; }
      await loadResumes(true);
      toast('✓ 已删除');
    } catch (err) { toast('删除失败：' + err.message, true); }
  });
}

// ==================== 简历匹配（岗位 + 简历任选） ====================
async function loadMatchPage() {
  const [cases] = await Promise.all([loadCases(true), loadResumes(true)]);
  const csel = $('matchCaseSelect');
  csel.innerHTML = caseOptions(cases, '请选择一份已抽取岗位');
  if (currentCaseId && cases.some(c => c.id === currentCaseId)) csel.value = String(currentCaseId);
  else if (cases.length) { csel.value = String(cases[0].id); currentCaseId = cases[0].id; }
  else currentCaseId = null;

  const rsel = $('matchResumeSelect');
  rsel.innerHTML = resumeOptions();
  if (currentResumeId && resumesCache.some(r => r.id === currentResumeId)) rsel.value = String(currentResumeId);
  else if (resumesCache.length) { rsel.value = String(resumesCache[0].id); currentResumeId = resumesCache[0].id; }
  else currentResumeId = null;

  renderMatchCase(true);
  renderMatchResume();
}

function resumeOptions() {
  const opts = resumesCache.map(r => {
    const i = r.info || {};
    const label = [i.name, i.title, i.years].filter(Boolean).join(' · ') || '未命名简历';
    return `<option value="${r.id}">#${r.id} ${esc(label)}（${(r.text || '').length} 字）</option>`;
  });
  const c = currentMatchCase();
  if (c && c.resume_text) opts.push(`<option value="case">案卷 #${c.id} 内已有简历（历史）</option>`);
  if (!opts.length) return '<option value="">简历库为空，请先到「简历导入」识别简历</option>';
  return '<option value="">请选择一份已识别简历</option>' + opts.join('');
}

$('matchCaseSelect').onchange = () => {
  currentCaseId = parseInt($('matchCaseSelect').value) || null;
  renderMatchCase(true);
  renderMatchResume(true);
};
$('matchResumeSelect').onchange = () => {
  currentResumeId = parseInt($('matchResumeSelect').value) || null;
  renderMatchResume();
};

function currentMatchCase() { return casesCache.find(c => c.id === currentCaseId) || null; }
function currentMatchResume() { return resumesCache.find(r => r.id === currentResumeId) || null; }

function renderMatchCase(resetResume = false) {
  const c = currentMatchCase();
  if (!c) {
    $('matchJdSummary').innerHTML = '<div class="empty">请先到「JD 导入」抽取岗位重点</div>';
    $('matchResult').style.display = 'none';
    return;
  }
  const info = c.jd_info || {};
  $('matchJdSummary').innerHTML = `
    <div class="jd-sum-title">🎯 ${esc(c.title || '未命名岗位')} ${c.salary ? `<span class="salary">${esc(c.salary)}</span>` : ''}</div>
    <div class="jd-sum-meta">${esc(c.company || '未填公司')} · ${esc(c.city || '地点未标明')} · ${(info.skills || []).slice(0, 8).map(s => `<span class="tag">${esc(s)}</span>`).join('')}</div>
    <details class="jd-sum-details"><summary>查看 JD 全文</summary><div class="jd-box">${esc(c.jd_text).replace(/\n/g, '<br>')}</div></details>`;
  if (c.tailored) {
    $('matchResult').style.display = 'block';
    renderMatchScore(c);
    renderTailored(c.tailored);
  } else $('matchResult').style.display = 'none';
}

function renderMatchResume(resetOptions = false) {
  const sel = $('matchResumeSelect');
  if (resetOptions || !sel.options.length) sel.innerHTML = resumeOptions();
  const r = currentMatchResume();
  if (sel.value === 'case') {
    const c = currentMatchCase();
    $('matchResumeSummary').innerHTML = `<div class="jd-sum-title">📝 案卷内已有简历（历史）</div><div class="jd-sum-meta">${c ? (c.resume_text || '').length : 0} 字 · 直接用于本次匹配</div>`;
    return;
  }
  if (!r) { $('matchResumeSummary').innerHTML = '<div class="empty">请选择一份已识别简历，或先到「简历导入」</div>'; return; }
  const i = r.info || {};
  $('matchResumeSummary').innerHTML = `
    <div class="jd-sum-title">📝 ${esc(i.name || '未命名简历')} ${i.title ? `<span class="salary">${esc(i.title)}</span>` : ''}</div>
    <div class="jd-sum-meta">${esc([i.years, ...(i.skills || []).slice(0, 8)].filter(Boolean).join(' · ') || '未识别到关键信息')} · ${(r.text || '').length} 字</div>
    <details class="jd-sum-details"><summary>查看简历全文</summary><div class="jd-box">${esc(r.text || '').replace(/\n/g, '<br>')}</div></details>`;
}

$('doMatchBtn').onclick = async () => {
  const c = currentMatchCase();
  if (!c) return toast('请先选择已抽取的岗位', true);
  const selVal = $('matchResumeSelect').value;
  let body = {ai: true};
  if (selVal === 'case') body.resume_text = c.resume_text || '';
  else {
    const r = currentMatchResume();
    if (!r) return toast('请先选择已识别的简历', true);
    body.resume_id = r.id;
  }
  setNote('matchResultNote', '正在匹配打分并按 JD 定向修改简历（本地模型首次可能需十几秒）...');
  try {
    const r = await api(`/api/case/${c.id}/match`, {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
    });
    setNote('matchResultNote', `✓ 匹配 ${r.match.score} 分 · ${r.used_ai ? 'AI 定向修改' : '规则整理'} · 已进入「待投递」`);
    toast(`✓ 匹配完成：${r.match.score} 分`);
    await loadCases(true);
    renderMatchCase(true);
    renderMatchResume(true);
  } catch (e) {
    setNote('matchResultNote', '匹配失败：' + e.message, true);
    toast('匹配失败：' + e.message, true);
  }
};

function renderMatchScore(c) {
  const d = c.match_detail || {};
  const ev = d.hit_evidence || {};
  const bd = d.breakdown || {};
  const evText = (d.hit_skills || []).map(s => `${s}←「${ev[s] || s}」`).join(' · ');
  const bdText = ['技能', '职责', '年限', '量化', '岗位'].map(k => `${k} ${bd[k] ?? '-'}`).join(' · ');
  $('matchAiBadge').innerHTML = c.tailored ? '<span class="ai-badge ok">✓ 已针对 JD 定向修改</span>' : '';
  $('matchScoreBox').innerHTML = `
    <div class="mscore-top">
      <div class="mscore-num ${c.match_score >= 75 ? 'high' : c.match_score >= 55 ? 'mid' : 'low'}">${c.match_score ?? '-'}</div>
      <div><h3>${esc(c.match_level || '')}</h3><p>技能命中 ${d.skill_rate ?? '-'}% · 职责命中 ${d.req_rate ?? '-'}% · 量化成果 ${d.quant ?? 0} 处</p></div>
    </div>
    <div class="mscore-tags">
      <div><b>✅ 命中技能</b> ${(d.hit_skills || []).map(s => `<span class="tag hit" title="命中依据：${esc(ev[s] || s)}">${esc(s)}</span>`).join('') || '—'}</div>
      <div><b>⚠️ 待补充</b> ${(d.miss_skills || []).map(s => `<span class="tag miss">${esc(s)}</span>`).join('') || '—'}</div>
    </div>
    ${evText ? `<div class="mscore-evidence"><b>命中依据</b>${esc(evText)}</div>` : ''}
    ${bdText ? `<div class="mscore-evidence"><b>评分构成</b>${esc(bdText)}</div>` : ''}
    <div class="mscore-sug"><b>💡 优化建议</b><ul>${(d.suggestions || []).map(s => `<li>${esc(s)}</li>`).join('')}</ul></div>`;
}

function renderTailored(t) {
  const sec = (title, body) => body ? `<div class="tr-sec"><h4>${title}</h4>${body}</div>` : '';
  const isSub = s => (s.length <= 20 && /[：:]$/.test(s)) || (s.length <= 10 && !/[，,、。；;：:！!？?]/.test(s));
  const bullets = arr => {
    let out = '', buf = [];
    const flush = () => { if (buf.length) { out += `<ul>${buf.join('')}</ul>`; buf = []; } };
    (arr || []).forEach(b => {
      const s = String(b || '').trim();
      if (!s) return;
      if (isSub(s)) { flush(); out += `<div class="tr-subhead">${esc(s)}</div>`; }
      else buf.push(`<li>${esc(s)}</li>`);
    });
    flush();
    return out;
  };
  const adv = (t.advantages || []).length ? `<ul>${t.advantages.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : '';
  const skills = (t.skills || []).map(s => `<span class="tag">${esc(s)}</span>`).join('');
  const exps = (t.experiences || []).map(e => `
    <div class="tr-item"><div class="tr-head">${esc([e.company, e.title].filter(Boolean).join(' · '))} <span class="tr-period">${esc(e.period)}</span></div>
      ${bullets(e.bullets)}</div>`).join('');
  const projs = (t.projects || []).map(p => `
    <div class="tr-item"><div class="tr-head">${esc([p.name, p.role].filter(Boolean).join(' · '))} <span class="tr-period">${esc(p.period)}</span></div>
      ${bullets(p.bullets && p.bullets.length ? p.bullets : (p.desc ? [p.desc] : []))}</div>`).join('');
  const edus = (t.education || []).map(e => `<div>${esc([e.school, e.degree, e.major, e.period].filter(Boolean).join(' · '))}</div>`).join('');
  const certs = (t.certificates || []).length ? `<ul>${t.certificates.map(c => `<li>${esc(c)}</li>`).join('')}</ul>` : '';
  const notes = (t.change_notes || []).length ? `<div class="tr-notes"><b>🔧 针对 JD 的调整</b><ul>${t.change_notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul></div>` : '';
  $('tailoredBox').innerHTML = `
    <h3 class="tr-title">${esc(t.target_title || '定制简历')}</h3>
    ${t.header ? `<div class="tr-header">${esc(t.header)}</div>` : ''}
    ${sec('求职概述', `<p>${esc(t.summary)}</p>`)}
    ${sec('核心优势', adv)}
    ${sec('技能关键词', skills)}
    ${sec('工作经历', exps)}
    ${sec('项目经历', projs)}
    ${sec('教育背景', edus)}
    ${sec('证书', certs)}
    ${notes}`;
}


$('rematchBtn').onclick = async () => {
  const c = currentMatchCase();
  if (!c) return;
  toast('正在按当前规则重新匹配评分...');
  try {
    await api(`/api/case/${c.id}/rematch`, {method:'POST'});
    await loadCases(true);
    renderMatchCase();
    toast('✓ 已重新计算匹配分与命中依据');
  } catch (e) { toast('失败：' + e.message, true); }
};

$('retailorBtn').onclick = async () => {
  const c = currentMatchCase();
  if (!c) return;
  toast('正在重新定向修改简历...');
  try {
    await api(`/api/case/${c.id}/retailor?ai=true`, {method:'POST'});
    await loadCases(true);
    renderMatchCase();
    toast('✓ 已重新生成定向简历');
  } catch (e) { toast('失败：' + e.message, true); }
};

$('exportPdfBtn').onclick = async () => {
  const c = currentMatchCase();
  if (!c) return;
  toast('正在生成 PDF...');
  try {
    const r = await api(`/api/case/${c.id}/pdf`);
    const a = document.createElement('a');
    a.href = r.url + '?t=' + Date.now();
    a.download = `定制简历_${c.id}.pdf`;
    document.body.appendChild(a); a.click(); a.remove();
    toast('✓ PDF 已导出');
  } catch (e) { toast('PDF 导出失败：' + e.message, true); }
};

$('goInterviewBtn').onclick = () => {
  const c = currentMatchCase();
  if (c) { interviewCaseId = c.id; switchPage('interview'); }
};

// ==================== 模拟面试（一页速查 + 模拟答案） ====================
const GENERAL_SHEET = `
  <div class="sheet-block general">
    <h3>🧭 通用速查 · 高频必背</h3>
    <div class="sheet-gen-grid">
      <div class="sheet-gen-card"><h4>👋 一分钟自我介绍</h4>
        <p><b>结构：</b>现在做什么 → 过去关键经历（带数字）→ 为什么匹配这个岗位。</p>
        <p><b>话术：</b>「我目前负责…，主导过…，把…从 X 提升到 Y，看到贵司这个岗位…所以特别想来。」</p></div>
      <div class="sheet-gen-card"><h4>⭐ 讲亮点 / STAR</h4>
        <p><b>S</b>情境 → <b>T</b>任务 → <b>A</b>行动 → <b>R</b>结果，务必带可量化结果。</p>
        <p>准备 3 个万能案例：管理力、解决难题、跨部门协作。</p></div>
      <div class="sheet-gen-card"><h4>🔁 高频追问</h4>
        <p>• 为什么离职 / 为什么选我们？<br>• 你的优势和短板？<br>• 期望薪资？<br>• 未来 3 年规划？</p></div>
      <div class="sheet-gen-card"><h4>❓ 反问面试官（加分）</h4>
        <p>• 这个岗位前 3 个月的重点是什么？<br>• 团队目前最大的挑战？<br>• 您希望候选人带来什么改变？</p></div>
    </div>
    <div class="sheet-gen-note">💡 临场提示：语速放慢、先结论后展开；不确定就诚实说「我会这样查证/推进」，不要硬编。带一份简历备查。</div>
  </div>`;

function goInterview(id) { interviewCaseId = id; switchPage('interview'); }

async function loadInterviewSheet(refresh = false, company = '') {
  const cases = await loadCases(true);
  const matched = cases.filter(c => c.resume_text || c.tailored);
  const sel = $('interviewCaseSelect');
  sel.innerHTML = caseOptions(matched, '请选择案卷');
  if (interviewCaseId && matched.some(c => c.id === interviewCaseId)) sel.value = String(interviewCaseId);
  else if (matched.length) { sel.value = String(matched[0].id); interviewCaseId = matched[0].id; }
  else {
    interviewCaseId = null;
    renderQaStatus();
    renderQaMessages();
    $('sheetBody').innerHTML = `<div class="empty">暂无已匹配简历的案卷，请先到「简历匹配」导入简历${GENERAL_SHEET}</div>`;
    return;
  }
  renderQaStatus();
  renderQaMessages();
  $('sheetBody').innerHTML = '<div class="ai-loading"><div class="spinner"></div>正在联网调研公司背景，并依据 JD 生成一对一模拟面试...</div>';
  try {
    const qs = new URLSearchParams({ai: 'true'});
    if (refresh) qs.set('refresh', '1');
    if (company) qs.set('company', company);
    const data = await api(`/api/case/${interviewCaseId}/interview?${qs.toString()}`);
    renderInterviewSheet(data);
  } catch (e) {
    $('sheetBody').innerHTML = `<div class="ai-loading err">生成失败：${esc(e.message)}<br><small>可点「重新生成」重试${GENERAL_SHEET}</small></div>`;
  }
}

function renderInterviewSheet(data) {
  const meta = data.meta || {};
  const aiBadge = meta.used_ai
    ? `<span class="ai-badge ok">🤖 AI 定制 · ${esc(meta.model || meta.mode)}</span>`
    : `<span class="ai-badge warn">⚙️ 规则生成</span>`;
  const ctx = data.job || {};
  const c = casesCache.find(x => x.id === interviewCaseId) || {};
  const head = `
    <div class="sheet-head"><div class="sheet-head-main">
      <h2>🎤 ${esc(ctx.title || c.title || '岗位')} 一对一模拟面试 ${aiBadge}</h2>
      <div class="sheet-meta">
        <span>🏢 ${esc(ctx.company || c.company || '未知公司')}</span>
        <span>🎯 匹配 ${c.match_score ?? '-'} 分</span>
        <span>📝 共 ${meta.count || 0} 题（含模拟答案）</span>
        <span>📌 阶段：${esc(c.status || '待投递')}</span>
      </div>
    </div></div>`;
  const r = data.company_research || {};
  const sigs = ((r.inference || {}).signals || []);
  const profileRows = Object.entries(r.profile || {}).map(([label, segs]) =>
    `<div class="cr-profile-row"><b>${esc(label)}</b><span>${(segs || []).map(s => esc(s)).join('；')}</span></div>`).join('');
  const sourcesHtml = (r.sources || []).slice(0, 5).map(s => `
    <li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a><span>${esc((s.snippet || '').slice(0, 130))}</span></li>`).join('');
  const researchHtml = `
    <div class="sheet-block company-research">
      <h3>🏢 公司背景调研 <span class="cr-status ${r.found ? 'ok' : 'warn'}">${r.found ? '已检索到公开信息' : '未检索到可确认信息'}</span></h3>
      <div class="cr-body">
        <div class="cr-line"><b>调研对象：</b>${esc(r.company || ctx.company || '未标明公司')}</div>
        ${r.note ? `<div class="cr-note">${esc(r.note)}</div>` : ''}
        ${profileRows ? `<div class="cr-profile">${profileRows}</div>` : ''}
        ${sigs.length ? `<div class="cr-signals"><b>📊 公司现状初步推断</b><ul>${sigs.map(x => `<li><span class="cr-basis ${x.basis === '公开信息' ? 'pub' : 'jd'}">${esc(x.basis)}</span>${esc(x.text)}</li>`).join('')}</ul></div>` : ''}
        ${sourcesHtml ? `<details class="cr-sources"><summary>公开信息来源（${(r.sources || []).length} 条，点击可核对）</summary><ul>${sourcesHtml}</ul></details>` : ''}
        <div class="cr-edit"><input id="companyNameInput" placeholder="公司名未识别或检索不准？输入公司全称后重新调研" value="${esc(r.company && r.company !== '贵公司' ? r.company : '')}"><button id="companyResearchBtn" class="btn ghost small">🔍 按此公司重新调研</button></div>
      </div>
    </div>`;
  const dimHtml = (data.dimensions || []).map(dim => `
    <div class="sheet-block">
      <h3>${dim.icon || '❓'} ${esc(dim.label)}<span class="sheet-dim-count">${(dim.questions || []).length} 题</span></h3>
      <div class="sheet-qlist">
        ${(dim.questions || []).map((q, qi) => `
          <div class="sheet-q">
            <div class="sheet-q-title"><span class="sheet-qnum">${qi + 1}</span>${esc(q.q)}</div>
            <div class="sheet-q-ans">
              <div class="sheet-qpoint"><b>🎯 考察点</b>${esc(q.point || '—')}</div>
              <div class="sheet-qtip"><b>💬 回答提示</b>${esc(q.tip || '—')}</div>
            </div>
            <div class="sheet-q-answer"><b>🗣️ 模拟答案（可照读）</b><p>${esc(q.answer || '—')}</p></div>
          </div>`).join('')}
      </div>
    </div>`).join('');
  $('sheetBody').innerHTML = head + researchHtml + `
    <div class="sheet-hint">📌 一页速查：问题依据 JD 与公司现状设计，不按简历逐条追问；修改后简历仅用于模拟答案中自然引用真实经历与数据，可直接照读。</div>` +
    dimHtml + GENERAL_SHEET +
    `<div class="sheet-footnote">共 ${meta.count || 0} 题 · ${meta.used_ai ? 'AI 结合岗位 JD 与公司现状定制（简历仅作答案素材）' : '规则生成'}。公司现状为初步推断，仅作练习参考，实际面试以面试官为准。</div>`;
  const researchBtn = $('companyResearchBtn');
  if (researchBtn) researchBtn.onclick = () => {
    const name = ($('companyNameInput').value || '').trim();
    if (!name) return toast('请输入公司全称', true);
    loadInterviewSheet(true, name);
  };
}

$('interviewCaseSelect').onchange = (e) => { interviewCaseId = parseInt(e.target.value); renderQaStatus(); renderQaMessages(); loadInterviewSheet(); };
$('interviewRegenBtn').onclick = () => loadInterviewSheet(true);
$('sheetPrintBtn').onclick = () => window.print();

// ==================== 自定义问答（本地模型 / API 直接回答） ====================
const qaThreads = {};
let qaBusy = false;

function qaKey() { return interviewCaseId || 0; }
function qaThread() { const k = qaKey(); if (!qaThreads[k]) qaThreads[k] = []; return qaThreads[k]; }

function renderQaStatus() {
  const cfg = aiConfig || {};
  const p = providersMeta.find(x => x.key === cfg.provider) || {name: '本地模型'};
  const model = (cfg.provider === 'local' || !cfg.provider)
    ? ((cfg.local || {}).model || 'qwen2.5:7b')
    : ((cfg.api || {}).model || p.model || '');
  const c = casesCache.find(x => x.id === interviewCaseId);
  $('qaStatus').innerHTML = `<span class="tag hit">🤖 ${esc(p.name)}${model ? ' · ' + esc(model) : ''}</span>`
    + `<span>当前对话：${c ? esc((c.title || '案卷 #' + c.id) + (c.company ? ' · ' + c.company : '')) : '通用（未选择案卷）'}</span>`
    + `<span class="muted">可在「设置」切换本地模型或 API</span>`;
  $('qaUseContext').disabled = !c;
  if (!c) $('qaUseContext').checked = false;
}

function renderQaMessages() {
  const box = $('qaMessages');
  const list = qaThread();
  if (!list.length) {
    box.innerHTML = '<div class="qa-empty">还没有提问。输入你的个性化问题，或点上方快捷问题开始。</div>';
    return;
  }
  box.innerHTML = list.map((m, i) => {
    if (m.role === 'user') return `<div class="qa-msg user">${esc(m.content)}</div>`;
    if (m.role === 'error') return `<div class="qa-msg err">${esc(m.content)}</div>`;
    if (m.role === 'loading') return `<div class="qa-msg assistant"><span class="qa-loading"><span class="spinner"></span>正在思考并生成回答…</span></div>`;
    return `<div class="qa-msg assistant">${esc(m.content)}<div class="qa-msg-meta"><span>${esc(m.meta || '')}</span><button class="qa-copy" data-idx="${i}">复制回答</button></div></div>`;
  }).join('');
  box.scrollTop = box.scrollHeight;
  box.querySelectorAll('.qa-copy').forEach(btn => btn.onclick = () => {
    const item = list[parseInt(btn.dataset.idx)];
    if (item && item.content) copyQaText(item.content);
  });
}

function copyQaText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => toast('✓ 已复制回答')).catch(() => fallbackCopy(text));
  } else fallbackCopy(text);
}
function fallbackCopy(text) {
  const ta = document.createElement('textarea');
  ta.value = text; document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy'); toast('✓ 已复制回答'); }
  catch (e) { toast('复制失败，请手动选中文本', true); }
  document.body.removeChild(ta);
}

async function sendQa(question) {
  const q = (question || '').trim();
  if (!q) return toast('请输入问题', true);
  if (qaBusy) return toast('正在回答上一个问题，请稍候', true);
  const key = qaKey();
  if (!qaThreads[key]) qaThreads[key] = [];
  const thread = qaThreads[key];
  const history = thread.filter(m => m.role === 'user' || m.role === 'assistant')
    .map(m => ({role: m.role, content: m.content})).slice(-10);
  thread.push({role: 'user', content: q});
  thread.push({role: 'loading', content: ''});
  $('qaInput').value = '';
  qaBusy = true;
  $('qaSendBtn').disabled = true;
  renderQaMessages();
  try {
    const r = await api('/api/interview/ask', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        question: q, case_id: key || null, history,
        use_context: !!($('qaUseContext').checked && key),
      }),
    });
    thread.pop();
    thread.push({role: 'assistant', content: r.answer || '（模型未返回内容）',
      meta: `${r.used_context ? '结合案卷' : '通用回答'} · ${r.provider || ''}${r.model ? ' / ' + r.model : ''}`});
  } catch (e) {
    thread.pop();
    thread.push({role: 'error', content: '回答失败：' + e.message + '（可在「设置」检查模型配置或测试连接）'});
    toast('回答失败：' + e.message, true);
  } finally {
    qaBusy = false;
    $('qaSendBtn').disabled = false;
    renderQaMessages();
  }
}

$('qaSendBtn').onclick = () => sendQa($('qaInput').value);
$('qaInput').onkeydown = (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendQa($('qaInput').value); } };
$('qaClearBtn').onclick = () => { qaThreads[qaKey()] = []; renderQaMessages(); };
document.querySelectorAll('#qaChips .qa-chip').forEach(btn => btn.onclick = () => sendQa(btn.dataset.q));

// ==================== 投递反馈（人工判定） ====================
async function loadFeedback() {
  const cases = await loadCases(true);
  const filter = window._stageFilter || '';
  window._stageFilter = '';
  const stages = ['待投递', '已投递待面试', '已面试'];
  $('feedbackBoard').innerHTML = stages.map(s => {
    const list = cases.filter(c => c.status === s);
    return `
      <div class="fb-col" data-stage="${s}">
        <div class="fb-col-head"><span>${s === '待投递' ? '📮' : s === '已投递待面试' ? '🗓️' : '✅'} ${s}</span><span class="fb-count">${list.length}</span></div>
        <div class="fb-col-body">${list.map(c => `
          <div class="fb-card">
            <div class="fb-card-top">
              <div class="fb-score score-mid">${c.match_score ?? '-'}</div>
              <div class="fb-card-info"><b>${esc(c.title || '未命名岗位')}</b><span>${esc(c.company || '未填公司')}</span><span class="salary">${esc(c.salary || '')}</span></div>
            </div>
            <div class="fb-card-tags"><span class="stage-pill">${esc(c.status)}</span> ${c.tailored ? '<span class="tag hit">已改简历</span>' : ''}</div>
            <div class="fb-card-actions">
              ${c.tailored ? `<button class="fb-btn ghost" onclick="viewTailored(${c.id})">📄 简历</button>` : ''}
              <button class="fb-btn ghost" onclick="goInterview(${c.id})">🎤 面试</button>
              ${s === '待投递' ? `<button class="fb-btn primary" onclick="moveStage(${c.id},'已投递待面试')">→ 已投递待面试</button>` : ''}
              ${s === '已投递待面试' ? `<button class="fb-btn primary" onclick="moveStage(${c.id},'已面试')">→ 已面试</button>` : ''}
              ${s === '已面试' ? '<span class="fb-done">✓ 已完成</span>' : ''}
              <button class="fb-btn txt" onclick="skipCase(${c.id})" title="跳过">⏭️</button>
            </div>
          </div>`).join('') || '<div class="fb-empty">暂无案卷</div>'}
        </div>
      </div>`;
  }).join('');
  if (filter) {
    const col = document.querySelector(`.fb-col[data-stage="${filter}"]`);
    if (col) col.scrollIntoView({behavior:'smooth', block:'nearest'});
  }
}

async function moveStage(id, status) {
  try {
    await api(`/api/case/${id}/status`, {
      method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({status})
    });
    toast(`✓ 已人工判定进入「${status}」`);
    await loadFeedback();
    loadDashboard();
  } catch (e) { toast('流转失败：' + e.message, true); }
}
function skipCase(id) { moveStage(id, '已跳过'); }
function viewTailored(id) { currentCaseId = id; switchPage('match'); }

// ==================== 模型设置 ====================
async function loadProviders() {
  try {
    const d = await api('/api/providers');
    providersMeta = d.providers || [];
    aiConfig = d.config || {};
    localModels = d.local_models || [];
    hasVision = !!d.has_vision;
    ocrEndpoints = d.ocr_endpoints || [];
    const name = (providersMeta.find(p => p.key === aiConfig.provider) || {}).name || '本地';
    $('footProvider').textContent = name.split('（')[0];
    $('providerGrid').innerHTML = providersMeta.map(p => `
      <div class="provider-card ${p.key === aiConfig.provider ? 'active' : ''}" onclick="selectProvider('${p.key}')">
        <div class="pc-name">${esc(p.name)} ${p.key === 'local' ? '<span class="ai-badge ok">默认</span>' : ''}</div>
        <div class="pc-note">${esc(p.note)}</div>
      </div>`).join('');
    $('visionStatus').textContent = (aiConfig.ocr && aiConfig.ocr.engine === 'baidu')
      ? '当前图片识别：百度 OCR（异常时自动回退本地）'
      : (hasVision ? '🖼️ 视觉模型可用（另有本地离线 OCR 兜底）' : '🖼️ 本地离线 OCR 可用；切换视觉模型可进一步提升精度');
    renderProviderConfig();
    renderOcrConfig();
    renderQaStatus();
  } catch (e) { toast('加载模型设置失败：' + e.message, true); }
}

function selectProvider(key) {
  aiConfig.provider = key;
  document.querySelectorAll('.provider-card').forEach((el, i) => el.classList.toggle('active', providersMeta[i]?.key === key));
  renderProviderConfig();
}

function renderProviderConfig() {
  const p = providersMeta.find(x => x.key === aiConfig.provider) || providersMeta[0];
  const cfg = aiConfig;
  let html = '';
  if (p.key === 'local') {
    const opts = localModels.length ? localModels.map(m => `<option value="${esc(m)}" ${m === cfg.local.model ? 'selected' : ''}>${esc(m)}</option>`).join('')
      : `<option value="${esc(cfg.local.model)}">${esc(cfg.local.model)}</option>`;
    html = `
      <div class="field"><label>对话模型（Ollama 已安装）</label><select id="cfgLocalModel">${opts}</select></div>
      <div class="field"><label>视觉模型（用于识别图片 JD / 简历）</label><input id="cfgVisionModel" value="${esc(cfg.local.vision_model || '')}" placeholder="qwen2.5vl:7b"></div>
      <div class="note">未安装视觉模型时，图片导入会自动使用本地离线 OCR（RapidOCR），无需 API Key；安装 qwen2.5vl 或填写云端视觉模型后优先走视觉模型。</div>`;
  } else {
    const isCurrent = cfg.provider === p.key;
    const key = (cfg.keys && cfg.keys[p.key]) || '';
    html = `
      <div class="field"><label>API Key</label><input type="password" id="cfgKey" value="${esc(key)}" placeholder="输入 ${esc(p.name)} 的 API Key"></div>
      <div class="field"><label>Base URL</label><input id="cfgBase" value="${esc(isCurrent ? (cfg.api.base_url || p.base_url) : p.base_url)}" placeholder="${esc(p.base_url)}"></div>
      <div class="field"><label>对话模型</label><input id="cfgModel" value="${esc(isCurrent ? (cfg.api.model || p.model) : p.model)}" placeholder="${esc(p.model)}"></div>
      <div class="field"><label>视觉模型（可选，用于图片识别）</label><input id="cfgVision" value="${esc(isCurrent ? (cfg.api.vision_model || p.vision_model || '') : (p.vision_model || ''))}" placeholder="${esc(p.vision_model || '不支持')}"></div>`;
  }
  $('providerConfig').innerHTML = html;
  $('aiTemp').value = cfg.temperature ?? 0.3;
  $('tempVal').textContent = $('aiTemp').value;
}

$('aiTemp').oninput = (e) => { $('tempVal').textContent = e.target.value; };

$('aiSaveBtn').onclick = async () => {
  const p = providersMeta.find(x => x.key === aiConfig.provider) || providersMeta[0];
  const body = {provider: p.key, temperature: parseFloat($('aiTemp').value)};
  if (p.key === 'local') {
    body.local = {model: $('cfgLocalModel').value.trim(), vision_model: $('cfgVisionModel').value.trim()};
  } else {
    body.api = {base_url: $('cfgBase').value.trim(), model: $('cfgModel').value.trim(), vision_model: $('cfgVision').value.trim()};
    body.keys = {[p.key]: $('cfgKey').value.trim()};
  }
  try {
    await api('/api/ai/config', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    toast('✓ 模型设置已保存');
    await loadProviders();
  } catch (e) { toast('保存失败：' + e.message, true); }
};

$('aiTestBtn').onclick = async () => {
  $('aiTestResult').textContent = '正在测试连接...';
  try {
    const r = await api('/api/ai/test', {method:'POST'});
    $('aiTestResult').textContent = r.ok ? `✓ 连接正常：${r.reply}` : `✗ 连接失败：${r.error}`;
  } catch (e) { $('aiTestResult').textContent = '测试失败：' + e.message; }
};

// ==================== 百度 OCR 接口选项 ====================
function renderOcrConfig() {
  const ocr = aiConfig.ocr || {};
  const engine = ocr.engine || 'local';
  const eps = ocrEndpoints.length ? ocrEndpoints : [
    {key: 'accurate', name: '通用文字识别（高精度含位置版）'},
    {key: 'accurate_basic', name: '通用文字识别（高精度版）'},
    {key: 'general_basic', name: '通用文字识别（标准版）'},
  ];
  const epOpts = eps.map(e => `<option value="${esc(e.key)}" ${e.key === (ocr.baidu_endpoint || 'accurate') ? 'selected' : ''}>${esc(e.name)}</option>`).join('');
  $('ocrStatus').textContent = engine === 'baidu'
    ? (ocr.baidu_api_key_set && ocr.baidu_secret_key_set ? '🟢 百度 OCR 已启用' : '🟡 已选百度 OCR，尚未填写密钥')
    : '🖼️ 本地高清 OCR（无需密钥）';
  $('ocrConfig').innerHTML = `
    <div class="field"><label>识别引擎</label>
      <select id="cfgOcrEngine">
        <option value="local" ${engine === 'local' ? 'selected' : ''}>本地离线 OCR（视觉模型优先，免费）</option>
        <option value="baidu" ${engine === 'baidu' ? 'selected' : ''}>百度 OCR（云端高精度，需 API Key）</option>
      </select>
    </div>
    <div id="baiduOcrFields" style="${engine === 'baidu' ? '' : 'display:none'}">
      <div class="field"><label>百度接口</label><select id="cfgOcrEndpoint">${epOpts}</select></div>
      <div class="field"><label>API Key</label><input type="password" id="cfgBaiduAk" value="${ocr.baidu_api_key_set ? '已配置' : ''}" placeholder="百度智能云应用的 API Key"></div>
      <div class="field"><label>Secret Key</label><input type="password" id="cfgBaiduSk" value="${ocr.baidu_secret_key_set ? '已配置' : ''}" placeholder="百度智能云应用的 Secret Key"></div>
      <div class="note">获取方式：百度智能云控制台 →「文字识别」→ 创建应用 → 查看 API Key / Secret Key。密钥仅保存在本机数据目录，输入框留空保存不会清除已填密钥；百度 OCR 不可用时自动回退视觉模型或本地 OCR。</div>
    </div>`;
  $('cfgOcrEngine').onchange = (e) => { $('baiduOcrFields').style.display = e.target.value === 'baidu' ? '' : 'none'; };
}

$('ocrSaveBtn').onclick = async () => {
  const body = {
    provider: aiConfig.provider || 'local',
    temperature: parseFloat($('aiTemp').value),
    ocr: {
      engine: $('cfgOcrEngine').value,
      baidu_endpoint: $('cfgOcrEndpoint') ? $('cfgOcrEndpoint').value : 'accurate',
      baidu_api_key: $('cfgBaiduAk') ? $('cfgBaiduAk').value.trim() : '',
      baidu_secret_key: $('cfgBaiduSk') ? $('cfgBaiduSk').value.trim() : '',
    },
  };
  try {
    await api('/api/ai/config', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    toast('✓ OCR 设置已保存');
    await loadProviders();
  } catch (e) { toast('保存失败：' + e.message, true); }
};

$('ocrTestBtn').onclick = async () => {
  $('ocrTestResult').textContent = '正在测试百度 OCR...';
  try {
    const r = await api('/api/ocr/test', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        api_key: $('cfgBaiduAk') ? $('cfgBaiduAk').value.trim() : '',
        secret_key: $('cfgBaiduSk') ? $('cfgBaiduSk').value.trim() : '',
        endpoint: $('cfgOcrEndpoint') ? $('cfgOcrEndpoint').value : 'accurate',
      }),
    });
    $('ocrTestResult').textContent = r.ok ? r.message : `✗ ${r.error}`;
  } catch (e) { $('ocrTestResult').textContent = '测试失败：' + e.message; }
};

// ==================== 数据存储位置 ====================
async function loadStorage() {
  try {
    const s = await api('/api/storage');
    const mode = s.using_custom
      ? '<span class="tag hit">自定义位置</span>'
      : '<span class="tag">默认位置</span>';
    const envTip = s.env_override && !s.using_custom ? ' <span class="muted">（由启动器指定）</span>' : '';
    $('storageInfo').innerHTML = `
      <div class="kv"><span>当前目录</span><b>${esc(s.current)}</b>${mode}${envTip}</div>
      <div class="kv"><span>默认目录</span><b>${esc(s.default)}</b></div>`;
    $('storagePath').placeholder = `留空恢复默认；例如 D:\\JobAssistantData（当前：${s.current}）`;
  } catch (e) {
    $('storageInfo').innerHTML = `<div class="muted">读取存储位置失败：${esc(e.message)}</div>`;
  }
}

$('storageBrowseBtn').onclick = async () => {
  const nativeApi = window.pywebview && window.pywebview.api;
  if (!nativeApi || typeof nativeApi.pick_folder !== 'function') {
    toast('请直接输入完整目录路径（原生窗口下可点「浏览…」选择）', true);
    $('storagePath').focus();
    return;
  }
  try {
    const dir = await nativeApi.pick_folder();
    if (dir) {
      $('storagePath').value = dir;
      $('storageResult').textContent = '';
    }
  } catch (e) { toast('选择目录失败：' + e.message, true); }
};

$('storageSaveBtn').onclick = async () => {
  const path = $('storagePath').value.trim();
  if (!path) return toast('请输入新的存储目录，或点「恢复默认位置」', true);
  const migrate = $('storageMigrate').checked;
  if (!confirm(`确定将文件存储位置改为：\n${path}\n\n${migrate ? '现有数据会复制到新目录' : '不迁移数据，仅切换目录'}\n修改后需重启应用生效，是否继续？`)) return;
  $('storageResult').textContent = '正在保存并复制数据...';
  try {
    const r = await api('/api/storage', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({path, migrate})});
    $('storageResult').textContent = `✓ 已保存，新数据目录：${r.pending_dir || r.current}（重启后生效）`;
    if (r.errors && r.errors.length) toast('部分数据未复制成功：' + r.errors.join('；'), true);
    else toast(`✓ 存储位置已保存${migrate ? '，数据已复制' : ''}；请关闭并重新打开应用生效`);
    await loadStorage();
  } catch (e) {
    $('storageResult').textContent = '✗ ' + e.message;
    toast('保存失败：' + e.message, true);
  }
};

$('storageResetBtn').onclick = async () => {
  if (!confirm('确定恢复为默认存储位置？\n已保存的文件不会自动删除；修改后需重启应用生效。')) return;
  try {
    const r = await api('/api/storage', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({path: '', migrate: false})});
    $('storageResult').textContent = `✓ 已恢复默认：${r.pending_dir || r.default}（重启后生效）`;
    $('storagePath').value = '';
    toast('已恢复默认存储位置，重启应用后生效');
    await loadStorage();
  } catch (e) { toast('操作失败：' + e.message, true); }
};

$('storageOpenBtn').onclick = async () => {
  try { await api('/api/storage/open', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'}); }
  catch (e) { toast('打开失败：' + e.message, true); }
};

// ==================== 初始化 ====================
bindIngest('jd');
bindIngest('res');
loadCases(true);
loadProviders();
loadStorage();
loadDashboard();
restoreLastIngest();