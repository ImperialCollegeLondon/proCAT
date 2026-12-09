"""Tests for the timeseries module."""

from datetime import datetime, time, timedelta

import pandas as pd
import pytest
from django.conf import settings
from django.utils import timezone


def test_update_timeseries():
    """Test the update_timeseries function."""
    from main import models, timeseries

    dates = pd.date_range(
        pd.Timestamp(timezone.now().date()),
        pd.Timestamp(timezone.now().date() + timedelta(14)),
        inclusive="left",
        tz=settings.TIME_ZONE,
    )
    ts = pd.Series(0.0, index=dates)
    capacity = models.Capacity(value=0.5, start_date=timezone.now().date())
    capacity.end_date = timezone.now().date() + timedelta(7)
    assert ts.value_counts()[0.0] == 14

    ts = timeseries.update_timeseries(ts, capacity, "value")
    # The end date is excluded, weekends are included
    assert ts.value_counts()[capacity.value] == 7
    assert ts.value_counts()[0.0] == 7


@pytest.mark.django_db
@pytest.mark.parametrize(
    ["start_date", "end_date", "plot_start_date", "plot_end_date"],
    [
        [
            timezone.now().date() + timedelta(7),
            timezone.now().date() + timedelta(14),
            timezone.now(),
            timezone.now() + timedelta(21),
        ],
        [
            timezone.now().date(),
            timezone.now().date() + timedelta(21),
            timezone.now() + timedelta(7),
            timezone.now() + timedelta(14),
        ],
        [
            timezone.now().date(),
            timezone.now().date() + timedelta(20),
            timezone.now() + timedelta(4),
            timezone.now() + timedelta(30),
        ],
    ],
)
def test_get_effort_timeseries(
    department,
    user,
    analysis_code,
    start_date,
    end_date,
    plot_start_date,
    plot_end_date,
):
    """Test the get_effort_timeseries function."""
    from main import models, timeseries

    project = models.Project.objects.create(
        name="ProCAT",
        department=department,
        lead=user,
        status="Active",
        start_date=start_date,
        end_date=end_date,
    )

    models.Funding.objects.create(
        project=project,
        source="External",
        cost_centre="centre",
        activity="G12345",
        analysis_code=analysis_code,
        budget=1000.00,
        daily_rate=100.00,
    )

    # Create a default phase covering the whole project
    assert project.total_effort
    models.ProjectPhase.from_days(
        days=project.total_effort,
        project=project,
        start_date=project.start_date,
        end_date=project.end_date,
    )

    ts = timeseries.get_effort_timeseries(plot_start_date, plot_end_date)
    assert isinstance(ts, pd.Series)

    n_entries = ts.value_counts()[project.fte().iloc[0]]

    # get intersecting dates
    project_days = pd.date_range(start_date, end_date, tz=settings.TIME_ZONE)
    plot_days = pd.date_range(
        plot_start_date.date(), plot_end_date.date(), tz=settings.TIME_ZONE
    )
    n_days = len(project_days.intersection(plot_days))
    assert n_entries == n_days


@pytest.mark.django_db
def test_get_effort_timeseries_status_filter(
    department,
    user,
    analysis_code,
):
    """Test the get_effort_timeseries function filters by project status."""
    from main import models, timeseries

    start_date, end_date = (
        timezone.now(),
        timezone.now() + timedelta(21),
    )
    active_project = models.Project.objects.create(
        name="Active project",
        department=department,
        lead=user,
        status="Active",
        start_date=start_date,
        end_date=end_date,
    )
    tentative_project = models.Project.objects.create(
        name="Tentative project",
        department=department,
        lead=user,
        status="Tentative",
        start_date=start_date,
        end_date=end_date,
    )

    models.Funding.objects.create(
        project=active_project,
        source="External",
        cost_centre="centre",
        activity="G12345",
        analysis_code=analysis_code,
        budget=1000.00,
        daily_rate=100.00,
    )
    models.Funding.objects.create(
        project=tentative_project,
        source="External",
        cost_centre="centre",
        activity="G12345",
        analysis_code=analysis_code,
        budget=2000.00,
        daily_rate=400.00,
    )

    # Check effort is totalled over all projects with no status filter
    ts = timeseries.get_effort_timeseries(start_date, end_date)
    assert ts.iloc[0] == active_project.fte().iloc[0] + tentative_project.fte().iloc[0]

    # Check with status filter
    ts = timeseries.get_effort_timeseries(start_date, end_date, ["Active"])
    assert ts.iloc[0] == active_project.fte().iloc[0]

    ts = timeseries.get_effort_timeseries(start_date, end_date, ["Tentative"])
    assert ts.iloc[0] == tentative_project.fte().iloc[0]


