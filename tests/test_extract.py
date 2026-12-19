"""Tests for extract.py: year chunking and merging of per-chunk results."""

from src.extract import extract_variable


class StubClient:
    """Mimics BDLClient.get_all_pages; returns one unit with the requested years."""

    def __init__(self):
        self.calls = []

    def get_all_pages(self, endpoint, params):
        self.calls.append((endpoint, params))
        return [
            {
                "id": "011212001000",
                "name": "Powiat bocheński",
                "values": [{"year": str(y), "val": 1, "attrId": 1} for y in params["year"]],
            }
        ]


def test_years_requested_in_chunks_of_ten():
    client = StubClient()
    result = extract_variable(client, 59, level=5, years=list(range(2002, 2025)))
    assert [len(p["year"]) for _, p in client.calls] == [10, 10, 3]
    assert client.calls[0][0] == "data/by-variable/59"
    assert client.calls[0][1]["unit-level"] == 5
    # chunks are merged back into one record per unit with all 23 years
    assert len(result) == 1
    assert len(result[0]["values"]) == 23
