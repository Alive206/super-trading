"""Market requests share a one-minute budget, including retries."""

MARKET_QUERY_SECONDS = 60.0
MARKET_SOURCE_SECONDS = 58.0  # Leave time to normalize and return the HTTP response.
