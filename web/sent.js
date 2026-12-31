// 팝업에서 보낸 말이 어디까지 갔나 — 화면과 떼어 두어 node 로 검사한다(tests/sent.test.mjs)
// state: sending(막 보냄) → queued(줄 서 있음, 하던 일 사이에 읽는다) → in(읽음). 어디에도 안 잡히면 stuck
export const LATE = 15000; // 이만큼 지나도 기록에 없으면 stuck — 화면은 3초마다 새로 읽는다
const norm = (s) => String(s || '').replace(/[^\S\n]+/g, ' ').trim();
const key = (m) => m.at + '|' + norm(m.text);
const mineOf = (s) => (s.recent || []).filter((m) => m && m.who === 'me' && m.text);

// 보낼 때 이미 있던 내 줄을 적어 둔다 — 시각으로 가르면 바로 앞에 한 말을 방금 보낸 말로 착각한다(폰 시계가 다를 수도 있다)
export const sent = (text, at, s) => ({ text, at, seen: new Set([...mineOf(s || {}), ...(s?.queued || [])].map(key)), state: 'sending' });

export function settle(list, s, busy, now) {
  const recent = (s.recent || []).filter((m) => m && m.text), mine = mineOf(s), used = new Set(list.map((P) => P.turn).filter(Boolean));
  const open = () => list.filter((P) => !P.turn);
  const take = (ok) => { for (const P of open()) { const m = mine.find((m) => !P.seen.has(key(m)) && ok(m, P)); if (m) used.add(P.turn = key(m)); } };
  take((m, P) => !used.has(key(m)) && norm(m.text) === norm(P.text).slice(0, 2000).trim()); // 서버가 2000자에서 자른다
  take((m, P) => norm(m.text) !== norm(P.text) && `\n${norm(m.text)}\n`.includes(`\n${norm(P.text)}\n`)); // 줄 선 글들이 한꺼번에 들어감
  // 줄 — 같은 글끼리 먼저, 남은 건 순서대로(첨부는 글이 바뀌어 적힌다)
  const q = (s.queued || []).filter((m) => m && m.text), left = new Set(q), inQ = new Set();
  for (const P of open()) { const m = q.find((m) => left.has(m) && norm(m.text) === norm(P.text).slice(0, 2000).trim()); if (m) { left.delete(m); inQ.add(P); } }
  for (const P of open()) if (!inQ.has(P)) { const m = [...left].find((m) => !P.seen.has(key(m))); if (m) { left.delete(m); inQ.add(P); } }
  for (const P of open()) if (!inQ.has(P)) { const m = mine.find((m) => !used.has(key(m)) && !P.seen.has(key(m))); if (m) used.add(P.turn = key(m)); }
  for (const P of list) {
    P.state = P.turn ? 'in' : inQ.has(P) ? 'queued' : now - P.at < LATE ? 'sending' : 'stuck';
    if (P.turn && !P.done && !busy) { // 답이 기록에 왔다 — 그 말 뒤의 AI 글
      const i = recent.findIndex((m) => m.who === 'me' && key(m) === P.turn), a = i < 0 ? null : recent.slice(i + 1).find((m) => m.who === 'ai');
      if (a) P.done = Math.max(1, Date.parse(a.at) - P.at);
    }
  }
  return [...left]; // 여기서 보내지 않은 줄(터미널에서 친 글·새로고침 전에 보낸 글)
}

// 「대화 정리하기」가 끝났나 — null 아직 · 'done' 정리됨 · 'unsure' 끝났는지 모름(기록 없이 멈춤·너무 오래 걸림). 보통 40~90초 걸린다
export function compactEnd(j, s, busy, now) {
  if (!s) return 'unsure';
  if (s.compactedAt && s.compactedAt !== j.was) return 'done';
  if (busy) { j.seen = true; j.idle = 0; } else j.idle ||= now;
  return (j.seen && !busy && now - j.idle > 10000) || now - j.at > (busy ? 600000 : 120000) ? 'unsure' : null;
}
