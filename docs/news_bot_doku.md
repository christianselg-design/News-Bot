# Projekt 3N: News Bot — Projektdokumentation

**Erstellt:** 30.06.2026
**Eigentümer:** Chris
**Status:** Phase 1–6 implementiert (Datenpipeline, Scraper, Backfill, Z-Score-Engine, Track-B-Scorer, Claude-API-Integration), Phase 7–8 offen — normale Reihenfolge, Phase 7 enthält von Anfang an den Verbindungsschalter (Anhang G, vollständiges Design G.1–G.6), der bis zur manuellen Freigabe auf "aus" steht
**Port:** localhost:8505
**Projektpfad:** `G:\TV-Test\Projekt 2 AI trading Bot\news-bot\`
**Zuletzt zusammengeführt:** 08.07.2026 (Chat-Version [vollständige Anhänge A–E] + lokale Version [Implementierungsstatus] abgeglichen)

---

## 1. Kernproblem: "Überraschung" ist nicht gleich "Nachricht"

Die wichtigste Designentscheidung zuerst, weil sie alles andere bestimmt:

Ein 15-Minuten-Scan, der jede Schlagzeile durch ein LLM jagt, verschwendet Geld auf Nachrichten, die der Markt längst eingepreist hat. TradingFreaks (recherchiert als angefragte Quelle) bestätigt genau das Prinzip, das wir brauchen: Profis schauen nicht auf "gibt es eine Nachricht", sondern auf **Ist-Wert vs. Erwartungswert (Forecast)**. Eine Zinsentscheidung, die exakt der Konsens-Erwartung entspricht, bewegt nichts — eine, die abweicht, bewegt den Markt. Das lässt sich in zwei Kategorien trennen, die der Bot unterschiedlich behandeln muss:

**Track A — Geplante Events mit Forecast (berechenbare Überraschung)**
Zinsentscheide, Arbeitsmarktdaten, Inflation, Quartalszahlen. Hier gibt es einen Konsens-Wert vorab. Überraschung = `(Actual − Forecast) / historische Standardabweichung dieser Datenreihe`. Das ist ein reiner Zahlenvergleich, braucht **kein LLM**, kostet nichts.

**Track B — Ungeplante Breaking News (Überraschung per Definition)**
Geopolitik, Trump-Posts, Notenbank-Sondersitzungen, M&A, Hacks, Regulierungs-Schocks, Binance-Delistings. Hier gibt es keinen Forecast — die Existenz der Meldung selbst ist das Signal. Bewertung über (1) Quellen-Glaubwürdigkeit, (2) Geschwindigkeit der Verbreitung über mehrere unabhängige Quellen gleichzeitig (= echtes Ereignis, nicht Einzelmeldung), (3) Schlüsselwort-/Entitäts-Schweregrad (Fed-Chair, Trump, OPEC, Sanktionen, "emergency", "halt trading" etc.).

**Konsequenz für die Architektur:** Ein günstiger, regelbasierter Filter läuft alle 1–5 Minuten kostenlos über alle Quellen. Nur was den Überraschungs-Schwellenwert überschreitet, geht an die Claude API zur deutschen Zusammenfassung + Handlungsempfehlung. Das senkt die im Master-Dokument geschätzten ~86 €/Monat (96 Calls/Tag bei Pauschal-Scan) voraussichtlich auf einen Bruchteil, weil die meisten 15-Minuten-Fenster keine echte Überraschung enthalten.

---

## 2. Recherchierte Quellen (kostenlos)

### 2.1 Makro / Wirtschaftskalender (Track A)
| Quelle | Zugang | Hinweis |
|---|---|---|
| ForexFactory Calendar | `https://nfs.faireconomy.media/ff_calendar_thisweek.xml` (auch `thismonth`, `nextweek` als Varianten) | Liefert Event, Impact (high/med/low), Forecast, Previous — **aber keinen Actual-Wert** im XML. Actual muss von der Webseite selbst nachgeladen werden (HTML-Scraping nach Eventzeit), was rechtlich/ToS-mäßig eine Grauzone ist. **Offene Entscheidung, siehe Abschnitt 5.** |
| FXStreet Economic Calendar API | API, teils kostenpflichtig | Saubere Actual/Forecast/Previous-Struktur, falls FF-Scraping zu riskant erscheint |
| Federal Reserve Press Releases | RSS unter federalreserve.gov/feeds | Offizielle Fed-Statements, sehr hohe Relevanz, kein Scraping nötig |
| EZB Pressemitteilungen | RSS auf ecb.europa.eu | Für EUR-Assets relevant |

### 2.2 Trump / Politik (Track B, hohe Marktrelevanz laut Master-Doku)
| Quelle | Zugang |
|---|---|
| **trumpstruth.org/feed** | Kostenloses RSS-Archiv aller Truth-Social-Posts von Trump, inkl. Datumsfilter (`?start_date=...&end_date=...`). Läuft als Projekt von Defending Democracy Together, unabhängig von Truth Social selbst — deutlich stabiler als ein direkter Scraper. |

### 2.3 Allgemeine Wirtschaft/Finanzen (Track B)
| Quelle | RSS |
|---|---|
| Yahoo Finance | `finance.yahoo.com/news/rssindex` |
| MarketWatch | RSS-Verzeichnis auf marketwatch.com |
| CNBC | RSS-Verzeichnis unter `cnbc.com/rss-feeds/` (Top News, Economy, Finance, World Markets als separate Feeds) |
| Tagesschau (DE) | `tagesschau.de/xml/rss2` |
| Handelsblatt (DE) | RSS auf handelsblatt.com |
| GDELT Doc 2.0 API | `api.gdeltproject.org/api/v2/doc/doc` — **kein API-Key nötig**, durchsucht 100+ Sprachen, Update alle 15 Min, liefert Tonalität/Sentiment direkt mit. Sehr nützlich als Ergänzung für geopolitische Schocks, die in EN-Quellen noch nicht prominent sind. |

Hinweis: Reuters und CNN Business (im Master-Dokument als Quelle genannt) bieten inzwischen **keine offenen RSS-Feeds mehr** für die breite Öffentlichkeit — Zugriff nur noch über kostenpflichtige Reuters-Connect-API oder Drittanbieter-Scraper. Empfehlung: durch Yahoo Finance/CNBC/GDELT ersetzen, die inhaltlich überlappen.

### 2.4 Krypto-spezifisch (für Binance Bot)
| Quelle | RSS / Zugang |
|---|---|
| CryptoPanic | `cryptopanic.com/news/rss` — öffentlicher RSS-Feed ohne Auth funktioniert weiterhin. **Achtung:** der kostenlose Developer-API-Plan (mit Auth-Token, Filterung nach Coin) wurde laut aktueller Doku zum 1. April 2026 eingestellt — nur noch kostenpflichtig. Der einfache RSS-Feed bleibt aber frei. |
| CoinTelegraph | `cointelegraph.com/rss` |
| CoinDesk | RSS auf coindesk.com |
| NewsBTC | `newsbtc.com/feed` |
| Bitcoin.com News | `news.bitcoin.com/feed` |
| Binance Announcements | Keine offizielle RSS-API, aber die Announcement-Seite lässt sich per einfachem Scraper/Feed-Generator abgreifen — wichtig für Delistings/neue Listings, die unmittelbar handelsrelevant sind (betrifft Binance Bot direkt). |

### 2.5 Instagram (im Master-Dokument als Quelle genannt)
Instagram bietet keine RSS- oder offene API-Schnittstelle für beliebige Accounts; jeglicher Zugriff würde Scraping gegen die Plattform-ToS bedeuten. **Empfehlung: streichen** oder durch automatisierte Twitter/X-Listen-Beobachtung relevanter Finanz-Accounts ersetzen (auch dort kein freies RSS mehr, ähnliches Problem). Dieser Kanal sollte gegenüber den anderen, sauber zugänglichen Quellen niedrige Priorität bekommen.

---

## 3. Architektur-Vorschlag

