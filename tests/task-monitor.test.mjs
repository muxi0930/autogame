import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, mkdir, writeFile, rm, symlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {once} from 'node:events';
import {TraceStore, sessionStatus, parseLines} from '../tools/task-monitor/traces.mjs';
import {createMonitor} from '../tools/task-monitor/server.mjs';

async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(),'task-monitor-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const write = async (path, value) => {
    const file=join(root,path);
    await mkdir(join(file,'..'),{recursive:true});
    await writeFile(file,typeof value==='string'?value:JSON.stringify(value));
  };
  const base='games/test/traces';
  const state=(id, extra={})=>({session_id:id,status:'active',started_at:new Date().toISOString(),updated_at:new Date().toISOString(),
    deadline_epoch:Date.now()/1000+600,active_task:{description:'测试任务'},...extra});
  await write('games/test/manifest.json',{name:'测试游戏'});
  await write('games/test/state/current_session.json',state('session-new'));
  await write(`${base}/session-old/session.json`,state('session-old',{status:'ended',started_at:'2026-01-01T00:00:00Z'}));
  await write(`${base}/session-new/session.json`,state('session-new'));
  return {root,write,base,state};
}

test('完整动作与跨会话核实保持独立，历史标题使用真实核实说明',async t=>{
  const {root,write,base}=await fixture(t);
  await write(`${base}/session-old/observation-before.json`,{observation_id:'observation-before',screenshot_path:`${base}/session-old/before.jpg`});
  await write(`${base}/session-new/observation-proof.json`,{observation_id:'observation-proof',screenshot_path:`${base}/session-new/proof.jpg`});
  await write(`${base}/session-old/action-one.json`,{action_id:'action-one',action:'tap',started_at:'2026-01-01T01:00:00Z',
    before_observation_id:'observation-before',action_status:'succeeded',verification_status:'failure',
    verification:{observation_id:'observation-proof',reason:'没有达到预期'}});
  await write(`${base}/session-new/events.jsonl`,JSON.stringify({event:'verification',action_id:'action-one',at:'2026-01-02T01:00:00Z'})+'\n');
  await write(`${base}/session-new/annotations.jsonl`,JSON.stringify({observation_id:'observation-proof',at:'2026-01-02T01:00:00Z',state:{current_screen:'真实核实画面'}})+'\n');
  for(let i=0;i<31;i++) await write(`${base}/session-new/action-${i}.json`,{action_id:`action-${i}`,title:`步骤 ${i}`,action:'tap',
    started_at:new Date(1700000000000+i*1000).toISOString(),action_status:'succeeded',verification_status:i===0?'unknown':'success'});
  await write(`${base}/session-new/inputs/draft.json`,{note:'输入草稿'});
  const data=await new TraceStore(root,'test').snapshot();
  assert.equal(data.sessions.length,2);
  const old=data.sessions.find(s=>s.id==='session-old'),current=data.sessions.find(s=>s.id==='session-new');
  assert.equal(old.steps[0].title,'没有达到预期');
  assert.equal(old.steps[0].titleSource,'verification');
  assert.equal(old.steps[0].raw.title,undefined);
  assert.equal(old.steps[0].afterImage,null);
  assert.equal(old.steps[0].verificationImage,`${base}/session-new/proof.jpg`);
  assert.equal(old.steps[0].verificationAnnotation.state.current_screen,'真实核实画面');
  assert.equal(old.steps[0].events[0].event,'verification');
  assert.equal(old.counts.failed,1);
  assert.equal(current.steps.length,31);
  assert.equal(current.counts.pending,1);
  assert.ok(current.files.some(f=>f.name==='inputs/draft.json'));
});

test('刷新发现新动作、核实变更及会话，文件异常保持可见',async t=>{
  const {root,write,base,state}=await fixture(t);
  const store=new TraceStore(root,'test');
  await store.snapshot();
  await write(`${base}/session-new/action-new.json`,{action_id:'action-new',title:'收集木板',action:'tap',started_at:new Date().toISOString(),verification_status:'unverified'});
  store.lastScan=0;
  let data=await store.snapshot();
  assert.equal(data.sessions.find(s=>s.id==='session-new').counts.pending,1);
  assert.equal(data.sessions.find(s=>s.id==='session-new').steps[0].title,'收集木板');
  await write(`${base}/session-new/action-new.json`,{action_id:'action-new',title:'收集木板',action:'tap',started_at:new Date().toISOString(),verification_status:'success',verification:{reason:'木板数量增加，任务材料已齐'}});
  await write(`${base}/session-third/session.json`,state('session-third'));
  await write(`${base}/session-third/action-broken.json`,'{"action_id":');
  await write('games/test/state/current_session.json',state('session-third'));
  store.lastScan=0;data=await store.snapshot();
  assert.equal(data.currentSessionId,'session-third');
  assert.equal(data.sessions.find(s=>s.id==='session-new').counts.verified,1);
  assert.equal(data.sessions.find(s=>s.id==='session-new').steps[0].title,'木板数量增加，任务材料已齐');
  assert.equal(data.sessions.find(s=>s.id==='session-new').steps[0].raw.title,'收集木板');
  assert.ok(data.sessions.find(s=>s.id==='session-third').warnings.length);
});

