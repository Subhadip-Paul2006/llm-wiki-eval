"""`eval` reports the numbers, inline code and negations that extraction lost."""

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import RAW, MakeWiki
from fakes import FakeLLM, providers_with, sentences_asked

from llm_wiki_eval.cli import evaluate, main

DIM = "The lamp does not dim below 5 volts unless `eco` is on."
BLUE = "The lamp is blue."
BARE = "The lamp dims."
PARTIAL = "The lamp does not dim below 5 volts."


def wiki_of(make_wiki: MakeWiki, *sentences: str) -> Path:
    article = "# Alpha\n\n> Raw: [one](../raw/one.md)\n\n" + "\n\n".join(sentences) + "\n"
    return make_wiki({"wiki/alpha.md": article, "raw/one.md": RAW})


def run(wiki: Path, out: Path, llm: FakeLLM) -> dict[str, Any]:
    """The only Article's result."""
    evaluate(wiki, providers=providers_with(llm), output_dir=out)
    [article] = json.loads((out / "findings.json").read_text(encoding="utf-8"))["articles"]
    return article


def extraction_prompts(llm: FakeLLM) -> list[str]:
    return [prompt for prompt in llm.prompts if "<article>\n" in prompt]


def claims_of(article: dict[str, Any]) -> list[str]:
    return [judged["claim"]["text"] for judged in article["claims"]]