@pytest.mark.django_db
def test_effort_timeseries_includes_project_starting_on_last_day(department, user):
    """A project starting the last day of the (closed) window is part of it."""
    from main import models, timeseries

    plot_start, plot_end = timezone.now(), timezone.now() + timedelta(7)
    models.Project.objects.create(
        name="Starts on the last day",
        department=department,
        lead=user,
        status="Active",
        start_date=plot_end.date(),
        end_date=plot_end.date() + timedelta(14),
    )

    # With no projects overlapping the window, nothing to sum over and the result is
    # not a series, so getting one means the project has been picked up.
    ts = timeseries.get_effort_timeseries(plot_start, plot_end)
    assert isinstance(ts, pd.Series)
    assert ts.index[-1].date() == plot_end.date()


@pytest.mark.django_db
def test_get_team_members_timeseries(user, django_user_model):
    """Test the get_team_members_timeseries function."""
    from main import models, timeseries

    another_user = django_user_model.objects.create_user(
        first_name="test2",
        last_name="user",
        email="test.user@mail.com",
        password="1234",
        username="testuser2",
    )

    models.Capacity.objects.create(
        user=user, value=0.5, start_date=timezone.now().date()
    )
    models.Capacity.objects.create(
        user=another_user, value=0.7, start_date=timezone.now().date() + timedelta(7)
    )
    plot_start_date, plot_end_date = (
        timezone.now() - timedelta(7),
        timezone.now() + timedelta(28),
    )
    ts = timeseries.get_team_members_timeseries(plot_start_date, plot_end_date)
    ts_index = ts.index.tz_localize(None)
    assert isinstance(ts, pd.Series)
    assert all(ts[ts_index < pd.to_datetime(timezone.now().date())] == 0)
    assert all(
        ts[
            (pd.to_datetime(timezone.now().date()) <= ts_index)
            * (ts_index < pd.to_datetime(timezone.now().date() + timedelta(7)))
        ]
        == 1
    )
    assert all(
        ts[ts_index >= pd.to_datetime(timezone.now().date() + timedelta(7))] == 2
    )


@pytest.mark.django_db
def test_get_team_members_timeseries_handover(user):
    """A user changing capacity is counted once, also on the handover day."""
    from main import models, timeseries

    today = timezone.now().date()
    handover = today + timedelta(7)
    models.Capacity.objects.create(user=user, value=0.5, start_date=today)
    models.Capacity.objects.create(user=user, value=0.7, start_date=handover)

    plot_start_date = timezone.now() - timedelta(7)
    plot_end_date = timezone.now() + timedelta(28)

    ts = timeseries.get_team_members_timeseries(plot_start_date, plot_end_date)
    dates = ts.index.tz_localize(None)

    # All days are included, weekends too, and both ends of the window
    assert len(ts) == 36
    assert ts.index[-1].date() == plot_end_date.date()
    assert all(ts[dates < pd.Timestamp(today)] == 0)
    assert all(ts[dates >= pd.Timestamp(today)] == 1)
    assert ts[dates == pd.Timestamp(handover)].iloc[0] == 1


@pytest.mark.django_db
@pytest.mark.parametrize("zero_after", [7, 28])
def test_get_team_members_timeseries_zero_capacity_ends_previous(user, zero_after):
    """A zero capacity ends the previous one on its start date, last day included."""
    from main import models, timeseries

    today = timezone.now().date()
    zero_start = today + timedelta(zero_after)
    models.Capacity.objects.create(user=user, value=0.5, start_date=today)
    models.Capacity.objects.create(user=user, value=0, start_date=zero_start)

    plot_start_date = timezone.now() - timedelta(7)
    plot_end_date = timezone.now() + timedelta(28)

    ts = timeseries.get_team_members_timeseries(plot_start_date, plot_end_date)
    dates = ts.index.tz_localize(None)

    assert all(ts[dates < pd.Timestamp(today)] == 0)
    assert all(
        ts[(dates >= pd.Timestamp(today)) & (dates < pd.Timestamp(zero_start))] == 1
    )
    assert all(ts[dates >= pd.Timestamp(zero_start)] == 0)


