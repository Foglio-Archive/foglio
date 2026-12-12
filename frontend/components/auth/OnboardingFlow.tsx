"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { completeOnboarding, getMe } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/errors";
import { GENRES } from "@/lib/design/genres";
import { PROVIDERS, ottLogoSrc } from "@/lib/design/providers";
import type { ProviderCode } from "@/lib/types/auth";
import styles from "./AuthScreens.module.css";

// 선택 카드 하나. 색만으로 구분하지 않도록 선택되면 테두리와 체크 표시를 함께 바꾼다(명세 4.3).
function ChoiceCard({ label, selected, onToggle, providerCode, disabled }: {
  label: string;
  selected: boolean;
  onToggle: () => void;
  providerCode?: ProviderCode;
  disabled: boolean;
}) {
  // 자체 표기가 있는 두 로고는 텍스트를 중복해서 붙이지 않는다.
  const wordmarkOnly = providerCode === "apple_tv" || providerCode === "prime_video";
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={label}
      disabled={disabled}
      onClick={onToggle}
      className={styles.choice}
    >
      {providerCode && (
        <Image src={ottLogoSrc(providerCode)} alt="" width={54} height={34} unoptimized
          className={`${styles.providerLogo} ${providerCode === "prime_video" ? styles.wordmark : ""}`} />
      )}
      {!wordmarkOnly && <span className={styles.choiceLabel}>{label}</span>}
      {selected && (
        <svg className={styles.check} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="m3 8 3 3 7-7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
    </button>
  );
}

// 이미 고른 항목을 다시 누르면 선택을 해제한다.
function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

// WF-03 초기 사용자 설정. 두 단계 선택은 화면 안에서만 들고 있다가 완료할 때 한 번에 저장한다.
// 이전으로 돌아가도 선택이 유지되고, 저장에 실패하면 선택을 그대로 둔 채 다시 시도할 수 있다.
export function OnboardingFlow() {
  const router = useRouter();
  const [step, setStep] = useState<1 | 2>(1);
  const [providers, setProviders] = useState<ProviderCode[]>([]);
  const [genres, setGenres] = useState<number[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 들어오자마자 /api/me로 로그인 상태를 확인한다. 로그인 전이면 로그인으로, 이미 마쳤으면 홈으로 보낸다.
  useEffect(() => {
    const controller = new AbortController();
    getMe(controller.signal)
      .then((user) => {
        if (user.onboarding_completed) window.location.replace("/");
      })
      .catch((reason) => {
        if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
      });
    return () => controller.abort();
  }, [router]);

  async function save(providerCodes: ProviderCode[], genreIds: number[]) {
    setSaving(true);
    setError(null);
    try {
      await completeOnboarding(providerCodes, genreIds);
      // 전체 이동으로 홈을 연다. 클라이언트 이동은 캐시된 "/ -> /onboarding" 리다이렉트를 다시 쓸 수 있다.
      window.location.replace("/");
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) {
        router.replace("/login");
      } else if (reason instanceof ApiError && reason.code === "ONBOARDING_ALREADY_COMPLETED") {
        // 다른 값으로 이미 완료된 계정. 서버 상태를 다시 읽고 홈으로 보낸다(설정 변경은 개인 설정에서).
        await getMe().catch(() => null);
        window.location.replace("/");
      } else {
        // 선택한 OTT, 장르는 그대로 두고 다시 시도할 수 있게 한다.
        setError("설정을 저장하지 못했어요. 다시 시도해 주세요.");
      }
    } finally {
      // 저장 성공 후 뒤로 돌아온 화면에도 잠금이 남지 않게 한다.
      setSaving(false);
    }
  }

  return (
    <div className={styles.onboarding}>
      <div className={styles.brand}>
        <Image src="/brand/foglio-logo.png" alt="Foglio" width={150} height={68} loading="eager" />
      </div>

      <section className={`${styles.onboardingSection} ${step === 1 ? styles.ottSection : ""}`} aria-busy={saving}>
        <p className={styles.step}>STEP 0{step} / 02</p>
        <h1 className={styles.onboardingTitle}>
          {step === 1 ? "어떤 OTT를 구독 중인가요?" : "어떤 장르를 좋아하나요?"}
        </h1>
        <p className={styles.onboardingDescription}>
          {step === 1 ? "선택한 플랫폼의 영화들을 추천해 드려요." : "선택하지 않아도 시작할 수 있어요."}
        </p>

        {step === 1 ? (
          <div role="group" aria-label="구독 중인 OTT" className={`${styles.choices} ${styles.ottChoices}`}>
            {PROVIDERS.map((provider) => (
              <ChoiceCard
                key={provider.code}
                label={provider.name}
                providerCode={provider.code}
                disabled={saving}
                selected={providers.includes(provider.code)}
                onToggle={() => setProviders((prev) => toggle(prev, provider.code))}
              />
            ))}
          </div>
        ) : (
          <div role="group" aria-label="좋아하는 장르" className={`${styles.choices} ${styles.genreChoices}`}>
            {GENRES.map((genre) => (
              <ChoiceCard
                key={genre.id}
                label={genre.name}
                disabled={saving}
                selected={genres.includes(genre.id)}
                onToggle={() => setGenres((prev) => toggle(prev, genre.id))}
              />
            ))}
          </div>
        )}

        <div className={styles.actions}>
          {step === 1 ? (
            // 건너뛰기는 OTT를 고르지 않은 것으로 보고 장르 단계로 넘어간다(Figma 프로토타입 연결).
            // OTT는 빈 배열로 저장되고(API 설계 2-2), 장르까지 비운 채 완료하면 빈 설정으로 홈에 들어간다(AC-02).
            <Button
              variant="secondary"
              disabled={saving}
              onClick={() => {
                setProviders([]);
                setStep(2);
              }}
            >
              건너뛰기
            </Button>
          ) : (
            <Button variant="secondary" disabled={saving} onClick={() => setStep(1)}>
              이전
            </Button>
          )}
          {step === 1 ? (
            <Button disabled={saving} onClick={() => setStep(2)}>
              다음
              <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
                <path d="M3 10h14m-5-5 5 5-5 5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </Button>
          ) : (
            <Button disabled={saving} onClick={() => save(providers, genres)}>
              {saving ? "저장하는 중..." : "완료"}
            </Button>
          )}
        </div>
        {error && <p role="alert" className={styles.message}>{error}</p>}
      </section>
    </div>
  );
}
