"""The words and numbers of the command line's output, and its plain-text form."""

import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from threading import Lock
from types import TracebackType
from typing import Self

from llm_wiki_eval.bench import (
    SIGNIFICANCE,
    BenchRun,
    Change,
    CleanScore,
    FaultScore,
    FaultType,
    JudgeResults,
    JudgeScore,
    LostAt,
    PlantedFault,
    RunComparison,
    describe_judge_score,
    percent,
)
from llm_wiki_eval.checks import COMPARATIVE_SHARE, NOT_FOUND_SHARE, Estimate
from llm_wiki_eval.cli.providers import Models, duration_seconds
from llm_wiki_eval.core import (
    ArticleResult,
    FindingsDocument,
    LLMUsage,
    NotJudgedArticle,
    RetrievalMode,
    RunUsage,
)
from llm_wiki_eval.retrieval import TOP_SOURCES

INTERRUPTED_RUN = (
    "An interrupted run is saved. Claims it judged are not judged again, so less is left "
    "than the estimate says."
)

HOW_TO_RESUME = "Claims judged so far are saved. Run the same command again to resume."

STOPPING = "Stopping: waiting a few seconds for LLM calls in progress. Ctrl-C again stops now."

ARTICLE_NOT_JUDGED = "Not judged: no usable LLM answer"


def tokens(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count / 1_000:.0f}K"
    return str(count)


def cost_text(estimate: Estimate, models: Models) -> str:
    cost = models.cost_usd(extraction=estimate.extraction_calls, judging=estimate.judging_calls)
    if cost is None:
        return f"unknown: no price on record for {' or '.join(models.without_price)}"
    return "under $0.01" if cost < 0.01 else f"about ${cost:,.2f}"


def dollars(cost: float | None) -> str:
    return "unknown" if cost is None else f"${cost:,.4f}"