@pytest.mark.django_db
def test_get_capacity_timeseries(user):
    """Test the get_capacity_timeseries function."""
    from main import models, timeseries

    capacity_A = models.Capacity.objects.create(
        user=user, value=0.5, start_date=timezone.now().date()
    )
    capacity_B = models.Capacity.objects.create(
        user=user, value=0.7, start_date=timezone.now().date() + timedelta(7)
    )
    plot_start_date, plot_end_date = timezone.now(), timezone.now() + timedelta(28)
    ts = timeseries.get_capacity_timeseries(plot_start_date, plot_end_date)
    assert isinstance(ts, pd.DataFrame)
    aggregate = ts.sum(axis=1)
    assert aggregate.value_counts()[capacity_A.value] == 7
    # The window is closed, so it has 29 days
    assert aggregate.value_counts()[capacity_B.value] == 22


@pytest.mark.django_db
def test_plot_windows_are_closed_and_consistent(user, project):
    """All timeseries over the same window have the same index, ends included.

    Regression test for #901: the effort timeseries had one day more than the rest.
    """
    from main import models, timeseries

    plot_start_date = timezone.now()
    plot_end_date = plot_start_date + timedelta(28)
    models.Capacity.objects.create(
        user=user, value=0.5, start_date=plot_start_date.date()
    )
    models.Funding.objects.create(project=project, source="Internal", budget=1000.00)
    models.Allocation.objects.create(
        project=project,
        user=user,
        start_date=plot_start_date,
        end_date=plot_end_date,
        value=0.5,
    )

    effort = timeseries.get_effort_timeseries(plot_start_date, plot_end_date)
    internal = timeseries.get_internal_effort_timeseries(plot_start_date, plot_end_date)
    capacity = timeseries.get_capacity_timeseries(plot_start_date, plot_end_date)
    members = timeseries.get_team_members_timeseries(plot_start_date, plot_end_date)
    allocation = timeseries.get_allocation_timeseries(plot_start_date, plot_end_date)

    expected = pd.date_range(
        plot_start_date.date(), plot_end_date.date(), tz=settings.TIME_ZONE
    )
    assert len(expected) == 29
    assert capacity.index.equals(expected)
    assert allocation[str(user)].index.equals(expected)
    assert effort.index.equals(expected)
    assert internal.index.equals(expected)
    assert members.index.equals(expected)
    assert capacity.index[-1].date() == plot_end_date.date()


@pytest.mark.django_db
def test_get_cost_recovery_timeseries(department, user, analysis_code, funding_body):
    """Test the get_cost_recovery_timeseries function."""
    from main import models, report, timeseries, utils

    today = timezone.now().date()

    # Create a project and associated funding
    project = models.Project.objects.create(
        name="ProCAT",
        department=department,
        lead=user,
        start_date=today - timedelta(days=365),
        end_date=today,
        status="Active",
        charging="Actual",
    )
    # Create funding objects (monthly charge will be created for each)
    models.Funding.objects.create(  # expires first
        project=project,
        source="External",
        funding_body=funding_body,
        cost_centre="centre",
        activity="G12345",
        analysis_code=analysis_code,
        expiry_date=today + timedelta(15),
        budget=500.00,
        daily_rate=400.00,
    )  # 1.25 days worth of funds
    models.Funding.objects.create(
        project=project,
        source="External",
        funding_body=funding_body,
        cost_centre="centre",
        activity="G56789",
        analysis_code=analysis_code,
        expiry_date=today + timedelta(30),
        budget=5000.00,
        daily_rate=400.00,
    )

    # Create time entries (1.5 days total) in last month
    end_last_month = today.replace(day=1) - timedelta(days=1)
    start_last_month = end_last_month.replace(day=1)
    models.TimeEntry.objects.create(
        user=user,
        project=project,
        start_time=datetime.combine(start_last_month, time(hour=9)),
        end_time=datetime.combine(start_last_month, time(hour=16)),
    )  # 7 hours total
    models.TimeEntry.objects.create(
        user=user,
        project=project,
        start_time=datetime.combine(start_last_month, time(hour=10)),
        end_time=datetime.combine(start_last_month, time(hour=13, minute=30)),
    )  # 3.5 hours total

    # Create monthly charges
    report.create_actual_monthly_charges(project, start_last_month, end_last_month)

    # Create an additional time entry that will be added to the timeseries but NOT
    # the monthly charge total
    models.TimeEntry.objects.create(
        user=user,
        project=project,
        start_time=datetime.combine(start_last_month, time(hour=11)),
        end_time=datetime.combine(start_last_month, time(hour=18)),
    )  # 7 hours total

    # Create cost recovery timeseries
    dates = utils.get_month_dates_for_previous_years()
    ts, charge_totals = timeseries.get_cost_recovery_timeseries(dates)

    # Get expected value
    n_days = round((pd.Timestamp(start_last_month).days_in_month / 365) * 220)
    expected_value = 17.5 / 7 / n_days
    assert isinstance(ts, pd.Series)
    assert ts.value_counts()[expected_value] == end_last_month.day

    # £500 charged to funding A; £100 charged to funding B
    assert charge_totals[-1] == 600.00


