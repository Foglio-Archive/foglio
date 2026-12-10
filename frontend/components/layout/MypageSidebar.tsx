"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import styles from "@/components/archive/Archive.module.css";
import { getMe } from "@/lib/api/auth";

// 개인 설정에서 닉네임을 저장하면 이 이벤트로 사이드바 표시를 바로 바꾼다.
export const USER_UPDATED_EVENT = "foglio:user-updated";

// Figma 명세 4.2 메뉴 순서. 티켓 컬렉션(/mypage/archive/collection)도 나의 아카이브를 활성으로 둔다.
const MENU = [
  { label: "나의 아카이브", href: "/mypage/archive", icon: "ticket" },
  { label: "취향 리포트", href: "/mypage/report", icon: "report" },
  { label: "좋아하는 아티스트", href: "/mypage/artists", icon: "artists" },
  { label: "보고 싶은 목록", href: "/mypage/watchlist", icon: "bookmark" },
  { label: "개인 설정", href: "/mypage/settings", icon: "settings" },
];

export function MypageSidebar() {
  const pathname = usePathname();
  const [nickname, setNickname] = useState<string | null>(null);

  // 로그인 사용자의 닉네임을 /api/me에서 읽는다. 실패하면 이름 자리를 비워 둔다(가짜 이름을 보이지 않게).
  useEffect(() => {
    const controller = new AbortController();
    getMe(controller.signal)
      .then((user) => setNickname(user.nickname))
      .catch(() => undefined);
    const onUpdated = (event: Event) => setNickname((event as CustomEvent<string>).detail);
    window.addEventListener(USER_UPDATED_EVENT, onUpdated);
    return () => {
      controller.abort();
      window.removeEventListener(USER_UPDATED_EVENT, onUpdated);
    };
  }, []);

  return (
    <aside className={styles.sidebar}>
      {/* 프로필 사진은 8종 기본 이미지가 준비되면 avatar_id로 바꾼다. */}
      <div className={styles.profile}>
        <Image src="/archive/profile.png" width={123} height={123} alt="" className={styles.profilePhoto} />
        <p className={styles.nickname}>{nickname ?? "\u00a0"}</p>
        <p className={styles.profileSubtitle}>나의 OTT 취향 지도</p>
      </div>
      <nav aria-label="마이페이지 메뉴">
        <ul className={styles.menu}>
          {MENU.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                >
                  <span aria-hidden="true" className={styles.menuIcon} style={{ maskImage: `url(/archive/${item.icon}.svg)` }} />
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </aside>
  );
}
