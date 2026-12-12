"""`eval` shows an estimate and asks before it spends on LLM calls."""

import json
import lzma
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from conftest import RAW, MakeWiki
from fakes import FakeLLM, providers_with
from pydantic import BaseModel

from llm_wiki_eval.checks import ArticleSelection, Estimate
from llm_wiki_eval.cli import check, evaluate, main
from llm_wiki_eval.cli.providers import PRICES, AnthropicLLM, Models, cost_usd
from llm_wiki_eval.core import BrokenAnswerError, LLMCall, NotJudgedReason
from llm_wiki_eval.judge import JUDGE_PROMPT_CHARS, Judge

LINKED = "# {title}\n\n> Raw: [w](../raw/here.md)\n\nWidgets are blue. Widgets are round.\n"


def two_articles(make_wiki: MakeWiki) -> Path:
    return make_wiki(
        {
            "wiki/alpha.md": LINKED.format(title="Alpha"),
            "wiki/beta.md": LINKED.format(title="Beta"),
            "wiki/unlinked.md": "# Gamma\n\nNo sources.\n",
            "raw/here.md": RAW,
        }
    )


def never_asked(prompt: str) -> bool:
    raise AssertionError(f"asked {prompt!r}")


def answering(answer: bool, asked: list[str]) -> Callable[[str], bool]:
    def ask(prompt: str) -> bool:
        asked.append(prompt)
        return answer

    return ask


