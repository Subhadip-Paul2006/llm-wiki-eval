"""Finds the numbers, inline code and negations of a sentence that reach none of its Claims.

It compares words, without an LLM. Where a different wording may say the same, it errs towards not
reporting. Numbers written as words, conditions and all other details are not looked for.
"""

import re
from collections.abc import Iterable, Iterator, Sequence

from llm_wiki_eval.wiki.sentences import CODE_RE, mask_code, mask_links


def lost_details(sentence: str, claims: Iterable[str]) -> tuple[str, ...]:
    """Each as the sentence has it: numbers, then inline code, then negations."""
    claims = tuple(claims)
    prose = mask_links(mask_code(sentence))
    lost = [
        *_lost_numbers(prose, claims),
        *_lost_code(sentence, claims),
        *_lost_negations(prose, mask_links(sentence), claims),
    ]
    return tuple(dict.fromkeys(lost))


def details(sentence: str) -> tuple[str, ...]:
    """All that `lost_details` looks for."""
    return lost_details(sentence, ())


_NUMBER_RE = re.compile(
    r"(?P<version>(?<![A-Za-z])v|\bversion\s+)?"
    r"(?:(?P<date>(?<!\d)\d{4}-\d{2}(?:-\d{2})?(?![\d-]))"
    r"|(?P<number>\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)*)"
    r"(?:(?P<ordinal>st|nd|rd|th)\b|[\s-]?(?P<scale>thousand|million|billion|trillion|bn|tn|mm|[KMBT])\b)?)",
    re.IGNORECASE,
)
_CITATION_RE = re.compile(r"\[\d+\]")
_SCALES = {
    "k": 3, "thousand": 3, "m": 6, "million": 6, "b": 9, "bn": 9, "billion": 9, "trillion": 12,
    "mm": 6, "t": 12, "tn": 12,
}  # fmt: skip
"""Suffix -> how many zeros it stands for."""
_SCALE_LETTERS = frozenset(["k", "m", "mm", "b", "t"])
_CURRENCY_RE = re.compile(r"[$\u20ac\u00a3\u00a5]\s?$")
_RANGE_RE = re.compile(
    r"\s*(?:,|[-\u2013\u2014]|\b(?:to|and|or)\b)\s*(?:(?:and|or)\s+)?"
    r"(?:(?:over|about|around|nearly|almost|roughly|up to|more than)\s+)?[$\u20ac\u00a3\u00a5]?",
    re.IGNORECASE,
)
"""What stands between two numbers that share the scale of the second, as in "5 to 10 million"."""
_UNITS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen",
)  # fmt: skip
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORDINALS = (
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
)  # fmt: skip
_WORD_VALUES = {
    **{word: value for value, word in enumerate(_UNITS)},
    **{word: 10 * tens for tens, word in enumerate(_TENS, start=2)},
    **{
        f"{word}-{unit}": 10 * tens + value
        for tens, word in enumerate(_TENS, start=2)
        for value, unit in enumerate(_UNITS[1:10], start=1)
    },
}
_WORD_RE = re.compile(r"[a-z]+(?:-[a-z]+)?")
_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
)  # fmt: skip


def _plain(number: str) -> str:
    """Without thousands separators, leading zeros and a final ".0"."""
    number = re.sub(r"^0+(?=\d)", "", number.replace(",", ""))
    return number.removesuffix(".0") if number.count(".") == 1 else number


def _scaled(number: str, scale: str) -> str | None:
    """The number written out, such as 2500000 for "2.5 million"; None when that is no whole one."""
    whole, _, fraction = number.partition(".")
    zeros = _SCALES[scale.lower()]
    if "." in fraction or len(fraction) > zeros:
        return None
    return _plain(whole + fraction.ljust(zeros, "0"))


def _values(match: re.Match[str]) -> set[str]:
    """The ways to write what the match says, any of which a Claim may hold instead."""
    number = _plain(match["number"])
    if match["version"]:
        return {f"v{number}"}
    if match["ordinal"]:
        return {number, f"{number}th"}
    if match["scale"] and (scaled := _scaled(number, match["scale"])):
        return {number, scaled} if _may_be_a_unit(match) else {scaled}
    return {number}


