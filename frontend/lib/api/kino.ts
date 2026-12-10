import { KinoStreamError, readKinoStream } from "@/lib/api/kino-stream";
import type { KinoEvent, KinoRequest } from "@/lib/types/kino";

// 일반 JSON 요청과 달리 본문을 즉시 읽어 스트리밍 지연을 막는다.
export async function streamKino(request: KinoRequest, signal: AbortSignal, onEvent: (event: KinoEvent) => void, onSource: (source: "api" | "mock") => void, retry = false): Promise<void> {
  const explicitMock = new URLSearchParams(window.location.search).get("kino_mock") === "1";
  const mock = async () => {
    const { createKinoMock } = await import("@/lib/api/mock/kino");
    signal.throwIfAborted();
    onSource("mock");
    await readKinoStream(createKinoMock(request, signal, retry), signal, onEvent);
  };
  if (explicitMock) return mock();
  onSource("api");
  let response: Response;
  try {
    response = await fetch("/api/ai/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(request),
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
  } catch (error) {
    signal.throwIfAborted();
    if (process.env.NODE_ENV === "development" && error instanceof TypeError) return mock();
    throw new KinoStreamError("연결하지 못했어. 네트워크를 확인하고 다시 시도해 줘.");
  }
  signal.throwIfAborted();
  if (!response.ok) {
    if (process.env.NODE_ENV === "development" && [404, 502, 503].includes(response.status)) {
      await response.body?.cancel();
      return mock();
    }
    const body = await response.json().catch(() => null);
    const message = typeof body?.error?.message === "string" ? body.error.message : response.status === 401 ? "로그인 후 키노를 이용해 줘." : "답변을 시작하지 못했어. 잠시 후 다시 시도해 줘.";
    // 로그인, 온보딩, 요청 형식 문제는 다시 눌러도 같은 결과라 재시도 버튼을 숨긴다.
    throw new KinoStreamError(message, ![401, 403, 409, 415, 422].includes(response.status));
  }
  if (!response.body || !response.headers.get("Content-Type")?.includes("text/event-stream")) {
    await response.body?.cancel();
    throw new KinoStreamError("실시간 응답을 받지 못했어. 다시 시도해 줘.");
  }
  await readKinoStream(response.body, signal, onEvent);
}
