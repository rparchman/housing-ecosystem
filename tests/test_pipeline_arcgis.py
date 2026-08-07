"""
Unit tests for pipeline/utils/arcgis.py's query_layer(), which was missing
entirely until this pass (pipeline/joiners/* imported it but it didn't
exist — see pipeline/utils/arcgis.py git history / commit notes).
"""
from unittest.mock import patch, MagicMock

from pipeline.utils.arcgis import query_layer


def _fake_response(status_code=200, json_data=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    return resp


def test_query_layer_flattens_attributes():
    fake_json = {
        "features": [
            {"attributes": {"parcel": "123", "address": "1 Main St"}, "geometry": {"x": 1, "y": 2}},
            {"attributes": {"parcel": "456", "address": "2 Main St"}, "geometry": {"x": 3, "y": 4}},
        ]
    }
    with patch("pipeline.utils.arcgis.requests.get", return_value=_fake_response(json_data=fake_json)) as mock_get:
        results = query_layer("https://example.com/arcgis/rest/services/Foo/MapServer", 0, "parcel LIKE '%123%'")

    assert results == [
        {"parcel": "123", "address": "1 Main St"},
        {"parcel": "456", "address": "2 Main St"},
    ]
    # Confirms it hits the /<layer_id>/query endpoint with the where clause.
    called_url = mock_get.call_args.args[0]
    assert called_url == "https://example.com/arcgis/rest/services/Foo/MapServer/0/query"
    assert mock_get.call_args.kwargs["params"]["where"] == "parcel LIKE '%123%'"


def test_query_layer_returns_empty_list_on_non_200():
    with patch("pipeline.utils.arcgis.requests.get", return_value=_fake_response(status_code=500)):
        results = query_layer("https://example.com/MapServer", 0, "1=1")
    assert results == []


def test_query_layer_returns_empty_list_on_exception():
    with patch("pipeline.utils.arcgis.requests.get", side_effect=Exception("network error")):
        results = query_layer("https://example.com/MapServer", 0, "1=1")
    assert results == []


def test_query_layer_skips_features_without_attributes():
    fake_json = {"features": [{"geometry": {"x": 1, "y": 2}}]}  # malformed, no "attributes"
    with patch("pipeline.utils.arcgis.requests.get", return_value=_fake_response(json_data=fake_json)):
        results = query_layer("https://example.com/MapServer", 0, "1=1")
    assert results == []
