# Sicherheitsrichtlinie

<a href="../SECURITY.md">English</a> · <b>Deutsch</b>
<br /><br />

## Eine Lücke melden

Bitte vertraulich über GitHubs
[Private Vulnerability Reporting](https://github.com/Ollornog/InvoiceLess/security/advisories/new)
oder per Mail an mail@ollornog.de melden, nicht in einem öffentlichen Issue. Eine erste Antwort kommt
innerhalb von 14 Tagen. Korrekturen kommen in ein neues Release; der Hinweis wird veröffentlicht,
sobald eine korrigierte Version existiert.

## Unterstützte Versionen

Nur das jeweils neueste Release bekommt Korrekturen. Vor dem ersten Release (0.x, in Arbeit) gibt es
noch nichts zu unterstützen; Meldungen sind trotzdem willkommen.

## Wissenswerte Entwurfsentscheidungen

- **Hinter einem Gateway.** InvoiceLess hat keine eigene Anmeldung; es läuft hinter einem
  Forward-Auth-Gateway und darf ohne eines nicht erreichbar sein.
- **Geheimnisse kommen aus der Umgebung.** Das Paperless-API-Token wird aus `PAPERLESS_TOKEN` gelesen,
  nie aus der Konfigurationsdatei, und nie protokolliert.
- **Auszüge sind nicht vertrauenswürdige Eingaben.** XML wird ohne externe Entitäten und ohne
  Entitäts-Expansion gelesen; ein Auszug, dessen Salden nicht stimmen, wird als Ganzes abgewiesen.
- **Bankdaten bleiben lokal.** Buchungen liegen in einer lokalen SQLite-Datei; nach Paperless gehen nur
  Ergebnisse der Zuordnung (Datum, Verknüpfung zum Auszug-Dokument, Status-Tag). Kein Cloud-Dienst
  wird angesprochen, solange keine optionale KI-Auswertung eingeschaltet ist.
- **Kein Schreiben ohne Bestätigung.** Der Abgleich schlägt nur vor; jeden Schreibvorgang bestätigt ein Mensch.

## Nicht im Rahmen

Paperless-ngx selbst (dort melden), das Gateway vor InvoiceLess und alles, was jemand mit Zugriff auf
den Server und seine Dateien absichtlich tun kann.

<br /><br />
<p align="right"><img src="../docs/invoiceless.png" alt="InvoiceLess" width="60" height="60"></p>
