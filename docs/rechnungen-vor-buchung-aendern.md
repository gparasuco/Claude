# Rechnungen in SAP R/3 vor dem Buchen automatisch ändern

Ziel: Rechnungsdaten werden ohne Benutzereingriff angepasst, **während** der
Beleg entsteht und **bevor** er in die Datenbank verbucht wird (kein
nachträgliches Ändern von BKPF/BSEG per Update-Task, kein direktes `UPDATE` auf
Belegtabellen – das zerstört die Konsistenz zu BSIS/BSIK/BSAK, Sekundärindizes
und CO/AA-Belegen).

---

## 1. Entscheidungsmatrix

| Beleg entsteht in … | Transaktion / Prozess | Erweiterungspunkt | Änderbar |
|---|---|---|---|
| MM-Rechnungsprüfung | MIRO, MIR7, MRBR, ERS (MRRL), EDI | **BAdI `INVOICE_UPDATE` → `CHANGE_AT_SAVE`** | Kopf (RBKP) + Positionen (RSEG) |
| MM-Rechnungsprüfung, Vorschlagswerte | MIRO Einstieg | BAdI `MRM_HEADER_DEFAULT` | Kopfvorschlag |
| MM-Rechnungsprüfung, Zahlungsbedingungen | MIRO/MIR7 | BAdI `MRM_PAYMENT_TERMS` | ZTERM, ZBD1T … |
| MM, nur prüfen/sperren | MIRO/MIR7 | BAdI `MRM_HEADER_CHECK`, `MRM_ITEM_CHECK` | nur Prüfung (Meldung) |
| MM klassisch (alt) | MR01/MRHR | Erweiterung `LMR1M001`–`LMR1M006` | Kopf/Position |
| EDI-Eingangsrechnung | IDoc INVOIC, Prozesscode `INVL` | Erweiterung **`MRMH0002`** | IDoc-Daten vor Aufbau des Belegs |
| FI-Rechnung / jeder FI-Beleg | FB60, FB70, FB01, RFBIBL00, BAPI | **Substitution GGB1** (Aufrufzeitpunkt 1/2/3) | BKPF-/BSEG-Felder aus Substitutionsliste |
| FI-Beleg, wenn Substitution nicht reicht | wie oben | **BTE `00001120`** | BSEG-Positionen (alle Felder) |
| FI-Beleg aus Fremdanwendung (MM/SD → FI) | Übergabe an Rechnungswesen | BAdI `AC_DOCUMENT` → `CHANGE_INITIAL` | begrenzt, nur nicht-betragsrelevant |
| SD-Ausgangsrechnung | VF01, VF04 (Sammellauf) | `RV60AFZZ` `USEREXIT_FILL_VBRK_VBRP`, VOFM-Kopierroutinen | VBRK/VBRP |
| nur validieren, Buchung verhindern | alle FI | Validierung GGB0 | nein (nur Meldung) |

**Faustregel:** Der am weitesten *vorne* liegende Punkt ist der richtige. Eine
falsche Kostenstelle korrigiert man im IDoc-Eingang oder in der Substitution –
nicht im Update-Task.

---

## 2. MM-Eingangsrechnung: BAdI `INVOICE_UPDATE`

Der zentrale Punkt. Definition `INVOICE_UPDATE` (SE18), Interface
`IF_EX_INVOICE_UPDATE`, mehrfach verwendbar (Multiple Use) – mehrere
Implementierungen sind möglich, die Reihenfolge ist aber **nicht** garantiert.

Methoden in der Reihenfolge des Aufrufs beim Sichern:

| Methode | Zeitpunkt | Verwendung |
|---|---|---|
| `CHANGE_AT_SAVE` | beim Sichern, **vor** allen Konsistenzprüfungen und vor `CALL FUNCTION … IN UPDATE TASK` | **Hier ändern.** Kopf- und Positionsdaten anpassen |
| `CHANGE_BEFORE_UPDATE` | direkt vor Anstoß der Verbuchung | letzte Korrekturen, meist zu spät für Betragsfelder |
| `CHANGE_IN_UPDATE` | im Verbuchungsbaustein | nur eigene Z-Tabellen, **kein** COMMIT WORK |
| `ACCOUNTING_ITEM` | beim Aufbau der FI-Positionen | Kontierung des Folgeblegs |

