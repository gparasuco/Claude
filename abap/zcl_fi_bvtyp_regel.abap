*&---------------------------------------------------------------------*
*& ZCL_FI_BVTYP_REGEL - Ableitungsregel Partnerbanktyp
*&
*& Regel: Zahlweg 'Q' UND Waehrung 'EUR' -> Partnerbanktyp 'EURQ'
*&
*& Bewusst OHNE Bezug zu einer Erweiterungs-Signatur: die Klasse kennt
*& nur Zahlweg, Waehrung und Lieferant. Dadurch
*&   - laesst sie sich mit ABAP Unit testen, ohne einen Beleg zu buchen,
*&   - ist sie aus jedem Aufrufpunkt verwendbar (BAdI INVOICE_UPDATE,
*&     Substitution, BTE, AC_DOCUMENT, Migrationsreport),
*&   - haengt sie nicht an release-abhaengigen Parameternamen.
*&
*& Im Aufrufpunkt bleibt damit nur noch das Mapping "Belegfeld -> Regel"
*& uebrig - genau der Teil, der je Erweiterung anders aussieht.
*&---------------------------------------------------------------------*
CLASS zcl_fi_bvtyp_regel DEFINITION PUBLIC FINAL CREATE PUBLIC.

  PUBLIC SECTION.

    CONSTANTS:
      c_zlsch TYPE dzlsch VALUE 'Q',
      c_waers TYPE waers  VALUE 'EUR',
      c_bvtyp TYPE bvtyp  VALUE 'EURQ'.

    TYPES:
      BEGIN OF ty_ergebnis,
        anwenden TYPE abap_bool,   " Regel greift, BVTYP setzen
        bvtyp    TYPE bvtyp,       " abgeleiteter Partnerbanktyp
        sperren  TYPE abap_bool,   " Zahlsperre setzen statt ableiten
        grund    TYPE string,      " Protokolltext
      END OF ty_ergebnis.

    CLASS-METHODS ermitteln
      IMPORTING iv_zlsch           TYPE dzlsch      " Zahlweg am Beleg
                iv_waers           TYPE waers       " Belegwaehrung
                iv_lifnr           TYPE lifnr       " Zahlungsempfaenger
                iv_bvtyp_aktuell   TYPE bvtyp OPTIONAL
      RETURNING VALUE(rs_ergebnis) TYPE ty_ergebnis.

  PRIVATE SECTION.

    TYPES:
      BEGIN OF ty_puffer,
        lifnr  TYPE lifnr,
        bvtyp  TYPE bvtyp,
        exists TYPE abap_bool,
      END OF ty_puffer.

    CLASS-DATA gt_puffer TYPE HASHED TABLE OF ty_puffer
                         WITH UNIQUE KEY lifnr bvtyp.

    CLASS-METHODS bankverbindung_vorhanden
      IMPORTING iv_lifnr         TYPE lifnr
                iv_bvtyp         TYPE bvtyp
      RETURNING VALUE(rv_exists) TYPE abap_bool.

    CLASS-METHODS ist_cpd_lieferant
      IMPORTING iv_lifnr      TYPE lifnr
      RETURNING VALUE(rv_cpd) TYPE abap_bool.

ENDCLASS.


CLASS zcl_fi_bvtyp_regel IMPLEMENTATION.

  METHOD ermitteln.

    rs_ergebnis-anwenden = abap_false.

*   ------------------------------------------------------------------
*   Regelbedingung
*   ------------------------------------------------------------------
*   Nur der am Beleg gefuellte Zahlweg zaehlt. LFB1-ZWELS ist eine Liste
*   ZULAESSIGER Zahlwege ('QUS'), kein Einzelwert - ein CS 'Q' darauf
*   wuerde die Regel auf jede Rechnung anwenden, bei der Q erlaubt ist.
    IF iv_zlsch <> c_zlsch OR iv_waers <> c_waers.
      RETURN.
    ENDIF.

    CHECK iv_lifnr IS NOT INITIAL.

*   Bereits korrekt gesetzt -> nichts tun. Wichtig, weil der Aufrufpunkt
*   bei Simulation/Pruefung mehrfach durchlaufen werden kann.
    IF iv_bvtyp_aktuell = c_bvtyp.
      RETURN.
    ENDIF.

*   Einmallieferant: Bankdaten stehen am Beleg, nicht im Stamm.
    IF ist_cpd_lieferant( iv_lifnr ) = abap_true.
      RETURN.
    ENDIF.

*   ------------------------------------------------------------------
*   Zielbankverbindung muss im Lieferantenstamm existieren
*   ------------------------------------------------------------------
    IF bankverbindung_vorhanden( iv_lifnr = iv_lifnr
                                 iv_bvtyp = c_bvtyp ) = abap_false.
