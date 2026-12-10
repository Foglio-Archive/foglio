import assert from "node:assert/strict";
import { test } from "node:test";
import { KinoStreamError, readKinoStream } from "../lib/api/kino-stream.ts";

const start = 'event: start\ndata: {"request_id":"test"}\n\n';
const done = 'event: done\ndata: {"finish_reason":"stop"}\n\n';

// 모든 바이트를 잘라 UTF-8와 줄 구분자가 네트워크 경계에 걸리도록 만든다.
function bytes(text, width = 1) {
  const encoded = new TextEncoder().encode(text);
  return new ReadableStream({ start(controller) {
    for (let i = 0; i < encoded.length; i += width) controller.enqueue(encoded.slice(i, i + width));
    controller.close();
  } });
}

// 공통 수집기로 이벤트 순서와 원문 보존을 검증한다.
async function collect(text) {
  const events = [];
  await readKinoStream(bytes(text), new AbortController().signal, (event) => events.push(event));
  return events;
}

test("분할 UTF-8, CRLF와 heartbeat 보존", async () => {
  const events = await collect((`: heartbeat\n\n${start}event: delta\ndata: {"text":"영화 🎬 추천"}\n\n${done}`).replaceAll("\n", "\r\n"));
  assert.deepEqual(events.map((event) => event.type), ["start", "delta", "done"]);
  assert.equal(events[1].text, "영화 🎬 추천");
});

test("일반 인사는 영화 카드 이벤트 생략 허용", async () => {
  assert.equal((await collect(start + done)).length, 2);
});

test("알 수 없는 확장 이벤트와 주석 무시", async () => {
  assert.equal((await collect(start + 'event: future\ndata: {}\n\n: ping\n\n' + done)).length, 2);
});

test("JSON data 여러 줄 조립", async () => {
  const events = await collect(start + 'event: delta\ndata: {\ndata: "text":"한글"}\n\n' + done);
  assert.equal(events[1].text, "한글");
});

test("미완성 EOF는 완료로 보고하지 않음", async () => {
  await assert.rejects(() => collect(start + 'event: delta\ndata: {"text":"일부"}\n\n'), KinoStreamError);
});

test("잘못된 JSON과 필수 필드 누락 거부", async () => {
  for (const text of ['event: delta\ndata: broken\n\n', 'event: delta\ndata: {}\n\n']) await assert.rejects(() => collect(start + text + done), KinoStreamError);
});

test("start 누락과 중복 거부", async () => {
  await assert.rejects(() => collect(done), KinoStreamError);
  await assert.rejects(() => collect(start + start + done), KinoStreamError);
});

test("error는 done 없이 종료하고 retryable 보존", async () => {
  const events = await collect(start + 'event: error\ndata: {"code":"DENIED","message":"접근 불가","retryable":false}\n\n');
  assert.equal(events.at(-1).retryable, false);
});

test("영화 ID 중복, 잘못된 ID와 분류별 상한 제한", async () => {
  const item = (id, category) => ({ movie: { id, title: "영화", genre_ids: [] }, providers: [], reason: "이유", category });
  const items = [item(-1, "my_ott"), item(1, "my_ott"), item(1, "my_ott"), item(2, "my_ott"), item(3, "my_ott"), item(4, "my_ott"), item(5, "other_ott"), item(6, "other_ott"), item(7, "other_ott")];
  const events = await collect(start + `event: movies\ndata: ${JSON.stringify({ items })}\n\n` + done);
  assert.deepEqual(events[1].items.map((item) => item.movie.id), [1, 2, 3, 5, 6]);
});

test("진행 중 취소는 reader를 닫고 후속 이벤트 차단", async () => {
  const controller = new AbortController();
  let cancelled = false;
  const events = [];
  const stream = new ReadableStream({ start(target) { target.enqueue(new TextEncoder().encode(start)); }, cancel() { cancelled = true; } });
  const reading = readKinoStream(stream, controller.signal, (event) => { events.push(event); controller.abort(); });
  await assert.rejects(() => reading, { name: "AbortError" });
  assert.equal(cancelled, true);
  assert.equal(events.length, 1);
});

test("done 이후 열린 연결도 즉시 해제", async () => {
  let cancelled = false;
  const stream = new ReadableStream({ start(target) { target.enqueue(new TextEncoder().encode(start + done)); }, cancel() { cancelled = true; } });
  await readKinoStream(stream, new AbortController().signal, () => {});
  assert.equal(cancelled, true);
});
