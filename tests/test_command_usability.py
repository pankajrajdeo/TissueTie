import numpy as np
import pytest

from tissuetie import cli
from tissuetie.cli import main
from tissuetie.project import transform_document
from tissuetie.settings import Settings
from tissuetie.workflow import _transform_record

SIX = "-0.0002,1.0001,350.5,-1.0003,0.0004,-12.25"


def _stub_check(monkeypatch):
    seen = {}

    def check(transform, **kwargs):
        seen["transform"] = transform
        return {"section": "S", "layer": "layer", "tier": "pending", "residual_um": None, "n": 0, "basis": None,
                "transform": "six numbers given", "limits": {"nucleus_um": 3, "tissue_um": 28}, "notes": []}

    monkeypatch.setattr(cli, "check_pair", check)
    return seen


def test_check_accepts_six_numbers_whose_first_is_negative_quoted_or_after_the_double_dash(monkeypatch, tmp_path):
    seen = _stub_check(monkeypatch)
    rest = ["--molecular", str(tmp_path / "m.csv"), "--image", str(tmp_path / "he.png")]
    main(["check", SIX, *rest])
    assert seen["transform"].strip() == SIX
    seen.clear()
    main(["check", *rest, "--", SIX])
    assert seen["transform"].strip() == SIX
    record, _, _ = _transform_record(seen["transform"], None, 0.5, None)
    assert np.allclose(np.asarray(record["matrix"])[:2].ravel(), [float(v) for v in SIX.split(",")])


def test_check_help_says_how_to_give_a_negative_first_number(capsys):
    with pytest.raises(SystemExit):
        main(["check", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "negative" in text and "quoted" in text and "after --" in text


def _doc(residual, reasons, reason, limit=28):
    return {"section": "V10T03-279-B1", "layer": "layer", "tier": "pending", "residual_um": residual, "status": "needs_review",
            "reasons": reasons, "reason": reason, "limits": {"nucleus_um": 3, "tissue_um": limit}}


PENDING = {"code": "pending", "text": "No candidate was measured below the tissue limit on tissue the fit did not see."}
REASON = "covered_share 0.80; passed_share 0.80 at 28 um (needs at least 0.9)"


def test_the_verdict_prints_the_records_reason_verbatim_and_never_says_no_candidate_beside_a_small_error(monkeypatch, capsys):
    monkeypatch.setattr(cli, "align_pair", lambda *a, **k: _doc(0.53, [PENDING], REASON))
    args = ["align", "m", "--image", "i", "--out", "o"]
    assert main(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("V10T03-279-B1/layer: pending, 0.53 um") and out[1] == f"  {REASON}"
    assert "No candidate was measured" not in "\n".join(out)
    monkeypatch.setattr(cli, "align_pair", lambda *a, **k: _doc(500.0, [PENDING], REASON))
    main(args)
    out = capsys.readouterr().out
    assert REASON in out and "No candidate was measured below the tissue limit" in out
    monkeypatch.setattr(cli, "align_pair", lambda *a, **k: _doc(None, [PENDING], None))
    main(args)
    assert "not measured" in capsys.readouterr().out


def test_a_stored_record_carries_the_reason_the_measurement_wrote():
    outcome = {"first": {}, "result": {"tier": "pending", "residual_p90_um": 0.53, "reason": REASON}, "transform": {"matrix": np.eye(3).tolist()},
               "kept": False, "source": "fit", "search": None, "proposer": None, "reference_image": None, "keypoints": None,
               "cross_checks": [], "needs_review": ["pending"], "candidates": [], "evidence": {}, "notes": []}
    assert transform_document("S", "layer", "spots", outcome, Settings())["reason"] == REASON
    outcome["result"] = {"tier": "pending", "residual_p90_um": 0.5, "measurement": {"reason": "from the keypoints"}}
    assert transform_document("S", "layer", "spots", outcome, Settings())["reason"] == "from the keypoints"
