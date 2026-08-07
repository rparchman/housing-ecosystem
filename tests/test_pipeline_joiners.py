"""
Unit tests for pipeline/joiners/*.

Covers a real bug fixed in this pass: match_by_parcel_id/match_by_address
used to return query_layer()'s raw list as "the match" instead of a single
record, which would have silently corrupted downstream joined records (a
list where a dict was expected).
"""
from unittest.mock import patch

from pipeline.joiners.parcel_matcher import match_by_parcel_id, clean_pid
from pipeline.joiners.address_matcher import match_by_address, normalize_address
from pipeline.joiners.fuzzy_matcher import fuzzy_match, fuzzy_score


GIS_INFO = {"gis_url": "https://example.com/MapServer", "layer_id": 0}


def test_clean_pid_strips_formatting():
    assert clean_pid(" 013-045-0067-000 ") == "130450067000"


def test_match_by_parcel_id_returns_single_dict_not_list():
    match = {"parcel": "013045", "address": "1 Main St"}
    with patch("pipeline.joiners.parcel_matcher.query_layer", return_value=[match]):
        result = match_by_parcel_id("013-045", GIS_INFO)

    assert result == match
    assert isinstance(result, dict)


def test_match_by_parcel_id_no_match_returns_none():
    with patch("pipeline.joiners.parcel_matcher.query_layer", return_value=[]):
        result = match_by_parcel_id("013-045", GIS_INFO)
    assert result is None


def test_normalize_address_strips_punctuation():
    assert normalize_address("123 Main St., Apt #4") == "123 MAIN ST APT 4"


def test_match_by_address_returns_single_dict_not_list():
    match = {"address": "123 MAIN ST"}
    with patch("pipeline.joiners.address_matcher.query_layer", return_value=[match]):
        result = match_by_address("123 Main St", GIS_INFO)

    assert result == match
    assert isinstance(result, dict)


def test_fuzzy_score_identical_strings():
    assert fuzzy_score("123 Main St", "123 Main St") == 1.0


def test_fuzzy_match_picks_best_scoring_candidate():
    record = {"parcel_id": "013045", "address": "123 Main St"}
    candidates = [
        {"parcel": "999999", "address": "999 Nowhere Ave"},
        {"parcel": "013045", "address": "123 Main St"},  # exact match
    ]
    with patch("pipeline.joiners.fuzzy_matcher.query_layer", return_value=candidates):
        result = fuzzy_match(record, GIS_INFO)

    assert result == candidates[1]


def test_fuzzy_match_below_confidence_threshold_returns_none():
    record = {"parcel_id": "013045", "address": "123 Main St"}
    candidates = [{"parcel": "999999", "address": "999 Nowhere Ave"}]
    with patch("pipeline.joiners.fuzzy_matcher.query_layer", return_value=candidates):
        result = fuzzy_match(record, GIS_INFO)

    assert result is None
