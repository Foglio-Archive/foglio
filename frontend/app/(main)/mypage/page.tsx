import { redirect } from "next/navigation";

// 명세 3장: 독립 마이페이지 대시보드는 만들지 않고 아카이브로 보낸다.
export default function MypagePage() {
  redirect("/mypage/archive");
}
