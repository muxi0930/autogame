const $ = id => document.getElementById(id);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
const dateTime = value => value && Number.isFinite(Date.parse(value)) ? fmt.format(new Date(value)) : '时间未记录';
const formatTime = value => dateTime(value).split(' ').at(-1);
const duration = value => value == null ? '未记录' : `${Math.round(value).toLocaleString('zh-CN')} ms`;
const statusText = value => ({active:'执行中（会话记录）',stale:'等待新记录',ended:'会话已结束',stopped:'会话已停止',expired:'已到时限',success:'核实成功',failure:'未达预期',unverified:'待核实',unknown:'结果未知',closed:'人工关闭',succeeded:'成功',failed:'失败',not_started:'尚未完成输入'}[value] || value || '未记录');
const statusIcon = value => `<span aria-hidden="true">${['success','succeeded'].includes(value)?'✓':['failure','failed','closed'].includes(value)?'×':'○'}</span>`;
const imageLabel = which => ({before:'操作前',after:'操作后',verification:'核实证据'}[which]);
let DATA = {sessions:[],currentSessionId:null};
let session = null, step = null, imageMode = 'after', recordTab = 'parameters', query = '', filter = 'all';
const initialHash = new URLSearchParams(location.hash.slice(1));
let selectedId = initialHash.get('session'), selectedStepId = initialHash.get('step');
let follow = !selectedId, generation = 0, lastDetail = '', lastFileList = '', selectedFile = '', fileGeneration = 0;
function html(id, value) {
  const element=$(id);
  if(element.innerHTML===value)return;
  const active=document.activeElement;
  const key=element.contains(active) && (active.dataset.stepId?'stepId':active.dataset.sessionId?'sessionId':null);
  const selected=key && active.dataset[key];
  element.innerHTML=value;
  if(selected) [...element.querySelectorAll('button')].find(b=>b.dataset[key]===selected)?.focus({preventScroll:true});
}
function traceURL(path) {
  const prefix = `${DATA.sourceRoot}/`;
  if (typeof path !== 'string' || !path.startsWith(prefix)) return null;
  const parts = path.slice(prefix.length).split('/');
  if (parts.some(p => !p || p.startsWith('.') || p.includes('\\'))) return null;
  return `/trace/${parts.map(encodeURIComponent).join('/')}`;
}
function updateHash() {
  if (!session) return;
  const p = new URLSearchParams({session:session.id});
  if (step) p.set('step',step.id);
  history.replaceState(null,'',`#${p}`);
}
function setFollow(value) {
  follow=value;
  $('follow-current').setAttribute('aria-pressed',String(value));
  $('follow-current').textContent=value?'正在跟随':'跟随当前';
}
const filteredSteps = () => (session?.steps || []).filter(s => (filter==='all' || s.verificationStatus===filter) && (!query || [s.id,s.index,s.title,s.label,s.kind,s.afterScreen,s.beforeScreen,s.reason].join(' ').toLowerCase().includes(query)));
function renderSessions() {
  html('session-list', DATA.sessions.map(s => `<button class="session-button" data-session-id="${escapeHTML(s.id)}" aria-current="${s.id===selectedId}"><span class="session-kicker"><span>${s.id===DATA.currentSessionId?'当前会话':dateTime(s.startedAt).split(' ')[0]}</span><span>${escapeHTML(statusText(s.status).replace('（会话记录）',''))}</span></span><span class="session-name">${escapeHTML(s.task.description || '目标未记录')}</span><span class="session-id mono">${escapeHTML(s.id.slice(-8))} / ${s.counts.actions} 步</span></button>`).join(''));
  html('session-select',DATA.sessions.map(s => `<option value="${escapeHTML(s.id)}">${escapeHTML(dateTime(s.startedAt))} ${escapeHTML(s.task.description || '目标未记录')}</option>`).join(''));
  $('session-select').value=selectedId || '';
  document.querySelector('.rail-heading .count-label').textContent=String(DATA.sessions.length);
  const active=DATA.sessions.filter(s=>s.status==='active').length;
  $('running-summary').textContent=active?`${active} 个执行中会话`:'暂无近期更新的执行中会话';
}
function renderTask() {
  $('task-title').textContent=session.task.description || '目标未记录';
  $('task-standard').textContent=`达成标准：${session.task.completion_criteria || '未记录'}`;
  $('task-state').textContent=statusText(session.status);
  $('task-state').title=`保存状态：${session.recordedStatus}；最后记录：${dateTime(session.updatedAt)}。60 秒无更新显示等待，不能据此确认 Agent 进程是否存活。`;
  $('task-pending').textContent=session.task.result == null ? '目标达成情况未核实' : `目标结果：${statusText(session.task.result)}`;
  document.querySelector('.task-topline .eyebrow').textContent=session.id===DATA.currentSessionId?'当前会话任务':'历史会话任务';
  const c=session.counts;
  html('step-counts',[['',c.actions,'操作'],['stat-success',c.verified,'核实成功'],['stat-failure',c.failed,'未达预期'],['stat-pending',c.pending,'待核实/未知']].map(([cls,n,label])=>`<div class="${cls}"><span class="stat-number">${n}</span><span class="stat-name">${label}</span></div>`).join(''));
  $('step-range').textContent=`全部 ${c.actions} 步`;
  document.querySelector('.steps-footer').textContent=`按执行时间排序：早至晚${c.closed?`；另有 ${c.closed} 步人工关闭`:''}`;
}
function renderSteps() {
  const visible=filteredSteps();
  const index=visible.findIndex(s=>s.id===step?.id);
  $('filter-context-note').hidden=!step || index>=0;
  $('previous-step').disabled=index<=0;
  $('next-step').disabled=index<0 || index>=visible.length-1;
  $('filtered-count').textContent=`${visible.length} / ${session.steps.length} 条记录`;
  html('step-list',visible.length ? visible.map(s=>`<button class="step-button" data-step-id="${escapeHTML(s.id)}"${s.id===step?.id?' aria-current="step"':''} aria-label="第 ${s.index} 步，${escapeHTML(s.title||s.label)}，${escapeHTML(statusText(s.verificationStatus))}"><span class="step-num mono">${String(s.index).padStart(3,'0')}</span><span class="step-main"><span class="step-topline"><span class="step-action" title="${escapeHTML(s.title||s.label)}">${escapeHTML(s.title||s.label)}</span><time class="step-time">${formatTime(s.startedAt)}</time></span><span class="step-screen"><span class="step-screen-prefix">画面</span>${escapeHTML(s.afterScreen||'尚未标注')}</span></span><span class="step-status ${escapeHTML(s.verificationStatus)}" title="${escapeHTML(statusText(s.verificationStatus))}">${statusIcon(s.verificationStatus)}</span></button>`).join('') : '<p class="no-results">没有匹配的步骤。请调整关键词或核实状态。</p>');
  html('step-select',visible.length ? visible.map(s=>`<option value="${escapeHTML(s.id)}">${s.index} ${escapeHTML(s.title||s.label)} / ${escapeHTML(s.afterScreen||'尚未标注')}</option>`).join('') : '<option value="">没有匹配的步骤</option>');
  $('step-select').value=step?.id || '';
}
function imageFor(which) { return step && traceURL(which==='before'?step.beforeImage:which==='verification'?step.verificationImage:step.afterImage); }
function screenFor(which) { return (which==='before'?step.beforeScreen:which==='verification'?step.verificationAnnotation?.state?.current_screen:step.afterScreen) || '画面尚未标注'; }
function renderImages() {
  if (!step) return;
  document.querySelectorAll('[data-image-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.imageMode===imageMode)));
  const modes=imageMode==='compare'?['before','after']:[imageMode];
  $('media-stage').classList.toggle('compare',imageMode==='compare');
  html('media-stage',modes.map(which=>{
    const src=imageFor(which), obs=which==='before'?step.beforeObservation:step.afterObservation;
    return `<figure class="shot">${imageMode==='compare'?`<figcaption>${imageLabel(which)}</figcaption>`:''}${src?`<button class="shot-action" data-enlarge="${which}" aria-label="放大第 ${step.index} 步${imageLabel(which)}截图"><img src="${escapeHTML(src)}" width="${obs?.screenshot_width||640}" height="${obs?.screenshot_height||380}" alt="${imageLabel(which)}：${escapeHTML(screenFor(which))}"></button>`:'<div class="missing-image">该步骤未保存此截图</div>'}</figure>`;
  }).join(''));
  $('screen-caption').textContent=imageMode==='compare'?'前后截图并列；点击查看原图':`${imageLabel(imageMode)}：${screenFor(imageMode)}`;
  const obs=imageMode==='before'?step.beforeObservation:step.afterObservation;
  $('image-spec').textContent=`${obs?.screenshot_width||'—'} × ${obs?.screenshot_height||'—'}`;
  $('enlarge-image').disabled=!imageFor(imageMode==='before'?'before':'after');
}
function renderRecords() {
  if (!step) return;
  document.querySelectorAll('[data-record-tab]').forEach(b=>{const active=b.dataset.recordTab===recordTab;b.setAttribute('aria-selected',String(active));b.tabIndex=active?0:-1;});
  $('record-body').setAttribute('aria-labelledby',`tab-${recordTab}`);
  if(recordTab==='raw') {
    html('record-body','<pre class="json-block" id="raw-json"></pre>');
    const text=JSON.stringify({action:step.raw,beforeObservation:step.beforeObservation,afterObservation:step.afterObservation,annotation:step.annotation,verificationAnnotation:step.verificationAnnotation,events:step.events},null,2);
    if($('raw-json').textContent!==text) $('raw-json').textContent=text;
  } else if(recordTab==='verification') {
    const evidence=imageFor('verification');
    html('record-body',`<p class="verification-note">核实结果：${escapeHTML(statusText(step.verificationStatus))}。${step.verificationStatus==='closed'?'这是用户授权关闭，不代表游戏画面核实失败。':''}</p>${evidence?`<button class="text-button" data-enlarge="verification">查看实际核实截图</button><p class="muted">证据：<a class="file-link" target="_blank" rel="noopener" href="${escapeHTML(evidence)}">${escapeHTML(step.verificationImage)}</a></p>`:''}<ol class="event-list">${step.events.map(e=>`<li class="event-row"><time>${escapeHTML(dateTime(e.at))}</time><span class="event-name">${escapeHTML(e.event)}${e.reason?`<span class="event-raw">${escapeHTML(e.reason)}</span>`:''}</span></li>`).join('')}</ol>`);
  } else {
    const coords=Object.entries(step.parameters||{}).map(([k,v])=>`${k}: ${typeof v==='object'?JSON.stringify(v):v}`).join(' / ')||'无参数';
    html('record-body',`<dl class="parameter-grid"><div><dt>输入参数</dt><dd class="mono">${escapeHTML(coords)}</dd></div><div><dt>坐标空间</dt><dd>${escapeHTML(({screenshot:'截图像素',native:'设备像素'})[step.coordinateSpace] || '未记录')}</dd></div><div><dt>执行用时</dt><dd>${duration(step.durationMs)}</dd></div><div><dt>动作类型</dt><dd>${escapeHTML(step.kind)}</dd></div><div><dt>输入后等待</dt><dd>${duration(step.raw.waited_ms)}</dd></div><div><dt>条件</dt><dd>${escapeHTML(step.raw.condition||'未记录')}</dd></div><div class="wide"><dt>操作 ID</dt><dd><code>${escapeHTML(step.id)}</code></dd></div>${step.raw.error?`<div class="wide"><dt>执行错误</dt><dd>${escapeHTML(JSON.stringify(step.raw.error))}</dd></div>`:''}</dl>`);
  }
}
function renderDetail() {
  $('step-detail').hidden=!step;
  if (!step) return;
  $('detail-title').textContent=`第 ${step.index} 步 · ${step.title||step.label}`;
  $('title-state').hidden=step.titleSource==='action';
  $('title-state').textContent=step.titleSource==='verification'?'游戏核实':step.titleSource==='closure'?'人工关闭':step.verificationStatus==='unverified'?'待游戏核实':'暂无核实说明';
  $('step-meta').textContent=`${dateTime(step.startedAt)} / ${duration(step.durationMs)} / ${step.kind}`;
  const cls=step.actionStatus==='succeeded'?'success':step.actionStatus==='failed'?'failure':'unverified';
  html('result-grid',`<section class="result-card"><div class="result-card-header"><span>输入执行</span><span class="result-value ${cls}">${statusIcon(step.actionStatus)} ${escapeHTML(statusText(step.actionStatus))}</span></div><p class="result-caption secondary">${step.actionStatus==='succeeded'?'输入已送达设备':'查看原始记录了解执行情况'}</p></section><section class="result-card"><div class="result-card-header"><span>游戏核实</span><span class="result-value ${escapeHTML(step.verificationStatus)}">${statusIcon(step.verificationStatus)} ${escapeHTML(statusText(step.verificationStatus))}</span></div><p class="result-caption">${escapeHTML(step.reason||'尚未记录核实说明，结果待确认')}</p></section>`);
  renderImages();renderRecords();
}
function renderSessionRecords() {
  $('file-count').textContent=`（${session.files.length} 个文件）`;
  if (!$('session-raw')) html('session-records','<p id="session-summary" class="muted"></p><details><summary>检查点、目标与会话原始数据</summary><pre class="json-block" id="session-raw"></pre></details><label class="file-picker">浏览全部文件<select id="file-select"><option value="">选择文件</option></select></label><div id="file-preview"></div>');
  const summary=`设备：${session.device || '未记录'}；最后更新：${dateTime(session.updatedAt)}；截止：${dateTime(session.deadlineAt)}。${session.blockedReason?`阻碍：${session.blockedReason.details || session.blockedReason.kind || JSON.stringify(session.blockedReason)}`:''}`;
  $('session-summary').textContent=summary;
  const text=JSON.stringify(session.state,null,2);
  if($('session-raw').textContent!==text) $('session-raw').textContent=text;
  const list=session.files.map(f=>f.name).sort();
  const key=JSON.stringify([session.id,list]);
  if(key!==lastFileList){
    lastFileList=key;
    html('file-select','<option value="">选择文件</option>'+list.map(name=>`<option value="${escapeHTML(name)}">${escapeHTML(name)}</option>`).join(''));
    $('file-select').value=selectedFile;
  }
  if(selectedFile){
    const file=session.files.find(f=>f.name===selectedFile);
    if(file && $('file-preview').dataset.revision!==file.modifiedAt) void showFile(selectedFile);
  }
}
async function showFile(name) {
  const token=++fileGeneration;
  selectedFile=name;
  if (!name) { html('file-preview',''); return; }
  const file=session.files.find(f=>f.name===name);
  if(!file) return;
  const url=traceURL(file.path), sid=session.id;
  html('file-preview',`<p><a class="file-link" href="${escapeHTML(url)}" target="_blank" rel="noopener">打开原始文件</a> <span class="muted">${file.size.toLocaleString()} 字节</span></p><div id="file-content">读取中…</div>`);
  $('file-preview').dataset.revision=file.modifiedAt;
  if (/\.(jpe?g|png)$/i.test(name)) { html('file-content',`<img class="file-image" src="${escapeHTML(url)}" alt="${escapeHTML(name)}">`);return; }
  try {
    const response=await fetch(url,{cache:'no-store'});
    if(!response.ok) throw new Error('文件暂时无法读取');
    let text=await response.text();
    if(token!==fileGeneration || session.id!==sid) return;
    if(name.endsWith('.json')) { try{text=JSON.stringify(JSON.parse(text),null,2);}catch{} }
    html('file-content','<pre class="json-block" id="file-text"></pre>');$('file-text').textContent=text;
  } catch(error) { if(token===fileGeneration && $('file-content')) {$('file-content').textContent=error.message;delete $('file-preview').dataset.revision;} }
}
function selectStep(id, manual=true) {
  const next=session?.steps.find(s=>s.id===id); if(!next)return;
  if(manual)setFollow(false);
  step=next;selectedStepId=id;renderSteps();renderDetail();updateHash();
}
function applyFilters() {
  setFollow(false);
  const visible=filteredSteps();
  if(visible.length&&!visible.some(s=>s.id===step?.id)) selectStep(visible[0].id); else renderSteps();
}
function chooseSession(id, stepId=null) {
  setFollow(false);selectedId=id;selectedStepId=stepId;lastDetail='';selectedFile='';fileGeneration++;
  query='';filter='all';$('step-search').value='';$('status-filter').value='all';
  void refresh();
}
async function json(url) { const r=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(8000)});if(!r.ok)throw new Error(`读取失败 (${r.status})`);return r.json(); }
async function refresh() {
  const token=++generation;
  try {
    const data=await json('/api/sessions');
    if(token!==generation)return;
    DATA=data;
    if(follow || !selectedId) selectedId=DATA.currentSessionId || DATA.sessions[0]?.id;
    if(!DATA.sessions.some(s=>s.id===selectedId)) selectedId=DATA.sessions[0]?.id;
    renderSessions();
    if(!selectedId){
      session=null;step=null;$('task-title').textContent='暂无会话记录';$('task-state').textContent='等待 Agent 创建会话';$('step-detail').hidden=true;html('step-list','<p class="no-results">新会话创建后将自动出现。</p>');
      $('task-standard').textContent='';$('task-pending').textContent='';$('load-notice').hidden=!DATA.warnings.length;$('load-notice').textContent=DATA.warnings.join('\n');
      html('step-counts','');html('step-select','');$('step-range').textContent='0 步';$('filtered-count').textContent='0 条记录';
      document.querySelector('.session-records').hidden=true;
    } else {
      const next=await json(`/api/sessions/${encodeURIComponent(selectedId)}`);
      if(token!==generation)return;
      const signature=JSON.stringify(next);
      const changed=signature!==lastDetail;
      const switched=session?.id!==next.id;
      session=next;lastDetail=signature;
      if(switched){selectedFile='';fileGeneration++;html('session-records','');lastFileList='';}
      step=(follow?session.steps.at(-1):session.steps.find(s=>s.id===selectedStepId)) || session.steps.at(-1) || null;
      selectedStepId=step?.id;
      if(changed){
        const focused=document.activeElement;
        const focusKey=focused?.dataset.stepId, sessionKey=focused?.dataset.sessionId;
        renderTask();renderSteps();renderDetail();renderSessionRecords();
        document.querySelector('.session-records').hidden=false;
        if(follow) $('step-list').querySelector('[aria-current="step"]')?.scrollIntoView({block:'nearest'});
        if(focusKey) $('step-list').querySelector(`[data-step-id="${CSS.escape(focusKey)}"]`)?.focus({preventScroll:true});
        if(sessionKey) $('session-list').querySelector(`[data-session-id="${CSS.escape(sessionKey)}"]`)?.focus({preventScroll:true});
        updateHash();
      }
      const notices=[...DATA.warnings,...session.warnings];
      if(!step) notices.unshift('此会话尚无动作。可在“会话详情与全部文件”中查看观察和其他记录。');
      if(session.status==='stale') notices.unshift('此会话超过 60 秒没有新记录。页面仍在同步，Agent 是否仍在运行尚未确认。');
      $('load-notice').hidden=!notices.length;$('load-notice').textContent=notices.join('\n');
    }
    $('snapshot-time').textContent=`同步于 ${formatTime(new Date().toISOString())}`;
  } catch(error) {
    if(token!==generation)return;
    $('load-notice').hidden=false;$('load-notice').textContent=`${error.message}。保留最后读取的内容，恢复连接后自动同步。`;
  }
}
$('session-list').addEventListener('click',e=>{const b=e.target.closest('[data-session-id]');if(b)chooseSession(b.dataset.sessionId);});
$('session-select').addEventListener('change',e=>chooseSession(e.target.value));
$('step-list').addEventListener('click',e=>{const b=e.target.closest('[data-step-id]');if(b)selectStep(b.dataset.stepId);});
$('step-select').addEventListener('change',e=>selectStep(e.target.value));
$('step-search').addEventListener('input',e=>{query=e.target.value.trim().toLowerCase();applyFilters();});
$('status-filter').addEventListener('change',e=>{filter=e.target.value;applyFilters();});
for(const [id,delta] of [['previous-step',-1],['next-step',1]]) $(id).addEventListener('click',()=>{const visible=filteredSteps();const i=visible.findIndex(s=>s.id===step?.id);if(i>=0&&visible[i+delta])selectStep(visible[i+delta].id);});
document.querySelectorAll('[data-image-mode]').forEach(b=>b.addEventListener('click',()=>{imageMode=b.dataset.imageMode;renderImages();}));
document.querySelectorAll('[data-record-tab]').forEach(b=>{
  b.addEventListener('click',()=>{recordTab=b.dataset.recordTab;renderRecords();});
  b.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const tabs=[...document.querySelectorAll('[data-record-tab]')];const i=tabs.indexOf(b);const next=e.key==='Home'?tabs[0]:e.key==='End'?tabs.at(-1):tabs[(i+(e.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length];next.focus();next.click();});
});
function openImage(which) {
  const src=imageFor(which);if(!src)return;
  $('dialog-title').textContent=`第 ${step.index} 步 ${imageLabel(which)}`;
  $('dialog-image').src=src;$('dialog-image').alt=screenFor(which);
  $('dialog-caption').textContent=screenFor(which);$('image-dialog').showModal();
}
$('detail-pane').addEventListener('click',e=>{const b=e.target.closest('[data-enlarge]');if(b)openImage(b.dataset.enlarge);});
$('enlarge-image').addEventListener('click',()=>openImage(imageMode==='before'?'before':'after'));
$('close-dialog').addEventListener('click',()=>$('image-dialog').close());
$('media-stage').addEventListener('error',e=>{if(e.target.tagName==='IMG')e.target.closest('.shot-action').outerHTML='<p class="missing-image">截图文件暂不可用，可在全部文件中核对。</p>';},true);
$('mobile-list-toggle').addEventListener('click',()=>{const expanded=$('steps-pane').classList.toggle('mobile-expanded');$('mobile-list-toggle').setAttribute('aria-expanded',String(expanded));$('mobile-list-toggle').firstChild.textContent=expanded?'收起列表':'查看列表';});
$('session-records').addEventListener('change',e=>{if(e.target.id==='file-select')void showFile(e.target.value);});
$('follow-current').addEventListener('click',()=>{setFollow(!follow);if(follow){query='';filter='all';$('step-search').value='';$('status-filter').value='all';lastDetail='';void refresh();}});
window.addEventListener('hashchange',()=>{const p=new URLSearchParams(location.hash.slice(1));chooseSession(p.get('session'),p.get('step'));});
setFollow(follow);
async function poll(){await refresh();setTimeout(poll,1000);}
void poll();
