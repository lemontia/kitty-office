// 팝업에서 보낸 말 표시 — node --test tests/sent.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { sent, settle, compactEnd, LATE } from '../web/sent.js';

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
test('대화 정리가 끝났나', () => {
  const j = () => ({ at: T0, was: null });
  assert.equal(compactEnd(j(), { compactedAt: null }, false, T0 + 5000), null); // 막 보냄 — 아직 시작도 안 보인다
  assert.equal(compactEnd(j(), { compactedAt: at(60) }, true, T0 + 61000), 'done');
  assert.equal(compactEnd({ at: T0, was: at(-900) }, { compactedAt: at(-900) }, true, T0 + 5000), null); // 지난번 정리를 이번 것으로 착각하지 않는다
  const k = j();
  assert.equal(compactEnd(k, { compactedAt: null }, true, T0 + 9000), null);
  assert.equal(compactEnd(k, { compactedAt: null }, false, T0 + 12000), null); // 막 멈춤 — 기록이 한 박자 늦게 보일 수 있다
  assert.equal(compactEnd(k, { compactedAt: null }, true, T0 + 15000), null); // 하던 일이 끝나고 정리가 시작됨
  assert.equal(compactEnd(k, { compactedAt: null }, false, T0 + 90000), null);
  assert.equal(compactEnd(k, { compactedAt: null }, false, T0 + 101000), 'unsure'); // 멈춘 지 10초가 지나도 정리 기록이 없다
  assert.equal(compactEnd(j(), { compactedAt: null }, false, T0 + 121000), 'unsure');
  assert.equal(compactEnd(j(), { compactedAt: null }, true, T0 + 601000), 'unsure');
  assert.equal(compactEnd(j(), undefined, false, T0 + 5000), 'unsure'); // 세션이 사라짐
});
