# ZUGFeRD-Hybrid-Rechnung aus PDF und XML erzeugen

Dieses Dokument beschreibt, wie aus einem vorhandenen Rechnungs-PDF und einer
CII-XML eine ZUGFeRD-/Factur-X-konforme Hybrid-Rechnung entsteht – und welche
Fallstricke dabei in SAP-Umgebungen typisch sind. Das Werkzeug dazu liegt unter
[`tools/zugferd/`](../tools/zugferd/README.md).

## Ausgangslage

Seit dem 1.1.2025 müssen deutsche Unternehmen im inländischen B2B-Geschäft
elektronische Rechnungen **empfangen** können; für den Versand gelten
gestaffelte Übergangsfristen. Zulässig sind Formate nach EN 16931, in der
Praxis vor allem:

* **XRechnung** – reines XML (CII oder UBL),
* **ZUGFeRD 2.x / Factur-X** – *hybrid*: ein PDF/A-3, in dem die
  strukturierten Rechnungsdaten als XML-Datei eingebettet sind.

Der hybride Weg ist im Bestand oft der pragmatischere: Der Beleg bleibt für
Menschen lesbar, die Maschine liest die eingebettete XML. Genau diesen letzten
Schritt – *PDF + XML → ein konformes Dokument* – erledigt das Tool.

## Ablauf

```bash
cd tools/zugferd
pip install -r requirements.txt

python3 -m zugferd check   rechnung.xml                       # XML vorab ansehen
python3 -m zugferd build   rechnung.pdf rechnung.xml -o zugferd.pdf
python3 -m zugferd inspect zugferd.pdf                        # Ergebnis prüfen
```

`build` bettet die XML unverändert (Byte für Byte) ein und ergänzt alles, was
Rechnungseingangssysteme zur Erkennung auswerten:

| Bestandteil | Bedeutung |
|---|---|
| Anhang mit vorgeschriebenem Dateinamen | `factur-x.xml` (ZUGFeRD 2.1+), `zugferd-invoice.xml` (2.0), `ZUGFeRD-invoice.xml` (1.0) |
| `/AFRelationship /Alternative`, `/Subtype /text/xml` | kennzeichnet den Anhang als alternative Darstellung derselben Rechnung |
| `/Names/EmbeddedFiles` **und** `/AF` im Katalog | ohne `/AF` gilt die Datei vielen Prüfern nur als beliebiges Attachment |
| XMP mit `fx:DocumentType`, `fx:DocumentFileName`, `fx:Version`, `fx:ConformanceLevel` | hieran erkennen Eingangssysteme Format und Profil |
| `pdfaExtension`-Schema für diesen Namensraum | PDF/A lässt nur dokumentierte Metadaten-Schemata zu |
| `pdfaid:part`/`conformance`, OutputIntent mit sRGB-Profil | PDF/A-3b-Kennzeichnung |

Das Profil (MINIMUM, BASIC WL, BASIC, EN 16931, EXTENDED, XRECHNUNG) liest das
Tool aus `ram:GuidelineSpecifiedDocumentContextParameter/ram:ID` der XML und
überträgt es in das XMP. Ein Missverhältnis zwischen XML-Profil und
XMP-Angabe ist einer der häufigsten Ablehnungsgründe beim Empfänger.

## Woher kommen die beiden Eingangsdateien in SAP?

* **PDF**: SAPscript/Smart Forms/Adobe Forms aus der Faktura (VF01/VF03,
  Nachrichtenart RD00) bzw. der Druckvorschau des FI-Belegs. Für PDF/A ist die
  Adobe-Document-Services-Ausgabe (`PDF/A-1b`/`PDF/A-3b`) der sauberste Weg.
* **XML**: in neueren Releases aus dem eDocument-Framework / SAP Document and
  Reporting Compliance (`EDOC_COCKPIT`), in älteren Releases aus einer eigenen
  Aufbereitung der Fakturadaten (VBRK/VBRP + Stammdaten) über ein Mapping nach
  CII.

Wo ein PDF nur als Ausdruck erzeugt wird und keine PDF/A-Ausgabe eingerichtet
ist, empfiehlt sich eine Konvertierung vor dem Einbetten (Ghostscript
`-dPDFA=3`, Adobe Distiller, LibreOffice). Das Tool selbst konvertiert nicht –
es kennzeichnet nur.

## Fallstricke

1. **PDF/A-Kennung ≠ PDF/A-Konformität.** Die Kennung wird gesetzt, geprüft
   wird sie damit nicht. Vor dem Produktivgang mit [veraPDF](https://verapdf.org)
   gegenprüfen; scheitert es, liegt es fast immer an nicht eingebetteten
   Schriften des Quell-PDFs.
2. **PDF/A-1 verträgt keine Anhänge.** War das Quell-PDF als PDF/A-1b
   gekennzeichnet, ändert das Tool die Kennung auf PDF/A-3b und weist darauf
   hin – inhaltlich ist das korrekt, denn Anhänge sind erst ab Teil 3 erlaubt.
3. **UBL geht nicht.** ZUGFeRD bettet ausschließlich UN/CEFACT CII ein. Eine
   UBL-XRechnung muss vorher konvertiert werden; das Tool weist sie ab.
4. **Beträge müssen übereinstimmen.** PDF und XML müssen denselben Beleg
   zeigen. Das Tool prüft das *nicht* – wer PDF und XML aus getrennten
   Prozessen zusammenführt, sollte mindestens Rechnungsnummer und Bruttobetrag
   abgleichen (beide gibt `check` aus).
5. **Signaturen brechen.** Ein signiertes Quell-PDF verliert durch das
   Einbetten die Gültigkeit der Signatur; erst einbetten, dann signieren.
6. **Aufbewahrung.** Nach GoBD ist die eingebettete XML Teil des
   aufbewahrungspflichtigen Originals – archiviert wird das Hybrid-PDF, nicht
   nur der Ausdruck.

## Prüfung des Ergebnisses

`zugferd inspect` prüft die Struktur (Anhang, `/AF`, XMP, OutputIntent,
PDF-Version) und liest die Kopfdaten der eingebetteten XML zurück. Das ersetzt
keinen Validator; für die Freigabe zusätzlich:

* **veraPDF** – PDF/A-3b-Konformität,
* **KoSIT-Validator** bzw. **Mustangproject** – Schema und Schematron der
  ZUGFeRD-/XRechnung-Regeln.