def test_dry_run_shows_the_estimate_and_makes_no_llm_call(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    llm = FakeLLM()

    status = main(
        ["eval", str(two_articles(make_wiki)), "-o", str(tmp_path / "out"), "--dry-run"],
        make_providers=lambda _: providers_with(llm),
        ask=never_asked,
    )

    out = capsys.readouterr().out
    assert status == 0
    assert llm.calls == 0
    assert not (tmp_path / "out").exists()
    assert "Articles:  2" in out
    assert "Claims:    about 6" in out
    assert "Cost:      under $0.01" in out
    assert "Duration:  under a minute" in out
    assert "Assumed: 5% of the Claims" in out
    assert "Dry run" in out


def test_asks_before_judging_and_judges_nothing_when_declined(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    llm = FakeLLM()
    asked: list[str] = []

    status = main(
        ["eval", str(two_articles(make_wiki)), "-o", str(tmp_path / "out")],
        make_providers=lambda _: providers_with(llm),
        ask=answering(False, asked),
    )

    assert status == 1
    assert len(asked) == 1
    assert llm.calls == 0
    assert not (tmp_path / "out").exists()
    assert "--yes" in capsys.readouterr().err


def test_judges_once_confirmed(make_wiki: MakeWiki, tmp_path: Path) -> None:
    llm = FakeLLM()
    asked: list[str] = []

    status = main(
        ["eval", str(two_articles(make_wiki)), "-o", str(tmp_path / "out")],
        make_providers=lambda _: providers_with(llm),
        ask=answering(True, asked),
    )

    assert status == 0
    assert len(asked) == 1
    assert llm.calls > 0
    assert (tmp_path / "out" / "report.md").is_file()


def test_yes_skips_the_confirmation(make_wiki: MakeWiki, tmp_path: Path) -> None:
    llm = FakeLLM()

    status = main(
        ["eval", str(two_articles(make_wiki)), "-o", str(tmp_path / "out"), "--yes"],
        make_providers=lambda _: providers_with(llm),
        ask=never_asked,
    )

    assert status == 0
    assert llm.calls > 0


def test_does_not_ask_when_there_is_nothing_to_judge(make_wiki: MakeWiki, tmp_path: Path) -> None:
    wiki = make_wiki({"wiki/unlinked.md": "# Gamma\n\nNo sources.\n"})

    status = main(
        ["eval", str(wiki), "-o", str(tmp_path / "out")],
        make_providers=lambda _: providers_with(FakeLLM()),
        ask=never_asked,
    )

    assert status == 0


def test_articles_glob_and_max_articles_limit_the_run(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki = two_articles(make_wiki)

    def judged(*flags: str) -> list[str]:
        main(
            ["eval", str(wiki), "-o", str(tmp_path / "out"), "--yes", *flags],
            make_providers=lambda _: providers_with(FakeLLM()),
        )
        return [line for line in capsys.readouterr().err.splitlines() if line.startswith("[")]

    assert judged("--articles", "wiki/b*") == ["[1/1] wiki/beta.md"]
    assert judged("--max-articles", "1") == ["[1/1] wiki/alpha.md"]
    assert judged("--articles", "wiki/*.md", "--max-articles", "5") == [
        "[1/2] wiki/alpha.md",
        "[2/2] wiki/beta.md",
    ]


def test_max_articles_must_be_positive(make_wiki: MakeWiki) -> None:
    with pytest.raises(SystemExit):
        main(["eval", str(make_wiki({})), "--max-articles", "0"])


def estimate_of(wiki: Path, output_dir: Path, pattern: str | None = None) -> Estimate:
    """The estimate `eval` asks to confirm, which is then declined."""
    seen: list[Estimate] = []

    def decline(estimate: Estimate) -> bool:
        seen.append(estimate)
        return False

    document = evaluate(
        wiki,
        providers=providers_with(FakeLLM()),
        output_dir=output_dir,
        selection=ArticleSelection(pattern=pattern),
        confirm=decline,
    )

    assert document is None
    [estimate] = seen
    return estimate


def test_estimate_counts_articles_claims_and_calls(make_wiki: MakeWiki, tmp_path: Path) -> None:
    wiki = make_wiki(
        {
            "wiki/alpha.md": (
                "# Alpha\n\n> Raw: [w](../raw/here.md)\n\n"
                "## Colour\n\nWidgets are blue. They are round!\n\n"
                "- Gadgets are red.\n- Gizmos are green.\n\n"
                "```\ncode is not prose.\n```\n"
            ),
            "wiki/beta.md": LINKED.format(title="Beta"),
            "raw/here.md": RAW,
        }
    )

    estimate = estimate_of(wiki, tmp_path / "out", "wiki/alpha.md")

    assert estimate.articles == 1
    # Four sentences or list items, about 1.5 Claims each.
    assert estimate.claims == 6
    # The extraction and its follow-up, then each Claim judged against the one linked Raw Source.
    # One Claim is Not Found and reworded, but there is nothing else to judge it against.
    assert len(estimate.calls) == 2 + 6 + 1
    extraction, follow_up = estimate.extraction_calls
    assert follow_up.input_tokens > extraction.input_tokens
    assert 0 < follow_up.output_tokens < extraction.output_tokens / 2
    assert estimate.input_tokens > 6 * JUDGE_PROMPT_CHARS // 4


SAMPLE = Path(__file__).parent.parent / "sample"


RECORDED = SAMPLE.parent / "docs/results/new-extraction"


def recorded_usage(run: str) -> dict[str, Any]:
    with lzma.open(RECORDED / run / "clean-findings.json.xz", "rt", encoding="utf-8") as file:
        return json.load(file)["usage"]


def test_estimate_is_close_to_the_recorded_run_of_the_sample(tmp_path: Path) -> None:
    usage = recorded_usage("sample-haiku-fixed")

    estimate = estimate_of(SAMPLE, tmp_path / "out")

    for expected, measured in (
        (estimate.claims, usage["claims"]),
        (len(estimate.calls), usage["llm_calls"]),
        (estimate.input_tokens, usage["input_tokens"]),
    ):
        assert measured <= expected <= 1.25 * measured
    # Thinking is not expected, and Haiku did some.
    assert 0.85 * usage["output_tokens"] <= estimate.output_tokens <= usage["output_tokens"]


@pytest.mark.parametrize(
    ("run", "extraction_model", "most"),
    # Sonnet extracts fewer Claims, so the estimate errs higher for it.
    [("sample-haiku-fixed", "claude-haiku-5-5", 1.25), ("sample-sonnet", "claude-sonnet-5-5", 1.5)],
)
def test_the_estimated_cost_is_not_below_the_recorded_one(
    tmp_path: Path, run: str, extraction_model: str, most: float
) -> None:
    measured = recorded_usage(run)["cost_usd"]
    models = Models(judge="claude-haiku-5-5", extraction=extraction_model)

    estimate = estimate_of(SAMPLE, tmp_path / "out")

    expected = models.cost_usd(extraction=estimate.extraction_calls, judging=estimate.judging_calls)
    assert expected is not None
    assert measured <= expected <= most * measured


def test_estimate_expects_claims_to_find_whole_raw_sources_in_the_cache(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    short = "# Short\n\n" + "Widgets are blue and round. " * 60
    links = "[w](../raw/here.md); [v](../raw/there.md)"
    wiki = make_wiki(
        {
            "wiki/alpha.md": f"# Alpha\n\n> Raw: {links}\n\n{'Widgets are blue. ' * 20}\n",
            "raw/here.md": short,
            "raw/there.md": short,
        }
    )

    calls = estimate_of(wiki, tmp_path / "out").judging_calls

    judging = [call for call in calls if call.input_tokens > len(short) // 4]

    written = [call for call in judging if call.cache_write_tokens]
    assert len(written) == 3, "each Raw Source alone, and both together for Comparative Claims"
    assert all(call.cache_read_tokens for call in judging if call not in written)
    assert all(call.cache_read_tokens < call.input_tokens for call in judging)


LONG_RAW = "# Long\n\n" + "\n\n".join(f"Widget {n} is blue and round." * 10 for n in range(200))


def test_estimate_expects_some_claims_to_compare_two_linked_raw_sources(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    sentences = " ".join(f"Widget {n} is blue." for n in range(20))
    wiki = make_wiki(
        {
            "wiki/alpha.md": (
                f"# Alpha\n\n> Raw: [w](../raw/here.md); [v](../raw/there.md)\n\n{sentences}\n"
            ),
            "raw/here.md": LONG_RAW,
            "raw/there.md": LONG_RAW,
        }
    )

    estimate = estimate_of(wiki, tmp_path / "out")

    assert estimate.claims == 30
    # The extraction and its follow-up, 5% of the Claims (rounded up) judged once against both Raw
    # Sources, and the other 28 judged against each. 7% of those (rounded up) are reworded and
    # judged against each again.
    assert len(estimate.calls) == 2 + 2 + 28 * 2 + 2 * (1 + 2)
    both_whole = 2 * len(LONG_RAW) // 4
    assert sum(call.input_tokens > both_whole for call in estimate.calls) == 2


def test_estimate_expects_no_comparison_with_one_linked_raw_source(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    wiki = make_wiki({"wiki/alpha.md": LINKED.format(title="Alpha"), "raw/here.md": LONG_RAW})

    estimate = estimate_of(wiki, tmp_path / "out")

    # The last two reword a Claim that is Not Found and judge it again.
    assert len(estimate.calls) == 2 + 3 + 2
    assert all(call.input_tokens < len(LONG_RAW) // 4 for call in estimate.calls)


def test_estimate_expects_a_claim_not_found_to_be_judged_against_three_other_raw_sources(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    others = {f"raw/other{n}.md": RAW for n in range(5)}
    article = LINKED.format(title="Alpha")

    estimate = estimate_of(
        make_wiki({"wiki/alpha.md": article, "raw/here.md": RAW, **others}), tmp_path / "out"
    )

    # The extraction and its follow-up, 3 Claims judged against the linked Raw Source, and one of
    # them reworded. The linked one is short, so it was judged whole and is not judged again.
    assert len(estimate.calls) == 2 + 3 + 1 + 3


def test_judge_prompt_size_is_on_record() -> None:
    """The estimate counts DeepEval's prompt at this size; a DeepEval upgrade may change it."""
    prompts: list[str] = []
    llm = FakeLLM(prompts=prompts)

    Judge(llm).judge("", "")

    [prompt] = prompts
    assert abs(len(prompt) - JUDGE_PROMPT_CHARS) <= JUDGE_PROMPT_CHARS // 10


@pytest.mark.parametrize("command", ["eval", "bench", "labels judge"])
def test_a_run_without_an_api_key_stops_before_it_starts(
    make_wiki: MakeWiki,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    for name in [name for name in os.environ if name.startswith("ANTHROPIC_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("HOME", str(tmp_path / "no-profiles"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    article = "# A\n\n> Raw: [o](../raw/o.md)\n\nWidgets are blue.\n"
    wiki = make_wiki({"wiki/a.md": article, "raw/o.md": RAW})
    labels = tmp_path / "labels.json"
    label = {
        "claim": "Widgets are blue.",
        "article": "wiki/a.md",
        "article_quote": "Widgets are blue.",
        "comparative": False,
        "verdict": "supported",
        "reason": "It says so.",
        "evidence": [{"raw_source": "raw/o.md", "quote": "Widgets are blue."}],
        "proposed_by": {"model": "some-model-1", "agent": "codex"},
        "verified_by": "human",
    }
    labels.write_text(json.dumps({"schema_version": 1, "labels": [label]}), encoding="utf-8")
    arguments = [*command.split(), str(wiki), *([str(labels)] if "labels" in command else [])]

    status = main([*arguments, "-o", str(tmp_path / "out"), "--yes"], make_baseline=lambda _: None)

    assert status == 2
    error = capsys.readouterr().err
    assert "ANTHROPIC_API_KEY" in error
    assert "Claims judged so far" not in error
    assert not (tmp_path / "cache").exists(), "nothing was indexed"


def test_dry_run_needs_no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    assert AnthropicLLM("claude-haiku-5-5").name == "claude-haiku-5-5"


def test_warns_when_the_articles_glob_matches_nothing(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    status = main(
        [
            *["eval", str(two_articles(make_wiki)), "-o", str(tmp_path / "out")],
            *["--dry-run", "--articles", "wiki/typo*"],
        ],
        make_providers=lambda _: providers_with(FakeLLM()),
        ask=never_asked,
    )

    assert status == 0
    assert "matches no Article" in capsys.readouterr().err


def test_findings_json_records_what_the_run_took(make_wiki: MakeWiki, tmp_path: Path) -> None:
    llm = FakeLLM(
        name="claude-haiku-5-5",
        claims={"# Alpha": [("Widgets are blue.", "Widgets are blue.")]},
    )
    out = tmp_path / "out"

    evaluate(two_articles(make_wiki), providers=providers_with(llm), output_dir=out)

    usage = json.loads((out / "findings.json").read_text(encoding="utf-8"))["usage"]
    made = llm.calls_made
    assert usage["claims"] == 1
    assert usage["llm_calls"] == llm.calls == len(made) == 3
    assert usage["input_tokens"] == sum(call.input_tokens for call in made)
    assert usage["output_tokens"] == sum(call.output_tokens for call in made)
    assert usage["cost_usd"] == pytest.approx(sum(PRICES["claude-haiku-5-5"].cost(c) for c in made))
    assert usage["duration_seconds"] >= 0
    assert "LLM calls: 3" in (out / "report.md").read_text(encoding="utf-8")


def test_cost_is_unknown_for_a_model_with_no_price(make_wiki: MakeWiki, tmp_path: Path) -> None:
    out = tmp_path / "out"

    evaluate(
        two_articles(make_wiki), providers=providers_with(FakeLLM(name="other")), output_dir=out
    )

    assert (
        json.loads((out / "findings.json").read_text(encoding="utf-8"))["usage"]["cost_usd"] is None
    )


def test_check_records_no_usage(make_wiki: MakeWiki, tmp_path: Path) -> None:
    out = tmp_path / "out"

    check(two_articles(make_wiki), output_dir=out)

    assert json.loads((out / "findings.json").read_text(encoding="utf-8"))["usage"] is None


def test_prints_the_actual_values_beside_the_estimate(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    llm = FakeLLM(
        name="claude-haiku-5-5", claims={"# Alpha": [("Widgets are blue.", "Widgets are blue.")]}
    )

    main(
        ["eval", str(two_articles(make_wiki)), "-o", str(tmp_path / "out"), "--yes"],
        make_providers=lambda _: providers_with(llm),
    )

    actual = capsys.readouterr().out.split("Actual")[1]
    assert "Articles:  2 (estimated 2)" in actual
    assert "Claims:    1 (estimated about 6)" in actual
    assert "LLM calls: 3 (estimated about 12)" in actual
    assert "Cost:      $0.0001 (estimated under $0.01)" in actual
    assert "Duration:  " in actual


class Answer(BaseModel):
    answer: str


def test_anthropic_llm_counts_the_tokens_the_api_reports() -> None:
    llm = replying()

    llm.generate("question", Answer)
    llm.generate("question", Answer)

    assert llm.calls_made == (LLMCall(120, 7), LLMCall(120, 7))


@pytest.mark.parametrize(
    ("stop_reason", "content", "reason"),
    [
        ("max_tokens", ['{"answer": "ye'], NotJudgedReason.CUT_OFF_ANSWER),
        ("max_tokens", [], NotJudgedReason.CUT_OFF_ANSWER),
        ("model_context_window_exceeded", ['{"ans'], NotJudgedReason.CUT_OFF_ANSWER),
        ("refusal", ["I can't help with that."], NotJudgedReason.REFUSED_ANSWER),
        ("refusal", [], NotJudgedReason.REFUSED_ANSWER),
        ("end_turn", ["yes"], NotJudgedReason.UNREADABLE_ANSWER),
        ("end_turn", ['{"reply": "yes"}'], NotJudgedReason.UNREADABLE_ANSWER),
        ("end_turn", [], NotJudgedReason.UNREADABLE_ANSWER),
    ],
)
def test_anthropic_llm_recognizes_a_broken_answer_and_counts_its_tokens(
    stop_reason: str, content: list[str], reason: NotJudgedReason
) -> None:
    llm = replying(stop_reason, content)

    with pytest.raises(BrokenAnswerError) as broken:
        llm.generate("question", Answer)

    assert broken.value.reason is reason
    asked = 2 if stop_reason == "max_tokens" else 1
    assert llm.calls_made == (LLMCall(120, 7),) * asked


def test_anthropic_llm_asks_once_more_with_room_for_a_long_answer_when_one_is_cut_off() -> None:
    requests: list[dict[str, Any]] = []
    llm = replying("max_tokens", ['{"answer": "ye'], requests, then=[LONG_ANSWER])

    answer = llm.generate("question", Answer)

    assert answer == Answer(answer="yes, at length")
    assert llm.calls_made == (LLMCall(120, 7), LLMCall(120, 30_000))
    first, second = requests
    assert (first.pop("max_tokens"), second.pop("max_tokens")) == (16_000, 128_000)
    assert second.pop("stream") is True  # the client refuses so high a limit without
    assert first == second


def test_anthropic_llm_asks_a_model_it_does_not_know_for_less() -> None:
    """A limit above the model's own is an error, which would stop the run."""
    requests: list[dict[str, Any]] = []
    llm = replying(
        "max_tokens", ['{"answer": "ye'], requests, then=[LONG_ANSWER], model="claude-haiku-4-5"
    )

    llm.generate("question", Answer)

    assert [request["max_tokens"] for request in requests] == [16_000, 64_000]


def test_anthropic_llm_asks_again_when_the_api_gets_busy_during_a_long_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)
    overloaded = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
    then = [[*LONG_ANSWER[:2], overloaded]] * 9 + [LONG_ANSWER]

    answer = replying("max_tokens", ['{"answer": "ye'], then=then).generate("question", Answer)

    assert answer == Answer(answer="yes, at length")
    assert len(waits) == 9


def test_anthropic_llm_reads_an_answer_in_the_schema_it_asked_for() -> None:
    requests: list[dict[str, Any]] = []

    answer = replying(requests=requests).generate("question", Answer)

    assert answer == Answer(answer="yes")
    [request] = requests
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert list(request["output_config"]["format"]["schema"]["properties"]) == ["answer"]


def test_anthropic_llm_marks_the_shared_start_of_a_prompt_as_cacheable() -> None:
    requests: list[dict[str, Any]] = []
    llm = replying(requests=requests)

    llm.generate("The source. The claim.", Answer, shared="The source.")
    llm.generate("The source. The claim.", Answer)

    marked, plain = (request["messages"][0]["content"] for request in requests)
    assert marked == [
        {"type": "text", "text": "The source.", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": " The claim."},
    ]
    assert plain == "The source. The claim."


def test_anthropic_llm_counts_cached_tokens_as_input_and_apart() -> None:
    written = replying(input_tokens=20, cache_creation_input_tokens=1000)
    read = replying(input_tokens=20, cache_read_input_tokens=1000)

    for llm in (written, read):
        llm.generate("question", Answer)

    assert written.calls_made == (LLMCall(1020, 7, cache_write_tokens=1000),)
    assert read.calls_made == (LLMCall(1020, 7, cache_read_tokens=1000),)


NO_HEADERS = dict[str, str]()


@pytest.mark.parametrize("status", [429, 529])
def test_anthropic_llm_waits_as_long_as_asked_when_the_api_is_busy(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)

    answer = replying(busy=[(status, {"retry-after": "7"})] * 9).generate("question", Answer)

    assert answer == Answer(answer="yes")
    assert waits == [7] * 9


def test_anthropic_llm_waits_longer_each_time_when_not_told_how_long(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)

    replying(busy=[(529, NO_HEADERS)] * 9).generate("question", Answer)

    assert len(waits) == 9
    assert sum(waits) > 30


def test_anthropic_llm_gives_up_when_the_api_stays_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)

    with pytest.raises(anthropic.RateLimitError):
        replying(busy=[(429, NO_HEADERS)] * 1000).generate("question", Answer)

    assert 120 < sum(waits) < 600


def test_anthropic_llm_does_not_wait_for_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    """Such as until a spending limit is reset."""
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)

    with pytest.raises(anthropic.RateLimitError):
        replying(busy=[(429, {"retry-after": "86400"})] * 1000).generate("question", Answer)

    assert waits == []


def test_anthropic_llm_does_not_retry_other_errors_for_long(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    waits: list[float] = []
    monkeypatch.setattr("time.sleep", waits.append)

    with pytest.raises(anthropic.AuthenticationError):
        replying(busy=[(401, NO_HEADERS)] * 1000).generate("question", Answer)
    with pytest.raises(anthropic.InternalServerError):
        replying(busy=[(500, NO_HEADERS)] * 1000).generate("question", Answer)

    assert len(waits) == 2


@pytest.mark.parametrize(
    ("model", "call", "dollars"),
    [
        ("claude-haiku-5-5", LLMCall(1000, 0, cache_write_tokens=1000), 0.125e-3),
        ("claude-haiku-5-5", LLMCall(1000, 0, cache_read_tokens=1000), 0.01e-3),
        ("claude-haiku-5-5", LLMCall(200_000, 0, cache_write_tokens=200_000), 0.625 / 5),
        ("claude-haiku-5-5", LLMCall(200_000, 0, cache_read_tokens=200_000), 0.05 / 5),
        ("claude-sonnet-5-5", LLMCall(1000, 0, cache_write_tokens=1000), 2.50e-3),
        ("claude-sonnet-5-5", LLMCall(1000, 0, cache_read_tokens=1000), 0.10e-3),
        ("claude-opus-5-5", LLMCall(1000, 0, cache_write_tokens=1000), 5e-3),
        ("claude-opus-5-5", LLMCall(1000, 0, cache_read_tokens=1000), 0.20e-3),
        ("claude-fable-5-2", LLMCall(1000, 0, cache_write_tokens=1000), 10e-3),
        ("claude-fable-5-2", LLMCall(1000, 0, cache_read_tokens=1000), 0.20e-3),
        # 500 at the normal price, 300 written, 200 read, and 100 of output.
        ("claude-haiku-5-5", LLMCall(1000, 100, 300, 200), 139.5e-6),
    ],
)
def test_cached_tokens_have_their_own_prices(model: str, call: LLMCall, dollars: float) -> None:
    assert cost_usd((call,), model) == pytest.approx(dollars)


def streamed(
    text: Sequence[str], stop_reason: str = "end_turn", **usage: int
) -> list[dict[str, Any]]:
    """The events of a reply, as the API streams it."""
    started: dict[str, Any] = {
        **{"id": "msg_2", "type": "message", "role": "assistant", "model": "claude-haiku-5-5"},
        **{"content": [], "stop_reason": None, "stop_sequence": None},
        "usage": {"input_tokens": 120, "output_tokens": 1, **usage},
    }
    blocks: list[dict[str, Any]] = []
    for index, each in enumerate(text):
        block, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": each}
        blocks += [
            {"type": "content_block_start", "index": index, "content_block": block},
            {"type": "content_block_delta", "index": index, "delta": delta},
            {"type": "content_block_stop", "index": index},
        ]
    return [
        {"type": "message_start", "message": started},
        *blocks,
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 7, **usage},
        },
        {"type": "message_stop"},
    ]


LONG_ANSWER = streamed(['{"answer": "yes, at length"}'], output_tokens=30_000)


def replying(
    stop_reason: str = "end_turn",
    content: Sequence[str] = ('{"answer": "yes"}',),
    requests: list[dict[str, Any]] | None = None,
    busy: Sequence[tuple[int, dict[str, str]]] = (),
    then: Sequence[list[dict[str, Any]]] = (),
    model: str = "claude-haiku-5-5",
    **usage: int,
) -> AnthropicLLM:
    """The real client, with the same fake reply to every request in place of the network. As in the
    API, `input_tokens` leaves out those written to the cache or read from it. The first replies are
    errors with the statuses and headers in `busy`. Requests for a stream get the events in
    `then`, in order, and the same reply as the others after those."""
    errors, streams = iter(busy), iter(then)

    def reply(request: httpx2.Request) -> httpx2.Response:
        if requests is not None:
            requests.append(json.loads(request.content))
        if error := next(errors, None):
            status, headers = error
            return httpx2.Response(status, headers=headers, json={"error": {"message": "No."}})
        if json.loads(request.content).get("stream"):
            events = next(streams, None) or streamed(content, stop_reason, **usage)
            lines = (f"event: {each['type']}\ndata: {json.dumps(each)}\n\n" for each in events)
            headers = {"content-type": "text/event-stream"}
            return httpx2.Response(200, headers=headers, text="".join(lines))
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": text} for text in content],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 7, **usage},
        }
        return httpx2.Response(200, json=message)

    http_client = httpx2.Client(transport=httpx2.MockTransport(reply))
    client = anthropic.Anthropic(api_key="not-a-key", http_client=http_client)
    return AnthropicLLM(model, client=client)


TOO_LONG = "prompt is too long: 1200000 tokens > 1000000 maximum"


@pytest.mark.parametrize(
    ("status", "message"), [(400, TOO_LONG), (413, "Request exceeds the maximum size")]
)
def test_a_prompt_rejected_for_its_length_is_one_question_without_an_answer(
    status: int, message: str
) -> None:
    llm = rejecting(status, message)

    with pytest.raises(BrokenAnswerError) as raised:
        llm.generate("A question", Answer)

    assert raised.value.reason is NotJudgedReason.PROMPT_TOO_LONG


def test_another_rejected_request_stops_the_run() -> None:
    with pytest.raises(anthropic.BadRequestError):
        rejecting(400, "Your credit balance is too low").generate("A question", Answer)


def rejecting(status: int, message: str) -> AnthropicLLM:
    error = {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    transport = httpx2.MockTransport(lambda _: httpx2.Response(status, json=error))
    client = anthropic.Anthropic(
        api_key="not-a-key", http_client=httpx2.Client(transport=transport)
    )
    return AnthropicLLM("claude-haiku-5-5", client=client)
