*&---------------------------------------------------------------------*
*& BAdI INVOICE_UPDATE - Implementierung ZIM_INV_UPD_BVTYP
*&
*& Regel : Zahlweg = 'Q' UND Rechnungswaehrung = 'EUR'
*&         -> Partnerbanktyp (RBKP-BVTYP) = 'EURQ'
*&
*& Wirkt in MIRO, MIR7 (Vorerfassung), MRRL (ERS) und im EDI-Eingang,
*& also auch vollstaendig im Hintergrund. Der gesetzte Partnerbanktyp
*& wird beim Buchen in den FI-Beleg uebernommen (BSEG-BVTYP) und steuert
*& dort, welches Bankkonto des Lieferanten der Zahllauf (F110) zieht.
*&
*& Anlage:
*&   SE19 -> Neu -> Klassisches BAdI -> INVOICE_UPDATE
*&   Implementierung : ZIM_INV_UPD_BVTYP
*&   Implem.-Klasse  : ZCL_IM_INV_UPD_BVTYP
*&   Nur die Methode CHANGE_AT_SAVE fuellen, die uebrigen Methoden des
*&   Interfaces leer lassen (sie muessen trotzdem existieren).
*&
*& Signatur-Hinweis: Parameternamen sind release-abhaengig. Der Aufbau
*& unten entspricht ECC 6.0; in SE18 -> IF_EX_INVOICE_UPDATE ->
*& CHANGE_AT_SAVE gegen das eigene Release pruefen.
*&---------------------------------------------------------------------*


*&---------------------------------------------------------------------*
*& Klassendefinition (lokale Konstanten und Hilfsmethode)
*& In SE19 als "lokale Typen" bzw. private Methoden der Implem.-Klasse.
*&---------------------------------------------------------------------*
CLASS zcl_im_inv_upd_bvtyp DEFINITION.

  PUBLIC SECTION.
    INTERFACES if_ex_invoice_update.

  PRIVATE SECTION.
    CONSTANTS:
      c_zlsch_q      TYPE dzlsch VALUE 'Q',      " Zahlweg laut Regel
      c_waers_eur    TYPE waers  VALUE 'EUR',    " Rechnungswaehrung
      c_bvtyp_eurq   TYPE dtaskey-bvtyp VALUE 'EURQ',  " Ziel-Partnerbanktyp
      c_vgart_rechng TYPE rbkp-vgart VALUE 'RD'. " RD = Rechnung, RS = Storno

    " Der Partnerbanktyp muss im Lieferantenstamm (LFBK) existieren,
    " sonst scheitert die Buchung bzw. spaetestens der Zahllauf.
    METHODS bankverbindung_vorhanden
      IMPORTING iv_lifnr         TYPE lifnr
                iv_bvtyp         TYPE dtaskey-bvtyp
      RETURNING VALUE(rv_exists) TYPE abap_bool.

    METHODS ist_cpd_lieferant
      IMPORTING iv_lifnr      TYPE lifnr
      RETURNING VALUE(rv_cpd) TYPE abap_bool.

    " Aenderung nur puffern - verbucht wird im Update-Task
    CLASS-DATA gt_protokoll TYPE STANDARD TABLE OF zfi_aend_prot WITH EMPTY KEY.

    METHODS protokoll_puffern
      IMPORTING iv_bukrs TYPE bukrs
                iv_lifnr TYPE lifnr
                iv_feld  TYPE fieldname
                iv_alt   TYPE clike
                iv_neu   TYPE clike
                iv_text  TYPE string.

ENDCLASS.


*&---------------------------------------------------------------------*
*& Implementierung
*&---------------------------------------------------------------------*
CLASS zcl_im_inv_upd_bvtyp IMPLEMENTATION.

  METHOD if_ex_invoice_update~change_at_save.
*"--------------------------------------------------------------------
*"  IMPORTING  im_rbkpv  TYPE mrm_rbkpv    " Rechnungskopf (Sicht)
*"             im_trtyp  TYPE trtyp        " H = Anlegen, V = Aendern
*"             ti_rseg   TYPE mmcr_trseg
*"             ti_drseg  TYPE mmcr_tdrseg
*"  CHANGING   ch_rbkpv  TYPE mrm_rbkpv    " Kopf, aenderbar
*"             ch_rseg   TYPE mmcr_trseg   " Positionen, aenderbar
*"--------------------------------------------------------------------

    DATA lv_lifnr TYPE lifnr.

