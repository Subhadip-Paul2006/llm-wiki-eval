# Strengths and limits

This page shows what `llm-wiki-eval` does well, where its limits are, and what to check by hand. The
numbers come from the [recorded results](results/README.md). Unless noted, they were recorded while
release 0.2.0 was developed. In that release the tool
[accounts for every sentence](how-it-works.md#every-sentence-is-accounted-for). "The version before" on
this page is an unreleased commit without that, not release 0.1.0.

## In short

**The report shows you where to look. It doesn't prove that a Wiki is correct.** In three runs with
Claude Haiku on two test Wikis, the evaluator found **94–97% of the Planted Faults**. To see what that
means for you, [check a sample of Findings and Claims it passed](how-to/check-your-wiki.md).

The tool reads each Article, a page that an LLM wrote, and compares it with the Raw Sources that the
Article links to: the original documents. It splits the Article into Claims, single factual statements.
An LLM, called the judge here, decides whether the sources support each one. What looks wrong is
reported as a Finding.

- **What it does**: it points you to statements that the sources contradict or don't back up.
- **What stays with you**: deciding whether a statement is wrong, concluding that a Wiki is correct, and
  noticing what an Article leaves out.

It compares Articles with their sources, so it can't tell whether a source is right. Supported means "the
source says so", not "this is true".

## Two words: recall and precision

Think of a spell checker. Your letter has 10 misspelled words. The spell checker underlines 12 words, and
9 of them are misspelled.

- **Recall** asks how many of the mistakes it found: 9 of 10, or 90%. Low recall means missed mistakes.
- **Precision** asks how many of its marks were right: 9 of 12, or 75%. Low precision means false alarms,
  which cost you time.

You need both. A spell checker that underlines every word has perfect recall and is useless.

For this tool, recall has been measured on mistakes we planted. Its true precision is unknown.

## What it does well

### Finding planted mistakes

We put known mistakes, called Planted Faults, in copies of two Wikis and counted how many the tool found.
The first five rows show the [two Haiku runs at `4db6896`](results/README.md#the-new-extraction).

| | Sample | Held-out Wiki |
| --- | --- | --- |
| **All Planted Faults** | 152 of 159 (96%) | 156 of 161 (97%) |
| A number, date or piece of code was changed | 48 of 50 | 48 of 50 |
| An invented sentence was added | 50 of 50 | 50 of 50 |
| A "not" was added or removed | 47 of 50 | 49 of 50 |
| A statement on which the sources disagree was added | 7 of 9 | 9 of 11 |
| All Planted Faults, in the version before | 133 and 136 of 159 (84% and 86%) | 141 of 161 (88%) |

The gain over the version before is larger than chance on both Wikis. After
[two extraction fixes](results/README.md#two-fixes-to-the-extraction) (`1cc044a`), a repeat on the
sample caught **150 of 159 (94%)**. The difference from 152 could be chance. There was no repeat on
the Held-out Wiki.

**Don't assume the same recall on your Wiki.** Planted mistakes are probably easier to find than
the ones an LLM makes while writing. Ours include no swapped names, no reversed relations such as
"A sued B" for "B sued A", and no dropped conditions.

### Judging real LLM mistakes in other texts

RAGTruth is a public collection of sentences that LLMs wrote, in which people marked the mistakes. On 200
of them, the judge alone:

- caught 85 of 100 sentences marked as unsupported
- passed 84 of 100 sentences not marked as mistakes

This is less than on planted mistakes, though the two tests aren't the same: this one leaves out splitting
an Article into Claims and searching the sources.

Some of RAGTruth's labels look wrong. An LLM reviewed the 52 sentences where the judge and the label
disagreed, and blamed the label in 27. No human has checked that review, so the numbers above are the
result.

### Showing its reasons, and what it skipped

Each Finding about a Claim comes with the Article text, the reason and the source text, so you can check
it yourself. The report also lists Articles and Claims that were not judged, and sentences that gave no
Claim.

### Mechanical checks, for free

The `check` command finds broken links to sources, Articles without one, and numbers or quotes that no
linked source contains. It calls no LLM and gives the same answer every time. It compares text literally,
so a date written another way is reported too. On the two unmodified Wikis it reported 15 numbers, dates
and quotes, and
[none](../sample/README.md#what-check-reports) was a [factual mistake](../held-out/README.md#what-check-reports).

## Known limits

### The share of Findings that are right is unknown

Without any planted mistakes, the tool flagged 131 of 1279 Claims on the sample (10%) and 171 of 1511 on
the Held-out Wiki (11%). **Nobody has checked how many of those are real mistakes**, so their true
precision is unknown.

The Benchmark, which is the test with Planted Faults, does print a precision. On these runs it was 28% to
36% for the first three types of fault, and 20% for disagreeing sources. Read it as pessimistic, for two
reasons:

- Any Finding that isn't about a Planted Fault counts as a false alarm, even when it is a real mistake
  that was already in the Wiki. There are some: humans have confirmed 4 in the two Wikis.
- A false alarm about an unsupported Claim counts against all three of the first types, because the Finding
  doesn't say which type it might have been.

That doesn't show that false alarms are rare: of 37 Claims that a human had verified as supported, the
judge rejected 3.

**What you can do:** plan time to read the Findings, about 4 or 5 per Article at these rates. Read the
reason and the source text before you change an Article. Don't use the Faithfulness Score, the share of an
Article's Claims that the sources support, as a pass mark.

### Sources that disagree

A Blended Contradiction is a statement given as settled while one linked source supports it and another
contradicts it. The tool found 7 of 9 planted ones on the sample and 9 of 11 on the Held-out Wiki. That is
less often than other faults, but with so few examples the real rate could be quite different.

**What you can do:** where you know that sources disagree, read those Articles yourself.

### Claims that name a version

Watch for false alarms on statements such as "The V2 docs give only your own database as a storage
option". That one is true, but was reported in every run on the sample whose Findings we kept, because the
docs never say "only". "The V1 guide lists a SurveyJS + React Quickstart Template" is also true, and was
reported in some runs because the V2 guide has no such template.

**This is weak evidence**: two confirmed examples, both from the same set of software docs. In the last run
on that topic, 6 of the 66 Claims that name a version were flagged, and 12 of the 252 others. Those
numbers are too small to show a pattern, and nobody has checked them all.

**What you can do:** when a Finding is about one version, check that the reason is about that version's
source.

### What it doesn't look for

| Not looked for | What you can do |
| --- | --- |
| **Omissions**: something in a source that no Article mentions | Skim important sources for what is missing |
| **A skipped table row.** The LLM is asked for the Claims in tables, but a row it skips is not listed | Check important tables by hand |
| **Some details lost from a sentence.** A lost number, piece of code or "not" is listed. A lost condition ("only on weekdays"), name or number written as a word is not | Reread sentences with conditions and exceptions |
| **Titles, metadata, headings and code blocks** | Check those that state facts |

### Wikis unlike the two we tested

These have no recorded results:

- **Other languages.** Both Wikis are in English. So are the model that searches the sources by meaning
  and the check for a lost "not".
- **Other models as the judge.** Claude Haiku judged in every recorded run. Claude Sonnet was tried only
  for extracting Claims, and was not shown to be better at that.
- **Private documents.** All sources are public, so the models may have seen them in training.
- **Large Wikis.** Ours have 33 and 36 Articles.

**What you can do:** try it on a few Articles you know well, with
[`--max-articles`](how-to/control-eval-cost.md#judge-fewer-articles), and compare the report with what you
know. You can also [run the Benchmark](how-to/benchmark.md) on your own Wiki.

### Results vary between runs

An LLM can answer differently each time. Two runs of the version before, with nothing changed, caught 133
and 136 faults, but 25 of the 159 faults had a different result. A Finding can appear in one run and not
in the next.

### Cost and time

| | Sample | Held-out Wiki |
| --- | --- | --- |
| Measured cost of `eval` per Article | $0.030 | $0.040 |

Your cost depends on the length of your Articles and the number of sources they link to. The estimate
shown before a run is rough: for the sample it says $1.05, and the run cost $0.98. A Wiki with many
Claims that its sources don't support [costs more](how-it-works.md#why-the-estimate-is-rough).

Judging the sample took 6 minutes 45 seconds, about 12 seconds per Article, with 16 LLM calls at once. The
default is 4 at once, which takes longer, and has no recorded run.

**What you can do:** [start with a few Articles](how-to/control-eval-cost.md), and compare their cost with
the estimate.

## The evidence, and what each test can't show
| Evidence | What it tests | What it can't show |
| --- | --- | --- |
| **The [sample](../sample/README.md)**: 33 Articles on five topics | The whole tool, on planted mistakes | Whether it works elsewhere: we improve the tool by looking at this Wiki |
| **The [Held-out Wiki](../held-out/README.md)**: 36 Articles on five other topics | Whether a gain holds on a Wiki that we don't tune on | Whether it holds on yours: it is one Wiki, made in the same way |
| **Planted Faults**: about 160 per Wiki | How many known mistakes are found | How many real mistakes are found |
| **Labeled Claims**: 41 Claims whose right answer a human verified | The judge alone, on Wiki text | How well it catches real mistakes: only 4 of the 41 are unsupported. It caught all 4 |
| **[RAGTruth](../ragtruth/README.md)**: 200 sentences | The judge alone, on real LLM mistakes | How it does on a Wiki: these are news and web texts, without versions, code or links to sources |

Each Wiki had one Haiku run at `4db6896`, and only the sample was run again at `1cc044a`. An LLM
proposed the statements about disagreeing sources and the Labeled Claims. A human verified them.

## What comes next

These are known gaps, with no promise or date:

- The Findings on the unmodified Wikis are unchecked. Checking them would show the true precision.
- There are too few human-verified Claims that are wrong. The
  [RAGTruth test](results/README.md#what-it-means-for-wiki-labels) led to the advice to label about 30.
- Other languages, other judges, private documents and large Wikis are untested.

[How it works](how-it-works.md) explains how Claims are judged and how the Benchmark is scored.
