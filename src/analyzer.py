"""
analyzer.py – Price analysis logic.

Converts raw hourly price data into a pandas DataFrame and extracts:
- The N cheapest hours
- The N most expensive hours
- The daily average price
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

logger = logging.getLogger(__name__)

_AMS = ZoneInfo("Europe/Amsterdam")


@dataclass
class PriceAnalysis:
    """Container for the results of a price analysis run."""

    cheapest: pd.DataFrame = field(default_factory=pd.DataFrame)
    most_expensive: pd.DataFrame = field(default_factory=pd.DataFrame)
    average: float = 0.0
    date_label: str = ""
    all_prices: pd.DataFrame = field(default_factory=pd.DataFrame)


class PriceAnalyzer:
    """Analyse hourly electricity prices from a list of raw dicts."""

    def __init__(self, top_n: int = 3) -> None:
        """
        Parameters
        ----------
        top_n : int
            Number of cheapest / most expensive hours to extract.
        """
        self._top_n = top_n

    def analyse(self, raw_prices: list[dict[str, Any]]) -> PriceAnalysis:
        """
        Run the full analysis pipeline.

        Parameters
        ----------
        raw_prices :
            List of ``{"datetime": <str|datetime>, "price": <float>}`` dicts.

        Returns
        -------
        PriceAnalysis
            Dataclass holding cheap hours, expensive hours, average, etc.
        """
        df = self._build_dataframe(raw_prices)

        if df.empty:
            logger.error("Price DataFrame is empty – cannot analyse.")
            return PriceAnalysis()

        cheapest = (
            df.nsmallest(self._top_n, "price")
            .sort_values("datetime")
            .reset_index(drop=True)
        )
        most_expensive = (
            df.nlargest(self._top_n, "price")
            .sort_values("datetime")
            .reset_index(drop=True)
        )
        average = round(df["price"].mean(), 4)

        # Derive a human-readable date label from the first entry
        date_label = df["datetime"].iloc[0].strftime("%d-%m-%Y")

        logger.info(
            "Analysis complete – avg=€%.4f  cheapest=%s  expensive=%s",
            average,
            cheapest["price"].tolist(),
            most_expensive["price"].tolist(),
        )

        return PriceAnalysis(
            cheapest=cheapest,
            most_expensive=most_expensive,
            average=average,
            date_label=date_label,
            all_prices=df,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_dataframe(raw_prices: list[dict[str, Any]]) -> pd.DataFrame:
        """Parse and normalise the raw list into a clean DataFrame."""
        if not raw_prices:
            logger.warning("Received empty price list.")
            return pd.DataFrame(columns=["datetime", "price"])

        rows: list[dict[str, Any]] = []
        for entry in raw_prices:
            dt_raw = entry.get("datetime")
            price_raw = entry.get("price")

            if dt_raw is None or price_raw is None:
                logger.debug("Skipping entry with missing fields: %s", entry)
                continue

            try:
                price = float(price_raw)
            except (TypeError, ValueError):
                logger.warning("Cannot parse price '%s' – skipping.", price_raw)
                continue

            if isinstance(dt_raw, datetime):
                dt = dt_raw
            else:
                dt = PriceAnalyzer._parse_datetime(str(dt_raw))
                if dt is None:
                    continue

            # Convert to Amsterdam local time so displayed hours are correct
            if dt.tzinfo is not None:
                dt = dt.astimezone(_AMS)
            else:
                # Assume UTC if no timezone info present
                dt = dt.replace(tzinfo=timezone.utc).astimezone(_AMS)

            rows.append({"datetime": dt, "price": price})

        if not rows:
            return pd.DataFrame(columns=["datetime", "price"])

        df = pd.DataFrame(rows)
        df.sort_values("datetime", inplace=True)
        df.reset_index(drop=True, inplace=True)

        logger.debug("Built DataFrame with %d hourly rows.", len(df))
        return df

    @staticmethod
    def _parse_datetime(raw: str) -> datetime | None:
        """Try several ISO-8601 variants; return None on failure."""
        formats = [
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S%z",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M%z",
            "%Y-%m-%dT%H:%M",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(raw, fmt)
            except ValueError:
                continue
        # Last resort: let pandas handle it
        try:
            return pd.to_datetime(raw).to_pydatetime()
        except Exception:  # noqa: BLE001
            logger.warning("Cannot parse datetime string '%s' – skipping.", raw)
            return None
