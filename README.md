# News Bot — LLM-Pipeline für marktrelevante Nachrichten

Ein Bot, der Wirtschafts- und Krypto-Nachrichten aus mehreren Quellen einsammelt, **regelbasiert** bewertet, wie überraschend sie für den Markt sind, und nur bei echter Überraschung ein LLM (Claude) für eine deutsche Einordnung und Handlungsempfehlung aufruft. Das Ergebnis ist eine Signal-Datei, die Trading-Bots lesen können.

Teil meines privaten AI-Trading-Projekts. Entwickelt mit **Claude Code**: Architektur und Entscheidungen von mir, Implementierung durch den Agenten, jede Phase mit Tests abgesichert.

> **Status:** Phase 1–6 von 8 fertig, **296 Tests, 0 failed**. Der Bot ist **nicht mit einem Trading-Bot verbunden** und läuft nicht produktiv. Alle LLM-Tests laufen gegen einen gemockten Client.

---

## Die Kernidee

Ein Scan, der jede Schlagzeile durch ein LLM schickt, ist teuer und bringt wenig: Der Markt hat die meisten Nachrichten längst eingepreist. Entscheidend ist nicht *ob* es eine Nachricht gibt, sondern *wie stark sie von der Erwartung abweicht*. Deshalb trennt der Bot zwei Fälle:

| | Track A — geplante Events | Track B — Breaking News |
|---|---|---|
| **Beispiele** | Zinsentscheide, Arbeitsmarktdaten, Inflation | Notenbank-Sondersitzung, Sanktionen, Delistings |
| **Bewertung** | Z-Score: `(Actual − Forecast) / Std.-Abw.` der Datenreihe | Quellen-Glaubwürdigkeit × Schweregrad × Bestätigung durch mehrere Quellen (15-Min-Fenster) |
| **Auslöser** | High Impact z ≥ 1,0 · Medium z ≥ 1,5 | Gesamtscore ≥ 0,6 |
| **LLM nötig?** | Nein, reiner Zahlenvergleich | Nein, regelbasiert |

Erst wenn ein Schwellenwert überschritten ist, entsteht ein API-Aufruf. Geschätzte Kosten: **unter 1 € im Monat** statt rund 86 € bei einem Pauschal-Scan.

## Ablauf

```
RSS-/API-Quellen + Scraper (alle 1–5 Min, kostenlos)
        │
        ▼
Dedup + Asset-Filter + Datenqualitäts-Gate
        │
        ▼
Surprise Scorer (Track A: Z-Score · Track B: Score)
        │
        ├── unter Schwelle → verwerfen
        ▼
Claude Haiku 4.5: deutsche Zusammenfassung, Sentiment je Asset, Empfehlung
        │
        ▼
Schema-Prüfung → news_signals.json (atomar geschrieben)
```

## Leitplanken für den LLM-Einsatz

- **Das LLM bewertet nicht, wie überraschend etwas ist.** Der Score kommt immer aus dem regelbasierten Scorer. Ein Test stellt sicher, dass ein Score in der LLM-Antwort ignoriert wird.
- **Freitext löst nie eine Aktion aus.** Auswertbar ist nur das Feld `empfehlung_action` aus einer festen Liste (`no_action`, `tighten_stops`, `reduce_exposure`, `pause_new_entries` …). Der deutsche Text ist nur zum Lesen da.
- **Fail-Closed:** Eine Antwort, die nicht zum JSON-Schema passt, erzeugt kein Signal. Fehlende oder beschädigte Daten gelten als „nicht handeln“.
- **Circuit Breaker:** Nach 5 Fehlschlägen in Folge wird eine Quelle abgeschaltet. Wieder eingeschaltet wird sie nur manuell.
- **Atomares Schreiben:** Temp-Datei + `os.replace`, damit lesende Bots nie eine halbe Datei sehen. Mit Crash-Simulation getestet.
- **Verbindungsschalter (geplant, Phase 7):** Standardmäßig `connected: false`. Signale werden erzeugt, lösen aber keine Bot-Aktion aus, bis ich das nach einer Beobachtungsphase bewusst freigebe.

## Projektstand

| Phase | Inhalt | Status |
|---|---|---|
| 1 | Datenpipeline: RSS/API-Poller, Dedup, Asset-Filter, Circuit Breaker | ✅ |
| 2 | Scraper (ForexFactory-Actuals, Binance Announcements), Qualitäts-Gate, XXE-Härtung | ✅ |
| 3 | Backfill über 24 Monate + rollierende Statistik je Datenreihe | ✅ |
| 4 | Track-A-Scorer (Z-Score) | ✅ |
| 5 | Track-B-Scorer (Entitäten, Keywords, Glaubwürdigkeit, Bestätigungsfenster) | ✅ |
| 6 | Claude-Integration, Schema-Validierung, Signal-Datei | ✅ |
| 7 | Anbindung an die Trading-Bots mit Verbindungsschalter | offen |
| 8 | Streamlit-Dashboard mit Live-Feed und Schalter-UI | offen |

**Bekannte offene Punkte:** Die ForexFactory-Selektoren und Eventnamen sind noch nicht live verifiziert. Ein echter API-Call mit Live-Key steht noch aus.

## Tech-Stack

Python · `feedparser` · `requests` · `beautifulsoup4` · `defusedxml` · `pyyaml` · `investpy` · Anthropic SDK (Claude Haiku 4.5) · `schedule` · `pytest`

## Struktur

```
core/       Pipeline, Scorer (Track A/B), Claude-Client, Signal-Writer, Circuit Breaker
sources/    RSS-, API- und Kalender-Quellen
scraper/    ForexFactory, Binance Announcements, Qualitäts-Gate, Live-Health-Check
backfill/   Historische Daten und Referenzstatistik
config/     Quellen, Event-Mapping, Entitäten und Keywords (YAML)
tests/      296 Tests mit Fixtures
docs/       Ausführliche Projektdokumentation (news_bot_doku.md)
```

## Lokal ausführen

```bash
pip install -r requirements.txt
cp .env.example .env      # ANTHROPIC_API_KEY eintragen
pytest                    # Testsuite
python main.py            # Poller starten
```

---

*Privates Lernprojekt. Keine Anlageberatung, kein Handel mit Echtgeld.*
