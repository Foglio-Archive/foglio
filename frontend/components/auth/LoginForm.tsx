"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";
import { normalizeEmail, validateEmail, validatePassword } from "@/lib/auth/validation";
import { ApiError } from "@/lib/api/errors";
import { login } from "@/lib/api/mock/auth";
import styles from "./AuthScreens.module.css";

type Errors = { email?: string | null; password?: string | null; form?: string | null };

// WF-01 로그인. 프레임 Default / Validation Error / Login Failed / Loading을 상태 하나씩으로 나눈다.
export function LoginForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = { email: validateEmail(email), password: validatePassword(password) };
    setErrors(next);
    if (next.email || next.password) return;

    setLoading(true);
    try {
      const user = await login(normalizeEmail(email), password);
      // 초기 설정을 마치지 않았으면 WF-03, 마쳤으면 홈으로 보낸다.
      router.push(user.onboarding_completed ? "/" : "/onboarding");
    } catch (error) {
      // 계정이 있는지 알 수 없도록 실패 이유를 나누지 않는다.
      const message =
        error instanceof ApiError && error.status === 429
          ? "로그인 시도가 너무 많아요. 잠시 뒤 다시 시도해 주세요."
          : "이메일 또는 비밀번호를 확인해 주세요.";
      setErrors({ form: message });
    } finally {
      // 보존된 화면으로 돌아와도 제출 버튼을 다시 쓸 수 있게 한다.
      setLoading(false);
    }
  }

  return (
    <form noValidate onSubmit={onSubmit} className={styles.form} aria-busy={loading}>
      <TextField
        label="이메일"
        type="email"
        autoComplete="email"
        placeholder="you@example.com"
        value={email}
        onChange={(event) => setEmail(event.target.value)}
        error={errors.email}
      />
      <TextField
        label="비밀번호"
        type={showPassword ? "text" : "password"}
        autoComplete="current-password"
        placeholder="••••••••"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
        error={errors.password}
        trailing={
          <button
            type="button"
            onClick={() => setShowPassword((value) => !value)}
            aria-pressed={showPassword}
            aria-label={showPassword ? "비밀번호 숨김" : "비밀번호 표시"}
            className="shrink-0 text-sm text-ink-muted hover:text-ink"
          >
            {showPassword ? "숨김" : "표시"}
          </button>
        }
      />
      {errors.form && (
        <p role="alert" className={styles.message}>
          {errors.form}
        </p>
      )}
      <Button type="submit" disabled={loading} className="mt-2 h-12 w-full">
        {loading ? "로그인 중..." : "로그인"}
      </Button>
      <p className={styles.footer}>
        계정이 없나요?{" "}
        <Link href="/register" className="font-bold text-accent hover:underline">
          회원가입
        </Link>
      </p>
    </form>
  );
}
