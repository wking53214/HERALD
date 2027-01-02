"""
extract.py -- the domain-agnostic extractors, and nothing else.

WHAT IS IN SCOPE
-----------------
Things whose meaning does not change when you change industry: dates,
amounts of money, percentages, plain quantities with units, durations,
and structured references (case numbers, account IDs, ticket numbers).
A date is a date in lending, hiring and call routing alike.

WHAT IS DELIBERATELY OUT OF SCOPE
----------------------------------
Meaning-assignment. "Missed payment" means something different in every
domain that uses the phrase, and an extractor here that tried to
normalize it would be quietly importing one domain's definition into all
of them. That work belongs in the consuming project's own cassette,
where it can be reviewed by people who know that domain.

The practical test used when deciding whether something belongs in this
file: if two of the consuming projects would disagree about the correct
output, it does not belong here.

HOW CONFIDENCE IS SET
----------------------
Each extractor declares a base confidence reflecting how unambiguous its
pattern is: an ISO date is near-certain, a bare two-digit year is not.
Then ambiguity.apply_to_claim subtracts for whatever hedging surrounds
it. Nothing here ever adds confidence back.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Pattern, Tuple, Union

from . import ambiguity
from .boundary import assert_no_governed_kinds
from .claim import CandidateClaim, PROV_EXTRACTED
from .source import SourceDocument

KIND_DATE = "date"
KIND_AMOUNT = "amount"
KIND_PERCENT = "percent"
KIND_QUANTITY = "quantity"
KIND_DURATION = "duration"
KIND_REFERENCE = "reference"

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9, "october": 10,
    "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}

_CURRENCY_SYMBOL = {"$": "USD", "\u00a3": "GBP", "\u20ac": "EUR", "\u00a5": "JPY"}


@dataclass(frozen=True)
class ExtractorSpec:
    """One pattern, what it produces, and how much to trust it unmodified."""

    name: str
    kind: str
    pattern: Pattern
    base_confidence: float
    normalize: Callable[[re.Match], Optional[object]]


@dataclass(frozen=True)
class DroppedMatch:
    """A piece of text a pattern matched but the extractor could not turn into
    a value, so no claim was made.

    Before this existed the match was discarded without a trace: "Due
    2026-13-45" returned no claims, indistinguishable from a document with no
    date in it. A reader who is not told something was seen and set aside
    reads the silence as "nothing there".

    This is not a claim and is never sealed, hashed or admitted. It records
    only that the text matched, where, and which extractor gave up.
    """

    extractor: str
    kind: str
    raw: str
    span: Tuple[int, int]
    reason: str = "matched the pattern but the value could not be normalized"


def _real_date(year: int, month: int, day: int) -> bool:
    """Whether this day exists on the Gregorian calendar.

    Checking only 1-31 admitted 2026-02-30 and 2025-02-29 as near-certain
    dates. No domain has a February 30, so this is not a contested reading.
    """
    if year < 1 or not 1 <= month <= 12:
        return False
    return 1 <= day <= calendar.monthrange(year, month)[1]


def _norm_iso_date(m: re.Match) -> Optional[str]:
    year, month, day = int(m.group("y")), int(m.group("m")), int(m.group("d"))
    if not _real_date(year, month, day):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def _norm_us_date(m: re.Match) -> Optional[str]:
    month, day = int(m.group("m")), int(m.group("d"))
    year = int(m.group("y"))
    if year < 100:
        year += 2000 if year < 70 else 1900
    if not _real_date(year, month, day):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def _norm_textual_date(m: re.Match) -> Optional[str]:
    month = _MONTHS.get(m.group("mon").lower())
    if month is None:
        return None
    day, year = int(m.group("d")), int(m.group("y"))
    if not _real_date(year, month, day):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def _norm_amount(m: re.Match) -> Optional[Dict[str, object]]:
    raw = m.group("num").replace(",", "")
    try:
        value = float(raw)
    except ValueError:
        return None
    suffix = (m.group("suffix") or "").lower()
    multiplier = {"k": 1_000, "m": 1_000_000, "bn": 1_000_000_000, "b": 1_000_000_000}.get(suffix, 1)
    symbol = m.group("sym")
    code = m.group("code")
    currency = _CURRENCY_SYMBOL.get(symbol) if symbol else (code.upper() if code else None)
    return {"amount": value * multiplier, "currency": currency}


def _norm_percent(m: re.Match) -> Optional[float]:
    try:
        return float(m.group("num").replace(",", ""))
    except ValueError:
        return None


def _norm_quantity(m: re.Match) -> Optional[Dict[str, object]]:
    try:
        value = float(m.group("num").replace(",", ""))
    except ValueError:
        return None
    return {"value": value, "unit": m.group("unit").lower()}


def _norm_score(m: re.Match) -> Optional[Dict[str, object]]:
    return {"value": float(m.group("num").replace(",", "")), "unit": "score"}


def _norm_duration(m: re.Match) -> Optional[Dict[str, object]]:
    try:
        value = float(m.group("num").replace(",", ""))
    except ValueError:
        return None
    unit = m.group("unit").lower().rstrip("s")
    return {"value": value, "unit": unit}


def _norm_reference(m: re.Match) -> Optional[str]:
    return m.group(0).upper()


# A number the text itself calls a score. Whose score, on what scale and whether it is good are the reader's business.
# The number has to end there: what may follow it is listed, because "the score is 30 days old", "score of 72%" and
# "score: 612/850" hold a number that is not the score, or not the whole of it. Anything else is left unread, and so is
# a bound ("a score of 640 or higher", "is required"), which is nobody's score.
_SCORE_NUMBER = r"(?P<num>\d(?:[\d,]{0,24}\d)?(?:\.\d+)?)"
_SCORE_STOP = r"[^\S\n]{0,4}(?:\Z|\n|[.;,](?!\d)"
_SCORE_GOES_ON = (
    r"\s(?:and(?!\s(?:above|over|up|higher|better|more|greater|below|under|lower|less)\b)"
    r"|(?:is|was)(?!\s(?:the\s)?(?:required|needed|necessary|minimum|maximum|threshold|cutoff)\b)"
    r"|on|as|at|for|in|from|with|which|that|when|while|but|because|does|did|falls|fell|has|had|reported|pulled)\b"
)

SPECS: List[ExtractorSpec] = [
    ExtractorSpec(
        name="iso_date", kind=KIND_DATE, base_confidence=0.98,
        pattern=re.compile(r"\b(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b"),
        normalize=_norm_iso_date,
    ),
    ExtractorSpec(
        # Lower base: 03/04/2026 is genuinely two different dates depending
        # on which side of the Atlantic wrote it. The ambiguity is in the
        # source, so it belongs in the confidence, not in a silent guess.
        name="us_date", kind=KIND_DATE, base_confidence=0.70,
        pattern=re.compile(r"\b(?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>\d{2,4})\b"),
        normalize=_norm_us_date,
    ),
    ExtractorSpec(
        name="textual_date", kind=KIND_DATE, base_confidence=0.95,
        pattern=re.compile(
            r"\b(?P<mon>[A-Za-z]{3,9})\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<y>\d{4})\b"
        ),
        normalize=_norm_textual_date,
    ),
    ExtractorSpec(
        name="currency_amount", kind=KIND_AMOUNT, base_confidence=0.95,
        pattern=re.compile(
            # [\d,]{0,24}, not [\d,]*: an unbounded run here, followed by an
            # optional suffix/code that might not be present, is exactly
            # the shape that makes the regex engine backtrack through every
            # possible split point on a long adversarial digit-comma run
            # (confirmed quadratic before this bound existed). 24 more
            # digits after the mandatory leading one is far beyond any
            # real currency amount and keeps worst-case backtracking
            # trivial regardless of input length.
            r"(?:(?P<sym>[$\u00a3\u20ac\u00a5])\s?)(?P<num>\d[\d,]{0,24}(?:\.\d+)?)(?:\s?(?P<suffix>k|m|bn|b))?\b"
            r"|(?P<num2>\d[\d,]{0,24}(?:\.\d+)?)\s?(?P<code>USD|GBP|EUR|JPY|CAD|AUD)\b",
            re.IGNORECASE,
        ),
        normalize=lambda m: _norm_amount_dispatch(m),
    ),
    ExtractorSpec(
        name="percent", kind=KIND_PERCENT, base_confidence=0.96,
        pattern=re.compile(
            # No trailing \b: a percent sign followed by a full stop has no
            # word boundary between them, which silently killed every
            # sentence-final rate until the calibration set caught it.
            # [\d,]{0,24}: see currency_amount's comment above -- same
            # vulnerable shape, same bound.
            r"\b(?P<num>\d[\d,]{0,24}(?:\.\d+)?)\s?(?:%|percent\b|pct\b)",
            re.IGNORECASE,
        ),
        normalize=_norm_percent,
    ),
    ExtractorSpec(
        name="duration", kind=KIND_DURATION, base_confidence=0.90,
        pattern=re.compile(
            r"\b(?P<num>\d[\d,]{0,24}(?:\.\d+)?)\s?(?P<unit>seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b",
            re.IGNORECASE,
        ),
        normalize=_norm_duration,
    ),
    ExtractorSpec(
        name="quantity", kind=KIND_QUANTITY, base_confidence=0.85,
        pattern=re.compile(
            r"\b(?P<num>\d[\d,]{0,24}(?:\.\d+)?)\s?(?P<unit>calls?|items?|units?|records?|accounts?|attempts?|times?)\b",
            re.IGNORECASE,
        ),
        normalize=_norm_quantity,
    ),
    ExtractorSpec(
        # "score of 612", "Credit score: 612", "Score (Equifax) = 612", "the score was about 612"
        name="score", kind=KIND_QUANTITY, base_confidence=0.85,
        pattern=re.compile(
            r"(?<![\w-])score(?:\s?\([A-Za-z][A-Za-z ,.&'-]{0,39}\))?"
            r"(?:\s(?:of|is|was)\s|[^\S\n]{0,4}[:=][^\S\n]{0,8})"
            r"(?:(?:about|around|approximately|roughly|estimated)\s)?"
            + _SCORE_NUMBER + r"(?=" + _SCORE_STOP + r"|\))|" + _SCORE_GOES_ON + r")",
            re.IGNORECASE,
        ),
        normalize=_norm_score,
    ),
    ExtractorSpec(
        # "Credit score 612" in a table, and "FICO Score 8", which is the name of a product. The text does not say
        # which, so this stays under the gate's default threshold, as us_date does, for a person to settle.
        name="score_beside_number", kind=KIND_QUANTITY, base_confidence=0.70,
        pattern=re.compile(
            r"(?<![\w-])score[^\S\n]{1,8}" + _SCORE_NUMBER + r"(?=" + _SCORE_STOP + r"))", re.IGNORECASE),
        normalize=_norm_score,
    ),
    ExtractorSpec(
        name="structured_reference", kind=KIND_REFERENCE, base_confidence=0.92,
        pattern=re.compile(r"\b[A-Z]{2,6}[-_]\d{2,10}\b"),
        normalize=_norm_reference,
    ),
]

# Every extractor's declared kind, checked against the constitutional
# boundary at IMPORT TIME, not left to be discovered whenever a document
# first happens to trigger the offending extractor. CandidateClaim's own
# __post_init__ already enforces this per-claim (boundary.py's real,
# load-bearing check) -- this is a second, earlier tripwire on the same
# rule, catching a future SPECS entry with a governed kind the moment
# this module loads, before any text is ever processed. Uses
# assert_no_governed_kinds, boundary.py's own batch form for exactly
# this purpose -- previously defined but never actually wired in
# anywhere (ghost_buster dead_code finding, confirmed by grep before
# this fix).
assert_no_governed_kinds(spec.kind for spec in SPECS)


def _norm_amount_dispatch(m: re.Match):
    """The currency pattern has two alternatives; route to the right groups."""
    if m.group("num"):
        return _norm_amount(m)
    raw = m.group("num2").replace(",", "")
    try:
        value = float(raw)
    except ValueError:
        return None
    return {"amount": value, "currency": m.group("code").upper()}


def _bundle_for(position: int, sentences: List[Tuple[int, int]]) -> Optional[str]:
    """Which sentence a claim was read out of, as a stable label."""
    for index, (start, end) in enumerate(sentences, start=1):
        if start <= position < end:
            return f"s{index}"
    return None


def extract(
    source: Union[SourceDocument, str],
    source_id: Optional[str] = None,
    specs: Optional[List[ExtractorSpec]] = None,
    window: int = 60,
) -> List[CandidateClaim]:
    """Run every extractor over a document and return sealed candidate claims.

    Matches an extractor could not normalize are not reported here. Use
    ``extract_with_report`` to get them as well.

    Accepts a SourceDocument, or a plain string plus a source_id for the
    simple case. Either way the document is validated on the way in and
    every claim is bound to its content hash: there is no path through
    this function that produces an unbound claim.

    Overlapping matches from different extractors are all returned. Nothing
    here decides which of two competing readings is right; that is a
    judgment, and judgments leave this package.
    """
    return extract_with_report(source, source_id, specs, window)[0]


def extract_with_report(
    source: Union[SourceDocument, str],
    source_id: Optional[str] = None,
    specs: Optional[List[ExtractorSpec]] = None,
    window: int = 60,
) -> Tuple[List[CandidateClaim], List[DroppedMatch]]:
    """Same as ``extract``, and also returns what was matched but dropped.

    The claims are exactly what ``extract`` returns. The second list holds
    every match whose normalizer returned None, in document order, so a
    caller can tell "no date in the text" from "a date-shaped string the
    extractor could not read".
    """
    if isinstance(source, str):
        if not source_id:
            raise ValueError("source_id is required when passing raw text")
        document = SourceDocument.from_text(source, source_id)
    else:
        document = source
        document.validate()

    text = document.text
    source_hash = document.content_hash
    flags = ambiguity.detect(text)
    # Co-occurrence: claims read out of the same sentence share a bundle id.
    # This is an observation about the source, in the same class as the
    # segment label -- NOT an assertion that the claims are related. What
    # the relationship IS, if any, is interpretation, and interpretation
    # leaves this package. But a consumer cannot bundle "$1,250" with
    # "2026-03-14" into one fact without first being told they were written
    # in the same breath, and withholding that turns one fact into two
    # unrelated ones that arrive with no way to reassemble them.
    sentences = ambiguity.sentence_spans(text)
    claims: List[CandidateClaim] = []
    dropped: List[DroppedMatch] = []
    for spec in specs or SPECS:
        for match in spec.pattern.finditer(text):
            value = spec.normalize(match)
            if value is None:
                dropped.append(DroppedMatch(
                    extractor=spec.name,
                    kind=spec.kind,
                    raw=match.group(0),
                    span=(match.start(), match.end()),
                ))
                continue
            claim = CandidateClaim(
                kind=spec.kind,
                value=value,
                raw=match.group(0),
                span=(match.start(), match.end()),
                source_id=document.source_id,
                provenance=PROV_EXTRACTED,
                base_confidence=spec.base_confidence,
                extractor=spec.name,
                source_hash=source_hash,
                source_standing=document.standing,
                segment=document.segment_label_for((match.start(), match.end())),
                bundle_id=_bundle_for(match.start(), sentences),
            )
            ambiguity.apply_to_claim(claim, flags, window=window, text=text)
            claims.append(claim.seal())
    return (
        sorted(claims, key=lambda c: (c.span[0], c.extractor)),
        sorted(dropped, key=lambda d: (d.span[0], d.extractor)),
    )


@dataclass(frozen=True)
class UnrecognizedCount:
    """A number followed by a word no extractor knows as a unit.

    Example: "25 seats" or "3 visits". The quantity extractor only knows a
    fixed list of unit words, so these produce no claim and, before this
    existed, no trace either: a reader saw silence and took it for "nothing
    here". This records only that a number-plus-word was seen, where, and
    that it was NOT read. It guesses nothing about what the word means, is
    not a claim, and is never sealed, hashed or admitted.
    """

    raw: str
    span: Tuple[int, int]
    reason: str = "a number followed by a word no extractor recognizes as a unit; not read"


# Words that follow a number without naming what is being counted: months
# ("14 March"), ordinal tails, and common connectors. Without this list the
# report would flag ordinary prose, which would train readers to ignore it.
_NOT_A_UNIT = frozenset("""
a an the of and or to in on at for by with from is are was were per each as
st nd rd th am pm january february march april may june july august
september october november december jan feb mar apr jun jul aug sep sept oct
nov dec
""".split())

_NUMBER_THEN_WORD = re.compile(
    r"(?<![\d\-/.:,$\u00a3\u20ac\u00a5])(?P<num>\d[\d,]{0,24}(?:\.\d+)?)\s?(?P<word>[A-Za-z]{2,24})\b"
)


def find_unrecognized_counts(
    text: str,
    claims: List[CandidateClaim],
    dropped: List[DroppedMatch],
) -> List[UnrecognizedCount]:
    """Number-plus-word spans that no extractor read and none reported.

    Anything already covered by a claim or a dropped match is skipped, so
    this only reports text the existing extractors were blind to.
    """
    covered = [c.span for c in claims] + [d.span for d in dropped]
    found: List[UnrecognizedCount] = []
    for m in _NUMBER_THEN_WORD.finditer(text):
        if m.group("word").lower() in _NOT_A_UNIT:
            continue
        start, end = m.span()
        if any(start < ce and cs < end for cs, ce in covered):
            continue
        found.append(UnrecognizedCount(raw=m.group(0), span=(start, end)))
    return found


def extract_with_coverage(
    source: Union[SourceDocument, str],
    source_id: Optional[str] = None,
    specs: Optional[List[ExtractorSpec]] = None,
    window: int = 60,
) -> Tuple[List[CandidateClaim], List[DroppedMatch], List[UnrecognizedCount]]:
    """``extract_with_report`` plus the number-plus-word text nothing read.

    The first two lists are exactly what ``extract_with_report`` returns.
    The third is a visibility aid only: it never changes a claim.
    """
    claims, dropped = extract_with_report(source, source_id, specs, window)
    text = source.text if isinstance(source, SourceDocument) else source
    return claims, dropped, find_unrecognized_counts(text, claims, dropped)
