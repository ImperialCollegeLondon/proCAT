"""Unit tests for the analytics module."""

import datetime as dt

import pytest

from main.analytics import (
    get_funding_per_budget_type,
    get_funding_per_department,
    get_funding_per_faculty,
    get_funding_per_funding_body,
    get_project_count_per_department,
    get_project_count_per_faculty,
    get_project_count_per_funding_body,
    get_projects_active_between,
)
from main.models import (
    NONE_FUNDING_BODY_NAME,
    AnalysisCode,
    Department,
    Funding,
    FundingBody,
    Project,
)


@pytest.fixture
def projects_list(db):
    """A list of projects to cover a broad range of attributes.

    Aim to cover a range of departments, faculties, start and end dates and statuses.
    """
    department_list = [
        Department(name="Mathematics", faculty="Faculty of Natural Sciences"),
        Department(name="Computing", faculty="Faculty of Engineering"),
        Department(name="Materials", faculty="Faculty of Engineering"),
        Department(name="Physics", faculty="Faculty of Natural Sciences"),
        Department(name="Immunology and Inflammation", faculty="Faculty of Medicine"),
        Department(name="ICT", faculty="Other"),
    ]
    Department.objects.bulk_create(department_list)

    projects_list = [
        Project(
            name="Calcul8",
            department=Department.objects.get(name="Mathematics"),
            start_date="2023-02-01",
            end_date="2026-05-04",
            status="Finished",
        ),
        Project(
            name="ProjectX",
            department=Department.objects.get(name="Computing"),
            start_date="2026-05-04",
            end_date="2029-08-07",
            status="Not done",
        ),
        Project(
            name="Picobots",
            department=Department.objects.get(name="Materials"),
            start_date="2023-02-01",
            end_date="2027-01-01",
            status="Active",
        ),
        Project(
            name="Astro0",
            department=Department.objects.get(name="Physics"),
            start_date="2028-07-06",
            end_date="2039-12-31",
            status="Tentative",
        ),
        Project(
            name="Rust++",
            department=Department.objects.get(name="Computing"),
            start_date="2027-01-10",
            end_date="2028-01-09",
            status="Confirmed",
        ),
        Project(
            name="Vaxin7",
            department=Department.objects.get(name="Immunology and Inflammation"),
            start_date="2024-04-04",
            end_date="2025-05-05",
            status="Finished",
        ),
        Project(
            name="Vaxin8",
            department=Department.objects.get(name="Immunology and Inflammation"),
            start_date="2025-05-05",
            end_date="2028-08-08",
            status="Maintenance",
        ),
        Project(
            name="Great Project",
            department=Department.objects.get(name="ICT"),
            start_date="2023-02-01",
            end_date="2029-08-07",
            status="Active",
        ),
    ]

    Project.objects.bulk_create(projects_list)

    return projects_list


@pytest.fixture
def fundings_list(db, projects_list):
    """A list of fundings to cover a broad range of budget types."""
    maths = FundingBody.objects.create(name="MathsProjectFunder55")
    med_tech = FundingBody.objects.create(name="MedFunds", programme="Tech")
    med_core = FundingBody.objects.create(name="MedFunds", programme="Core")
    secret = FundingBody.objects.create(name="SecretTechOrg", programme="Division51")
    pico = FundingBody.objects.create(name="Picotechnology Research Centre")

    fundings_list = [
        Funding(
            project=Project.objects.get(name="Calcul8"),
            cost_centre="abc",
            source="External",
            funding_body=maths,
            analysis_code=AnalysisCode.objects.get(code=165138),
            budget=12.34,
        ),
        Funding(
            project=Project.objects.get(name="Great Project"),
            cost_centre=None,
            source="Internal",
            analysis_code=None,
            budget=23.45,
        ),
        Funding(
            project=Project.objects.get(name="Vaxin7"),
            cost_centre="jkl",
            source="External",
            funding_body=med_tech,
            analysis_code=AnalysisCode.objects.get(code=182130),
            budget=34.56,
        ),
        Funding(
            project=Project.objects.get(name="Vaxin8"),
            cost_centre="jkl",
            source="External",
            funding_body=med_core,
            analysis_code=AnalysisCode.objects.get(code=182130),
            budget=45.67,
        ),
        Funding(
            project=Project.objects.get(name="Vaxin8"),
            cost_centre="jkl",
            source="External",
            funding_body=med_tech,
            analysis_code=AnalysisCode.objects.get(code=165138),
            budget=56.78,
        ),
        Funding(
            project=Project.objects.get(name="ProjectX"),
            cost_centre="uvw",
            source="External",
            funding_body=secret,
            analysis_code=AnalysisCode.objects.get(code=165134),
            budget=67.89,
        ),
        Funding(
            project=Project.objects.get(name="Picobots"),
            cost_centre="pqr",
            source="External",
            funding_body=pico,
            analysis_code=AnalysisCode.objects.get(code=165138),
            budget=78.90,
        ),
    ]
    Funding.objects.bulk_create(fundings_list)

    return fundings_list


def test_get_project_count_per_department(projects_list: list[Project]):
    """Test the get_project_count_per_department function.

    projects_list fixture contains:
    - 1 Mathematics
    - 2 Computing
    - 1 Materials
    - 1 Physics
    - 2 Immunology and Inflammation
    - 1 ICT
    """
    proj_per_dept = get_project_count_per_department(projects_list)

    assert proj_per_dept["Mathematics"] == 1
    assert proj_per_dept["Computing"] == 2
    assert proj_per_dept["Materials"] == 1
    assert proj_per_dept["Physics"] == 1
    assert proj_per_dept["Immunology and Inflammation"] == 2
    assert proj_per_dept["ICT"] == 1


