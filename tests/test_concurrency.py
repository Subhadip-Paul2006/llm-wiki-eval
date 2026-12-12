"""`eval`, `bench` and `labels judge` make several LLM calls at once, with the same results."""

import json
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from conftest import RAW, MakeWiki
from fakes import CONTRADICTED, NOT_FOUND, FakeEmbedder, FakeLLM, InterruptedRunError
from fakes import providers_with as providers
from test_judge_labels import ALL_LABELS, ELECTRIC, STEAM, Run, judge
from test_resume_bench import EVERYTHING, Bench, bench

from llm_wiki_eval.checks import workers
from llm_wiki_eval.cli import evaluate, main
from llm_wiki_eval.cli.providers import ProviderError
from llm_wiki_eval.core import RetrievalMode

__all__ = ["bench", "judge"]  # Fixtures.

PAUSE = 0.02
THREADS = 4 * 8
"""With 8 calls at once. Each can have a Claim between two calls when the run is stopped."""
ARTICLES = 5
COLORS = ("blue", "round", "heavy", "cheap", "loud")
LONG = "\n\n".join(f"Widgets come in size {size} of the catalogue." for size in range(40))
"""Long enough for passages to be chosen from it."""


def a_wiki(make_wiki: MakeWiki) -> Path:
    """Every Article links to the same two Raw Sources; one more is linked by none."""
    links = "> Raw: [one](../raw/one.md); [two](../raw/two.md)"
    prose = "\n".join(f"Widgets are {color}." for color in COLORS)
    return make_wiki(
        {
            **{
                f"wiki/w{number}.md": f"# Widget {number}\n\n{links}\n\n{prose}\n"
                for number in range(ARTICLES)
            },
            "raw/one.md": f"{RAW}\n{LONG}\n",
            "raw/two.md": "# Two\n\nWidgets are green.\n",
            "raw/three.md": "# Three\n\nWidgets can be loud.\n",
        }
    )


def an_llm(**options: Any) -> FakeLLM:
    """Gives every kind of Finding, and Claims that are searched for again."""
    claims = [f"Widgets are {color}." for color in COLORS]
    return FakeLLM(
        name="claude-haiku-5-5",
        claims={f"# Widget {n}\n": [(each, each) for each in claims] for n in range(ARTICLES)},
        comparative=(claims[3],),
        verdicts={
            (claims[0], "Widgets are green."): (CONTRADICTED, "They are green."),
            (claims[4], "Widgets are green."): (NOT_FOUND, "Nothing on noise."),
            (claims[4], "# Widgets"): (NOT_FOUND, "Nothing on noise."),
        },
        **options,
    )


def document(out: Path) -> Any:
    written = json.loads((out / "findings.json").read_text("utf-8"))
    del written["usage"]["duration_seconds"]
    written["usage"]["cost_usd"] = pytest.approx(written["usage"]["cost_usd"])
    return written


@pytest.mark.parametrize("retrieval", RetrievalMode)
def test_eval_gives_the_same_results_usage_and_cost_however_many_calls_at_once(
    make_wiki: MakeWiki, tmp_path: Path, retrieval: RetrievalMode
) -> None:
    """Which also shows that each text is cached once, although all Articles share them."""
    wiki = a_wiki(make_wiki)
    one, many = an_llm(), an_llm(pause=PAUSE)

    for llm, out, concurrency in ((one, "one", 1), (many, "many", 16)):
        evaluate(
            wiki,
            providers=providers(llm),
            output_dir=tmp_path / out,
            retrieval=retrieval,
            concurrency=concurrency,
        )

    assert document(tmp_path / "many") == document(tmp_path / "one")
    assert document(tmp_path / "one")["usage"]["cache_read_tokens"] > 0
    assert sorted(many.prompts) == sorted(one.prompts)
    assert one.most_at_once == 1
    assert 4 < many.most_at_once <= 16


def test_eval_makes_no_more_calls_at_once_than_allowed(make_wiki: MakeWiki, tmp_path: Path) -> None:
    llm = an_llm(pause=PAUSE)
    command = ["eval", str(a_wiki(make_wiki)), "-o", str(tmp_path / "out"), "--yes"]

    assert main([*command, "--concurrency", "3"], make_providers=lambda _: providers(llm)) == 0

    assert llm.most_at_once == 3


@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_refuses_a_number_of_calls_that_makes_no_sense(
    value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["eval", "wiki", "--concurrency", value])

    assert "--concurrency" in capsys.readouterr().err


