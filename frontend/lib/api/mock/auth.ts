import type {
  AccountSettings,
  EmailProof,
  OtpChallenge,
  ProviderCode,
  RegisterRequest,
  User,
} from "@/lib/types/auth";

import { ApiError } from "@/lib/api/errors";

// mock: Web 인증 API가 나오기 전까지 WF-01~03 화면 흐름을 확인하는 가짜 서버다.
// 브라우저 메모리에만 두므로 새로고침하면 처음 상태로 돌아간다. 실제 API가 연결되면 이 파일을 지운다.
// 실제 연결 때는 브라우저가 같은 출처의 상대 경로 /api/auth/*를 직접 부른다(노션 02, 03 라우팅 계약).
// 확인용 값: 로그인 demo@foglio.test / foglio1234, 이미 가입된 이메일 taken@foglio.test, 인증번호 123456.
export const MOCK_OTP_CODE = "123456";

const LATENCY_MS = 500;

const wait = () => new Promise((resolve) => setTimeout(resolve, LATENCY_MS));

type Account = { user: User; password: string; provider_codes: ProviderCode[]; genre_ids: number[] };

const accounts = new Map<string, Account>([
  [
    "demo@foglio.test",
    {
      user: {
        id: 1,
        email: "demo@foglio.test",
        nickname: "영화기록자",
        avatar_id: 1,
        created_at: "2026-12-01T00:00:00Z",
        onboarding_completed: true,
      },
      password: "foglio1234",
      provider_codes: ["netflix"],
      genre_ids: [18],
    },
  ],
  [
    "taken@foglio.test",
    {
      user: {
        id: 2,
        email: "taken@foglio.test",
        nickname: "가입된사용자",
        avatar_id: 2,
        created_at: "2026-12-01T00:00:00Z",
        onboarding_completed: true,
      },
      password: "foglio1234",
      provider_codes: [],
      genre_ids: [],
    },
  ],
]);

// 이메일마다 가장 최근 challenge 하나만 유효하다. 새로 발급하면 이전 인증과 proof는 무효가 된다.
const challenges = new Map<string, { id: string; expiresAt: number; attempts: number }>();
const proofs = new Map<string, string>();
let current: Account | null = null;
let sequence = 0;

export async function sendOtp(email: string): Promise<OtpChallenge> {
  await wait();
  sequence += 1;
  const id = `mock-challenge-${sequence}`;
  challenges.set(email, { id, expiresAt: Date.now() + 300_000, attempts: 0 });
  proofs.delete(email);
  return { challenge_id: id, expires_in: 300, resend_after: 60 };
}

export async function verifyOtp(email: string, challengeId: string, code: string): Promise<EmailProof> {
  await wait();
  const challenge = challenges.get(email);
  if (!challenge || challenge.id !== challengeId || Date.now() > challenge.expiresAt) {
    throw new ApiError(410, "OTP_EXPIRED");
  }
  challenge.attempts += 1;
  if (challenge.attempts > 5) throw new ApiError(429, "OTP_TOO_MANY_ATTEMPTS");
  if (code !== MOCK_OTP_CODE) throw new ApiError(422, "OTP_INVALID");
  const proof = `mock-proof-${challenge.id}`;
  proofs.set(email, proof);
  return { email_proof: proof, expires_in: 600 };
}

export async function register(request: RegisterRequest): Promise<User> {
  await wait();
  if (proofs.get(request.email) !== request.email_proof) throw new ApiError(422, "EMAIL_NOT_VERIFIED");
  if (accounts.has(request.email)) throw new ApiError(409, "EMAIL_TAKEN");
  sequence += 1;
  const account: Account = {
    user: {
      id: 100 + sequence,
      email: request.email,
      nickname: request.nickname.trim(),
      avatar_id: 1,
      created_at: new Date().toISOString(),
      onboarding_completed: false,
    },
    password: request.password,
    provider_codes: [],
    genre_ids: [],
  };
  accounts.set(request.email, account);
  proofs.delete(request.email);
  current = account;
  return account.user;
}

// 계정이 없을 때와 비밀번호가 틀릴 때를 같은 401로 돌려준다(가입 여부를 알 수 없게).
export async function login(email: string, password: string): Promise<User> {
  await wait();
  const account = accounts.get(email);
  if (!account || account.password !== password) throw new ApiError(401, "INVALID_CREDENTIALS");
  current = account;
  return account.user;
}

export async function completeOnboarding(
  providerCodes: ProviderCode[],
  genreIds: number[],
): Promise<AccountSettings> {
  await wait();
  if (!current) throw new ApiError(401, "UNAUTHENTICATED");
  current.provider_codes = providerCodes;
  current.genre_ids = genreIds;
  current.user = { ...current.user, onboarding_completed: true };
  return {
    user: current.user,
    settings: { provider_codes: providerCodes, genre_ids: genreIds, onboarding_completed: true },
  };
}
