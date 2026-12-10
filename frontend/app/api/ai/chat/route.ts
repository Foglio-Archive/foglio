import { apiConfig } from "@/lib/api/config";

// 로컬처럼 ALB가 없을 때만 쓰인다. EKS에서는 ALB가 /api/ai를 먼저 받아 AI로 보낸다.
// next.config의 rewrites는 AI에 연결하지 못하면 500을 돌려주므로, 이 경로만 직접 넘겨
// 연결 장애를 502로 구분한다. AI가 보낸 상태 코드와 SSE 본문은 그대로 전달한다.
const FORWARD_REQUEST_HEADERS = ["accept", "content-type", "cookie", "origin", "referer", "user-agent", "x-request-id"];
const FORWARD_RESPONSE_HEADERS = ["content-type", "cache-control", "retry-after", "set-cookie", "x-accel-buffering", "x-request-id"];

export async function POST(request: Request): Promise<Response> {
  const headers = new Headers();
  for (const name of FORWARD_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${apiConfig.ai}/api/ai/chat`, {
      method: "POST",
      headers,
      body: await request.text(),
      cache: "no-store",
      redirect: "manual",
      // 브라우저가 취소하면 AI 쪽 요청도 끊어 생성 슬롯이 빨리 돌아가게 한다.
      signal: request.signal,
    });
  } catch {
    if (request.signal.aborted) return new Response(null, { status: 499 });
    return Response.json(
      { error: { code: "AI_UNAVAILABLE", message: "키노에 연결하지 못했어. 잠시 후 다시 시도해 줘." } },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
  const responseHeaders = new Headers();
  for (const name of FORWARD_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) responseHeaders.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}
