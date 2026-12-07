"""Admin insights: the month rule, the month filling and the API's checks."""

from unittest.mock import patch

import pytest

from app.api.routes import admin_insights as routes
from app.repositories.admin_insights_repository import MONTH_PATTERN, fill_months, get_insights
from main import app
from fastapi.testclient import TestClient


def test_quiet_months_between_the_first_and_last_show_as_zero():
    filled = fill_months({"2027-01": 6, "2027-04": 3, "2027-06": 2})
    assert [m["month"] for m in filled] == [f"2027-0{i}" for i in range(1, 7)]
    assert [m["bookings"] for m in filled] == [6, 0, 0, 3, 0, 2]


def test_months_run_across_a_new_year():
    filled = fill_months({"2026-11": 1, "2027-02": 4})
    assert [m["month"] for m in filled] == ["2026-11", "2026-12", "2027-01", "2027-02"]


def test_no_data_means_no_months():
    assert fill_months({}) == []


@pytest.mark.parametrize("good", ["01", "09", "12"])
def test_month_pattern_accepts_a_month_of_the_year(good):
    assert MONTH_PATTERN.match(good)


@pytest.mark.parametrize("bad", ["13", "00", "1", "001", "2027-01", "x", "' OR 1=1 --"])
def test_month_pattern_rejects_everything_else(bad):
    assert not MONTH_PATTERN.match(bad)
    with pytest.raises(ValueError):
        get_insights(bad)


def test_api_rejects_bad_filters_before_touching_the_database(act_as_admin):
    client = TestClient(app)
    with patch.object(routes, "get_insights") as fake:
        assert client.get("/api/admin/insights?ship_month=13").status_code == 422
        assert client.get("/api/admin/insights?ship_year=27").status_code == 422
        assert client.get("/api/admin/insights?year=abcd").status_code == 422
    fake.assert_not_called()


def test_api_passes_good_filters_and_blank_ones(act_as_admin):
    client = TestClient(app)
    with patch.object(routes, "get_insights", return_value={"ok": True}) as fake:
        assert client.get("/api/admin/insights?ship_month=01&ship_year=2026&year=2027").json() == {"ok": True}
        client.get("/api/admin/insights?ship_month=&ship_year=&year=")
        client.get("/api/admin/insights?ship_month=02")
    assert [c.args for c in fake.call_args_list] == [
        ("01", "2026", "2027"), (None, None, None), ("02", None, None),
    ]


def test_one_year_shows_january_to_december_with_zeros():
    filled = fill_months({"2027-01": 6, "2027-09": 5, "2028-02": 2}, "2027")
    assert [m["month"] for m in filled] == [f"2027-{m:02d}" for m in range(1, 13)]
    assert filled[0]["bookings"] == 6 and filled[8]["bookings"] == 5
    assert sum(m["bookings"] for m in filled) == 11  # 2028's booking is not in 2027


@pytest.mark.parametrize("bad", ["27", "20277", "abcd", "2027-01", "' OR 1=1"])
def test_year_must_be_four_digits(bad):
    with pytest.raises(ValueError):
        get_insights(None, None, bad)
