import { NextResponse, type NextRequest } from "next/server";

// 개발 전용 견본 화면(/ui-preview)을 운영에서 404로 막는다.
// 페이지 안에서 notFound()를 부르면 스트리밍이 이미 시작돼 상태 코드가 200으로 남으므로,
// 응답이 시작되기 전에 도는 proxy에서 먼저 막는다. 로그인 확인 규칙은 인증 작업(FGL-04)에서 이 파일에 더한다.
export function proxy(request: NextRequest) {
  if (request.nextUrl.pathname.startsWith("/ui-preview") && process.env.APP_ENV !== "development") {
    return new NextResponse(null, { status: 404 });
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/ui-preview/:path*"],
};
