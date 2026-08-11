# SAP R/3 – Rechnungen vor der Buchung im Hintergrund ändern

Sammlung von Erweiterungspunkten und Beispiel-Implementierungen, mit denen sich
Rechnungsdaten in SAP R/3 / ECC **automatisch (im Hintergrund) ändern lassen,
bevor der Beleg gebucht wird** – also im Dialog (MIRO, FB60), im Batch/Sammellauf
(MIR7, VF04, ERS) und im EDI-Eingang (IDoc INVOIC).

## Inhalt

| Datei | Inhalt |
|---|---|
| [`docs/rechnungen-vor-buchung-aendern.md`](docs/rechnungen-vor-buchung-aendern.md) | Hauptdokument: Entscheidungsmatrix, alle Exits/BAdIs, Reihenfolge der Aufrufe, Fallstricke |
| [`abap/zcl_im_invoice_update.abap`](abap/zcl_im_invoice_update.abap) | BAdI `INVOICE_UPDATE`, Methode `CHANGE_AT_SAVE` – MM-Rechnungsprüfung (MIRO/MIR7/ERS/EDI) |
| [`abap/zcl_fi_bvtyp_regel.abap`](abap/zcl_fi_bvtyp_regel.abap) | Beispielregel Zahlweg `Q` + Währung `EUR` → Partnerbanktyp `EURQ`, signaturfrei und mit ABAP Unit testbar |
| [`abap/zcl_im_inv_upd_bvtyp.abap`](abap/zcl_im_inv_upd_bvtyp.abap) | Anbindung dieser Regel an die drei möglichen Aufrufpunkte (BAdI / Substitution / BTE) |
| [`abap/zbte_00001120_bseg_change.abap`](abap/zbte_00001120_bseg_change.abap) | BTE `00001120` – FI-Belegpositionen unmittelbar vor der Buchung ändern |
| [`abap/zggbs000_substitution_u100.abap`](abap/zggbs000_substitution_u100.abap) | Substitution (GGB1) mit Exit im Formpool `RGGBS000` |
| [`abap/zxm06u_edi_invoic.abap`](abap/zxm06u_edi_invoic.abap) | EDI-Eingang INVOIC: IDoc-Daten vor der Verbuchung anreichern/korrigieren |
| [`abap/zrv60afzz_userexit.abap`](abap/zrv60afzz_userexit.abap) | SD-Faktura (VF01/VF04): `USEREXIT_FILL_VBRK_VBRP` |
| [`docs/zugferd-hybrid-rechnung.md`](docs/zugferd-hybrid-rechnung.md) | Ausgangsseite: aus PDF + CII-XML eine ZUGFeRD-/Factur-X-Rechnung bauen |
| [`tools/zugferd/`](tools/zugferd/README.md) | Kommandozeilenwerkzeug dazu (`zugferd build/check/inspect`, Python + pikepdf) |

## Kurzfassung – welcher Punkt wofür

- **MM-Eingangsrechnung** (MIRO, MIR7, ERS, EDI): BAdI `INVOICE_UPDATE`,
  Methode `CHANGE_AT_SAVE`. Einziger Standardpunkt, an dem Kopf *und* Positionen
  der noch nicht gebuchten Rechnung geändert werden können.
- **FI-Rechnung / jeder FI-Beleg** (FB60, FB70, Batch-Input, RFBIBL00): erst
  **Substitution** (GGB1) versuchen – customizingnah und auditierbar; nur wenn das
  nicht reicht, BTE `00001120`.
- **EDI-Eingangsrechnung**: möglichst schon im IDoc-Eingang korrigieren
  (Erweiterung `MRMH0002`), nicht erst im Buchungsbaustein.
- **SD-Ausgangsrechnung** (VF01/VF04): `RV60AFZZ`/`RV60AFZB` und VOFM-Kopierroutinen.

## Ausgangsseite: ZUGFeRD-Rechnungen erzeugen

Ergänzend zum Rechnungseingang enthält das Repository ein Werkzeug für die
Ausgangsseite: [`tools/zugferd/`](tools/zugferd/README.md) führt ein
Rechnungs-PDF und eine CII-XML zu einer ZUGFeRD-/Factur-X-konformen
Hybrid-Rechnung zusammen (Anhang, `/AF`, XMP, PDF/A-3-Kennung, OutputIntent).

```bash
cd tools/zugferd && pip install -r requirements.txt
python3 -m zugferd build rechnung.pdf rechnung.xml -o zugferd.pdf
python3 -m zugferd inspect zugferd.pdf
```

Hintergrund, SAP-Bezug und Fallstricke:
[`docs/zugferd-hybrid-rechnung.md`](docs/zugferd-hybrid-rechnung.md).

## Vor dem Einsatz beachten

Rechnungsdaten sind in Deutschland nach **GoBD** und **§ 14 UStG** aufbewahrungs-
und nachvollziehbarkeitspflichtig. Automatische Änderungen sind zulässig und
üblich (Ableitung von Kostenstelle, Zuordnung, Zahlweg, Steuerkennzeichen aus
Stammdaten), sollten aber:

1. **protokolliert** werden (eigene Z-Tabelle oder Application Log, siehe Beispiele),
2. **rechnungskritische Felder** (Bruttobetrag, Steuerbetrag, Lieferant,
   Rechnungsnummer/-datum) nicht still überschreiben – bei Abweichung lieber
   Fehler/Sperre erzeugen als korrigieren,
3. mit Fachbereich und Revision abgestimmt und dokumentiert sein.

Die genauen Parameter-Signaturen der Exits sind release-abhängig (4.6C … ECC 6.0
… S/4HANA). Vor der Implementierung immer in **SE18/SE19** (BAdI), **SE37**
(Funktionsexit) bzw. **CMOD/SMOD** gegen das eigene Release prüfen – die Beispiele
hier sind kommentiert, aber nicht release-generisch.
