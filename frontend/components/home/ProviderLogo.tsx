import Image from "next/image";

import { PROVIDERS, ottLogoSrc } from "@/lib/design/providers";
import type { ProviderCode } from "@/lib/types/auth";
import styles from "./Home.module.css";

// 애플 TV·프라임 비디오 로고는 이름이 들어간 워드마크라 이름을 따로 붙이지 않는다.
const WORDMARKS = new Set<ProviderCode>(["apple_tv", "prime_video"]);

// 원본 로고가 있는 구독은 로컬 이미지를 쓰고 나머지는 서비스 이름을 표시한다.
export function ProviderLogo({ code, label = false }: { code: ProviderCode; label?: boolean }) {
  const name = PROVIDERS.find((provider) => provider.code === code)?.name ?? code;
  return <>
    <Image src={ottLogoSrc(code)} alt={label && !WORDMARKS.has(code) ? "" : name} width={34} height={21} className={styles.logo} />
    {label && !WORDMARKS.has(code) && <span>{name}</span>}
  </>;
}
