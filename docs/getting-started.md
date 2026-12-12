# Getting started

In this tutorial you break a copy of the sample wiki, find the damage with `check`, repair it, and
then let an LLM judge one Article with `eval`. It takes about 10 minutes. The last part costs a
few cents at most and needs an [Anthropic API key](https://platform.claude.com/).

You need [uv](https://docs.astral.sh/uv/) and a terminal on macOS or Linux.

## 1. Install the tool

```sh
git clone https://github.com/amitbaz/llm-wiki-eval.git
cd llm-wiki-eval
uv sync
```

Run every command below from this folder.

## 2. Check the sample wiki

The repository includes a wiki of 33 Articles on five topics. Copy it, so that you can change it freely:

```sh
cp -R sample /tmp/my-wiki
```

It has two folders that matter here:

- `raw/` holds the **Raw Sources**: the original documents, which are never edited
- `wiki/` holds the **Articles**: pages an LLM compiled from them

Check it:

```sh
uv run llm-wiki-eval check /tmp/my-wiki
```

It draws a panel with the result, and prints below it:

```text
9 findings. Report: llm-wiki-eval-report/report.md
```

Every link to a Raw Source works. The 9 Findings are dates, numbers and quotes that are not in the
sources letter for letter, such as a date written `2024-09-18` where the source spells out the month.
[The sample wiki README](../sample/README.md#what-check-reports) explains each one. They stay, because
an LLM wrote these Articles and nobody corrected them.

## 3. Break it

Make two mistakes that an LLM could make when it compiles a wiki:

1. Open `/tmp/my-wiki/wiki/surveyjs/react-getting-started.md`. On line 26, change `v1.9.100` to
   `v1.9.200`.
2. Open `/tmp/my-wiki/wiki/surveyjs/storing-survey-results.md`. On line 4, in the first link, delete
   `2024-11-13-` from the file name, so that it ends in `/store-survey-results-v1.md`.

Check it again:

```sh
uv run llm-wiki-eval check /tmp/my-wiki
```

The panel counts each kind of Finding, and below it:

```text
12 findings. Report: llm-wiki-eval-report/report.md
```

## 4. Read the report

Open `llm-wiki-eval-report/report.md`. Under **Findings** it lists each problem by file. Among the 9
from before are three new ones:

```markdown
### raw/surveyjs/2024-11-13-store-survey-results-v1.md

- **Structural Defect: unreferenced Raw Source**: no Article links to this Raw Source, and the log does not record it as adding no material.

### wiki/surveyjs/react-getting-started.md

- **Structural Defect: literal not in Raw Sources** (line 26): `1.9.200` is not found verbatim in the linked Raw Sources.

### wiki/surveyjs/storing-survey-results.md

- **Structural Defect: broken Raw Link** (line 4): `../../raw/surveyjs/store-survey-results-v1.md` points to no existing Raw Source.
```

You made two mistakes and got three new Findings, because the broken link left its Raw Source with no
Article linking to it. One repair will clear both.

## 5. Repair it

Undo your two edits, then check once more:

```sh
uv run llm-wiki-eval check /tmp/my-wiki
```

It reports `9 findings` again.

## 6. Judge an Article with an LLM

`check` compares text, so it can't tell whether a sentence is true to its source. `eval` can. Set your
API key and judge one Article:

```sh
export ANTHROPIC_API_KEY=your_api_key_here
uv run llm-wiki-eval eval /tmp/my-wiki --articles 'wiki/surveyjs/accessing-survey-results.md' --output /tmp/my-wiki-eval
```

Before any LLM call, it prints an estimate and asks:

```text
╭─ Estimate for claude-haiku-5-5 ──────────────────────────────────────────────╮
│ Articles:  1                                                                 │
│ Claims:    about 32                                                          │
│ LLM calls: about 82 (167K input, 41K of it cached, 17K output tokens)        │
│ Cost:      about $0.02                                                       │
│ Duration:  under a minute, making up to 4 LLM calls at once                  │
│ Assumed: 7% of the Claims are Not Found in their linked Raw Sources, each    │
│ taking up to 4 more LLM calls plus one per linked Raw Source.                │
│ Assumed: 5% of the Claims in an Article with two or more linked Raw Sources  │
│ are Comparative Claims, each taking one LLM call with the whole text of all  │
│ of them.                                                                     │
│ Claims guessed from sentences, before extraction.                            │
╰──────────────────────────────────────────────────────────────────────────────╯
Judge these Articles? [y/N]
```

Type `y`. The first run also downloads an embedding model of about 70 MB.

## 7. Judge the judge

Open `/tmp/my-wiki-eval/report.md`. An LLM wrote the Verdicts, so your Findings can differ a little
from the ones here, which come from a run on all the SurveyJS Articles.

The Article's **Faithfulness Score** is the share of its Claims that its linked Raw Sources support.
In that run it was 96%, from 28 Claims.

It had one Finding (the Raw Source passages, and the same Verdict from the V2 docs, are left out
here):

```markdown
- **Unsupported Claim (Contradicted)** (line 9): Full survey results are available as a flat array through getPlainData().
  - Article text: "or as a flat array through `getPlainData()`"
  - `raw/surveyjs/2023-10-02-access-survey-results-v1.md`: **Contradicted**. The context says getPlainData() returns an array of objects, but those objects are not entirely flat. Each object can contain a nested 'data' array (present when isNode is true) with its own name, title, value, displayValue, isNode, and data entries. A more accurate statement is that results are returned as an array of objects with nested details for multi-value questions.
```

This is a real mistake in the Article. `check` can't find it, because no number, date or quote is wrong.

A Finding in another Article, `storing-survey-results.md`, was a false alarm:

```markdown
- **Unsupported Claim (Not Found)** (line 13): The V2 docs give only your own database as a storage option.
```

The V2 docs name your own database and no other option, so the Claim is true. The judge answered Not
Found because the docs never say that it is the *only* option.

So treat each Finding as a place to look. Read the reason and the Raw evidence below it, then decide
whether to change the Article.

## Clean up

```sh
rm -r /tmp/my-wiki /tmp/my-wiki-eval llm-wiki-eval-report
```

## Next steps

- Check your own wiki: `uv run llm-wiki-eval check path/to/wiki-project`
- [Control the cost of an eval](how-to/control-eval-cost.md) before you judge a whole wiki
- [Strengths and limits](strengths-and-limits.md) shows what the tool does well, and what to check by hand
- [How it works](how-it-works.md) explains how a Claim is judged
- [Recorded results](results/README.md) shows what a full run reported, and which Findings were false alarms
- The [reference](reference.md#findings) lists every kind of Finding
