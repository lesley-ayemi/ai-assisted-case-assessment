"""What a claim could be worth and what it could cost, worked out by code and never by the model.

The solicitor enters the figures. Everything else here is arithmetic on published amounts, all
checked on RATES_CHECKED:
- Court fees: Civil Proceedings Fees Order 2008, fees 1.1 and 2.1 (gov.uk, EX50).
- Track: CPR 26.9. The amount is the main test, not the only one.
- Costs between the parties: CPR 27.14 (small claims), CPR Part 45 with Practice Direction 45
  Tables 2, 12 and 14 (fast and intermediate track).
- Unfair dismissal awards: Employment Rights Act 1996 ss.119, 123, 124 and 227, with the yearly
  limits, and the cap in s.124 ending for dismissals from 1 January 2027 (S.I. 2026/559).

Nothing here says how likely the claim is to succeed.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.schemas import ClaimType, ClaimValueIn, MoneyLine, Outcome, ValueEstimate
from app.services.deadlines import last_day_of_period

RATES_CHECKED = date(2026, 12, 14)
ZERO = Decimal(0)

# (claim up to this amount, fee)
ISSUE_FEES = [(300, 35), (500, 50), (1000, 70), (1500, 80), (3000, 115), (5000, 205), (10_000, 455)]
SMALL_HEARING_FEES = [(300, 27), (500, 59), (1000, 85), (1500, 123), (3000, 181)]
SMALL_HEARING_FEE_TOP = 346
FAST_HEARING_FEE = 619
HIGHER_HEARING_FEE = 1334
# PD 45 Table 2, claim form served by post or by the court
COMMENCEMENT_COSTS = [(500, 50), (1000, 70), (5000, 80)]
COMMENCEMENT_COSTS_TOP = 100


@dataclass(frozen=True)
class Fixed:
    """Fixed costs up to trial: a sum plus a share of the amount claimed or awarded."""

    base: int
    share: Decimal


# PD 45 Table 12 stage C. A defended debt is normally band 1, other money claims band 3 (CPR 26.15).
FAST_DEBT = Fixed(3923, ZERO)
FAST_OTHER = Fixed(5265, Decimal("0.30"))
# PD 45 Table 14 for a one-day trial: stages S8, S9 (attendance) and S10 (advocacy).
# Band 1 is a one-issue claim such as a defended debt; bands 2 and 3 have more than one issue.
INTERMEDIATE_1 = Fixed(6813 + 599 + 3303, Decimal("0.15"))
INTERMEDIATE_2 = Fixed(17_550 + 898 + 3613, Decimal("0.20"))
INTERMEDIATE_3 = Fixed(19_614 + 1239 + 4129, Decimal("0.20"))


@dataclass(frozen=True)
class AwardLimits:
    start: date  # applies where employment ended on or after this
    week: int  # most that counts as a week's pay, s.227
    cap: int  # s.124(1ZA)(a)


AWARD_LIMITS = [  # newest first
    AwardLimits(date(2026, 4, 6), 751, 123_543),
    AwardLimits(date(2025, 4, 6), 719, 118_223),
    AwardLimits(date(2024, 4, 6), 700, 115_115),
    AwardLimits(date(2023, 4, 6), 643, 105_707),
]
NEXT_LIMITS_DUE = date(2027, 4, 6)
NO_CAP_FROM = date(2027, 1, 1)


def _pence(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _banded(amount: Decimal, bands: list[tuple[int, int]], top: int) -> Decimal:
    return Decimal(next((fee for limit, fee in bands if amount <= limit), top))


def issue_fee(amount: Decimal) -> Decimal:
    if amount > 200_000:
        return Decimal(10_000)
    if amount > 10_000:
        return _pence(amount * Decimal("0.05"))
    return _banded(amount, ISSUE_FEES, 455)


def track_for(amount: Decimal) -> str:
    if amount <= 10_000:
        return "small"
    if amount <= 25_000:
        return "fast"
    return "intermediate" if amount <= 100_000 else "multi"


def hearing_fee(amount: Decimal) -> Decimal:
    track = track_for(amount)
    if track == "small":
        return _banded(amount, SMALL_HEARING_FEES, SMALL_HEARING_FEE_TOP)
    return Decimal(FAST_HEARING_FEE if track == "fast" else HIGHER_HEARING_FEE)


def fast_advocacy_fee(amount: Decimal) -> int:
    return 1342 if amount <= 15_000 else 2168  # the fast track starts above £10,000


def trial_costs(amount: Decimal, is_debt: bool) -> tuple[Decimal, Decimal] | None:
    """Lowest and highest fixed costs one side can recover after a trial. None on the multi-track."""
    track = track_for(amount)
    if track == "small":
        return ZERO, ZERO
    if track == "fast":
        f = FAST_DEBT if is_debt else FAST_OTHER
        total = _pence(f.base + f.share * amount + fast_advocacy_fee(amount))
        return total, total
    if track == "intermediate":
        bands = (INTERMEDIATE_1, INTERMEDIATE_1) if is_debt else (INTERMEDIATE_2, INTERMEDIATE_3)
        low, high = (_pence(f.base + f.share * amount) for f in bands)
        return low, high
    return None


def whole_years(started: date, ended: date) -> int:
    """Complete years of service, counting the last day."""
    years = ended.year - started.year + 1
    while years > 0 and last_day_of_period(started, years * 12) > ended:
        years -= 1
    return max(years, 0)


def basic_award_weeks(age: int, years: int) -> Decimal:
    """Weeks' pay under s.119: reckon back from the end, by age at the start of each year, up to 20."""
    weeks = ZERO
    for back in range(1, min(years, 20) + 1):
        age_then = age - back
        weeks += Decimal("1.5") if age_then >= 41 else Decimal(1) if age_then >= 22 else Decimal("0.5")
    return weeks


