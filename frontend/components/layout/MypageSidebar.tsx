"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";

import styles from "@/components/archive/Archive.module.css";
import { useCurrentUser } from "@/components/layout/useCurrentUser";
import { avatarSrc } from "@/lib/design/avatars";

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
  const user = useCurrentUser();

  return (
    <aside className={styles.sidebar}>
      {/* 사용자 정보를 받기 전에는 다른 사진이 잠깐 보이지 않게 빈 원만 둔다. */}
      <div className={styles.profile}>
        {user ? (
          <Image src={avatarSrc(user.avatar_id)} width={123} height={123} alt="" className={styles.profilePhoto} />
        ) : (
          <span aria-hidden="true" className={`${styles.profilePhoto} bg-line`} />
        )}
        <p className={styles.nickname}>{user?.nickname ??"\u00a0"}</p>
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
