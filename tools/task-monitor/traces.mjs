import {readdir, readFile, stat, realpath} from 'node:fs/promises';
import {resolve, relative, sep} from 'node:path';

export const validId = value => /^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}$/.test(value || '');
const labels = {tap:'点击', long_press:'长按', swipe:'滑动', pinch:'双指缩放', key:'按键', app_launch:'启动应用', app_stop:'停止应用'};

export function sessionStatus(state, now = Date.now()) {
  if (state.status !== 'active') return state.status || 'unknown';
  if (Number(state.deadline_epoch) * 1000 <= now) return 'expired';
  if (!state.updated_at || now - Date.parse(state.updated_at) > 60_000) return 'stale';
  return 'active';
}

export function parseLines(text, path, warnings) {
  const lines = text.split('\n');
  const result = [];
  for (let i = 0; i < lines.length; i++) {
    if (!lines[i].trim()) continue;
    try { result.push(JSON.parse(lines[i])); }
    catch { warnings.push(`${path}:${i + 1} ${i === lines.length - 1 ? '末行尚未写完' : '记录无法解析'}`); }
  }
  return result;
}

// Cache unchanged records, but still discover new sessions and late verification of old actions.
export class TraceStore {
  constructor(root, game = 'dream-magic-house') {
    if (!validId(game)) throw new Error('无效游戏 ID');
    this.root = resolve(root);
    this.game = game;
    this.base = `games/${game}/traces`;
    this.cache = new Map();
    this.lastScan = 0;
  }

  async files(directory, prefix = '') {
    let entries;
    try { entries = await readdir(resolve(this.root, directory, prefix), {withFileTypes:true}); }
    catch (error) { if (error.code === 'ENOENT') return []; throw error; }
    const groups = await Promise.all(entries.filter(e => !e.name.startsWith('.')).map(async e => {
      const name = prefix + e.name;
      if (e.isDirectory()) return this.files(directory, `${name}/`);
      if (!e.isFile()) return []; // Do not follow trace-directory symlinks.
      const info = await stat(resolve(this.root, directory, name)).catch(() => null);
      return info ? [{name, path:`${directory}/${name}`, size:info.size, modifiedAt:info.mtime.toISOString(), key:`${info.mtimeMs}:${info.ctimeMs}:${info.size}`}]:[];
    }));
    return groups.flat();
  }

  async read(path, key, warnings, jsonl = false) {
    const cached = this.cache.get(path);
    if (cached?.key === key && key) { warnings.push(...cached.warnings); return cached.data; }
    const issues = [];
    let data;
    try {
      const text = await readFile(resolve(this.root, path), 'utf8');
      data = jsonl ? parseLines(text, path, issues) : JSON.parse(text);
    } catch (error) {
      if (error.code !== 'ENOENT') issues.push(`${path}：${error instanceof SyntaxError ? '记录无法解析' : '读取失败'}`);
      data = jsonl ? [] : null;
    }
    this.cache.set(path, {key, data, warnings:issues});
    warnings.push(...issues);
    return data;
  }

  async snapshot() {
    if (this.inflight) return this.inflight;
    if (this.data && Date.now() - this.lastScan < 800) return this.data;
    this.inflight = this.scan();
    try { this.data = await this.inflight; this.lastScan = Date.now(); return this.data; }
    finally { this.inflight = null; }
  }

