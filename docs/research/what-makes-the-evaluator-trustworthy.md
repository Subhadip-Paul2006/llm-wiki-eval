# What makes the evaluator trustworthy

What must be true, and shown, before we can tell users "this tool does what it is meant to do, and you can
trust it"? Researched on 2026-12-12. No paid LLM calls were made, and no individual result of the Held-out
Wiki was read.

This page builds on [Evaluating the evaluator](evaluating-the-evaluator.md) (how to test it) and
[How it compares](comparison-with-other-evaluators.md) (how others work). It doesn't repeat them.

Recommendations are marked **[source]** (a source says it directly), **[inferred]** (we reason from
sources) or **[ours]** (our own judgment). **Every pass mark on this page is [ours]**: I found no standard
that sets one.

## Short answer

**Not as a general promise. Yes for a narrower one.** Trust isn't one number. It is a stated use, with
evidence for that use.

| Claim | Can we make it today? | Why |
| --- | --- | --- |
| "Each Finding about a Claim shows the source text, so you can check it" | **Yes** | It is how the tool works |
| "It says which Articles, Claims and sentences it didn't judge" | **Yes, with the known gaps** | Skipped table rows and lost conditions aren't listed |
| "It finds 94–97% of the mistakes we plant" | **Yes, worded like that** | Two Wikis, recorded runs |
| "It finds most real mistakes in your Wiki" | **No** | Only 4 real mistakes in Wikis have been tested |
| "Most Findings are real mistakes" | **No** | Nobody has checked them (#83) |
| "No Findings means the Article is right" | **No** | Nobody has checked Claims that were passed |
| "A 95% Faithfulness Score is better than 90%" | **No** | The same Article moved by up to 15 points between two identical runs |

What we could honestly say now:

> llm-wiki-eval points you to statements in your Wiki that its sources may not support, and shows the source
> text so you can decide. In tests on two English Wikis it found 94–97% of the mistakes we planted. We
> don't yet know how many real mistakes it misses, or how many of its Findings are right. Results vary
> between runs. Don't use it as proof that a Wiki is correct.

About 3 to 5 hours of human checking, with no LLM cost, would replace both "don't know"s with measured
ranges. The whole bar we suggest takes 5 to 8 hours of checking, half a day of coding and under $10 ([remaining work](#remaining-work-in-order)). The limit is human time, not money.

## Is there a standard we must meet?

**No. I found none that is binding on an LLM evaluator or specific to a faithfulness checker.** These are the
closest:

| Document | What it is | Use to us |
| --- | --- | --- |
| [NIST AI Risk Management Framework](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf) | Voluntary, for all AI | Asks that a system is shown to be "valid and reliable", with the limits of generalizing documented (Measure 2.5), and that the *measuring method itself* is evaluated (Measure 2.13) |
| [NIST AI 800-2, draft](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.800-2.ipd.pdf) | Voluntary practices for LLM benchmarks, January 2026 | **The best fit.** Report uncertainty, exact versions and qualified claims. Compare an LLM judge with human grading |
| [NIST SP 500-268](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication500-268v1.1.pdf) | Specification for tools that find security weaknesses in code | The closest kind of *tool*: it must give a location, and have "an acceptably low false positive rate". It gives no number |
| [ISO/IEC TS 42119-2:2025](https://committee.iso.org/standard/84127.html) and [Part 3](https://committee.iso.org/standard/85072.html) | Testing of AI systems | General. [Part 8](https://committee.iso.org/standard/91609.html), on benchmarking text-to-text systems, is only an approved work item |
| [ISO/IEC TS 4213:2022](https://committee.iso.org/standard/79799.html) | Measuring classification performance | Fits our yes-or-no results. Its successor is a draft |
| [ISO 5725-1:2023](https://committee.iso.org/standard/69418.html) | Accuracy of measurement methods | **Doesn't apply directly**: it covers only results on a continuous scale. Borrow the idea of repeatability |
| [EU AI Act](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=OJ:L_202401689) | Law | Article 15(3) makes *high-risk* systems declare their accuracy. A wiki checker doesn't look like one **[inferred, not legal advice]** |

The ISO documents are paywalled. I read only their public abstracts and status pages.

So "meets the standard" is not a claim we can make. "Follows the reporting practices of NIST AI 800-2" could
be, once the gaps below are closed. **[inferred]**

## What the field requires

### Say what the tool is for, then test that

Validation means evidence that the requirements "for a specific intended use" are fulfilled
([NIST, quoting ISO 9000](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf), section 3.1). Medicine
asks the same of a diagnostic test: its
[STARD checklist](https://pmc.ncbi.nlm.nih.gov/articles/PMC5128957/) includes intended use and role. Our
use is *triage*: show a person where to look. That needs a lower bar than a tool that approves Wikis.
**[inferred]**

### Show both kinds of mistake, with their uncertainty

- **Two rates, not one.** Report the share of mistakes caught and the share of good items passed, each with a
  95% interval: the range of true rates that fits the result.
  ([FDA guidance](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/statistical-guidance-reporting-results-studies-evaluating-diagnostic-tests-guidance-industry-and-fda),
  [STARD item 24](https://pmc.ncbi.nlm.nih.gov/articles/PMC5128957/))
- **Correct for luck.** When most items are good, plain agreement flatters. Cohen's kappa is agreement
  beyond what chance would give: 1 is perfect, 0 is chance. A
  [2026 study of 21 judges](https://arxiv.org/pdf/2606.19544v1) makes it the headline number. On our 41
  Labeled Claims the judge agrees 93% of the time, but a judge that always says Supported would reach 90%.
  Our kappa is 0.69, from only 4 unsupported Claims.
- **Don't repair only the disagreements.** The FDA guidance says not to use results "altered or updated by
  discrepant resolution", which means rechecking only the cases where test and label differ. So our
  [results page](../results/README.md#after-an-llms-review) is right to say that the corrected RAGTruth
  numbers must not be quoted.

### Use people as the yardstick, and measure the people too

- Compare the judge with human labels. [NIST](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.800-2.ipd.pdf),
  [Anthropic](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) and
  [OpenAI](https://platform.openai.com/docs/guides/evaluation-best-practices) all advise it.
- **People disagree as well, and that sets a practical ceiling.** On borderline faithfulness questions they
  disagree a lot. RAGTruth's two annotators agreed on
  [78.8% of marked spans](https://arxiv.org/pdf/2401.00396). Three MiniCheck authors reached a kappa of
  [0.51 and 0.70](https://arxiv.org/pdf/2404.10774) on two sets. With one labeler, we can't know our ceiling.
- **Decide before seeing the machine's answer.** In an
  [experiment with 410 annotators](https://arxiv.org/pdf/2507.15821), people strongly followed LLM
  suggestions, and using those labels to score LLMs raised the scores. The tasks were subjective and the
  annotators were not experts, so our effect may be smaller. Our labels were all proposed by an LLM.

### Test on cases like the real ones

- NIST asks for [realistic test sets that represent expected use](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf),
  and caution with claims that go beyond them.
- **The closest precedent is NIST's test of code analysis tools.** It
  [drew 30 warnings per tool at random](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.500-326.pdf)
  and had experts judge each one, because results on synthetic cases "may differ from results on production
  software". The share of useful warnings ran from 12% to 79%. #83 is the same method.
- **One good score doesn't transfer.** On the [LLM-AggreFact leaderboard](https://llm-aggrefact.github.io/),
  one judge (Claude 3.5 Sonnet) scores from 60.9 to 89.1 across 11 datasets. The measure is balanced
  accuracy, where guessing gives 50.

### Be repeatable, but don't confuse that with being right

Repeatability means getting the same answer when nothing changed. One
[study](https://arxiv.org/pdf/2510.27106) ran three judges three times each, and only one came close to the
usual mark of 0.8 for self-agreement. But a judge can be
[perfectly repeatable and wrong](https://arxiv.org/pdf/2606.19544v1). That study asks for at least 3 runs
*and* a test of bias. Its main bias test, swapping the order of two answers, doesn't apply to us: we judge
one Claim at a time. **[inferred]**

Another possible bias is that a model favours its own text. The
[paper that named it](https://arxiv.org/pdf/2306.05685) couldn't establish whether it is real. It matters
here because Claude compiled both our Wikis and judges them.

### Correct a score for judge mistakes, or don't present it as a measurement

A judge that makes mistakes gives a biased score, and the bias can be
[corrected with human labels](https://arxiv.org/pdf/2511.21140). With our numbers the correction fails. The
sample has 10.2% of its Claims flagged. If the judge raised false alarms as often as on RAGTruth (16%), the
corrected share of unsupported Claims would be **minus 8%**. So RAGTruth's rates don't carry over to a Wiki,
and we have too few Wiki labels to use instead. Until we do, the Faithfulness Score is a way to sort, not a
measurement. **[inferred]**

### Help users trust it the right amount

- State intended use, limits and performance together, as in a
  [model card](https://arxiv.org/pdf/1810.03993). **[source]**
- Let the judge say "I can't tell", as
  [Anthropic advises](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents). **[source]**
- Count false alarms as users feel them. Google calls a warning an
  ["effective false positive"](https://abseil.io/resources/swe-book/html/ch20.html) if nobody acts on it,
  and wants fewer than 10% for checks shown in code review. That is Google's house rule for cheap, frequent
  checks, not a standard for us. **[source]**
- Give exact versions and enough detail to repeat the result
  ([NIST AI 800-2](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.800-2.ipd.pdf), practice 3.2). **[source]**

Confidence percentages would need calibration: "80% sure" must be right 80% of the time. Our judge gives no
confidence, so there is nothing to calibrate, and we shouldn't add a number we can't back. **[ours]**

## How comparable tools back their claims

| Tool | What it publishes | What is missing |
| --- | --- | --- |
| [Ragas](https://arxiv.org/pdf/2309.15217) | 0.95 agreement with people on which of two answers is more faithful, on 50 Wikipedia pages. Two annotators agreed about 95% of the time | Picking the better of two is easier than judging one. No interval. The [metric page](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) gives no accuracy |
| [DeepEval](https://deepeval.com/docs/metrics-faithfulness) | How the metric works | No accuracy or human agreement on that page |
| [Vectara HHEM](https://huggingface.co/vectara/hallucination_evaluation_model) | Balanced accuracy, precision and recall on three human-labeled sets: 64% to 77% balanced accuracy | No intervals on the card |
| [MiniCheck](https://arxiv.org/pdf/2404.10774) | Balanced accuracy on 10 human-labeled sets, with a significance test | **The strongest of these.** No LLM-compiled wiki |
| [Patronus Lynx](https://arxiv.org/pdf/2407.08488) | Accuracy on 15,000 samples. People agreed with 94% of 200 checked labels | Many wrong answers were made by an LLM, not found. Its authors say that failures in retrieval are outside its scope |
| [AlignScore](https://arxiv.org/pdf/2305.16739) | Results on 22 existing datasets | Gives no reason for a score, as its authors say |

Two lessons. **[inferred]** Good tools publish results on *human-labeled, real* text, which is where we are
weakest. And none of them, on the pages I read, reports how often its findings are right in a user's own
documents. If we publish that for even two Wikis, we give users something these tools don't.

## Where we stand

| Requirement | Why it matters | Our evidence today | Status | What closes it |
| --- | --- | --- | --- | --- |
| Intended use and limits are stated | Trust is for a use, not in general | [Strengths and limits](../strengths-and-limits.md), [README](../../README.md) | **Met** | Keep current |
| Evidence with every Finding about a Claim | Users can overrule the judge | [How it works](../how-it-works.md#two-kinds-of-checks) | **Met** | None |
| Says what it didn't judge | Silence looks like approval | [Every sentence is accounted for](../how-it-works.md#every-sentence-is-accounted-for) | **Mostly met** | Table rows and lost conditions |
| Finds known mistakes | The minimum | 150 and 152 of 159; 156 of 161 ([results](../results/README.md)) | **Met, for planted ones** | None |
| Changes are tested fairly | Stops us fooling ourselves | [ADR 0009](../adr/0009-tune-on-the-sample-check-on-a-held-out-wiki.md), [log of uses](../../held-out/USES.md), `compare` | **Met** | None |
| Findings are usually right | False alarms cost time and trust | 131 of 1279 Claims flagged, none checked | **Not met** | Work item 1 |
| Passed Claims are usually right | A clean report invites trust | 1148 unflagged Claims, none checked as a sample | **Not met** | Work item 2 |
| Judge tested on real mistakes in Wikis | Planted ones are easier | 4 of 4 caught: the true rate could be 51% to 100% | **Not met** | Work item 3 |
| Judge tested on real mistakes elsewhere | Second line of evidence | RAGTruth: 85 of 100 caught, 84 of 100 passed, kappa 0.69 | **Met** | None |
| Independent labels from two people | Sets the ceiling, limits bias | One human, who saw an LLM's proposals | **Not met** | Work item 4 |
| Repeatability is known | Users will rerun it | One identical pair, of an older version (below) | **Partly** | Work item 5 |
| Results can be traced to a version | Otherwise nothing can be repeated | Both models are recorded, but not the tool's version or date ([fields](../reference.md#report-files)) | **Partly** | Work item 6 |
| Holds on other Wikis | Ours are two, made the same way | Two English Wikis, both compiled by Claude Opus | **Partly** | Work items 7 and 8 |
| Users can test it themselves | The only proof for *their* Wiki | `--max-articles`, [`bench`](../how-to/benchmark.md), [labels](../how-to/label-claims.md) | **Mostly met** | A short "check 20 Findings" guide |

### How repeatable are Findings?

I computed this from the recorded sample runs. The share is how many of a run's Findings are on a line that
the other run flagged too. **[ours]**

| Two runs | First run's Findings seen again | Second run's Findings seen again |
| --- | --- | --- |
| Same version ([starting point](../results/README.md#the-starting-point-of-the-benchmark), runs 1 and 2) | 70 of 106 (66%) | 70 of 89 (79%) |
| [Before and after two small fixes](../results/README.md#two-fixes-to-the-extraction) | 109 of 131 (83%) | 114 of 152 (75%) |

**So about one Finding in four or five may be gone on the next run**, and one in three in the worst of these
cases. This is a generous count: two different Findings on one line count as the same.

**The judge looks steadier than the splitting into Claims.** In the first pair, 365 Claims had identical
wording in both runs, and only 8 of them changed between flagged and not flagged (kappa 0.88). But those are
only 41% of the Claims, and perhaps the easy ones.

Scores move too. Between the two identical runs, 12 of 33 Articles changed by 5 points or more, and one by
15.

### Which version do the numbers describe?

- The results quoted for 0.2.0 come from commit `4db6896`. Code changed between it and the `v0.2.0` tag,
  including in the run flow. The [later sample run](../results/README.md#two-fixes-to-the-extraction) covers
  those changes and two more fixes: 150 of 159, or 94%. The Held-out Wiki hasn't been run since `4db6896`.
- The model is fixed better than its name suggests. `claude-haiku-5-5` is
  [one fixed snapshot, not a moving alias](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions).
  Anthropic adds that the systems around it can change and cause small differences. It will also
  [be retired one day](https://platform.claude.com/docs/en/about-claude/models/overview), not before 7 October
  2027. Every number here must then be measured again.

## Remaining work, in order

Human time assumes 1 to 2 minutes per Claim. #83 plans 50 in an hour, and MiniCheck's authors needed
[1 minute 40 seconds each](https://arxiv.org/pdf/2404.10774). LLM costs come from recorded runs. All pass
marks are **[ours]**.

| # | Work | Pass mark | Human time | LLM cost | Issue |
| --- | --- | --- | --- | --- | --- |
| 1 | Check 50 random Findings | At least 32 of 50 are real | 1 to 1.5 h | $0 | **#83** |
| 2 | Check 100 random Claims that were passed | At most 1 is wrong | 2 to 3.5 h | $0 | #87 |
| 3 | Test the judge on 30 unsupported Wiki Claims | At least 27 of 30 caught | 1 to 1.5 h | under $0.10 | #88 |
| 4 | A second person labels 50 of these, unaided | The judge agrees with each person about as well as they agree with each other (within 10 points) | 1 to 1.5 h, another person | $0 | #89 |
| 5 | Run `eval` on the sample 3 times, nothing changed | At least 80% of Findings appear again; publish the number either way | None | about $3 | #90 |
| 6 | Put the tool version and date in every report; rerun the tests for each release that changes judging | A report alone shows what produced it | Half a day of coding | $0, then about $5 per release | #91 |
| 7 | One final test on a new Wiki | Items 1 and 2 pass there too | 4 to 6 h | $2 to $5, a guess | #93 |
| 8 | Make Wikis with many sources affordable | The report names every source it didn't ask about | 1 to 2 h of decisions, then building | $0 for the first test | **#85** |

**Items 1 to 6 are the bar for saying "you can trust it for finding what needs a second look".** Items 7 and 8
are the bar for saying it about Wikis unlike ours. Nothing here leads to "you can trust a clean report".

Notes on each:

1. **Findings.** 32 of 50 means at least half are right, even at the low end of the 95% interval (50% to 76%).
   *Suggested change to #83:* it shows the judge's reason on the review page. Hide it until the human has
   decided, or at least for half of the Claims. **[inferred]** If the result is below the mark, publish it and
   say "expect to dismiss about X in 10".
2. **Passed Claims.** This is the biggest blind spot. 1 wrong in 100 gives a range of
   0.2% to 5.4%. Together with item 1 it gives the first estimate of *real* mistakes found. An example with
   invented inputs: if 65 of the 131 flagged Claims are real mistakes, and 1 in 100 passed Claims is wrong,
   the tool found about 85% of them, but the range is about 51% to 97%. So even this gives a rough figure. It
   covers only text that became a Claim.
3. **Real mistakes.** Follow [the advice on the results page](../results/README.md#what-it-means-for-wiki-labels).
   Don't take the 30 from item 1: those are mistakes the judge already caught, so it would pass by design.
   **[inferred]** 27 of 30 still allows anything from 74% to 97%.
4. **Second person.** A full test of whether an LLM can replace annotators needs
   [at least three people](https://arxiv.org/pdf/2501.10970). Two is a smaller step that shows how much people
   disagree.
5. **Repeatability.** If it fails, tell users to expect it, or reconsider
   [best of 3](../adr/0008-best-of-three-for-findings-only.md). Voting wouldn't fix the variation that comes
   from splitting an Article into Claims. **[inferred]**
6. **Versions.** $5 is one `bench` run on each Wiki ($2.10 and $3.02) plus RAGTruth ($0.06). Each Held-out
   Wiki run must be logged, and frequent runs wear it out.
7. **New Wiki.** Choose one compiled by another model or tool, with many sources per Article.
   [ADR 0009](../adr/0009-tune-on-the-sample-check-on-a-held-out-wiki.md) decided against several Held-out
   Wikis because of the human time, so this needs a decision. Use it once, after items 1 to 6.
8. **Many sources.** #85 estimates $276 for one real Wiki. If the tool starts skipping sources to save money, a
   missed contradiction must not be silent.

**Useful, but not part of the bar:** harder Planted Faults (swapped names, reversed relations, dropped
conditions), and the free
[second opinion from a small local model](comparison-with-other-evaluators.md#grounding-models-as-the-judge),
which would also test the concern about Claude judging Claude.

### What users can do today

**[ours]** No test of ours can speak for someone else's Wiki. A short guide could suggest: run `eval` on a few
Articles, check 20 random Findings and 20 random Claims that were passed, and decide from that. If 16 of 20
Findings are right, the true share is probably between 58% and 92%. That is enough to decide whether the tool
is worth the time.

## Corrections to our existing pages

Nothing I relied on was wrong. Two things are out of date or incomplete:

- [README](../../README.md) and [Strengths and limits](../strengths-and-limits.md) say "96–97%". That was right
  for the runs they name. The newest sample run gave 94%. The difference can be chance, but the next release
  should say 94–97%.
- [The comparison](comparison-with-other-evaluators.md#2-comparison) says TruLens's validation was "Not
  checked". Its maintainer Snowflake has published a benchmark, which I couldn't open (below).

## What I could not find or verify

- **A pass mark.** No standard or paper I read says what precision, recall or kappa a faithfulness checker
  needs.
- **The text of the ISO documents.** I saw abstracts only. Their content may ask for more than is said here.
- **The final version of NIST AI 800-2.** I read the January 2026 draft. I found no final text.
- **Later changes to the EU AI Act.** I read the text published in July 2024.
- **TruLens's accuracy.** Snowflake's page refused automated access. A search summary gave a kappa of 0.54 on
  LLM-AggreFact. I didn't confirm it.
- **Accuracy of Claude Haiku 5.5 as a faithfulness judge**, apart from our own runs.
- **How well any tool does on LLM-compiled Wikis.** I found no published result except ours.
- **Whether our human labels were swayed by the LLM's proposals.** It is likely from the research, but not
  measured here.

**Limits of the sources.** The 2026 study of 21 judges is a preprint, and tests preferences and correctness
more than faithfulness. Several others use 2023 and 2024 models. The rules from medicine and code analysis
are borrowed by analogy.

**How our numbers were made.** The 95% intervals are Wilson intervals. They treat Claims as independent, but
Claims in one Article resemble each other, so the real uncertainty is larger. Repeatability comes from the
`clean-findings.json.xz` files of the four sample runs in [docs/results](../results/README.md), without the
Structural Defects.
