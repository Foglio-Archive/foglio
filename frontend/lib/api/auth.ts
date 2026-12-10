import { apiRequest } from "@/lib/api/client";
import type {
  AccountSettings,
  EmailProof,
  OtpChallenge,
  ProviderCode,
  RegisterRequest,
  User,
} from "@/lib/types/auth";

// WF-01~03 인증 API(노션 03 2.2, FGL-04-B). 화면은 이 함수만 부르고 경로는 여기서만 관리한다.
export function sendOtp(email: string): Promise<OtpChallenge> {
  return apiRequest("/api/auth/otp/send", { method: "POST", body: { email } });
}

export function verifyOtp(email: string, challengeId: string, code: string): Promise<EmailProof> {
  return apiRequest("/api/auth/otp/verify", {
    method: "POST",
    body: { email, challenge_id: challengeId, code },
  });
}

// 성공하면 서버가 세션 쿠키를 내려 주므로 바로 로그인된 상태가 된다.
export function register(request: RegisterRequest): Promise<User> {
  return apiRequest("/api/auth/register", { method: "POST", body: request });
}

export function login(email: string, password: string): Promise<User> {
  return apiRequest("/api/auth/login", { method: "POST", body: { email, password } });
}

export function logout(): Promise<void> {
  return apiRequest("/api/auth/logout", { method: "POST" });
}

export function getMe(signal?: AbortSignal): Promise<User> {
  return apiRequest("/api/me", { signal });
}

export function completeOnboarding(providerCodes: ProviderCode[], genreIds: number[]): Promise<AccountSettings> {
  return apiRequest("/api/me/onboarding/complete", {
    method: "POST",
    body: { provider_codes: providerCodes, genre_ids: genreIds },
  });
}