*   ------------------------------------------------------------------
*   1) Anwendungsbereich eingrenzen
*   ------------------------------------------------------------------
*   Kein Storno automatisch veraendern
    CHECK ch_rbkpv-vgart = c_vgart_rechng.

*   Regel gilt fuer Kreditorenrechnungen mit Lieferant.
*   Bei abweichendem Zahlungsempfaenger (LIFRE) zaehlt dessen Stamm -
*   dort liegen auch die Bankverbindungen, die der Zahllauf zieht.
    lv_lifnr = COND #( WHEN ch_rbkpv-lifre IS NOT INITIAL
                       THEN ch_rbkpv-lifre
                       ELSE ch_rbkpv-lifnr ).
    CHECK lv_lifnr IS NOT INITIAL.

*   Einmallieferanten (CPD) haben keine Bankverbindung im Stamm,
*   die Bankdaten stehen am Beleg. Regel greift dort nicht.
    IF me->ist_cpd_lieferant( lv_lifnr ) = abap_true.
      RETURN.
    ENDIF.

*   ------------------------------------------------------------------
*   2) Regel pruefen: Zahlweg 'Q' UND Waehrung 'EUR'
*   ------------------------------------------------------------------
*   Bewusst nur der am Beleg gefuellte Zahlweg. LFB1-ZWELS ist eine
*   Liste ZULAESSIGER Zahlwege ('QUS...'), kein Einzelwert - daraus
*   laesst sich nicht ableiten, dass tatsaechlich mit Q gezahlt wird.
    CHECK ch_rbkpv-zlsch = c_zlsch_q.
    CHECK ch_rbkpv-waers = c_waers_eur.

*   Bereits korrekt gesetzt -> nichts tun (Idempotenz: CHANGE_AT_SAVE
*   kann bei Simulation/Pruefung mehrfach durchlaufen werden).
    CHECK ch_rbkpv-bvtyp <> c_bvtyp_eurq.

*   ------------------------------------------------------------------
*   3) Zielbankverbindung muss im Lieferantenstamm existieren
*   ------------------------------------------------------------------
    IF me->bankverbindung_vorhanden( iv_lifnr = lv_lifnr
                                     iv_bvtyp = c_bvtyp_eurq ) = abap_false.

*     Fehlender Partnerbanktyp ist ein Stammdatenthema. Den Beleg
*     deshalb nicht "irgendwie" durchlassen, sondern sperren und
*     protokollieren - sonst laeuft die Rechnung in einen Zahllauf,
*     der sie mangels Bankverbindung wieder ausschliesst.
      ch_rbkpv-zlspr = 'A'.                    " Zahlsperre

      me->protokoll_puffern(
        iv_bukrs = ch_rbkpv-bukrs
        iv_lifnr = lv_lifnr
        iv_feld  = 'BVTYP'
        iv_alt   = ch_rbkpv-bvtyp
        iv_neu   = c_bvtyp_eurq
        iv_text  = |Partnerbanktyp { c_bvtyp_eurq } fehlt in LFBK - Zahlsperre gesetzt| ).

      RETURN.
    ENDIF.

*   ------------------------------------------------------------------
*   4) Partnerbanktyp setzen
*   ------------------------------------------------------------------
    me->protokoll_puffern(
      iv_bukrs = ch_rbkpv-bukrs
      iv_lifnr = lv_lifnr
      iv_feld  = 'BVTYP'
      iv_alt   = ch_rbkpv-bvtyp
      iv_neu   = c_bvtyp_eurq
      iv_text  = |Regel ZLSCH={ c_zlsch_q } / WAERS={ c_waers_eur }| ).

    ch_rbkpv-bvtyp = c_bvtyp_eurq.

*   Kein COMMIT WORK, keine Dialogmeldung - MRRL und der EDI-Eingang
*   laufen ohne Bildschirm.

  ENDMETHOD.


