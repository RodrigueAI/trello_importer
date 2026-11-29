# Trello Importer

Ein schlankes Python-CLI-Tool zum automatisierten Importieren von Karten, Labels und Checklisten (Checkpoints & Definition of Done) aus einer strukturierten JSON-Datei in ein Trello-Board.

## Features

- **JSON-Validierung:** Prüft vor dem Import das Dateischema (`schema_version: "1.0"`), Pflichtfelder, Prioritäten und auf doppelte IDs.
- **Idempotenz (Duplikatschutz):** Jede importierte Karte erhält eine `Import-ID: <id>` in der Beschreibung. Bereits auf dem Board vorhandene Karten werden beim erneuten Ausführen automatisch übersprungen (`SKIP existing`).
- **Case-insensitives Mapping:** Ordnet Listen (`list`) und Labels (`labels`) anhand ihres Namens unabhängig von Groß-/Kleinschreibung zu.
- **Checklisten-Support:** Erstellt automatisch Checklisten für beliebig viele `checkpoints` sowie eine separate Checkliste für die `definition_of_done`.
- **Dry-Run-Modus (`--dry-run`):** Prüft JSON-Datei, Board-Zugang, Listen und Labels gegen die Trello-API, ohne Änderungen am Board vorzunehmen.
- **Robuste API-Kommunikation:** Automatische Wiederholungsversuche (Exponential Backoff) bei Netzwerkfehlern, Rate-Limits (`HTTP 429`) oder Serverfehlern (`HTTP 5xx`).

---

## Voraussetzungen & Installation

- **Python 3.9+**

Abhängigkeiten installieren:

```bash
pip install -r requirements.txt
```

---

## Konfiguration

1. Kopiere die Beispielkonfiguration `.env.example` zu `.env`:

   ```bash
   cp .env.example .env
   ```

2. Trage deine Trello-Zugangsdaten in die `.env`-Datei ein:

   ```dotenv
   TRELLO_API_KEY=dein_api_key
   TRELLO_TOKEN=dein_trello_token
   TRELLO_BOARD_ID=deine_board_id
   ```

### Wo finde ich API-Key, Token und Board-ID?

- **API-Key & Token:** Im [Trello Power-Up Admin Portal](https://trello.com/power-ups/admin) ein Power-Up/Integration anlegen, dort den **API-Key** kopieren und über den Link neben dem API-Key manuell ein **Token** generieren.
- **Board-ID:** Öffne dein Trello-Board im Browser. Die URL sieht z. B. so aus:
  `https://trello.com/b/AbCdEf12/mein-projekt` → Die Board-ID ist `AbCdEf12`.

---

## Verwendung

### Standard-Import

```bash
python3 trello_import.py json/example.json
```

### Dry-Run (Testlauf ohne Änderungen in Trello)

```bash
python3 trello_import.py json/example.json --dry-run
```

### Weitere CLI-Optionen

```text
usage: trello_import.py [-h] [--board-id BOARD_ID] [--dry-run] [--env ENV] json_file

Positionale Argumente:
  json_file            Pfad zur JSON-Datei mit den zu importierenden Karten

Optionale Argumente:
  --board-id BOARD_ID  Trello Board-ID (überschreibt TRELLO_BOARD_ID aus der .env)
  --dry-run            Validiert Daten und Board-Zuordnung, ohne Karten zu erstellen
  --env ENV            Pfad zur .env-Datei (Standard: .env)
```

---

## JSON-Format

Die Eingabedatei muss `schema_version: "1.0"` und ein nicht-leeres Array `cards` enthalten.

### Felder einer Karte

| Feld | Typ | Pflicht | Beschreibung |
| :--- | :--- | :---: | :--- |
| `id` | `string` | Ja | Eindeutige ID der Karte (wird als `Import-ID` zur Duplikaterkennung genutzt) |
| `title` | `string` | Ja | Titel der Trello-Karte |
| `description` | `string` | Ja | Beschreibungstext der Karte |
| `list` | `string` | Ja | Name der Zielliste auf dem Trello-Board (Groß-/Kleinschreibung egal) |
| `priority` | `string` | Nein | `niedrig`, `mittel` (Standard), `hoch` oder `kritisch` |
| `labels` | `string[]` | Nein | Liste von Label-Namen, die auf dem Board existieren |
| `checkpoints` | `object[]` | Nein | Liste von Checklisten mit je `name` (`string`) und `items` (`string[]`) |
| `definition_of_done` | `string[]` | Nein | Einträge für die „Definition of Done"-Checkliste |

### Beispiel (`json/example.json`)

```json
{
  "schema_version": "1.0",
  "cards": [
    {
      "id": "PN-20261127-001",
      "title": "Portalfunktionen NAVI / CARE bewerten",
      "description": "Produktzuordnung und Mehrwert der vorgeschlagenen Funktionen prüfen.",
      "priority": "mittel",
      "list": "Offen",
      "labels": [
        "🔎 Prüfung erforderlich",
        "💡 Ideen & Strategie",
        "💻 Entwicklung & Technik"
      ],
      "checkpoints": [
        {
          "name": "Checkpoint 1 – Produktzuordnung",
          "items": [
            "Funktionen NAVI oder CARE zuordnen",
            "Mögliche Schnittstellen identifizieren"
          ]
        },
        {
          "name": "Checkpoint 2 – Nutzen bewerten",
          "items": [
            "Mehrwert für Nutzer prüfen",
            "Entwicklungsaufwand einschätzen"
          ]
        }
      ],
      "definition_of_done": [
        "Produktzuordnung abgeschlossen",
        "Nutzen bewertet",
        "Nächste Schritte dokumentiert"
      ]
    }
  ]
}
```
