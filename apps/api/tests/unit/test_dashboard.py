import pytest
from pydantic import ValidationError

from app.api.dashboard import DashboardResponse
from app.main import create_app


def test_dashboard_contract():
    schema = create_app().openapi()
    operation = schema["paths"]["/api/v1/dashboard"]["get"]
    assert operation["operationId"] == "getDashboard"
    assert operation["security"] == [{"SessionCookie": []}]
    assert set(operation["responses"]) == {"200", "401", "403", "500", "503"}
    for response in operation["responses"].values():
        assert {"Cache-Control", "X-Request-ID"} <= response["headers"].keys()
    assert set(schema["components"]["schemas"]["StatusCounts"]["required"]) == {
        "AVAILABLE",
        "ON_LOAN",
        "MAINTENANCE",
        "RETIRED",
    }


@pytest.mark.parametrize("value", [None, -1, True, 0.5, "1", 2])
def test_dashboard_rejects_invalid_or_inconsistent_counts(value):
    counts = {"AVAILABLE": 0, "ON_LOAN": 0, "MAINTENANCE": 0}
    if value is not None:
        counts["RETIRED"] = value
    with pytest.raises(ValidationError):
        DashboardResponse.model_validate({"total": 1, "by_status": counts})