```
┌─────────────────────────────────────────────────────────────┐
│  RSS/API Poller (alle 1–5 Min, kein LLM, kostenlos)           │
│  feedparser über alle Quellen aus Abschnitt 2                 │
└───────────────────────┬───────────────────────────────────────┘
                         ▼
┌─────────────────────────────────────────────────────────────┐
│  Dedup + Keyword-Filter                                       │
│  Entfernt bereits gesehene Items, filtert auf Asset-Relevanz  │
└───────────────────────┬───────────────────────────────────────┘
                         ▼
┌─────────────────────────────────────────────────────────────┐
│  Surprise Scorer (regelbasiert)                                │
│  Track A: (Actual-Forecast)/Std.Abw. | Track B: Quellen-       │
│  Geschwindigkeit + Entitäts-Schweregrad                        │
└───────────────────────┬───────────────────────────────────────┘
                         ▼
              Schwellenwert überschritten?
                    │ nein → verwerfen (kostenlos)
                    ▼ ja
┌─────────────────────────────────────────────────────────────┐
│  Claude API: deutsche Zusammenfassung + Sentiment +            │
│  Handlungsempfehlung (nur hier entstehen Kosten)               │
└───────────────────────┬───────────────────────────────────────┘
                         ▼
┌─────────────────────────────────────────────────────────────┐
│  Signal-Datei (news_signals.json) — analog state_snapshot-     │
│  Pattern der bestehenden Bots                                  │
└──────────┬──────────────────────────────────┬─────────────────┘
           ▼                                  ▼
   Alpaca Bot liest Signal              Binance Bot liest Signal
   (Risk Manager Override)              (Risk Manager Override)
```

### Signal-Format (Vorschlag, analog zu bestehenden JSON-Konventionen)
```json
{
  "timestamp": "2026-06-30T14:15:00Z",
  "source": "Federal Reserve",
  "track": "A",
  "headline_de": "Fed überrascht mit Zinssenkung um 50bp statt erwarteter 25bp",
  "surprise_score": 0.87,
  "sentiment": "bullish_equities_bearish_usd",
  "affected_assets": ["SPY", "BTC", "ETH"],
  "empfehlung": "Risk Manager: Allokation nicht reduzieren, Trailing Stops nicht verschärfen",
  "confidence": 0.9
}
```
Beide Trading-Bots lesen die Datei wie bereits `state_snapshot_binance.json`/`control.json` gelesen werden — kein neuer Architekturbruch.

---

## 4. Kosten-Neukalkulation

Die ursprüngliche Schätzung im Master-Dokument (96 Calls/Tag × 0,03 € = ~86 €/Monat) ging von einem LLM-Call pro Scan-Intervall aus. Mit dem zweistufigen Filter:

- Poller + Scorer: praktisch kostenlos (reine Textverarbeitung, kein LLM)
- Claude API nur bei echten Überraschungen: realistisch 5–15 relevante Events/Tag in ruhigen Marktphasen, mehr bei Volatilität
- Geschätzt: **5–15 €/Monat** statt 86 €/Monat bei vergleichbarer oder besserer Qualität (weniger Rauschen)

---

## 5. Entscheidungen (Stand 01.07.2026, von Chris final festgelegt)

1. **ForexFactory Actual-Werte:** Start mit Kombination aus (a) eigenem Scraper (siehe Punkt 2) und (c) Actual-Werte zusätzlich aus den ohnehin gescannten Nachrichtenquellen extrahieren lassen. Deckt die wichtigsten High-Impact-Events ab, ohne auf kostenpflichtige APIs angewiesen zu sein.
2. **Scraper (ForexFactory + Binance Announcements):** Wir bauen einen eigenen, modifizierbaren Scraper — läuft langfristig für beide Zwecke (Actual-Werte-Nachladen + Binance-Listing/Delisting-Überwachung) und lässt sich bei Bedarf erweitern.
3. **Instagram:** gestrichen.
4. **Surprise-Schwellenwerte:** final festgelegt, siehe Tabelle unten.
5. **Track A Referenz-Standardabweichung:** eigene rollierende Statistik aus den letzten 24 Monaten. Zweistufiger Aufbau:
   - **Einmaliger Backfill:** historische Actual+Forecast-Paare der letzten 24 Monate aus dem Investing.com-Kalenderarchiv beziehen (FRED liefert nur Actual-Werte, keine historischen Forecasts — daher nicht ausreichend als alleinige Quelle)
   - **Laufende Fortschreibung:** der Scraper aus Punkt 2 pflegt die Statistik danach selbst weiter, keine externe Abhängigkeit mehr nach dem Backfill
   - **Nebenprodukt aus Punkt 4 (Low-Impact-Log):** jedes geloggte Low-Impact-Event fließt automatisch mit in die Referenzdatenbank ein

### Surprise-Schwellenwerte (final)

**Track A (Kalender-Events, Z-Score-Ansatz):**
```
z = |Actual − Forecast| / historische Std.Abw. dieser Datenreihe
```
| Impact-Stufe | Schwellenwert | Aktion |
|---|---|---|
| High Impact (Fed-Zinsentscheid, NFP, CPI) | z ≥ 1.0 | → LLM: Zusammenfassung + Sentiment + Handlungsempfehlung |
| Medium Impact | z ≥ 1.5 | → LLM: Zusammenfassung + Sentiment + Handlungsempfehlung |
| Low Impact | kein Schwellenwert | → **kein LLM-Call**, stattdessen strukturierte Notiz (Timestamp, Event, Actual, Forecast, Previous, z-Score) in die Referenzdatenbank geschrieben — kostenlos, füttert gleichzeitig die rollierende Statistik aus Punkt 5 |

**Track B (Breaking News, zusammengesetzter Score):**
```
score = Quellen-Glaubwürdigkeit × Schweregrad-Keywords × Korroborations-Faktor
```
- Glaubwürdigkeit: Tier-1 (Fed/EZB/offizielle Statements) = 1.0, etablierte Medien = 0.7, Aggregatoren = 0.5
- Schweregrad: Treffer auf Schlüsselwort-/Entitätsliste (Trump, Fed-Chair, "emergency", "halt trading", "sanctions", "default" etc.)
- Korroboration: 1 Quelle = 0.5×, 2–3 unabhängige Quellen innerhalb von ~15 Min = 1.0×, 4+ = 1.3× (gedeckelt bei 1.0 Gesamtscore)
- **Trigger bei Gesamtscore ≥ 0.6** → LLM: Zusammenfassung + Sentiment + Handlungsempfehlung

**Kalibrierung:** Schwellenwerte bewusst konservativ gestartet (lieber vereinzelt ein Signal verpassen als viele Fehlalarme). Nach 2 Wochen Echtbetrieb anhand geloggter False Positives/Negatives nachjustieren — analog zum Walk-Forward-Validierungsmuster der Trading Bots.

---

## 7. Umsetzungsplan (8 Phasen, bereit für Claude Code)

Analog zum Phasen-Aufbau der bestehenden Bots (Alpaca: 9 Phasen, Binance: U1-U8). Reihenfolge ist bewusst so gewählt, dass nach Phase 5 bereits ein lauffähiger End-to-End-Pfad existiert (Quelle → Signal-Datei) und die Phasen 6–8 draufsetzen, ohne Vorheriges umzubauen.

