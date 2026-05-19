"""HTTP retry helper with exponential backoff."""

import time
import requests


class RateLimitError(Exception):
    """Raised on HTTP 429. Components should save checkpoint and exit."""
    def __init__(self, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(f"Rate limited. Retry after {retry_after}s.")


def get_with_retry(url, params=None, headers=None, max_retries=3, backoff_base=2.0):
    """HTTP GET with exponential backoff. Returns response or None.
    Raises RateLimitError on 429 (not retried)."""
    for attempt in range(max_retries):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=30)

            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 60))
                raise RateLimitError(retry_after)

            if response.status_code >= 500:
                time.sleep(backoff_base ** attempt)
                continue

            return response

        except RateLimitError:
            raise

        except requests.RequestException:
            time.sleep(backoff_base ** attempt)

    return None