**Signatur vor dem Einbau ablesen, nicht aus Beispielen übernehmen.** Die
Parameternamen von `CHANGE_AT_SAVE` unterscheiden sich je Release, und
entscheidend ist, welche Parameter überhaupt `CHANGING` sind – nur die lassen
sich ändern. In `SE18` → BAdI `INVOICE_UPDATE` → Reiter *Interface* →
Doppelklick auf die Methode steht die tatsächliche Liste. Ist der Rechnungskopf
im eigenen Release nur `IMPORTING`, lässt sich `RBKP-BVTYP` & Co. hier nicht
setzen – dann führt der Weg über Substitution auf `BSEG`, BTE `00001120` oder
`AC_DOCUMENT`.

Praktische Konsequenz: die Fachlogik gehört in eine eigene Z-Klasse, die nur
mit Werten arbeitet (siehe [`abap/zcl_fi_bvtyp_regel.abap`](../abap/zcl_fi_bvtyp_regel.abap)).
Im Erweiterungspunkt bleibt dann nur das Feldmapping – der einzige Teil, der
release- und aufrufpunktabhängig ist – und die Regel ist mit ABAP Unit testbar,
ohne einen Beleg zu buchen.

Wichtig:

- Kein `COMMIT WORK` / `ROLLBACK WORK`, kein `CALL SCREEN`, keine Dialogmeldung
  (`MESSAGE … TYPE 'I'`) im BAdI – der Sammellauf/EDI-Eingang läuft ohne Dialog
  und würde hängen bleiben.
- Betragsänderungen an Positionen müssen den Kopf konsistent halten
  (`RBKPV-RMWWR` = Bruttobetrag, Steuer über `RBKPV-WMWST`). Sonst kommt
  Meldung M8 534 „Saldo nicht Null“.
- Über `RBKPV-VGART`/`TRTYP` bzw. `SY-TCODE` unterscheiden, ob Dialog (MIRO),
  Vorerfassung (MIR7), ERS oder EDI vorliegt, wenn die Logik nur für Teile
  davon gelten soll.

Beispiele:
[`abap/zcl_im_invoice_update.abap`](../abap/zcl_im_invoice_update.abap) (allgemein),
[`abap/zcl_im_inv_upd_bvtyp.abap`](../abap/zcl_im_inv_upd_bvtyp.abap) (Partnerbanktyp aus Zahlweg und Währung ableiten)

### 2.1 Beispielregel: Zahlweg `Q` + Währung `EUR` → Partnerbanktyp `EURQ`

Typischer Fall für eine Ableitung im Hintergrund: Der Partnerbanktyp
(`RBKP-BVTYP`) entscheidet, welches Bankkonto des Lieferanten der Zahllauf
(F110) zieht. Er wird beim Buchen in den FI-Beleg übernommen (`BSEG-BVTYP`).

Beachten:

- Der Zahlweg wird nur aus `RBKP-ZLSCH` gelesen. `LFB1-ZWELS` ist eine Liste
  *zulässiger* Zahlwege (z. B. `QUS`), kein Einzelwert – daraus lässt sich
  nicht ableiten, dass tatsächlich mit `Q` gezahlt wird.
- Bei abweichendem Zahlungsempfänger (`RBKP-LIFRE`) zählt dessen Stamm, denn
  dort liegen die Bankverbindungen, die der Zahllauf verwendet.
- `EURQ` muss in `LFBK` zum Lieferanten existieren. Fehlt der Eintrag, ist das
  ein Stammdatenthema: Zahlsperre setzen und protokollieren, statt den Beleg
  ohne Partnerbanktyp durchlaufen zu lassen – er würde sonst im Zahllauf
  wieder ausgesteuert.
- Einmallieferanten (`LFA1-XCPDK`) haben keine Bankverbindung im Stamm, die
  Regel greift dort nicht.