def award_limits(ended: date) -> AwardLimits | None:
    return next((x for x in AWARD_LIMITS if ended >= x.start), None)


def money(d: Decimal) -> str:
    return f"£{d:,.0f}" if d == d.to_integral_value() else f"£{d:,.2f}"


def money_range(low: Decimal, high: Decimal) -> str:
    return money(low) if low == high else f"{money(low)} to {money(high)}"


def _line(label: str, low: Decimal, note: str = "", high: Decimal | None = None) -> MoneyLine:
    return MoneyLine(label=label, low=low, high=low if high is None else high, note=note)


def _outcomes(
    worth: Decimal, fees: Decimal, own: Decimal | None, between: tuple[Decimal, Decimal] | None,
    back: tuple[Decimal, Decimal] | None = None,
) -> list[Outcome]:
    """What the client keeps or pays. Left out unless every part of the sum is known.

    `between` is what the loser pays towards the winner's costs; `back` overrides it for a win.
    """
    if own is None or between is None:
        return []
    low, high = back or between
    return [
        Outcome(result="win", low=worth + low - own, high=worth + high - own),
        Outcome(result="lose", low=-(own + fees + between[1]), high=-(own + fees + between[0])),
    ]


def _contract(v: ClaimValueIn) -> ValueEstimate:
    amount = v.amount
    track = track_for(amount)
    issue, hearing = issue_fee(amount), hearing_fee(amount)
    between = trial_costs(amount, v.is_debt)
    costs = [
        _line("Court fee to start the claim", issue, "Usually recovered from the other side if the claim succeeds."),
        _line("Court hearing fee", hearing, "Due only if the claim gets as far as a hearing."),
    ]
    back = None
    if track == "small":
        started = _banded(amount, COMMENCEMENT_COSTS, COMMENCEMENT_COSTS_TOP)
        back = (started, started)
        costs.append(_line(
            "Legal costs the winner can recover", ZERO,
            f"Small claims: each side normally pays its own lawyers, apart from a fixed {money(started)} for "
            "starting the claim (CPR 27.14).", started,
        ))
    elif between:
        costs.append(_line(
            "Legal costs the loser pays", between[0],
            "Fixed costs after a trial"
            + (" of one day" if track == "intermediate" else "")
            + (", for a defended debt" if v.is_debt else "")
            + ", before VAT (CPR Part 45). Less if the claim settles earlier.",
            between[1],
        ))
    notes = []
    if between is None:
        notes.append(
            "Multi-track costs aren't fixed. They depend on the costs budgets, so this can't say what "
            "winning or losing would leave."
        )
    if track != "small":
        notes.append(
            "The court decides the track. It also looks at the length of trial, the experts needed and how "
            "complex the claim is (CPR 26.9 and 26.13)."
        )
    notes.append("Interest, VAT and experts aren't included. Court fees are based on the claim plus interest.")
    notes.append("A judgment is only worth what can be collected. Check that the other side can pay.")
    return ValueEstimate(
        worth=amount, track=track, worth_lines=[], cost_lines=costs, notes=notes,
        outcomes=_outcomes(amount, issue + hearing, v.own_costs, between, back), rates_checked=RATES_CHECKED,
    )


