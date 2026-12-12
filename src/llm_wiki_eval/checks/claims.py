"""Extracts Claims from an Article, each anchored to the Article text it came from, and rewords them
for search."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

from pydantic import BaseModel

from llm_wiki_eval.checks.details import lost_details
from llm_wiki_eval.core import (
    LLM,
    ArticleSentence,
    BrokenAnswerError,
    Claim,
    Location,
    SentenceWithLostDetails,
)
from llm_wiki_eval.wiki import Article
from llm_wiki_eval.wiki.document import parse_document
from llm_wiki_eval.wiki.sentences import all_sentences

_EXTRACT_PROMPT = """You split a wiki article into claims.

A claim is one self-contained factual assertion: it names what it is about instead of using
pronouns, so it can be checked on its own.

Each sentence of the article has its number in front of it, such as <s12>. Give one entry in
`sentences` for every number, in order, without skipping any. An entry holds either all claims its
sentence makes, with `nothing_to_check` false, or no claims, with `nothing_to_check` true. Only a
sentence that asserts nothing has nothing to check, such as a question, a lead-in to a list or a
link to further reading. A sentence that seems obvious, wrong or said before still has claims. If a
number stands in the middle of a sentence, give the claims at the number the sentence starts with.

The claims of a sentence together keep every number, date, condition, negation and code name in it,
as the article has them, even if they look wrong. "The lamp does not dim below 5 volts unless
`eco` is on" loses its meaning without "not", "5 volts" or "unless `eco` is on".

Table rows have no number. Give their claims in `table_claims`. Take no claims from the title,
headings, metadata, code blocks or link targets.

For each claim, give `article_quote`: the shortest span of its sentence that states it, copied
character for character, without changing case, punctuation or spacing, and without the number.

Also give `comparative`: whether the claim is about how two or more sources (such as two versions of
the docs, or two guides) relate to each other. To decide, look at the words of the claim alone, not
at the text around it, and ask: could someone who reads only one of the sources confirm it?
- If they could, `comparative` is false. A claim that says what one source says, has or shows is
  false, even if it names that source or its version, and even if the article contrasts it with
  another source in the next words. "The V2 manual says the lamp is dimmable" is false.
- If they would have to read the other source too, it is true, whether or not the article links to
  all of them. The claim then says that sources agree, differ or both contain something, or that one
  adds, replaces, extends, drops or no longer mentions something. "The V2 manual adds a dimmable
  lamp" and "Both manuals show a lamp" are true.

Article:
<article>
{article}
</article>
"""

_FOLLOW_UP = """
You answered this before, but left out some sentences, or details of them. Give entries in
`sentences` for these numbers only, one for each:
<left_out>
{left_out}
</left_out>
"""
"""Follows the extraction prompt. The answer is wanted without `table_claims`."""

_LOST_DETAILS = """
For these numbers you gave claims, but none of them has the details listed here. Give all claims of
the sentence again, not only new ones, and keep each detail as the sentence has it:
<lost_details>
{lost_details}
</lost_details>
"""
"""Follows `_FOLLOW_UP` when some of its sentences are there for a lost detail."""

_REFORMULATE_PROMPT = """A keyword search of a wiki's raw sources (transcripts, posts, docs
pages) found nothing that backs up the claim below. The raw sources may word it differently.

Give `query`: the words to search for instead. Keep names, numbers and versions from the claim, and
add synonyms and the words a speaker or author would likely use. No operators or quotes.

