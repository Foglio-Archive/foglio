import type { ProviderCode } from "@/lib/types/auth";

// 초기 설정과 개인 설정에서 고르는 OTT 8종(노션 03 API 설계 3장). 순서는 Figma WF-03 카드 배치를 따른다.
// 로고는 FGL-11 이후 GET /api/catalog/providers의 logo_url로 붙이고, 지금은 이름만 보여 준다.
export const PROVIDERS: readonly { code: ProviderCode; name: string }[] = [
  { code: "netflix", name: "넷플릭스" },
  { code: "disney_plus", name: "디즈니+" },
  { code: "wavve", name: "웨이브" },
  { code: "watcha", name: "왓챠" },
  { code: "tving", name: "티빙" },
  { code: "coupang_play", name: "쿠팡플레이" },
  { code: "apple_tv", name: "Apple TV" },
  { code: "prime_video", name: "Prime Video" },
];

// OTT 로고 경로. 로고를 바꾸면 폴더 버전을 올린다: 최적화 이미지가 브라우저에 4시간 캐시되어 같은 주소로는 새 로고가 바로 보이지 않는다.
export const ottLogoSrc = (code: string) => `/ott/v2/${code}.png`;
