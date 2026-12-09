// 노션 03 API 설계 2-1의 입력 규칙을 화면에서 먼저 확인한다. 최종 판정은 서버가 한다.
// 각 함수는 문제가 없으면 null, 있으면 필드 아래에 보여 줄 문구를 돌려준다.

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

// 서버와 같은 기준으로 비교하도록 앞뒤 공백을 지우고 소문자로 바꾼다.
export function normalizeEmail(value: string): string {
  return value.trim().toLowerCase();
}

export function validateEmail(value: string): string | null {
  const email = normalizeEmail(value);
  if (!email) return "이메일을 입력해 주세요.";
  if (!EMAIL_PATTERN.test(email)) return "이메일 형식을 확인해 주세요.";
  return null;
}

// 닉네임은 앞뒤 공백을 뺀 길이로 센다. 중복은 허용한다.
export function validateNickname(value: string): string | null {
  const length = value.trim().length;
  if (length === 0) return "닉네임을 입력해 주세요.";
  if (length < 2 || length > 20) return "닉네임은 2~20자로 입력해 주세요.";
  return null;
}

export function validatePassword(value: string): string | null {
  if (!value) return "비밀번호를 입력해 주세요.";
  if (value.length < 8 || value.length > 64) return "비밀번호는 8~64자로 입력해 주세요.";
  return null;
}

export function validatePasswordConfirm(password: string, confirm: string): string | null {
  if (!confirm) return "비밀번호를 한 번 더 입력해 주세요.";
  if (password !== confirm) return "비밀번호가 일치하지 않아요.";
  return null;
}

// 인증번호는 선행 0을 지키려고 숫자가 아닌 6자리 문자열로 다룬다.
export function validateOtp(value: string): string | null {
  if (!/^\d{6}$/.test(value)) return "인증번호 6자리 숫자를 입력해 주세요.";
  return null;
}
