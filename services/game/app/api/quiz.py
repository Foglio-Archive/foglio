from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Request, Response

from app.core.origin import same_origin
from app.quiz import QuizService
from app.schemas import Answer, AnswerFeedback, CreateSession, QuizResult, QuizSession, User

router = APIRouter(prefix="/game/quiz/sessions", tags=["quiz"])


def service(request: Request) -> QuizService:
    # 앱별 저장소를 사용해 테스트와 실행 인스턴스를 격리한다.
    return request.app.state.quiz


Service = Annotated[QuizService, Depends(service)]


async def authenticated(game: Service, foglio_session: Annotated[str | None, Cookie()] = None):
    # 네 경로가 같은 인증 절차를 거치도록 한 곳에 모은다.
    return await game.authenticate(foglio_session)


Authenticated = Annotated[User, Depends(authenticated)]


@router.post("", status_code=201, dependencies=[Depends(same_origin)], response_model=QuizSession)
async def create(
    body: CreateSession,
    user: Authenticated,
    game: Service,
    foglio_session: Annotated[str | None, Cookie()] = None,
):
    # 공개 모델만 직렬화해 정답과 내부 근거 유출을 막는다. 쿠키는 watched 모드에서만 Web에 넘긴다.
    return await game.create(user, body, foglio_session)


@router.post(
    "/{session_id}/answers", dependencies=[Depends(same_origin)], response_model=AnswerFeedback
)
async def answer(session_id: UUID, body: Answer, user: Authenticated, game: Service):
    # 제출한 한 문제의 채점 결과만 공개한다.
    return game.answer(user, session_id, body)


@router.get("/{session_id}/result", response_model=QuizResult)
async def result(session_id: UUID, user: Authenticated, game: Service):
    # 완료 여부와 소유권 확인을 서비스에 위임한다.
    return game.result(user, session_id)


@router.delete("/{session_id}", status_code=204, dependencies=[Depends(same_origin)])
async def delete(session_id: UUID, user: Authenticated, game: Service):
    # 삭제 성공 응답에는 JSON null도 넣지 않는다.
    game.delete(user, session_id)
    return Response(status_code=204)
