// 모든 서비스 화면 오른쪽 아래에 고정되는 키노 AI 버튼. WF-07 챗봇 패널은 FGL-09에서 연결한다.
export function KiLauncher() {
  return (
    <button
      type="button"
      aria-label="키노 AI 열기"
      title="키노 AI"
      className="fixed right-10 bottom-10 grid size-16 place-items-center rounded-full bg-accent text-lg font-bold text-paper shadow-lg hover:brightness-110"
    >
      KI
    </button>
  );
}
