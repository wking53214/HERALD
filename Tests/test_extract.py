"""Extractors: domain-agnostic only, confident only where the text is."""

import pytest

from herald import extract
from herald.extract import KIND_AMOUNT, KIND_DATE, KIND_DURATION, KIND_PERCENT, KIND_REFERENCE


def kinds(text):
    return {c.kind for c in extract.extract(text, "t")}


def first(text, kind):
    matches = [c for c in extract.extract(text, "t") if c.kind == kind]
    assert matches, f"no {kind} extracted from {text!r}"
    return max(matches, key=lambda c: c.confidence)


def test_iso_date_normalized():
    c = first("Received on 2026-03-14.", KIND_DATE)
    assert c.value == "2026-03-14" and c.confidence > 0.9


def test_textual_date_normalized():
    assert first("Closed March 14, 2026 on time.", KIND_DATE).value == "2026-03-14"


def test_slash_date_is_low_confidence_because_order_is_unresolvable():
    """03/04 is two different dates; the doubt belongs in the number, not a guess."""
    c = first("Received 03/04/2026 per file.", KIND_DATE)
    assert c.value == "2026-03-04"
    assert c.base_confidence < 0.8


def test_impossible_dates_are_not_emitted():
    assert KIND_DATE not in kinds("Code 2026-13-45 was logged.")


def test_currency_symbol_and_code_both_work():
    assert first("Paid $1,250.00 today.", KIND_AMOUNT).value == {"amount": 1250.0, "currency": "USD"}
    assert first("Total 4,500 USD.", KIND_AMOUNT).value == {"amount": 4500.0, "currency": "USD"}


def test_magnitude_suffix_expanded():
    assert first("Raised $2.5m in the round.", KIND_AMOUNT).value["amount"] == 2_500_000.0


def test_percent_at_end_of_sentence_extracts():
    """Regression: a trailing word-boundary silently killed every sentence-final rate."""
    assert first("The rate was set at 6.25%.", KIND_PERCENT).value == pytest.approx(6.25)


def test_duration_and_reference():
    assert first("Waited 45 seconds.", KIND_DURATION).value == {"value": 45.0, "unit": "second"}
    assert first("See case ABC-12345 for detail.", KIND_REFERENCE).value == "ABC-12345"


def test_hedged_amount_loses_confidence_and_records_why():
    c = first("Paid approximately $1,250 last month.", KIND_AMOUNT)
    assert "HEDGE" in c.opacity_flags
    assert c.confidence < c.base_confidence
    assert any(r.code == "HEDGE" for r in c.reasons)


def test_clear_amount_keeps_its_confidence():
    c = first("The borrower paid $1,250.00 on the account.", KIND_AMOUNT)
    assert c.confidence >= 0.9 and not c.opacity_flags


def test_each_opacity_category_deducts_at_most_once():
    """Three hedges in one sentence is one hedged sentence, not triple the doubt."""
    c = first("Paid approximately about roughly $1,250.", KIND_AMOUNT)
    assert sum(1 for r in c.reasons if r.code == "HEDGE") == 1


def test_distant_hedging_does_not_contaminate():
    text = "Paid $1,250.00 on the account. " + ("Filler text here. " * 12) + "Results may vary."
    c = first(text, KIND_AMOUNT)
    assert "MODAL" not in c.opacity_flags


def test_extraction_is_deterministic_across_runs():
    text = "Paid approximately $1,250 on 2026-03-14, subject to review."
    a = [(c.kind, c.value, c.confidence) for c in extract.extract(text, "t")]
    b = [(c.kind, c.value, c.confidence) for c in extract.extract(text, "t")]
    assert a == b


def test_every_claim_comes_back_sealed_and_traceable():
    for c in extract.extract("Paid $1,250 on 2026-03-14.", "doc-9"):
        c.verify_seal()
        assert c.source_id == "doc-9"
        assert "Paid $1,250 on 2026-03-14."[c.span[0]:c.span[1]] == c.raw


def test_no_extractor_emits_a_governed_determination():
    """The extractor catalogue itself must stay inside the boundary."""
    from herald.boundary import is_governed_determination
    for spec in extract.SPECS:
        assert not is_governed_determination(spec.kind), spec.name


