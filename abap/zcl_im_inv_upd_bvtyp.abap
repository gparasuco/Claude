*&---------------------------------------------------------------------*
*& Partnerbanktyp EURQ setzen - Anbindung an die Aufrufpunkte
*&
*& Regel liegt in ZCL_FI_BVTYP_REGEL (signaturfrei, testbar).
*& Hier steht nur noch das Mapping "Belegfeld -> Regel -> Belegfeld".
*&
*& ACHTUNG Signaturen:
*& Die Parameternamen von IF_EX_INVOICE_UPDATE~CHANGE_AT_SAVE sind
*& release-abhaengig und werden hier NICHT geraten. Vor dem Einbau die
*& tatsaechliche Signatur im eigenen System ablesen:
*&
*&   SE18 -> BAdI INVOICE_UPDATE -> Reiter "Interface"
*&        -> Doppelklick auf CHANGE_AT_SAVE -> Parameterliste
*&   oder SE24 -> IF_EX_INVOICE_UPDATE -> Methoden -> Parameter
*&   oder SE80 -> Funktionsgruppe MRMI/MRMH -> Aufrufstelle des BAdIs
*&        im Debugger, dort ist sichtbar, was tatsaechlich uebergeben wird
*&
*& Entscheidend ist, welche Parameter CHANGING sind. Ist der
*& Rechnungskopf dort nur IMPORTING, laesst sich RBKP-BVTYP an dieser
*& Stelle nicht setzen - dann ist Variante B oder C zu verwenden.
*&---------------------------------------------------------------------*


*&---------------------------------------------------------------------*
*& Variante A - BAdI INVOICE_UPDATE, Methode CHANGE_AT_SAVE
*& Setzt RBKP-BVTYP direkt am Rechnungsbeleg der Rechnungspruefung.
*& Nur moeglich, wenn der Kopf im eigenen Release als CHANGING-Parameter
*& uebergeben wird. <kopf> unten durch den realen Parameter ersetzen.
*&---------------------------------------------------------------------*
METHOD if_ex_invoice_update~change_at_save.

  FIELD-SYMBOLS: <kopf> TYPE any.   " realen CHANGING-Parameter zuweisen

* Beispielhafte Anbindung - Feldzugriff bewusst generisch, damit das
* Coding unabhaengig davon ist, ob die Struktur RBKP, RBKPV oder
* MRM_RBKPV heisst:
  DATA: lv_zlsch TYPE dzlsch,
        lv_waers TYPE waers,
        lv_lifnr TYPE lifnr,
        lv_bvtyp TYPE bvtyp,
        lv_vgart TYPE rbkp-vgart,
        lv_lifre TYPE lifnr.

  ASSIGN COMPONENT 'VGART' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<vgart>).
  CHECK sy-subrc = 0 AND <vgart> = 'RD'.        " kein Storno

  ASSIGN COMPONENT 'ZLSCH' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<zlsch>).
  ASSIGN COMPONENT 'WAERS' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<waers>).
  ASSIGN COMPONENT 'LIFNR' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<lifnr>).
  ASSIGN COMPONENT 'LIFRE' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<lifre>).
  ASSIGN COMPONENT 'BVTYP' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<bvtyp>).

