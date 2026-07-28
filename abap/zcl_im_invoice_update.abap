*&---------------------------------------------------------------------*
*& BAdI INVOICE_UPDATE - Implementierung ZIM_INVOICE_UPDATE
*&
*& Zweck : MM-Eingangsrechnung (MIRO / MIR7 / ERS / EDI) automatisch
*&         anpassen, BEVOR sie gebucht wird.
*&
*& Anlage: SE19 -> Neu -> Klassisches BAdI -> INVOICE_UPDATE
*&         Implementierung ZIM_INVOICE_UPDATE, Klasse ZCL_IM_INVOICE_UPDATE
*&
*& Hinweis zur Signatur: Die Parameternamen von CHANGE_AT_SAVE sind
*& release-abhaengig. Vor der Umsetzung in SE18 -> Interface
*& IF_EX_INVOICE_UPDATE -> Methode CHANGE_AT_SAVE gegen das eigene
*& Release pruefen. Der Aufbau unten entspricht ECC 6.0.
*&---------------------------------------------------------------------*

METHOD if_ex_invoice_update~change_at_save.
*"----------------------------------------------------------------------
*" Typische Signatur (ECC 6.0):
*"  IMPORTING  im_rbkpv    TYPE mrm_rbkpv     " Rechnungskopf, Sicht
*"             im_trtyp    TYPE trtyp         " A=Anzeigen H=Anlegen V=Aendern
*"             ti_rseg     TYPE mmcr_trseg    " Positionen, Original
*"             ti_drseg    TYPE mmcr_tdrseg   " Positionen mit Bestellbezug
*"  CHANGING   ch_rbkpv    TYPE mrm_rbkpv     " Kopf, aenderbar
*"             ch_rseg     TYPE mmcr_trseg    " Positionen, aenderbar
*"----------------------------------------------------------------------

  DATA: ls_rseg   TYPE rseg,
        lv_geaend TYPE abap_bool,
        ls_alt    TYPE rbkp.

  " -------------------------------------------------------------------
  " 1) Anwendungsbereich eingrenzen
  "    Ohne Eingrenzung laeuft die Logik auch bei Storno, Nachbelastung
  "    und in jedem Sammellauf. Buchungskreis und Vorgangsart pruefen.
  " -------------------------------------------------------------------
  CHECK ch_rbkpv-bukrs IN gr_bukrs.        " globaler Range, siehe CLASS_CONSTRUCTOR
  CHECK ch_rbkpv-vgart = 'RD'.             " RD = Rechnung, RS = Storno
  CHECK im_trtyp        = 'H'.             " nur beim Anlegen, nicht beim Aendern

  " Nur im Hintergrund aktiv werden (EDI, ERS, Sammellauf)?
  " Dann zusaetzlich:
  " CHECK sy-batch = abap_true OR sy-tcode = 'MRRL' OR sy-tcode CP 'WE*'.

  " Idempotenz: CHANGE_AT_SAVE kann bei Simulation mehrfach durchlaufen
  " werden. Alles, was aufaddiert oder angehaengt wird, muss das beruecksichtigen.

  " -------------------------------------------------------------------
  " 2) Kopfdaten ableiten
  "    Beispiel: Zahlungsbedingung und Zahlweg aus dem Lieferantenstamm
  "    nachziehen, wenn das IDoc/der Erfasser sie nicht gefuellt hat.
  " -------------------------------------------------------------------
  ls_alt = CORRESPONDING #( ch_rbkpv ).

  IF ch_rbkpv-zterm IS INITIAL AND ch_rbkpv-lifnr IS NOT INITIAL.
    SELECT SINGLE zterm zwels FROM lfb1
           INTO ( ch_rbkpv-zterm, ch_rbkpv-zlsch )
           WHERE lifnr = ch_rbkpv-lifnr
             AND bukrs = ch_rbkpv-bukrs.
    IF sy-subrc = 0.
      lv_geaend = abap_true.
    ENDIF.
  ENDIF.

  " Referenz/Zuordnung vereinheitlichen (z.B. externe Rechnungsnummer
  " ohne fuehrende Nullen und Sonderzeichen in die Zuordnung)
  IF ch_rbkpv-xblnr IS NOT INITIAL AND ch_rbkpv-zuonr IS INITIAL.
    ch_rbkpv-zuonr = ch_rbkpv-xblnr.
    CONDENSE ch_rbkpv-zuonr NO-GAPS.
    lv_geaend = abap_true.
  ENDIF.

  " -------------------------------------------------------------------
  " 3) Rechnungskritische Felder NICHT still korrigieren
  "    Weicht der Bruttobetrag von der Summe der Positionen ab, wird der
  "    Beleg gesperrt bzw. nur vorerfasst - nicht "passend gerechnet".
  " -------------------------------------------------------------------
  IF me->betragsdifferenz_vorhanden( im_rbkpv = ch_rbkpv
                                     it_rseg  = ch_rseg ) = abap_true.
    ch_rbkpv-zlspr = 'A'.                  " Zahlsperre / Rechnungssperre
    lv_geaend      = abap_true.
    " Alternativ vorerfassen statt buchen:
    " ch_rbkpv-rbstat = 'A'.
  ENDIF.

  " -------------------------------------------------------------------
  " 4) Positionsdaten anpassen
  " -------------------------------------------------------------------
  LOOP AT ch_rseg INTO ls_rseg.

    " Beispiel a) Positionstext aus Bestellposition uebernehmen,
    "             wenn leer (EDI liefert oft keinen Text)
    IF ls_rseg-sgtxt IS INITIAL AND ls_rseg-ebeln IS NOT INITIAL.
      SELECT SINGLE txz01 FROM ekpo INTO ls_rseg-sgtxt
             WHERE ebeln = ls_rseg-ebeln
               AND ebelp = ls_rseg-ebelp.
    ENDIF.

    " Beispiel b) Steuerkennzeichen aus der Bestellposition ableiten,
    "             wenn im Beleg keins gesetzt ist
    IF ls_rseg-mwskz IS INITIAL AND ls_rseg-ebeln IS NOT INITIAL.
      SELECT SINGLE mwskz FROM ekpo INTO ls_rseg-mwskz
             WHERE ebeln = ls_rseg-ebeln
               AND ebelp = ls_rseg-ebelp.
    ENDIF.

    MODIFY ch_rseg FROM ls_rseg.
    IF sy-subrc = 0.
      lv_geaend = abap_true.
    ENDIF.

  ENDLOOP.

  " -------------------------------------------------------------------
  " 5) Protokollieren
  "    Jede automatische Aenderung mit Vorher-/Nachher-Wert festhalten.
  "    Wichtig: nur puffern - der eigentliche INSERT gehoert in den
  "    Verbuchungsbaustein (CHANGE_IN_UPDATE) oder in einen
  "    PERFORM ... ON COMMIT, damit bei Abbruch nichts uebrig bleibt.
  " -------------------------------------------------------------------
  IF lv_geaend = abap_true.
    me->protokoll_puffern( is_alt = ls_alt
                           is_neu = CORRESPONDING rbkp( ch_rbkpv ) ).
  ENDIF.

  " KEIN COMMIT WORK, KEIN CALL SCREEN, KEINE Dialogmeldung an dieser Stelle.

ENDMETHOD.


*&---------------------------------------------------------------------*
*& Verbuchung des eigenen Protokolls
*& Laeuft im Update-Task, wenn der Beleg tatsaechlich gebucht wird.
*&---------------------------------------------------------------------*
METHOD if_ex_invoice_update~change_in_update.

  " Hier nur eigene Z-Tabellen fuellen, niemals RBKP/RSEG/BKPF/BSEG.
  " Kein COMMIT WORK - der laeuft bereits.
  me->protokoll_verbuchen( iv_belnr = ch_rbkp-belnr
                           iv_gjahr = ch_rbkp-gjahr ).

ENDMETHOD.