- Für FI-Rechnungen (FB60) greift `INVOICE_UPDATE` nicht. Dieselbe Regel dort
  als Substitution, Aufrufzeitpunkt 0002: Bedingung `BSEG-KOART = 'K' AND
  BSEG-ZLSCH = 'Q' AND BKPF-WAERS = 'EUR'`, Substitution `BSEG-BVTYP = 'EURQ'`.
  `BVTYP` muss dafür in `GB01` als substituierbar freigeschaltet sein.

---

## 3. EDI-Eingangsrechnung (IDoc INVOIC)

Der klassische „im Hintergrund“-Fall: IDoc kommt an, Prozesscode `INVL`,
Funktionsbaustein `IDOC_INPUT_INVOIC_MRM` (Logistik-Rechnungsprüfung) bzw.
`IDOC_INPUT_INVOIC_FI` (direkte FI-Buchung).

Reihenfolge:

1. **Erweiterung `MRMH0002`** – Kunden-Exits im Eingangsbaustein. Hier lassen
   sich die aus dem IDoc gelesenen Daten anreichern oder korrigieren, bevor
   daraus überhaupt eine Rechnung aufgebaut wird (z. B. Lieferantenmaterial →
   Materialnummer, fehlende Bestellnummer aus Lieferschein ermitteln,
   Steuerkennzeichen ableiten).
2. Danach greift trotzdem noch `INVOICE_UPDATE~CHANGE_AT_SAVE`, weil der Beleg
   über dieselben Buchungsfunktionen entsteht.
3. Steuerung, ob gebucht oder nur vorerfasst wird, über Customizing
   „EDI-Eingangsparameter“ (`OBCE`/`OMRY`) je Lieferant/Buchungskreis.

Beispiel: [`abap/zxm06u_edi_invoic.abap`](../abap/zxm06u_edi_invoic.abap)

---

## 4. FI-Rechnungen: Substitution vor BTE

### 4.1 Substitution (GGB1)

Erste Wahl, weil Regelwerk im Customizing sichtbar und transportierbar ist,
und weil die Änderung im Änderungsbeleg-/Auditkontext eindeutig zuzuordnen ist.

- Anwendungsbereich **FI**, Ereignis **Belegbuchung**
- Aufrufzeitpunkte:
  - `0001` Belegkopf – nur BKPF-Felder
  - `0002` Belegposition – BSEG-Felder (der häufigste Fall)
  - `0003` kompletter Beleg – Kopf und alle Positionen gemeinsam, nötig wenn
    positionsübergreifend entschieden wird
- Zuordnung zum Buchungskreis in **OBBH**, aktiv mit Level `3`
- Substituierbare Felder sind durch Tabelle `GB01` (Boolean-Klasse 09)
  eingeschränkt; gesperrte Felder lassen sich dort freischalten – das ist ein
  bewusster Eingriff und mit der Revision abzustimmen, weil damit z. B. auch
  Betrags- und Steuerfelder substituierbar werden.
- Komplexe Logik über **Exit** im Formpool `RGGBS000` (Include `ZGGBS000`
  o. ä. je nach Namensraum-Konvention).

Beispiel: [`abap/zggbs000_substitution_u100.abap`](../abap/zggbs000_substitution_u100.abap)

### 4.2 BTE `00001120`

Business Transaction Event, gepflegt über **FIBF** → Einstellungen →
Prozess-Module → … der Anwendung des Kunden. Kopiervorlage:
`SAMPLE_PROCESS_00001120`.

- Schnittstelle: `IMPORTING I_BKPF`, `TABLES T_BSEG` (änderbar)
- Läuft für **jede** FI-Buchung im System – Einschränkung auf Belegart,
  Buchungskreis und Transaktion am Anfang des Bausteins ist Pflicht, sonst
  wirkt die Logik auch auf Zahlläufe, Abschlussbuchungen und Schnittstellen.
- Verwandte Events: `00001130` (nach Buchung des Belegs, vor COMMIT),
  `00001140`, sowie Publish&Subscribe `00001030` (Beleg gebucht) für
  Nachverarbeitung/Protokoll.

Beispiel: [`abap/zbte_00001120_bseg_change.abap`](../abap/zbte_00001120_bseg_change.abap)

### 4.3 BAdI `AC_DOCUMENT`