  async scan() {
    const warnings = [];
    const current = await this.read(`games/${this.game}/state/current_session.json`, null, warnings);
    const manifest = await this.read(`games/${this.game}/manifest.json`, null, warnings);
    let dirs = [];
    try { dirs = await readdir(resolve(this.root, this.base), {withFileTypes:true}); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
    const observations = new Map(), annotations = new Map(), actionEvents = new Map();
    const sessions = await Promise.all(dirs.filter(d => d.isDirectory() && validId(d.name)).map(async d => {
      const files = await this.files(`${this.base}/${d.name}`);
      const issues = [];
      const records = await Promise.all(files.filter(f => !f.name.includes('/') && /^(session|action-.+|observation-.+)\.json$|^(events|annotations)\.jsonl$/.test(f.name)).map(async f => [f.name, await this.read(f.path, f.key, issues, f.name.endsWith('.jsonl'))]));
      const byName = new Map(records);
      const state = byName.get('session.json');
      if (!state) { warnings.push(...issues, `${this.base}/${d.name}：缺少可读取的 session.json`); return null; }
      const events = byName.get('events.jsonl') || [];
      for (const e of events) if (e.action_id) {
        if (!actionEvents.has(e.action_id)) actionEvents.set(e.action_id, []);
        actionEvents.get(e.action_id).push(e);
      }
      for (const a of byName.get('annotations.jsonl') || []) {
        const old = annotations.get(a.observation_id);
        if (!old || Date.parse(a.at) >= Date.parse(old.at)) annotations.set(a.observation_id, a);
      }
      for (const [name, value] of records) if (name.startsWith('observation-') && value) observations.set(value.observation_id, value);
      return {id:d.name, state, events, files:files.map(({key, ...f}) => f), warnings:issues,
        actions:records.filter(([name, value]) => name.startsWith('action-') && value).map(([,value]) => value)};
    }));
    const result = sessions.filter(Boolean).map(s => {
      const state = s.state;
      s.actions.sort((a,b) => Date.parse(a.started_at) - Date.parse(b.started_at) || a.action_id.localeCompare(b.action_id));
      const steps = s.actions.map((raw, i) => {
        const before = observations.get(raw.before_observation_id);
        const after = observations.get(raw.observation_id);
        const verified = observations.get(raw.verification?.observation_id);
        const annotation = annotations.get(raw.observation_id) || null;
        const closed = raw.resolution?.kind === 'user_authorized_close';
        const resultTitle = (closed ? raw.resolution.reason : raw.verification?.reason)?.trim();
        const title = resultTitle || raw.title || null;
        const titleSource = resultTitle ? (closed ? 'closure' : 'verification') : raw.title ? 'action' : null;
        return {id:raw.action_id, index:i+1, title, titleSource, kind:raw.action, label:labels[raw.action] || raw.action,
          startedAt:raw.started_at, durationMs:raw.duration_ms ?? null, actionStatus:raw.action_status,
          verificationStatus:raw.resolution?.kind === 'user_authorized_close' ? 'closed' : raw.verification_status || 'unverified',
          reason:raw.resolution?.reason || raw.verification?.reason || null,
          beforeScreen:annotations.get(raw.before_observation_id)?.state?.current_screen || null,
          afterScreen:annotation?.state?.current_screen || null,
          beforeImage:before?.screenshot_path || null, afterImage:after?.screenshot_path || raw.screenshot_path || null,
          verificationImage:verified?.screenshot_path || raw.verification?.evidence?.[0] || null,
          verificationAnnotation:annotations.get(raw.verification?.observation_id) || null,
          beforeObservation:before || null, afterObservation:after || null,
          parameters:raw.input_parameters || raw.parameters, coordinateSpace:raw.input_coordinate_space || null,
          raw, annotation, events:(actionEvents.get(raw.action_id) || []).sort((a,b) => Date.parse(a.at)-Date.parse(b.at))};
      });
      const counts = {actions:steps.length, verified:0, failed:0, pending:0, closed:0};
      for (const step of steps) counts[({success:'verified',failure:'failed',closed:'closed'})[step.verificationStatus] || 'pending']++;
      return {id:s.id, startedAt:state.started_at, updatedAt:state.updated_at, deadlineAt:state.deadline_at,
        status:sessionStatus(state), recordedStatus:state.status, task:state.active_task || {}, screen:state.state_estimate?.current_screen,
        device:state.device_id, pendingActionId:state.pending_action_id, unresolvedActions:state.unresolved_actions || [],
        blockedReason:state.blocked_reason, counts, steps, files:s.files, state, events:s.events, warnings:s.warnings};
    }).sort((a,b) => Date.parse(b.startedAt)-Date.parse(a.startedAt));
    return {gameId:this.game, gameName:manifest?.name || this.game, projectName:'autogame', sourceRoot:this.base,
      currentSessionId:current?.session_id || null, sessions:result, warnings};
  }

  async traceFile(session, name) {
    if (!validId(session) || !name || name.split('/').some(part => !part || part.startsWith('.') || part.includes('\\'))) return null;
    const base = await realpath(resolve(this.root, this.base));
    const file = await realpath(resolve(base, session, name)).catch(() => null);
    if (!file || relative(base, file).startsWith(`..${sep}`) || relative(base, file) === '..') return null;
    return (await stat(file)).isFile() ? file : null;
  }
}
