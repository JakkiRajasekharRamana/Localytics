"""The advisor's chat loop on Gemini, with a fake client and the real google-genai types.

Skipped when google-genai is not installed; tests/test_advisor.py covers everything else.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from api import advisor, advisor_chat

gtypes = pytest.importorskip("google.genai.types")
HERE = Path(__file__).resolve().parent  # has no .env, so no real API key is ever loaded


# ---------- the same chat loop on Gemini, with a fake client (real google-genai types) ----------


class FakeGemini:
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.models = SimpleNamespace(generate_content=self.generate_content)

    def generate_content(self, model, contents, config):
        self.calls.append(dict(model=model, contents=list(contents), config=config))
        return self.script.pop(0)


def greply(*parts, finish="STOP"):
    return SimpleNamespace(candidates=[SimpleNamespace(content=gtypes.Content(role="model", parts=list(parts)), finish_reason=finish)], prompt_feedback=None)


def gtext(t):
    return greply(gtypes.Part(text=t))


def gcall(**args):
    return greply(gtypes.Part(function_call=gtypes.FunctionCall(name="search_homes", args=args)))


def gemini(script):
    fake = FakeGemini(script)
    return advisor_chat.Advisor(HERE, backend=advisor_chat.GeminiBackend(client=fake)), fake


def test_gemini_vague_message_gets_a_question_and_no_search():
    bot, fake = gemini([gtext("Rent or buy, how many bedrooms and which city?")])
    out = bot.chat("g1", "I want a nice place")
    assert out["search"] is None and "?" in out["reply"]
    cfg = fake.calls[0]["config"]
    assert cfg.tools[0].function_declarations[0].name == "search_homes"
    assert cfg.automatic_function_calling.disable is True and "Never invent" in cfg.system_instruction
    assert bot.status()["provider"] == "gemini"


def test_gemini_full_request_searches_and_feeds_the_result_back():
    bot, fake = gemini([gcall(mode="rent", city="both", bhk=[3.0], budget_max=60000.0), gtext("Top areas ...")])
    out = bot.chat("g2", "3 BHK rent in both cities under 60k")
    assert out["reply"] == "Top areas ..." and out["search"]["criteria"]["maxRent"] == 60000 and out["search"]["areas"][0]["ids"]
    sent = fake.calls[1]["contents"][-1]
    assert sent.role == "user" and sent.parts[0].function_response.name == "search_homes"
    assert "ids" not in sent.parts[0].function_response.response["result"]["areas"][0]


def test_gemini_incomplete_call_comes_back_as_an_error_to_ask_about():
    bot, fake = gemini([gcall(mode="rent", city="delhi"), gtext("How many bedrooms?")])
    out = bot.chat("g3", "rent in Delhi")
    assert "bhk" in fake.calls[1]["contents"][-1].parts[0].function_response.response["error"] and out["search"] is None


def test_gemini_blocked_reply_is_reported_and_history_restored():
    blocked = SimpleNamespace(candidates=[], prompt_feedback=SimpleNamespace(block_reason="SAFETY"))
    bot, _ = gemini([blocked])
    with pytest.raises(advisor_chat.ChatError) as e:
        bot.chat("g4", "hi")
    assert e.value.code == "refused" and bot.sessions["g4"]["messages"] == []


def test_gemini_history_keeps_the_model_content_unchanged():
    bot, fake = gemini([gtext("Which city?"), gtext("And your budget?")])
    bot.chat("g5", "2 BHK")
    bot.chat("g5", "Delhi")
    roles = [c.role for c in fake.calls[1]["contents"]]
    assert roles == ["user", "model", "user"]
    assert fake.calls[1]["contents"][1] is bot.sessions["g5"]["messages"][1]


def gemini_errors():
    return pytest.importorskip("google.genai.errors")


class Flaky(FakeGemini):
    """Fails per model with the given error code (a list is consumed one call at a time), else answers."""

    def __init__(self, script, fails):
        super().__init__(script)
        self.fails, self.tried = fails, []
        self.models.list = lambda: [SimpleNamespace(name=n, supported_actions=["generateContent"]) for n in
                                    ("models/gemini-2.5-flash-lite", "models/gemini-3.1-flash", "models/gemini-3.5-flash-preview", "models/gemini-3.2-flash", "models/gemini-3.5-pro", "models/gemini-3.4-flash-image", "models/gemini-3.3-flash-lite")]

    def generate_content(self, model, contents, config):
        self.tried.append(model)
        codes = self.fails.get(model)
        if codes:
            code = codes.pop(0) if isinstance(codes, list) else codes
            raise gemini_errors().APIError(code, {"error": {"message": "x", "code": code}})
        return super().generate_content(model, contents, config)


def flaky_bot(fails, reply="Hello, what do you need?"):
    fake = Flaky([gtext(reply)], fails)
    bot = advisor_chat.Advisor(HERE, backend=advisor_chat.GeminiBackend(client=fake))
    bot.backend.model_name = "gemini-2.5-flash"
    return bot, fake


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(advisor_chat.time, "sleep", lambda s: None)


def test_gemini_model_is_found_when_the_default_is_gone():
    bot, fake = flaky_bot({"gemini-2.5-flash": 404})
    assert bot.chat("g6", "hi")["reply"].startswith("Hello") and fake.tried == ["gemini-2.5-flash", "gemini-3.2-flash"] and bot.status()["model"] == "gemini-3.2-flash"


def test_gemini_overload_is_retried_once_on_the_same_model():
    bot, fake = flaky_bot({"gemini-2.5-flash": [503]})
    assert bot.chat("g7", "hi")["reply"] and fake.tried == ["gemini-2.5-flash", "gemini-2.5-flash"]


def test_gemini_persistent_overload_moves_to_the_next_model_newest_then_a_lite_one():
    bot, fake = flaky_bot({"gemini-2.5-flash": 503, "gemini-3.2-flash": 503})
    assert bot.chat("g8", "hi")["reply"] and fake.tried == ["gemini-2.5-flash", "gemini-2.5-flash", "gemini-3.2-flash", "gemini-3.2-flash", "gemini-3.3-flash-lite"]


def test_gemini_slow_overload_is_not_retried_on_the_same_model(monkeypatch):
    ticks = iter(range(0, 1000, 6))  # each call "takes" 6 s of the clock
    monkeypatch.setattr(advisor_chat.time, "monotonic", lambda: next(ticks))
    bot, fake = flaky_bot({"gemini-2.5-flash": 503})
    assert bot.chat("g12", "hi")["reply"] and fake.tried == ["gemini-2.5-flash", "gemini-3.2-flash"]


def test_gemini_gives_up_when_the_time_budget_is_spent(monkeypatch):
    ticks = iter(range(0, 1000, 12))
    monkeypatch.setattr(advisor_chat.time, "monotonic", lambda: next(ticks))
    bot, fake = flaky_bot({m: 503 for m in ("gemini-2.5-flash", "gemini-3.2-flash", "gemini-3.3-flash-lite", "gemini-3.1-flash")})
    with pytest.raises(advisor_chat.ChatError) as e:
        bot.chat("g13", "hi")
    assert e.value.code == "busy" and len(set(fake.tried)) < advisor_chat.MAX_MODELS


def test_gemini_all_models_overloaded_says_busy_and_keeps_the_chat_mode():
    bot, fake = flaky_bot({m: 503 for m in ("gemini-2.5-flash", "gemini-3.2-flash", "gemini-3.1-flash", "gemini-3.3-flash-lite")})
    with pytest.raises(advisor_chat.ChatError) as e:
        bot.chat("g9", "hi")
    assert e.value.code == "busy" and "high demand" in e.value.message and len(set(fake.tried)) == advisor_chat.MAX_MODELS


def test_gemini_quota_on_every_model_says_so():
    bot, _ = flaky_bot({m: 429 for m in ("gemini-2.5-flash", "gemini-3.2-flash", "gemini-3.1-flash", "gemini-3.3-flash-lite")})
    with pytest.raises(advisor_chat.ChatError) as e:
        bot.chat("g10", "hi")
    assert e.value.code == "busy" and "quota" in e.value.message


def test_gemini_bad_key_is_not_retried():
    bot, fake = flaky_bot({"gemini-2.5-flash": 403})
    with pytest.raises(advisor_chat.ChatError) as e:
        bot.chat("g11", "hi")
    assert e.value.code == "no_key" and fake.tried == ["gemini-2.5-flash"]


def test_one_city_with_no_match_near_the_workplace_is_explained():
    result = advisor.search(dict(mode="rent", bhk=[3], city="both", budget_max=60000, workplace="Golf Course Road", max_commute_km=8))
    assert any("No Delhi building matches within 8 km of Golf Course Road" in w for w in result["warnings"])
