"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";
import {
  normalizeEmail,
  validateEmail,
  validateNickname,
  validateOtp,
  validatePassword,
  validatePasswordConfirm,
} from "@/lib/auth/validation";
import { register, sendOtp, verifyOtp } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/errors";
import { useCooldown } from "@/lib/auth/useCooldown";
import styles from "./AuthScreens.module.css";

type Field = "email" | "otp" | "nickname" | "password" | "passwordConfirm" | "form";
type Errors = Partial<Record<Field, string | null>>;

// 인증 요청 이후 진행 상태. 시각은 ms 단위 절대값으로 두고, 남은 시간은 now와의 차이로 계산한다.
type Challenge = { id: string; email: string; expiresAt: number; resendAt: number };

const OTP_ERROR: Record<number, string> = {
  410: "인증번호가 만료됐어요. 인증번호를 다시 요청해 주세요.",
  422: "인증번호가 맞지 않아요.",
  429: "확인 요청이 너무 많아요. 잠시 뒤 다시 시도해 주세요.",
};

const RETRY_LATER = "잠시 연결이 원활하지 않아요. 입력한 내용은 그대로 두었으니 잠시 뒤 다시 시도해 주세요.";

// 서버 VALIDATION_ERROR의 fields 키(snake_case)를 화면 필드로 옮긴다.
const SERVER_FIELD: Record<string, Field> = {
  email: "email",
  nickname: "nickname",
  password: "password",
  password_confirm: "passwordConfirm",
};

function fieldErrors(error: ApiError): Errors {
  const mapped: Errors = {};
  for (const [key, message] of Object.entries(error.fields)) {
    const field = SERVER_FIELD[key];
    if (field) mapped[field] = message;
  }
  return Object.keys(mapped).length > 0 ? mapped : { form: "입력한 내용을 확인해 주세요." };
}

