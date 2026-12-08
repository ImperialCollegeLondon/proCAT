"""General utilities for ProCAT."""

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any, cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.management import create_permissions
from django.db.models import Case, When
from django.db.models.query import QuerySet
from django.utils import timezone
from django.utils.safestring import SafeString, mark_safe

from . import models
from .models import Funding, Project, TimeEntry

SECONDS_PER_DAY = 24 * 60 * 60

ANALYSIS_CODES = (
    {
        "code": 182130,
        "description": "FEC Directly Allocated EQP&FACILITIES",
        "notes": "FEC-like projects (typically UKRI, but could be others) at the "
        "pre-award stage (DA) - P accounts only",
    },
    {
        "code": 165133,
        "description": "FACILITIES USAGE (DI FEC PROJECTS)",
        "notes": "FEC-like projects (typically UKRI, but could be others) when costs"
        " were not budgeted (DI) - P accounts only",
    },
    {
        "code": 165134,
        "description": "CHG OUT FACILITY/NON-FEC",
        "notes": "Non-FEC projects (typically charities) in all cases (DI) - P accounts"
        " only",
    },
    {
        "code": 165138,
        "description": "FACILITIES USAGE (Internal funds)",
        "notes": "Used if charged to non-research accounts - NOT P accounts",
    },
)


def create_analysis(*args: Any) -> None:  # type: ignore [explicit-any]
    """Create default analysis codes."""
    models.AnalysisCode.objects.bulk_create(
        [models.AnalysisCode(**ac) for ac in ANALYSIS_CODES]
    )


def destroy_analysis(*args: Any) -> None:  # type: ignore [explicit-any]
    """Delete default analysis codes."""
    codes = cast("Iterable[str]", [ac["code"] for ac in ANALYSIS_CODES])
    models.AnalysisCode.objects.filter(code__in=codes).delete()


def create_HoRSE_group(apps: Any, *args: Any) -> None:  # type: ignore [explicit-any]
    """Create HoRSE group."""
    Group = apps.get_model("auth", "Group")
    Group.objects.get_or_create(name="HoRSE")[0]


def destroy_HoRSE_group(apps: Any, *args: Any) -> None:  # type: ignore [explicit-any]
    """Delete HoRSE group."""
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name="HoRSE").delete()


def create_RSETeam_group(apps: Any, *args: Any) -> None:  # type: ignore [explicit-any]
    """Create RSETeam group and add permissions."""
    Group = apps.get_model("auth", "Group")
    rse_team = Group.objects.get_or_create(name="RSETeam")[0]

    # Permissions have to be created before applying them
    for app_config in apps.get_app_configs():
        original_models_module = getattr(app_config, "models_module", None)
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = original_models_module

    # Now we get the relevant permission and add it to the group
    view_project = apps.get_model("auth", "Permission").objects.get(
        codename="view_project"
    )
    rse_team.permissions.add(view_project)


def destroy_RSETeam_group(apps: Any, *args: Any) -> None:  # type: ignore [explicit-any]
    """Delete RSETeam group.

    Note that this deletes the group but does not delete the permissions
    associated with the group, so it is not truly reversible.
    """
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name="RSETeam").delete()


def get_logged_hours(
    entries: Iterable["TimeEntry"],
) -> tuple[float, str]:
    """Calculate total logged hours from time entries."""
    project_hours: defaultdict[str, float] = defaultdict(
        float
    )  # <- This defaults to 0.0
    total_hours = 0.0

    for entry in entries:
        project_name = entry.project.name
        hours = (entry.end_time - entry.start_time).total_seconds() / 3600
        total_hours += hours
        project_hours[project_name] += hours

    project_work_summary = "\n".join(
        [
            f"{project}: {round(hours / 7, 1)} days"
            # Assuming 7 hours/workday
            for project, hours in project_hours.items()
        ]
    )

    return total_hours, project_work_summary


def get_current_and_last_month(
    date: datetime | None = None,
) -> tuple[datetime, str, datetime, str]:
    """Get the start of the last month and current month, and their names."""
    if date is None:
        date = timezone.now()

    current_month_start = datetime(
        year=date.year, month=date.month, day=1, tzinfo=settings.TZ
    )
    last_month_start = (current_month_start - timedelta(days=1)).replace(day=1)

    last_month_name = last_month_start.strftime("%B")
    current_month_name = current_month_start.strftime("%B")

    return (
        last_month_start,
        last_month_name,
        current_month_start,
        current_month_name,
    )


