# The benchmark behind the README's results

Two comparisons of Drexcules with [pi](https://github.com/earendil-works/pi), each agent on the same generator,
reasoning effort and route. To run them yourself, follow [AGENTS.md](AGENTS.md): it is written for a coding agent
and works for a person too.

| Panel | Tasks | Attempts in the reference run |
|---|---|---|
| **Everyday coding** | 14 tasks in [tasks.toml](tasks.toml): fixes, a rename, a new flag, tests to write, code questions, a hanging test, a server to start, and three tasks where the user writes during the run | 3 per task, agent and generator (Sonnet 5.5 and DeepSeek V4.1 Flash) |
| **SWE-bench Verified** | 24 issues held out for evaluation, in [verified/tasks.csv](verified/tasks.csv) | 1 per issue and agent, Sonnet 5.5 |

## What is measured

- **Passed.** For an everyday task, its check (`check` in tasks.toml, with the graders in [checks/](checks/)) exits
  zero in the workspace the agent left. For a Verified issue, the official harness (`swebench==4.1.0`) resolves the
  agent's patch.
- **Cost.** Each attempt includes the generator charge reported by OpenRouter and the cost of Drex input tokens.
  New runs use the [console rate](https://console.nace.ai/docs/drex/reference/pricing) of $0.035 per million
  input tokens. The reference run used $0.04 per million. Drex output tokens are free. Failed attempts count.
- **Requests.** Model requests the attempt sent: generator requests and Drex requests, retries included.
- **Seconds.** Wall time from the agent's launch to its exit, including the time a scheduled follow-up waits for.
- **Progress reply.** On the `status` task the user asks "how is it going so far?" seven seconds into a slow test
  run: the time from that message to the agent's next message.

Every model request goes through [meter.py](meter.py), a proxy on loopback that holds the keys and records each
request's route, usage and timing, never its content. Both agents are metered alike.

## Reference results

`python bench/score.py` prints them from [reference.csv](reference.csv), one row per measured attempt:

```
Everyday coding · Sonnet
  drexcules  42/42 passed, 75 generator and 244 Drex requests, $0.4048 (0.964¢ an attempt), 12.9 s an attempt, progress reply 0.50 s
  pi         42/42 passed, 168 generator and 0 Drex requests, $0.6012 (1.432¢ an attempt), 24.9 s an attempt, progress reply 26.67 s
  Drexcules's total cost is 32.7% lower than pi's

Everyday coding · DeepSeek
  drexcules  42/42 passed, 110 generator and 271 Drex requests, $0.0358 (0.085¢ an attempt), 12.7 s an attempt, progress reply 0.38 s
  pi         41/42 passed, 261 generator and 0 Drex requests, $0.0501 (0.119¢ an attempt), 33.2 s an attempt, progress reply 25.60 s
  Drexcules's total cost is 28.5% lower than pi's

SWE-bench Verified, 24 held-out issues · Sonnet
  drexcules  20/24 passed, 92 generator and 213 Drex requests, $0.7240 (3.017¢ an attempt), 30.6 s an attempt
  pi         21/24 passed, 123 generator and 0 Drex requests, $0.8194 (3.414¢ an attempt), 16.8 s an attempt
  Drexcules's total cost is 11.6% lower than pi's
```

The reference run measured Drexcules at revision `97559787`, which installs as `callosum`, and pi 1.5.2, on 14 and
15 December 2026. Sonnet ran at medium effort, DeepSeek at high. Model output, provider routing and caching vary
between runs, and these are small samples: expect a rerun to land near these figures, not on them.

## What is here

| File | What it does |
|---|---|
| [tasks.toml](tasks.toml) | The 14 everyday tasks: prompt, follow-up messages, check, and the files of the small projects |
| [prepare.py](prepare.py) | Builds one task's workspace, the agent's request and the grader's check |
| [worker.py](worker.py) | Runs one agent on one request and prints its events; pi's RPC messages are mapped to the same events |
| [meter.py](meter.py) | The loopback proxy that meters both agents' model requests |
| [run.py](run.py) | Runs the everyday tasks end to end: prepare, meter, run, grade, one row of results each |
| [score.py](score.py) | Prints a run's results beside the reference |
| [verified/](verified/) | The 24 issues, the prompt, the checkout and patch collector, the `swe-exec` test bridge and a runner |
| [pi/](pi/) | The npm lockfile that installs pi 1.5.2, as measured |

Four everyday tasks run on an earlier revision of this agent's own source, taken from this repository's history
(`99c55e8`), and two on Django at a pinned commit; the rest carry their files in tasks.toml. Nothing here needs data
that is not public.
