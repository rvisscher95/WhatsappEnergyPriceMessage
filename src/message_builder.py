"""
message_builder.py – WhatsApp message formatter.

Builds a human-readable Dutch message from a PriceAnalysis result.
Optionally enhances the message via an OpenAI API call when
``OPENAI_API_KEY`` is present in the environment.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime

from analyzer import PriceAnalysis

logger = logging.getLogger(__name__)


class MessageBuilder:
    """
    Composes the Dutch WhatsApp message from a :class:`PriceAnalysis`.

    The ``use_ai`` flag controls whether the raw template is optionally
    rephrased by OpenAI for a more natural tone.  The application works
    perfectly without OpenAI – the flag defaults to *False*.
    """

    def __init__(self, use_ai: bool = False) -> None:
        self._use_ai = use_ai and bool(os.getenv("OPENAI_API_KEY"))
        if use_ai and not os.getenv("OPENAI_API_KEY"):
            logger.warning(
                "use_ai=True but OPENAI_API_KEY is not set – using template only."
            )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(self, analysis: PriceAnalysis) -> str:
        """
        Return the complete WhatsApp message string.

        Parameters
        ----------
        analysis : PriceAnalysis
            Result object produced by :class:`analyzer.PriceAnalyzer`.
        """
        message = self._build_template(analysis)

        if self._use_ai:
            try:
                message = self._enhance_with_ai(message)
            except Exception as exc:  # noqa: BLE001
                logger.warning("AI enhancement failed (%s) – using template.", exc)

        return message

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_template(self, analysis: PriceAnalysis) -> str:
        """Pure-Python template; no external dependencies required."""
        lines: list[str] = []

        # Header
        lines.append("⚡ *Energieprijzen morgen*")
        if analysis.date_label:
            lines.append(f"📅 {analysis.date_label}")
        lines.append("")

        # Cheapest hours
        lines.append("🟢 *Goedkoopste uren:*")
        if analysis.cheapest.empty:
            lines.append("  Geen data beschikbaar")
        else:
            for _, row in analysis.cheapest.iterrows():
                hour = self._fmt_hour(row["datetime"])
                price = self._fmt_price(row["price"])
                lines.append(f"  {hour} – {price}")
        lines.append("")

        # Most expensive hours
        lines.append("🔴 *Duurste uren:*")
        if analysis.most_expensive.empty:
            lines.append("  Geen data beschikbaar")
        else:
            for _, row in analysis.most_expensive.iterrows():
                hour = self._fmt_hour(row["datetime"])
                price = self._fmt_price(row["price"])
                lines.append(f"  {hour} – {price}")
        lines.append("")

        # Average
        lines.append(f"📊 *Gemiddeld:* {self._fmt_price(analysis.average)}/kWh")

        return "\n".join(lines)

    @staticmethod
    def _fmt_hour(dt: datetime) -> str:
        """Return ``HH:MM`` string from a datetime object."""
        try:
            return dt.strftime("%H:%M")
        except AttributeError:
            return str(dt)

    @staticmethod
    def _fmt_price(price: float) -> str:
        """Format a price as ``€0.00`` with 2–4 decimal places."""
        if price < 0.10:
            return f"€{price:.4f}"
        return f"€{price:.2f}"

    def _enhance_with_ai(self, raw_message: str) -> str:
        """
        Optionally reword the message with OpenAI Chat Completion.

        Requires ``openai`` package and ``OPENAI_API_KEY`` env var.
        Falls back silently to *raw_message* on any error.
        """
        try:
            import openai  # noqa: PLC0415
        except ImportError as exc:
            raise RuntimeError("openai package is not installed.") from exc

        client = openai.OpenAI(api_key=os.environ["OPENAI_API_KEY"])

        system_prompt = (
            "Je bent een assistent die korte, vriendelijke WhatsApp-berichten "
            "schrijft in het Nederlands over energieprijzen. "
            "Herschrijf het volgende bericht op een luchtige maar informatieve manier. "
            "Bewaar alle getallen en tijden exact. Gebruik dezelfde emoji's."
        )

        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": raw_message},
            ],
            max_tokens=500,
            temperature=0.7,
        )

        return response.choices[0].message.content.strip()
