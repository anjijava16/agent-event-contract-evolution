import pytest

from study import matrix, pilot
from study.analyze import conditional_violation
from study.mine import without_comments


def test_pilot_reproduces_the_published_table():
    counts = {m: (c["correct"], c["false_allow"], c["false_hold"]) for m, c in pilot.summarise(pilot.run()).items()}
    assert counts == {
        "SHAPE_ONLY": (4, 5, 1),
        "VERSION_ADAPTER": (7, 3, 0),
        "VERSION_AND_LINEAGE": (10, 0, 0),
    }


def test_matrix_controls_are_clean_and_avro_rejects_nothing():
    rows = matrix.run()
    assert all(r["structural_incompatible"] == 0 for r in rows)
    assert all(r["q_hat"] == 0 for r in rows if r["exposure"] == "control")
    assert any(r["false_allow"] for r in rows if r["exposure"] == "forward")


def test_indeterminate_cases_widen_the_bounds_and_never_count_as_success():
    result = conditional_violation(["accepted_violated", "accepted_preserved", "indeterminate", "indeterminate"])
    assert (result["q_hat"], result["low"], result["high"]) == (0.5, 0.25, 0.75)
    assert conditional_violation(["indeterminate"])["q_hat"] is None
    with pytest.raises(ValueError):
        conditional_violation(["ok"])


def test_comment_stripping_keeps_urls():
    assert without_comments('a = "http://x"; // note\n/* b\n */ c') == 'a = "http://x"; c'
