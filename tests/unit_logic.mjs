// 从 src/main.js 提取真实方法做单元测试：node tests/unit_logic.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(__dirname);
const src = fs.readFileSync(path.join(root, 'src', 'main.js'), 'utf8');

function extractMethod(source, signature) {
  const start = source.indexOf(signature);
  if (start < 0) throw new Error('method not found: ' + signature);
  let i = source.indexOf('{', start);
  let depth = 0;
  let inStr = null;
  let esc = false;
  for (let p = i; p < source.length; p++) {
    const ch = source[p];
    if (inStr) {
      if (esc) { esc = false; continue; }
      if (ch === '\\') { esc = true; continue; }
      if (ch === inStr) inStr = null;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === '`') { inStr = ch; continue; }
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return source.slice(start, p + 1);
    }
  }
  throw new Error('unbalanced method: ' + signature);
}

const aliasSrc = extractMethod(src, 'resolvePlaylistAlias(e){');
const parseSrc = extractMethod(src, 'parseRandomPlaylistCommand(e){');
const pickSrc = extractMethod(src, 'pickRandomStartIndex(e,t=0,i=[])');
const cls = new Function('return ({' + aliasSrc + ',' + parseSrc + ',' + pickSrc + '})')();

function eq(actual, expected, msg) {
  if (actual !== expected) throw new Error(`${msg}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
}
function ok(cond, msg) { if (!cond) throw new Error(msg); }

// 歌单别名
eq(cls.resolvePlaylistAlias('老薛'), '薛之谦', 'alias 老薛');
eq(cls.resolvePlaylistAlias('薛之谦的歌'), '薛之谦', 'alias 薛之谦的歌');
eq(cls.resolvePlaylistAlias(' 谦谦 '), '薛之谦', 'alias 谦谦');
eq(cls.resolvePlaylistAlias('儿歌'), '儿歌', 'unknown playlist unchanged');
eq(cls.resolvePlaylistAlias(''), '', 'empty alias');

// 随机播放 + 歌单名 组合意图
eq(cls.parseRandomPlaylistCommand('随机播放薛之谦'), '薛之谦', 'combo 随机播放薛之谦');
eq(cls.parseRandomPlaylistCommand('随机播放歌单，薛之谦'), '薛之谦', 'combo 随机播放歌单，薛之谦');
eq(cls.parseRandomPlaylistCommand('随机播放老薛'), '薛之谦', 'combo 随机播放老薛');
eq(cls.parseRandomPlaylistCommand('随机放歌单 薛之谦'), '薛之谦', 'combo 随机放歌单 薛之谦');
eq(cls.parseRandomPlaylistCommand('随机来点薛之谦'), '薛之谦', 'combo 随机来点薛之谦');
eq(cls.parseRandomPlaylistCommand('随机播放模式'), '', 'not combo: 模式');
eq(cls.parseRandomPlaylistCommand('随机播放'), '', 'not combo: alone');
eq(cls.parseRandomPlaylistCommand('播放歌单，薛之谦'), '', 'not combo: 播放歌单');

// 随机起始：避开上次进度 id 与最近历史 indices
const songs = Array.from({ length: 122 }, (_, i) => ({ id: i + 101 }));
for (let n = 0; n < 2000; n++) {
  const idx = cls.pickRandomStartIndex(songs, 192 /* id of index 91 */, [0, 1, 2, 3, 4]);
  ok(Number.isInteger(idx) && idx >= 0 && idx < songs.length, 'index range');
  ok(idx !== 91 && ![0, 1, 2, 3, 4].includes(idx), 'avoid recent + last song, got ' + idx);
}
// 最近历史覆盖 n-1 首时仍至少保留 1 个候选，且不选 avoidSongId
const almostAll = Array.from({ length: 121 }, (_, i) => i + 1);
let seen = new Set();
for (let n = 0; n < 500; n++) seen.add(cls.pickRandomStartIndex(songs, 101 /* index 0 */, almostAll));
ok(seen.size === 1, 'when all recent, guard should leave exactly one candidate; got ' + [...seen]);
const only = [...seen][0];
ok(only >= 1 && only < songs.length, 'fallback candidate must avoid last song index 0; got ' + only);
// 单首歌单
eq(cls.pickRandomStartIndex([{ id: 1 }], 1, [0, 0]), 0, 'single song');
// 随机性粗检：122 首、不排除时应覆盖大量索引
seen = new Set();
for (let n = 0; n < 2000; n++) seen.add(cls.pickRandomStartIndex(songs));
ok(seen.size > 100, 'random coverage too low: ' + seen.size);

// 29.13 节假日运行时缓存查询优先级：远程年份权威 > 内置兜底，缺失年份回退内置
const ycSrc = extractMethod(src, 'function yc(a){');
const remoteMap = new Map([['2026-01-01', { date: '2026-01-01', name: '远程元旦', isOffDay: true }]]);
const bundledMap = new Map([
  ['2026-10-01', { date: '2026-10-01', name: '内置国庆', isOffDay: true }],
  ['2027-10-01', { date: '2027-10-01', name: '内置国庆27', isOffDay: true }],
]);
const yc = new Function('SL_HOL_CACHE_MAP', 'SL_HOL_CACHE_YEARS', 'Om', 'Lm', 'return ' + ycSrc)(
  remoteMap, new Set([2026]), () => bundledMap,
  (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
);
eq(yc(new Date(2026, 0, 1))?.name, '远程元旦', 'remote overrides bundled');
eq(yc(new Date(2026, 9, 1)), undefined, 'remote year authoritative: missing date is ordinary day');
eq(yc(new Date(2027, 9, 1))?.name, '内置国庆27', 'unfetched year falls back to bundled');
const ycFallback = new Function('SL_HOL_CACHE_MAP', 'SL_HOL_CACHE_YEARS', 'Om', 'Lm', 'return ' + ycSrc)(
  null, null, () => bundledMap, (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
);
eq(ycFallback(new Date(2026, 9, 1))?.name, '内置国庆', 'no remote cache falls back to bundled');

// 29.15 语音恢复前的设备仍在播放护栏
const guardSrc = extractMethod(src, 'getVoiceResumeGuardReason(){');
const recordPosSrc = extractMethod(src, 'recordDevicePosition(e){');
const guardCls = new Function('return ({' + guardSrc + ',' + recordPosSrc + '})')();
const gstate = {
  state: 'playing', stopPollMisses: 0, __slVrSeq: 0, __slVrOwnSeq: 0, __slVrForeignSeq: 0,
  _match: 'ours', matchDeviceStream() { return this._match; },
};
eq(guardCls.getVoiceResumeGuardReason.call({ ...gstate, state: 'stopped' }), null, 'not playing -> no guard');
eq(guardCls.getVoiceResumeGuardReason.call(gstate), null, 'fresh stream no guard');
guardCls.recordDevicePosition.call(gstate, { status: 1, hasPosition: false });
eq(guardCls.getVoiceResumeGuardReason.call(gstate), null, 'own playback sample -> allow resume');
gstate._match = 'foreign';
guardCls.recordDevicePosition.call(gstate, { status: 1, hasPosition: false });
eq(guardCls.getVoiceResumeGuardReason.call(gstate), 'foreign-media-takeover', 'foreign takeover blocks resume');
gstate._match = 'ours';
guardCls.recordDevicePosition.call(gstate, { status: 1, hasPosition: false });
eq(guardCls.getVoiceResumeGuardReason.call(gstate), null, 'own stream restored -> allow resume');
gstate.stopPollMisses = 1;
eq(guardCls.getVoiceResumeGuardReason.call(gstate), 'external-stop-pending', 'pending external stop blocks resume');
gstate.stopPollMisses = 0;
eq(guardCls.getVoiceResumeGuardReason.call({
  state: 'playing', stopPollMisses: 0, playbackConfirmed: true, streamEvidenceObserved: true,
  __slVrLastOwnAt: Date.now() - 40000, __slVrOwnSeq: 2, __slVrForeignSeq: 0,
}), 'stale-play-evidence', 'stale own playback evidence blocks resume');
eq(guardCls.getVoiceResumeGuardReason.call({
  state: 'playing', stopPollMisses: 0, playbackConfirmed: true, streamEvidenceObserved: true,
  __slVrLastOwnAt: Date.now() - 5000, __slVrOwnSeq: 2, __slVrForeignSeq: 0,
}), null, 'fresh own playback evidence allows resume');
eq(guardCls.getVoiceResumeGuardReason.call({
  state: 'playing', stopPollMisses: 0, playbackConfirmed: true, streamEvidenceObserved: false,
  __slVrLastOwnAt: Date.now() - 40000, __slVrOwnSeq: 0, __slVrForeignSeq: 0,
}), null, 'blind-idle device without usable evidence stays compatible');

console.log('OK: unit_logic (alias/combo/pickRandomStartIndex/holidayLookup/voiceResumeGuard) passed');