"""Keep quoted examples visible, even when the agent is working on another agent."""

import json

import pytest

from drexcules.llm import repair
from drexcules.llm.base import ProviderRequest, ToolSpec
from drexcules.llm.openai_compat import OpenAICompatProvider, _Reply
from drexcules.llm.profile import Compat
from drexcules.llm.registry import resolve_endpoint

EXAMPLE = '<tool_call>{"name":"look","arguments":{"what":"hello"}}</tool_call>'
XML = "<tool_call><function=look><parameter=what>one</parameter></function></tool_call>"


def finish(text, *, reason="stop", recover=None, offered=True, choice="auto"):
    provider = OpenAICompatProvider(resolve_endpoint("openrouter/model", {"OPENROUTER_API_KEY": "k"}))
    request = ProviderRequest(
        model="model",
        messages=[],
        tools=[ToolSpec(name="look", description="Read", parameters={})] if offered else [],
        max_output_tokens=100,
        compat=Compat(text_tool_calls=recover, extra_body={"tool_choice": choice}),
    )
    return provider._finish(_Reply(text=[text], finish=reason), request, 1)


@pytest.mark.parametrize(
    "example",
    [
        "`extract_text_tool_calls` pulls `<tool_call>…</tool_call>` blocks out of the reply.",
        f"Use `{EXAMPLE}`.",
        f"Example:\n{XML}",
        f"```xml\n{EXAMPLE}\n```",
        f"{EXAMPLE}\nNotice the quoted arguments.",
        EXAMPLE + "<tool_call>incomplete",
        "<tool_call>" + XML + "</tool_call>",
        "<tool_call>" + " " * 30000,
    ],
)
def test_examples_and_partial_envelopes_stay_in_text(example):
    assert repair.extract_text_tool_calls(example) == (example, [])
    msg = finish(example, recover=True)
    assert msg.text == example.rstrip() and not msg.tool_calls and not msg.invalid_tool_calls


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"recover": False, "reason": "tool_calls"},
        {"recover": True, "offered": False},
        {"recover": True, "choice": "none"},
        {"recover": True, "reason": "length"},
    ],
)
def test_a_text_answer_cannot_invoke_a_tool(options):
    msg = finish(EXAMPLE, **options)
    assert msg.text == EXAMPLE and not msg.tool_calls and not msg.invalid_tool_calls


@pytest.mark.parametrize("options", [{"reason": "tool_calls"}, {"recover": True}])
def test_small_model_can_explicitly_use_the_fallback(options):
    msg = finish(f"  {EXAMPLE}\n{XML}\n", **options)
    assert msg.text == "" and msg.stop == "tool_calls"
    assert [(c.name, c.arguments) for c in msg.tool_calls] == [("look", {"what": "hello"}), ("look", {"what": "one"})]


def test_valid_arguments_skip_repair(monkeypatch):
    def unexpected(_):
        raise AssertionError("well-formed JSON should not be rewritten")

    monkeypatch.setattr(repair, "_fix_outside_strings", unexpected)
    args = {"content": "x," * 30000, "path": "src/project.py"}
    assert repair.parse_arguments(json.dumps(args)) == (args, None)


@pytest.mark.parametrize("raw", ['{"ok":True,"n":None,"s":"None",}', '```json\n{"ok":true,"n":null,"s":"None"}\n```'])
def test_native_argument_repair_retains_string_literals(raw):
    assert repair.parse_arguments(raw) == ({"ok": True, "n": None, "s": "None"}, None)


def test_argument_nesting_limit_is_independent_of_the_decoder_and_string_contents():
    value = '{"a":' + "[" * 63 + '"][[["' + "]" * 63 + "}"
    assert repair.parse_arguments(value) == (json.loads(value), None)
    too_deep = '{"extra":' + value + "}"
    for raw in (too_deep, json.dumps(too_deep), too_deep[:-1] + ",}"):
        args, error = repair.parse_arguments(raw)
        assert args is None and "nesting" in error
    source = "[" * 10000 + "]" * 10000
    assert repair.parse_arguments(json.dumps({"source": source})) == ({"source": source}, None)


def test_extremely_deep_arguments_are_invalid():
    raw = '{"a":' + "[" * 10000 + "]" * 10000 + "}"
    args, error = repair.parse_arguments(raw)
    assert args is None and error
