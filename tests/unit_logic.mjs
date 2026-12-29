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

console.log('OK: unit_logic (alias/combo/pickRandomStartIndex) passed');