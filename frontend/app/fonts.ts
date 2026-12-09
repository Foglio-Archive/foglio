import localFont from "next/font/local";

// 글꼴 파일을 저장소에 넣고 불러온다. next/font/google은 빌드할 때 외부에서 내려받아
// Docker와 CI 빌드가 네트워크에 기대게 되므로 쓰지 않는다. 라이선스는 같은 폴더의 OFL 문서를 따른다.
export const pretendard = localFont({
  src: "./fonts/PretendardVariable.woff2",
  weight: "45 920",
  display: "swap",
  variable: "--font-pretendard",
});

// 티켓의 영문, 숫자 전용 글꼴(Figma 명세 2.1.1). 한글은 Pretendard로 대체된다.
export const vt323 = localFont({
  src: "./fonts/VT323-Regular.ttf",
  weight: "400",
  display: "swap",
  variable: "--font-vt323",
});
