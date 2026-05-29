import asyncio

import httpx

ARTICLES_URL = "https://api-beveragegroup.nerminh.net/finland-article-favorites"
SAVE_URL = "https://api-beveragegroup.nerminh.net/finland-article-stock-batch"

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:148.0) Gecko/20100101 Firefox/148.0"
TIMEOUT = httpx.Timeout(30.0)


async def get_bg_articles() -> list:
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT
    ) as client:
        response = await client.get(ARTICLES_URL)
        response.raise_for_status()
        return response.json()["data"]


def get_availability_url(article_id: int) -> str:
    padded_id = str(article_id).zfill(6)
    return f"https://www.alko.fi/api/product-api/availability/{padded_id}"


async def get_availability(article_id: int) -> dict:
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT
    ) as client:
        response = await client.get(get_availability_url(article_id))
        response.raise_for_status()
        return response.json()


async def save_article_stocks(article_nr: int, collected_data: list) -> dict:
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT
    ) as client:
        response = await client.post(
            SAVE_URL,
            json={
                "articleNr": article_nr,
                "stocks": collected_data,
            },
        )
        response.raise_for_status()
        return response.json()


async def main() -> None:
    bg_articles = await get_bg_articles()

    for article in bg_articles:
        print(f"Processing article {article['articleNr']}")

        current_stocks = []
        availability = await get_availability(article["articleNr"])

        for store in availability:
            current_stocks.append(
                {
                    "articleNr": article["articleNr"],
                    "storeNr": store["id"],
                    "stock": store["count"],
                }
            )

        print(current_stocks)

        await save_article_stocks(article["articleNr"], current_stocks)


if __name__ == "__main__":
    asyncio.run(main())