def get_head_email() -> list[str]:
    """Get the emails of the HoRSE group users."""
    User = get_user_model()
    head_email = User.objects.filter(groups__name="HoRSE").values_list(
        "email", flat=True
    )
    return list(head_email)


def get_budget_status(
    date: date | None = None,
) -> tuple[list[Funding], list[Funding]]:
    """Get the budget status of a funding."""
    if date is None:
        date = timezone.now().date()

    funds_ran_out_not_expired = list(
        Funding.objects.filter(
            expiry_date__gt=date, project__status__in=["Active", "Maintenance"]
        )
    )
    funds_ran_out_not_expired = [
        fund for fund in funds_ran_out_not_expired if fund.funding_left <= 0
    ]

    funding_expired_budget_left = list(
        Funding.objects.filter(
            expiry_date__lt=date, project__status__in=["Active", "Maintenance"]
        )
    )
    funding_expired_budget_left = [
        fund for fund in funding_expired_budget_left if fund.funding_left > 0
    ]
    return funds_ran_out_not_expired, funding_expired_budget_left


def get_month_dates_for_previous_years() -> list[tuple[date, date]]:
    """Get the start and end date of each month for the previous 3 years."""
    dates = []
    today = timezone.now().date()

    start_current_month = today.replace(day=1)
    for _ in range(36):
        end_prev_month = start_current_month - timedelta(days=1)
        start_prev_month = end_prev_month.replace(day=1)
        dates.append((start_prev_month, end_prev_month))
        start_current_month = start_prev_month

    dates.reverse()
    return dates


def get_projects_with_days_used_exceeding_days_left() -> list[
    tuple[Project, float, float | None]
]:
    """Get projects whose time entries exceed the total effort of the project."""
    projects = Project.objects.filter(status__in=("Active", "Maintenance"))
    projects_with_negative_days_left = []

    for project in projects:
        if project.days_left is None:
            continue

        days_left, _ = project.days_left
        if days_left < 0:
            projects_with_negative_days_left.append(
                (project, days_left, project.total_effort)
            )

    return projects_with_negative_days_left


def order_queryset_by_property(  # type: ignore[explicit-any]
    queryset: QuerySet[Any], property: str, is_descending: bool
) -> QuerySet[Any]:
    """Orders a queryset according to a specified Model property.

    Creates a Django conditional expression to assign the position
    of the model in a queryset according to its model ID (using a
    custom ordering). The conditional expression is then provided to
    the QuerySet.order_by() function. This can be used to update the
    ordering of a queryset column in a Table.

    Args:
        queryset: a model queryset for ordering
        property: the name of the model property with which to order
            the queryset
        is_descending: bool to indicate whether the property should
            be sorted by descending (or ascending) order

    Returns:
        The queryset ordered according to the property.
    """
    queryset = queryset.order_by("id")
    model_ids = list(queryset.values_list("id", flat=True))
    values = [getattr(obj, property) for obj in queryset]
    sorted_indexes = sorted(
        range(len(values)),
        key=lambda i: (values[i] is not None, values[i]),
        reverse=is_descending,
    )
    # Create conditional expression using custom ordering
    preserved_ordering = Case(
        *[
            When(id=model_ids[id], then=position)
            for position, id in enumerate(sorted_indexes)
        ]
    )
    queryset = queryset.order_by(preserved_ordering)
    return queryset


def get_calendar_year_dates() -> tuple[datetime, datetime]:
    """Get the start and end dates for the current calendar year."""
    today = timezone.now()
    start = today.replace(day=1, month=1)
    end = today.replace(day=31, month=12)
    return start, end


def get_financial_year_dates() -> tuple[datetime, datetime]:
    """Get the start and end dates for the current financial year."""
    today = timezone.now()
    if today.month > 8:
        start = today.replace(day=1, month=8)
        end = today.replace(day=31, month=7, year=today.year + 1)
    else:
        start = today.replace(day=1, month=8, year=today.year - 1)
        end = today.replace(day=31, month=7, year=today.year)
    return start, end


def format_currency(value: float) -> str:
    """Format a float value as a GBP currency with two decimal places."""
    return f"£{value:.2f}"


