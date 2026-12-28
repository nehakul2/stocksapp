"""ai.ask_chat forces the reply tool, so the API returns structured input, not hand-written JSON.
The anthropic package is replaced with a fake: no network calls."""
import ai


def test_ask_chat_forces_the_reply_tool(monkeypatch):
    import sys
    import types

    from chat import parse_reply

    seen = {}

    class FakeMessages:
        def create(self, **kwargs):
            seen.update(kwargs)
            block = types.SimpleNamespace(
                type="tool_use",
                input={"answer": 'Proposing "Bulk Buys" with COST.', "actions": [{"type": "create_list", "name": "Bulk Buys", "tickers": ["COST"]}]},
            )
            return types.SimpleNamespace(content=[block])

    class FakeClient:
        def __init__(self, api_key):
            self.messages = FakeMessages()

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=FakeClient))
    raw = ai.ask_chat("key", "system", [{"role": "user", "content": "hi"}])

    assert seen["tool_choice"] == {"type": "tool", "name": "reply"}
    assert seen["tools"][0]["name"] == "reply"
    answer, actions = parse_reply(raw)
    assert answer == 'Proposing "Bulk Buys" with COST.'
    assert actions == [{"type": "create_list", "name": "Bulk Buys", "tickers": ["COST"]}]


def test_ask_chat_falls_back_to_text_without_a_tool_call(monkeypatch):
    import sys
    import types

    class FakeMessages:
        def create(self, **kwargs):
            return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=" plain answer ")])

    class FakeClient:
        def __init__(self, api_key):
            self.messages = FakeMessages()

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=FakeClient))
    assert ai.ask_chat("key", "system", []) == "plain answer"
