"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type KeyboardEvent } from "react";

import { USER_UPDATED_EVENT } from "@/components/layout/useCurrentUser";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { getMe, logout } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/errors";
import { getSettings, saveSettings, type SettingsDraft } from "@/lib/api/settings";
import { AVATARS, avatarSrc } from "@/lib/design/avatars";
import { GENRES } from "@/lib/design/genres";
import { PROVIDERS, ottLogoSrc } from "@/lib/design/providers";
import type { ProviderCode, User } from "@/lib/types/auth";
import styles from "./Settings.module.css";

// 가입일은 KST 달력 날짜로 보여 준다(노션 03 1장 날짜 규칙).
function formatJoined(createdAt: string): string {
  const parts = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(createdAt));
  const pick = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${pick("year")}.${pick("month")}.${pick("day")}`;
}

// 선택 순서와 관계없이 같은 집합이면 변경 없음으로 본다.
function sameSet<T>(a: readonly T[], b: readonly T[]): boolean {
  return a.length === b.length && a.every((item) => b.includes(item));
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

type Loaded = { user: User; saved: SettingsDraft };
type Leave = { kind: "logout" } | { kind: "navigate"; href: string } | null;

// WF-09 개인 설정(Figma 5:890). 모든 항목을 초안으로 들고 있다가 "변경사항 저장" 한 번으로 저장한다(A안).
export function SettingsView() {
  const router = useRouter();
  const show = useToast();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [draft, setDraft] = useState<SettingsDraft | null>(null);
  const [nicknameError, setNicknameError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [leave, setLeave] = useState<Leave>(null);
  const [confirmLogout, setConfirmLogout] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [pickingAvatar, setPickingAvatar] = useState(false);

  // 사용자 정보와 설정을 함께 불러와 화면 상태에 넣는다. 401은 로그인, 온보딩 미완료는 초기 설정으로 보낸다.
  const load = useCallback((signal?: AbortSignal) => {
    Promise.all([getMe(signal), getSettings(signal)])
      .then(([user, settings]) => {
        const saved: SettingsDraft = {
          nickname: user.nickname,
          avatar_id: user.avatar_id,
          provider_codes: settings.provider_codes,
          genre_ids: settings.genre_ids,
        };
        setLoaded({ user, saved });
        setDraft(saved);
      })
      .catch((error) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (error instanceof ApiError && error.status === 401) return router.replace("/login");
        if (error instanceof ApiError && error.code === "ONBOARDING_REQUIRED") return router.replace("/onboarding");
        setLoadError(true);
      });
  }, [router]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const dirty = Boolean(
    loaded &&
      draft &&
      (draft.nickname.trim() !== loaded.saved.nickname ||
        draft.avatar_id !== loaded.saved.avatar_id ||
        !sameSet(draft.provider_codes, loaded.saved.provider_codes) ||
        !sameSet(draft.genre_ids, loaded.saved.genre_ids)),
  );

  // 저장하지 않은 변경이 있으면 새로고침, 탭 닫기와 화면 안 링크 이동 전에 확인한다(명세 Unsaved Confirm).
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => event.preventDefault();
    const onClick = (event: MouseEvent) => {
      const anchor = (event.target as Element | null)?.closest?.("a[href]");
      if (!(anchor instanceof HTMLAnchorElement) || anchor.target === "_blank") return;
      const url = new URL(anchor.href);
      if (url.origin !== location.origin || url.pathname === location.pathname) return;
      event.preventDefault();
      event.stopPropagation();
      setLeave({ kind: "navigate", href: url.pathname + url.search });
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    document.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("beforeunload", onBeforeUnload);
      document.removeEventListener("click", onClick, true);
    };
  }, [dirty]);

  function update(patch: Partial<SettingsDraft>) {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
  }

  // 라디오 그룹 방향키: 4열 격자 안에서 포커스만 옮기고, 고르기는 Enter·Space·클릭으로 한다(고르면 창이 닫히므로).
  function moveAvatarFocus(event: KeyboardEvent<HTMLDivElement>) {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -4, ArrowDown: 4 }[event.key];
    if (!step) return;
    event.preventDefault();
    const options = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("[role=radio]")];
    const index = options.indexOf(document.activeElement as HTMLButtonElement);
    options[(index + step + options.length) % options.length]?.focus();
  }

  async function onSave() {
    if (!draft || !dirty || saving) return;
    const nickname = draft.nickname.trim();
    if (nickname.length < 2 || nickname.length > 20) {
      setNicknameError("닉네임은 2~20자로 입력해 주세요.");
      return;
    }
    setNicknameError(null);
    setSaving(true);
    try {
      const result = await saveSettings({ ...draft, nickname });
      const saved: SettingsDraft = {
        nickname: result.user.nickname,
        avatar_id: result.user.avatar_id,
        provider_codes: result.settings.provider_codes,
        genre_ids: result.settings.genre_ids,
      };
      setLoaded({ user: result.user, saved });
      setDraft(saved);
      window.dispatchEvent(new CustomEvent(USER_UPDATED_EVENT, { detail: result.user }));
      show("변경사항을 저장했어요.");
    } catch (error) {
      // 실패해도 초안은 그대로 둔다.
      if (error instanceof ApiError && error.status === 401) return router.replace("/login");
      if (error instanceof ApiError && error.fields.nickname) setNicknameError(error.fields.nickname);
      show("저장하지 못했어요. 다시 시도해 주세요.", "error");
    } finally {
      setSaving(false);
    }
  }

  // 로그아웃: 세션 종료 후 로그인으로 보낸다. 서버가 실패해도 쿠키는 만료 처리되므로 로그인 화면으로 간다.
  async function onLogout() {
    setLoggingOut(true);
    try {
      await logout();
    } catch {
      // 네트워크 실패만 남는다. 로그인 화면에서 다시 확인하게 한다.
    }
    router.replace("/login");
    router.refresh();
  }

  if (loadError) {
    return (
      <section className={styles.settings}>
        <h1 className={styles.title}>개인 설정</h1>
        <p role="alert" className={styles.lead}>정보를 불러오지 못했어요. 기존 입력 및 데이터는 유지합니다.</p>
        <Button variant="secondary" className={styles.retry} onClick={() => { setLoadError(false); load(); }}>다시 시도</Button>
      </section>
    );
  }

  if (!loaded || !draft) {
    return (
      <section className={styles.settings} aria-busy="true">
        <h1 className={styles.title}>개인 설정</h1>
        <p className={styles.lead}>불러오는 중…</p>
      </section>
    );
  }

  return (
    <section className={styles.settings} aria-busy={saving}>
      <h1 className={styles.title}>개인 설정</h1>
      <p className={styles.lead}>나의 프로필과 영화 취향을 관리합니다.</p>

      <h2 className={styles.sectionTitle}>프로필</h2>
      <div className={styles.avatarRow}>
        <Image src={avatarSrc(draft.avatar_id)} alt="프로필 이미지" width={101} height={101} className={styles.avatar} />
        <button type="button" className={styles.avatarButton} disabled={saving} onClick={() => setPickingAvatar(true)}>
          프로필 이미지 변경
        </button>
      </div>

      {/* 고르면 미리보기만 바꾸고 닫는다. 실제 저장은 "변경사항 저장"으로 한다. */}
      <Modal open={pickingAvatar} title="프로필 이미지 선택" onClose={() => setPickingAvatar(false)}>
        <div role="radiogroup" aria-label="프로필 이미지" className={styles.avatarGrid} onKeyDown={moveAvatarFocus}>
          {AVATARS.map((avatar) => {
            const checked = avatar.id === draft.avatar_id;
            return (
              <button
                key={avatar.id}
                type="button"
                role="radio"
                aria-checked={checked}
                aria-label={avatar.name}
                tabIndex={checked ? 0 : -1}
                className={styles.avatarOption}
                onClick={() => {
                  update({ avatar_id: avatar.id });
                  setPickingAvatar(false);
                }}
              >
                <Image src={avatarSrc(avatar.id)} alt="" width={96} height={96} />
                {checked && (
                  <svg className={styles.avatarCheck} viewBox="0 0 24 24" aria-hidden="true">
                    <path d="m6 12.5 4 4 8-9" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </button>
            );
          })}
        </div>
      </Modal>

      <div className={styles.fields}>
        <label className={styles.field}>
          <span className={styles.label}>닉네임</span>
          <input
            className={styles.input}
            value={draft.nickname}
            maxLength={20}
            autoComplete="nickname"
            disabled={saving}
            aria-invalid={nicknameError ? true : undefined}
            onChange={(event) => update({ nickname: event.target.value })}
          />
          {nicknameError && <span role="alert" className={styles.error}>{nicknameError}</span>}
        </label>
        <label className={`${styles.field} ${styles.emailField}`}>
          <span className={styles.label}>이메일 (읽기 전용)</span>
          <input className={styles.input} value={loaded.user.email} readOnly />
        </label>
      </div>
      <p className={styles.joined}>가입일&nbsp;&nbsp;{formatJoined(loaded.user.created_at)}</p>

      <h2 className={`${styles.sectionTitle} ${styles.ottTitle}`}>내 OTT</h2>
      <div role="group" aria-label="구독 중인 OTT" className={styles.ottGrid}>
        {PROVIDERS.map((provider) => {
          const selected = draft.provider_codes.includes(provider.code);
          // 자체 표기가 있는 두 로고는 이름을 따로 붙이지 않는다(초기 설정과 같은 자산).
          const wordmark = provider.code === "apple_tv" || provider.code === "prime_video";
          return (
            <button
              key={provider.code}
              type="button"
              aria-pressed={selected}
              aria-label={provider.name}
              disabled={saving}
              data-code={provider.code}
              className={styles.ottChip}
              onClick={() => update({ provider_codes: toggle<ProviderCode>(draft.provider_codes, provider.code) })}
            >
              <Image src={ottLogoSrc(provider.code)} alt="" width={34} height={21} unoptimized className={styles.ottLogo} />
              {!wordmark && <span>{provider.name}</span>}
            </button>
          );
        })}
      </div>

      <h2 className={`${styles.sectionTitle} ${styles.genreTitle}`}>선호 장르</h2>
      <div role="group" aria-label="선호 장르" className={styles.genreGrid}>
        {GENRES.map((genre) => (
          <button
            key={genre.id}
            type="button"
            aria-pressed={draft.genre_ids.includes(genre.id)}
            disabled={saving}
            className={styles.genreChip}
            onClick={() => update({ genre_ids: toggle(draft.genre_ids, genre.id) })}
          >
            {genre.name}
          </button>
        ))}
      </div>

      <div className={styles.actions}>
        <button type="button" className={styles.logout} disabled={saving || loggingOut} onClick={() => (dirty ? setLeave({ kind: "logout" }) : setConfirmLogout(true))}>
          로그아웃
        </button>
        <button type="button" className={styles.save} disabled={!dirty || saving} onClick={() => void onSave()}>
          {saving ? "저장하는 중..." : "변경사항 저장"}
        </button>
      </div>

      <Modal
        open={leave !== null}
        title="저장하지 않은 변경"
        onClose={() => setLeave(null)}
        actions={
          <>
            <Button variant="secondary" onClick={() => setLeave(null)}>취소</Button>
            <Button
              onClick={() => {
                const target = leave;
                setLeave(null);
                if (target?.kind === "logout") void onLogout();
                else if (target?.kind === "navigate") {
                  // 확인한 이동이므로 가드를 풀고 이동한다.
                  setDraft(loaded.saved);
                  router.push(target.href);
                }
              }}
            >
              {leave?.kind === "logout" ? "로그아웃" : "나가기"}
            </Button>
          </>
        }
      >
        <p>변경사항이 저장되지 않았습니다. {leave?.kind === "logout" ? "로그아웃하시겠어요?" : "이동하시겠어요?"}</p>
      </Modal>

      <Modal
        open={confirmLogout}
        title="로그아웃"
        busy={loggingOut}
        onClose={() => setConfirmLogout(false)}
        actions={
          <>
            <Button variant="secondary" disabled={loggingOut} onClick={() => setConfirmLogout(false)}>취소</Button>
            <Button disabled={loggingOut} onClick={() => void onLogout()}>{loggingOut ? "로그아웃 중..." : "로그아웃"}</Button>
          </>
        }
      >
        <p>로그아웃하시겠어요?</p>
      </Modal>
    </section>
  );
}
