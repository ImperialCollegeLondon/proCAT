"""Timeseries for generating ProCAT plots.

Date range conventions used in this module:

- Plotting windows (the `start_date` and `end_date` arguments of the `get_*_timeseries`
  functions) are **closed**: both the first and the last day are part of the
  timeseries. They are all built with `_plot_dates` so they share the same index.
- Stored ranges with an explicit end (`Project`, `ProjectPhase`, `Allocation`) are
  **closed** too, consistently with how users enter them.
- A `Capacity` only has a start date and applies until the start of the next one, so
  its effective range is **half-open**. Otherwise, the day when a capacity takes over
  from the previous one would be counted twice.
- Ranges over timestamps (e.g. time entries within a month) must be half-open.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import cast

import pandas as pd
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import (
    DurationField,
    ExpressionWrapper,
    F,
    Q,
    Sum,
    Window,
)
from django.db.models.functions import Coalesce, Lead

from . import models

User = get_user_model()


def _plot_dates(start_date: datetime, end_date: datetime) -> pd.DatetimeIndex:
    """Get the dates of a plotting window, including both the first and last day.

    All the timeseries of a plot must be built on top of this function, so they have
    the same index. All calendar days are included, weekends too.

    Args:
        start_date: datetime object representing the start of the plotting period
        end_date: datetime object representing the end of the plotting period

    Returns:
        A timezone aware index with one entry per day between the start and end date,
        both included.
    """
    return pd.date_range(
        pd.Timestamp(start_date.date()),
        pd.Timestamp(end_date.date()),
        tz=settings.TIME_ZONE,
    )


def update_timeseries(
    timeseries: pd.Series[float],
    object: models.Project | models.Capacity,
    attr_name: str,
) -> pd.Series[float]:
    """Update the initialized timeseries with value from a Model object.

    The dates for the Model are used to index the timeseries. The value added is
    specified by the attr_name.

    The end date of the object is excluded: it is the date when the next object takes
    over (see `get_team_members_timeseries`), so including it would count that day
    twice.

    TODO: For advanced capacity planning, keep separate Project and User timeseries
    so these can be plotted individually.

    Args:
        timeseries: the Pandas series containing the Project or Capacity data with
            the dates of the plotting period as the index
        object: the Project or Capacity object used to update the timeseries
        attr_name: the name of the attribute representing the value to add to the
            timeseries (e.g. 'value')

    Returns:
        Pandas series containing updated timeseries data.
    """
    object_dates = pd.date_range(  # type: ignore[call-overload]
        start=object.start_date,
        end=object.end_date,  # type: ignore[union-attr]
        inclusive="left",
        tz=settings.TIME_ZONE,
    )
    # get intersection between the Model dates and the plotting dates
    index = timeseries.index.intersection(object_dates)
    timeseries[index] += float(getattr(object, attr_name))
    return timeseries


def get_effort_timeseries(
    start_date: datetime, end_date: datetime, project_statuses: list[str] | None = None
) -> pd.Series[float]:
    """Get the timeseries data for aggregated project effort.

    Args:
        start_date: datetime object representing the start of the plotting period
        end_date: datetime object representing the end of the plotting period
        project_statuses: a list of project status values to filter the Project results
            by (e.g. ['Active', 'Confirmed']), or None if no filter applied

    Returns:
        Pandas series of aggregated effort with date range as index.
    """
    dates = _plot_dates(start_date, end_date)

    # filter Projects to ensure dates exist and overlap with timeseries dates
    projects = list(
        models.Project.objects.filter(
            start_date__lte=end_date.date(),
            end_date__gte=start_date.date(),
            start_date__isnull=False,
            end_date__isnull=False,
        ).filter(  # apply status filter if supplied
            Q(status__in=project_statuses) if project_statuses else Q()
        )
    )

    timeseries = sum(project.fte(dates) for project in projects)
    return cast("pd.Series[float]", timeseries)


def get_internal_effort_timeseries(
    start_date: datetime, end_date: datetime
) -> pd.Series[float]:
    """Get the timeseries data for projects that are not included in MonthlyCharges.

    This includes internal projects that are not charged to an external funding source.

    Args:
        start_date: datetime object representing the start of the plotting period
        end_date: datetime object representing the end of the plotting period

    Returns:
        Pandas Series containing internal effort timeseries data.
    """
    dates = _plot_dates(start_date, end_date)
    # filter Projects to ensure dates exist and overlap with timeseries dates
    projects = list(
        models.Project.objects.filter(
            start_date__lte=end_date.date(),
            end_date__gte=start_date.date(),
            start_date__isnull=False,
            end_date__isnull=False,
        )
    )
    projects = [
        project
        for project in projects
        if project.funding_source.filter(source="Internal").exists()
    ]

    timeseries = sum(project.fte(dates) for project in projects)
    return cast("pd.Series[float]", timeseries)


def get_team_members_timeseries(
    start_date: datetime, end_date: datetime
) -> pd.Series[float]:
    """Get number of active team members with capacity above zero in a given period.

    The number of team members is time dependent.

    Args:
        start_date: datetime object representing the start of the plotting period
        end_date: datetime object representing the end of the plotting period

    Returns:
        The number of active team members with capacity above zero over the time period.
    """
    dates = _plot_dates(start_date, end_date)

    capacities = list(
        # Zero-valued capacities are needed here: they end the previous capacity of the
        # user, so they are skipped only once the effective end dates are known.
        models.Capacity.objects.filter(start_date__lte=end_date.date())  # type: ignore [no-redef]
        .annotate(
            end_date=Window(
                expression=Lead("start_date"),  # get start date of next capacity
                order_by=F("start_date").asc(),  # orders by ascending start date
                partition_by="user__username",
            )
        )
        # The last capacity applies until the end of the window, included. As the end
        # of a capacity is exclusive, we need the day after.
        .annotate(end_date=Coalesce("end_date", end_date.date() + timedelta(days=1)))
    )

    # initialize timeseries
    timeseries = pd.Series(0.0, index=dates)

    # By setting the capacity value to 1, we are effectively counting team members
    # active in those dates.
    for capacity in capacities:
        if capacity.value <= 0:
            continue
        capacity.value = 1.0
        timeseries = update_timeseries(timeseries, capacity, "value")

    return timeseries


def get_capacity_timeseries(start_date: datetime, end_date: datetime) -> pd.DataFrame:
    """Get the timeseries data for aggregated user capacities.

    A user may have multiple capacity entries associated. We order them by start_date
    and then calculate the trace by overriding the old values based on the newest ones.

    Args:
        start_date: datetime object representing the start of the plotting period
        end_date: datetime object representing the end of the plotting period

    Returns:
        Pandas series of aggregated capacities with date range as index.
    """
    dates = _plot_dates(start_date, end_date)
    capacities = pd.DataFrame(index=dates)

    members = User.objects.filter(groups__name="RSETeam").order_by("first_name")
    for user in members:
        full_name = str(user)
        capacities[full_name] = 0.0
        for capa in models.Capacity.objects.filter(user=user).order_by("start_date"):
            idx = capacities.index >= pd.to_datetime(capa.start_date, utc=True)
            capacities.loc[idx, full_name] = float(capa.value)

    return capacities


def get_allocation_timeseries(
    start_date: datetime, end_date: datetime
) -> dict[str, pd.DataFrame]:
    """Get the timeseries data for project allocations.

    Each user gets a DataFrame with the projects they are involved and to what level.

    Args:
        start_date: datetime object representing the start of the plotting period
        end_date: datetime object representing the end of the plotting period

    Returns:
        Pandas series of aggregated capacities with date range as index.
    """
    dates = _plot_dates(start_date, end_date)
    allocations = {}

    members = User.objects.filter(groups__name="RSETeam").order_by("first_name")
    for user in members:
        full_name = str(user)
        allocations[full_name] = pd.DataFrame(index=dates)
        for allocation in models.Allocation.objects.filter(user=user).order_by(
            "start_date"
        ):
            # If the project is already there, we add the allocation
            if allocation.project.name in allocations[full_name].columns:
                allocations[full_name][allocation.project.name] += allocation.trace(
                    dates
                )
            else:
                allocations[full_name][allocation.project.name] = allocation.trace(
                    dates
                )

    return allocations


def get_cost_recovery_timeseries(
    dates: list[tuple[date, date]],
) -> tuple[pd.Series[float], list[float]]:
    """Get the cost recovery timeseries for the previous year.

    For each month in the past year, this function aggregates all time entries and
    divides this by the number of working days in the month. The resulting value (the
    average fraction of FTE used in the month) is assigned to every day of the month.
    The total monthly charges for the month are also recorded.

    Args:
        dates: list of tuples (from oldest to most recent) containing dates for all
            months of the previous year; each tuple contains two dates for the first
            and last date of the month

    Returns:
        Tuple of Pandas series containing cost recovery timeseries data and a list of
        monthly totals.
    """
    date_range = pd.date_range(
        start=dates[0][0], end=dates[-1][1], inclusive="both", tz=settings.TIME_ZONE
    )
    # initialize timeseries
    timeseries = pd.Series(0.0, index=date_range)

    # store monthly totals for bar plot
    monthly_totals = []

    for month in dates:
        # record charge total for the month
        month_dates = pd.date_range(
            start=month[0], end=month[1], inclusive="both", tz=settings.TIME_ZONE
        )
        n_working_days = round(
            (pd.Timestamp(month[0]).days_in_month / 365) * settings.WORKING_DAYS
        )
        monthly_charges = models.MonthlyCharge.objects.filter(date=month[0])
        monthly_total = monthly_charges.aggregate(Sum("amount"))["amount__sum"]
        monthly_totals.append(float(monthly_total) if monthly_total else 0.0)

        # calculate the total time entries for the month, and work out the time logged
        # (recovered) per day across all projects. `month[1]` is the last day of the
        # month and must be included, so entries are taken up to the following midnight.
        start_time = datetime.combine(month[0], time(0, 0), tzinfo=settings.TZ)
        end_time = datetime.combine(
            month[1] + timedelta(days=1), time(0, 0), tzinfo=settings.TZ
        )
        entries = (
            models.TimeEntry.objects.filter(
                start_time__gte=start_time, start_time__lt=end_time
            )
        ).annotate(
            duration=ExpressionWrapper(
                (F("end_time") - F("start_time")), output_field=DurationField()
            ),
        )
        total_duration = entries.aggregate(Sum("duration"))[
            "duration__sum"
        ] or timedelta(0)
        recovered_per_day = total_duration.total_seconds() / 3600 / 7 / n_working_days
        timeseries[month_dates] += recovered_per_day  # Update timeseries

    return timeseries, monthly_totals
