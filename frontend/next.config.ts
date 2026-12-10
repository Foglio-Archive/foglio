import type { NextConfig } from "next";

// 로컬에는 ALB가 없으므로 브라우저의 같은 출처 /api 요청을 각 백엔드로 넘긴다(노션 03 1장, 11장).
// 공개 API 경로만 허용 목록으로 연결하고 /internal, /metrics는 연결하지 않는다.
// output: "standalone"은 빌드 시점에 목적지를 굳히므로 Docker 빌드에서는 build arg로 넘긴다.
// EKS에서는 ALB가 /api를 먼저 받아 백엔드로 보내므로 이 규칙까지 오지 않는다.
const WEB = process.env.WEB_INTERNAL_URL ?? "http://localhost:8000";
const AI = process.env.AI_INTERNAL_URL ?? "http://localhost:8001";
const GAME = process.env.GAME_INTERNAL_URL ?? "http://localhost:8002";
const WEB_PUBLIC_PREFIXES = ["auth", "me", "catalog", "movies", "home", "people"];

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      // 구체 경로를 먼저 둔다(ALB 우선순위와 같게).
      { source: "/api/ai/:path*", destination: `${AI}/api/ai/:path*` },
      { source: "/api/game/:path*", destination: `${GAME}/api/game/:path*` },
      { source: "/api/health/:path*", destination: `${WEB}/api/health/:path*` },
      ...WEB_PUBLIC_PREFIXES.flatMap((prefix) => [
        { source: `/api/${prefix}`, destination: `${WEB}/api/${prefix}` },
        { source: `/api/${prefix}/:path*`, destination: `${WEB}/api/${prefix}/:path*` },
      ]),
    ];
  },
  images: {
    remotePatterns: [
      { protocol: "https", hostname: "image.tmdb.org", port: "", pathname: "/t/p/**", search: "" },
      { protocol: "https", hostname: "i.ytimg.com", port: "", pathname: "/vi/**", search: "" },
    ],
  },
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
