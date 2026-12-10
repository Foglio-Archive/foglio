import { handleQuizMock } from "@/lib/api/mock/quiz";

// 격리된 모의 경로에서만 계약과 같은 HTTP 응답을 제공한다.
export async function GET(request: Request) { return handleQuizMock(request); }
// 생성과 답안은 같은 모의 세션 저장소를 사용한다.
export async function POST(request: Request) { return handleQuizMock(request); }
// 이동 확인 뒤 발생하는 세션 폐기를 실제 HTTP 요청으로 확인한다.
export async function DELETE(request: Request) { return handleQuizMock(request); }
