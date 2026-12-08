<p align="center"><img src="../docs/invoiceless.png" alt="InvoiceLess" width="250" height="250"></p>

<h1 align="center">InvoiceLess</h1>

<p align="center"><a href="../README.md">English</a> · <b>Deutsch</b></p>

<p align="right">
<a href="https://github.com/Ollornog/InvoiceLess/actions/workflows/ci.yml"><img src="https://github.com/Ollornog/InvoiceLess/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
<a href="../LICENSE"><img src="https://img.shields.io/badge/License-MIT-informational.svg" alt="Lizenz: MIT"></a>
<img src="https://img.shields.io/badge/python-3.13%2B-blue.svg" alt="Python 3.13+">
</p>

Buchungen aus Kontoauszügen gegen offene Rechnungen in
[Paperless-ngx](https://docs.paperless-ngx.com/) abgleichen, die Zuordnung bestätigen und das Ergebnis
von InvoiceLess nach Paperless zurückschreiben lassen. Buchungen ohne passendes Dokument landen auf
einer Liste „Beleg fehlt“.

> **In Arbeit (0.x).** Es gibt noch kein Release. Zuerst kommen Datenmodell, Paperless-Anbindung,
> CAMT.053-Leser und Abgleich; Oberfläche und PDF-Profile der Banken folgen. Siehe
> [Backlog](../backlog/README.md).

## Was es tut

- **Liest Kontoauszüge**: CAMT.053-Dateien (ISO 20022) und später PDF-Auszüge von Banken (ein Profil
  je Bank-Layout) sowie CSV-Exporte. Ein Auszug wird nur übernommen, wenn die Salden stimmen:
  Anfangssaldo plus alle Buchungen muss den Endsaldo ergeben.
- **Schlägt je Buchung Rechnungen vor**, jeweils mit Punktwert und Begründung: Betrag,
  Rechnungsnummer im Verwendungszweck, IBAN der Gegenseite, Name der Gegenseite (unscharf) und ein
  Datumsfenster. Eine Zahlung kann mehrere Rechnungen begleichen (Sammelüberweisung).
- **Schreibt nichts ohne Bestätigung.** Eine bestätigte Zuordnung setzt in Paperless ein Datumsfeld
  „bezahlt am“, tauscht den Status-Tag (etwa *offen* gegen *bezahlt*) und verknüpft die Rechnung mit
  dem Auszug-Dokument. Feld- und Tag-Namen werden je Installation eingestellt, nichts ist fest verdrahtet.
- **Sammelt fehlende Belege**: Buchungen ohne Dokument werden zur Liste zum Exportieren oder Drucken
  und gelten als erledigt, sobald ein Beleg kommt.

Paperless bleibt der Belegspeicher. InvoiceLess ist ein eigener Dienst daneben, gedacht für den
Betrieb hinter einem Forward-Auth-Gateway, und spricht die REST-API von Paperless mit einem API-Token.

## Wie es funktioniert

1. Ein Auszug kommt herein (Datei-Upload oder ein Auszug, der schon als Dokument in Paperless liegt).
2. Ein Leser macht daraus Buchungen und prüft die Salden. Stimmen sie nicht, wird nichts importiert
   und der Grund angezeigt.
3. Offene Rechnungen werden aus Paperless gelesen (Dokumenttypen und Felder aus der Konfiguration).
4. Der Abgleich bewertet je Buchung passende Rechnungen und begründet jeden Punktwert.
5. Ein Mensch bestätigt, lehnt ab oder teilt auf. Nur eine Bestätigung schreibt nach Paperless.

## Einrichtung

In Arbeit (0.x): die Oberfläche lässt sich mit einem Demo-Auszug durchklicken; Bank-PDFs folgen.

1. [examples/invoiceless.toml](../examples/invoiceless.toml) kopieren und die Paperless-Namen der Installation eintragen:

| Zweck | Paperless-Objekt | Beispielname |
|---|---|---|
| abzugleichende Rechnungen | Dokumenttyp(en) | `Invoice` |
| Betrag, Rechnungsnummer, IBAN | Benutzerdefinierte Felder (Geldbetrag, Text, Text) | `Amount`, `Invoice number`, `IBAN` |
| bezahlt am | Benutzerdefiniertes Feld (Datum) | `Paid on` |
| Verknüpfung zum Auszug | Benutzerdefiniertes Feld (Dokumentverknüpfung) | `Related documents` |
| Status | Tags | `open`, `paid` |

2. Umgebung setzen und starten:

```bash
export PAPERLESS_URL=http://paperless:8000 PAPERLESS_TOKEN=...   # Token nie in einer Datei des Repositorys
invoiceless check-config --config invoiceless.toml               # löst jeden Namen gegen Paperless auf
invoiceless serve --config invoiceless.toml --host 0.0.0.0 --port 8400
```

| Variable | Bedeutung | Vorgabe |
|---|---|---|
| `INVOICELESS_CONFIG` | Pfad der TOML-Datei | `./invoiceless.toml` |
| `PAPERLESS_URL`, `PAPERLESS_TOKEN` | Paperless-API und ihr Token | – |
| `PAPERLESS_PUBLIC_URL` | Paperless, wie der Browser es erreicht, für Links auf Dokumente | keine Links |
| `INVOICELESS_DATABASE` | SQLite-Datei | `invoiceless.sqlite3` neben der Konfiguration |
| `INVOICELESS_BASE_PATH` | Unterpfad hinter einem Reverse-Proxy, z. B. `/invoiceless` | an `/` |
| `INVOICELESS_DRY_RUN` | `true`: Bestätigungen bleiben hier, „Paperless-Schreiben“ zeigt, was gesetzt würde | `true` |
| `INVOICELESS_DEMO` | synthetischen Demo-Auszug anbieten | `false` |
| `INVOICELESS_REQUIRE_USER` | Anfragen ohne Benutzer-Header des Gateways abweisen | `true` |
| `INVOICELESS_USER_HEADER` | Header mit dem angemeldeten Benutzer | `Remote-User` |

**Container:** `ghcr.io/ollornog/invoiceless:<version>` (amd64, arm64; den Digest aus den Release-Notizen
pinnen). Es lauscht auf Port 8400 als uid 1000, liest die Konfiguration aus `/config/invoiceless.toml` und
legt seine SQLite-Datei in `/data` ab:

```bash
docker run -d --name invoiceless -p 127.0.0.1:8400:8400 \
  -v ./invoiceless.toml:/config/invoiceless.toml:ro -v invoiceless-data:/data \
  -e PAPERLESS_URL=http://paperless:8000 -e PAPERLESS_TOKEN \
  -e INVOICELESS_BASE_PATH=/invoiceless -e INVOICELESS_DEMO=true \
  ghcr.io/ollornog/invoiceless:v0.1.0
```

`/healthz` antwortet ohne Benutzer-Header (für Gesundheitsprüfungen).

InvoiceLess hat keine eigene Anmeldung. Es läuft hinter einem Forward-Auth-Gateway, das den Benutzer-Header
setzt und ihn aus Client-Anfragen entfernt; der Header nennt die Person, die eine Zuordnung bestätigt hat.
Der Unterpfad funktioniert, ob der Proxy das Präfix abschneidet oder nicht.

**Die Oberfläche:** links die Buchungen, rechts die gewählte mit ihren Vorschlägen (Punkte und Gründe),
bestätigen oder ablehnen, von Hand einer oder mehreren Rechnungen mit Anteilen zuordnen, „Beleg fehlt“ oder
„kein Beleg nötig“ markieren. „Beleg fehlt“ listet, was noch aussteht, als CSV oder zum Drucken.
„Paperless-Schreiben“ zeigt jede bestätigte Zuordnung mit der genauen Änderung; ohne Trockenlauf wird eine
Bestätigung sofort geschrieben.

## Entwicklung

```bash
git config core.hooksPath .githooks   # einmal je Klon: der pre-push-Hook fährt die Suite
./scripts/check.sh                    # Hygiene, Unit-Tests in einer Wegwerf-venv, Paket-Probe
PYTHON=3.14 ./scripts/check.sh        # anderer Interpreter
```

Die Suite läuft offline: Paperless ist eine lokale Attrappe, Kontoauszüge sind synthetische Dateien.
Siehe [CONTRIBUTING.de.md](CONTRIBUTING.de.md).

## Mitmachen

Issues und Pull Requests sind willkommen; bitte vorher [CONTRIBUTING.de.md](CONTRIBUTING.de.md) und
den [Verhaltenskodex](CODE_OF_CONDUCT.de.md) lesen. Sicherheitslücken: [SECURITY.de.md](SECURITY.de.md).

## Lizenz

[MIT](../LICENSE) © 2026 Ollornog
