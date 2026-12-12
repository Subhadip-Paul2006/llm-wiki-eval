# Changelog

Changes that users of llm-wiki-eval will notice, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com), and versions follow
[Semantic Versioning](https://semver.org).

## Unreleased

### Added

- [Check whether you can trust it on your Wiki](docs/how-to/check-your-wiki.md) shows how to review
  a random sample of Findings and Claims the evaluator passed
  ([#92](https://github.com/amitbaz/llm-wiki-eval/issues/92)).

### Changed

- **The cost estimate is no longer too low.** It expects more Claims per sentence, and counts the calls
  that give a Claim that is Not Found a second chance. For the sample it says $1.05, and the recorded run
  cost $0.98. Before, it said $0.73. When Claude Sonnet extracts the Claims it is about 40% too high
  ([#80](https://github.com/amitbaz/llm-wiki-eval/issues/80)).

### Fixed

- `eval` no longer drops a good Claim when its second question about a sentence brings back one detail but
  loses another ([#80](https://github.com/amitbaz/llm-wiki-eval/issues/80)).
- `eval` notices when a number loses its scale, such as "$5 million" or "$5M" that becomes "$5" in the Claim
  ([#80](https://github.com/amitbaz/llm-wiki-eval/issues/80)).

## 0.2.0 - 2026-12-12

`eval` now accounts for every sentence of an Article, says what it could not judge, and makes several
LLM calls at once. New commands show how good the judge is and whether a change to the evaluator
helped. If you only use `check` and `eval`, no breaking change affects you.

### Breaking changes

- **`bench.json` and `answer-key.json` have `schema_version` 2.** `seed` is now `seeds`, a list. In scripts
  that read these files, replace `seed` with `seeds`. The new `compare` refuses files from 0.1.0, so run
  `bench` again to compare ([#64](https://github.com/amitbaz/llm-wiki-eval/issues/64)).
- **`bench` plants different faults.** It no longer deletes `Status: Disputed` blocks, which often left
  only true statements, and the same seed gives other faults than in 0.1.0. In scripts, replace the
  fault type `removed_disputed_block` with `blended_contradiction`. To plant faults of that type, pass
  `--contradictions`. Don't compare scores with those from 0.1.0
  ([#66](https://github.com/amitbaz/llm-wiki-eval/issues/66)).
- **`bench --labels` calls the LLM for your labels.** It compares the judge's Verdict with each label
  instead of only counting them, with at least one call per label. Leave out `--labels` to avoid the cost
  ([#67](https://github.com/amitbaz/llm-wiki-eval/issues/67)).
- **A labels file is refused when a label's Article links to no Raw Source**, since there is nothing to
  judge the Claim against. Remove such labels, or add a Raw Link to the Article
  ([#67](https://github.com/amitbaz/llm-wiki-eval/issues/67)).

### Added

- `eval` accounts for every sentence of an Article. The LLM is asked once more about sentences it
  skipped, and about numbers, inline code and negations that no Claim has. The report and
  `findings.json` list what is still missing as Unchecked Sentences and Lost Details. The report also
  lists sentences that the LLM said have nothing to check but that hold such a detail. Other lost
  details, such as a condition, are not found
  ([#73](https://github.com/amitbaz/llm-wiki-eval/issues/73),
  [#74](https://github.com/amitbaz/llm-wiki-eval/issues/74),
  [#58](https://github.com/amitbaz/llm-wiki-eval/issues/58)).
- `eval` says what it did not check. `report.md` and `findings.json` list the Articles that were not
  judged, with the reason, and show how many Claims were judged and supported beside each Faithfulness
  Score ([#60](https://github.com/amitbaz/llm-wiki-eval/issues/60)).
- `eval` and `bench` make up to 4 LLM calls at once, so they finish sooner at the same cost.
  `--concurrency` changes the number. When Anthropic is overloaded or you are over your rate limit, calls
  are made again for a few minutes before the run stops
  ([#79](https://github.com/amitbaz/llm-wiki-eval/issues/79)).
- `eval` and `bench` accept `--extraction-model`, to extract Claims with another model than the one that
  judges them. `--model` still sets both when it is the only one given
  ([#63](https://github.com/amitbaz/llm-wiki-eval/issues/63)).
- `labels judge` tests the judge alone: it compares its Verdict with each of your Labeled Claims and lists
  every disagreement ([#67](https://github.com/amitbaz/llm-wiki-eval/issues/67)). With `--ragtruth`, it
  uses 200 sentences from RAGTruth, in which people marked real LLM mistakes. Build that file first,
  [in a clone of the repository](ragtruth/README.md)
  ([#68](https://github.com/amitbaz/llm-wiki-eval/issues/68)).
- `compare` shows whether a change to the evaluator helped. It takes two `bench.json` files with the same
  Planted Faults, shows what was gained and lost, and says whether the difference is larger than chance. It
  calls no LLM ([#65](https://github.com/amitbaz/llm-wiki-eval/issues/65)).
- `bench --contradictions FILE` plants statements that one linked Raw Source supports and another
  contradicts. A human must verify each one. `contradictions validate` checks the file, and the
  `label-claims` skill can propose entries and open them for review
  ([#66](https://github.com/amitbaz/llm-wiki-eval/issues/66),
  [#71](https://github.com/amitbaz/llm-wiki-eval/issues/71)).
- `bench --seed` accepts several seeds, such as `1,2,3`. Each plants its own faults, and the unmodified copy
  is judged only once. `bench` also shows where each missed fault was lost, and `bench.json` lists the
  outcome of every Planted Fault ([#64](https://github.com/amitbaz/llm-wiki-eval/issues/64)).
- An interrupted `bench` resumes when you run the same command again, as `eval` already did. Ctrl-C now says
  how to resume, and exits with status 130
  ([#78](https://github.com/amitbaz/llm-wiki-eval/issues/78)).
- [Strengths and limits](docs/strengths-and-limits.md) says what the evaluator does well, where its limits
  are, and what to check by hand ([#58](https://github.com/amitbaz/llm-wiki-eval/issues/58)).

### Changed

- `eval` finds more Claims per Article, which takes more LLM calls, and the prompt for Comparative Claims
  changed. Expect other Findings and Faithfulness Scores than in 0.1.0
  ([#73](https://github.com/amitbaz/llm-wiki-eval/issues/73),
  [#62](https://github.com/amitbaz/llm-wiki-eval/issues/62)).
- Judge prompts about the same Raw Source text use Anthropic's prompt cache, which makes those calls
  cheaper. `usage` in the JSON output has two new fields, `cache_write_tokens` and `cache_read_tokens`
  ([#62](https://github.com/amitbaz/llm-wiki-eval/issues/62)).
- The sample wiki has 33 Articles on five topics instead of 6 on one, so `eval sample` costs more: $0.98 in
  the last recorded run ([#69](https://github.com/amitbaz/llm-wiki-eval/issues/69)).
- The [published results](docs/results/README.md) are new. The evaluator caught 152 of 159 Planted Faults on
  the sample and 156 of 161 on a second wiki that we don't tune on. Real mistakes are probably harder to
  find ([#72](https://github.com/amitbaz/llm-wiki-eval/issues/72),
  [#75](https://github.com/amitbaz/llm-wiki-eval/issues/75)).

### Fixed

- A cut-off, refused or unreadable LLM answer, or a question too long for the model, no longer stops `eval`
  or `bench`. After a cut-off answer, the question is asked once more with room for a longer one. What still
  fails is shown as not judged, with the reason, and is left out of the scores
  ([#61](https://github.com/amitbaz/llm-wiki-eval/issues/61),
  [#75](https://github.com/amitbaz/llm-wiki-eval/issues/75),
  [#58](https://github.com/amitbaz/llm-wiki-eval/issues/58)).
- Resuming `eval` no longer pays again for the first answers about a Claim that was cut short between two
  Raw Sources. A run that you interrupted with 0.1.0 starts over
  ([#58](https://github.com/amitbaz/llm-wiki-eval/issues/58)).
- Without an API key, `eval` and `bench` say to set `ANTHROPIC_API_KEY` and stop before they start, instead
  of showing a Python traceback ([#58](https://github.com/amitbaz/llm-wiki-eval/issues/58)).
- The cost estimate allows for Comparative Claims, which are judged against the whole text of all linked Raw
  Sources, and counts tokens, Claims and time the way recorded runs measured them
  ([#55](https://github.com/amitbaz/llm-wiki-eval/issues/55),
  [#62](https://github.com/amitbaz/llm-wiki-eval/issues/62)).
- `bench` no longer counts sentences that the Ragas baseline could not score as "not flagged". They are left
  out of its false alarm rate, and recorded as `sentences_not_scored`
  ([#58](https://github.com/amitbaz/llm-wiki-eval/issues/58)).

### Known issues

- The cost estimate is still too low: it says $0.73 for the sample wiki, and the last recorded run cost
  $0.98. Extraction can also drop a good Claim when it asks again, and can shorten "$5 million" to "$5"
  unnoticed ([#80](https://github.com/amitbaz/llm-wiki-eval/issues/80)).

## 0.1.0 - 2026-12-12

First release.

### Added

- `check` finds problems without calling an LLM: missing or broken links to Raw Sources, numbers,
  dates and quotes that the linked Raw Sources don't contain, unused Raw Sources, and an index that
  no longer matches its Articles.
- `eval` judges each Claim against the Raw Sources its Article links to, using an Anthropic model. It
  reports Unsupported Claims, Misattributed Claims and Blended Contradictions, and gives each Article
  a Faithfulness Score.
- `eval` prints a cost estimate and asks before it starts. `--dry-run` stops at the estimate, and
  `--articles` and `--max-articles` limit what is judged.
- An interrupted `eval` resumes where it stopped when you run it again.
- `bench` plants known faults in a copy of a Wiki and measures how many the evaluator catches, with
  an optional Ragas baseline.
- `labels validate` checks a file of human-verified Claims.
- `cache clear` removes the files the tool keeps in its cache.
- `--version` prints the installed version.
- Every run of `check` and `eval` writes `report.md` to read and `findings.json` for programs.

### Known issues

- The published results in `docs/results/` were recorded before Comparative Claims were judged in a
  new way, so this version's results will differ
  ([#49](https://github.com/amitbaz/llm-wiki-eval/issues/49)).
