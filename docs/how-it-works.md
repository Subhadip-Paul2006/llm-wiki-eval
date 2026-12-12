# How it works

This page explains how the evaluator reaches a Verdict, what it can get wrong, and how the Benchmark
scores it. For options and file formats, see the [reference](reference.md). For what it does well and what
to check by hand, see [Strengths and limits](strengths-and-limits.md).

## Two kinds of checks

Some problems can be found by comparing text: a link to a missing file, or a version number that is in
no source. `check` finds those. It is free, and gives the same answer every time.

Whether a sentence says what its source says takes judgment. `eval` asks an LLM, so it costs money and
can be wrong. That is why every Finding comes with the Article text, the reason, and the Raw Source
text it was judged against: you can check the judge.

An Article is judged only against the Raw Sources it links to. An Article with no Raw Link makes no
promise that could be tested, so `check` reports the missing link, and `eval` lists the Article as not judged.

## How a Claim is judged

1. Code numbers the Article's sentences. For each number, the LLM gives the Claims the sentence makes
   or says that there is nothing to check. Each Claim is tied to a quote from the sentence, which gives
   the line number. [Every sentence is accounted for](#every-sentence-is-accounted-for).
2. Each Claim is judged against each linked Raw Source separately, as Supported, Contradicted or Not
   Found. Claims that compare sources are the exception, described below.
3. The Verdicts together decide what is reported:

| Verdicts of the linked Raw Sources | Result |
| --- | --- |
| At least one Supported, none Contradicted | No Finding |
| One Supported, another Contradicted | Blended Contradiction, unless marked as disputed |
| None Supported, at least one Contradicted | Unsupported Claim |
| All Not Found | A second chance, described below |

An Article's Faithfulness Score is the share of its Claims that at least one linked Raw Source
supports. Claims that could not be judged are left out of it and counted beside it. It says nothing
about Omissions: material in a Raw Source that no Article carries is not measured.

### Every sentence is accounted for

The judge sees only Claims, so a mistake in a sentence that gave no Claim would go unnoticed. If the LLM
leaves out sentences, it is asked about all of them once more, in one call. What is still missing is
listed in the report as an Unchecked Sentence, with its line
([ADR 0006](adr/0006-extraction-accounts-for-every-sentence.md)).

Sentences that the LLM said have nothing to check, such as a question, are counted in the report and
listed in `findings.json`. The LLM can be wrong about that. So the report also lists those that hold a
number, inline code or a negation, for you to check. A link by itself is left out.

Quoted text, `Status` blocks, lists and footnotes are numbered like other text. Table rows are not: the
LLM is asked for their Claims, but a row it skips is not listed. Titles, metadata, headings and code
blocks are not checked.

If a Claim's quote is not in the Article, the whole sentence is taken as its quote. A Claim from a table
is then kept without a line.

### Lost details

A Claim can also leave out the one detail that is wrong. So code compares the words of each sentence
with its Claims, without an LLM. It looks for three things:

- **Numbers** in digits, also in dates and in names such as `V2`. "$5 million" and "$5M" are lost
  when the Claim says "$5". Without a currency sign, a lost letter is not noticed: "64K" may be kilobytes,
  and "5 m" meters. Nor is a scale that the Claim adds
- **Inline code**, however it is quoted or spaced. For a function such as `age(birthdate)`, the name is
  enough: the names of its parameters are not compared
- **Negations**, such as "not", "never" and "without"

Sentences that lost one join the same second call as those left out. If the new Claims lose a detail that
the first ones had, the first ones are kept. What is still lost is listed in the report as a Lost Detail,
with the line of its sentence.

**A sentence that is not listed may still have lost something.** A condition, a name or a number written
as a word is not looked for. The comparison also allows for rewording, such as "isn't" for "is not" or
"lacks" for "does not have", so it can miss a negation that was lost. A sentence that the LLM said has
nothing to check has no Lost Details, but is listed apart if it holds one of the three.

### When the LLM gives no usable answer

An answer can be cut off at 16,000 tokens, which include the LLM's thinking. Then the same question is
asked once more with room for up to 128,000 tokens, or 64,000 for a model without a price on record.
This happens to long Articles, so extracting their Claims can take three or four calls instead of two.

There is no usable answer if that one is cut off too, if an answer is refused or unreadable, or if a
question is too long for the LLM. The same question would probably fare the same, so it is not asked
again, not even when an interrupted run is resumed. What happens next depends on the question:

- **The first call that extracts Claims**: the Article is not judged.
- **The second call that extracts Claims**: the sentences left out stay unchecked, and the others keep
  their first Claims.
- **Any step of judging a Claim**: that Claim is not judged.

The report lists Articles and Claims that were not judged with the reason, and the rest of the Wiki is
judged as usual.

### Claims that compare sources

A Comparative Claim, such as "V1 and V2 describe the same API", is about two or more Raw Sources
together, so none of them can support it alone. The LLM marks such Claims when it extracts them.

When the Article links to two or more Raw Sources, a Comparative Claim is judged once, against all of
them together. It gets one Verdict: Supported gives no Finding, and Contradicted or Not Found gives an
Unsupported Claim marked as comparative. It gets no second chance, and it is never a Blended
Contradiction or a Misattributed Claim.

This judge has a prompt of its own, not DeepEval's
([ADR 0005](adr/0005-own-prompt-for-comparative-claims.md)), and also reads the Article's paragraph
around the Claim. It always sees the whole Raw Sources, even in the default mode. "V2 no longer
mentions the template" can't be judged from passages: the search may have failed to find the one that
mentions it.

When the Article links to one Raw Source, a Comparative Claim is judged against it like any other. If
it is Not Found, it is reported as an Unsupported Claim without a search of the other Raw Sources:
the Article compares with a source it doesn't link to.

### Disputed statements

When sources disagree, a good Article says so. A `Status: Disputed` block covers the block itself and
the paragraph or list directly above it, and a Claim it covers is not reported as a Blended
Contradiction. A Claim without a line can't be shown to be covered, so it is reported.

### The second chance

Not Found can mean that the search missed the right passage. Before it is reported, a Claim that is
Not Found everywhere is tried again:

1. The LLM rewords the Claim as a search query, and the linked Raw Sources are searched again. A
   passage that was already judged is not judged twice.
2. If it is still Not Found, the other Raw Sources are searched, and the Claim is judged against the 3
   best matches until one supports it.

If one does, the Claim is true but credited to the wrong source, so it is reported as a Misattributed
Claim. Otherwise it is an Unsupported Claim.

## How passages are found

Judging every Claim against whole Raw Sources is expensive, so by default the judge sees the title and
metadata header of the Raw Source plus its 3 best chunks, of about 1,000 characters each.

Two searches propose chunks. Keyword search (BM25) finds exact terms, such as package names. Search by
meaning (embeddings) finds paraphrases. The best result of each is always included, and Reciprocal
Rank Fusion, which combines the two rankings, picks the rest.

The judge sees a whole Raw Source when it has 3 chunks or fewer, or when no chunk shares a word with the
Claim. Otherwise a failed search would look like an Unsupported Claim.

The search through unlinked Raw Sources picks them by keyword alone, so that a large Wiki doesn't have
to be embedded in full.

Comparative Claims judged against several Raw Sources together skip all of this and
[see them whole](#claims-that-compare-sources).

`--full-context` skips it for every Claim and shows the judge each whole Raw Source.

Passages are the default, but they were not shown to be better. We skipped the paid run that would have
compared the two with today's extraction
([#76](https://github.com/amitbaz/llm-wiki-eval/issues/76)), because it could hardly have shown a
difference. With passages, the [last recorded run](results/README.md#the-new-extraction) on the sample
missed only 7 of 159 Planted Faults, in 6 Articles. Whole Raw Sources could have shown a gain
[larger than chance](#comparing-two-benchmarks) (p ≤ 0.05) only by gaining in all 6 and losing nowhere.

[ADR 0003](adr/0003-sqlite-not-vector-db.md) explains why the index is a local SQLite file.

## What leaves your machine

The Wiki's text and the prompts are sent to Anthropic, which judges the Claims. Embeddings are
computed on your CPU by `BAAI/bge-small-en-v1.5`, so no text goes to an embedding provider. That model
is for English. It is downloaded from Hugging Face on first use (about 70 MB) and then works offline;
`--full-context` doesn't need it.

Claims are judged through DeepEval's `FaithfulnessMetric`
([ADR 0002](adr/0002-deepeval-judge-via-private-hooks.md)), with its telemetry off, except for the
Comparative Claims judged against several Raw Sources together.

## What is cached

Claims are often judged against the same text. Judge prompts put that text before the Claim, so that
Anthropic can keep it in its
[prompt cache](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) and charge later
Claims less for it. For Claude Haiku, reading from the cache costs a tenth of the normal price, and
writing to it a quarter more than the normal price.

So only a text that at least two Claims of an Article are judged against is cached: a Raw Source given
whole, or a passage that several Claims have in common. Those Claims are judged one after another,
because the cache drops a text 5 minutes after its last use. `labels judge` does the same for the
Claims of a labels file.

A text can only be read from the cache once the first answer about it has begun. So when several LLM
calls are made at once, the first call with a text goes alone, and the others with that text wait for
its answer. No saving is lost, only a second or so per text, which calls about other texts fill. Texts
under 512 tokens are too short for the cache.

## Why the estimate is rough

The number of Claims is only known after the LLM has extracted them. The estimate assumes 1.5 per
sentence, list item or table row, as in the [last recorded run](results/README.md#the-new-extraction) on
the 33-Article sample. It also allows for, or assumes:

- the sentence numbers in the prompt, and a second call per Article about a fifth of its sentences, though
  that is only made when some were left out or lost a detail
- a second chance for 7% of the Claims: one call to reword the Claim, one for each linked Raw Source that
  is judged by its passages, and 3 for other Raw Sources
- 2.3 characters per token
- as many calls at once as `--concurrency` allows
- the 3 largest chunks of each Raw Source
- whole Raw Sources read from the cache, and 30% of the passages, since some Claims share one

The two shares of Claims are rounded up for each Article, so a short one gets more than its share.

For the sample it expects 1296 Claims and $1.05. The recorded run found 1279 Claims and cost $0.98. With
Claude Sonnet extracting, it expects $2.69 and the run cost $1.91, because Sonnet extracts fewer Claims.

**Your Wiki can differ from the sample.** More of its Claims may be Not Found, and each takes several
calls. When an Article links to two or more Raw Sources, the estimate takes 5% of its Claims to be
Comparative Claims: one call each instead of one per Raw Source, but with the whole text of all of
them. In the recorded run the share was 56 of 1247. A wiki whose Articles compare their sources more often
can cost more than the estimate says.

It leaves out:

- Claims judged against a whole Raw Source because no chunk shares a word with them
- the LLM's thinking, and asking again after a cut-off answer. For a long Article, this can make
  extracting the Claims cost several times what the estimate has for it
- the time to compute embeddings, which is free but runs at about 20 chunks a second on a laptop

## How the Benchmark is scored

`bench` knows the right answers because it plants the faults itself, without an LLM. Faults go only in
Articles that get judged, at most one per sentence:

| Planted Fault | What is done | Findings that can catch it |
| --- | --- | --- |
| Swapped literal | A number or date from the Raw Sources becomes one no file holds; once those run out, inline code becomes other inline code from the same Article | Unsupported Claim, literal not in Raw Sources |
| Invented claim | A sentence naming a city the Wiki never mentions is added | Unsupported Claim |
| Negated claim | A "not" is added or removed | Unsupported Claim |
| Blended contradiction | A statement that one linked Raw Source supports and another contradicts is added, from a file a human has verified | Blended Contradiction |

A Finding catches a fault when it is of a type in that row and its Article text overlaps the changed
words or the added sentence. When a Claim's quote was not in the Article, its Article text is the
whole sentence. The Claim must then also hold the changed words; otherwise it is neither a catch nor a
false alarm, since it may be about another part of the sentence.

A swapped literal found by the literal check counts as caught even when a broken LLM answer left its
Article not judged: that check calls no LLM, and it did find the fault.

Code can't write a contradiction, so `bench` takes them from the
[contradictions file](reference.md#contradictions-file)
([ADR 0010](adr/0010-planted-contradictions-from-a-verified-file.md)). Without one, none is planted and
this type is shown as `n/a`.

[Strengths and limits](strengths-and-limits.md#two-words-recall-and-precision) explains the two scores with
a spell checker as the example. Here they are counted so:

- **Recall** is the share of the faults caught.
- **Precision** is the share of the Findings in that row that are on a fault of that type. Findings on
  another type's fault are left out, and the rest are false alarms.

Two things make precision look worse than it is:

- An Unsupported Claim doesn't say which kind of fault it found, so a false one counts against all
  three types it could have reported.
- A real mistake already in the Wiki counts as a false alarm.

The unmodified copy is evaluated too, and everything reported on it is taken for a false alarm. A
Misattributed Claim catches no fault, since it says the Claim is true, but it counts as a false alarm
there.

### Where a miss was lost

For each missed fault, code compares the changed sentence with the Claims quoted from it: there was no
Claim, the Claims left out what was planted, or the judge accepted a Claim that holds it. No LLM is
asked, so some misses are marked as unclear: the Claim may say the same in other words, or its quote
was not found in the Article. A miss is marked as not judged when a broken LLM answer left the Article
or a Claim from the sentence without a Verdict. A missed contradiction is also unclear unless a Claim
has every word of the statement, since nothing shows on which part of it the Raw Sources disagree.

### Several seeds

Each seed plants its faults in a copy of its own, and the scores count the faults and Findings of all
copies together. The unmodified copy is the same for every seed, so it is judged once.

Contradictions are planted once, in the copy of the lowest seed. Planting them again for every seed
would count the same statement several times.

### Comparing two Benchmarks

`compare` asks one question: did overall recall change by more than luck would explain? Faults in one
Article resemble each other, so it counts each Article once, with its net change in faults caught over
all seeds.

If both versions were equally good, each Article's change could as well have gone the other way. The
**p-value** is the share of all combinations of directions that give a total at least as large as the
real one, up or down. This is called a sign-flip test. All combinations are counted, none are sampled,
so the same files always give the same value. At 0.05 or less, the difference is called larger than
chance.

When you read the answer, keep in mind:

- With fewer than 6 changed Articles, no difference can pass. More seeds don't help with that; more
  Articles do.
- "Not larger than chance" doesn't mean that the versions are equally good, only that these results
  don't show a difference.
- Results per fault type are shown but not tested. Testing each one separately would invite lucky
  results.
- False alarms are shown but not tested either. Check that a gain in recall wasn't paid for with more
  of them.

[Evaluating the evaluator](research/evaluating-the-evaluator.md) explains the choice of method.

### How Ragas is compared

Ragas gives one score per answer and doesn't say where the problem is. So each sentence that can hold
a fault is scored as an answer of its own, against the passages the retrieval mode finds for it. A
score below 1.0 flags the sentence. The flags are counted like this:

- A flagged sentence that overlaps a swapped literal, invented claim or negated claim catches it.
- Blended contradictions are shown as `n/a`, because Ragas can't report that sources disagree. A
  flagged sentence there is neither a catch nor a false alarm.
- Any other flagged sentence is a false alarm, and counts against all three types.
- On the unmodified copy, the false alarm rate is per sentence, not per Claim.
- A sentence Ragas gives no score, for example after a broken LLM answer, is left out of that rate. A
  fault in one counts as missed. `bench` shows how many there were.

Ragas runs after the evaluator's own scores are saved, so they are kept if it fails.