| Phase | Inhalt | Ergebnis |
|---|---|---|
| **1** ✅ | Datenpipeline-Grundgerüst: `feedparser` über alle RSS-Quellen aus Abschnitt 2, Dedup-Logik, Asset-Relevanz-Filter | **Fertig (03.07.2026), 87 Tests passed.** Ort: `G:\TV-Test\Projekt 2 AI trading Bot\news-bot\`. Zusätzlich zu Anhang A.4: separates `data/calendar_events.jsonl` für strukturierte Track-A-Daten (Forecast/Actual/Impact), da Phase 4 strukturierte Paare statt Freitext braucht — Erweiterung ggü. ursprünglicher Doku, sinnvoll begründet. Generischer Circuit Breaker bereits in `core/` gebaut (wird in Phase 2 vom Scraper wiederverwendet), Off-by-One-Verhalten explizit getestet. Windows/CWD-Pfad-Fix mit Regressionstests (Lehre aus Binance-Bot-`load_dotenv`-Bug). Ein XXE-Exception-Handling-Bug beim Testen selbst gefunden und fail-closed korrigiert. Offen: Scheduler-Hauptloop (`main.py`) bisher nur manuell getestet — sollte vor/parallel zu Phase 2 noch automatisiert abgedeckt werden (Timing/Fehlerbehandlung der eigenen Loop, nicht der externen Calls). |
| **2** ✅ | Eigener Scraper: ForexFactory Actual-Werte + Binance Announcements, modifizierbar aufgebaut | **Fertig (03.07.2026), 138 Tests passed (51 neu).** Datenqualitäts-Gate (3 Checks aus C.3) implementiert, 6 ForexFactory-Fixtures, XXE-Härtungstest, Circuit Breaker aus Phase 1 wiederverwendet inkl. "kein Netzwerk-Call nach Deaktivierung"-Test, Binance-JSON-Schema-Drift-Erkennung. **Offen vor Phase 3:** ForexFactory-CSS-Selektoren sind noch unverifizierte Platzhalter — `live_health_check.py` sollte für ForexFactory laufen, BEVOR die Event-Mapping-Tabelle (Anhang D) mit den echten Eventnamen gebaut wird, sonst Gefahr von Mapping auf erratene statt echte Namen. |
| **3** ✅ | Investing.com-Backfill (24 Monate Actual+Forecast-Paare) + rollierende Statistik-Engine (Std.Abw. je Datenreihe, laufende Fortschreibung) | **Fertig (03.07.2026), 171 Tests passed + 1 Live-Test.** `investpy` live gegen echten 7-Tage-Testabruf verifiziert (56 Events) — funktioniert noch. Backfill gechunkt in 90-Tage-Fenster (Erweiterung ggü. Doku, sinnvoll: ein kaputter Chunk verliert nicht die anderen). Event-Canonicalizer löst Investing.com-/ForexFactory-Namensmismatch, 25 Event-Mappings hinterlegt. `has_sufficient_sample()` (< 5 → unzureichend) mit Off-by-One-Test abgesichert, direkt von Phase 4 nutzbar. **Offen, konsolidiert mit Phase-2-Punkt:** ForexFactory-Namen in `event_mapping.yaml` UND die CSS-Selektoren aus Phase 2 sind beide unverifizierte Platzhalter (kein Internetzugriff in der Coding-Session) — beides sollte in EINER Live-Health-Check-Session gegen forexfactory.com erledigt werden, bevor Phase 5 (Bot-Anbindung) auf echte Daten vertraut. |
| **4** ✅ | Track A Surprise Scorer: Z-Score-Berechnung, Schwellenwerte je Impact-Stufe, Low-Impact-Notiz-Logging | **Fertig (03.07.2026), 21 Tests.** End-to-End verdrahtet: Scraper → Mapping → Statistik → Scoring. Finale Schwellenwerte (High z≥1.0, Medium z≥1.5) umgesetzt. sample_count<5-Grenze an zwei Stellen (Reference-Stats UND Scorer) abgesichert. **Projekt-Gesamtstand Phase 1–4: 192 Tests (191 Standard + 1 Live), 0 failed.** |
| **5** ✅ | Track B Surprise Scorer: Keyword-/Entitäts-Liste, Quellen-Glaubwürdigkeits-Gewichtung, Korroborationsfenster (15 Min, mehrere Quellen) | **Fertig (08.07.2026), 241 Tests (49 neu).** `track_b_entities.yaml`/`track_b_keywords.yaml` nach Anhang B.1/B.2, Score-Formel nach B.3 mit Deckelung bei 1.0. Maximum-statt-Summe-Test bestätigt. Korroborationsfenster-Grenzfälle (15:00 vs. 15:01) explizit getestet. Fail-Closed bei severity=0 UND bei fehlendem credibility_tier (Erweiterung über Doku hinaus, sinnvoll). |
| **6** ✅ | Claude API Integration: nur bei Schwellenwert-Überschreitung, deutsche Zusammenfassung + Sentiment + Handlungsempfehlung, Ausgabe `news_signals.json` — Design in Anhang F | **Fertig (08.07.2026), 296 Tests (55 neu).** `surprise_score` wird nachweislich NIE aus der LLM-Antwort gelesen (`test_surprise_score_in_raw_response_is_ignored`). Enum-Validierung, atomares Schreiben (2 Crash-Simulationen: Temp-Write + os.replace), Idempotenz, Circuit Breaker wiederverwendet. Kluge Erweiterung: Netzwerkfehler → retry-fähig, Schema-Ablehnung → gilt als abgerufen (Kosten bereits entstanden). **Alle Tests gegen gemockten Client — echter API-Call mit Live-Key noch offen.** |
| **7** | Anbindung an Alpaca Bot + Binance Bot: Signal-Datei lesen, Risk-Manager-Override-Logik — **Verbindungsschalter-Prüfung (Anhang G) ist fester Bestandteil des Codes von der ersten Zeile an, default aus** | Bots lesen News-Signale und wären technisch bereit zu reagieren, TUN es aber nicht, solange `connected: false` |
| **8** | Dashboard (Streamlit, Port 8505): Live-Feed, Sentiment-Verlauf, Track-A/B-Aufschlüsselung, **Verbindungsschalter-UI mit Bestätigungsdialog (Anhang G.4)**, Test-Suite (pytest, analog 80% Coverage-Ziel) | Vollständiges Projekt inkl. Monitoring, bereit für Beobachtungsphase |

**Zur Klarheit — normale Bau-Reihenfolge, keine Umstellung:** Phase 6 → 7 → 8 werden ganz normal der Reihe nach implementiert wie ursprünglich geplant. Der Verbindungsschalter ist **kein Grund, Phase 7 zu verschieben** — er ist von Anfang an Teil von Phase 7 selbst (siehe Anhang G.2). Erst NACH Fertigstellung aller drei Phasen beginnt die Beobachtungsphase: Schalter bleibt aus, Chris prüft im Dashboard, ob die generierten Signale sinnvoll sind — obwohl der komplette Verbindungscode zu diesem Zeitpunkt schon fertig und getestet im System liegt, nur eben durch den Schalter blockiert.

**Nach Aktivierung des Schalters:** 2-Wochen-Kalibrierungsphase im Echtbetrieb (siehe Abschnitt 5), danach Schwellenwert-Nachjustierung — analog zum Walk-Forward-Validierungsmuster der Trading Bots.



---

## Anhang A: Phase 1 — Quellen-Konfiguration & Datenpipeline-Design

**✅ Umsetzung:** `config/settings_news.yaml`, `core/`, `sources/` — siehe Abschnitt 9 für Details.

### A.1 Konfigurationsstruktur

Analog zu `settings_binance.yaml` bekommt der News Bot eine eigene `settings_news.yaml`. Jede Quelle ist ein Eintrag mit einheitlichem Schema:

```yaml
sources:
  - id: forexfactory_calendar
    name: "ForexFactory Economic Calendar"
    type: rss_xml
    url: "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"
    track: A
    category: macro_calendar
    credibility_tier: null        # Track A braucht keine Glaubwürdigkeits-Gewichtung, nur Z-Score
    asset_scope: both             # betrifft Alpaca (USD-Assets) UND Binance (Makro wirkt auf Krypto mit)
    poll_interval_minutes: 15     # Kalenderdaten ändern sich nicht minütlich
    language: en
    enabled: true

  - id: fed_press_releases
    name: "Federal Reserve Press Releases"
    type: rss
    url: "<federalreserve.gov RSS-Endpoint, bei Implementierung final verifizieren>"
    track: B
    category: central_bank
    credibility_tier: 1.0
    asset_scope: both
    poll_interval_minutes: 2
    language: en
    enabled: true

  - id: ecb_press_releases
    name: "EZB Pressemitteilungen"
    type: rss
    url: "<ecb.europa.eu RSS-Endpoint, bei Implementierung final verifizieren>"
    track: B
    category: central_bank
    credibility_tier: 1.0
    asset_scope: both
    poll_interval_minutes: 2
    language: en
    enabled: true

  - id: trumpstruth
    name: "Trump's Truth (Truth Social Archiv)"
    type: rss
    url: "https://www.trumpstruth.org/feed"
    track: B
    category: politics
    credibility_tier: 1.0         # Primärquelle, keine Sekundärberichterstattung
    asset_scope: both
    poll_interval_minutes: 2      # hohe Frequenz, da potenziell marktbewegend und unvorhersehbar getimt
    language: en
    enabled: true

  - id: yahoo_finance
    name: "Yahoo Finance News"
    type: rss
    url: "https://finance.yahoo.com/news/rssindex"
    track: B
    category: macro_general
    credibility_tier: 0.7
    asset_scope: alpaca
    poll_interval_minutes: 5
    language: en
    enabled: true

  - id: cnbc_top
    name: "CNBC Top News"
    type: rss
    url: "<cnbc.com/rss-feeds/ Top-News-Endpoint, bei Implementierung final verifizieren>"
    track: B
    category: macro_general
    credibility_tier: 0.7
    asset_scope: alpaca
    poll_interval_minutes: 5
    language: en
    enabled: true

  - id: tagesschau
    name: "Tagesschau"
    type: rss
    url: "https://www.tagesschau.de/xml/rss2"
    track: B
    category: macro_general_de
    credibility_tier: 0.7
    asset_scope: both
    poll_interval_minutes: 5
    language: de
    enabled: true

  - id: gdelt_doc
    name: "GDELT Doc 2.0 API"
    type: api_poll
    url: "https://api.gdeltproject.org/api/v2/doc/doc"
    track: B
    category: geopolitical
    credibility_tier: 0.5         # Aggregator über viele Quellen/Sprachen, entsprechend niedriger gewichtet
    asset_scope: both
    poll_interval_minutes: 15     # GDELT selbst aktualisiert nur alle 15 Min
    language: multi
    enabled: true

  - id: cryptopanic
    name: "CryptoPanic News"
    type: rss
    url: "https://cryptopanic.com/news/rss"
    track: B
    category: crypto
    credibility_tier: 0.5         # Aggregator
    asset_scope: binance
    poll_interval_minutes: 3
    language: en
    enabled: true

  - id: cointelegraph
    name: "CoinTelegraph"
    type: rss
    url: "https://cointelegraph.com/rss"
    track: B
    category: crypto
    credibility_tier: 0.7
    asset_scope: binance
    poll_interval_minutes: 3
    language: en
    enabled: true

  - id: coindesk
    name: "CoinDesk"
    type: rss
    url: "<coindesk.com RSS-Endpoint, bei Implementierung final verifizieren>"
    track: B
    category: crypto
    credibility_tier: 0.7
    asset_scope: binance
    poll_interval_minutes: 3
    language: en
    enabled: true

  - id: binance_announcements
    name: "Binance Announcements"
    type: scraper              # kein RSS verfügbar, wird in Phase 2 gebaut
    url: "<Platzhalter, Scraper folgt in Phase 2>"
    track: B
    category: exchange_announcement
    credibility_tier: 1.0      # Primärquelle der Exchange selbst
    asset_scope: binance
    poll_interval_minutes: 5
    language: en
    enabled: false            # wird erst mit Phase 2 aktiviert
