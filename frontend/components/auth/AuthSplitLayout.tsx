import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import styles from "./AuthScreens.module.css";

// WF-01, WF-02 공통 틀. 왼쪽은 잡지 표지 같은 키 비주얼, 오른쪽은 폼이다.
// 좁은 화면에서는 키 비주얼을 숨기고 폼만 보여 준다.
export function AuthSplitLayout({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <div className={styles.split}>
      <section className={styles.hero}>
        <Image
          src="/images/auth-hero.jpg"
          alt=""
          fill
          sizes="(min-width: 1024px) 46vw, 0px"
          loading="eager"
          className="object-cover"
        />
        {/* Figma "Cinema hero / contrast overlay": #20242A, 불투명도 18% */}
        <div aria-hidden="true" className={styles.heroOverlay} />
        <Link href="/" className={styles.heroLogo} aria-label="Foglio 홈">
          <Image src="/brand/foglio-logo-white.png" alt="Foglio" width={170} height={78} loading="eager" />
        </Link>
        <p className={styles.heroTitle}>
          THE CINEMA
          <br />
          EDIT.
        </p>
      </section>

      <section className={styles.panel}>
        <div className={styles.content}>
          <Link href="/" className={styles.mobileLogo} aria-label="Foglio 홈">
            <Image src="/brand/foglio-logo.png" alt="Foglio" width={132} height={60} loading="eager" />
          </Link>
          <h1 className={styles.title}>{title}</h1>
          <p className={styles.description}>{description}</p>
          <div className={styles.formSlot}>{children}</div>
        </div>
      </section>
    </div>
  );
}
