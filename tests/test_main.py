import unittest
from unittest.mock import AsyncMock, patch

import httpx

import main as scraper


class ScraperTests(unittest.IsolatedAsyncioTestCase):
    async def test_transient_http_error_retries(self):
        def handler(request):
            handler.calls += 1
            return httpx.Response(503 if handler.calls == 1 else 200, json={"data": [1]})
        handler.calls = 0
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(scraper.httpx, "AsyncClient", return_value=client), patch.object(scraper.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            self.assertEqual(await scraper.request_json("GET", scraper.ARTICLES_URL), {"data": [1]})
            self.assertEqual(handler.calls, 2)
            sleep.assert_awaited_once()

    async def test_permanent_404_not_retried(self):
        def handler(request):
            handler.calls += 1
            return httpx.Response(404)
        handler.calls = 0
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(scraper.httpx, "AsyncClient", return_value=client), patch.object(scraper.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            with self.assertRaises(httpx.HTTPStatusError):
                await scraper.request_json("GET", scraper.ARTICLES_URL)
            self.assertEqual(handler.calls, 1)
            sleep.assert_not_awaited()

    async def test_post_not_retried_to_avoid_duplicate_stock_writes(self):
        def handler(request):
            handler.calls += 1
            return httpx.Response(503)
        handler.calls = 0
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(scraper.httpx, "AsyncClient", return_value=client), patch.object(scraper.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            with self.assertRaises(httpx.HTTPStatusError):
                await scraper.request_json("POST", scraper.SAVE_URL, json={"articleNr": 507347, "stocks": []})
            self.assertEqual(handler.calls, 1)
            sleep.assert_not_awaited()

    async def test_empty_availability_rejected(self):
        with patch.object(scraper, "request_json", AsyncMock(return_value=[])):
            with self.assertRaisesRegex(ValueError, "empty"):
                await scraper.get_availability(507347)

    async def test_duplicate_store_rejected(self):
        with patch.object(scraper, "request_json", AsyncMock(return_value=[{"id": 1, "count": 2}, {"id": 1, "count": 3}])):
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                await scraper.get_availability(507347)

    async def test_partial_save_ack_rejected(self):
        with patch.object(scraper, "request_json", AsyncMock(return_value={
            "message": "Partially saved data", "requested": 2, "saved": 1,
            "storesNotFound": ["202"], "saveFailures": [],
        })):
            with self.assertRaisesRegex(ValueError, "not fully saved"):
                await scraper.save_article_stocks(507347, [{"storeNr": 201}, {"storeNr": 202}])

    async def test_legacy_ack_is_not_verified(self):
        with patch.object(scraper, "request_json", AsyncMock(return_value={"message": "Successfully saved data"})):
            with self.assertRaisesRegex(ValueError, "Missing or incomplete"):
                await scraper.save_article_stocks(507347, [{"storeNr": 201}])

    async def test_complete_acknowledgement_accepted(self):
        ack = {
            "message": "Successfully saved data", "requested": 2, "saved": 2,
            "storesNotFound": [], "saveFailures": [],
        }
        with patch.object(scraper, "request_json", AsyncMock(return_value=ack)):
            result = await scraper.save_article_stocks(507347, [{"storeNr": 201}, {"storeNr": 202}])
            self.assertEqual(result["saved"], 2)

    async def test_incomplete_count_rejected_even_if_message_success(self):
        ack = {
            "message": "Successfully saved data", "requested": 2, "saved": 1,
            "storesNotFound": [], "saveFailures": [],
        }
        with patch.object(scraper, "request_json", AsyncMock(return_value=ack)):
            with self.assertRaisesRegex(ValueError, "Missing or incomplete"):
                await scraper.save_article_stocks(507347, [{"storeNr": 201}, {"storeNr": 202}])

    async def test_nonempty_failure_list_rejected_even_if_counts_match(self):
        ack = {
            "message": "Successfully saved data", "requested": 1, "saved": 1,
            "storesNotFound": ["202"], "saveFailures": [],
        }
        with patch.object(scraper, "request_json", AsyncMock(return_value=ack)):
            with self.assertRaisesRegex(ValueError, "Unverified or failed"):
                await scraper.save_article_stocks(507347, [{"storeNr": 201}])

    async def test_save_207_result_never_post_retried(self):
        def handler(request):
            handler.calls += 1
            return httpx.Response(207, json={
                "message": "Partially saved data", "requested": 2, "saved": 1,
                "storesNotFound": ["202"], "saveFailures": [],
            })
        handler.calls = 0
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(scraper.httpx, "AsyncClient", return_value=client), patch.object(scraper.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            with self.assertRaisesRegex(ValueError, "not fully saved"):
                await scraper.save_article_stocks(507347, [{"storeNr": 201}, {"storeNr": 202}])
            self.assertEqual(handler.calls, 1)
            sleep.assert_not_awaited()

    async def test_one_article_failure_does_not_skip_next(self):
        availability = AsyncMock(side_effect=[httpx.ConnectError("network"), [{"id": 22, "count": 4}]])
        save = AsyncMock(return_value={"message": "Successfully saved data", "requested": 1, "saved": 1, "storesNotFound": [], "saveFailures": []})
        with patch.object(scraper, "get_bg_articles", AsyncMock(return_value=[{"articleNr": "100001"}, {"articleNr": "507347"}])), patch.object(scraper, "get_availability", availability), patch.object(scraper, "save_article_stocks", save):
            with self.assertRaisesRegex(RuntimeError, "1 failed"):
                await scraper.main()
            save.assert_awaited_once()
            self.assertEqual(save.await_args.args[0], "507347")

    async def test_all_articles_succeed(self):
        with patch.object(scraper, "get_bg_articles", AsyncMock(return_value=[{"articleNr": "507347"}])), patch.object(scraper, "get_availability", AsyncMock(return_value=[{"id": "22", "count": 0}])), patch.object(scraper, "save_article_stocks", AsyncMock(return_value={"message": "Successfully saved data", "requested": 1, "saved": 1, "storesNotFound": [], "saveFailures": []})):
            await scraper.main()


if __name__ == "__main__":
    unittest.main()
