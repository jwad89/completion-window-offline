# Which OpenAI request fits your deadline?

If your answer can wait, you may pay less for the same model. Enter your deadline to see the target, estimated cost and request settings.

**Try it in your browser.** On GitHub, choose **Code → Download ZIP**. Extract the folder and double-click **[index.html](index.html)**. GitHub’s file view shows the source. Open the downloaded file to use the calculator. No Python, account or API key required.

1. Start with **495 minutes**. The eight-hour target leaves 15 minutes for your own work.
2. Change it to **494**. Now only the two-hour target leaves that margin.
3. Turn on streaming. The calculator drops the discount because you want the answer as it arrives.

The calculator runs offline. It never sends your input. You decide whether to make a paid request. OpenAI can miss a target.

[![495 minutes — Time left → 15 minutes — Set aside → 8 hours — Target window](docs/guide/steps.svg)](docs/guide/README.md)

## What would the request cost?

The calculator starts with 10,000 input and 2,000 output tokens on GPT-6.2 Sol. Tokens are the small pieces of text the model reads or generates. Standard rates are $2 per million input tokens and $10 per million output tokens.

| Processing choice | Estimated cost in USD |
|---|---:|
| Standard, no window discount | $0.040 |
| Two-hour target, 30% off | $0.028 |
| Eight-hour target, 40% off | $0.024 |

These are estimates for one eligible, short-context request with uncached text. Tool charges, cache writes, storage and regional surcharges are excluded. Choose any of the five eligible models in the browser. The [GPT-6.2 Astra model page](https://developers.openai.com/api/docs/models/gpt-6.2-astra) lists its separate rates.

[OpenAI pricing](https://developers.openai.com/api/docs/pricing/) and [background processing](https://developers.openai.com/api/docs/guides/background#use-discounted-completion-windows) checked December 13, 2026. The calculator uses saved rates. Check the current price and model access before spending money.

## Use the command line

Open a terminal in the extracted folder. Use Python 3.9 or later. No packages are required. On macOS or Linux, use `python3` if needed.

```sh
python completion_window.py choose 495
python completion_window.py choose 540 --stream
python completion_window.py fixtures fixtures.json
python -m unittest
```

The first command prints `"choice": "8h"`. The second prints `"choice": "soonest"`. The fixture check should show seven matches. The unit tests should finish with `OK`.

To install a shortcut in an active virtual environment, run `python -m pip install .` from this folder. This may download build tools. Then use `completion-window choose 495` from any directory.

### Read the result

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

For a deadline by the clock, include your UTC offset. This PowerShell example sets a deadline nine hours from now. The tool rounds down to whole minutes.

```powershell
$deadline = [DateTimeOffset]::Now.AddHours(9).ToString('yyyy-MM-ddTHH:mm:sszzz')
python completion_window.py choose --by $deadline
```

## Optional paid experiment

[`examples/live_run.py`](examples/live_run.py) sends one real, tiny request with the window the tool picks, polls until it finishes, and appends the requested window, the elapsed minutes and the reported token usage to `runs.jsonl`. It needs `OPENAI_API_KEY` and costs money. One measured run ([`examples/sample-run.jsonl`](examples/sample-run.jsonl)): `gpt-6-luna`, `8h` window, 14 input tokens, created 2026-12-10 07:48 UTC. It completed 120.6 minutes after the API created it, inside the 480-minute window, using 32 tokens in total. The script checked once a minute and recorded when it first saw completion. One run shows the mechanics work; it says nothing about typical queue times.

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

## Before using a real request

[OpenAI’s background guide](https://developers.openai.com/api/docs/guides/background#use-discounted-completion-windows), checked December 13, 2026, lists GPT-6.3 Astra, GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Terra and GPT-6 Luna for the public beta.

- The completion target starts when OpenAI accepts the initial request. Follow-ups can qualify for a discount. Do not rely on the original target for them.
- Use Standard processing. The tool sets `service_tier` to `default`. With `auto`, eligibility depends on which tier the API selects.
- Discounted windows share queue limits with Batch jobs. Standard requests outside those windows cannot reuse their prompt cache entries.
- Background processing temporarily retains response data, including with `store: false` or Zero Data Retention. Check the guide before sending any data.

The calculator cannot check your access, actual usage, queue time or final bill.

## Exit codes

- `choose` exits 0, or 2 for a deadline that is not a positive whole number of minutes (ASCII digits only).
- `fixtures` exits 0 when every row matches, 1 for a mismatch, and 2 for an invalid file. Invalid means: missing or unreadable, not UTF-8, not a nonempty JSON array, a missing or extra field, a duplicate key, `minutes` that is not a JSON integer, `stream` that is not a boolean, an unknown `expected` value, NaN or Infinity, an integer over 4,300 digits, or nesting too deep to parse.
- `choose --by` exits 2 for a time with no UTC offset, a time in the past, or both MINUTES and `--by` given.

Python 3.9 or later, standard library only. MIT licensed.
