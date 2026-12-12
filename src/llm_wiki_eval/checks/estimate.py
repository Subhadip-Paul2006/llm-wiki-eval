"""Which Articles a run judges, and what judging them is expected to take, before any LLM call."""

import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase

from llm_wiki_eval.checks.claims import (
    EXTRACT_PROMPT_CHARS,
    FOLLOW_UP_CHARS,
    REFORMULATE_PROMPT_CHARS,
)
from llm_wiki_eval.core import LLMCall, NotJudgedArticle, NotJudgedReason
from llm_wiki_eval.judge import COMPARE_PROMPT_CHARS, JUDGE_PROMPT_CHARS
from llm_wiki_eval.retrieval import TOP_SOURCES
from llm_wiki_eval.wiki import Article, RawSource, Wiki
from llm_wiki_eval.wiki.document import parse_document
from llm_wiki_eval.wiki.sentences import all_sentences

CLAIMS_PER_SENTENCE = 1.5
"""A sentence often holds more than one Claim. Unless they say otherwise, this and the numbers
below come from the `eval` of the 33-Article sample Wiki with Claude Haiku that docs/results
records: 1279 Claims from 856 sentences and table rows. Claude Sonnet extracted 1071."""
COMPARATIVE_SHARE = 0.05
"""The share of Claims taken to be comparative in an Article with two or more linked Raw Sources.
It was 56 of 1247."""
NOT_FOUND_SHARE = 0.07
"""The share of the other Claims taken to be Not Found in the linked Raw Sources, which are then
reworded and judged again. It was 81 of 1223, without those that were found the second time."""
SHARED_PASSAGE_SHARE = 0.3
"""The share of calls with a passage that find it in the cache, since Claims share passages. With
it, the estimate expects 4.1M input tokens to be read from the cache; it was 4.3M."""
CHARS_PER_TOKEN = 2.3
"""Of the prompts: Markdown and code take more tokens than plain English."""
EXTRACTED_TOKENS_PER_CLAIM = 80
"""A Claim and its quote, as structured output: 184 characters on average, and 210 with Claude
Sonnet. The LLM's thinking comes on top."""
SENTENCE_TOKENS = 15
"""What the answer about a sentence takes besides its Claims, as structured output."""
FOLLOW_UP_SHARE = 0.2
"""The share of an Article's sentences taken to need the follow-up call, for being left out or for a
lost detail. In the recorded Benchmark runs, up to 19% lost a detail, with a prompt that did not yet
ask to keep them. The call is expected for every Article with a sentence, though it is made only
when needed."""
VERDICT_TOKENS = 175
"""One verdict with its reason, as structured output. Judging only the Labeled Claims took 174 per
call."""
REWORDED_TOKENS = 100
"""A Claim reworded for search. A guess: the results don't tell these calls apart."""

_TABLE_RULE_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")


@dataclass(frozen=True)
class ArticleSelection:
    """Limits a run to some Articles. Unset fields do not limit it."""

    pattern: str | None = None
    """A glob matched against the Article's path from the Wiki root; `*` also matches `/`."""
    limit: int | None = None
    """The most Articles judged, in path order, after `pattern`."""


ALL_ARTICLES = ArticleSelection()


@dataclass(frozen=True)
class Estimate:
    """What a run is expected to take. Claims are guessed from sentences, not extracted."""

    articles: int
    claims: int
    judging_calls: tuple[LLMCall, ...]
    """All calls but those that extract Claims, which another model may make."""
    extraction_calls: tuple[LLMCall, ...] = ()
    concurrency: int = 1
    """The most LLM calls made at once."""

    @property
    def calls(self) -> tuple[LLMCall, ...]:
        return self.extraction_calls + self.judging_calls

    @property
    def input_tokens(self) -> int:
        return sum(call.input_tokens for call in self.calls)

    @property
    def cache_read_tokens(self) -> int:
        return sum(call.cache_read_tokens for call in self.calls)

    @property
    def output_tokens(self) -> int:
        return sum(call.output_tokens for call in self.calls)


def linked_raw_sources(article: Article, wiki: Wiki) -> tuple[str, ...]:
    """The Raw Sources the Article links to that exist, in link order, once each."""
    by_file = {raw.resolved: raw.path for raw in wiki.raw_sources}
    paths = [by_file[link.resolved] for link in article.raw_links if link.resolved in by_file]
    return tuple(dict.fromkeys(paths))


def _matching(wiki: Wiki, selection: ArticleSelection) -> list[Article]:
    return [
        article
        for article in wiki.articles
        if selection.pattern is None or fnmatchcase(article.path, selection.pattern)
    ]


def articles_to_judge(
    wiki: Wiki, selection: ArticleSelection = ALL_ARTICLES
) -> list[tuple[Article, tuple[str, ...]]]:
    """The selected Articles that link to an existing Raw Source, with those Raw Sources.

    Articles that link to none are not judged (docs/adr/0004).
    """
    judged = [
        (article, linked)
        for article in _matching(wiki, selection)
        if (linked := linked_raw_sources(article, wiki))
    ]
    return judged if selection.limit is None else judged[: selection.limit]


def articles_without_raw_source(
    wiki: Wiki, selection: ArticleSelection = ALL_ARTICLES
) -> list[NotJudgedArticle]:
    """The Articles matching the selection's pattern that link to no existing Raw Source.

    The selection's limit does not apply: it counts only Articles that can be judged.
    """
    return [
        NotJudgedArticle(
            path=article.path,
            reason=NotJudgedReason.NO_EXISTING_RAW_SOURCE
            if article.raw_links
            else NotJudgedReason.NO_RAW_LINK,
        )
        for article in _matching(wiki, selection)
        if not linked_raw_sources(article, wiki)
    ]


