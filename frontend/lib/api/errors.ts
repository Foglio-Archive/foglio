// API 실패를 상태 코드와 오류 코드로 구분해 화면이 문구를 고를 수 있게 한다.
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(`${status} ${code}`);
    this.name = "ApiError";
  }
}