@pytest.mark.django_db
def test_get_cost_recovery_timeseries_includes_last_day_of_month(user, project):
    """Time entries logged on the last day of the month are counted."""
    from main import models, timeseries, utils

    today = timezone.now().date()
    end_last_month = today.replace(day=1) - timedelta(days=1)
    start_last_month = end_last_month.replace(day=1)

    models.TimeEntry.objects.create(
        user=user,
        project=project,
        start_time=datetime.combine(end_last_month, time(hour=9), tzinfo=settings.TZ),
        end_time=datetime.combine(end_last_month, time(hour=16), tzinfo=settings.TZ),
    )  # 7 hours on the last day of the month, 1 day

    dates = utils.get_month_dates_for_previous_years()
    ts, _ = timeseries.get_cost_recovery_timeseries(dates)

    n_days = round((pd.Timestamp(start_last_month).days_in_month / 365) * 220)
    # The value is assigned to every calendar day of the month
    assert ts.sum() == pytest.approx(end_last_month.day * 1 / n_days)


@pytest.mark.django_db
def test_get_cost_recovery_timeseries_equal_to_num_people(
    department, user, analysis_code, funding_body
):
    """Test the get_cost_recovery_timeseries function when all time in project work.

    Tests the value given is equal to the number of people working if all time is
    invested in project work.
    """
    from main import models, report, timeseries, utils

    today = timezone.now().date()

    # Create a project and associated funding
    project = models.Project.objects.create(
        name="ProCAT",
        department=department,
        lead=user,
        start_date=today - timedelta(days=365),
        end_date=today + timedelta(days=365),
        status="Active",
        charging="Actual",
    )
    # Create funding objects
    models.Funding.objects.create(
        project=project,
        source="External",
        funding_body=funding_body,
        cost_centre="centre",
        activity="G12345",
        analysis_code=analysis_code,
        expiry_date=today + timedelta(15),
        budget=1900.00,
        daily_rate=200.00,
    )
    models.Funding.objects.create(
        project=project,
        source="External",
        funding_body=funding_body,
        cost_centre="centre",
        activity="G12345",
        analysis_code=analysis_code,
        expiry_date=today + timedelta(30),
        budget=540000.00,
        daily_rate=123.00,
    )

    end_last_month = today.replace(day=1) - timedelta(days=1)
    start_last_month = end_last_month.replace(day=1)
    n_working_days = round((pd.Timestamp(start_last_month).days_in_month / 365) * 220)

    # Create 2 time entries where number of hours is exactly equal to the full capacity
    # of an individual (7 * n_working_days)
    start_time = datetime.combine(start_last_month, time(hour=9))
    end_time = start_time + timedelta(hours=7 * n_working_days)
    models.TimeEntry.objects.create(
        user=user,
        project=project,
        start_time=start_time,
        end_time=end_time,
    )
    models.TimeEntry.objects.create(
        user=user,
        project=project,
        start_time=start_time,
        end_time=end_time,
    )

    # Create monthly charges
    report.create_actual_monthly_charges(project, start_last_month, end_last_month)

    # Create cost recovery timeseries
    dates = utils.get_month_dates_for_previous_years()
    ts = timeseries.get_cost_recovery_timeseries(dates)[0]

    # Expected value for 2 individuals working full-time on projects would be 2.0
    assert ts.value_counts()[2.0] == end_last_month.day


@pytest.mark.django_db
def test_get_allocation_timeseries(user, project):
    """Test the get_allocation_timeseries function."""
    from main import models, timeseries

    plot_start_date = timezone.now()
    plot_end_date = plot_start_date + timedelta(28)
    models.Allocation.objects.create(
        project=project,
        user=user,
        start_date=plot_start_date,
        end_date=plot_end_date,
        value=0.5,
    )
    ts = timeseries.get_allocation_timeseries(plot_start_date, plot_end_date)

    assert str(user) in ts
    for df in ts.values():
        assert isinstance(df, pd.DataFrame)

    allocated_projects = models.Allocation.objects.filter(user=user)
    assert all(
        allocation.project.name in ts[str(user)].columns
        for allocation in allocated_projects
    )
