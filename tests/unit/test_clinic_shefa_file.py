"""The fictional শেফা ক্লিনিক the collector's live agent talks about (configs/clinic.shefa.yaml)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from shefa.clinic import department_names
from shefa.clinic.loader import import_directory_file
from shefa.clinic.store import ClinicStore
from shefa.collector.live import SANDBOX_CLINIC

DEPARTMENTS = [
    "Medicine", "Urology", "Obstetrics & Gynaecology", "Paediatrics", "Cardiology",
    "Orthopaedics", "ENT", "Dermatology",
]  # fmt: skip
TITLES = {"Professor", "Associate Professor", "Assistant Professor", "Consultant"}
OPEN_DAYS = {"Sat", "Sun", "Mon", "Tue", "Wed", "Thu"}


@pytest.fixture(scope="module")
def data():
    return yaml.safe_load(Path(SANDBOX_CLINIC).read_text(encoding="utf-8"))


def test_it_loads_with_eight_departments_of_two_or_three_doctors(tmp_path, data):
    counts = import_directory_file(ClinicStore(tmp_path / "c.db"), SANDBOX_CLINIC)
    assert counts["departments"] == 8
    assert [d["name"] for d in data["departments"]] == DEPARTMENTS
    for dept in data["departments"]:
        assert 2 <= len(dept["doctors"]) <= 3, dept["name"]
        assert department_names.key_for(dept["name"], dept["name_bn"]), dept["name"]


def test_every_doctor_has_a_title_degrees_fee_room_and_a_schedule(data):
    surnames = []
    for dept in data["departments"]:
        for doctor in dept["doctors"]:
            profile = doctor["profile"]
            assert profile["designation"] in TITLES
            assert doctor["qualification"].startswith("MBBS")
            assert 600 <= doctor["visit_fee"] <= 1500
            assert profile["room"] and doctor["schedule"]
            surnames.append(doctor["name"].split()[-1])
    assert len(surnames) == len(set(surnames))  # "ডাক্তার সাহা" is always one doctor


def test_each_department_has_a_doctor_off_on_an_open_day(data):
    for dept in data["departments"]:
        off = [
            OPEN_DAYS - {d for window in doctor["schedule"] for d in window["days"]}
            for doctor in dept["doctors"]
        ]
        assert any(off), dept["name"]
        assert all("Fri" not in w["days"] for doc in dept["doctors"] for w in doc["schedule"])


def test_what_each_department_sees_is_in_both_languages_and_shared_by_its_doctors(data):
    for dept in data["departments"]:
        sees = [doctor["profile"]["conditions"] for doctor in dept["doctors"]]
        assert all(s == sees[0] for s in sees)
        assert sees[0]["bn"] and sees[0]["en"]


def test_burning_urination_fits_urology_and_gynaecology(data):
    def sees(name: str) -> str:
        dept = next(d for d in data["departments"] if d["name"] == name)
        return " ".join(dept["doctors"][0]["profile"]["conditions"]["bn"])

    assert "প্রস্রাবে জ্বালাপোড়া" in sees("Urology")
    assert "প্রস্রাবে জ্বালাপোড়া" in sees("Obstetrics & Gynaecology")