def test_a_lost_detail_is_asked_about_in_the_same_call_as_a_skipped_sentence(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    llm = FakeLLM(
        claims={"# Alpha": [(BARE, DIM), (BLUE, BLUE)]},
        claims_again={"# Alpha": [(DIM, DIM), (BLUE, BLUE)]},
        skipped=(BLUE,),
    )

    article = run(wiki_of(make_wiki, DIM, BLUE), tmp_path / "out", llm)

    _, follow_up = extraction_prompts(llm)
    assert sentences_asked(follow_up, first=False) == {1: f"{DIM}\n", 2: BLUE}
    assert "<s1>5, `eco`, not\n" in follow_up
    assert claims_of(article) == [DIM, BLUE]
    assert article["sentences_with_lost_details"] == []


def test_no_second_call_when_every_detail_is_kept(make_wiki: MakeWiki, tmp_path: Path) -> None:
    llm = FakeLLM(claims={"# Alpha": [(DIM, DIM)]})

    run(wiki_of(make_wiki, DIM), tmp_path / "out", llm)

    assert len(extraction_prompts(llm)) == 1


def test_what_is_still_lost_is_listed(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    llm = FakeLLM(
        claims={"# Alpha": [(BARE, DIM), (BLUE, BLUE)]},
        claims_again={"# Alpha": [(PARTIAL, DIM)]},
    )

    main(
        ["eval", str(wiki_of(make_wiki, BLUE, DIM)), "-o", str(out), "--yes"],
        make_providers=lambda _: providers_with(llm),
    )

    [article] = json.loads((out / "findings.json").read_text(encoding="utf-8"))["articles"]
    assert len(extraction_prompts(llm)) == 2
    assert claims_of(article) == [BLUE, PARTIAL]
    assert article["sentences_with_lost_details"] == [
        {
            "text": DIM,
            "location": {"path": "wiki/alpha.md", "line": 7},
            "lost_details": ["`eco`"],
        }
    ]
    assert article["unchecked_sentences"] == []
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "- Sentences with Lost Details: 1\n" in report
    listed = report.split("## Lost Details\n")[1].split("\n## ")[0]
    assert f"- `wiki/alpha.md` (line 7): {DIM}\n  - Lost: `eco`" in listed
    assert "1 sentence with Lost Details. The report lists it.\n" in capsys.readouterr().out


def test_the_report_always_says_which_lost_details_it_cannot_show(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    run(
        wiki_of(make_wiki, DIM), tmp_path, FakeLLM(claims={"# Alpha": [(PARTIAL, DIM), (DIM, DIM)]})
    )

    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "## Lost Details" not in report
    assert "A lost condition" in report.split("## Not measured\n")[1]


@pytest.mark.parametrize("again", [[(BARE, DIM)], []], ids=["loses more", "nothing to check"])
def test_the_first_claims_stay_when_the_follow_up_loses_more(
    make_wiki: MakeWiki, tmp_path: Path, again: list[tuple[str, str]]
) -> None:
    llm = FakeLLM(claims={"# Alpha": [(PARTIAL, DIM)]}, claims_again={"# Alpha": again})

    article = run(wiki_of(make_wiki, DIM), tmp_path / "out", llm)

    assert len(extraction_prompts(llm)) == 2
    assert claims_of(article) == [PARTIAL]
    [listed] = article["sentences_with_lost_details"]
    assert listed["lost_details"] == ["`eco`"]


def test_the_first_claims_stay_when_the_follow_up_loses_another_detail(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    sentence, weight, parts = (
        "It has 5 parts and weighs 20 kg.",
        "It weighs 20 kg.",
        "It has 5 parts.",
    )
    llm = FakeLLM(
        claims={"# Alpha": [(weight, sentence)]}, claims_again={"# Alpha": [(parts, sentence)]}
    )

    article = run(wiki_of(make_wiki, sentence), tmp_path / "out", llm)

    assert len(extraction_prompts(llm)) == 2
    assert claims_of(article) == [weight]
    [listed] = article["sentences_with_lost_details"]
    assert listed["lost_details"] == ["5"]


LOST = [
    ("It has 5 parts.", ["It has parts."], ["5"]),
    ("It has 1 part.", ["V1 has a part."], ["1"]),
    ("The V2 docs add a part.", ["The docs add a part."], ["V2"]),
    ("It came out on 2024-12-30.", ["It came out in 2024."], ["2024-12-30"]),
    ("It costs 1,500 or 2.5 million.", ["It costs 1,500."], ["2.5 million"]),
    ("It costs $5 million.", ["It costs $5."], ["5 million"]),
    ("It costs $5 million.", ["It costs $5 billion."], ["5 million"]),
    ("It costs $5M.", ["It costs $5."], ["5M"]),
    ("It raised £5m.", ["It raised £5."], ["5m"]),
    ("It costs $5 M.", ["It costs $5."], ["5 M"]),
    ("It costs $2T.", ["It costs $2."], ["2T"]),
    ("It costs $2tn.", ["It costs $2bn."], ["2tn"]),
    ("Use `a >= 5` here.", ["Use a comparison here."], ["`a >= 5`"]),
    ("Use `a >= 5` here.", ["Use a > 5 here."], ["`a >= 5`"]),
    ("Use `contains` here.", ["Use notcontains here."], ["`contains`"]),
    ("Call `clear(true)` first.", ["Call clear first."], ["`clear(true)`"]),
    ("It isn\u2019t red.", ["It is red."], ["isn\u2019t"]),
    ("It works without power.", ["It works with power."], ["without"]),
    ("It is not red, and it never hums.", ["It is not red.", "It hums."], ["never"]),
    ("It is not red, has none and never hums.", ["It is not red.", "It hums."], ["none", "never"]),
    ("It has none, and it never hums.", ["It has none.", "It hums."], ["never"]),
    ("It cannot fail.", ["It can fail."], ["cannot"]),
]


@pytest.mark.parametrize(("sentence", "claims", "lost"), LOST)
def test_a_detail_in_no_claim_is_lost(
    make_wiki: MakeWiki, tmp_path: Path, sentence: str, claims: list[str], lost: list[str]
) -> None:
    llm = FakeLLM(claims={"# Alpha": [(claim, sentence) for claim in claims]})

    article = run(wiki_of(make_wiki, sentence), tmp_path, llm)

    assert [each["lost_details"] for each in article["sentences_with_lost_details"]] == [lost]


REWORDED = [
    ("It is not red.", ["It isn't red."]),
    ("It can't be red.", ["It cannot be red."]),
    ("It is not red and it is not blue.", ["It is not red or blue."]),
    ("It is not red and it is not blue.", ["It is neither red nor blue."]),
    ("It is neither red nor blue.", ["It isn't red.", "It isn't blue."]),
    ("V2 does not have a button.", ["V2 lacks a button."]),
    ("It is not only red but also blue.", ["It is red.", "It is blue."]),
    ("It has 5 parts and weighs 1,500 kg.", ["It has five parts.", "It weighs 1500 kg."]),
    ("It costs 2.5 million.", ["It costs 2,500,000."]),
    ("It costs 5 million.", ["It costs five million."]),
    ("It costs 1 million.", ["It costs a million."]),
    ("It costs 5 million dollars.", ["It is a 5-million-dollar lamp."]),
    ("It costs $5 million.", ["It costs $5M."]),
    ("It costs $5 million to $10 million.", ["It costs $5 to $10 million."]),
    ("It costs $5 million to $10 million.", ["It costs $5-10 million."]),
    ("It costs 5 million to 10 million.", ["It costs between five and ten million."]),
    ("It costs 5 to 10 million.", ["It costs 5 million to 10 million."]),
    ("It costs $2 trillion.", ["It costs $2T."]),
    ("It costs $5 million.", ["It costs $5MM."]),
    ("It grew from 5 million to 10 million.", ["It doubled from 5 to over 10 million."]),
    ("The limit is 64K.", ["The limit is 64 KB."]),
    ("A 10K race.", ["A 10-kilometer race."]),
    ("It is 5 m wide.", ["It is 5 meters wide."]),
    ("It took 5m.", ["It took 5 minutes."]),
    ("It is 5 K cold.", ["It is 5 kelvins cold."]),
    ("It is the 3rd one.", ["It is the third one."]),
    ("It came out on 2024-12-05.", ["It came out on December 5, 2024."]),
    ("It came out on December 5, 2024.", ["It came out on 2024-12-05."]),
    ("The V2 docs add a part.", ["Version 2 of the docs adds a part."]),
    ("Use `a >= 5` here.", ["Use a>=5 here."]),
    ('It takes `{ name, value }` and `"days"`.', ["It takes `{name, value}` and days."]),
    ("It sets `isAsync: true`.", ["It sets isAsync to true."]),
    ("`age(birthdate)` gives the age.", ["The age function gives the age."]),
    ("It is blue.[^1] See [the docs](https://x.org/v3/no.html).", ["It is blue.", "See the docs."]),
]


@pytest.mark.parametrize(("sentence", "claims"), REWORDED)
def test_harmless_rewording_is_not_reported(
    make_wiki: MakeWiki, tmp_path: Path, sentence: str, claims: list[str]
) -> None:
    llm = FakeLLM(claims={"# Alpha": [(claim, sentence) for claim in claims]})

    article = run(wiki_of(make_wiki, sentence), tmp_path, llm)

    assert len(extraction_prompts(llm)) == 1
    assert article["sentences_with_lost_details"] == []


def test_a_sentence_with_nothing_to_check_has_no_lost_details(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    question = "Why not use 5?"

    article = run(wiki_of(make_wiki, question), tmp_path, FakeLLM())

    assert [each["text"] for each in article["sentences_with_nothing_to_check"]] == [question]
    assert article["sentences_with_lost_details"] == []
