// 팀 노션 03 API 설계 2장의 인증, 초기 설정 DTO. 필드 이름은 API 그대로 snake_case로 둔다.
export type ProviderCode =
  | "netflix"
  | "disney_plus"
  | "wavve"
  | "watcha"
  | "tving"
  | "coupang_play"
  | "apple_tv"
  | "prime_video";

export type User = {
  id: string; // UUID 문자열(노션 03 1장, UPD-001)
  email: string;
  nickname: string;
  avatar_id: number;
  created_at: string;
  onboarding_completed: boolean;
};

export type OtpChallenge = {
  challenge_id: string;
  expires_in: number;
  resend_after: number;
};

export type EmailProof = {
  email_proof: string;
  expires_in: number;
};

export type Settings = {
  provider_codes: ProviderCode[];
  genre_ids: number[];
  onboarding_completed: boolean;
};

export type AccountSettings = {
  user: User;
  settings: Settings;
};

export type RegisterRequest = {
  email: string;
  email_proof: string;
  nickname: string;
  password: string;
  password_confirm: string;
};
