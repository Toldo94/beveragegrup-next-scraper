# Alko Data Scraper

Scrapes stock availability from Alko's API for articles tracked in BeverageGroup and saves results back to the BeverageGroup API.

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

## Setup

### Using uv (recommended)

```bash
# Install uv if you don't have it
curl -LsSf https://astral.sh/uv/install.sh | sh

# Create virtual environment with Python 3.14
uv venv --python 3.14 .venv

# Activate (macOS/Linux)
source .venv/bin/activate

# Activate (Windows)
.venv\Scripts\activate

# Install dependencies
uv pip install -r pyproject.toml
```

### Using standard Python venv

```bash
# Create virtual environment with Python 3.14
python3.14 -m venv .venv

# Activate (macOS/Linux)
source .venv/bin/activate

# Activate (Windows)
.venv\Scripts\activate

# Install dependencies
pip install httpx
```

## Usage

```bash
python main.py
```

The script fetches all tracked articles from BeverageGroup, checks their availability at each Alko store, and saves the stock data back to BeverageGroup.
