import asyncio
import logging

import httpx

ARTICLES_URL = "https://api-beveragegroup.nerminh.net/finland-article-favorites"
SAVE_URL = "https://api-beveragegroup.nerminh.net/finland-article-stock-batch"

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:148.0) Gecko/20100101 Firefox/148.0"
TIMEOUT = httpx.Timeout(30.0)
MAX_ATTEMPTS = 3
logger = logging.getLogger(__name__)


class SkippedArticle(Exception):
    """An unavailable Alko product is intentionally excluded from this snapshot."""


async def request_json(method: str, url: str, **kwargs):
    """Retry transient GET failures; never retry POST (writes may have succeeded)."""
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT) as client:
        attempts = MAX_ATTEMPTS if method.upper() == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                response = await client.request(method, url, **kwargs)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code != 429 and code < 500:
                    raise
                if attempt == attempts:
                    raise
                logger.warning("Transient HTTP %s, retrying %s (attempt %s/%s)", code, url.split("/")[2], attempt, attempts)
            except httpx.RequestError:
                if attempt == attempts:
                    raise
                logger.warning("Transient request error, retrying %s (attempt %s/%s)", url.split("/")[2], attempt, attempts)
            await asyncio.sleep(2 ** (attempt - 1))
    raise AssertionError("unreachable")


async def get_bg_articles() -> list:
    payload = await request_json("GET", ARTICLES_URL)
    articles = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(articles, list) or not articles:
        raise ValueError("Tracked article list is missing or empty")
    for article in articles:
        if not isinstance(article, dict) or not str(article.get("articleNr", "")).isdigit():
            raise ValueError("Malformed tracked article record")
    return articles


def get_availability_url(article_id: int) -> str:
    padded_id = str(article_id).zfill(6)
    return f"https://www.alko.fi/api/product-api/availability/{padded_id}"


async def get_availability(article_id: int) -> list:
    try:
        payload = await request_json("GET", get_availability_url(article_id))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (404, 410):
            raise SkippedArticle(f"Alko availability endpoint returned HTTP {exc.response.status_code}") from exc
        raise
    if payload == []:
        raise SkippedArticle("Alko availability returned zero stores")
    if not isinstance(payload, list) or not payload:
        raise ValueError("Alko store availability is missing or malformed; refusing incomplete snapshot")
    seen = set()
    for store in payload:
        if not isinstance(store, dict) or store.get("id") is None or store.get("count") is None:
            raise ValueError("Malformed store availability record")
        key = str(store["id"])
        if key in seen:
            raise ValueError(f"Duplicate store in Alko response: {key}")
        seen.add(key)
        count = store["count"]
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"Invalid stock count for store {key}")
    return payload


async def save_article_stocks(article_nr: int, collected_data: list) -> dict:
    # Never automatically retry this POST: some rows may already have committed.
    payload = await request_json("POST", SAVE_URL, json={"articleNr": article_nr, "stocks": collected_data})
    if not isinstance(payload, dict) or payload.get("message") != "Successfully saved data":
        raise ValueError(f"Beveragegroup stock batch was not fully saved for article {article_nr}")

    requested = payload.get("requested")
    saved = payload.get("saved")
    if (
        isinstance(requested, bool)
        or isinstance(saved, bool)
        or not isinstance(requested, int)
        or not isinstance(saved, int)
        or requested != len(collected_data)
        or saved != requested
    ):
        raise ValueError(
            f"Missing or incomplete persistence acknowledgement for article {article_nr}: "
            f"requested={requested!r}, saved={saved!r}, sent={len(collected_data)}"
        )

    for key in ("storesNotFound", "saveFailures"):
        failures = payload.get(key)
        if not isinstance(failures, list) or failures:
            raise ValueError(f"Unverified or failed store persistence for article {article_nr}: {key}={failures!r}")
    return payload

async def main() -> None:
    bg_articles = await get_bg_articles()
    succeeded = 0
    failed: list[str] = []
    skipped: list[str] = []
    for article in bg_articles:
        article_nr = str(article["articleNr"])
        try:
            availability = await get_availability(int(article_nr))
            stocks = [{"articleNr": article_nr, "storeNr": row["id"], "stock": row["count"]} for row in availability]
            await save_article_stocks(article_nr, stocks)
            succeeded += 1
            logger.info("Article %s: confirmed %d/%d store observations saved", article_nr, len(stocks), len(stocks))
        except SkippedArticle as exc:
            skipped.append(article_nr)
            logger.warning("Article %s skipped (no snapshot saved): %s", article_nr, exc)
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            failed.append(article_nr)
            logger.error("Article %s failed: %s: %s", article_nr, type(exc).__name__, str(exc)[:180])
    logger.info("Scrape finished: %d/%d articles submitted, %d skipped, %d failed; skipped articles: %s",
                succeeded, len(bg_articles), len(skipped), len(failed), ", ".join(skipped) if skipped else "none")
    if failed:
        raise RuntimeError(f"Scrape incomplete: {len(failed)} failed article(s): {', '.join(failed[:20])}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main())
