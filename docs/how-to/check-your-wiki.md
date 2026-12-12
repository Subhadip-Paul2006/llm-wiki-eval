# Check whether you can trust it on your Wiki

Is the report worth your time? Check what it flags **and** what it lets through. A clean report
doesn't prove that your Wiki is correct.

## 1. Judge a few Articles

From a [clone of the repository](../getting-started.md#1-install-the-tool), replace
`path/to/wiki-project` with your Wiki's folder. Pick a fresh output folder outside the Wiki.

```sh
uv run llm-wiki-eval eval path/to/wiki-project --max-articles 5 --output spot-check --dry-run
```

This only estimates the cost. To get the report, set `ANTHROPIC_API_KEY` and repeat the command
without `--dry-run`. That sends text to Anthropic and costs money. Only use material you can share.
The limit picks Articles in path order, not at random. Try a different
[set of Articles](control-eval-cost.md#judge-fewer-articles) if these aren't typical.

## 2. Pick two samples

Run this in the same terminal on macOS or Linux. It reads the [report](../reference.md#report-files)
locally. It draws 20 random Findings and 20 random Claims marked Supported, or all of either if
there are fewer. A Claim flagged because its sources disagree doesn't count as a pass.

```sh
uv run python - <<'PY'
from pathlib import Path
from random import Random
from llm_wiki_eval.core import FindingsDocument

report = FindingsDocument.model_validate_json(Path("spot-check/findings.json").read_bytes())
flagged = {(f.location, f.claim) for f in report.findings if hasattr(f, "claim")}
passed = [
    item.claim for article in report.articles for item in article.claims
    if item.supported and (item.claim.location, item.claim.text) not in flagged
]

rng = Random(42)
for f in rng.sample(report.findings, min(20, len(report.findings))):
    print("Finding:", f.location, f.type.value, getattr(f, "claim", ""))
for c in rng.sample(passed, min(20, len(passed))):
    print("Passed:", c.location, c.text)
PY
```

The fixed seed gives you the same picks if you run it again on the same report.

## 3. Check the Raw Sources and decide

- **Findings:** find each one in `spot-check/report.md`. Read the Article and the linked Raw Sources,
  not just the excerpt. How many problems are real? If 16 of 20 are real, that's 80%, but a rough
  95% interval is wide: 58–92% (Wilson interval).
- **Passed Claims:** check the original wording, numbers and conditions against the Raw Sources.
  Count how many mistakes got through. This doesn't measure recall: it misses anything the tool
  never turned into a Claim. Also look at what the report says it couldn't judge.

Keep the two counts separate. If the Findings save you time, use them to choose what to review
first. If important mistakes get through, keep checking those Articles by hand. If either sample
is too small to decide, try more Articles rather than treating an empty list as a pass.
