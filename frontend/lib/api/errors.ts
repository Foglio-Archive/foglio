// API 실패를 상태 코드와 오류 코드로 구분해 화면이 문구를 고를 수 있게 한다.
// 서버 오류 본문(노션 03 1.1)의 fields, request_id와 429 Retry-After도 함께 들고 다닌다.
export type ApiErrorDetails = {
  message?: string;
  fields?: Record<string, string>;
  requestId?: string | null;
  retryAfter?: number | null;
};

export class ApiError extends Error {
  readonly fields: Record<string, string>;
  readonly requestId: string | null;
  readonly retryAfter: number | null;

  constructor(
    readonly status: number,
    readonly code: string,
    details: ApiErrorDetails = {},
  ) {
    super(details.message ?? `${status} ${code}`);
    this.name = "ApiError";
    this.fields = details.fields ?? {};
    this.requestId = details.requestId ?? null;
    this.retryAfter = details.retryAfter ?? null;
  }
}

// 브라우저가 서버에 닿지 못한 경우. 화면은 일시 실패와 같게 안내하고 입력을 보존한다.
export const NETWORK_ERROR = "NETWORK_ERROR";

export function isApiError(error: unknown, ...codes: string[]): error is ApiError {
  return error instanceof ApiError && (codes.length === 0 || codes.includes(error.code));
}
