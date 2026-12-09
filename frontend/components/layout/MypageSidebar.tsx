"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import styles from "@/components/archive/Archive.module.css";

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

  return (
    <aside className={styles.sidebar}>
      {/* 프로필 사진과 닉네임은 /api/me 연동 PR에서 실제 값으로 바꾼다. */}
      <div className={styles.profile}>
        <Image src="/archive/profile.png" width={123} height={123} alt="" className={styles.profilePhoto} />
        <p className={styles.nickname}>영화기록자</p>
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
                  <Image src={`/archive/${item.icon}.svg`} width={31} height={31} alt="" />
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
