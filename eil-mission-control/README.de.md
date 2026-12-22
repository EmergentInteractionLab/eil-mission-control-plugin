# eil-mission-control

Claude-Code-Plugin: ein Client für die HTTP-API des Mission-Control-
Orchestrators. Missionen, Züge und Sweeps starten, Läufe abfragen, Befunde und
ihre Begründung lesen und die menschliche Entscheidung festhalten. Der
Orchestrator-Server läuft getrennt; dieses Plugin spricht nur per HTTP mit ihm.

English version: [README.md](README.md).

## Installation

In Claude Code: `/plugin install eil-mission-control --marketplace EmergentInteractionLab/eil-mission-control-plugin`

Ältere Claude-Code-Versionen (vor 2.1.275):

```
/plugin marketplace add EmergentInteractionLab/eil-mission-control-plugin
/plugin install eil-mission-control@eil-mission-control-marketplace
```

## Einrichtung

Beim Aktivieren fragt das Plugin zwei Werte ab.

- api_url: Basisadresse des Servers, Standard `http://127.0.0.1:8080`. Nur
  http- und https-Adressen werden angenommen.
- api_key: wird als `Authorization: Bearer <key>` gesendet. Als sensibel
  markiert, daher im System-Schlüsselbund gespeichert. Leer lassen, wenn der
  Server keinen Schlüssel braucht.

Der MCP-Server liest sie aus den Umgebungsvariablen
`CLAUDE_PLUGIN_OPTION_API_URL` und `CLAUDE_PLUGIN_OPTION_API_KEY`, die Claude
Code aus diesen Optionen setzt. Ersatzweise gelten `MISSION_CONTROL_URL` und
`MISSION_CONTROL_KEY`. Der Schlüssel erscheint nie in Ausgaben oder
Fehlertexten.

## Werkzeuge

| Werkzeug | Endpunkt |
| --- | --- |
| mission_run | POST /mission/run |
| train_run | POST /mission/train/{name} |
| sweep_run | POST /mission/sweep |
| run_status | GET /mission/runs/{id} |
| runs_list | GET /mission/runs |
| trains_list | GET /mission/trains |
| run_findings | GET /mission/findings |
| run_why | GET /mission/runs/{id}/why |
| run_review | POST /mission/runs/{id}/review |
| run_decision | POST /mission/runs/{id}/decision |
| run_export | GET /mission/runs/{id}/export/{fmt} |

Läufe sind asynchron: Ein Startaufruf liefert eine Lauf-ID, danach run_status
mit Pausen abfragen. run_decision hält Freigabe oder Ablehnung fest und darf
erst aufgerufen werden, nachdem der Mensch sie ausdrücklich bestätigt hat.
Der Aufruf trägt dann `confirmed_by_user: true`, ohne diese Angabe lehnt das
Werkzeug ab.

## Kommandozeile

```
scripts/mission-control list-trains
scripts/mission-control run "zu prüfender Text" [--train NAME]
scripts/mission-control status RUN_ID
```

## Datenschutz

Das Plugin schickt Anfragen nur an die eingestellte Mission-Control-Adresse
(Standard: ein Server auf demselben Rechner, `127.0.0.1:8080`). Darin stehen die
Aufgabentexte, Prüfobjekte und Entscheidungen, die du aus Claude Code startest.
Das Plugin speichert nichts, sammelt keine Telemetrie und spricht keinen anderen
Host an. Es folgt keinen HTTP-Weiterleitungen und schickt den Schlüssel nie
unverschlüsselt per http an einen fremden Host. Der Schlüssel liegt im
Schlüsselbund des Systems und erscheint nie in Werkzeugausgaben oder
Fehlertexten. Was der Orchestrator mit einer Aufgabe macht, zum Beispiel welchen
Modell-Endpunkt er nutzt, wird auf diesem Server eingestellt.

## Tests

```
cd eil-mission-control && python3 -m pytest tests -q
```

Die Tests laufen gegen einen lokalen Fake-HTTP-Server. Python 3, nur
Standardbibliothek.

Lizenz: MIT.
