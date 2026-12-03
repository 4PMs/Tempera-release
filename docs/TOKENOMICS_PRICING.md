# Model pricing in the Agent config

The Agent carries **no price table**. Cost is calculated only from rates the operator puts in the config, using the token counts
the provider reported. A call whose model, token counts or time cannot be matched to a rate is left unpriced, and the usage says so
(`cost_complete: false`). Nothing is estimated.

## Scheduled rates (peak / off-peak)

```yaml
pricing:
  deepseek-flash:                       # the model name the provider reports in its response
    peak:     {input_per_million: 0.3,  output_per_million: 1.2, cache_read_per_million: 0.006}
    off_peak: {input_per_million: 0.15, output_per_million: 0.6, cache_read_per_million: 0.003}
    peak_hours_utc: [[1, 4], [6, 10]]   # [start, end) in UTC hours
    peak_weekdays_only: true
```

- The rate set is chosen from the time each call was made (`at`, UTC).
- `cache_read_per_million` applies to the cache-hit part of the prompt only; the rest of the prompt is charged as input.
  Cache-hit tokens are counted once.
- Public holidays are **not** applied. The result carries `cost_notes: ["public_holidays_not_applied"]`: a call made on a
  provider-listed holiday may be priced above what was billed.

## Where the numbers above come from

Operator copy of the provider's pricing page (https://api-docs.deepseek.com/quick_start/pricing), read on 2026-12-01 (USD per 1M tokens):

| Model | Input, cache hit | Input, cache miss | Output |
|---|---|---|---|
| deepseek-flash, peak | 0.006 | 0.3 | 1.2 |
| deepseek-flash, off-peak | 0.003 | 0.15 | 0.6 |

Page statements that shaped the config:

- Peak hours are 01:00-04:00 and 06:00-10:00 UTC, Monday to Friday, excluding Chinese public holidays; everything else is off-peak.
- Use `deepseek-flash` as the model name; the legacy `deepseek-v4-flash` names are billed at the Flash price.
- The page does not list `deepseek-chat`. A request made with that name was answered by `deepseek-flash` (the response's own `model`
  field), so the rates are keyed by the reported name.
- The page gives no last-updated date and says prices may be adjusted. Re-copy the numbers when you rely on them.
- The page does not say how cache-hit tokens relate to total input. The API's usage object does: `prompt_tokens` equals
  `prompt_cache_hit_tokens` + `prompt_cache_miss_tokens` (checked on a live call), which is what the calculation assumes.
