// 팝업에서 보낸 말 표시 — node --test tests/sent.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { sent, settle, LATE } from '../web/sent.js';

const T0 = Date.parse('2026-12-31T01:00:00Z'), at = (s) => new Date(T0 + s * 1000).toISOString();
const me = (text, s) => ({ who: 'me', text, at: at(s) }), ai = (text, s) => ({ who: 'ai', text, at: at(s) });
const st = (l) => l.map((P) => P.state);

test('이어서 둘 보내면 둘 다 남고 따로 바뀐다', () => {
  const r = [me('시작해', -30), ai('하는 중', -20)], s = { recent: r, queued: [] };
  const l = [sent('하나', T0, s), sent('둘', T0 + 5000, s)];
  settle(l, s, true, T0 + 6000);
  assert.deepEqual(st(l), ['sending', 'sending']); // 30초 전에 한 말(시작해)을 방금 보낸 말로 착각하지 않는다
  settle(l, { recent: r, queued: [{ text: '하나', at: at(0) }, { text: '둘', at: at(5) }] }, true, T0 + 9000);
  assert.deepEqual(st(l), ['queued', 'queued']);
  settle(l, { recent: [...r, me('하나', 0)], queued: [{ text: '둘', at: at(5) }] }, true, T0 + 12000);
  assert.deepEqual(st(l), ['in', 'queued']);
  settle(l, { recent: [...r, me('하나', 0), me('둘', 5), ai('다 했어요', 40)], queued: [] }, false, T0 + 41000);
  assert.deepEqual(st(l), ['in', 'in']);
  assert.equal(l[1].done, 35000);
});
test('같은 글을 두 번 보내도 한 번 온 걸 둘로 세지 않는다', () => {
  const s = { recent: [], queued: [] }, l = [sent('응', T0, s), sent('응', T0 + 1000, s)];
  settle(l, { recent: [me('응', 0)], queued: [] }, true, T0 + 3000);
  assert.deepEqual(st(l), ['in', 'sending']);
});
test('줄바꿈으로 이어져 들어간 두 글', () => {
  const s = { recent: [], queued: [] }, l = [sent('하나', T0, s), sent('둘', T0 + 1000, s)];
  settle(l, { recent: [me('하나\n둘', 5)], queued: [] }, true, T0 + 6000);
  assert.deepEqual(st(l), ['in', 'in']);
});
test('첨부로 글이 바뀌어도 새로 생긴 내 줄이면 들어간 것', () => {
  const s = { recent: [], queued: [] }, l = [sent('봐 줘 /tmp/a.png', T0, s)];
  settle(l, { recent: [me('봐 줘 [Image #1]', 1)], queued: [] }, true, T0 + 3000);
  assert.deepEqual(st(l), ['in']);
});
test('어디에도 안 잡히면 stuck, 늦게라도 잡히면 풀린다', () => {
  const s = { recent: [], queued: [] }, l = [sent('여보세요', T0, s)];
  settle(l, s, false, T0 + LATE + 1);
  assert.deepEqual(st(l), ['stuck']);
  settle(l, { recent: [me('여보세요', 30)], queued: [] }, true, T0 + LATE + 9000);
  assert.deepEqual(st(l), ['in']);
});
