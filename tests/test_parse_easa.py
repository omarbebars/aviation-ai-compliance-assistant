from pathlib import Path

import pytest

from compliance_assistant.ingest.parse_easa import OBJ, heading_pattern, parse

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def test_objective_ids():
    text = "Objective DA-01: x\nAnticipated MOC SU-LM-14:\nObjective SURK-DA-07: y\nsee Objective CO-01"
    assert [m.groups()[:2] for m in OBJ.finditer(text)] == [
        ("Objective", "DA-01"), ("Anticipated MOC", "SU-LM-14"), ("Objective", "SURK-DA-07")
    ]  # inline mentions ("see Objective CO-01") are not definitions


def test_heading_glued_number():
    assert heading_pattern("3.1.10. Verification of the AI/ML").search("x\n3.1.10.Verification of the AI/ML")


@pytest.fixture(scope="module")
def cp2():
    if not (RAW / "easa_cp_issue2.pdf").exists():
        pytest.skip("run scripts/download_sources.py first")
    return {c.section_id: c for c in parse(RAW / "easa_cp_issue2.pdf", "easa_cp2")}


@pytest.fixture(scope="module")
def cp3():
    if not (RAW / "easa_cp_issue3_proposed.pdf").exists():
        pytest.skip("run scripts/download_sources.py first")
    return {c.section_id: c for c in parse(RAW / "easa_cp_issue3_proposed.pdf", "easa_cp3")}


def test_issue2_objectives(cp2):
    assert sum(k.startswith("Objective ") for k in cp2) == 134
    # Defined on p. 91; an earlier table on p. 86 only lists it.
    assert cp2["Objective EXP-01"].page == 91
    assert {"Objective DM-02-SL", "Objective DM-02-UL"} <= set(cp2)
    da01 = cp2["Objective DA-01"]
    assert da01.parent_id == "C.3.1.1" and da01.page == 53 and not da01.proposed
    assert da01.text.startswith("Objective DA-01: The applicant should describe")
    assert "C.3.1.10" in cp2  # heading with number glued to the first word


def test_issue3_compound_ids_and_proposed_flag(cp3):
    assert {"Objective SU-LM-14", "Objective SURK-DA-07", "Objective MI-01"} <= set(cp3)
    assert all(c.proposed for c in cp3.values())
    assert "Objective R-DA-02" not in cp3  # referenced in the draft, never defined
