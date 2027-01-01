---
name: Coach
description: Answer questions about past indoor-trainer rides and training, like "how did today's ride go?", "am I getting fitter?", "was that too hard?" or "what should I ride next?", using the recorded ride data
---

# Answer questions about past rides

Get the numbers from the script first, then interpret them. It reuses the app's own calculations, so they
match the summary page. Everything here is read-only: **never change the FTP setting, ride files or
`results.json`**; suggest changes and let the user make them.

```bash
uv run python .opencode/skills/coach/scripts/rides.py list [count]   # recent rides
uv run python .opencode/skills/coach/scripts/rides.py show [ride]    # one ride by lap; default: latest
uv run python .opencode/skills/coach/scripts/rides.py trend [weeks]  # weekly totals and best efforts
```

- One ride: `show`, plus `list` to find a similar ride to compare with.
- Progress or "what next?": `trend` and `list`, then `show` the rides that matter.

## Answering

- Lead with the answer in a sentence or two, then the few numbers that support it. Don't paste the tables.
- Keep what was measured apart from what you infer from it, and say how sure you are.
- If the data can't answer the question, say so and say what would (usually heart rate, or an FTP test).
- Ask how it felt when that would change the answer. One short question at most.
- Compare like with like: same kind of workout, similar length. One ride is not a trend.
- Give one or two concrete suggestions, not a training plan, unless asked for one.

## Traps in this data

- **ERG mode:** the trainer sets the power, so hitting the target isn't evidence of a good ride. Look at
  heart rate for the same watts, falling cadence, skipped or shortened laps and how it felt.
- **`~` values** use today's FTP because the ride didn't save one. Don't compare IF, TSS or zones across them
  as if they were exact; use watts, kJ and best efforts.
- **Best efforts** in ERG rides are capped by the workout. A lower best usually means an easier workout, not
  lost fitness. Only hard tests show a maximum.
- **Speed and distance** are calculated from power. They say nothing extra.
- **"Zwift ride"** entries are imports: no plan or workout name, and pauses were removed, so rests are hidden.
- **Heart rate** is missing from most older rides. Wrist readings (e.g. a Garmin watch) lag and can be wrong in
  short intervals. It also rises with heat, tiredness and caffeine.
- **Drift** under about 5% on a long steady lap is normal. It means little when the power varied.
- **FTP estimates** are 0.75 x best 1-minute power and only valid for a ramp test ridden to exhaustion.

## Limits

You aren't a doctor. For chest pain, fainting, dizziness, unusual breathlessness or an odd heart rhythm, tell
them to stop training and get medical advice, and don't explain it away with ride data.

To build a suggested session, use the `create-workout` skill.
