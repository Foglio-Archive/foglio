import { ApiError, NETWORK_ERROR } from "@/lib/api/errors";

// 브라우저에서 같은 출처의 /api/...를 부르는 공통 함수(노션 03 1장).
// 운영은 ALB, 로컬은 next.config.ts rewrites가 백엔드로 넘긴다. 세션 쿠키는 브라우저가 알아서 붙인다.
type Options = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  keepalive?: boolean;
};

type ErrorBody = {
  error?: { code?: string; message?: string; fields?: Record<string, string>; request_id?: string };
};

// Retry-After는 초 단위 정수만 쓴다. 없거나 읽을 수 없으면 null.
function parseRetryAfter(value: string | null): number | null {
  if (!value) return null;
  const seconds = Number.parseInt(value, 10);
  return Number.isFinite(seconds) && seconds > 0 ? seconds : null;
}

export async function apiRequest<T>(path: string, { method = "GET", body, signal, keepalive }: Options = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      // 본문이 있는 변경 요청은 JSON만 허용된다(서버 415 방지).
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
      signal,
      keepalive,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, NETWORK_ERROR);
  }

  // 204는 본문이 없으므로 JSON으로 읽지 않는다.
  if (response.status === 204) return undefined as T;
  if (response.ok) return (await response.json()) as T;

  // 오류 본문이 JSON이 아니어도(프록시 오류 등) 상태 코드만으로 처리할 수 있게 한다.
  const parsed = (await response.json().catch(() => null)) as ErrorBody | null;
  const detail = parsed?.error;
  throw new ApiError(response.status, detail?.code ?? `HTTP_${response.status}`, {
    message: detail?.message,
    fields: detail?.fields,
    requestId: detail?.request_id ?? response.headers.get("X-Request-ID"),
    retryAfter: parseRetryAfter(response.headers.get("Retry-After")),
  });
}
