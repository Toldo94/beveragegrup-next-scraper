FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app

COPY . .

RUN uv sync

CMD ["uv", "run", "python", "main.py"]