class _HoldingLLM(FakeLLM):
    """Does not answer a question on Widget 0 until Claims of Widget 1 were judged."""

    def __init__(self) -> None:
        super().__init__(
            claims={
                f"# Widget {n}\n": [(f"Widget {n} is {color}.", "") for color in COLORS]
                for n in range(2)
            }
        )
        self.other_judged = threading.Event()
        self.held = False

    def generate(self, prompt: str, schema: Any, *, shared: str = "") -> Any:
        if "Widget 1 is round." in prompt:
            self.other_judged.set()
        if "Widget 0 is blue." in prompt and not self.held:
            self.held = True
            assert self.other_judged.wait(20), "Widget 1 waits for Widget 0"
        return super().generate(prompt, schema, shared=shared)


def test_a_slow_article_does_not_hold_up_the_others(make_wiki: MakeWiki, tmp_path: Path) -> None:
    files = {f"wiki/w{n}.md": f"# Widget {n}\n\n> Raw: [r](../raw/r{n}.md)\n" for n in range(2)}
    wiki = make_wiki({**files, "raw/r0.md": RAW, "raw/r1.md": "# Other\n"})
    llm = _HoldingLLM()

    evaluate(wiki, providers=providers(llm), output_dir=tmp_path / "out", concurrency=2)

    assert llm.held


def test_bench_gives_the_same_results_however_many_calls_at_once(bench: Bench) -> None:
    from test_bench import SentenceLLM

    one, many = SentenceLLM(), SentenceLLM()
    many.pause = PAUSE / 4

    assert bench(one, *EVERYTHING, "--concurrency", "1") == 0
    expected = bench.outputs, _usages(bench.out)
    assert bench(many, *EVERYTHING, "--concurrency", "16") == 0

    assert (bench.outputs, _usages(bench.out)) == expected
    assert many.most_at_once > 4


def _usages(out: Path) -> list[Any]:
    """What is recorded of the cache and the cost, for each run and its baseline."""
    runs = json.loads((out / "bench.json").read_text("utf-8"))["runs"]
    return [
        (
            usage["cache_write_tokens"],
            usage["cache_read_tokens"],
            pytest.approx(usage["cost_usd"]),
        )
        for run in runs
        for usage in (run["usage"], run["baseline"]["usage"])
    ]


def test_labels_judge_gives_the_same_results_however_many_calls_at_once(judge: Run) -> None:
    def results(llm: FakeLLM, concurrency: int) -> Any:
        llm.verdicts = {(STEAM, ELECTRIC): (CONTRADICTED, "It is electric.")}
        options = ("--yes", "--concurrency", str(concurrency))
        assert judge(*ALL_LABELS, llm=llm, options=options) == 0
        found = judge.results
        del found["labels"]["usage"]["duration_seconds"]
        return found

    many = FakeLLM(pause=PAUSE)
    assert results(many, 16) == results(FakeLLM(), 1)
    assert many.most_at_once > 1


@pytest.mark.parametrize("fail_after", [0, 3, 8, 20, 40, 54])
def test_a_run_stopped_with_many_calls_at_once_resumes_without_asking_much_again(
    make_wiki: MakeWiki, tmp_path: Path, fail_after: int
) -> None:
    wiki = a_wiki(make_wiki)
    whole = an_llm()
    evaluate(wiki, providers=providers(whole), output_dir=tmp_path / "whole")
    first = an_llm(pause=PAUSE, fail_after=fail_after)
    resumed = an_llm()

    with pytest.raises(InterruptedRunError):
        evaluate(wiki, providers=providers(first), output_dir=tmp_path / "out", concurrency=8)
    evaluate(wiki, providers=providers(resumed), output_dir=tmp_path / "out", concurrency=3)

    assert without_cache(document(tmp_path / "out")) == without_cache(document(tmp_path / "whole"))
    # Only the first call of a Claim that was between its two Raw Sources is made again.
    assert whole.calls <= first.calls + resumed.calls <= whole.calls + THREADS