def _may_be_a_unit(match: re.Match[str]) -> bool:
    """Whether the scale may be something else, such as the meters of "5 m", the kilobytes of "64K"
    or the millimeters of "5 mm". After a currency sign it can't be."""
    is_money = _CURRENCY_RE.search(match.string, 0, match.start())
    return match["scale"].lower() in _SCALE_LETTERS and not is_money


def numbers_in_words(text: str) -> set[str]:
    """In digits, those up to 99 that it has as words, such as "twelve"."""
    words = set(_WORD_RE.findall(text.lower()))
    return {str(_WORD_VALUES[word]) for word in words & _WORD_VALUES.keys()}


def _in_digits(text: str) -> str:
    """The text in lower case, with the numbers it has as words in digits: "5 million" for "five
    million" or "five-million", and "1 million" for "a million"."""

    def digits(match: re.Match[str]) -> str:
        word = match[0]
        first, _, rest = word.partition("-")
        if word in _WORD_VALUES:
            return str(_WORD_VALUES[word])
        return f"{_WORD_VALUES[first]} {rest}" if first in _WORD_VALUES and rest else word

    text = re.sub(r"\ban?(?=[\s-](?:thousand|million|billion|trillion)\b)", "one", text.lower())
    return _WORD_RE.sub(digits, text)


def _scaled_numbers(claim: str) -> Iterator[str]:
    """Those with a scale, also in words, written out. In "5 to 10 million" both have one."""
    text = _in_digits(claim)
    scale, start = None, 0
    for match in reversed(list(_NUMBER_RE.finditer(text))):
        shared = scale if _RANGE_RE.fullmatch(text, match.end(), start) else None
        scale, start = match["scale"] or shared, match.start()
        if scale and match["number"] and (scaled := _scaled(_plain(match["number"]), scale)):
            yield scaled


def _numbers_held(claim: str) -> set[str]:
    """Everything the Claim says in numbers, also in words, as `_values` gives it. One with a scale
    is held without it too: the sentence may have the scale elsewhere, as in "5 to 10 million"."""
    held = set(_scaled_numbers(claim))
    for match in _NUMBER_RE.finditer(claim):
        if match["date"]:
            held |= set(map(_plain, match["date"].split("-")))
            continue
        held |= _values(match)
        if match["scale"] and not match["version"]:
            held.add(_plain(match["number"]))
    if re.search(r"\b(?:versions|releases?)\b", claim, re.IGNORECASE):
        held |= {f"v{number}" for number in held if number[0].isdigit()}
    words = set(_WORD_RE.findall(claim.lower()))
    held |= {f"month {n}" for n, name in enumerate(_MONTHS, start=1) if {name, name[:3]} & words}
    held |= numbers_in_words(claim)
    held |= {f"{n}th" for n, word in enumerate(_ORDINALS, start=1) if word in words}
    return held


def _lost_numbers(prose: str, claims: Sequence[str]) -> Iterator[str]:
    """Those in digits, also in names such as "V2". A date may be worded differently."""
    held = set[str]().union(*map(_numbers_held, claims))
    for match in _NUMBER_RE.finditer(_CITATION_RE.sub("", prose)):
        if match["date"]:
            year, month, *day = map(_plain, match["date"].split("-"))
            if not {year, *day} <= held or not {month, f"month {month}"} & held:
                yield match["date"]
        elif not _values(match) & held:
            yield match[0]


_OPERATORS = r"<>=!+*/%&|^~#@?\\-"
_TOKEN_RE = re.compile(rf"[\w$]+|[{_OPERATORS}]+")
_BETWEEN_TOKENS = rf"[^\w${_OPERATORS}]*(?:\b(?:and|or|to|is|as|of)\b[^\w${_OPERATORS}]*)?"
_SIGNATURE_RE = re.compile(
    r"([\w.$]*[A-Za-z_$][\w$]*)\((?:(?!(?:true|false|null|none|undefined)\b)[A-Za-z_]\w*\??"
    r"(?:,\s*(?!\))|(?=\))))*\)",
    re.IGNORECASE,
)
"""A function with at most the names of its parameters, such as `age(birthdate)`."""