Claim: {claim}
"""

EXTRACT_PROMPT_CHARS = len(_EXTRACT_PROMPT.format(article=""))
FOLLOW_UP_CHARS = len(_FOLLOW_UP.format(left_out="") + _LOST_DETAILS.format(lost_details=""))
"""The extraction prompt without the Article, and what the follow-up adds to it without the
sentences it asks about, for cost estimates."""
REFORMULATE_PROMPT_CHARS = len(_REFORMULATE_PROMPT.format(claim=""))


def claim_prompts() -> tuple[str, ...]:
    """Every prompt of this module. A run does not resume from one that used others."""
    return _EXTRACT_PROMPT, _FOLLOW_UP, _LOST_DETAILS, _REFORMULATE_PROMPT


class _ExtractedClaim(BaseModel):
    claim: str
    article_quote: str
    comparative: bool


class _SentenceAnswer(BaseModel):
    number: int
    nothing_to_check: bool
    claims: list[_ExtractedClaim]


class _FollowUpAnswer(BaseModel):
    sentences: list[_SentenceAnswer]


class _ExtractionAnswer(_FollowUpAnswer):
    table_claims: list[_ExtractedClaim]


@dataclass(frozen=True)
class Extracted:
    """What the LLM answered about an Article so far."""

    by_sentence: dict[int, tuple[Claim, ...]]
    """The Claims of each sentence by its number, counted from 1; none for one with nothing to
    check. A sentence the LLM left out is not in it."""
    other_claims: tuple[Claim, ...] = ()
    """Those of tables, whose rows have no number."""

    @property
    def claims(self) -> tuple[Claim, ...]:
        """In the order of the sentences, then those of tables."""
        numbered = (claim for _, claims in sorted(self.by_sentence.items()) for claim in claims)
        return (*numbered, *self.other_claims)


class _Reformulated(BaseModel):
    query: str


def reformulate(llm: LLM, claim: Claim) -> str:
    """A search query for the Claim in other words than its own."""
    prompt = _REFORMULATE_PROMPT.format(claim=claim.text)
    return llm.generate(prompt, _Reformulated).query.strip() or claim.text


def _quote_pattern(quote: str) -> re.Pattern[str] | None:
    """Finds the quote, matching runs of whitespace loosely."""
    words = quote.split()
    return re.compile(r"\s+".join(map(re.escape, words))) if words else None


def _line_at(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def line_of(text: str, quote: str) -> int | None:
    """The line the quote starts on, matching runs of whitespace loosely.

    Claims come from the body, so a match there wins over one in the title or metadata header.
    """
    pattern = _quote_pattern(quote)
    if pattern is None:
        return None
    lines = [_line_at(text, match.start()) for match in pattern.finditer(text)]
    body = {number for number, _ in parse_document(text).body}
    return next((line for line in lines if line in body), lines[0] if lines else None)


class ClaimExtractor:
    """Asks the LLM for the Claims of every sentence of an Article, and anchors each Claim to the
    Article text it came from."""

    def __init__(self, llm: LLM, article: Article) -> None:
        self._llm = llm
        self._article = article
        self._sentences = dict(enumerate(all_sentences(article), start=1))

    def extract(self) -> Extracted:
        """The answer to the first call, which may leave out sentences."""
        answer = self._llm.generate(self._prompt(), _ExtractionAnswer)
        known = [each for each in answer.sentences if each.number in self._sentences]
        unknown = [each for each in answer.sentences if each.number not in self._sentences]
        others = [*(claim for each in unknown for claim in each.claims), *answer.table_claims]
        return Extracted(self._by_sentence(known), tuple(map(self._unnumbered, others)))

    def left_out(self, extracted: Extracted) -> list[int]:
        """The numbers of the sentences the LLM has not answered about."""
        return [number for number in self._sentences if number not in extracted.by_sentence]

    def lost_details(self, extracted: Extracted) -> dict[int, tuple[str, ...]]:
        """The details that reached no Claim, by the number of their sentence. One said to have
        nothing to check has none."""
        return {
            number: lost
            for number, claims in sorted(extracted.by_sentence.items())
            if claims and (lost := self._lost(number, claims))
        }

    def needs_follow_up(self, extracted: Extracted) -> bool:
        return bool(self.left_out(extracted) or self.lost_details(extracted))

    def follow_up(self, extracted: Extracted) -> Extracted:
        """What was extracted, with the answer to one more call about the sentences left out and
        those that lost a detail.

        When that answer is broken, nothing changes: the Claims of the first are still good. So are
        those of a sentence for which the new ones lose a detail that the first had.
        """
        lost = self.lost_details(extracted)
        asked = sorted([*self.left_out(extracted), *lost])
        listed = "\n".join(f"<s{number}>{self._text(number)}" for number in asked)
        prompt = self._prompt() + _FOLLOW_UP.format(left_out=listed)
        if lost:
            details = "\n".join(f"<s{number}>{', '.join(each)}" for number, each in lost.items())
            prompt += _LOST_DETAILS.format(lost_details=details)
        try:
            answer = self._llm.generate(prompt, _FollowUpAnswer)
        except BrokenAnswerError:
            return extracted
        answered = self._by_sentence([each for each in answer.sentences if each.number in asked])
        found = {
            number: claims
            for number, claims in answered.items()
            if number not in lost
            or (claims and set(self._lost(number, claims)) <= set(lost[number]))
        }
        return replace(extracted, by_sentence={**extracted.by_sentence, **found})

    def sentences(self, numbers: Iterable[int]) -> tuple[ArticleSentence, ...]:
        """These sentences as the report gives them, in order."""
        return tuple(
            ArticleSentence(text=self._text(number), location=self._location(number))
            for number in sorted(numbers)
        )

    def sentences_with_lost_details(
        self, extracted: Extracted
    ) -> tuple[SentenceWithLostDetails, ...]:
        return tuple(
            SentenceWithLostDetails(
                text=self._text(number), location=self._location(number), lost_details=lost
            )
            for number, lost in self.lost_details(extracted).items()
        )

    def _lost(self, number: int, claims: Iterable[Claim]) -> tuple[str, ...]:
        return lost_details(self._text(number), (claim.text for claim in claims))

    def _prompt(self) -> str:
        """The extraction prompt, with each sentence's number in front of it."""
        pieces: list[str] = []
        copied = 0
        for number, sentence in self._sentences.items():
            pieces += [self._article.text[copied : sentence.start], f"<s{number}>"]
            copied = sentence.start
        numbered = "".join([*pieces, self._article.text[copied:]])
        return _EXTRACT_PROMPT.format(article=numbered)

    def _text(self, number: int) -> str:
        sentence = self._sentences[number]
        return self._article.text[sentence.start : sentence.end]

    def _location(self, number: int) -> Location:
        line = _line_at(self._article.text, self._sentences[number].start)
        return Location(path=self._article.path, line=line)

    def _by_sentence(self, answers: list[_SentenceAnswer]) -> dict[int, tuple[Claim, ...]]:
        """Without the sentences for which neither a Claim was given nor that there is none."""
        found: dict[int, tuple[Claim, ...]] = {}
        for answer in answers:
            claims = tuple(
                self._numbered(answer.number, item) for item in answer.claims if item.claim.strip()
            )
            if claims or answer.nothing_to_check:
                found[answer.number] = (*found.get(answer.number, ()), *claims)
        return found

    def _numbered(self, number: int, item: _ExtractedClaim) -> Claim:
        """Anchored to its quote, or to the whole sentence when the quote is not verbatim."""
        text, sentence = self._article.text, self._sentences[number]
        quote = _NUMBER_RE.sub("", item.article_quote)
        pattern = _quote_pattern(quote)
        match = pattern.search(text, sentence.start) if pattern else None
        if match and match.start() < sentence.end:
            location = Location(path=self._article.path, line=_line_at(text, match.start()))
        elif (line := line_of(text, quote)) is not None:
            location = Location(path=self._article.path, line=line)
        else:
            claim = _claim(item, self._text(number), self._location(number))
            return claim.model_copy(update={"sentence_quoted_instead": True})
        return _claim(item, quote, location)

    def _unnumbered(self, item: _ExtractedClaim) -> Claim:
        """Without a line when its quote is not verbatim."""
        quote = _NUMBER_RE.sub("", item.article_quote)
        line = line_of(self._article.text, quote)
        return _claim(item, quote, Location(path=self._article.path, line=line))


_NUMBER_RE = re.compile(r"<s\d+>")
"""A sentence's number in the prompt, which a quote may hold by mistake."""


def _claim(item: _ExtractedClaim, quote: str, location: Location) -> Claim:
    return Claim(
        text=item.claim, article_quote=quote, location=location, comparative=item.comparative
    )
