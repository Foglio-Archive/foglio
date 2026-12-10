"""FGL-09-B-R3: per-feature model choice and per-family request fields (botocore Stubber, the
real Converse request schema, no AWS call)."""

import pytest
from botocore.stub import Stubber
from pydantic import ValidationError

from app.clients import bedrock
from app.core.config import Settings, settings
from app.services.tools import TOOL_CONFIG
from tests.conftest import ask, final, text_of
from tests.test_clients import stub  # noqa: F401  (fixture)

NOVA, LUNA = "global.amazon.nova-2-lite-v1:0", "global.openai.gpt-6-luna"
PRO = "apac.amazon.nova-pro-v1:0"
MESSAGES = [{"role": "user", "content": [{"text": "안녕"}]}]
OK = {
    "output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}},
    "stopReason": "end_turn",
    "metrics": {"latencyMs": 10},
    "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
}


@pytest.fixture
def models(monkeypatch):
    def use(base=NOVA, chat="", taste="", quiz="", effort="low"):
        for name, value in (("bedrock_model_id", base), ("bedrock_chat_model_id", chat),
                            ("bedrock_taste_model_id", taste), ("bedrock_quiz_model_id", quiz),
                            ("bedrock_reasoning_effort", effort)):  # fmt: skip
            monkeypatch.setattr(settings, name, value)

    return use


def expect(stub: Stubber, params: dict) -> None:  # noqa: F811
    stub.add_response("converse", OK, {"messages": MESSAGES, "system": [], **params})


def test_feature_models_fall_back_to_the_shared_one(models):
    models(base=NOVA, chat=LUNA)
    assert bedrock.model_for("chat") == LUNA
    assert bedrock.model_for("taste") == NOVA and bedrock.model_for("quiz") == NOVA
    models(base=LUNA, quiz=NOVA)
    assert [bedrock.model_for(f) for f in ("chat", "taste", "quiz")] == [LUNA, LUNA, NOVA]


def test_nova_requests_are_unchanged(stub, models):  # noqa: F811
    models(base=NOVA)
    expect(stub, {"modelId": NOVA, "toolConfig": TOOL_CONFIG,
                  "inferenceConfig": {"maxTokens": 1024, "temperature": 0.5}})  # fmt: skip
    bedrock.converse(MESSAGES, [], TOOL_CONFIG)
    stub.assert_no_pending_responses()


def test_luna_gets_reasoning_effort_and_no_temperature(stub, models):  # noqa: F811
    models(base=NOVA, chat=LUNA, effort="low")
    expect(stub, {"modelId": LUNA, "toolConfig": TOOL_CONFIG,
                  "inferenceConfig": {"maxTokens": 1024},
                  "additionalModelRequestFields": {"reasoning": {"effort": "low"}}})  # fmt: skip
    bedrock.converse(MESSAGES, [], TOOL_CONFIG)
    # taste/quiz style call: own settings, no tools, its own model
    models(base=LUNA, taste=NOVA)
    expect(stub, {"modelId": NOVA, "inferenceConfig": {"maxTokens": 2048, "temperature": 0.2}})
    bedrock.converse(MESSAGES, [], feature="taste", temperature=0.2, max_tokens=2048)
    stub.assert_no_pending_responses()


def test_rollback_to_nova_is_an_environment_change(stub, models):  # noqa: F811
    models(base=NOVA, chat="")  # BEDROCK_CHAT_MODEL_ID unset again
    expect(stub, {"modelId": NOVA, "toolConfig": TOOL_CONFIG,
                  "inferenceConfig": {"maxTokens": 1024, "temperature": 0.5}})  # fmt: skip
    bedrock.converse(MESSAGES, [], TOOL_CONFIG)
    stub.assert_no_pending_responses()


@pytest.mark.parametrize("model_id", [LUNA, "us.openai.gpt-6-luna", "openai.gpt-6-luna"])
def test_openai_ids_are_recognised(model_id):
    assert bedrock.is_openai(model_id) and not bedrock.is_openai(NOVA)


