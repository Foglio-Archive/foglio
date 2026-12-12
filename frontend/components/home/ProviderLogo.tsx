import Image from "next/image";

import { PROVIDERS, ottLogoSrc } from "@/lib/design/providers";
import type { ProviderCode } from "@/lib/types/auth";
import styles from "./Home.module.css";

const LOGOS = new Set<ProviderCode>(["netflix", "disney_plus", "wavve", "apple_tv", "watcha", "tving", "coupang_play"]);

// 원본 로고가 있는 구독은 로컬 이미지를 쓰고 나머지는 서비스 이름을 표시한다.
export function ProviderLogo({ code, label = false }: { code: ProviderCode; label?: boolean }) {
  const name = PROVIDERS.find((provider) => provider.code === code)?.name ?? code;
  return <>
    {LOGOS.has(code) ? <Image src={ottLogoSrc(code)} alt={label && code !== "apple_tv" ? "" : name} width={34} height={21} className={styles.logo} /> : <span>{code === "prime_video" ? "prime video" : name}</span>}
    {label && LOGOS.has(code) && code !== "apple_tv" && <span>{code === "prime_video" ? "prime video" : name}</span>}
  </>;
}