def test_get_project_count_per_faculty(projects_list: list[Project]):
    """Test the get_project_count_per_faculty function.

    projects_list fixture contains:
    - 2 FoNS,
    - 3 FoE,
    - 2 FoM,  codespell:ignore
    - 0 IBS,
    - 1 Other
    """
    proj_per_faculty = get_project_count_per_faculty(projects_list)

    assert proj_per_faculty["Faculty of Natural Sciences"] == 2
    assert proj_per_faculty["Faculty of Engineering"] == 3
    assert proj_per_faculty["Faculty of Medicine"] == 2
    assert proj_per_faculty.get("Imperial Business School") is None
    assert proj_per_faculty["Other"] == 1


def test_get_funding_per_department(
    projects_list: list[Project], fundings_list: list[Funding]
):
    """Test the get_funding_per_department function."""
    fund_per_dept = get_funding_per_department(projects_list)

    assert fund_per_dept["Mathematics"] == 12.34
    assert fund_per_dept["Computing"] == 67.89
    assert fund_per_dept["Materials"] == 78.90
    assert fund_per_dept["Physics"] == 0
    assert fund_per_dept["Immunology and Inflammation"] == 34.56 + 45.67 + 56.78
    assert fund_per_dept["ICT"] == 23.45


def test_get_funding_per_faculty(
    projects_list: list[Project], fundings_list: list[Funding]
):
    """Test the get_funding_per_faculty function."""
    fund_per_fac = get_funding_per_faculty(projects_list)

    assert fund_per_fac["Faculty of Natural Sciences"] == 12.34
    assert fund_per_fac["Faculty of Engineering"] == 67.89 + 78.90
    assert fund_per_fac["Faculty of Medicine"] == 34.56 + 45.67 + 56.78
    assert fund_per_fac.get("Imperial Business School") is None
    assert fund_per_fac["Other"] == 23.45


def test_get_funding_per_budget_type(
    projects_list: list[Project], fundings_list: list[Funding]
):
    """Test the get_budget_per_budget_type function."""
    fund_per_budget_type = get_funding_per_budget_type(projects_list)

    # Three with code=165138 (Other)
    assert fund_per_budget_type["Other"] == 12.34 + 56.78 + 78.90

    # One with None (Internal)
    assert fund_per_budget_type["Internal"] == 23.45

    # One with code=165134 (Non-FEC)
    assert fund_per_budget_type["Non-FEC"] == 67.89

    # Two with code=182130 (FEC DA)
    assert fund_per_budget_type["FEC DA"] == 34.56 + 45.67

    # Zero with code=165133 (FEC DI)
    assert fund_per_budget_type.get("FEC DI") == 0


def test_get_project_count_per_funding_body(
    projects_list: list[Project], fundings_list: list[Funding]
):
    """Test the get_project_count_per_funding_body function."""
    proj_per_funder = get_project_count_per_funding_body(projects_list)

    assert proj_per_funder["MathsProjectFunder55"] == 1
    assert proj_per_funder[NONE_FUNDING_BODY_NAME] == 1
    assert proj_per_funder["MedFunds"] == 3
    assert proj_per_funder["SecretTechOrg"] == 1
    assert proj_per_funder["Picotechnology Research Centre"] == 1


def test_get_funding_per_funding_body(
    projects_list: list[Project], fundings_list: list[Funding]
):
    """Test the get_funding_per_funding_body function."""
    fund_per_funder = get_funding_per_funding_body(projects_list)

    assert fund_per_funder["MathsProjectFunder55"] == 12.34
    assert fund_per_funder[NONE_FUNDING_BODY_NAME] == 23.45
    assert fund_per_funder["MedFunds"] == 34.56 + 45.67 + 56.78
    assert fund_per_funder["SecretTechOrg"] == 67.89
    assert fund_per_funder["Picotechnology Research Centre"] == 78.90


@pytest.mark.usefixtures("fundings_list", "projects_list")
def test_get_projects_active_between():
    """Test the get_projects_active_between function."""
    from_date = dt.date(2025, 10, 15)
    to_date = dt.date(2026, 10, 14)

    projects = get_projects_active_between(from_date, to_date)

    # Finished in past 12 months
    assert Project.objects.get(name="Calcul8") in projects

    # Project initiated, but work not started
    assert Project.objects.get(name="ProjectX") not in projects

    # Started, not finished
    assert Project.objects.get(name="Picobots") in projects

    # Future start date (tentative)
    assert Project.objects.get(name="Astro0") not in projects

    # Future start date (confirmed)
    assert Project.objects.get(name="Rust++") not in projects

    # Finished more than 12 months ago
    assert Project.objects.get(name="Vaxin7") not in projects

    # Currently in maintenance period
    assert Project.objects.get(name="Vaxin8") in projects

    # Started, not finished, but neither funded
    assert Project.objects.get(name="Great Project") not in projects


@pytest.mark.usefixtures("fundings_list", "projects_list")
def test_get_projects_active_between_includes_both_ends():
    """Projects starting on the last day or ending on the first day are included."""
    # Vaxin7 ends and Vaxin8 starts on 2025-05-05
    day = dt.date(2025, 5, 5)
    assert Project.objects.get(name="Vaxin7") in get_projects_active_between(
        day, day + dt.timedelta(days=30)
    )
    assert Project.objects.get(name="Vaxin8") in get_projects_active_between(
        day - dt.timedelta(days=30), day
    )