def test_reasoning_effort_values(monkeypatch):
    assert Settings(bedrock_reasoning_effort="").bedrock_reasoning_effort == "low"
    for value in ("none", "low", "medium"):
        assert Settings(bedrock_reasoning_effort=value).bedrock_reasoning_effort == value
    for value in ("high", "xhigh", "max", "LOW", "fast"):  # not allowed: cost and latency
        with pytest.raises(ValidationError):
            Settings(bedrock_reasoning_effort=value)


@pytest.mark.parametrize(
    "code", ["AccessDeniedException", "ThrottlingException", "ModelTimeoutException",
             "ValidationException", "ServiceUnavailableException"],
)  # fmt: skip
def test_model_errors_keep_only_the_code(stub, models, code):  # noqa: F811
    models(base=LUNA)
    stub.add_client_error("converse", code, "openai.gpt-6-luna is not available for this account")
    with pytest.raises(bedrock.BedrockError) as caught:
        bedrock.converse(MESSAGES, [], TOOL_CONFIG)
    assert str(caught.value) == code  # the message (model, account) is never kept


def test_a_denied_model_ends_the_chat_as_retryable(client, model):
    model.script = [bedrock.BedrockError("AccessDeniedException")]
    _, events = ask(client, "잔잔한 영화")
    assert events[-1] == ("error", {"code": "AI_UNAVAILABLE", "message": "잠시 후 다시 시도해 줘.",
                                    "retryable": True})  # fmt: skip
    assert "done" not in [name for name, _ in events]


def test_reasoning_text_around_the_json_is_ignored(client, model):
    model.script = [final('생각: 인사다.\n{"intent": "greeting"}\n끝.')]
    _, events = ask(client, "안녕")
    assert text_of(events).startswith("안녕, 영화 도우미 키노야")


def test_nova_pro_routing_and_fields(stub, models):  # noqa: F811  T-01, T-03, T-04, T-05
    models(base=NOVA, chat=PRO, taste=PRO, quiz=PRO)
    assert [bedrock.model_for(f) for f in ("chat", "taste", "quiz")] == [PRO] * 3
    assert not bedrock.is_openai(PRO)
    # Nova Pro (Nova v1): greedy decoding for tool use and room for the JSON (AWS Nova tool
    # troubleshooting); no reasoning/effort fields of any kind
    expect(stub, {"modelId": PRO, "toolConfig": TOOL_CONFIG,
                  "inferenceConfig": {"maxTokens": 2048, "temperature": 0},
                  "additionalModelRequestFields": {"inferenceConfig": {"topK": 1}}})  # fmt: skip
    bedrock.converse(MESSAGES, [], TOOL_CONFIG)
    stub.assert_no_pending_responses()


def test_rollback_from_nova_pro(stub, models):  # noqa: F811  T-02, T-06, T-07
    models(base=PRO, chat=NOVA, taste=NOVA, quiz=NOVA)  # rollback values, no code change
    assert [bedrock.model_for(f) for f in ("chat", "taste", "quiz")] == [NOVA] * 3
    models(base=NOVA)  # feature variables unset: the shared default
    expect(stub, {"modelId": NOVA, "toolConfig": TOOL_CONFIG,
                  "inferenceConfig": {"maxTokens": 1024, "temperature": 0.5}})  # fmt: skip
    bedrock.converse(MESSAGES, [], TOOL_CONFIG)
    stub.assert_no_pending_responses()


def test_nova_pro_thinking_text_never_breaks_the_json(client, model):  # T-08
    # Nova Pro (R3 live) writes <thinking>…</thinking> next to its output; braces in it must
    # not be read as the answer.
    model.script = [final('<thinking>장르는 {"x": 1} 같은 형식</thinking>\n{"intent": "greeting"}')]
    _, events = ask(client, "안녕")
    assert text_of(events).startswith("안녕, 영화 도우미 키노야")
    assert len(model.calls) == 1  # parsed as is: no repair turn


def test_tool_schemas_use_only_nova_supported_top_level_fields():
    for tool in TOOL_CONFIG["tools"]:
        schema = tool["toolSpec"]["inputSchema"]["json"]
        assert set(schema) <= {"type", "properties", "required"} and schema["type"] == "object"