```

**Hinweis zu den mit `<...>` markierten URLs:** CNBC, Fed, EZB und CoinDesk ändern ihre RSS-Endpunkt-Pfade gelegentlich, und einige liefern bei automatisiertem Abruf Bot-Schutz-Fehler statt Content. Bei Implementierungsbeginn in Claude Code sollten diese vier Endpunkte einmal live verifiziert werden (einfacher `curl`-Test reicht), bevor sie in die finale Config übernommen werden.

### A.2 Dedup-Logik

Da mehrere Quellen dieselbe Meldung bringen (das ist bei Track B sogar gewollt — Korroboration ist Teil des Scores, siehe Abschnitt 5), braucht es zwei getrennte Mechanismen:

1. **Exakte Duplikate** (dieselbe Quelle liefert denselben Artikel bei wiederholtem Poll): Hash aus `(source_id, article_url)` — bereits gesehene Hashes werden verworfen, bevor sie überhaupt in `raw_news.jsonl` landen.
2. **Cross-Source-Ähnlichkeit** (verschiedene Quellen, gleiches Ereignis): **wird nicht dedupliziert**, sondern bewusst beibehalten — das ist die Datenbasis für den Korroborationsfaktor in Abschnitt 5 (Track B). Ähnlichkeit wird erst im Scorer über einen einfachen Zeitfenster+Keyword-Overlap-Vergleich (15-Minuten-Fenster, siehe Track B) zusammengeführt, nicht schon beim Einlesen.

### A.3 Asset-Relevanz-Filter

Einfacher Keyword-/Ticker-Abgleich gegen die bereits konfigurierten Watchlists der beiden Bots (aus `settings.yaml` / `settings_binance.yaml` auslesen, keine Dopplung der Asset-Liste pflegen):
- Track-A-Items (Kalender) sind immer relevant für `asset_scope: both`, unabhängig vom Wortlaut — sie sind ohnehin vorgefiltert auf Makro-Indikatoren
- Track-B-Items werden gegen die Watchlist-Ticker/-Namen sowie eine kleine Zusatzliste an Makro-Reizwörtern (Zinsen, Inflation, Rezession, Handelskrieg, Sanktionen) gematcht — kein Treffer heißt: Item landet zwar in `raw_news.jsonl` (für Nachvollziehbarkeit), geht aber nicht in den Scorer

### A.4 Rohdaten-Schema (`data/raw_news.jsonl`)

```json
{
  "source_id": "trumpstruth",
  "track": "B",
  "asset_scope": "both",
  "credibility_tier": 1.0,
  "fetched_at": "2026-07-02T14:32:00Z",
  "published_at": "2026-07-02T14:28:00Z",
  "headline": "...",
  "url": "...",
  "language": "en",
  "asset_matches": ["BTC", "SPY"]
}
```
Dieses Schema ist bewusst noch ohne Sentiment/Score-Felder — die kommen erst in Phase 4/5 (Scorer) bzw. Phase 6 (Claude API) dazu, damit die Rohdaten-Ebene unabhängig von Scoring-Logik-Änderungen stabil bleibt.



---

## Anhang B: Track B — Keyword-/Entitätsliste (Schweregrad-Bestimmung)

**🔲 Noch nicht implementiert (Phase 5) — diese Tabellen sind die Grundlage für den nächsten Implementierungsschritt.**

Ersetzt das bisher grobe "Treffer auf Schlüsselwort-/Entitätsliste" aus Abschnitt 5 durch eine konkrete, erweiterbare Struktur. Zwei getrennte Achsen — **wer** sagt etwas und **was** wird gesagt — werden kombiniert zu einem `severity`-Wert (0–1), der zusammen mit `credibility_tier` (Quelle) und Korroborationsfaktor den Gesamtscore ergibt.

### B.1 Entitäten-Liste (wer)

| Entität | Rolle | Gewicht | Betrifft primär |
|---|---|---|---|
| Trump | US-Präsident | 1.0 | both |
| Fed-Chair (Powell) | US-Notenbank | 1.0 | both |
| EZB-Präsidentin | EU-Notenbank | 0.9 | both |
| US-Finanzminister | Treasury | 0.8 | both |
| SEC-Chair | Regulierung | 0.8 | binance |
| BoJ / PBoC / BoE | Große Notenbanken | 0.8 | both |
| OPEC(+) | Ölkartell | 0.7 | alpaca |
| Binance-CEO / Coinbase-CEO | Exchange-Leitung | 0.7 | binance |
| CFTC-Chair | Regulierung | 0.6 | binance |
| Einzelne Senatoren/Abgeordnete | Politik (unspezifisch) | 0.3 | both |

*Erweiterbar — bei Kalibrierung nach 2 Wochen Echtbetrieb ergänzen, falls relevante Akteure fehlen.*

### B.2 Schweregrad-Keywords (was) — vier Tiers

| Tier | Gewicht | Beispiel-Keywords (EN, Groß-/Kleinschreibung ignorieren) | Kategorie |
|---|---|---|---|
| **1 — Existenziell** | 0.9–1.0 | "declares war", "invasion", "coup", "assassination", "halts trading", "emergency meeting", "de-pegs", "bankruptcy", "files for bankruptcy", "default", "exchange hack", "exploit drains", "halts withdrawals" | Krisenereignis, unmittelbare Marktreaktion erwartbar |
| **2 — Stark** | 0.6–0.8 | "surprise rate hike", "surprise rate cut", "tariffs announced", "resigns", "indicted", "indictment", "regulatory crackdown", "delisted", "delisting", "bans crypto", "sanctions imposed", "ETF approved", "ETF rejected" | Klare Handlung, hohe Marktrelevanz |
| **3 — Moderat** | 0.3–0.5 | "considering tariffs", "threatens", "in talks", "warns of", "expected to raise", "proposes", "under review", "investigating" | Ankündigung/Absicht, noch nicht vollzogen |
| **4 — Schwach** | 0.1–0.2 | "could", "may consider", "analysts expect", "sources say", "rumored" | Spekulativ, geringe Eigenständigkeit als Signal |

### B.3 Kombinationslogik

```
entity_weight  = höchstes Gewicht aus B.1, das im Headline-Text vorkommt (0 falls keine Entität erkannt)
keyword_weight = höchstes Tier-Gewicht aus B.2, das im Headline-Text vorkommt (0 falls kein Keyword erkannt)

wenn entity_weight > 0 UND keyword_weight > 0:
    severity = (entity_weight + keyword_weight) / 2
sonst wenn nur einer der beiden > 0:
    severity = der jeweils vorhandene Wert
sonst:
    severity = 0  → Item wird nicht weiter bewertet, landet nur in raw_news.jsonl (siehe Anhang A.4)