def days_to_fte(start_date: date, end_date: date, days: float) -> float:
    """Convert a number of days of effort into an FTE value over a date range.

    The range is half-open: `end_date` is **not** part of the period. For closed
    ranges (e.g. those of a `ProjectPhase`), pass `end_date + timedelta(days=1)`.

    The period is measured in seconds internally, so fractional days (e.g. if
    `start_date`/`end_date` are datetimes with a time component) are handled
    correctly.

    Args:
        start_date: The start of the period over which the effort is spread.
        end_date: The end of the period over which the effort is spread.
        days: The number of (working) days of effort within that period.

    Returns:
        The FTE (full-time-equivalent) value equivalent to `days` of effort spread
        over the period from `start_date` to `end_date`.
    """
    date_difference = (end_date - start_date).total_seconds() / SECONDS_PER_DAY
    working_days_in_period = date_difference * settings.WORKING_DAYS / 365
    return float(days / working_days_in_period)


def fte_to_days(start_date: date, end_date: date, fte: float) -> float:
    """Convert an FTE value over a date range into a number of days of effort.

    The range is half-open: `end_date` is **not** part of the period. For closed
    ranges (e.g. those of a `ProjectPhase`), pass `end_date + timedelta(days=1)`.

    The period is measured in seconds internally, so fractional days (e.g. if
    `start_date`/`end_date` are datetimes with a time component) are handled
    correctly.

    Args:
        start_date: The start of the period over which the FTE is spread.
        end_date: The end of the period over which the FTE is spread.
        fte: The FTE (full-time-equivalent) value.

    Returns:
        The number of (working) days of effort equivalent to `fte` spread over
        the period from `start_date` to `end_date`.
    """
    date_difference = (end_date - start_date).total_seconds() / SECONDS_PER_DAY
    working_days_in_period = date_difference * settings.WORKING_DAYS / 365
    return float(fte * working_days_in_period)


_BADGE_BASE_CLASS = "badge text-white {size_class} opacity-75 px-3 py-2"


def style_fraction_badge(
    value: tuple[float, float] | None, size_class: str = "fs-5"
) -> SafeString:
    """Render a number/percentage pair as a colour-graded Bootstrap badge.

    Used for metrics where the percentage indicates how much of a resource is
    left (e.g. days or weeks remaining): green when comfortably placed, amber
    when getting low, and red when critical. If there is no value to show
    (e.g. the metric isn't relevant for the project's current status), a
    neutral grey 'N/A' badge is returned instead.

    Args:
        value: A tuple of (absolute number, percentage), or None if not
            applicable.
        size_class: The Bootstrap font-size utility class to use for the
            badge text (e.g. 'fs-5', the default used in the Project list
            table, or 'fs-4' for the bigger badges on the Project detail
            page).

    Returns:
        Safe HTML string with the appropriate Bootstrap badge styling.
    """
    base_class = _BADGE_BASE_CLASS.format(size_class=size_class)

    if value is None:
        return mark_safe(f'<span class="{base_class} bg-secondary">N/A</span>')

    num, frac = value
    if frac <= 10:
        colour = "bg-danger"
    elif frac <= 30:
        colour = "bg-warning"
    else:
        colour = "bg-success"

    return mark_safe(
        f'<span class="{base_class} {colour}">{num:.1f} ({frac:.1f}%)</span>'
    )


def style_plain_badge(
    value: float | None, formatter: Callable[[float], str], size_class: str = "fs-5"
) -> SafeString:
    """Render a single value as a neutral 'big badge' span.

    Used for metrics that don't have a good/bad fraction associated with them
    (e.g. total funding, total effort), so they are always styled the same,
    neutral colour instead of the red/amber/green grading used by
    `style_fraction_badge`.

    Args:
        value: The value to display inside the badge, or None if not
            applicable.
        formatter: A function that turns `value` into the text to display
            inside the badge (e.g. `format_currency`).
        size_class: The Bootstrap font-size utility class to use for the
            badge text (e.g. 'fs-5', the default, or 'fs-4' for the bigger
            badges on the Project detail page).

    Returns:
        Safe HTML string with the appropriate Bootstrap badge styling.
    """
    base_class = _BADGE_BASE_CLASS.format(size_class=size_class)

    if value is None:
        return mark_safe(f'<span class="{base_class} bg-secondary">N/A</span>')

    return mark_safe(f'<span class="{base_class} bg-primary">{formatter(value)}</span>')
