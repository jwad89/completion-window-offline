# Which OpenAI request fits your deadline?

Enter the minutes you have left. This offline calculator suggests a processing window and shows the settings to use. It never sends a request or needs an API key.

[![495 minutes — Time left → 15 minutes — Set aside → 8 hours — Target window](docs/guide/steps.svg)](docs/guide/README.md)

With 495 minutes left, the tool picks an eight-hour target and leaves 15 minutes to spare. A request can still finish late.

## Quickstart

```sh
python completion_window.py choose 495
python -m unittest
```


```powershell
python -B completion_window.py choose 540 --stream
python -B completion_window.py fixtures fixtures.json
pip install .   # then: completion-window choose 495
```

`choose 495` prints:

```json
{
 "minutes": 495,
 "stream": false,
 "choice": "8h",
 "window_minutes": 480,
 "buffer_minutes": 15,
 "discount_percent": 40,
 "request": {
  "background": true,
  "stream": false,
  "service_tier": "default",
  "background_options": {
   "completion_window": "8h"
  }
 },
 "warning": "The API targets completion within the window; it does not promise it.",
 "reason": "480 window minutes plus 15 buffer minutes fit."
}
```

Merge `request` into your `POST /v1/responses` body. When the choice is `soonest`, `request` is null: send the request as you normally would. `warning` repeats the main caveat so a script that reads the JSON sees it too.

Give a clock time instead of minutes with `--by`, which needs a UTC offset:

```powershell
python -B completion_window.py choose --by 2026-12-10T09:00-05:00
```

## What the discount is worth

Prices from [OpenAI's pricing page](https://developers.openai.com/api/docs/pricing), checked 2026-12-09. GPT-6.2 Sol at Standard is $2.00 per 1M input tokens and $10.00 per 1M output tokens. A job with 10M input and 2M output tokens costs:

| Window | Cost |
|---|---:|
| `soonest` (Standard) | $40.00 |
| `2h` (30% below Standard) | $28.00 |
| `8h` (40% below Standard) | $24.00 |

Prices change; check the page before you rely on these numbers.

## Measure it yourself

[`examples/live_run.py`](examples/live_run.py) sends one real, tiny request with the window the tool picks, polls until it finishes, and appends the requested window, the elapsed minutes and the reported token usage to `runs.jsonl`. It needs `OPENAI_API_KEY` and costs money. One measured run ([`examples/sample-run.jsonl`](examples/sample-run.jsonl)): `gpt-6-luna`, `8h` window, a 14-token prompt, created 2026-12-10 07:48 UTC. It completed 120.6 minutes after the API created it, inside the 480-minute window, using 32 tokens in total. The script polls every 60 seconds, so the finish time is accurate to about a minute. One run shows the mechanics work; it says nothing about typical queue times.

## How it chooses

It picks the widest window that still leaves **15 minutes of buffer** before your deadline. The buffer covers what happens after the response arrives: a webhook, retrieval, and your own processing. It is a local policy; change `BUFFER_MINUTES` to suit your pipeline. A request that needs streaming always gets `soonest`, because the discounted windows require streaming to be off.

| Minutes remaining | Streaming | Choice |
|---:|:---:|---|
| 60 | No | `soonest` |
| 134 | No | `soonest` |
| 135 | No | `2h` |
| 494 | No | `2h` |
| 495 | No | `8h` |
| 540 | Yes | `soonest` |
| 0 | No | Rejected |

With streaming off, any deadline of 495 minutes or more gets `8h`, because that is the widest window. With streaming on, the tool always picks `soonest`, because the discounted windows don't stream.

## What OpenAI documents, and what this does not cover

From the [background guide](https://developers.openai.com/api/docs/guides/background#use-discounted-completion-windows), checked 2026-12-09:

- `2h` and `8h` are in public beta on GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Terra and GPT-6 Luna. `soonest` is the default.
- The API "targets completion within the selected window after it accepts the request." The page gives no completion guarantee and no lateness figure.
- The discount needs Standard processing. This tool sets `service_tier` to `default`; with `auto`, a request qualifies only if the API selects Standard.
- `2h` and `8h` requests share the Batch/Background rate limit with Batch API jobs.
- "The completion target starts when the API accepts the initial request and applies to that response." Follow-up requests (tool calls, `continuation_id`) get the same discount, but the page states no target for them.

My reading, not OpenAI's wording: treat the window as a target that can be missed, which is one reason for the buffer. The clock starts when the API accepts the request, not when this tool runs. For a multi-step run, plan the deadline for the first response only; this tool plans one request. Other documented points that can change the advice:

- "Standard requests outside the discounted completion windows can't reuse prompt cache entries created by `2h` or `8h` background requests, even when the prompt is identical." A cache-heavy workload can lose more than the discount saves.
- "Background mode temporarily stores response data even when you set `store` to `false` or use Zero Data Retention."
- `2h` and `8h` requests count input tokens against the Batch/Background limit at submission.

It does not check account eligibility, model support, queue times or actual cost.

## Exit codes

- `choose` exits 0, or 2 for a deadline that is not a positive whole number of minutes (ASCII digits only).
- `fixtures` exits 0 when every row matches, 1 for a mismatch, and 2 for an invalid file. Invalid means: missing or unreadable, not UTF-8, not a nonempty JSON array, a missing or extra field, a duplicate key, `minutes` that is not a JSON integer, `stream` that is not a boolean, an unknown `expected` value, NaN or Infinity, an integer over 4,300 digits, or nesting too deep to parse.
- `choose --by` exits 2 for a time with no UTC offset, a time in the past, or both MINUTES and `--by` given.

Python 3.9 or later, standard library only. MIT licensed.
