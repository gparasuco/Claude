*&---------------------------------------------------------------------*
*& BTE 00001120 - FI-Belegpositionen vor der Buchung aendern
*&
*& Anlage:
*&   1. FM SAMPLE_PROCESS_00001120 in eigene Funktionsgruppe kopieren,
*&      z.B. Z_PROCESS_00001120_RECHNUNG
*&   2. FIBF -> Einstellungen -> Prozess-Module -> ... der Anwendung des
*&      Kunden: Ereignis 00001120, Land/Anwendung leer, FB eintragen
*&   3. Optional Produkt anlegen (FIBF -> Einstellungen -> Produkte) und
*&      aktiv setzen - erlaubt spaeteres Abschalten ohne Transport
*&
*& Achtung: Das Event laeuft bei JEDER FI-Buchung im System, auch beim
*& Zahllauf, bei Abschlussbuchungen und bei Schnittstellen. Ohne harte
*& Eingrenzung am Anfang wirkt die Logik ueberall.
*&---------------------------------------------------------------------*
FUNCTION z_process_00001120_rechnung.
*"----------------------------------------------------------------------
*"*"Lokale Schnittstelle:
*"  IMPORTING
*"     VALUE(I_BKPF) LIKE  BKPF STRUCTURE  BKPF
*"  TABLES
*"      T_BSEG STRUCTURE  BSEG
*"----------------------------------------------------------------------

  DATA: ls_bseg  TYPE bseg,
        lv_kostl TYPE kostl.

* ----------------------------------------------------------------------
* 1) Eingrenzen: nur Kreditorenrechnungen der eigenen Buchungskreise
* ----------------------------------------------------------------------
  CHECK i_bkpf-bukrs IN gr_bukrs.          " Range aus TVARVC oder Z-Customizing
  CHECK i_bkpf-blart IN gr_blart.          " z.B. 'KR', 'RE'

* Nur im Hintergrund (Batch-Input, EDI, Schnittstelle) aktiv werden:
* CHECK sy-batch = 'X' OR sy-binpt = 'X'.

* Storno nie automatisch veraendern
  CHECK i_bkpf-stblg IS INITIAL.

* ----------------------------------------------------------------------
* 2) Positionen anpassen
* ----------------------------------------------------------------------
  LOOP AT t_bseg INTO ls_bseg.

*   -- a) Zuordnung aus der externen Rechnungsnummer ableiten,
*         damit der maschinelle Ausgleich (F.13) greift
    IF ls_bseg-zuonr IS INITIAL AND i_bkpf-xblnr IS NOT INITIAL.
      ls_bseg-zuonr = i_bkpf-xblnr.
    ENDIF.

*   -- b) Fehlende Kostenstelle aus dem Sachkontenstamm/Z-Tabelle ableiten
    IF ls_bseg-koart = 'S'                      " Sachkonto
       AND ls_bseg-kostl IS INITIAL
       AND ls_bseg-aufnr IS INITIAL
       AND ls_bseg-projk IS INITIAL.

      SELECT SINGLE kostl FROM zfi_kontierung INTO lv_kostl
             WHERE bukrs = i_bkpf-bukrs
               AND hkont = ls_bseg-hkont.
      IF sy-subrc = 0.
        ls_bseg-kostl = lv_kostl.
      ENDIF.
    ENDIF.

*   -- c) Zahlweg fuer Kreditorenpositionen vereinheitlichen
    IF ls_bseg-koart = 'K' AND ls_bseg-zlsch IS INITIAL.
      SELECT SINGLE zwels FROM lfb1 INTO ls_bseg-zlsch
             WHERE lifnr = ls_bseg-lifnr
               AND bukrs = i_bkpf-bukrs.
    ENDIF.

*   -- NICHT aendern: WRBTR, DMBTR, MWSKZ, HKONT, LIFNR.
*      Betrags-, Steuer- und Kontofelder sind zu diesem Zeitpunkt bereits
*      Bestandteil des abgestimmten Belegs. Aenderungen fuehren zu
*      Saldo- und Steuerdifferenzen (Meldung F5 702 / FF 707).

    MODIFY t_bseg FROM ls_bseg.

*   -- Protokoll puffern (Verbuchung ueber PERFORM ... ON COMMIT
*      oder BTE 00001030 "Beleg gebucht")
    PERFORM protokoll_puffern USING i_bkpf ls_bseg.

  ENDLOOP.

* Kein COMMIT WORK, kein Dialog, keine Ausnahme mit MESSAGE ... TYPE 'E'
* ohne RAISING - das bricht sonst laufende Sammelverarbeitungen ab.

ENDFUNCTION.
