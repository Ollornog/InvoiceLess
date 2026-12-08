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

Noch nicht nutzbar. Die Konfiguration bildet die Paperless-Namen einer Installation ab:

| Zweck | Paperless-Objekt | Beispielname |
|---|---|---|
| abzugleichende Rechnungen | Dokumenttyp(en) | `Invoice` |
| Betrag, Rechnungsnummer, IBAN | Benutzerdefinierte Felder (Geldbetrag, Text, Text) | `Amount`, `Invoice number`, `IBAN` |
| bezahlt am | Benutzerdefiniertes Feld (Datum) | `Paid on` |
| Verknüpfung zum Auszug | Benutzerdefiniertes Feld (Dokumentverknüpfung) | `Related documents` |
| Status | Tags | `open`, `paid` |

Paperless-Adresse und API-Token kommen aus der Umgebung (`PAPERLESS_URL`, `PAPERLESS_TOKEN`), nie aus
einer Datei im Repository.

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
