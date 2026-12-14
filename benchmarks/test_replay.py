import asyncio
import unittest

from replay_context import outputs, prefix, replay


def transcript():
    yield {"type": "user", "text": "Check the answer."}
    yield {"type": "tool_done", "id": "own", "content": "harness output"}
    for i in range(8):
        call = {"id": str(i), "name": "bash", "arguments": {"command": str(i)}}
        yield {
            "type": "s2_done",
            "calls": [call],
            "text": "checking",
            "usage": {"input_tokens": 79_999, "output_tokens": 11},
        }
        yield {"type": "tool_done", "id": str(i), "ok": True, "content": "line\n" * (800 if i == 0 else 10)}
    yield {"type": "forget", "prompt_tokens": 80_010}
    yield {"type": "user", "text": "Later instruction"}


class TestReplay(unittest.TestCase):
    def test_first_prefix_only(self):
        data = prefix(transcript())
        request, thread, size = data
        self.assertEqual(request, "Check the answer.")
        self.assertEqual((size, len(outputs(thread))), (80010, 8))

        class Unavailable:
            async def ask(self, state, questions):
                from callosum.system1.protocol import Answers

                return Answers(answers={})

        stats = asyncio.run(replay(data, Unavailable()))
        self.assertEqual((stats["chars"], stats["at_limit"]), (4350, 1))
        self.assertEqual((stats["judged"], stats["unanswered"], stats["saved"]), (1, 1, 0))

    def test_reject_missing_or_different_generation(self):
        events = list(transcript())
        self.assertIsNone(prefix(events[:-2]))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            prefix(events[:-3] + events[-2:])
        events[-2]["prompt_tokens"] -= 1
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            prefix(events)