def test_time_in_which_several_calls_ran_is_recorded_once(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    wiki, out = a_wiki(make_wiki), tmp_path / "out"
    started = time.monotonic()

    with pytest.raises(InterruptedRunError):
        evaluate(
            wiki,
            providers=providers(an_llm(pause=0.1, fail_after=45)),
            output_dir=out,
            concurrency=8,
        )
    evaluate(wiki, providers=providers(an_llm()), output_dir=out, concurrency=8)

    took = json.loads((out / "findings.json").read_text("utf-8"))["usage"]["duration_seconds"]
    assert 0.4 < took <= time.monotonic() - started


class _CtrlCLLM(FakeLLM):
    """Ctrl-C is pressed while it answers the tenth call."""

    def generate(self, prompt: str, schema: Any, *, shared: str = "") -> Any:
        if self.calls == 10:
            os.kill(os.getpid(), signal.SIGINT)
        return super().generate(prompt, schema, shared=shared)


def test_ctrl_c_saves_the_answers_of_the_calls_in_progress(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wiki = a_wiki(make_wiki)
    command = ["eval", str(wiki), "-o", str(tmp_path / "out"), "--yes", "--concurrency", "8"]
    template = an_llm()
    first = _CtrlCLLM(claims=template.claims, pause=0.1, name=template.name)

    assert main(command, make_providers=lambda _: providers(first)) == 130

    err = capsys.readouterr().err
    assert "Interrupted." in err
    assert "Run the same command again to resume" in err
    assert "Traceback" not in err
    asked = first.calls
    resumed = FakeLLM(claims=template.claims, name=template.name)
    assert main(command, make_providers=lambda _: providers(resumed)) == 0
    assert first.calls == asked
    whole = FakeLLM(claims=template.claims, name=template.name)
    evaluate(wiki, providers=providers(whole), output_dir=tmp_path / "whole")
    assert whole.calls <= asked + resumed.calls <= whole.calls + THREADS


FOLLOW_UP = "<left_out>"
"""Found only in the prompt that asks again about sentences."""
LEFT_OUT: dict[str, Any] = {
    "skipped": ("Widgets are round.",),
    "ignored": ("Widgets are heavy.",),
}
"""Every Article needs the follow-up, which recovers one sentence and leaves one unchecked."""


def extraction_prompts(*llms: FakeLLM) -> list[str]:
    return sorted(prompt for llm in llms for prompt in llm.prompts if "<article>\n" in prompt)


def without_cache(written: Any) -> Any:
    """What a resumed run reads from the cache depends on where the first one stopped."""
    for depends_on_the_cache in ("cost_usd", "cache_write_tokens", "cache_read_tokens"):
        del written["usage"][depends_on_the_cache]
    return written


def test_follow_ups_give_the_same_results_however_many_calls_at_once(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    wiki = a_wiki(make_wiki)
    one, many = an_llm(**LEFT_OUT), an_llm(**LEFT_OUT, pause=PAUSE)

    evaluate(wiki, providers=providers(one), output_dir=tmp_path / "one")
    evaluate(wiki, providers=providers(many), output_dir=tmp_path / "many", concurrency=16)

    given = document(tmp_path / "many")
    assert given == document(tmp_path / "one")
    assert sorted(many.prompts) == sorted(one.prompts)
    assert sum(FOLLOW_UP in prompt for prompt in many.prompts) == ARTICLES
    assert many.most_at_once > 4
    for number, article in enumerate(given["articles"]):
        assert article["path"] == f"wiki/w{number}.md"
        assert [each["claim"]["text"] for each in article["claims"]] == [
            f"Widgets are {color}." for color in COLORS if color != "heavy"
        ]
        assert [each["text"] for each in article["unchecked_sentences"]] == ["Widgets are heavy."]


@pytest.mark.parametrize("fail_after", [2, 5, 7, 9, 10])
def test_a_run_stopped_in_the_follow_ups_resumes_without_extracting_again(
    make_wiki: MakeWiki, tmp_path: Path, fail_after: int
) -> None:
    wiki = a_wiki(make_wiki)
    whole, resumed = an_llm(**LEFT_OUT), an_llm(**LEFT_OUT)
    first = an_llm(**LEFT_OUT, pause=PAUSE, fail_after=fail_after)
    evaluate(wiki, providers=providers(whole), output_dir=tmp_path / "whole")

    with pytest.raises(InterruptedRunError):
        evaluate(wiki, providers=providers(first), output_dir=tmp_path / "out", concurrency=3)
    evaluate(wiki, providers=providers(resumed), output_dir=tmp_path / "out", concurrency=8)

    assert without_cache(document(tmp_path / "out")) == without_cache(document(tmp_path / "whole"))
    assert extraction_prompts(first, resumed) == extraction_prompts(whole)


class _CtrlCInFollowUpLLM(FakeLLM):
    """Ctrl-C is pressed while it answers the first follow-up."""

    pressed = False

    def generate(self, prompt: str, schema: Any, *, shared: str = "") -> Any:
        if FOLLOW_UP in prompt and not self.pressed:
            self.pressed = True
            os.kill(os.getpid(), signal.SIGINT)
        return super().generate(prompt, schema, shared=shared)


def test_ctrl_c_in_a_follow_up_saves_the_answers_in_progress(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    wiki = a_wiki(make_wiki)
    command = ["eval", str(wiki), "-o", str(tmp_path / "out"), "--yes", "--concurrency", "3"]
    whole, resumed = an_llm(**LEFT_OUT), an_llm(**LEFT_OUT)
    first = _CtrlCInFollowUpLLM(
        claims=whole.claims,
        comparative=whole.comparative,
        verdicts=whole.verdicts,
        name=whole.name,
        pause=0.1,
        **LEFT_OUT,
    )
    evaluate(wiki, providers=providers(whole), output_dir=tmp_path / "whole")

    assert main(command, make_providers=lambda _: providers(first)) == 130
    assert 0 < first.calls < whole.calls
    assert main(command, make_providers=lambda _: providers(resumed)) == 0

    assert without_cache(document(tmp_path / "out")) == without_cache(document(tmp_path / "whole"))
    assert extraction_prompts(first, resumed) == extraction_prompts(whole)


class _HangingLLM(FakeLLM):
    """One call gets no answer, as when a laptop loses its connection, and another an error."""

    def __init__(self, **options: Any) -> None:
        super().__init__(**options)
        self.over = threading.Event()

    def generate(self, prompt: str, schema: Any, *, shared: str = "") -> Any:
        if "# Widget 0" in prompt:
            self.over.wait(30)
        if "# Widget 1" in prompt:
            raise ProviderError("connection lost")
        return super().generate(prompt, schema, shared=shared)


def test_a_call_without_an_answer_does_not_keep_the_run_from_stopping(
    make_wiki: MakeWiki,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(workers, "_QUICK_SECONDS", 0.1)
    monkeypatch.setattr(workers, "_GRACE_SECONDS", 0.1)
    command = ["eval", str(a_wiki(make_wiki)), "-o", str(tmp_path / "out"), "--yes"]
    llm = _HangingLLM(claims=an_llm().claims, name="claude-haiku-5-5")

    status = main(command, make_providers=lambda _: providers(llm))

    err = capsys.readouterr().err
    assert status == 2
    assert "connection lost" in err
    assert "waiting a few seconds for LLM calls in progress" in err
    llm.over.set()
    assert main(command, make_providers=lambda _: providers(an_llm())) == 0


def test_the_lines_of_articles_judged_at_once_name_them(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["eval", str(a_wiki(make_wiki)), "-o", str(tmp_path / "out"), "--yes"]

    main(
        [*command, "--concurrency", "16"],
        make_providers=lambda _: providers(an_llm(pause=PAUSE)),
    )

    results = [line for line in capsys.readouterr().err.splitlines() if "Claims, " in line]
    assert sorted(line.split()[0] for line in results) == [
        f"wiki/w{number}.md" for number in range(ARTICLES)
    ]
    for count, line in enumerate(results, start=1):
        assert f" done ({count}/{ARTICLES}): 5 Claims, " in line


def test_the_estimated_duration_allows_for_calls_made_at_once(
    make_wiki: MakeWiki, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    prose = "\n".join(f"Widgets are {number} in number." for number in range(400))
    wiki = make_wiki(
        {
            **{
                f"wiki/w{number}.md": f"# W\n\n> Raw: [w](../raw/w.md)\n\n{prose}\n"
                for number in range(4)
            },
            "raw/w.md": RAW,
        }
    )

    def duration(concurrency: int) -> str:
        options = ["--dry-run", "--concurrency", str(concurrency)]
        main(
            ["eval", str(wiki), "-o", str(tmp_path / "out"), *options],
            make_providers=lambda _: providers(FakeLLM()),
        )
        return capsys.readouterr().out.split("Duration:")[1].splitlines()[0].strip()

    # 4 extractions of 54,000 tokens, their follow-ups of 10,800, 2,400 Verdicts of 175 tokens and
    # 168 reworded Claims of 100, at 200 a second.
    assert duration(1) == "about 1.5 hours"
    assert duration(4) == "about 22 minutes, making up to 4 LLM calls at once"
    # The longest extraction takes 271 s, and the rest of the judging a sixteenth of 3,982 s.
    assert duration(16) == "about 9 minutes, making up to 16 LLM calls at once"


def test_embeddings_are_shared_by_claims_judged_at_once(
    make_wiki: MakeWiki, tmp_path: Path
) -> None:
    embedder = FakeEmbedder()

    evaluate(
        a_wiki(make_wiki),
        providers=providers(an_llm(pause=PAUSE), embedder),
        output_dir=tmp_path / "out",
        concurrency=16,
    )

    assert len(embedder.embedded) == len(set(embedder.embedded))
