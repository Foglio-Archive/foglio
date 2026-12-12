"use client";

import Image from "next/image";
import { useState } from "react";
import { useToast } from "@/components/ui/Toast";
import { setFavoriteArtist, tasteErrorMessage } from "@/lib/api/taste";
import styles from "./Taste.module.css";

// API의 모든 역할을 같은 이름으로 표시하고 알 수 없는 역할도 숨기지 않는다.
export function roleLabel(role: string) {
  return ({ director: "감독", actor: "배우", other: "기타" } as Record<string, string>)[role] ?? role;
}

// 역할 없음은 직업을 추측하지 않고 참여 작품이 없음을 알린다.
export function RoleBadges({ roles }: { roles: string[] }) {
  return <div className={styles.roles} aria-label="활동 역할">{roles.length ? roles.map((role) => <span key={role}>{roleLabel(role)}</span>) : <span>참여 작품 없음</span>}</div>;
}

// 프로필 누락과 이미지 로딩 실패에도 인물 이름을 식별할 수 있게 한다.
export function ArtistPortrait({ name, url, sizes }: { name: string; url: string | null; sizes: string }) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  return <div className={styles.portrait}>
    {url && failedUrl !== url ? <Image src={url} alt={`${name} 프로필`} fill sizes={sizes} onError={() => setFailedUrl(url)} /> : <div role="img" aria-label={`${name} 프로필 사진 없음`} className={styles.portraitFallback}><svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><circle cx="32" cy="22" r="12" /><path d="M10 58v-5a22 22 0 0 1 44 0v5" /></svg></div>}
  </div>;
}

// 변경 실패 시 기존 상태를 유지하고 중복 클릭을 막는다. labeled는 필모그래피 머리의 글자 있는 테두리 버튼.
export function FavoriteArtistButton({ id, name, favorite, labeled = false }: { id: number; name: string; favorite: boolean; labeled?: boolean }) {
  const [busy, setBusy] = useState(false);
  const show = useToast();
  async function toggle() {
    setBusy(true);
    try {
      await setFavoriteArtist(id, !favorite);
      show(favorite ? "좋아하는 아티스트에서 뺐어요." : "좋아하는 아티스트에 담았어요.");
    } catch (error) {
      show(tasteErrorMessage(error, "좋아하는 아티스트를 바꾸지 못했어요. 다시 시도해 주세요."), "error");
    } finally {
      setBusy(false);
    }
  }
  return <button type="button" className={labeled ? styles.favoriteLabeled : styles.favorite} aria-label={`${name} 좋아하는 아티스트 ${favorite ? "해제" : "등록"}`} aria-pressed={favorite} disabled={busy} onClick={toggle}>
    <svg viewBox="0 0 24 24" aria-hidden="true" fill={favorite ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.8"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z" /></svg>
    {labeled && <span aria-hidden="true">좋아하는 아티스트</span>}
    <span className="sr-only">{busy ? "변경 중" : favorite ? "좋아요 해제" : "좋아요 등록"}</span>
  </button>;
}