def _code_pattern(code: str) -> re.Pattern[str] | None:
    """Finds the names, numbers and operators of the code in order, however they are quoted, spaced
    or bracketed. None when it has none of them, such as `[]`."""
    signature = _SIGNATURE_RE.fullmatch(code)
    tokens: list[str] = []
    for token in _TOKEN_RE.findall(signature[1] if signature else code):
        edge = r"\w$" if re.match(r"[\w$]", token) else _OPERATORS
        tokens.append(rf"(?<![{edge}]){re.escape(token)}(?![{edge}])")
    return re.compile(_BETWEEN_TOKENS.join(tokens)) if tokens else None


def _lost_code(sentence: str, claims: Sequence[str]) -> Iterator[str]:
    """The parameters of a function are not compared, only its name."""
    for match in CODE_RE.finditer(sentence):
        pattern = _code_pattern(match[0].strip("`").strip())
        if pattern and not any(pattern.search(claim) for claim in claims):
            yield match[0]


_NEGATION_RE = re.compile(
    r"\b(?:not|no|none|nothing|nobody|nowhere|never|neither|nor|without|cannot)\b"
    r"|\b\w+n['\u2019]t\b",
    re.IGNORECASE,
)
_NO_NEGATION_RE = re.compile(
    r"\bnot (?:only|just|merely)\b|\b(?:whether|if) or not\b|\bor not\b(?=\W*$)|\bno\. ?\d",
    re.IGNORECASE,
)
_OTHER_NEGATION_RE = re.compile(
    r"\b(?:lack(?:s|ed|ing)?|un(?:able|available|supported|changed|necessary|known|affected|like"
    r"|likely|related)|impossible|invalid|incompatible|fail(?:s|ed)?|omit(?:s|ted)?|absent|missing"
    r"|exclud(?:e|es|ed|ing)|except|instead|rather than|prevent(?:s|ed)?|prohibit(?:s|ed)?"
    r"|forbid(?:s|den)?|avoid(?:s|ed)?|ignor(?:e|es|ed)|optional|differ(?:s|ent)?|only"
    r"|non-\w+)\b",
    re.IGNORECASE,
)
"""Words a Claim may have instead of a "not"."""


_FILLER_WORDS = frozenset(
    ["the", "any", "all", "yet", "been", "have", "has", "only", "and", "its", "that", "this"]
)

_STANDALONE_NEGATIONS = frozenset(["none", "nothing", "nobody", "nowhere"])
"""Unlike "not", these can be recognized in a Claim without the word that follows."""


def _lost_negations(prose: str, sentence: str, claims: Sequence[str]) -> Iterator[str]:
    """All when no Claim has a negation. When the Claims only have fewer, those whose next word is
    in no negated Claim: "not red and not blue" may have become "not red or blue"."""
    prose = _blanked(prose)
    negations = list(_NEGATION_RE.finditer(prose))
    if re.search(r"\bneither\b", prose, re.IGNORECASE):
        negations = [each for each in negations if each[0].lower() != "nor"]
    own_words = {each.lower() for each in _OTHER_NEGATION_RE.findall(prose)}
    negated: list[str] = []
    count = 0
    for claim in claims:
        text = _blanked(claim)
        others = [
            each for each in _OTHER_NEGATION_RE.findall(text) if each.lower() not in own_words
        ]
        if found := len(_NEGATION_RE.findall(text)) + len(others):
            count += found
            negated.append(claim.lower())
    if count >= len(negations):
        return
    for match in negations:
        following = _NEGATION_RE.sub("", sentence[match.end() :].lower())
        words = re.findall(r"\w{3,}", following)
        stem = next((word[:5] for word in words if word not in _FILLER_WORDS), "")
        alone = match[0].lower() if match[0].lower() in _STANDALONE_NEGATIONS else stem
        if not any(re.search(rf"\b(?:{stem}|{alone})", claim) for claim in negated):
            yield match[0]


def _blanked(text: str) -> str:
    """The text, as long as before, without what looks like a negation but is none."""
    return _NO_NEGATION_RE.sub(lambda match: " " * len(match[0]), text)