*     Fehlender Partnerbanktyp ist ein Stammdatenthema. Den Beleg nicht
*     ohne BVTYP durchlassen - er wuerde im Zahllauf wieder ausgesteuert.
      rs_ergebnis-sperren = abap_true.
      rs_ergebnis-grund   = |Partnerbanktyp { c_bvtyp } fehlt in LFBK zu Lieferant { iv_lifnr }|.
      RETURN.
    ENDIF.

*   ------------------------------------------------------------------
*   Ergebnis
*   ------------------------------------------------------------------
    rs_ergebnis-anwenden = abap_true.
    rs_ergebnis-bvtyp    = c_bvtyp.
    rs_ergebnis-grund    = |Regel ZLSCH={ c_zlsch } / WAERS={ c_waers }: | &&
                           |BVTYP { iv_bvtyp_aktuell } -> { c_bvtyp }|.

  ENDMETHOD.


  METHOD bankverbindung_vorhanden.

    DATA ls_puffer TYPE ty_puffer.

*   Im Sammellauf (ERS, EDI, VF04) laeuft die Regel je Beleg -
*   Ergebnis puffern statt je Aufruf zu selektieren.
    READ TABLE gt_puffer INTO ls_puffer
         WITH TABLE KEY lifnr = iv_lifnr bvtyp = iv_bvtyp.
    IF sy-subrc = 0.
      rv_exists = ls_puffer-exists.
      RETURN.
    ENDIF.

    SELECT SINGLE @abap_true FROM lfbk INTO @rv_exists
           WHERE lifnr = @iv_lifnr
             AND bvtyp = @iv_bvtyp.

    INSERT VALUE #( lifnr  = iv_lifnr
                    bvtyp  = iv_bvtyp
                    exists = rv_exists ) INTO TABLE gt_puffer.

  ENDMETHOD.


  METHOD ist_cpd_lieferant.

    DATA lv_xcpdk TYPE lfa1-xcpdk.

    SELECT SINGLE xcpdk FROM lfa1 INTO lv_xcpdk
           WHERE lifnr = iv_lifnr.

    rv_cpd = COND #( WHEN lv_xcpdk = 'X' THEN abap_true ELSE abap_false ).

  ENDMETHOD.

ENDCLASS.


*&---------------------------------------------------------------------*
*& ABAP Unit - laeuft ohne Beleg und ohne Buchung
*& Voraussetzung: Testlieferant mit LFBK-Eintrag 'EURQ' im Testsystem,
*& oder Test-Double fuer die beiden SELECTs (ABAP 7.5+: CDS Test Double
*& Framework bzw. Auslagerung der Selects in ein injizierbares Interface).
*&---------------------------------------------------------------------*
CLASS ltcl_bvtyp_regel DEFINITION FOR TESTING
                       DURATION SHORT RISK LEVEL HARMLESS.

  PRIVATE SECTION.
    METHODS greift_bei_q_und_eur      FOR TESTING.
    METHODS greift_nicht_bei_and_zlsch FOR TESTING.
    METHODS greift_nicht_bei_and_waers FOR TESTING.
    METHODS idempotent                 FOR TESTING.

ENDCLASS.

CLASS ltcl_bvtyp_regel IMPLEMENTATION.

  METHOD greift_bei_q_und_eur.
    DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln( iv_zlsch = 'Q'
                                                  iv_waers = 'EUR'
                                                  iv_lifnr = '0000100001' ).
    cl_abap_unit_assert=>assert_true( ls_erg-anwenden ).
    cl_abap_unit_assert=>assert_equals( act = ls_erg-bvtyp exp = 'EURQ' ).
  ENDMETHOD.

  METHOD greift_nicht_bei_and_zlsch.
    DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln( iv_zlsch = 'U'
                                                  iv_waers = 'EUR'
                                                  iv_lifnr = '0000100001' ).
    cl_abap_unit_assert=>assert_false( ls_erg-anwenden ).
  ENDMETHOD.

  METHOD greift_nicht_bei_and_waers.
    DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln( iv_zlsch = 'Q'
                                                  iv_waers = 'CHF'
                                                  iv_lifnr = '0000100001' ).
    cl_abap_unit_assert=>assert_false( ls_erg-anwenden ).
  ENDMETHOD.

  METHOD idempotent.
    DATA(ls_erg) = zcl_fi_bvtyp_regel=>ermitteln( iv_zlsch         = 'Q'
                                                  iv_waers         = 'EUR'
                                                  iv_lifnr         = '0000100001'
                                                  iv_bvtyp_aktuell = 'EURQ' ).
    cl_abap_unit_assert=>assert_false( ls_erg-anwenden ).
  ENDMETHOD.

ENDCLASS.
