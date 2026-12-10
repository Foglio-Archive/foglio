from app.main import app


def test_debug_is_off():
    # 개발 환경이어도 traceback 페이지를 응답으로 내보내지 않는다.
    assert app.debug is False
