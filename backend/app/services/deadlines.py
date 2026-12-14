"""Date rules, applied by code and never by the model: time limits and qualifying service.

Contract: Limitation Act 1980 s.5, six years from breach.

Unfair dismissal, Employment Rights Act 1996 as amended by the Employment Rights Act 2025.
All of it turns on when employment ended (the effective date of termination, s.97):
- Time limit, s.111: three months, or six where employment ended on or after 1 October 2026.
- Pause while Acas early conciliation runs, s.207B.
- Qualifying service, s.108: two years, or six months where employment ended on or after
  1 January 2027 (S.I. 2026/559). Automatically unfair reasons need no minimum.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app.schemas import ClaimType, TimeLimit

LIMITATION_CITATION = "Limitation Act 1980, s.5"
LIMITATION_YEARS = 6
LIMITATION_WARNING_MONTHS = 6

TRIBUNAL_CITATION = "Employment Rights Act 1996, s.111"
SERVICE_CITATION = "Employment Rights Act 1996, s.108"
SIX_MONTH_LIMIT_FROM = date(2026, 10, 1)
SIX_MONTH_SERVICE_FROM = date(2027, 1, 1)
TRIBUNAL_WARNING_DAYS = 42


@dataclass(frozen=True)
class EmploymentDates:
    started: date | None = None
    acas_from: date | None = None  # the day Acas was notified
    acas_to: date | None = None  # the day the certificate was received


@dataclass(frozen=True)
class DateCheck:
    """A date rule that isn't met, or can't be checked."""

    kind: Literal["gap", "against", "warning"]  # a warning doesn't hold the band back
    reason: str  # for the triage reasons
    flag: str  # for the readiness flags, with more detail


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + years, day=28)


def add_months(d: date, months: int) -> date:
    """The same day `months` later, or the last day of that month if it is shorter."""
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    return date(y, m + 1, min(d.day, monthrange(y, m + 1)[1]))


def last_day_of_period(start: date, months: int) -> date:
    """Last day of a period of months beginning with `start`: 1 Oct + 6 months is 31 March."""
    end = add_months(start, months)
    return end if end.day != start.day else end - timedelta(days=1)


def tribunal_limit(ended: date, dates: EmploymentDates) -> TimeLimit:
    months = 6 if ended >= SIX_MONTH_LIMIT_FROM else 3
    last = last_day_of_period(ended, months)
    extended = False
    paused_since = None
    if dates.acas_from and dates.acas_from <= last:  # after that, there is nothing left to pause
        if dates.acas_to is None:
            paused_since = dates.acas_from
        else:
            # Days after Acas was notified, up to the certificate, that fall in the period
            day_before = max(dates.acas_from, ended - timedelta(days=1))
            paused_days = max(0, (dates.acas_to - day_before).days)
            longer = max(last + timedelta(days=paused_days), add_months(dates.acas_to, 1))
            if paused_days:
                extended, last = longer > last, longer
    return TimeLimit(last_day=last, months=months, extended=extended, paused_since=paused_since)


def service_months_needed(ended: date) -> int:
    return 6 if ended >= SIX_MONTH_SERVICE_FROM else 24


def _d(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def _contract(breach: date | None, today: date) -> list[DateCheck]:
    if breach is None:
        return [DateCheck(
            "gap",
            f"Breach date unknown, so limitation can't be checked ({LIMITATION_CITATION})",
            f"Breach date unknown: limitation period cannot be checked ({LIMITATION_CITATION}).",
        )]
    expiry = add_years(breach, LIMITATION_YEARS)
    if today >= expiry:
        return [DateCheck(
            "against",
            f"Limitation period appears to have expired ({LIMITATION_CITATION})",
            f"Limitation period appears to have expired on {expiry.isoformat()} "
            f"({LIMITATION_CITATION}). Check for acknowledgment, part payment or concealment.",
        )]
    months_left = (expiry.year - today.year) * 12 + (expiry.month - today.month)
    if months_left <= LIMITATION_WARNING_MONTHS:
        text = (
            f"Limitation period expires on {expiry.isoformat()} (about {months_left} months; "
            f"{LIMITATION_CITATION})."
        )
        return [DateCheck("warning", text, text)]
    return []


def _unfair_dismissal(ended: date | None, today: date, dates: EmploymentDates) -> list[DateCheck]:
    if ended is None:
        return [DateCheck(
            "gap",
            f"End date unknown, so the tribunal time limit can't be checked ({TRIBUNAL_CITATION})",
            "Date employment ended unknown: the tribunal time limit and the service needed cannot be "
            f"checked ({TRIBUNAL_CITATION}; s.108).",
        )]
    checks = []
    limit = tribunal_limit(ended, dates)
    if limit.paused_since:
        text = (
            f"Tribunal time limit paused since {_d(limit.paused_since)} while Acas early conciliation runs. "
            "The certificate date is needed to work out the new last day (Employment Rights Act 1996, s.207B)."
        )
        checks.append(DateCheck("warning", text, text))
    elif today > limit.last_day:
        checks.append(DateCheck(
            "against",
            f"Tribunal time limit appears to have passed ({TRIBUNAL_CITATION})",
            f"Tribunal time limit appears to have ended on {_d(limit.last_day)} ({TRIBUNAL_CITATION}). "
            "Check for Acas early conciliation dates, and whether claiming in time was not reasonably "
            "practicable.",
        ))
    elif (left := (limit.last_day - today).days) <= TRIBUNAL_WARNING_DAYS:
        text = (
            f"Urgent: tribunal time limit ends on {_d(limit.last_day)} "
            f"({left} {'day' if left == 1 else 'days'} left; {TRIBUNAL_CITATION})."
        )
        checks.append(DateCheck("warning", text, text))

    needed = service_months_needed(ended)
    words = "two years'" if needed == 24 else "six months'"
    if dates.started is None:
        checks.append(DateCheck(
            "gap",
            f"Start date unknown, so length of service can't be checked ({SERVICE_CITATION})",
            f"Start date unknown: this claim usually needs {words} service ({SERVICE_CITATION}).",
        ))
    elif last_day_of_period(dates.started, needed) > ended:
        checks.append(DateCheck(
            "against",
            f"Less than {words} service, which this claim usually needs ({SERVICE_CITATION})",
            f"Less than {words} service when employment ended ({SERVICE_CITATION}). Check whether notice "
            "that should have been given adds enough (s.97), or whether the reason is automatically unfair, "
            "such as whistleblowing or pregnancy, which needs no minimum service.",
        ))
    return checks


def date_checks(
    claim_type: ClaimType, key_date: date | None, today: date, dates: EmploymentDates | None = None
) -> list[DateCheck]:
    if claim_type == "unfair_dismissal":
        return _unfair_dismissal(key_date, today, dates or EmploymentDates())
    return _contract(key_date, today)
