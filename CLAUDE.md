# Claude Code 작업 규칙

@AGENTS.md

위 `AGENTS.md`의 규칙을 모두 따른다. 추가로:

- 작업 시작 전 현재 브랜치와 `git status`를 확인하고, 사용자 변경사항을 덮어쓰거나 삭제하지 않는다.
- 원격 push, PR 생성, `main` 병합은 사용자 확인 후에만 한다.
- Frontend는 Next.js 16 계열이다. API 사용 전 `frontend/node_modules/next/dist/docs/`의 문서를 확인한다 (`frontend/AGENTS.md` 참고).
- 검증 명령은 실제로 실행하고, 결과를 추측하지 않는다.
