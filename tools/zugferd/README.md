# ZUGFeRD-Tool – PDF + XML → Hybrid-Rechnung

Kommandozeilenwerkzeug, das eine **PDF-Rechnung** und eine **CII-XML**
(ZUGFeRD 1.0 / 2.x, Factur-X 1.0, XRechnung-CII) zu einer **ZUGFeRD-konformen
Hybrid-Rechnung** zusammenführt: die XML wird als Anhang eingebettet, die
PDF/A-3- und ZUGFeRD-Metadaten werden gesetzt.

## Installation

```bash
cd tools/zugferd
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pip install -e .          # optional: stellt den Befehl `zugferd` bereit
```

Einzige Laufzeitabhängigkeit ist [pikepdf](https://pikepdf.readthedocs.io)
(qpdf-Bindung). Ohne Installation funktioniert auch `python3 -m zugferd …`.

## Benutzung

```bash
# Hybrid-Rechnung bauen
zugferd build rechnung.pdf rechnung.xml -o rechnung-zugferd.pdf

# XML vorab prüfen (Profil, Kopfdaten, Plausibilität)
zugferd check rechnung.xml

# fertiges PDF strukturell prüfen und XML wieder herausholen
zugferd inspect rechnung-zugferd.pdf --extract-xml raus.xml
```

Ohne `-o` schreibt `build` nach `<pdf-name>.zugferd.pdf`. Beispieldaten liegen
unter `samples/`:

```bash
python3 samples/make_sample_pdf.py samples/rechnung.pdf
python3 -m zugferd build samples/rechnung.pdf samples/rechnung.xml -o /tmp/hybrid.pdf
python3 -m zugferd inspect /tmp/hybrid.pdf
```

### Wichtige Optionen von `build`

| Option | Wirkung |
|---|---|
| `--format {factur-x,zugferd-2.0,zugferd-1.0}` | Formatvariante erzwingen (sonst aus der XML abgeleitet) |
| `--profile "EN 16931"` | `ConformanceLevel` im XMP überschreiben |
| `--attachment-name xrechnung.xml` | Dateinamen des Anhangs erzwingen |
| `--title` / `--author` / `--subject` / `--keywords` | PDF-Metadaten setzen (Standard: aus der XML) |
| `--icc profil.icc` | eigenes ICC-Profil für den OutputIntent |
| `--no-pdfa` | keine PDF/A-Kennung und keinen OutputIntent setzen |
| `--no-page-mode` | `/PageMode /UseAttachments` weglassen |
| `--password` | Passwort des Quell-PDFs |
| `--force` | vorhandene Zieldatei überschreiben |

## Was das Tool in das PDF schreibt

Damit ein Rechnungseingangssystem die Datei als ZUGFeRD erkennt, reicht ein
angehängtes XML nicht – es müssen alle folgenden Teile zusammenpassen:

1. **Eingebettete Datei** mit dem exakt vorgeschriebenen Namen
   (`factur-x.xml` bei ZUGFeRD 2.1+/Factur-X, `zugferd-invoice.xml` bei
   ZUGFeRD 2.0, `ZUGFeRD-invoice.xml` bei ZUGFeRD 1.0), `/Subtype /text/xml`,
   `/AFRelationship /Alternative` sowie `/Params` mit Größe, Datum und
   MD5-Prüfsumme.
2. **Verknüpfung im Katalog** über `/Names/EmbeddedFiles` *und* `/AF`
   (Associated Files) – ohne `/AF` gilt die Datei nur als beliebiger Anhang.
3. **XMP-Metadaten** mit `fx:DocumentType`, `fx:DocumentFileName`,
   `fx:Version`, `fx:ConformanceLevel` im herstellerspezifischen Namensraum,
   dazu die `pdfaExtension`-Beschreibung dieses Namensraums (PDF/A erlaubt nur
   dokumentierte Schemata) und `pdfaid:part`/`pdfaid:conformance`.
4. **OutputIntent** mit eingebettetem sRGB-ICC-Profil (PDF/A-Pflicht).
5. **Info-Wörterbuch** synchron zum XMP – PDF/A verlangt Gleichlauf.
6. `/PageMode /UseAttachments`, damit Viewer den Anhang direkt anzeigen.

Vorhandene Anhänge des Quell-PDFs bleiben erhalten; ein bereits vorhandener
gleichnamiger Rechnungsanhang wird ersetzt (erneuter Lauf ist idempotent).

## Grenzen – bitte lesen

* **Das Tool konvertiert das PDF nicht nach PDF/A.** Es setzt die PDF/A-3-
  Kennung und ergänzt Metadaten, OutputIntent und PDF-Version 1.7. Ob das
  Dokument PDF/A-3b tatsächlich erfüllt, hängt vom Quell-PDF ab (eingebettete
  Schriften, keine Verschlüsselung, keine unerlaubte Transparenz). Wer aus
  SAP/Adobe-Formularen bereits PDF/A erzeugt, ist auf der sicheren Seite;
  sonst vorher mit Ghostscript (`-dPDFA=3`), LibreOffice oder dem Adobe
  Distiller konvertieren. Mit `--no-pdfa` lässt sich die Kennung weglassen.
* **Die XML wird nicht gegen die ZUGFeRD-Schemata und -Schematron-Regeln
  validiert.** `check` prüft nur Wohlgeformtheit, Profilkennung und
  Vorhandensein der Kopfdaten. Inhaltliche Prüfung: KoSIT-Validator oder
  Mustangproject.
* Eingebettet wird ausschließlich **UN/CEFACT CII**. UBL-XRechnungen lehnt das
  Tool mit einer entsprechenden Meldung ab – sie müssen vorher konvertiert
  werden.
* Signaturen im Quell-PDF werden durch das Einbetten ungültig; das ist
  systembedingt und kein Fehler des Tools.

Vor dem Produktivgang empfiehlt sich eine Prüfung mit
[veraPDF](https://verapdf.org) (PDF/A-3b) und dem
[Mustangproject-Validator](https://www.mustangproject.org) (ZUGFeRD-Semantik).

## Tests

```bash
pip install -r requirements.txt
python -m pytest
```

Die Tests erzeugen ihr Test-PDF selbst (`samples/make_sample_pdf.py`, ohne
Fremdbibliotheken) und prüfen Anhang, `/AF`, XMP, OutputIntent, Idempotenz und
den ICC-Generator.

## Aufbau

| Datei | Inhalt |
|---|---|
| `zugferd/cii.py` | XML-Analyse: Profil, Format-Variante, Kopfdaten |
| `zugferd/xmp.py` | XMP-Paket inklusive `pdfaExtension`-Schema |
| `zugferd/icc.py` | sRGB-ICC-Profil für den OutputIntent (erzeugt oder vom System) |
| `zugferd/pdf.py` | Einbettung, `/AF`, Metadaten, Speichern |
| `zugferd/inspect.py` | Strukturprüfung fertiger Hybrid-PDFs |
| `zugferd/cli.py` | Kommandozeile (`build`, `check`, `inspect`) |
