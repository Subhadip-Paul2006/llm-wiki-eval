<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/horizontal-animated-dark.svg">
    <img src="docs/brand/horizontal-animated.svg" alt="llm-wiki-eval logo" width="480">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/amitbaz/llm-wiki-eval/actions/workflows/ci.yml"><img src="https://github.com/amitbaz/llm-wiki-eval/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
  <a href="https://github.com/amitbaz/llm-wiki-eval/releases/latest"><img src="https://img.shields.io/github/v/release/amitbaz/llm-wiki-eval" alt="Latest release"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.12%2B-blue?logo=python&logoColor=white" alt="Python 3.12 or later"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
</p>

# llm-wiki-eval

`llm-wiki-eval` is a Python command-line tool that checks a wiki compiled by a large language model
(LLM) against its raw sources. The wiki follows
[Karpathy's LLM Wiki idea](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f). The
tool reports broken links to sources, numbers and quotes the sources don't contain, and claims the
sources contradict or don't support. It never writes to the wiki.

## What it does well, and its limits

**Use the report to decide where to look, not as proof that a wiki is correct.** Read the source text
behind each finding before you change an article.

In three [recorded runs](docs/results/README.md) with Claude Haiku, the evaluator found **94–97% of
the mistakes we planted**. It caught 152 of 159 on the sample and 156 of 161 on the held-out wiki
(`4db6896`), then 150 of 159 on the sample after two extraction fixes (`1cc044a`). These numbers
don't tell you how many real mistakes it will catch on your wiki.

| Works well today | Known limits |
| --- | --- |
| Invented sentences: it caught all 100 that we planted | Real mistakes are probably harder to find than planted ones |
| Real LLM mistakes in news and web texts: the judge alone caught 85 of 100, and passed 84 of 100 sentences with no marked mistake | It flags about 1 in 10 statements in the unmodified test wikis. These are unchecked, so the share that is right isn't known |
| Broken source links, and numbers and quotes missing from the sources: found for free, without an LLM | Sources that disagree: it found 7 of 9 and 9 of 11 planted cases, a small sample |
| Gaps in the check: the report lists the articles and claims that it could not judge | It doesn't detect what an article leaves out, a skipped table row or a lost condition |
| Cost: $0.03 to $0.04 per article in the test wikis, with the default model | Not tested: other languages, other models as judge, private wikis and large wikis |

The table shows results recorded while release 0.2.0 was developed, before the two fixes.
[Strengths and limits](docs/strengths-and-limits.md) has the evidence, and what to check by hand.

<p align="center">
  <img src="docs/images/eval.gif" alt="llm-wiki-eval judging the sample wiki: it shows an estimate, asks before it starts, follows each Article, then lists the Faithfulness Scores" width="800">
</p>

## Install

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or later. Install the latest release, without
cloning the repository:

```sh
uv tool install git+https://github.com/amitbaz/llm-wiki-eval@v0.2.0
```

To try the sample wiki, follow the guides step by step or change the code, clone the repository instead:

```sh
git clone https://github.com/amitbaz/llm-wiki-eval.git
cd llm-wiki-eval
uv sync
```

In a clone, put `uv run` before each command, as the guides do: `uv run llm-wiki-eval`.

## Check a wiki

Point `check` at a folder with two subfolders: `raw/` for your Raw Sources, the original documents,
and `wiki/` for your Articles, the pages the LLM wrote from them. `check` is free and calls no LLM:

```sh
llm-wiki-eval check path/to/wiki-project
```

The report lists each problem with its file and line:

```markdown
### wiki/surveyjs/react-getting-started.md

- **Structural Defect: literal not in Raw Sources** (line 26): `1.9.200` is not found verbatim in the linked Raw Sources.
```

To judge every Claim, a single factual statement in an Article, against its Raw Sources, use `eval`.
It calls the Anthropic API, so it costs money: $0.98 for the 33 Articles of the sample wiki in the last
recorded run. It prints an estimate ($1.05 for those Articles) and asks before it starts.

```sh
export ANTHROPIC_API_KEY=your_api_key_here
llm-wiki-eval eval path/to/wiki-project
```

Both commands write `report.md` and `findings.json` to `./llm-wiki-eval-report/`.

## Find the right guide

Each guide covers one task or topic:

| To do this | Read |
| --- | --- |
| Try the tool on a sample wiki and learn to read its report | [Getting started](docs/getting-started.md) |
| See what the tool does well, its limits, and what to check by hand | [Strengths and limits](docs/strengths-and-limits.md) |
| Spot-check what the evaluator flagged and what it passed | [Check whether you can trust it on your Wiki](docs/how-to/check-your-wiki.md) |
| See how well the evaluator does on the sample wiki, and the judge on real LLM mistakes | [Recorded results](docs/results/README.md) |
| Limit what an `eval` costs, or resume one | [Control the cost of an eval](docs/how-to/control-eval-cost.md) |
| Measure how many faults the evaluator catches | [Benchmark the evaluator](docs/how-to/benchmark.md) |
| Build a set of human-verified Claims | [Label Claims](docs/how-to/label-claims.md) |
| Look up a command, option, Finding or output file | [Reference](docs/reference.md) |
| Understand how Claims are judged and scored | [How it works](docs/how-it-works.md) |

Design decisions are in the [architecture decision records (ADRs)](docs/adr). The
[sample wiki README](sample/README.md) describes the sample wiki, and the
[Held-out Wiki README](held-out/README.md) the one used to check improvements.

## Credits

The deterministic checks are a native port of `scripts/check_evidence.py` from
[Astro-Han/karpathy-llm-wiki](https://github.com/Astro-Han/karpathy-llm-wiki) (MIT, Copyright (c)
2026 Yuhan Lei). The check for index drift, where the wiki's index no longer matches its Articles,
follows that skill's lint rules. See
[ADR 0001](docs/adr/0001-reimplement-upstream-evidence-checks.md). A parity test runs the upstream
script, kept in [tests/upstream](tests/upstream), on a shared fixture Wiki.

## Contribute

[CONTRIBUTING.md](CONTRIBUTING.md) covers running the checks, opening a pull request and releasing a
version. [CHANGELOG.md](CHANGELOG.md) lists what changed in each version.

## License

[MIT](LICENSE)