* Bei abweichendem Zahlungsempfaenger zaehlt dessen Stamm - dort liegen
* die Bankverbindungen, die der Zahllauf zieht.
  lv_lifnr = COND #( WHEN <lifre> IS NOT INITIAL THEN <lifre> ELSE <lifnr> ).

  DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln(
                   iv_zlsch         = CONV #( <zlsch> )
                   iv_waers         = CONV #( <waers> )
                   iv_lifnr         = lv_lifnr
                   iv_bvtyp_aktuell = CONV #( <bvtyp> ) ).

  IF ls_erg-anwenden = abap_true.
    <bvtyp> = ls_erg-bvtyp.
  ELSEIF ls_erg-sperren = abap_true.
    ASSIGN COMPONENT 'ZLSPR' OF STRUCTURE <kopf> TO FIELD-SYMBOL(<zlspr>).
    IF sy-subrc = 0.
      <zlspr> = 'A'.
    ENDIF.
  ENDIF.

* Kein COMMIT WORK, keine Dialogmeldung - MRRL und EDI-Eingang laufen
* ohne Bildschirm.

ENDMETHOD.


*&---------------------------------------------------------------------*
*& Variante B - Substitution auf BSEG-BVTYP  (EMPFEHLUNG)
*&
*& Wirkt auf den FI-Beleg, und zwar unabhaengig davon, ob er aus MIRO,
*& FB60, einer Schnittstelle oder einem Batch-Input stammt. Fuer den
*& Zahllauf ist ohnehin BSEG-BVTYP massgeblich, nicht RBKP-BVTYP.
*&
*& Anlage:
*&   GGB1 -> Finanzwesen -> Belegbuchung -> Belegposition (Zeitpunkt 0002)
*&   Bedingung  : BSEG-KOART = 'K' AND BSEG-ZLSCH = 'Q' AND BKPF-WAERS = 'EUR'
*&   Substitution: Exit U102 (oder direkt Konstante 'EURQ' auf BSEG-BVTYP)
*&   OBBH -> Substitution dem Buchungskreis zuordnen, Aktivierung 3
*&
*& Voraussetzung: BVTYP muss in Tabelle GB01 (Boolean-Klasse 09) als
*& substituierbar freigeschaltet sein. Ist es das nicht, schlaegt die
*& Substitution NICHT fehl - sie wirkt einfach nicht.
*&---------------------------------------------------------------------*
FORM u102.

  DATA lv_lifnr TYPE lifnr.

  CHECK bseg-koart = 'K'.

* Abweichender Zahlungsempfaenger (BSEG-EMPFB) hat Vorrang
  lv_lifnr = COND #( WHEN bseg-empfb IS NOT INITIAL
                     THEN bseg-empfb ELSE bseg-lifnr ).

  DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln(
                   iv_zlsch         = bseg-zlsch
                   iv_waers         = bkpf-waers
                   iv_lifnr         = lv_lifnr
                   iv_bvtyp_aktuell = bseg-bvtyp ).

  IF ls_erg-anwenden = abap_true.
    bseg-bvtyp = ls_erg-bvtyp.
  ELSEIF ls_erg-sperren = abap_true.
    bseg-zlspr = 'A'.
  ENDIF.

ENDFORM.


*&---------------------------------------------------------------------*
*& Variante C - BTE 00001120
*& Wenn die Substitution wegen GB01 nicht in Frage kommt.
*& Vorlage SAMPLE_PROCESS_00001120 kopieren, in FIBF registrieren.
*&---------------------------------------------------------------------*
FUNCTION z_process_00001120_bvtyp.
*"  IMPORTING VALUE(I_BKPF) LIKE BKPF STRUCTURE BKPF
*"  TABLES    T_BSEG STRUCTURE BSEG

  DATA ls_bseg TYPE bseg.

  CHECK i_bkpf-bukrs IN gr_bukrs.
  CHECK i_bkpf-stblg IS INITIAL.

  LOOP AT t_bseg INTO ls_bseg WHERE koart = 'K'.

    DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln(
                     iv_zlsch         = ls_bseg-zlsch
                     iv_waers         = i_bkpf-waers
                     iv_lifnr         = COND #( WHEN ls_bseg-empfb IS NOT INITIAL
                                                THEN ls_bseg-empfb ELSE ls_bseg-lifnr )
                     iv_bvtyp_aktuell = ls_bseg-bvtyp ).

    IF ls_erg-anwenden = abap_true.
      ls_bseg-bvtyp = ls_erg-bvtyp.
      MODIFY t_bseg FROM ls_bseg.
    ELSEIF ls_erg-sperren = abap_true.
      ls_bseg-zlspr = 'A'.
      MODIFY t_bseg FROM ls_bseg.
    ENDIF.

  ENDLOOP.

ENDFUNCTION.


*&---------------------------------------------------------------------*
*& Test
*&---------------------------------------------------------------------*
*& 1. ABAP Unit auf ZCL_FI_BVTYP_REGEL - prueft die Regel ohne Buchung.
*& 2. MIRO: Zahlweg Q, Belegwaehrung EUR, sichern.
*&    Pruefen: FB03 -> Kreditorenposition -> BSEG-BVTYP = 'EURQ'
*&    (bei Variante A zusaetzlich SE16 RBKP-BVTYP)
*& 3. Gegenprobe Zahlweg U oder Waehrung CHF -> BVTYP unveraendert.
*& 4. Lieferant ohne LFBK-Eintrag 'EURQ' -> Zahlsperre 'A' statt Ableitung.
*& 5. Hintergrund: MRRL (ERS) bzw. Test-IDoc INVOIC ueber WE19 -
*&    dort faellt sofort auf, wenn im Coding eine Dialogmeldung steckt.
