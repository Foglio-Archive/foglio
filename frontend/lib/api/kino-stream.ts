import type { KinoEvent, KinoRecommendation } from "@/lib/types/kino";

export class KinoStreamError extends Error {
  readonly retryable: boolean;
  // 재시도 가능 여부를 화면까지 전달해 영구 오류 반복을 막는다.
  constructor(message: string, retryable = true) {
    super(message);
    this.name = "KinoStreamError";
    this.retryable = retryable;
  }
}

// 서버에서 받은 영화 ID만 링크로 사용하고 카드 개수와 중복을 제한한다.
function recommendations(value: unknown): KinoRecommendation[] {
  if (!Array.isArray(value)) throw new KinoStreamError("추천 영화 정보를 읽지 못했어.");
  const seen = new Set<number>();
  const counts = { my_ott: 0, other_ott: 0, general: 0, elsewhere: 0 };
  const limits = { my_ott: 3, other_ott: 2, general: 5, elsewhere: 5 };
  return value.filter((item): item is KinoRecommendation => {
    if (!item || typeof item !== "object") return false;
    const { movie, providers, reason } = item;
    const category: unknown = item.category;
    if (!movie || !Number.isSafeInteger(movie.id) || movie.id <= 0 || typeof movie.title !== "string" || !Array.isArray(movie.genre_ids) || !Array.isArray(providers) || typeof reason !== "string") return false;
    if (category !== "my_ott" && category !== "other_ott" && category !== "general" && category !== "elsewhere") return false;
    if (seen.has(movie.id) || counts[category] >= limits[category] || seen.size >= 5) return false;
    seen.add(movie.id);
    counts[category] += 1;
    return true;
  });
}

// 미지의 이벤트는 확장용으로 무시하고 알려진 이벤트의 필수 필드는 검사한다.
function parseEvent(block: string): KinoEvent | null {
  let type = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    const value = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "event") type = value;
    if (field === "data") data.push(value);
  }
  if (!data.length || !["start", "delta", "movies", "done", "error"].includes(type)) return null;
  let body;
  try { body = JSON.parse(data.join("\n")); }
  catch { throw new KinoStreamError("응답 형식이 올바르지 않아. 다시 시도해 줘."); }
  if (!body || typeof body !== "object") throw new KinoStreamError("응답 정보를 읽지 못했어.");
  if (type === "start" && typeof body.request_id === "string") return { type, request_id: body.request_id };
  if (type === "delta" && typeof body.text === "string") return { type, text: body.text };
  if (type === "movies") return { type, items: recommendations(body.items) };
  if (type === "done" && typeof body.finish_reason === "string") return { type, finish_reason: body.finish_reason };
  if (type === "error" && typeof body.code === "string" && typeof body.message === "string" && typeof body.retryable === "boolean") return { type, code: body.code, message: body.message, retryable: body.retryable };
  throw new KinoStreamError("응답에 필요한 정보가 없어. 다시 시도해 줘.");
}

// UTF-8 문자와 CRLF가 청크 경계에서 잘려도 빈 줄 단위로 조립한다.
export async function readKinoStream(stream: ReadableStream<Uint8Array>, signal: AbortSignal, onEvent: (event: KinoEvent) => void): Promise<void> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let pendingCR = false;
  let started = false;
  let terminal = false;
  const abort = () => { void reader.cancel().catch(() => undefined); };
  signal.addEventListener("abort", abort, { once: true });
  try {
    signal.throwIfAborted();
    while (!terminal) {
      const { value, done } = await reader.read();
      signal.throwIfAborted();
      let chunk = decoder.decode(value, { stream: !done });
      if (pendingCR) { chunk = `\r${chunk}`; pendingCR = false; }
      if (!done && chunk.endsWith("\r")) { pendingCR = true; chunk = chunk.slice(0, -1); }
      buffer += chunk.replace(/\r\n?/g, "\n");
      if (buffer.length > 262144) throw new KinoStreamError("응답이 너무 길어 중단했어.");
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const event = parseEvent(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        if (!event) continue;
        if (event.type === "start") {
          if (started) throw new KinoStreamError("응답 시작 정보가 중복됐어.");
          started = true;
        } else if (!started && event.type !== "error") throw new KinoStreamError("응답 시작 정보를 받지 못했어.");
        onEvent(event);
        if (event.type === "done" || event.type === "error") { terminal = true; break; }
      }
      if (done) break;
    }
    if (!terminal) throw new KinoStreamError("연결이 끊겨 답변이 완성되지 않았어.");
  } finally {
    signal.removeEventListener("abort", abort);
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