score = credibility_tier × severity × korroborationsfaktor   (Formel siehe Abschnitt 5)
```

**Wichtig — bewusst Maximum statt Summe:** Bei mehreren Treffern (z.B. Headline nennt sowohl "Trump" als auch "Fed-Chair") wird das höchste Gewicht genommen, nicht addiert. Sonst würden lange, mehrere Namen aufzählende Schlagzeilen künstlich hochgescort, ohne dass die Nachricht selbst dramatischer wäre.

**Bewusst keine Sentiment-Richtung in dieser Liste:** Ob eine Meldung bullish oder bearish für welches Asset ist, entscheidet erst die Claude API in Phase 6 (Abschnitt 7) — Anhang B liefert nur, *ob* etwas überhaupt eine Bewertung verdient, nicht *wie* sie ausfällt.



---

## Anhang C: Phase 2 — Scraper-Design (ForexFactory + Binance Announcements)

**✅ Umsetzung:** `scraper/` — siehe Abschnitt 9 für Details. Live-Selektoren/Endpunkte noch als Platzhalter, siehe "Offen" in Abschnitt 9.

**Leitprinzip dieses Anhangs: Fail-Closed.** Ein Scraper ist von Natur aus die fragilste Komponente der gesamten Pipeline — er hängt von einer HTML-Struktur ab, die sich ohne Vorwarnung ändern kann. Anders als bei RSS-Feeds (Anhang A), die ein stabiles, versioniertes Format haben, kann ein kaputter Scraper einen falschen oder leeren Wert liefern, der unbemerkt als "riesige Überraschung" in den Signalpfad gelangt. Da die Bots mit echtem Kapital handeln, gilt hier ausnahmslos: **im Zweifel kein Signal senden, statt ein falsches zu senden.**

### C.1 ForexFactory Actual-Werte-Scraper

**Poll-Strategie — event-getriggert statt Dauerpolling:**
Statt kontinuierlich alle 15 Minuten zu pollen, pollt der Scraper gezielt in einem 30-Minuten-Fenster nach der geplanten Event-Zeit (aus dem XML-Feed aus Anhang A bereits bekannt), alle 2 Minuten innerhalb dieses Fensters. Das reduziert die Serverlast auf ForexFactory drastisch (freundlicher gegenüber der Quelle, geringeres Risiko einer IP-Sperre) und liefert den Actual-Wert trotzdem schnell nach Veröffentlichung.

**Rechtlicher Hinweis (ehrlich, nicht beschönigt):** HTML-Scraping von ForexFactory ist gegen deren ToS — das ist in der Retail-Trading-Bot-Community zwar gängige Praxis, aber ein bewusst eingegangenes Risiko, kein rechtlich sauberer Weg. Realistisches Risiko ist primär eine IP-Sperre (kein Abmahnrisiko in nennenswertem Umfang bei diesem Nutzungsvolumen), aber das sollte dir bewusst sein, bevor der Scraper live geht.

**Parsing-Robustheit:**
- Primärer CSS-Selektor + ein Fallback-Selektor für den Actual-Wert
- Schlagen beide fehl → **kein Actual-Wert wird geschrieben**, stattdessen ein `PARSE_FAILURE`-Log-Eintrag mit Rohdaten-Snapshot (siehe C.3)
- Explizite Unterscheidung zwischen zwei Zuständen, die oft verwechselt werden: "Event noch nicht eingetreten" (kein Fehler, normal) vs. "Element nicht gefunden, obwohl Event-Zeit vorbei ist" (echter Parse-Fehler, muss auffallen)

### C.2 Binance Announcements

Statt HTML-Scraping der Announcement-Seite: Binance betreibt einen öffentlichen, wenn auch inoffiziellen JSON-Endpunkt, der von der Community für genau diesen Zweck verwendet wird und deutlich stabiler ist als HTML-Struktur (JSON-Schema ändert sich seltener als Seitenlayout). Poll-Intervall: alle 5 Minuten. Gleiches Fail-Closed-Prinzip: unerwartetes JSON-Schema → Log-Eintrag, kein Signal.

### C.3 Datenqualitäts-Gate (das eigentlich wichtige Stück)

Bevor irgendein gescrapter Wert überhaupt den Z-Score-Scorer (Abschnitt 5) erreicht, durchläuft er eine Validierungsschicht:

```
1. Typ-Check: ist der Wert überhaupt numerisch parsebar?
2. Plausibilitäts-Check: liegt der Wert innerhalb realistischer Grenzen
   für diese Datenreihe? (z.B. NFP-Änderung realistisch zwischen
   -2.000.000 und +2.000.000 — alles außerhalb ist mit an Sicherheit
   grenzender Wahrscheinlichkeit ein Parse-Fehler, keine echte Zahl)
3. Konsistenz-Check: weicht der Wert um mehr als das 10-fache der
   historischen Standardabweichung ab? Falls ja: nicht automatisch
   verwerfen (könnte ein echter Schock sein), aber zusätzlich flaggen
   für manuelle Prüfung, bevor es zum ersten Mal an die Bots geht
