"""
ha_client.py – Home Assistant REST API client.

Fetches hourly energy price data from a configured HA sensor.
The sensor is expected to expose its data either:
  - As a JSON-encoded state string (list of dicts with 'datetime' and 'price')
  - Via sensor attributes (key: 'prices' → list of {datetime, price})
  - As ENTSO-E / nordpool integration attributes (raw_today / raw_tomorrow)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import requests

logger = logging.getLogger(__name__)


class HomeAssistantError(Exception):
    """Raised when communication with Home Assistant fails."""


class HomeAssistantClient:
    """Thin wrapper around the Home Assistant REST API."""

    def __init__(self, base_url: str, token: str, timeout: int = 30) -> None:
        """
        Parameters
        ----------
        base_url : str
            Root URL of the HA instance, e.g. ``http://homeassistant.local:8123``.
        token : str
            Long-lived access token generated in HA.
        timeout : int
            HTTP request timeout in seconds.
        """
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            }
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_sensor_state(self, sensor_id: str) -> dict[str, Any]:
        """Return the full state object for *sensor_id*."""
        url = f"{self._base_url}/api/states/{sensor_id}"
        logger.debug("GET %s", url)
        try:
            response = self._session.get(url, timeout=self._timeout)
            response.raise_for_status()
        except requests.exceptions.ConnectionError as exc:
            raise HomeAssistantError(
                f"Cannot connect to Home Assistant at {self._base_url}: {exc}"
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise HomeAssistantError(
                f"Request timed out after {self._timeout}s: {exc}"
            ) from exc
        except requests.exceptions.HTTPError as exc:
            raise HomeAssistantError(
                f"HTTP {response.status_code} from Home Assistant: {exc}"
            ) from exc

        data: dict[str, Any] = response.json()
        logger.debug("Received state for %s: %s", sensor_id, data)
        return data

    def get_tomorrow_prices(self, sensor_id: str) -> list[dict[str, Any]]:
        """
        Return a list of hourly price entries for *tomorrow*.

        Each entry is a dict with at least:
            ``{"datetime": <ISO-8601 string>, "price": <float>}``

        Supports three common sensor layouts:
        1. Nordpool / ENTSO-E – attributes contain ``raw_tomorrow``
           (list of dicts with ``start`` and ``value`` keys).
        2. Custom sensor – attributes contain a ``prices`` list
           (dicts with ``datetime`` and ``price`` keys).
        3. State is a JSON-encoded list (same structure as #2).
        """
        raw = self.get_sensor_state(sensor_id)
        attributes: dict[str, Any] = raw.get("attributes", {})

        # -- Layout 1: Nordpool / ENTSO-E --------------------------------
        if "raw_tomorrow" in attributes:
            return self._parse_nordpool(attributes["raw_tomorrow"])

        # -- Layout 2: Custom 'prices' attribute -------------------------
        if "prices" in attributes:
            return self._parse_prices_list(attributes["prices"])

        # -- Layout 3: State is JSON string ------------------------------
        state_value: str = raw.get("state", "")
        if state_value and state_value not in ("unavailable", "unknown"):
            import json  # noqa: PLC0415

            try:
                prices_list = json.loads(state_value)
                return self._parse_prices_list(prices_list)
            except (json.JSONDecodeError, TypeError) as exc:
                raise HomeAssistantError(
                    f"Cannot parse sensor state as JSON: {exc}"
                ) from exc

        raise HomeAssistantError(
            f"Sensor '{sensor_id}' returned no recognisable price data. "
            "Check that tomorrow's prices are available in HA."
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_nordpool(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert nordpool ``raw_tomorrow`` entries to canonical format."""
        result: list[dict[str, Any]] = []
        for entry in raw:
            start = entry.get("start") or entry.get("datetime") or entry.get("time") or entry.get("from")
            price = entry.get("value") or entry.get("price")
            if start is None or price is None:
                logger.warning("Skipping incomplete nordpool entry: %s", entry)
                continue
            result.append({"datetime": str(start), "price": float(price)})
        return result

    @staticmethod
    def _parse_prices_list(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Validate and normalise a generic ``[{datetime, price}]`` list."""
        result: list[dict[str, Any]] = []
        for entry in raw:
            dt = entry.get("datetime") or entry.get("time") or entry.get("start") or entry.get("from")
            price = entry.get("price") or entry.get("value")
            if dt is None or price is None:
                logger.warning("Skipping incomplete price entry: %s", entry)
                continue
            result.append({"datetime": str(dt), "price": float(price)})
        return result

    def close(self) -> None:
        """Release the underlying HTTP session."""
        self._session.close()

    def __enter__(self) -> "HomeAssistantClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