def elapsed(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _input_text(usage: LLMUsage) -> str:
    read = usage.cache_read_tokens
    return f"{usage.input_tokens:,} input" + (f", {read:,} of it cached" if read else "")


def _estimated_input(estimate: Estimate) -> str:
    read = estimate.cache_read_tokens
    return f"{tokens(estimate.input_tokens)} input" + (
        f", {tokens(read)} of it cached" if read else ""
    )


def describe_actual(usage: RunUsage, articles: int, estimate: Estimate, models: Models) -> str:
    """The measured values, each beside its estimate."""
    return "\n".join(
        [
            "Actual:",
            f"  Articles:  {articles} (estimated {estimate.articles})",
            f"  Claims:    {usage.claims} (estimated about {estimate.claims})",
            f"  LLM calls: {usage.llm_calls} (estimated about {len(estimate.calls)}); "
            f"{_input_text(usage)}, {usage.output_tokens:,} output tokens "
            f"(estimated {tokens(estimate.input_tokens)}, {tokens(estimate.output_tokens)})",
            f"  Cost:      {dollars(usage.cost_usd)} (estimated {cost_text(estimate, models)})",
            f"  Duration:  {elapsed(usage.duration_seconds)} "
            f"(estimated {duration_text(duration_seconds(estimate))})",
        ]
    )


def duration_text(seconds: float) -> str:
    if seconds < 60:
        return "under a minute"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"about {minutes} minute{'' if minutes == 1 else 's'}"
    return f"about {seconds / 3600:.1f} hours"


def _expected_duration(estimate: Estimate) -> str:
    at_once = estimate.concurrency
    return duration_text(duration_seconds(estimate)) + (
        f", making up to {at_once} LLM calls at once" if at_once > 1 else ""
    )


def describe_estimate(estimate: Estimate, models: Models) -> str:
    return "\n".join(
        [
            f"Estimate for {models} (Claims guessed from sentences, before extraction):",
            f"  Articles:  {estimate.articles}",
            f"  Claims:    about {estimate.claims}",
            f"  LLM calls: about {len(estimate.calls)} ({_estimated_input(estimate)}, "
            f"{tokens(estimate.output_tokens)} output tokens)",
            f"  Cost:      {cost_text(estimate, models)}",
            f"  Duration:  {_expected_duration(estimate)}",
            f"  Assumed: {NOT_FOUND_SHARE:.0%} of the Claims are Not Found in their linked Raw "
            f"Sources, each taking up to {1 + TOP_SOURCES} more LLM calls plus one per linked Raw "
            "Source.",
            f"  Assumed: {COMPARATIVE_SHARE:.0%} of the Claims in an Article with two or more "
            "linked Raw Sources are Comparative Claims, each taking one LLM call with the whole "
            "text of all of them.",
        ]
    )


def counted(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def mode_name(mode: RetrievalMode) -> str:
    return mode.value.replace("_", " ")


def describe_gaps(document: FindingsDocument) -> list[str]:
    """What `eval` was asked to check but did not, a line for each kind."""
    lines = (
        _describe_not_judged(document),
        _describe_unchecked(document),
        _describe_lost_details(document),
    )
    return [line for line in lines if line]


def _describe_not_judged(document: FindingsDocument) -> str | None:
    """None when `eval` judged everything it was asked to."""
    claims = sum(article.unjudged_claims for article in document.articles)
    counts = ((len(document.articles_not_judged), "Article"), (claims, "Claim"))
    missing = ", ".join(counted(count, noun) for count, noun in counts if count)
    return f"Not judged: {missing}. The report says why." if missing else None


def _describe_unchecked(document: FindingsDocument) -> str | None:
    """None when `eval` accounted for every sentence."""
    count = sum(len(article.unchecked_sentences) for article in document.articles)
    listed = "it" if count == 1 else "them"
    sentences = counted(count, "Unchecked Sentence")
    return f"{sentences}. The report lists {listed}." if count else None


def _describe_lost_details(document: FindingsDocument) -> str | None:
    """None when none is known."""
    count = sum(len(article.sentences_with_lost_details) for article in document.articles)
    listed = "it" if count == 1 else "them"
    return (
        f"{counted(count, 'sentence')} with Lost Details. The report lists {listed}."
        if count
        else None
    )


def describe_judge_estimate(estimate: Estimate, models: Models, given: dict[str, int]) -> str:
    """`given` is how many Claims there are of each kind."""
    values = {
        **{name: str(count) for name, count in given.items() if count},
        "LLM calls": f"{len(estimate.calls)} ({_estimated_input(estimate)}, "
        f"{tokens(estimate.output_tokens)} output tokens)",
        "Cost": cost_text(estimate, models),
        "Duration": _expected_duration(estimate),
    }
    width = max(map(len, values)) + 2
    return "\n".join(
        [
            f"Estimate for {models} (each Claim is judged against whole Raw Sources):",
            *(f"  {f'{name}:':<{width}}{value}" for name, value in values.items()),
        ]
    )


class PrintedProgress:
    """Lines on stderr: a run to resume, one per Article as it starts and one when it is judged, and
    indexing: before the first Article, or in full-context mode when a search first needs it.

    The line of a judged Article names it, unless it is right below the one that does."""

    def __init__(self) -> None:
        self._printing = Lock()
        self._above: str | None = None
        """The Article that the last line says was started, if it does."""
        self._judged = 0
        self._total = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        pass

    def _print(self, line: str) -> None:
        with self._printing:
            self._above = None
            print(line, file=sys.stderr, flush=True)

    def judging(self, copy: str) -> None:
        """Told by `bench` which copy is judged next."""
        self._judged = 0
        self._print(f"Judging the {copy}")

    def interrupted_run_found(self) -> None:
        self._print(INTERRUPTED_RUN)

    def stopping(self) -> None:
        self._print(STOPPING)

    def indexing_started(self, raw_sources: int, cache_dir: Path) -> None:
        self._print(f"Indexing {counted(raw_sources, 'Raw Source')} in {cache_dir}...")

    def embedding_started(self, chunks: int) -> None:
        self._print(f"Embedding {counted(chunks, 'new chunk')} on this machine...")

    def indexing_done(self, raw_sources: int, indexed: int) -> None:
        self._print(f"Indexed {counted(raw_sources, 'Raw Source')} ({indexed} new or changed)")

    def article_started(self, path: str, number: int, total: int) -> None:
        with self._printing:
            self._above, self._total = path, total
            print(f"[{number}/{total}] {path}", file=sys.stderr, flush=True)

    def article_judged(self, result: ArticleResult, finding_count: int) -> None:
        unjudged = f"{result.unjudged_claims} not judged, " if result.unjudged_claims else ""
        score = result.faithfulness_score
        self._print_result(
            result.path,
            f"{counted(result.judged_claims, 'Claim')}, {unjudged}"
            f"{counted(finding_count, 'Finding')}, "
            f"Faithfulness Score {'n/a' if score is None else f'{score:.0%}'}",
        )

    def article_not_judged(self, article: NotJudgedArticle) -> None:
        self._print_result(article.path, ARTICLE_NOT_JUDGED)

    def article_done(self, path: str) -> None:
        pass

    def _print_result(self, path: str, result: str) -> None:
        with self._printing:
            self._judged += 1
            named = "" if self._above == path else f"{path} done ({self._judged}/{self._total}): "
            self._above = None
            print(f"      {named}{result}", file=sys.stderr, flush=True)


FAULT_NAMES = {
    FaultType.SWAPPED_LITERAL: "swapped literal",
    FaultType.INVENTED_CLAIM: "invented claim",
    FaultType.NEGATED_CLAIM: "negated claim",
    FaultType.BLENDED_CONTRADICTION: "blended contradiction",
}


_LOST_AT_NAMES = {
    LostAt.NO_CLAIM: "no Claim taken from the sentence",
    LostAt.DETAIL_LEFT_OUT: "planted detail left out of the Claim",
    LostAt.JUDGE_ACCEPTED: "Claim accepted by the judge",
    LostAt.NOT_JUDGED: "not judged, because of a broken LLM answer",
    LostAt.UNCLEAR: "unclear",
}


def fault_counts(score: FaultScore) -> tuple[str, str]:
    """The planted and the caught faults of a type; no number when none was planted."""
    return (str(score.planted), str(score.caught)) if score.planted else ("n/a", "n/a")


def describe_bench_run(run: BenchRun) -> str:
    """A table of the scores, then where misses were lost and the false alarms on the unmodified
    copy."""
    baseline = run.baseline
    rows = [f"  {'Planted Fault':<24}{'planted':>8}{'caught':>8}{'recall':>8}{'precision':>11}"]
    for fault_type, score in run.scores.items():
        planted, caught = fault_counts(score)
        rows.append(
            f"  {FAULT_NAMES[fault_type]:<24}{planted:>8}{caught:>8}"
            f"{percent(score.recall):>8}{percent(score.precision):>11}"
        )
    if baseline:
        recall, precision = f"  {baseline.name} recall", f"  {baseline.name} precision"
        rows[0] += recall + precision
        for number, fault_type in enumerate(run.scores, start=1):
            score = baseline.scores.get(fault_type)
            rows[number] += f"{percent(score.recall if score else None):>{len(recall)}}"
            rows[number] += f"{percent(score.precision if score else None):>{len(precision)}}"
    return "\n".join(
        [
            f"Retrieval: {mode_name(run.retrieval)}",
            *rows,
            *(f"  {line}" for line in (*describe_misses(run), *describe_unmodified_copy(run))),
        ]
    )


def describe_misses(run: BenchRun) -> list[str]:
    """How many faults the evaluator missed, then how many were lost at each step."""
    lost = Counter(outcome.lost_at for outcome in run.faults if outcome.lost_at)
    if not lost:
        return ["Missed faults: none"]
    return [
        f"Missed faults: {lost.total()}",
        *(f"  {lost[place]} {name}" for place, name in _LOST_AT_NAMES.items()),
    ]


def _describe_false_alarms(clean: CleanScore) -> str:
    alarms = ", ".join(
        f"{count} {detection.value.replace('_', ' ')}"
        for detection, count in clean.false_alarms.items()
    )
    return (
        f"{clean.flagged_claims} of {clean.claims} Claims flagged "
        f"({percent(clean.false_alarm_rate)}); false alarms: {alarms or 'none'}"
    )


def describe_unmodified_copy(run: BenchRun) -> list[str]:
    """What was flagged on the copy with no Planted Faults, and what a baseline left out."""
    clean, baseline = run.clean, run.baseline
    lines = [f"Unmodified copy: {_describe_false_alarms(clean)}"]
    if baseline:
        lines.append(
            f"Unmodified copy, {baseline.name}: {baseline.clean.flagged_sentences} of "
            f"{baseline.clean.sentences} sentences flagged "
            f"({percent(baseline.clean.false_alarm_rate)})"
        )
        if count := baseline.sentences_not_scored:
            lines.append(
                f"{baseline.name} gave no score for {counted(count, 'sentence')}. A Planted Fault "
                "in one counts as missed"
            )
    return lines


def describe_comparison(comparison: RunComparison) -> str:
    """Overall recall and whether its change is larger than chance, then what it is made of."""
    before, after = comparison.before, comparison.after
    modes = [mode_name(run.retrieval) for run in (before, after)]
    overall = comparison.overall
    return "\n".join(
        [
            f"Retrieval: {modes[0] if modes[0] == modes[1] else ' -> '.join(modes)}",
            f"  Overall recall: {_caught(overall.before, overall.planted)} before, "
            f"{_caught(overall.after, overall.planted)} after, net {_net(overall)} faults",
            *(f"  {line}" for line in _describe_chance(comparison)),
            "",
            *_describe_faults("gained", comparison.gained),
            *_describe_faults("lost", comparison.lost),
            "",
            "  False alarms on the unmodified copy",
            *(
                f"    {name}: {_describe_false_alarms(run.clean)}"
                for name, run in (("Before", before), ("After", after))
            ),
            "",
            *_change_table("Article", comparison.articles.items()),
            "",
            *_change_table(
                "Planted Fault",
                [(FAULT_NAMES[kind], change) for kind, change in comparison.types.items()],
            ),
            "  Overall recall decides. The fault types only show where the change comes from.",
        ]
    )


def _net(change: Change) -> str:
    return f"{change.net:+}" if change.net else "0"


def _caught(count: int, planted: int) -> str:
    return f"{count} of {planted} ({percent(count / planted)})"


def _describe_chance(comparison: RunComparison) -> list[str]:
    p_value, net = comparison.p_value, comparison.overall.net
    shown = "< 0.0001" if p_value < 0.0001 else f"= {p_value:.4f}"
    lines = [
        f"p {shown} (Article-level sign-flip test): if both versions were equally good, a "
        f"difference this large would appear in {_share(p_value)} of comparisons."
    ]
    if p_value <= SIGNIFICANCE:
        better = "after" if net > 0 else "before"
        lines.append(
            f"The difference is larger than chance (p <= {SIGNIFICANCE}): the {better} version "
            "catches more."
        )
        return lines
    lines.append(
        f"The difference is not larger than chance (p > {SIGNIFICANCE}): this does not show that "
        "either version catches more."
    )
    changed = comparison.changed_articles
    if net and changed < _FEWEST_ARTICLES:
        lines.append(
            f"Only {counted(changed, 'Article')} changed. No difference can pass "
            f"this test with fewer than {_FEWEST_ARTICLES}."
        )
    return lines


_FEWEST_ARTICLES = 6
"""With all changes in one direction, p is 2 / 2 ** Articles: 0.0625 for 5 and 0.03125 for 6."""


def _share(p_value: float) -> str:
    return "fewer than 0.1%" if p_value < 0.001 else f"{p_value:.1%}"


def _describe_faults(change: str, faults: Sequence[PlantedFault]) -> list[str]:
    return [
        f"  Faults {change}: {len(faults) or 'none'}",
        *(
            f"    {fault.location.path}:{fault.location.line} {FAULT_NAMES[fault.type]}, "
            f"seed {fault.seed}: {' '.join(fault.sentence.split())}"
            for fault in faults
        ),
    ]


def _change_table(heading: str, changes: Iterable[tuple[str, Change]]) -> list[str]:
    rows = list(changes)
    width = max(len(heading), *(len(name) for name, _ in rows)) + 2
    return [
        f"  {heading:<{width}}{'planted':>8}{'before':>8}{'after':>8}{'net':>6}",
        *(
            f"  {name:<{width}}{change.planted:>8}{change.before:>8}{change.after:>8}"
            f"{_net(change):>6}"
            for name, change in rows
        ),
    ]


def describe_llm_calls(run: BenchRun) -> list[str]:
    lines = [f"LLM calls: {describe_usage(run.usage)}"]
    if run.baseline:
        lines.append(f"LLM calls, {run.baseline.name}: {describe_usage(run.baseline.usage)}")
    return lines


def describe_judge_results(results: JudgeResults) -> list[list[str]]:
    """For each set of Claims, what it holds and how the judge did on it."""
    return [
        *([describe_labels(results.labels)] if results.labels else []),
        *([_describe_claims("RAGTruth sentences", results.ragtruth)] if results.ragtruth else []),
    ]


def describe_labels(labels: JudgeScore) -> list[str]:
    return _describe_claims("human-verified labels", labels)


def _describe_claims(name: str, score: JudgeScore) -> list[str]:
    verdicts = ", ".join(
        f"{count} {verdict.value.replace('_', ' ')}" for verdict, count in score.verdicts.items()
    )
    return [
        f"{score.claims} {name}: {verdicts}",
        *(f"  {line}" for line in describe_judge_score(score)),
    ]


def describe_findings(count: int, report: Path) -> str:
    return f"{count} {'finding' if count == 1 else 'findings'}. Report: {report}"


def describe_usage(usage: LLMUsage) -> str:
    return (
        f"{usage.llm_calls}; {_input_text(usage)}, {usage.output_tokens:,} output tokens; "
        f"cost {dollars(usage.cost_usd)}; {elapsed(usage.duration_seconds)}"
    )
