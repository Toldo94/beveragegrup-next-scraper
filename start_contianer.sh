docker rm -f alko-stock-scraper 2>/dev/null || true
docker run -d --name alko-stock-scraper alko-stock-scraper