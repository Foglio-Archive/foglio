import { AuthSplitLayout } from "@/components/auth/AuthSplitLayout";
import { RegisterForm } from "@/components/auth/RegisterForm";

export const metadata = { title: "회원가입 | Foglio" };

export default function RegisterPage() {
  return (
    <AuthSplitLayout title="영화의 세계로." description="Foglio에 가입하세요.">
      <RegisterForm />
    </AuthSplitLayout>
  );
}