Greift, wenn ein Beleg aus einer Voranwendung (MM-Rechnungsprüfung, SD-Faktura)
ins Rechnungswesen übergeben wird, Methode `CHANGE_INITIAL`. Nur für
nicht-betragsrelevante Felder benutzen (Zuordnung, Text, Partner, Profitcenter
im Rahmen der Ableitung). Betragsänderungen hier führen zu Abstimmdifferenzen
zwischen Nebenbuch und Hauptbuch.

---

## 5. SD-Ausgangsrechnung

Beim Fakturasammellauf (VF04, Report `SDBILLDL`) entsteht der Beleg ebenfalls
ohne Dialog:

- `RV60AFZZ`, `USEREXIT_FILL_VBRK_VBRP` – Kopf- und Positionsfelder der Faktura
  vor dem Sichern setzen
- `RV60AFZB`, `USEREXIT_NUMBER_RANGE` – Nummernkreis/Belegart steuern
- VOFM-Kopierroutinen (Datenübernahme Lieferung → Faktura, TA `VOFM`)
- Preisfindung über Konditionen und Formeln, nicht über Exits, ändern

Beispiel: [`abap/zrv60afzz_userexit.abap`](../abap/zrv60afzz_userexit.abap)

---

## 6. Fallstricke

1. **Kein direktes Update auf RBKP/RSEG/BKPF/BSEG.** Weder im Exit noch per
   Report. Nachträgliche Änderungen ausschließlich über `FB02`/`MR02` bzw.
   Storno + Neuerfassung.
2. **Keine COMMIT WORK** in Exits, die innerhalb der SAP-LUW laufen. Das führt
   zu halb gebuchten Belegen.
3. **Batch vs. Dialog trennen.** `sy-batch`, `sy-binpt`, `sy-tcode` prüfen,
   wenn die Automatik nur im Hintergrund greifen soll.
4. **Mehrfachaufrufe.** `CHANGE_AT_SAVE` kann bei Simulation/Prüflauf mehrfach
   durchlaufen werden – Logik idempotent halten (nicht zweimal aufaddieren).
5. **Multiple-Use-BAdIs.** Reihenfolge mehrerer Implementierungen ist
   undefiniert; keine Abhängigkeiten zwischen ihnen bauen.
6. **Performance.** Im Sammellauf werden die Exits pro Beleg durchlaufen.
   Stammdaten puffern statt je Aufruf `SELECT SINGLE`.
7. **Protokollierung.** Jede automatische Änderung mit Vorher-/Nachher-Wert,
   Regel-ID, Benutzer und Zeitstempel in eine Z-Tabelle oder ins Application
   Log (`BAL_LOG_CREATE`) schreiben. Das ist der Unterschied zwischen einer
   prüfbaren Ableitung und einer stillen Manipulation – und die Grundlage
   dafür, dass die Lösung eine GoBD-Prüfung übersteht.
8. **Rechnungskritische Felder nicht überschreiben.** Bruttobetrag,
   Steuerbetrag, Lieferant, externe Rechnungsnummer und Rechnungsdatum kommen
   vom Rechnungsaussteller. Weichen sie ab, gehört der Beleg in die
   Vorerfassung (`RBKP-RBSTAT = 'A'`) oder in eine Rechnungssperre
   (`RBKP-ZLSPR`), nicht in eine automatische Korrektur.

---

## 7. Transaktionsübersicht

| TA | Zweck |
|---|---|
| `SE18` / `SE19` | BAdI-Definition anzeigen / Implementierung anlegen |
| `SMOD` / `CMOD` | Erweiterung anzeigen / Projekt anlegen (`MRMH0002`, `LMR1M001`) |
| `FIBF` | Business Transaction Events pflegen |
| `GGB1` / `GGB0` | Substitution / Validierung pflegen |
| `OBBH` / `OBBI` | Substitution / Validierung dem Buchungskreis zuordnen |
| `GCX2` | Formpool-Zuordnung (`RGGBS000`, `RGGBR000`) |
| `WE20` / `WE42` | EDI-Partnervereinbarung / Prozesscode |
| `OMRY` | EDI-Eingangsparameter Rechnungsprüfung |
| `VOFM` | Kopierroutinen SD |