4. Nur wenn alle drei Checks bestehen: Wert fließt in Z-Score-Berechnung ein
```
Bei Fehlschlag eines Checks: Event bleibt ohne Signal, wird aber vollständig geloggt (inkl. rohem HTML-Ausschnitt) — das ist die Grundlage für Debugging und für die Nachjustierung der Plausibilitätsgrenzen während der Kalibrierungsphase (Abschnitt 5).

### C.4 Circuit Breaker

Um zu verhindern, dass eine dauerhaft kaputte Quelle (z.B. nach einem ForexFactory-Redesign) unbemerkt tagelang nur `PARSE_FAILURE`-Einträge produziert: nach **5 aufeinanderfolgenden Fehlschlägen** derselben Quelle wird diese automatisch deaktiviert (`enabled: false` in der Config, siehe Anhang A) und im Dashboard (Phase 8) rot markiert. Reaktivierung nur manuell durch Chris, nachdem der Parser angepasst wurde — kein automatisches Wieder-Einschalten, das würde denselben Fehler nur wiederholen.

### C.5 Test-Strategie (entkoppelt Parser-Logik von Live-Verfügbarkeit)

Zwei getrennte Test-Ebenen, damit ein Test-Fehlschlag eindeutig zuordenbar ist:
- **Fixture-basierte Unit-Tests:** mehrere eingefrorene HTML-Snapshots von ForexFactory (versioniert im Repo abgelegt) — testen ausschließlich die Parser-Logik, unabhängig davon, ob die Live-Seite gerade erreichbar ist. Diese Tests laufen in der normalen Test-Suite (analog zu den 465/478 Tests der bestehenden Bots) und dürfen nie gegen die echte Website laufen.
- **Separater Live-Health-Check:** eigenständiger, manuell oder täglich einmal ausgelöster Check gegen die echte Seite, der nur prüft "wird das erwartete HTML-Element noch gefunden" — nicht Teil der regulären CI/Test-Suite, sondern ein Frühwarnsystem, das anschlägt, *bevor* der Circuit Breaker im Live-Betrieb greift.

### C.6 Auswirkung auf die Trading-Bots — Zusammenfassung

Der gesamte Aufwand in C.1–C.5 dient einem einzigen Ziel: **Kein gescraptes Datenproblem darf jemals unvalidiert bis zu Alpaca Bot oder Binance Bot durchdringen.** Die bestehenden Bots haben aktuell keinerlei Mechanismus, ein News-Signal zu hinterfragen — sie würden ein extremes Signal einfach als Realität behandeln (Risk Manager Override, siehe Phase 7). Genau deshalb liegt die gesamte Fehlerbehandlung *vor* der Bot-Schnittstelle und nicht in den Bots selbst — die Bots bleiben unverändert vertrauensselig gegenüber dem, was sie aus `news_signals.json` lesen, und die Verantwortung, dass dort nur geprüfte Werte landen, liegt vollständig beim News Bot.



---

## Anhang D: Phase 3 — 24-Monats-Backfill via `investpy`

**✅ Umsetzung:** `backfill/` — siehe Abschnitt 9 für Details. `investpy` live verifiziert.

**Anderer Risiko-Rahmen als Anhang C:** Der Live-Scraper in Anhang C muss dauerhaft zuverlässig laufen, weil die Bots kontinuierlich davon abhängen — deshalb Fail-Closed, Circuit Breaker, Fixture-Tests. Der Backfill hier ist ein **einmaliger, halb-manueller Lauf**: wenn er beim ersten Versuch nicht klappt, probiert man es erneut oder nutzt kurzzeitig eine gepatchte Version — es lohnt sich nicht, dafür dieselbe Produktions-Infrastruktur zu bauen.

**Tool:** `investpy` (Python, MIT-Lizenz, kostenlos) — Funktion `economic_calendar(from_date, to_date, countries=[...], importances=['high','medium'])`, liefert Actual/Forecast/Previous direkt als DataFrame. Spricht intern denselben öffentlichen Investing.com-Endpunkt an, den auch kommerzielle Scraper nutzen.

**Umsetzung:**
1. Zeitraum: heute minus 24 Monate bis heute
2. Länder: an `asset_scope` aus Anhang A ausgerichtet — USA, Euroraum, UK, Japan, Deutschland (nicht alle 45 von investpy unterstützten Länder, nur die für Alpaca/Binance relevanten)
3. Importance: high + medium (analog zu den Track-A-Schwellenwerten aus Abschnitt 5 — low impact wird ohnehin nicht gescort)
4. Output: Rohdaten als `backfill_raw.csv` ablegen, danach in die Referenzstatistik (Anhang E) transformieren
5. **Falls `investpy` blockiert wird** (Cloudflare/Bot-Schutz — bei Implementierungsbeginn zuerst mit einem kleinen Testzeitraum prüfen, ob es noch funktioniert, da die Library nicht mehr aktiv gepflegt wird): erneuter Versuch nach Wartezeit, oder als Plan B manuell auf den zugrunde liegenden Endpunkt `investing.com/economic-calendar/Service/getCalendarFilteredData` direkt zugreifen (in `investpy`s eigenem Quellcode dokumentiert), oder als letzte Eskalation doch der Apify-Dienst als einmaliger Kauf (~8–16 €)

**Wichtiges technisches Risiko, das Claude Code beachten muss:** Event-Namen sind zwischen Investing.com (Backfill-Quelle) und ForexFactory (Live-Quelle aus Anhang C) nicht identisch formuliert (z.B. "Nonfarm Payrolls" vs. "Non-Farm Employment Change"). Ohne Abgleich würde die Referenzstatistik aus dem Backfill nie zum Live-Scraper-Event passen. Deshalb: eine kleine, manuell gepflegte Mapping-Tabelle (Canonical Event ID → Investing.com-Name + ForexFactory-Name) für die ca. 20–30 wiederkehrenden High/Medium-Impact-Events, die tatsächlich getrackt werden — überschaubarer Aufwand, weil es nur die immer gleichen wiederkehrenden Termine betrifft (NFP, CPI, Fed-Entscheid, EZB-Entscheid etc.), nicht Tausende individuelle Events.

---

## Anhang E: Phase 4 — Track A Scorer (Z-Score-Engine)

**✅ Umsetzung:** `core/track_a_scorer.py`, `backfill/reference_stats.py` — siehe Abschnitt 9 für Details.

### E.1 Referenzstatistik-Struktur

```json
{
  "series_id": "us_nonfarm_payrolls",
  "canonical_name": "US Non-Farm Payrolls",
  "investing_com_name": "Nonfarm Payrolls",
  "forexfactory_name": "Non-Farm Employment Change",
  "unit": "K",
  "mean_delta": 2.3,
  "stddev_delta": 45.7,
  "sample_count": 24,
  "window": "rolling_24_months",
  "last_updated": "2026-07-02T14:00:00Z"
}
```
`delta` = `actual − forecast` je historischem Event dieser Serie. `mean_delta` und `stddev_delta` werden aus dem Backfill (Anhang D) initial berechnet und danach vom Live-Scraper (Anhang C) laufend fortgeschrieben.

### E.2 Z-Score-Berechnung

```
z = |actual − forecast| / stddev_delta
```

**Mindeststichprobengröße — wieder Fail-Closed-Prinzip:** Ist `sample_count < 5` für eine Serie (z.B. ein seltenes Event, das im 24-Monats-Fenster kaum vorkam), wird kein Z-Score berechnet — die Standardabweichung aus zu wenigen Datenpunkten wäre irreführend genau. Stattdessen: Event wird wie ein Low-Impact-Event behandelt (kein LLM-Call, nur Notiz-Logging gemäß Abschnitt 5), bis genug Historie gesammelt ist.

### E.3 Rolling-Window-Pflege

Der Live-Scraper (Anhang C) hängt nach jedem neu erfassten Actual-Wert die Differenz an die jeweilige Serie an und entfernt gleichzeitig Einträge, die älter als 24 Monate sind — die Referenzstatistik bleibt dadurch dauerhaft aktuell, ohne dass der Backfill je wiederholt werden muss.

### E.4 Revisionen (bewusst nicht in der ersten Version)

Wirtschaftsdaten werden gelegentlich nachträglich revidiert (z.B. NFP-Wert wird einen Monat später leicht korrigiert). Für die erste Version zählt **nur der zuerst gemeldete Actual-Wert** für die Scoring-Trigger — Revisionen werden zwar geloggt (Datenqualität, Anhang C.3), lösen aber keinen erneuten Scoring-Vorgang aus. Grund: Revisionen sind selten marktbewegend, weil der Markt zum Revisionszeitpunkt bereits reagiert hat — das als spätere Erweiterung vormerken, falls sich in der Kalibrierungsphase (Abschnitt 5) zeigt, dass es doch relevant ist.

### E.5 Output

Der berechnete Z-Score fließt direkt in die Schwellenwert-Logik aus Abschnitt 5 (High Impact z≥1.0, Medium z≥1.5, Low Impact → Notiz). Bei Trigger geht das Event weiter an Phase 6 (Claude API) für die deutsche Zusammenfassung + Handlungsempfehlung.

---

## Anhang F: Phase 6 — Claude API Integration & `news_signals.json`

**🔲 Noch nicht implementiert (nächster Schritt).**

**Leitprinzip:** Ab hier fließt zum ersten Mal LLM-Output in Richtung der Trading Bots. Die bisherigen Fail-Closed-Prinzipien (Anhang C.3, E.2) galten für strukturierte, deterministische Daten (Zahlen, Scores). Ein LLM-Output ist von Natur aus weniger deterministisch — deshalb gilt hier eine zusätzliche Regel: **Freitext des LLMs darf niemals direkt eine Bot-Aktion auslösen.** Alles, was Phase 7 (Risk Manager Override) tatsächlich ausführt, muss aus einem kontrollierten, endlichen Vokabular kommen — nicht aus geparstem Freitext.

### F.1 Trigger & Aufruf

Der Claude-API-Call erfolgt ausschließlich bei bereits erfolgtem Trigger aus Track A (Abschnitt 5, Z-Score-Schwellenwert überschritten) oder Track B (Score ≥ 0.6, Anhang B.3). Surprise-Score/Z-Score selbst werden **nicht** vom LLM erzeugt — die kommen unverändert aus dem regelbasierten Scorer. Das LLM übernimmt ausschließlich Interpretation und Sprache, nicht die Bewertung "wie überraschend ist das".

### F.2 Kontrollierte Handlungsempfehlung — Enum statt Freitext

Das LLM wird per System-Prompt gezwungen, **zwei getrennte Felder** zu liefern:

```json
{
  "empfehlung_action": "no_action",
  "empfehlung_text_de": "Fed überrascht mit Zinssenkung um 50bp statt erwarteter 25bp. Klar bullish für Aktien, bearish für USD."
}
```

- **`empfehlung_action`**: MUSS einer von einem festen Enum sein, z.B. `no_action`, `tighten_stops`, `widen_stops`, `reduce_exposure`, `pause_new_entries`, `flag_for_manual_review`. Nur dieses Feld darf Phase 7 später programmatisch auswerten.
- **`empfehlung_text_de`**: freier deutscher Text, ausschließlich für Dashboard-Anzeige (Phase 8) und menschliche Nachvollziehbarkeit — wird **niemals** geparst oder für Entscheidungen ausgewertet.

**Validierung nach dem API-Call:** Antwort wird gegen ein striktes JSON-Schema geprüft (inkl. Enum-Wertebereich für `empfehlung_action`). Passt die Antwort nicht (falsches Format, unbekannter Enum-Wert, fehlendes Feld) → **kein Signal wird geschrieben**, Fail-Closed greift genauso wie bei den Scrapern.

### F.3 Prompt-Design (Skizze)

System-Prompt fordert explizit: nur valides JSON, keine Erklärungen davor/danach, `empfehlung_action` nur aus der vorgegebenen Enum-Liste, `sentiment` pro betroffenem Asset (nicht pauschal), deutsche Sprache für alle Text-Felder. Der User-Turn enthält die bereits berechneten strukturierten Fakten (Headline, Entity/Keyword-Treffer aus Track B bzw. Actual/Forecast/Z-Score aus Track A) — das LLM bekommt die Bewertung vorgekaut, es soll sie nur noch einordnen und formulieren, nicht selbst nochmal einschätzen, wie überraschend etwas ist.

### F.4 Fail-Closed für den API-Call

- Timeout, Netzwerkfehler, Rate-Limit, ungültige JSON-Antwort → kein Signal, strukturiertes Log, Retry mit Backoff (max. 3 Versuche)
- Nach 3 gescheiterten Versuchen: Event wird als "Signal-Generierung fehlgeschlagen" geloggt, das Event selbst bleibt aber im Audit-Trail (aus `raw_news.jsonl` bzw. `calendar_events.jsonl`) nachvollziehbar — nur das Signal an die Bots fehlt, nicht die Spur, dass es passiert ist
- Circuit Breaker aus Phase 1 (`core/circuit_breaker.py`) wiederverwenden: wiederholtes Scheitern der Claude API insgesamt (nicht nur einzelne Events) sollte den Phase-6-Schritt vorübergehend pausieren, nicht endlos weiterversuchen

### F.5 Idempotenz

Jedes Event bekommt eine stabile ID (Hash aus Quelle+Headline+Zeitfenster, analog zur Dedup-Logik aus Anhang A.2). Vor jedem API-Call: Prüfung, ob für diese ID bereits ein Signal existiert — verhindert doppelte Kosten bei Neuverarbeitung nach einem Absturz/Neustart.

### F.6 Atomares Schreiben von `news_signals.json`

Die Bots lesen diese Datei laufend (Phase 7). Ein Schreibvorgang, der mittendrin unterbrochen wird (Absturz, Stromausfall), darf keine kaputte/halb geschriebene Datei hinterlassen, die ein lesender Bot-Prozess crashen lässt. Deshalb: immer in eine temporäre Datei schreiben, dann atomar umbenennen (`os.replace`) — Standardmuster, aber hier besonders wichtig, weil zwei unabhängige Bot-Prozesse gleichzeitig lesen könnten.

### F.7 Kostensteuerung

- **Modellwahl (final, 08.07.2026): `claude-haiku-4-5-20251001`** (Claude Haiku 4.5) — reicht für diese strukturierte Zusammenfassungs-/Klassifikationsaufgabe, kein Grund für ein größeres Modell bei einer vorgekauten, klar umrissenen Aufgabe. Preis: 1 $/5 $ pro Mio. Input-/Output-Token. Bei realistisch 5–15 Events/Tag (Abschnitt 4): geschätzt **deutlich unter 1 €/Monat** — sogar unter der bereits vorsichtigen 5–15-€-Schätzung aus Abschnitt 4
- Retry-Budget begrenzt (F.4) verhindert Kostenexplosion bei einer instabilen Verbindung
- Idempotenz (F.5) verhindert Doppelverarbeitung nach Neustarts

---

## Anhang G: Verbindungsschalter (Global) — Entkopplung von Beobachtung und Aktion

**🔲 Noch nicht implementiert — Kernanforderung für Phase 7, entstanden aus Chris' Vorschlag am 08.07.2026.**

**Grundidee:** Phase 6 (Claude API, Signal-Generierung) und Phase 8 (Dashboard) laufen vollständig, sobald implementiert — News werden verarbeitet, Signale erzeugt, im Dashboard sichtbar. **Aber kein Signal darf eine tatsächliche Bot-Aktion auslösen, bis Chris das bewusst freigeschaltet hat.** Das erlaubt eine Testphase (News beobachten, Signalqualität prüfen, Handlungsempfehlungen auf Plausibilität checken), bevor überhaupt ein Draht zu den Bots mit echtem Kapital besteht.

### G.1 Kontroll-Datei

`news-bot/control/connection_switch.json`, global (ein Schalter für beide Bots — die `asset_scope`-Zuordnung aus Anhang A.1 sorgt bereits dafür, dass jedes Signal nur beim relevanten Bot ankommt):

```json
{
  "connected": false,
  "last_changed_at": "2026-07-08T10:00:00Z",
  "last_changed_by": "chris_manual",
  "reason": "Initial state — News Bot in Beobachtungsphase"
}
```

### G.2 Wo geprüft wird

Beide Bots (Alpaca + Binance) prüfen `connected` **vor jeder** Risk-Manager-Override-Aktion, die aus `news_signals.json` (Anhang F) abgeleitet wäre — nicht einmal beim Start, sondern bei jedem einzelnen Override-Versuch neu, damit ein Umlegen des Schalters während des Laufens sofort wirkt (kein Neustart der Bots nötig).

### G.3 Fail-Closed bei Unklarheit

Fehlt die Kontroll-Datei, ist sie beschädigt oder nicht lesbar → **`connected` wird als `false` behandelt**, nie als `true`. Der sichere Zustand gewinnt bei jeder Unklarheit — exakt dasselbe Prinzip wie beim Datenqualitäts-Gate (Anhang C.3) und der LLM-Antwort-Validierung (Anhang F.2), nur eine Ebene höher.

### G.4 Umschalten über das Dashboard (Phase 8)

Der Schalter wird über einen Dashboard-Button umgelegt, nicht durch manuelles Editieren der JSON-Datei im Alltag (das bleibt als Fallback möglich). Der Button verlangt eine explizite Bestätigung ("Verbindung zu den Trading Bots wirklich herstellen?") — kein einzelner Klick darf versehentlich reale Kapitalentscheidungen freischalten.

### G.5 Audit-Log

Jede Umschaltung (in beide Richtungen) wird in `news-bot/control/connection_switch_log.jsonl` protokolliert (Zeitpunkt, alter/neuer Zustand, Auslöser). Das ist die Nachvollziehbarkeit, falls im Nachhinein geklärt werden muss, seit wann der News Bot tatsächlich Einfluss auf reale Trades hatte.

### G.6 Auswirkung auf die Umsetzungsreihenfolge

**Keine Umstellung der Bau-Reihenfolge** — Phase 6 → 7 → 8 werden ganz normal der Reihe nach implementiert. Der Schalter ändert nicht, *wann* Phase 7 gebaut wird, sondern *was* Phase 7 von Anfang an können muss: die Schalter-Prüfung aus G.2 ist fester Bestandteil des ersten Entwurfs, nicht ein späteres Add-on. Die Beobachtungsphase (Chris prüft Signalqualität im Dashboard, bevor er den Schalter umlegt) beginnt erst, nachdem alle drei Phasen fertig und getestet sind — der Verbindungscode liegt dann bereits vollständig im System, ist aber durch den auf `false` stehenden Schalter inaktiv.







## 9. Implementierungsstatus (aktualisiert 08.07.2026)

### Zusammenfassung

**Test-Count: 295 passed + 1 live passed = 296, 0 failed**
Projektpfad: `G:\TV-Test\Projekt 2 AI trading Bot\news-bot\` (analog zu `regime-trader` / `regime-trader-binance`)
Code-Struktur wie geplant: `core/`, `sources/`, `scraper/`, `backfill/`, `monitoring/` (noch leer, Phase 8), `tests/` (inkl. `tests/fixtures/`)

| Phase | Tests (neu) | Tests (kumuliert) |
|---|---|---|
| Phase 1 (Datenpipeline) | 87 | 87 |
| Phase 2 (Scraper) | 51 | 138 |
| Phase 3 (Backfill) | 33 (+1 live) | 171 (+1 live) |
| Phase 4 (Z-Score-Engine) | 21 | 192 (191 Standard + 1 live) |
| Phase 5 (Track B Scorer) | 49 | 241 (240 Standard + 1 live) |
| Phase 6 (Claude API) | 55 | 296 (295 Standard + 1 live) |

Live-Check bestätigt: `investpy` funktioniert (Stand 08.07.2026) noch live gegen Investing.com — mit echtem 7-Tage-Testabruf verifiziert (56 Events, USA, high+medium impact), bevor der volle Backfill-Code geschrieben wurde.

### Was funktioniert

**Phase 1 — Datenpipeline (`core/`, `sources/`)**
- `config/settings_news.yaml` mit allen 12 Quellen aus Anhang A.1
- Drei Poller-Typen: `rss` (feedparser+requests), `rss_xml` (ForexFactory-Kalender, eigener Parser via `defusedxml` gegen XXE), `api_poll` (GDELT JSON)
- Dedup (exakte Duplikate via Hash; Cross-Source bewusst NICHT dedupliziert — Korroborationsbasis für Track B)
- Asset-Relevanz-Filter liest Watchlists live aus den bestehenden Bot-Configs (keine doppelte Asset-Liste)
- Circuit Breaker (generisch in `core/circuit_breaker.py`, wiederverwendet von Scraper in Phase 2): 5 aufeinanderfolgende Fehler → deaktiviert, kein Auto-Reenable
- `data/raw_news.jsonl` (Anhang A.4) + separates `data/calendar_events.jsonl` für Track-A-Strukturdaten
- Strukturiertes JSON-Logging mit Rotating Files, kein `except: pass`
- Windows/CWD-Fix: alle Pfade relativ zu `__file__`/Projekt-Root, nicht zum Arbeitsverzeichnis (Regressionstests vorhanden, analog zum `load_dotenv`-Bug aus der Binance-Bot-Historie)

**Phase 2 — Scraper (`scraper/`)**
- Datenqualitäts-Gate (Anhang C.3): Typ-Check, Plausibilitäts-Grenzen (NFP-Beispiel ±2 Mio hinterlegt), Konsistenz-Check (>10× Std.Abw. → flaggt, verwirft nicht)
- ForexFactory-Scraper: primärer + Fallback-CSS-Selektor, unterscheidet "noch nicht veröffentlicht" von "Element nach Event-Zeit nicht gefunden" (Parse-Fehler) — 6 Fixture-HTML-Snapshots
- XXE-Härtung getestet (böswilliger `<!ENTITY xxe SYSTEM ...>`-Payload wird von `defusedxml` blockiert und sauber als Fehler durchgereicht)
- Event-getriggertes Poll-Fenster (30 Min, alle 2 Min) als reine, unabhängig testbare Logik
- Binance-Announcements-Scraper: JSON-Endpunkt, Schema-Änderung löst Fehler aus statt stillem leerem Ergebnis
- Getrennte Test-Ebenen (Anhang C.5): alle Fixture-Tests haben "never makes a real network call"-Guard; `scraper/live_health_check.py` liegt bewusst außerhalb von `tests/`, wird von pytest nicht eingesammelt

**Phase 3 — Backfill (`backfill/`)**
- `investpy`-Zugriff mit kleinem Testfenster zuerst verifiziert (siehe oben), erst danach der volle Backfill-Code
- Event-Name-Mismatch-Problem gelöst: `event_canonicalizer.py` normalisiert Monats-Suffixe, `config/event_mapping.yaml` mit 25 Event-Mappings (USA/Euroraum/Deutschland/UK/Japan), `event_mapper.py` löst "Nonfarm Payrolls" (Investing.com) und "Non-Farm Employment Change" (ForexFactory) auf dieselbe `canonical_id` auf — mit explizitem Test
- Rollierende Referenzstatistik-Engine (`reference_stats.py`): 24-Monats-Fenster mit automatischem Pruning, persistiert als `data/reference_stats.json`
- `sample_count<5`-Grenze bereits hier mit Off-by-One-Test abgesichert
- Gechunkter Backfill (90-Tage-Fenster statt einem 24-Monats-Call): ein kaputter Chunk verliert nicht die anderen

**Phase 4 — Z-Score-Engine (`core/track_a_scorer.py`, `core/track_a_pipeline.py`)**
- Exakte Schwellenwerte aus Abschnitt 5 (High z≥1.0, Medium z≥1.5, Low nie), Grenzfall-Tests exakt an der Schwelle
- `sample_count<5`-Fallback end-to-end verdrahtet (4 → Rückfall auf Low-Impact-Verhalten, 5 → normal gescort)
- `track_a_pipeline.py` verbindet Phase 2→3→4: gescrapter Actual-Wert → Event-Mapping → Referenzstatistik-Update → Z-Score-Scoring → Low-Impact-Notiz-Log
- Wichtigster Test: `test_unvalidated_actual_value_never_reaches_scorer_or_stats` — beweist, dass ein Wert, der das Datenqualitäts-Gate nicht besteht, niemals in Scoring, Referenzstatistik oder Notiz-Log landet

**Phase 5 — Track B Scorer (`core/track_b_scorer.py`, `core/corroboration.py`)**
- `config/track_b_entities.yaml` (10 Entitäten, Anhang B.1) + `config/track_b_keywords.yaml` (4 Tiers, Anhang B.2)
- Entity-/Keyword-Matching mit Wortgrenzen, Severity-Berechnung exakt nach B.3, Score-Formel mit Deckelung bei 1.0, Trigger ≥0.6
- Maximum-statt-Summe explizit bewiesen: `test_multiple_entity_hits_do_not_score_higher_than_a_single_hit`
- Korroborationsfenster-Grenzfälle exakt getestet (15:00 zählt, 15:01 nicht mehr)
- Fail-Closed bei severity=0 UND bei fehlendem `credibility_tier` (Erweiterung über Anhang B hinaus, gleicher Geist)
- `core/track_b_pipeline.py` verdrahtet `raw_news.jsonl` → Scoring-Ergebnis end-to-end, Audit-Log in `core/track_b_log.py`

**Phase 6 — Claude API Integration (`core/claude_signal_generator.py`, `core/news_signals_writer.py`)**
- `NewsSignal.from_llm_response()` liest `surprise_score` NIE aus der Claude-Antwort — kommt ausschließlich vom Aufrufer (Track-A/B-Scoring), auch bei Halluzination ohne Wirkung (`test_surprise_score_in_raw_response_is_ignored`)
- `empfehlung_action` strikt als Enum validiert, Freitext-Antworten werden abgelehnt (`test_free_text_action_is_rejected`, inkl. Groß-/Kleinschreibung, leere Strings, `null`)
- Atomares Schreiben von `news_signals.json` mit zwei Crash-Simulationen abgesichert (Absturz beim Temp-Write, Absturz exakt bei `os.replace()`) — Datei bleibt in beiden Fällen valide
- Idempotenz bewiesen: gleiches Event zweimal → nur ein API-Call (`test_same_event_processed_twice_calls_claude_only_once`)
- Unterscheidung Netzwerkfehler (Event bleibt retry-fähig) vs. Schema-Ablehnung (Event gilt als abgerufen, Kosten bereits entstanden) — Erweiterung über Anhang F hinaus, sinnvoll
- Circuit Breaker wiederverwendet (Quelle `claude_api`), 3 Retries mit Backoff 1s/2s/4s
- Alle Tests gegen gemockten SDK-Client (kein API-Key in dieser Session) — echter Live-Test gegen die Anthropic API steht noch aus

### Offen / bewusst verschoben

- **Vier RSS-Endpunkte** (Fed, EZB, CNBC, CoinDesk) sind plausible Platzhalter in `settings_news.yaml`, mit `TODO`-Kommentar markiert — Live-Verifizierung laut Dokument selbst ein einmaliger manueller Schritt bei Implementierungsbeginn
- **ForexFactory-CSS-Selektoren und Binance-JSON-Endpunkt** (Anhang C) sind plausible Platzhalter — kein Internetzugriff auf forexfactory.com/binance.com in dieser Session zur Live-Verifizierung; `scraper/live_health_check.py` deckt das ab, sobald verfügbar
- **ForexFactory-Namen in `config/event_mapping.yaml`** ebenfalls Platzhalter, brauchen Live-Gegenprüfung (Investing.com-Namen wurden dagegen live gegen den echten investpy-Endpunkt verifiziert)
- **Claude API (Phase 6)** — bisher nur gegen gemockten Client getestet, kein echter Live-Call mit echtem `ANTHROPIC_API_KEY` verifiziert
- **Phase 7** (Anbindung an Alpaca Bot + Binance Bot, Risk-Manager-Override) — noch nicht implementiert
- **Phase 8** (Dashboard Port 8505) — `monitoring/` Ordner existiert, noch leer

### Nächste Schritte

1. Live-Verifizierung der vier TODO-RSS-Endpunkte + ForexFactory-Selektoren + Binance-JSON-Endpunkt (`scraper/live_health_check.py` ausführen)
2. Vollen 24-Monats-Backfill starten: `py backfill/run_backfill.py --full` (Testfenster läuft davor automatisch mit)
3. Phase 5 (Track B Scorer) nach Anhang B umsetzen
4. Phase 6 (Claude API) — Anthropic-Key in `.env` hinterlegen, `credentials_news.yaml.example`-Pendant anlegen falls gewünscht
5. Phase 7+8 wie in Abschnitt 7 beschrieben