def _table_rows(article: Article) -> int:
    """Without the header of each table and the rule under it."""
    lines = [line for _, line in parse_document(article.text).body if line.lstrip().startswith("|")]
    return len(lines) - 2 * sum(1 for line in lines if _TABLE_RULE_RE.match(line))


def expected_claims(article: Article) -> int:
    """About how many Claims the Article holds, from its sentences, list items and table rows."""
    units = len(all_sentences(article)) + max(0, _table_rows(article))
    return math.ceil(units * CLAIMS_PER_SENTENCE)


def expected_tokens(chars: int) -> int:
    """About how many tokens a text of this many characters is."""
    return math.ceil(chars / CHARS_PER_TOKEN)


def _extraction_calls(article: Article, claims: int) -> Iterator[LLMCall]:
    """The call that extracts this many Claims, and the one that asks again about some sentences."""
    sentences = all_sentences(article)
    tags = len("<s12>") * len(sentences)
    chars = EXTRACT_PROMPT_CHARS + len(article.text) + tags
    output = claims * EXTRACTED_TOKENS_PER_CLAIM + len(sentences) * SENTENCE_TOKENS
    yield LLMCall(input_tokens=expected_tokens(chars), output_tokens=output)
    if sentences:
        asked_again = math.ceil(len(article.text) * FOLLOW_UP_SHARE)
        yield LLMCall(
            input_tokens=expected_tokens(chars + FOLLOW_UP_CHARS + asked_again),
            output_tokens=math.ceil(output * FOLLOW_UP_SHARE),
        )


def _judge_calls(
    count: int, shared_chars: int, claim_chars: int, *, whole: bool
) -> Iterator[LLMCall]:
    """Judging this many Claims against one Raw Source text, or passages as long when not `whole`.

    The prompt up to the Claim is cached. For a whole text, the first call writes it and the others
    read it. Of passages, `SHARED_PASSAGE_SHARE` are read; writing them is left out.
    """
    shared = expected_tokens(shared_chars)
    reads = count - 1 if whole else math.floor(count * SHARED_PASSAGE_SHARE)
    for number in range(count):
        is_read = number >= count - reads
        is_written = whole and number == 0 and reads > 0
        yield LLMCall(
            input_tokens=expected_tokens(shared_chars + claim_chars),
            output_tokens=VERDICT_TOKENS,
            cache_write_tokens=shared if is_written else 0,
            cache_read_tokens=shared if is_read else 0,
        )


def _second_chance_calls(
    count: int, linked_chars: list[int], other_chars: list[int], claim_chars: int
) -> Iterator[LLMCall]:
    """Rewording this many Claims that are Not Found, and judging each against the linked Raw
    Sources again and then against others."""
    for _ in range(count):
        yield LLMCall(
            input_tokens=expected_tokens(REFORMULATE_PROMPT_CHARS + claim_chars),
            output_tokens=REWORDED_TOKENS,
        )
    for chars in [*linked_chars, *other_chars]:
        yield from _judge_calls(count, JUDGE_PROMPT_CHARS + chars, claim_chars, whole=False)


def estimate(
    wiki: Wiki,
    selection: ArticleSelection,
    passage_chars: Callable[[RawSource], int],
) -> Estimate:
    """One extraction call per Article and its follow-up, then one judge call per Claim per linked
    Raw Source, and a second chance for `NOT_FOUND_SHARE` of the Claims.

    With two or more linked Raw Sources, `COMPARATIVE_SHARE` of the Claims take one call each
    instead, with the whole text of all of them.

    `passage_chars` gives the most characters of a Raw Source any other Claim is judged against.

    The second chance is taken to find other passages in the linked Raw Sources, except in those
    judged whole, and then to fail against the `TOP_SOURCES` longest of the others.
    """
    whole_chars = {raw.path: len(raw.text) for raw in wiki.raw_sources}
    judged_chars = {raw.path: passage_chars(raw) for raw in wiki.raw_sources}
    to_judge = articles_to_judge(wiki, selection)
    extraction_calls: list[LLMCall] = []
    judging_calls: list[LLMCall] = []
    claims = 0
    for article, linked in to_judge:
        expected = expected_claims(article)
        claims += expected
        extraction_calls.extend(_extraction_calls(article, expected))
        claim_chars = len(article.text) // max(expected, 1)
        comparative = math.ceil(expected * COMPARATIVE_SHARE) if len(linked) > 1 else 0
        all_chars = sum(whole_chars[path] for path in linked)
        judging_calls.extend(
            _judge_calls(comparative, COMPARE_PROMPT_CHARS + all_chars, claim_chars, whole=True)
        )
        for path in linked:
            judging_calls.extend(
                _judge_calls(
                    expected - comparative,
                    JUDGE_PROMPT_CHARS + judged_chars[path],
                    claim_chars,
                    whole=judged_chars[path] == whole_chars[path],
                )
            )
        others = sorted(judged_chars[path] for path in judged_chars.keys() - set(linked))
        judging_calls.extend(
            _second_chance_calls(
                math.ceil((expected - comparative) * NOT_FOUND_SHARE),
                [judged_chars[path] for path in linked if judged_chars[path] < whole_chars[path]],
                others[-TOP_SOURCES:],
                claim_chars,
            )
        )
    return Estimate(
        articles=len(to_judge),
        claims=claims,
        judging_calls=tuple(judging_calls),
        extraction_calls=tuple(extraction_calls),
    )