*&---------------------------------------------------------------------*
*& Pruefung gegen LFBK
*&---------------------------------------------------------------------*
  METHOD bankverbindung_vorhanden.

    SELECT SINGLE @abap_true
           FROM lfbk
           INTO @rv_exists
           WHERE lifnr = @iv_lifnr
             AND bvtyp = @iv_bvtyp.

*   Im Sammellauf (ERS, EDI) laeuft die Methode je Beleg. Ergebnis in
*   einer statischen Hashtabelle puffern, wenn viele Belege mit
*   wenigen Lieferanten verarbeitet werden.

  ENDMETHOD.


*&---------------------------------------------------------------------*
*& Einmallieferant? Kontengruppe aus LFA1 gegen T077K pruefen
*&---------------------------------------------------------------------*
  METHOD ist_cpd_lieferant.

    DATA lv_xcpdk TYPE lfa1-xcpdk.

    SELECT SINGLE xcpdk FROM lfa1 INTO lv_xcpdk
           WHERE lifnr = iv_lifnr.

    rv_cpd = COND #( WHEN lv_xcpdk = 'X' THEN abap_true ELSE abap_false ).

  ENDMETHOD.


*&---------------------------------------------------------------------*
*& Protokolleintrag puffern (Verbuchung in CHANGE_IN_UPDATE)
*&---------------------------------------------------------------------*
  METHOD protokoll_puffern.

    APPEND VALUE zfi_aend_prot( bukrs   = iv_bukrs
                                lifnr   = iv_lifnr
                                feldnam = iv_feld
                                wert_alt = iv_alt
                                wert_neu = iv_neu
                                regel   = iv_text
                                uname   = sy-uname
                                datum   = sy-datum
                                uzeit   = sy-uzeit ) TO gt_protokoll.

  ENDMETHOD.


*&---------------------------------------------------------------------*
*& Uebrige Interface-Methoden - muessen existieren, bleiben leer
*&---------------------------------------------------------------------*
  METHOD if_ex_invoice_update~change_before_update.
  ENDMETHOD.

  METHOD if_ex_invoice_update~change_in_update.
*   Hier nur eigene Z-Tabellen verbuchen (gepuffertes Protokoll),
*   niemals RBKP/RSEG/BKPF/BSEG. Kein COMMIT WORK.
  ENDMETHOD.

  METHOD if_ex_invoice_update~accounting_item.
  ENDMETHOD.

ENDCLASS.


*&---------------------------------------------------------------------*
*& Test
*&---------------------------------------------------------------------*
*& 1. MIRO: Rechnung zu einer Bestellung, Reiter "Zahlung":
*&    Zahlweg Q, Belegwaehrung EUR -> sichern.
*&    Pruefen: SE16 RBKP, Feld BVTYP = 'EURQ'
*&    Pruefen: FB03 zum Folgebeleg, Kreditorenposition BSEG-BVTYP = 'EURQ'
*& 2. Gegenprobe Zahlweg U oder Waehrung CHF -> BVTYP bleibt unveraendert.
*& 3. Lieferant ohne Bankverbindung 'EURQ' in LFBK -> Zahlsperre 'A'
*&    im Kopf, Eintrag im Protokoll.
*& 4. Hintergrund: MRRL (ERS) bzw. Test-IDoc INVOIC ueber WE19 einspielen
*&    und dasselbe pruefen - dort faellt sofort auf, wenn im Coding doch
*&    eine Dialogmeldung oder ein CALL SCREEN steckt.
*&
*& Gleiche Regel fuer FI-Rechnungen (FB60):
*& INVOICE_UPDATE greift dort nicht. Dafuer Substitution GGB1,
*& Aufrufzeitpunkt 0002 (Belegposition):
*&   Bedingung : BSEG-KOART = 'K' AND BSEG-ZLSCH = 'Q' AND BKPF-WAERS = 'EUR'
*&   Substitution: BSEG-BVTYP = 'EURQ'
*& BVTYP muss dafuer in Tabelle GB01 (Boolean-Klasse 09) als
*& substituierbar freigeschaltet sein.