test('部分 JSONL、截止和过期状态不会伪报执行成功',()=>{
  const warnings=[];
  assert.equal(parseLines('{"event":"ok"}\n{"event":','events.jsonl',warnings).length,1);
  assert.match(warnings[0],/末行尚未写完/);
  const now=Date.now();
  assert.equal(sessionStatus({status:'active',updated_at:new Date(now-61000).toISOString(),deadline_epoch:now/1000+100},now),'stale');
  assert.equal(sessionStatus({status:'active',updated_at:new Date(now).toISOString(),deadline_epoch:now/1000-1},now),'expired');
  assert.equal(sessionStatus({status:'ended',deadline_epoch:now/1000+100},now),'ended');
});

test('标题区分游戏核实、人工关闭与尚未核实，不改写原动作',async t=>{
  const {root,write,base}=await fixture(t);
  const cases=[
    {id:'unknown',verification_status:'unknown',verification:{reason:'画面仍在加载，结果未确认'},expected:'画面仍在加载，结果未确认',source:'verification'},
    {id:'pending',verification_status:'unverified',expected:null,source:null},
    {id:'blank',title:'查看任务',verification:{reason:'  '},expected:'查看任务',source:'action'},
    {id:'closed',verification_status:'failure',verification:{reason:'旧的未知说明'},resolution:{kind:'user_authorized_close',reason:'用户要求关闭未决动作'},expected:'用户要求关闭未决动作',source:'closure'}
  ];
  for(const {id,expected,source,...raw} of cases) await write(`${base}/session-new/action-${id}.json`,{...raw,action_id:`action-${id}`,action:'tap',started_at:'2026-01-01T00:00:00Z'});
  const session=(await new TraceStore(root,'test').snapshot()).sessions.find(s=>s.id==='session-new');
  for(const c of cases){
    const step=session.steps.find(s=>s.id===`action-${c.id}`);
    assert.equal(step.title,c.expected);
    assert.equal(step.titleSource,c.source);
  }
  assert.equal(session.steps.find(s=>s.id==='action-closed').verificationStatus,'closed');
});

test('HTTP 只读、限定本项目轨迹，空会话及真实文件可读取',async t=>{
  const {root,write,base}=await fixture(t);
  await write(`${base}/session-new/inputs/记录.json`,{title:'原始记录'});
  await write(`${base}/session-new/inputs/note.html`,'<script>throw new Error("不可执行")</script>');
  await write('outside.txt','private');
  await symlink(join(root,'outside.txt'),join(root,base,'session-new','escape.txt'));
  const server=createMonitor({root,game:'test'});
  server.listen(0,'127.0.0.1');await once(server,'listening');
  t.after(()=>new Promise(resolve=>server.close(resolve)));
  const url=`http://127.0.0.1:${server.address().port}`;
  assert.equal((await fetch(url)).status,200);
  const index=await (await fetch(url+'/api/sessions')).json();
  assert.equal(index.sessions.length,2);assert.equal(index.sessions[0].steps,undefined);
  const session=await (await fetch(url+'/api/sessions/session-new')).json();
  assert.deepEqual(session.steps,[]);
  assert.equal((await fetch(url+'/trace/session-new/inputs/'+encodeURIComponent('记录.json'))).status,200);
  assert.match((await fetch(url+'/trace/session-new/inputs/note.html')).headers.get('content-type'),/^text\/plain/);
  for(const path of ['/trace/session-new/escape.txt','/trace/session-new/%2e%2e%2f%2e%2e%2foutside.txt','/api/sessions/absent','/AGENTS.md'])
    assert.equal((await fetch(url+path)).status,404,path);
  assert.equal((await fetch(url+'/api/sessions',{method:'POST'})).status,405);
});
