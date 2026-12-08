# Mitmachen

<a href="../CONTRIBUTING.md">English</a> · <b>Deutsch</b>
<br /><br />

Danke für die Zeit. InvoiceLess verarbeitet Bankdaten und schreibt in ein Dokumentenarchiv; eine
Änderung, die es klein, nachvollziehbar und sorgsam mit diesen Daten hält, ist meist die bessere.
Fragen oder größere Ideen: zuerst ein Issue öffnen oder an mail@ollornog.de schreiben.

## Grundregeln

1. **Nichts wird ohne Bestätigung geschrieben.** Der Abgleich macht Vorschläge; erst die Bestätigung
   eines Menschen schreibt nach Paperless. Eine Änderung, die selbst schreibt, braucht ein
   ausdrückliches Opt-in.
2. **Jeder Vorschlag begründet sich.** Ein Punktwert kommt mit seinen Gründen; keine undurchsichtigen Zahlen.
3. **Tests gehören zur Änderung.** Wer Verhalten ändert, ändert im selben Commit einen Test.
   Doku (beide READMEs) und `CHANGELOG.md` ziehen mit.
4. **Die Suite bleibt offline und wiederholbar.** Tests erreichen nie ein echtes Paperless oder eine
   Bank; Paperless ist eine lokale Attrappe. `./scripts/check.sh` zweimal laufen lassen, beide Läufe grün.
5. **Keine echten Finanz- oder Personendaten im Repository.** Keine echten IBANs, Kontoauszüge,
   Rechnungen, Firmen- oder Personennamen, weder in Code, Beispieldaten, Tests, Doku noch
   Commit-Texten. Synthetische Beispiele nehmen (die Test-IBANs der Norm, `Example Supplier Ltd`).
   `tests/test_repo.py` prüft auf private Infrastruktur und Geheimnisse.

## Ablauf

Auf einem Feature-Branch arbeiten. Dort läuft keine CI, `./scripts/check.sh` ist das Sicherheitsnetz.
Pull Request öffnen; die CI läuft am PR und auf `main`.

```bash
git switch -c meine-aenderung
git config core.hooksPath .githooks    # einmal je Klon: der pre-push-Hook fährt die Suite
# ... ändern, dann:
./scripts/check.sh
git commit -am "Describe the change, not the diff"
git push -u origin meine-aenderung
```

## Stil

- Code, Bezeichner, Kommentare, Log- und Fehlertexte sind Englisch; die Oberfläche ist Englisch mit
  deutscher Übersetzung.
- Kommentare erklären das **Warum**, nicht was die nächste Zeile tut.
- Geld ist `decimal.Decimal`, nie `float`.
- Dateien sind UTF-8 ohne BOM.
- Keine neue Abhängigkeit ohne einen Grund, der in einen Satz passt.

## Fehler melden

Bitte angeben, was erwartet wurde, was passiert ist, die InvoiceLess-Version (`CHANGELOG.md`) und die
kleinste Reproduktion. Echte Daten weglassen: IBANs, Namen und Beträge durch erfundene ersetzen.

<br /><br />
<p align="right"><img src="../docs/invoiceless.png" alt="InvoiceLess" width="60" height="60"></p>
