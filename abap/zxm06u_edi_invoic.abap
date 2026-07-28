*&---------------------------------------------------------------------*
*& EDI-Eingangsrechnung INVOIC - Daten vor dem Belegaufbau korrigieren
*&
*& Prozesskette:
*&   IDoc INVOIC01/INVOIC02 -> WE20 Partnervereinbarung -> Prozesscode
*&   INVL -> FB IDOC_INPUT_INVOIC_MRM (Logistik-Rechnungspruefung)
*&        bzw. INVF -> IDOC_INPUT_INVOIC_FI (direkte FI-Buchung)
*&
*& Erweiterung: MRMH0002 "Logistik-Rechnungspruefung: EDI Eingangsrechnung"
*&   -> CMOD-Projekt anlegen, Erweiterung zuordnen, aktivieren
*&   -> Coding im zugehoerigen Include der Funktionsexits
*&
*& Der genaue Name der Exit-Komponente ist release-abhaengig. In SMOD
*& die Erweiterung MRMH0002 aufrufen und die Komponenten anzeigen lassen,
*& bevor Coding hinterlegt wird.
*&
*& Warum hier und nicht spaeter: Korrekturen an dieser Stelle wirken,
*& bevor aus dem IDoc ueberhaupt ein Rechnungsbeleg aufgebaut wird.
*& Fehlende Zuordnungen fuehren sonst zu Fehler-IDocs (Status 51), die
*& manuell in BD87 nachbearbeitet werden muessen.
*&---------------------------------------------------------------------*

  DATA: ls_e1edk01 TYPE e1edk01,
        ls_e1edp01 TYPE e1edp01,
        ls_e1edp19 TYPE e1edp19,
        lv_matnr   TYPE matnr,
        lv_ebeln   TYPE ebeln,
        lv_ebelp   TYPE ebelp.

  FIELD-SYMBOLS: <ls_idoc> TYPE edidd.

* ----------------------------------------------------------------------
* 1) Nur eigene Nachrichtenart / Partner bearbeiten
* ----------------------------------------------------------------------
  CHECK idoc_contrl-mestyp = 'INVOIC'.
  CHECK idoc_contrl-sndprn IN gr_partner.

* ----------------------------------------------------------------------
* 2) Segmente durchlaufen und anreichern
* ----------------------------------------------------------------------
  LOOP AT idoc_data ASSIGNING <ls_idoc>.

    CASE <ls_idoc>-segnam.

*     -- Kopfsegment: fehlende Waehrung / Zahlungsbedingung ergaenzen
      WHEN 'E1EDK01'.
        ls_e1edk01 = <ls_idoc>-sdata.
        IF ls_e1edk01-curcy IS INITIAL.
          SELECT SINGLE waers FROM lfm1 INTO ls_e1edk01-curcy
                 WHERE lifnr = gv_lifnr
                   AND ekorg = gv_ekorg.
          <ls_idoc>-sdata = ls_e1edk01.
        ENDIF.

*     -- Positionssegment: Lieferantenmaterialnummer in die eigene
*        Materialnummer uebersetzen (Info-Satz / Z-Zuordnungstabelle)
      WHEN 'E1EDP19'.
        ls_e1edp19 = <ls_idoc>-sdata.
        IF ls_e1edp19-qualf = '002'.       " Lieferantenmaterialnummer
          SELECT SINGLE matnr FROM zedi_matnr_zuord INTO lv_matnr
                 WHERE lifnr = gv_lifnr
                   AND idnlf = ls_e1edp19-idtnr.
          IF sy-subrc = 0.
            ls_e1edp19-qualf = '001'.      " eigene Materialnummer
            ls_e1edp19-idtnr = lv_matnr.
            <ls_idoc>-sdata  = ls_e1edp19.
          ENDIF.
        ENDIF.

*     -- Positionssegment: fehlenden Bestellbezug ueber den Lieferschein
*        ermitteln (haeufigster Grund fuer Fehler-IDocs)
      WHEN 'E1EDP01'.
        ls_e1edp01 = <ls_idoc>-sdata.
        IF ls_e1edp01-belnr IS INITIAL AND gv_vbeln_lief IS NOT INITIAL.
          SELECT SINGLE vgbel vgpos FROM lips
                 INTO ( lv_ebeln, lv_ebelp )
                 WHERE vbeln = gv_vbeln_lief
                   AND posnr = ls_e1edp01-posex.
          IF sy-subrc = 0.
            ls_e1edp01-belnr = lv_ebeln.
            ls_e1edp01-zeile = lv_ebelp.
            <ls_idoc>-sdata  = ls_e1edp01.
          ENDIF.
        ENDIF.

    ENDCASE.

  ENDLOOP.

* ----------------------------------------------------------------------
* 3) Was hier NICHT gehoert
* ----------------------------------------------------------------------
* - Betraege, Steuerbetraege und Mengen aus dem IDoc anpassen, damit die
*   Rechnung "durchgeht". Weicht der Lieferant von der Bestellung ab, ist
*   das ein fachlicher Vorgang: Rechnungssperre setzen (Customizing OMR6
*   Toleranzen) oder vorerfassen, damit die Fachabteilung entscheidet.
* - COMMIT WORK. Die Verbuchung steuert der Eingangsbaustein.
*
* Steuerung "buchen oder nur vorerfassen" haengt am EDI-Eingangsparameter
* (OMRY) je Buchungskreis/Lieferant - dort laesst sich ohne Coding
* einstellen, dass EDI-Rechnungen grundsaetzlich in die Vorerfassung
* laufen und erst nach Freigabe gebucht werden.
