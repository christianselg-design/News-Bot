"""Prompt construction for the Claude call (Anhang F.3).

Two things are structurally enforced, not just requested in the prompt
text:
1. The already-computed surprise_score/score is embedded as *context*, and
   Claude is explicitly told not to re-derive it — but more importantly,
   core/news_signal_models.py never even reads a score field back out of
   Claude's JSON response, so a model that ignores the instruction still
   cannot influence surprise_score (Anhang F.1).
2. The exact JSON schema and the closed empfehlung_action enum are spelled
   out in the prompt, so a well-behaved model rarely produces an invalid
   action — but core/news_signal_models.py validates it regardless
   (Anhang F.2), the prompt is a quality aid, not the safety mechanism.
"""
from __future__ import annotations

from core.news_signal_models import EmpfehlungAction

_TRACK_LABELS = {"A": "Track A (geplanter Kalender-Event)", "B": "Track B (ungeplante Breaking News)"}


def build_prompt(
    track: str,
    headline: str,
    surprise_score: float,
    source: str,
    affected_assets_candidates: list[str] | None = None,
) -> str:
    enum_values = ", ".join(f'"{a.value}"' for a in EmpfehlungAction)
    candidates_line = (
        f"Mögliche betroffene Assets (aus Watchlist-Abgleich, nur ein Vorschlag): {', '.join(affected_assets_candidates)}"
        if affected_assets_candidates
        else "Keine vorgefilterten Asset-Kandidaten vorhanden — falls aus der Meldung ersichtlich, selbst benennen."
    )

    return f"""Du bist der Analyse-Assistent eines automatisierten Trading-Systems (Alpaca US-Aktien + Binance Krypto).

Ein Nachrichten-Ereignis hat bereits den regelbasierten Überraschungs-Filter überschritten (Z-Score bzw. zusammengesetzter Score, siehe unten). Deine Aufgabe ist AUSSCHLIESSLICH Einordnung und Formulierung — NICHT die Überraschung selbst neu bewerten. Der Wert {surprise_score:.3f} ist bereits final berechnet und wird von dir nicht übernommen oder verändert.

{_TRACK_LABELS.get(track, track)}
Quelle: {source}
Meldung: {headline}
{candidates_line}

Aufgaben:
1. Fasse die Meldung in einem Satz auf Deutsch zusammen (headline_de).
2. Ordne das Sentiment ein (kurzer freier Text, z.B. "bullish_equities_bearish_usd").
3. Nenne die betroffenen Assets als Liste von Tickern (affected_assets).
4. Wähle GENAU EINEN Wert aus dieser festen Liste als empfehlung_action — kein anderer Wert ist zulässig: {enum_values}
5. Erläutere die Empfehlung in 1-2 Sätzen auf Deutsch (empfehlung_text_de) — dieser Text wird nur im Dashboard angezeigt, niemals automatisch ausgewertet.
6. Gib deine Sicherheit als confidence zwischen 0.0 und 1.0 an.

Antworte AUSSCHLIESSLICH mit einem JSON-Objekt in exakt diesem Format, ohne Text davor oder danach, ohne Markdown-Codeblock:
{{
  "headline_de": "...",
  "sentiment": "...",
  "affected_assets": ["..."],
  "empfehlung_action": "...",
  "empfehlung_text_de": "...",
  "confidence": 0.0
}}"""
