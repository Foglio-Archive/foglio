import { AuthSplitLayout } from "@/components/auth/AuthSplitLayout";
import { LoginForm } from "@/components/auth/LoginForm";

export const metadata = { title: "로그인 | Foglio" };

export default function LoginPage() {
  return (
    <AuthSplitLayout title="다시 만나요." description="나만의 영화 취향을 기록하세요.">
      <LoginForm />
    </AuthSplitLayout>
  );
}
