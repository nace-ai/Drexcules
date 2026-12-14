"""The actual decision transport, with no network or credentials."""

import json
import tomllib
from pathlib import Path

import httpx
from pydantic import SecretStr

from callosum.system1.protocol import MAX_QUESTIONS_PER_CALL, DecisionsApiBackend, NoulQuestion


async def test_every_batch_and_retry_identifies_the_installed_harness():
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]
    expected = f"{project['name']}/{project['version']}"
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        questions = json.loads(request.content)["questions"]
        return httpx.Response(200, json={"answers": {k: {"type": "noul", "noul": 0.9} for k in questions}})

    backend = DecisionsApiBackend(
        "https://console.nace.ai/v1", SecretStr("fake"), ["drex-latest"], transport=httpx.MockTransport(reply)
    )
    questions = {str(i): NoulQuestion(instructions="Relevant?") for i in range(MAX_QUESTIONS_PER_CALL + 1)}
    result = await backend.decide("test", questions)
    assert result.answers.keys() == questions.keys()
    assert len(requests) == 3
    for request in requests:
        assert request.headers["X-Nace-Client"] == request.headers["User-Agent"] == expected
        assert len(expected) <= 64
