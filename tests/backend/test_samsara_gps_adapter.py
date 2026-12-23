"""Offline provider contract tests: all payloads and credentials are synthetic."""
import unittest
from datetime import datetime, timezone

import httpx

from backend.app.connectors.samsara import SamsaraError, SamsaraGPSAdapter


def response(records, *, cursor="", more=False):
    return httpx.Response(200, json={
        "data": records,
        "pagination": {"endCursor": cursor, "hasNextPage": more},
    })


class SamsaraGPSTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, handler, *, cursor=None, token="synthetic-a"):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await SamsaraGPSAdapter(client).snapshot_page(access_token=token, cursor=cursor)

    async def test_snapshot_credentials_and_exact_provider_timestamp(self):
        def handler(request):
            self.assertEqual(str(request.url).split("?")[0], "https://api.samsara.com/fleet/vehicles/stats")
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer synthetic-a")
            self.assertEqual(request.url.params["types"], "gps")
            return response([{"id": "vehicle-a", "gps": {
                "time": "2025-01-01T10:00:00Z", "latitude": 45.5,
                "longitude": -73.5, "speedMilesPerHour": 10,
            }}], cursor="next", more=True)
        page = await self.request(handler)
        self.assertEqual(page.next_cursor, "next")
        self.assertEqual(page.positions[0].observed_at, datetime(2025, 1, 1, 10, tzinfo=timezone.utc))
        self.assertAlmostEqual(page.positions[0].speed_kmh, 16.09344)

    async def test_no_fabricated_positions_or_dates(self):
        bad = [
            {"id": "missing"},
            {"id": "date", "gps": {"latitude": 45, "longitude": -73}},
            {"id": "range", "gps": {"time": "2025-01-01T10:00:00Z", "latitude": 95, "longitude": -73}},
            {"id": "timezone", "gps": {"time": "2025-01-01T10:00:00", "latitude": 45, "longitude": -73}},
            {"id": "boolean", "gps": {"time": "2025-01-01T10:00:00Z", "latitude": True, "longitude": -73}},
        ]
        page = await self.request(lambda _: response(bad))
        self.assertEqual(page.positions, ())
        self.assertEqual(page.rejected_count, len(bad))
        self.assertIsNone(page.next_cursor)

    async def test_cursor_and_per_connection_credentials(self):
        def handler(request):
            self.assertEqual(request.headers["Authorization"], "Bearer synthetic-b")
            self.assertEqual(request.url.params["after"], "page-2")
            return response([])
        page = await self.request(handler, cursor="page-2", token="synthetic-b")
        self.assertEqual(page.positions, ())

    async def test_failed_provider_responses_do_not_become_success(self):
        for status in (401, 403, 429, 500, 302):
            with self.subTest(status=status):
                with self.assertRaises(SamsaraError) as err:
                    await self.request(lambda _: httpx.Response(status, text="secret-provider-response"))
                self.assertNotIn("secret-provider-response", str(err.exception))
                self.assertNotIn("synthetic-a", str(err.exception))

    async def test_invalid_pagination_fails(self):
        for cursor in ("", "current"):
            with self.subTest(cursor=cursor):
                with self.assertRaises(SamsaraError):
                    await self.request(lambda _: response([], cursor=cursor, more=True), cursor="current")

    async def test_empty_token_avoids_network(self):
        with self.assertRaises(SamsaraError):
            await self.request(lambda _: self.fail("Network request should not occur"), token="")

    async def test_malformed_payload_fails(self):
        with self.assertRaises(SamsaraError):
            await self.request(lambda _: httpx.Response(200, json={"data": []}))


if __name__ == "__main__":
    unittest.main()
