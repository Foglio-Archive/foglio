// 로그인, 회원가입, 초기 설정 화면. 명세 4.1에 따라 서비스 헤더와 키노 버튼을 보여 주지 않는다.
// 화면마다 배치가 달라(좌우 분할, 가운데 카드) 정렬은 각 화면이 맡는다.
export default function AuthLayout({ children }: LayoutProps<"/">) {
  return <main className="flex flex-1 flex-col">{children}</main>;
}