def test_hedging_in_a_neighbouring_sentence_does_not_contaminate():
    """Regression: dense prose was poisoning every claim with its neighbours' doubt."""
    text = ("The borrower paid $1,250.00 on the account. "
            "A reasonable fee may be assessed unless the waiver applies.")
    c = first(text, KIND_AMOUNT)
    assert c.value["amount"] == 1250.0
    assert not c.opacity_flags
    assert c.confidence >= 0.9


def test_hedging_in_the_same_sentence_still_applies():
    c = first("The borrower paid approximately $1,250.00 on the account.", KIND_AMOUNT)
    assert "HEDGE" in c.opacity_flags


def test_decimal_points_do_not_split_a_sentence():
    from herald.ambiguity import sentence_spans
    assert len(sentence_spans("The fee was $1,250.00 approximately.")) == 1


def test_sentences_split_on_terminal_punctuation_and_newlines():
    from herald.ambiguity import sentence_spans
    assert len(sentence_spans("One thing. Two things! Three?")) == 3
    assert len(sentence_spans("Line one\nLine two")) == 2


# -- matches an extractor could not read are reported, not silently dropped ----

def test_unreadable_date_is_reported_not_silently_dropped():
    """Measured before: "Due 2026-13-45 and 13/45/2026" returned no claims,
    the same as a document with no dates in it."""
    text = "Due 2026-13-45 and 13/45/2026"
    claims, dropped = extract.extract_with_report(text, "t")
    assert claims == []
    assert {(d.extractor, d.raw) for d in dropped} == {
        ("iso_date", "2026-13-45"),
        ("us_date", "13/45/2026"),
    }
    assert all(d.kind == KIND_DATE and text[d.span[0]:d.span[1]] == d.raw for d in dropped)


def test_extract_with_report_claims_equal_extract():
    text = "Received 2026-03-14, then 2026-13-45; fee $1,250 and 5%."
    claims, _ = extract.extract_with_report(text, "t")
    assert [(c.kind, c.value, c.span, c.confidence) for c in claims] == [
        (c.kind, c.value, c.span, c.confidence) for c in extract.extract(text, "t")
    ]


def test_nothing_dropped_when_every_match_reads():
    assert extract.extract_with_report("Received on 2026-03-14.", "t")[1] == []


def test_dropped_matches_are_in_document_order():
    _, dropped = extract.extract_with_report("2026-13-45 then 2026-14-01", "t")
    assert [d.span[0] for d in dropped] == sorted(d.span[0] for d in dropped)
    assert len(dropped) == 2


def test_a_dropped_match_is_not_a_claim():
    """It carries no value, confidence, seal or hash, so it cannot be admitted
    by the gate or counted as evidence."""
    _, dropped = extract.extract_with_report("Due 2026-13-45", "t")
    d = dropped[0]
    assert not hasattr(d, "confidence") and not hasattr(d, "seal")


# -- calendar validity ---------------------------------------------------------

@pytest.mark.parametrize("text,value", [
    ("Closed 2024-02-29.", "2024-02-29"),          # leap day exists
    ("Closed 2000-02-29.", "2000-02-29"),          # divisible by 400
    ("Closed 2026-04-30.", "2026-04-30"),
    ("Closed 2026-12-31.", "2026-12-31"),
    ("Closed 02/29/2024.", "2024-02-29"),
    ("Closed February 29, 2024 on time.", "2024-02-29"),
])
def test_real_dates_are_still_extracted(text, value):
    assert first(text, KIND_DATE).value == value


@pytest.mark.parametrize("text", [
    "Closed 1900-02-29.",                          # divisible by 100, not 400
    "Closed 02/30/2026.",
    "Closed 04/31/2026.",
    "Closed February 30, 2026 on time.",
    "Closed 2026-00-10.",
    "Closed 0000-01-01.",
])
def test_impossible_dates_in_every_format_are_refused_and_reported(text):
    claims, dropped = extract.extract_with_report(text, "t")
    assert not [c for c in claims if c.kind == KIND_DATE]
    assert dropped and all(d.kind == KIND_DATE for d in dropped)


@pytest.mark.parametrize("text,raw", [
    ("Invoice total $1,250.00 due.", "$1,250.00"),
    ("Pay $5 big now", "$5"),
    ("cost $5k today", "$5k"),
    ("raised $5 bn.", "$5 bn"),
])
def test_amount_raw_has_no_trailing_space(text, raw):
    c = first(text, KIND_AMOUNT)
    assert c.raw == raw and c.raw == c.raw.strip()
    assert text[c.span[0]:c.span[1]] == raw


