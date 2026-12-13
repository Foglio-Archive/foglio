import type { MovieSummary, ProviderAvailability } from "@/lib/types/movie";

// 노션 03 8절의 공개 필드만 사용해 내부 모델 출력과 구분한다.
export type KinoMessage = { role: "user" | "assistant"; content: string };
export type KinoRequest = { messages: KinoMessage[]; locale: "ko-KR" };
export type KinoCategory = "my_ott" | "other_ott" | "general" | "elsewhere";
export type KinoRecommendation = {
  movie: MovieSummary;
  providers: ProviderAvailability[];
  reason: string;
  category: KinoCategory;
};
export type KinoEvent =
  | { type: "start"; request_id: string }
  | { type: "delta"; text: string }
  | { type: "movies"; items: KinoRecommendation[] }
  | { type: "done"; finish_reason: string }
  | { type: "error"; code: string; message: string; retryable: boolean };
