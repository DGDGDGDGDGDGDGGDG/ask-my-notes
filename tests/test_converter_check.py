"""The converter comparison, with the converter and the models replaced by made-up results."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "evaluation"))
import converter_check  # noqa: E402
import ingest  # noqa: E402
import pictures  # noqa: E402

QUESTIONS = [{"question": "What is the load of the Vortam unit?", "page": 1, "expect": ["412"], "source": "units.pdf"},
             {"question": "Who runs it?", "page": None, "source": "units.pdf"}]


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Run the comparison where the converter reads page 1 as the given text."""
    (tmp_path / "units.pdf").write_bytes(b"made up")
    (tmp_path / "q.json").write_text(json.dumps(QUESTIONS), encoding="utf-8")
    converter = tmp_path / "converter"
    converter.mkdir()
    (converter / "pdf_pipeline.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(converter_check, "SAVED", tmp_path / "saved")
    monkeypatch.setattr(pictures, "MODEL", pictures.MODEL)
    monkeypatch.setenv("PDF_CONVERTER_DIR", str(converter))

    def go(text, *args):
        def read(path):
            if text is None:
                sys.exit("the converter failed on it")
            out = ingest.folder_for(path.name, path.read_bytes())
            out.mkdir(parents=True)
            (out / "passages.json").write_text(json.dumps(
                [{"source": path.name, "page": 1,
                  "text": text[path.name] if isinstance(text, dict) else text}]), encoding="utf-8")

        monkeypatch.setattr(ingest, "ingest", read)
        status = converter_check.main([str(tmp_path / "q.json"), "--files", str(tmp_path), *args])
        return status, capsys.readouterr().out

    return go


def test_lost_words_are_reported(run):
    before = ingest.DATA
    assert run("The Vortam unit has a load of 412 kg.")[0] == 0
    assert run("The Vortam unit has a load of 412 kg.")[0] == 0
    status, out = run("The Vortam unit has a load of 4l2 kg.")
    assert status == 1
    assert "expected words are no longer on the page" in out
    assert ingest.DATA == before


def test_a_longer_number_is_not_the_expected_one():
    says = converter_check.evaluate.says
    for text in ("412 kg", "a load of 412.", "412kg", "412, then"):
        assert says(text, ["412"])
    for text in ("4129", "412.5", "412,000", "1412", "1,412", "0.412"):
        assert not says(text, ["412"])
    assert not says("50 units", ["5"]) and not says("2.5 m", ["5"])
    assert says("Five units, encapsulation", ["5", "encapsulat"])


@pytest.mark.parametrize("change", [{"question": "A new one?"}, {"expect": ["999"]}])
def test_new_or_edited_questions_are_not_called_fine(run, tmp_path, change):
    run("412")
    (tmp_path / "q.json").write_text(json.dumps([{**QUESTIONS[0], **change}]), encoding="utf-8")
    status, out = run("The load was removed.")
    assert status == 2
    assert "were not compared" in out and "Nothing got worse" not in out
    assert run("412", "--save")[0] == 0
    assert run("412")[0] == 0


def test_a_file_with_no_text_is_reported(run, tmp_path):
    (tmp_path / "other.pdf").write_bytes(b"made up too")
    (tmp_path / "q.json").write_text(json.dumps(
        QUESTIONS + [{**QUESTIONS[0], "source": "other.pdf"}]), encoding="utf-8")
    assert run({"units.pdf": "412", "other.pdf": "412"})[0] == 0
    status, out = run({"units.pdf": "412", "other.pdf": ""})
    assert status == 1
    assert "converted to no text" in out and "the file could not be read" in out


def test_unread_file_fails_and_keeps_the_baseline(run):
    with pytest.raises(SystemExit):  # nothing at all could be read
        run(None)
    assert not converter_check.SAVED.exists()


def test_answers_compared(run, monkeypatch):
    outcomes = {1: "correct", None: "refused"}
    monkeypatch.setattr(converter_check, "ollama", converter_check.contextlib.nullcontext)
    monkeypatch.setattr(converter_check.search, "load_index", lambda: ([], []))
    monkeypatch.setattr(converter_check.evaluate, "score", lambda item, p, v: (
        outcomes[item["page"]], {}, [(1, {"source": "units.pdf", "page": 1})], item["question"]))
    assert run("412", "--answers")[0] == 0
    outcomes[None] = "INVENTED"
    status, out = run("412", "--answers")
    assert status == 1
    assert "answer: refused -> INVENTED" in out


def test_a_labelled_wrong_answer_is_better_than_an_unlabelled_one():
    worse, better = converter_check.changes({"outcome": "WRONG"}, {"outcome": "wrong, labelled"})
    assert not worse and better
