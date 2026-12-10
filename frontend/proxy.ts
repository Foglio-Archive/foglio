import { NextResponse, type NextRequest } from "next/server";
import { GENRES } from "@/lib/design/genres";

// 키노 큐레이션 테마 식별자. `lib/design/collections.ts`의 CURATIONS와 같은 값이다.
const THEME_IDS = ["lingering", "space", "visual"];

// 페이지 안에서 notFound()를 부르면 스트리밍이 이미 시작돼 첫 응답의 상태 코드가 200으로 남으므로,
// 응답이 시작되기 전에 도는 proxy에서 먼저 막는다. 로그인 확인 규칙은 인증 작업(FGL-04)에서 이 파일에 더한다.
export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  // 개발 전용 견본 화면(/ui-preview)은 운영에서 404로 막는다.
  if (pathname.startsWith("/ui-preview") && process.env.APP_ENV !== "development") {
    return new NextResponse(null, { status: 404 });
  }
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
  matcher: ["/ui-preview/:path*", "/discover/genres/:id", "/discover/curation/:id"],
};