# -- number-plus-word text no extractor read is reported -----------------------

def test_unrecognized_unit_is_reported_not_silent():
    """Measured before: "25 seats and 3 widgets" returned no claims and an
    empty dropped list, the same as a document with no counts in it."""
    text = "Invoice lists 25 seats and 3 widgets."
    claims, dropped, unrecognized = extract.extract_with_coverage(text, "t")
    assert claims == [] and dropped == []
    assert [u.raw for u in unrecognized] == ["25 seats", "3 widgets"]
    assert all(text[u.span[0]:u.span[1]] == u.raw for u in unrecognized)


def test_recognized_units_and_money_are_not_flagged():
    text = "312 records, 30 days, 5% and $40 each, 4,500 USD."
    assert extract.extract_with_coverage(text, "t")[2] == []


def test_dates_and_connectors_are_not_flagged():
    text = "Due 14 March 2026 and 2026-03-14, 5th of May, 3 and 4."
    assert extract.extract_with_coverage(text, "t")[2] == []


def test_coverage_leaves_claims_and_dropped_unchanged():
    text = "Received 2026-03-14, then 2026-13-45; fee $1,250, 25 seats."
    claims, dropped, _ = extract.extract_with_coverage(text, "t")
    base_claims, base_dropped = extract.extract_with_report(text, "t")
    assert [(c.kind, c.value, c.span) for c in claims] == [(c.kind, c.value, c.span) for c in base_claims]
    assert dropped == base_dropped


def test_an_unrecognized_count_is_not_a_claim():
    _, _, unrecognized = extract.extract_with_coverage("25 seats", "t")
    u = unrecognized[0]
    assert not hasattr(u, "confidence") and not hasattr(u, "seal")


# -- a number the text calls a score -------------------------------------------

def scores(text):
    return [(c.raw, c.value, c.confidence) for c in extract.extract(text, source_id="d") if c.extractor.startswith("score")]


@pytest.mark.parametrize("text, raw, number", [
    ("Your credit score of 612 is below our minimum.", "score of 612", 612),
    ("CREDIT SCORE: 612\nIncome: $3,000", "SCORE: 612", 612),
    ("Score (Equifax) = 612", "Score (Equifax) = 612", 612),
    ("A score of 612 and a debt ratio of 43%.", "score of 612", 612),
    ("The score was 612, as reported.", "score was 612", 612),
    ("Apgar score of 9 at 5 minutes", "score of 9", 9),
])
def test_a_score_is_read_with_the_words_that_make_it_one(text, raw, number):
    assert scores(text) == [(raw, {"value": float(number), "unit": "score"}, pytest.approx(0.85))]


@pytest.mark.parametrize("text", [
    "The score is 30 days old.", "The score is 30 points below.", "A score of 72%.", "A score of 7.5%.", "Score: 612/850",
    "A score of 300-850.", "Score range 300 to 850", "A score of 640 or higher", "A score of 640 and above", "Score of 640+",
    "A score of 640 is required.", "Score: 2026-03-14", "Score: 03/04/2026", "FICO Score 8 was used.", "FICO Score 8: 612",
    "2 credit scores", "The scores of 3 applicants", "Scorecard 7", "The pre-score of 7", "A score of $5",
    "The credit score was not 612.",
])
def test_a_number_near_the_word_that_is_not_the_score_is_left_unread(text):
    assert scores(text) == []


def test_a_number_only_beside_the_word_waits_for_a_person():
    """"Credit score 612" and "FICO Score 8" are written alike."""
    from herald.gate import VERDICT_REFUSED, ConfidenceGate
    for text in ("Credit score 612", "FICO Score 8, from Equifax"):
        claims = [c for c in extract.extract(text, source_id="d") if c.extractor == "score_beside_number"]
        assert [d.verdict for d in ConfidenceGate().submit_all(claims)] == [VERDICT_REFUSED]


def test_long_text_made_to_slow_the_score_patterns_down_does_not():
    import time
    started = time.perf_counter()
    for text in ("score (" + "a " * 100_000, "score of " * 20_000, "score " + "1," * 100_000, "score" + " " * 200_000 + "1"):
        for spec in extract.SPECS:
            if spec.name.startswith("score"):
                list(spec.pattern.finditer(text))
    assert time.perf_counter() - started < 5
