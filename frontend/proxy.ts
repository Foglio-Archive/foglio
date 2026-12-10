import { NextResponse, type NextRequest } from "next/server";
import { GENRES } from "@/lib/design/genres";

// 키노 큐레이션 테마 식별자. `lib/design/collections.ts`의 CURATIONS와 같은 값이다.
const THEME_IDS = ["lingering", "space", "visual"];
// Web이 발급하는 세션 쿠키 이름(services/web/app/services/auth.py COOKIE_NAME).
const SESSION_COOKIE = "foglio_session";
const WEB = process.env.WEB_INTERNAL_URL ?? "http://localhost:8000";
const PUBLIC_PAGES = ["/login", "/register"];

// 서비스 화면은 로그인과 초기 설정을 마친 사용자만 본다. 확인 없이 열면 홈 API가 모두 401, 409를 돌려
// 빈 오류 목록만 보이므로, 화면을 그리기 전에 로그인이나 초기 설정 화면으로 보낸다.
async function sessionGate(request: NextRequest): Promise<NextResponse | null> {
  const { pathname, searchParams } = request.nextUrl;
  if (PUBLIC_PAGES.includes(pathname)) return null;
  // 개발 환경에서 예시 응답 스위치(?kino_mock=1 등)로 백엔드 없이 화면을 볼 때만 확인을 건너뛴다.
  // 운영에서는 주소에 스위치를 붙여도 로그인 확인이 그대로 돈다.
  const mockPreview = [...searchParams].some(([key, value]) => key.endsWith("_mock") && value === "1");
  if (process.env.APP_ENV === "development" && mockPreview) return null;
  const toLogin = () => NextResponse.redirect(new URL("/login", request.url));
  const cookie = request.headers.get("cookie") ?? "";
  if (!request.cookies.has(SESSION_COOKIE)) return toLogin();
  let response: Response;
  try {
    response = await fetch(`${WEB}/api/me`, { headers: { cookie }, cache: "no-store", signal: AbortSignal.timeout(3000) });
  } catch {
    // Web에 닿지 못하면 판단하지 않고 화면의 오류 안내에 맡긴다.
    return null;
  }
  if (response.status === 401) return toLogin();
  if (!response.ok) return null;
  const user = (await response.json().catch(() => null)) as { onboarding_completed?: boolean } | null;
  if (user?.onboarding_completed === false && pathname !== "/onboarding") {
    return NextResponse.redirect(new URL("/onboarding", request.url));
  }
  return null;
}

// 페이지 안에서 notFound()를 부르면 스트리밍이 이미 시작돼 첫 응답의 상태 코드가 200으로 남으므로,
// 응답이 시작되기 전에 도는 proxy에서 먼저 막는다.
export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  // 개발 전용 견본 화면(/ui-preview)은 운영에서 404로 막는다.
  if (pathname.startsWith("/ui-preview")) {
    return process.env.APP_ENV !== "development" ? new NextResponse(null, { status: 404 }) : NextResponse.next();
  }
  const gate = await sessionGate(request);
  if (gate) return gate;
  // 없는 장르, 테마 식별자는 없는 페이지 화면을 404 상태로 보여 준다.
  const [, , kind, id] = pathname.split("/");
  const unknownGenre = kind === "genres" && id && !GENRES.some((genre) => String(genre.id) === id);
  const unknownTheme = kind === "curation" && id && !THEME_IDS.includes(id);
  if (unknownGenre || unknownTheme) {
    return NextResponse.rewrite(new URL("/not-found-page", request.url), { status: 404 });
  }
  return NextResponse.next();
}

export const config = {
  // API, 정적 파일, 상태 확인 경로는 제외하고 화면 경로만 확인한다.
  matcher: ["/((?!api/|_next/|health|favicon\\.ico|.*\\.[a-zA-Z0-9]+$).*)"],
};