def _dismissal(v: ClaimValueIn, started: date | None, ended: date | None) -> ValueEstimate:
    lines, notes = [], []
    worth = ZERO
    limits = award_limits(ended) if ended else None

    if ended is None:
        notes.append("Add the date employment ended: the basic award and the limits depend on it.")
    elif limits is None:
        notes.append("The award limits for dismissals before 6 April 2023 aren't held here.")
    elif started is None:
        notes.append("Add the date employment started: the basic award depends on length of service.")
    else:
        years = whole_years(started, ended)
        week = min(v.weekly_pay, Decimal(limits.week))
        weeks = basic_award_weeks(v.age, years)
        basic = _pence(weeks * week)
        worth += basic
        capped = ", the most that counts" if v.weekly_pay > limits.week else ""
        lines.append(_line(
            "Basic award", basic,
            f"{weeks.normalize():f} {'week' if weeks == 1 else 'weeks'} at {money(week)}{capped}, for {years} full "
            f"{'year' if years == 1 else 'years'} of service (s.119).",
        ))

    loss = v.amount
    if ended is None or limits is None:
        note = "The loss entered, before any limit."
    elif ended >= NO_CAP_FROM:
        note = "The loss entered. There is no cap where employment ended on or after 1 January 2027."
    else:
        cap = min(Decimal(limits.cap), _pence(52 * v.weekly_pay))
        if loss > cap:
            loss = cap
            basis = "52 weeks' pay" if cap < limits.cap else "the yearly limit"
            note = (
                f"The loss entered is {money(v.amount)}, held to {basis} (s.124). The cap doesn't apply to "
                "whistleblowing and some health and safety dismissals."
            )
        else:
            note = f"The loss entered, within the cap of {money(cap)} (s.124)."
    worth += loss
    lines.append(_line("Compensatory award", loss, note))

    if ended and ended >= NEXT_LIMITS_DUE:
        notes.append("The yearly limits normally rise each April. These are the April 2026 figures.")
    notes.append(
        "The tribunal can reduce the award, for example for the client's own conduct or a dismissal that would "
        "have happened anyway, or change it by up to 25% where the Acas Code wasn't followed."
    )
    return ValueEstimate(
        worth=worth, track="tribunal", worth_lines=lines,
        cost_lines=[
            _line("Tribunal fee", ZERO, "There is no fee to make a claim."),
            _line(
                "Legal costs the loser pays", ZERO,
                "Each side normally pays its own. The tribunal can order costs against someone who acts unreasonably.",
            ),
        ],
        notes=notes, outcomes=_outcomes(worth, ZERO, v.own_costs, (ZERO, ZERO)), rates_checked=RATES_CHECKED,
    )


def estimate_value(
    claim_type: ClaimType, v: ClaimValueIn, started: date | None, ended: date | None
) -> ValueEstimate:
    return _dismissal(v, started, ended) if claim_type == "unfair_dismissal" else _contract(v)