function formatSeconds(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

// WF-02 회원가입. 이메일 인증(B안: 6자리, 5분, 재전송 60초)을 마친 뒤에만 가입 요청을 보낸다.
export function RegisterForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [nickname, setNickname] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirm, setPasswordConfirm] = useState("");
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [proof, setProof] = useState<string | null>(null);
  const [now, setNow] = useState(0);
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState<"send" | "verify" | "submit" | null>(null);
  // 429 Retry-After 동안 발송, 확인 버튼을 각각 잠근다.
  const sendCooldown = useCooldown();
  const verifyCooldown = useCooldown();

  // 만료되거나 쓸 수 없게 된 인증은 코드와 proof를 지우고 새로 받게 한다.
  function resetVerification() {
    setProof(null);
    setOtp("");
  }

  // 인증 대기 중에만 1초마다 시계를 갱신해 남은 시간과 재전송 가능 여부를 다시 그린다.
  useEffect(() => {
    if (!challenge || proof) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [challenge, proof]);

  const remaining = challenge ? Math.max(0, Math.ceil((challenge.expiresAt - now) / 1000)) : 0;
  const resendWait = challenge ? Math.max(0, Math.ceil((challenge.resendAt - now) / 1000)) : 0;

  // 이메일을 바꾸면 이전 인증은 쓸 수 없으므로 처음부터 다시 받게 한다.
  function onEmailChange(value: string) {
    setEmail(value);
    if (challenge || proof) {
      setChallenge(null);
      setProof(null);
      setOtp("");
    }
  }

  async function onSendOtp() {
    const emailError = validateEmail(email);
    setErrors((prev) => ({ ...prev, email: emailError, otp: null }));
    if (emailError) return;

    setBusy("send");
    try {
      const normalized = normalizeEmail(email);
      const result = await sendOtp(normalized);
      const sentAt = Date.now();
      setChallenge({
        id: result.challenge_id,
        email: normalized,
        expiresAt: sentAt + result.expires_in * 1000,
        resendAt: sentAt + result.resend_after * 1000,
      });
      setNow(sentAt);
      setOtp("");
    } catch (error) {
      // 발송 실패는 성공 상태로 넘기지 않는다(UPD-001 2장). 429는 Retry-After 동안 버튼을 잠근다.
      let message = "인증번호를 보내지 못했어요. 잠시 뒤 다시 시도해 주세요.";
      if (error instanceof ApiError && error.status === 429) {
        sendCooldown.start(error.retryAfter);
        message = "인증번호 요청이 너무 많아요. 잠시 뒤 다시 요청해 주세요.";
      } else if (error instanceof ApiError && error.code === "VALIDATION_ERROR") {
        message = error.fields.email ?? "이메일 형식을 확인해 주세요.";
      }
      setErrors((prev) => ({ ...prev, email: message }));
    } finally {
      setBusy(null);
    }
  }

  async function onVerifyOtp() {
    if (!challenge) return;
    const otpError = remaining === 0 ? OTP_ERROR[410] : validateOtp(otp);
    setErrors((prev) => ({ ...prev, otp: otpError }));
    if (otpError) return;

    setBusy("verify");
    try {
      const result = await verifyOtp(challenge.email, challenge.id, otp);
      setProof(result.email_proof);
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 410) resetVerification();
      if (error instanceof ApiError && status === 429) verifyCooldown.start(error.retryAfter);
      const fallback = status === 503 || status === 0 ? RETRY_LATER : "인증번호를 확인하지 못했어요.";
      setErrors((prev) => ({ ...prev, otp: OTP_ERROR[status] ?? fallback }));
    } finally {
      setBusy(null);
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next: Errors = {
      email: validateEmail(email),
      otp: proof ? null : "이메일 인증을 먼저 완료해 주세요.",
      nickname: validateNickname(nickname),
      password: validatePassword(password),
      passwordConfirm: validatePasswordConfirm(password, passwordConfirm),
    };
    setErrors(next);
    if (Object.values(next).some(Boolean) || !proof || !challenge) return;

    setBusy("submit");
    try {
      await register({
        email: challenge.email,
        email_proof: proof,
        nickname: nickname.trim(),
        password,
        password_confirm: passwordConfirm,
      });
      // 가입하면 바로 로그인된 상태가 되고, 초기 설정(WF-03)으로 이어진다.
      router.push("/onboarding");
    } catch (error) {
      // 실패해도 입력값은 지우지 않는다. proof 문제(410, OTP_INVALID)만 인증을 다시 받게 한다.
      if (!(error instanceof ApiError)) {
        setErrors({ form: RETRY_LATER });
      } else if (error.code === "EMAIL_IN_USE") {
        setErrors({ email: "이미 가입된 이메일이에요." });
      } else if (error.status === 410 || error.code === "OTP_INVALID") {
        resetVerification();
        setErrors({ otp: "이메일 인증이 만료됐어요. 인증번호를 다시 요청해 주세요." });
      } else if (error.code === "VALIDATION_ERROR") {
        setErrors(fieldErrors(error));
      } else if (error.status === 503 || error.status === 0) {
        setErrors({ form: RETRY_LATER });
      } else {
        setErrors({ form: "가입하지 못했어요. 입력한 내용을 확인한 뒤 다시 시도해 주세요." });
      }
    } finally {
      // 가입 뒤 보존된 화면에 복귀해도 제출 잠금을 남기지 않는다.
      setBusy(null);
    }
  }

  // 서버 재전송 대기(60초)와 429 Retry-After 중 더 긴 쪽을 보여 준다.
  const sendWait = Math.max(resendWait, sendCooldown.remaining);
  const sendLabel =
    busy === "send" ? "보내는 중..." : sendWait > 0 ? `재전송 ${sendWait}초` : !challenge ? "인증 요청" : "재전송";

  return (
    <form noValidate onSubmit={onSubmit} className={styles.form} aria-busy={busy !== null}>
      <TextField
        label="이메일"
        type="email"
        autoComplete="email"
        placeholder="you@example.com"
        value={email}
        onChange={(event) => onEmailChange(event.target.value)}
        error={errors.email}
        trailing={
          <button
            type="button"
            onClick={onSendOtp}
            disabled={busy !== null || Boolean(proof) || sendWait > 0}
            className="shrink-0 text-sm font-bold text-accent disabled:cursor-not-allowed disabled:text-ink-muted"
          >
            {proof ? "인증 완료" : sendLabel}
          </button>
        }
      />

      {/* 인증 전에도 입력 위치를 유지해 요청 후 폼이 밀리지 않게 한다. */}
      <TextField
        label="인증번호"
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={6}
        placeholder="6자리 숫자"
        value={otp}
        readOnly={Boolean(proof)}
        disabled={!challenge || Boolean(proof)}
        onChange={(event) => setOtp(event.target.value.replace(/\D/g, ""))}
        error={errors.otp}
        hint={proof ? "이메일 인증을 완료했어요." : undefined}
        trailing={
          proof || !challenge ? null : (
            <>
              <span className="shrink-0 text-sm text-accent tabular-nums" aria-label={`남은 시간 ${remaining}초`}>
                {formatSeconds(remaining)}
              </span>
              <button
                type="button"
                onClick={onVerifyOtp}
                disabled={busy !== null || verifyCooldown.remaining > 0}
                className="shrink-0 text-sm font-bold text-accent disabled:cursor-not-allowed disabled:text-ink-muted"
              >
                {busy === "verify" ? "확인 중..." : "확인"}
              </button>
            </>
          )
        }
      />

      <TextField
        label="닉네임"
        autoComplete="nickname"
        placeholder="영화기록자"
        value={nickname}
        onChange={(event) => setNickname(event.target.value)}
        error={errors.nickname}
      />
      <TextField
        label="비밀번호"
        type="password"
        autoComplete="new-password"
        placeholder="8~64자"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
        error={errors.password}
      />
      <TextField
        label="비밀번호 확인"
        type="password"
        autoComplete="new-password"
        placeholder="비밀번호 재입력"
        value={passwordConfirm}
        onChange={(event) => setPasswordConfirm(event.target.value)}
        error={errors.passwordConfirm}
      />

      {errors.form && (
        <p role="alert" className={styles.message}>
          {errors.form}
        </p>
      )}
      <Button type="submit" disabled={busy !== null} className="mt-2 h-12 w-full">
        {busy === "submit" ? "가입하는 중..." : "가입하기"}
      </Button>
      <p className={styles.footer}>
        이미 계정이 있나요?{" "}
        <Link href="/login" className="font-bold text-accent hover:underline">
          로그인
        </Link>
      </p>
    </form>
  );
}
