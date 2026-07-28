*&---------------------------------------------------------------------*
*& Substitutions-Exit im Formpool RGGBS000
*&
*& Anlage:
*&   1. Include ZGGBS000 (oder direkt RGGBS000 modifizieren, je nach
*&      Hauskonvention) - Formpool-Zuordnung pruefen in GCX2,
*&      Anwendungsbereich GBLS -> RGGBS000
*&   2. Exit in GET_EXIT_TITLES bekannt machen
*&   3. GGB1 -> Finanzwesen -> Belegbuchung -> Belegposition:
*&      Substitutionsschritt anlegen, Exit U100 zuordnen
*&   4. OBBH: Substitution dem Buchungskreis zuordnen, Aktivierung 3
*&
*& Vorteil gegenueber BTE: Regel und Bedingung sind im Customizing
*& sichtbar, transportierbar und ohne Debugging nachvollziehbar.
*&---------------------------------------------------------------------*

*---------------------------------------------------------------------*
* Exit-Verzeichnis
*---------------------------------------------------------------------*
FORM get_exit_titles TABLES etab.

  DATA: BEGIN OF exits OCCURS 50,
          name(5)   TYPE c,
          param     LIKE c_exit_param_none,
          title(60) TYPE c,
        END OF exits.

  exits-name  = 'U100'.
  exits-param = c_exit_param_field.        " Feld-Exit: substituiert genau ein Feld
  exits-title = text-100.                  " 'Zuordnung aus Rechnungsnummer ableiten'
  APPEND exits.

  exits-name  = 'U101'.
  exits-param = c_exit_param_class.        " Klassen-Exit: kompletter Beleg
  exits-title = text-101.                  " 'Kontierung Eingangsrechnung ableiten'
  APPEND exits.

  CALL FUNCTION 'G_GET_EXIT_TITLES'
    TABLES
      etab = etab
      itab = exits.

ENDFORM.

*---------------------------------------------------------------------*
* U100 - Feld-Exit, Aufrufzeitpunkt 0002 (Belegposition)
* Substituiertes Feld: BSEG-ZUONR
*---------------------------------------------------------------------*
FORM u100 USING b_result.

  " Bei einem Feld-Exit steht das Ergebnis in B_RESULT und wird vom
  " Substitutionsrahmen in das im GGB1 hinterlegte Feld uebernommen.
  " Zugriff auf die Belegdaten ueber die globalen Strukturen BKPF/BSEG.

  IF bkpf-xblnr IS NOT INITIAL.
    b_result = bkpf-xblnr.
    CONDENSE b_result NO-GAPS.
  ELSE.
    b_result = bseg-zuonr.                 " unveraendert lassen
  ENDIF.

ENDFORM.

*---------------------------------------------------------------------*
* U101 - Klassen-Exit, Aufrufzeitpunkt 0002 (Belegposition)
* Setzt mehrere Felder der Position gleichzeitig.
*---------------------------------------------------------------------*
FORM u101.

  DATA: lv_kostl TYPE kostl,
        lv_prctr TYPE prctr.

  " Nur Kreditorenrechnungen
  CHECK bkpf-blart = 'KR' OR bkpf-blart = 'RE'.

  " Kontierung fuer Sachkontenpositionen ohne CO-Objekt ableiten
  IF bseg-koart = 'S'
     AND bseg-kostl IS INITIAL
     AND bseg-aufnr IS INITIAL.

    SELECT SINGLE kostl prctr FROM zfi_kontierung
           INTO ( lv_kostl, lv_prctr )
           WHERE bukrs = bkpf-bukrs
             AND hkont = bseg-hkont.

    IF sy-subrc = 0.
      bseg-kostl = lv_kostl.
      bseg-prctr = lv_prctr.
    ENDIF.
  ENDIF.

  " Hinweis: Substituierbare Felder sind ueber Tabelle GB01
  " (Boolean-Klasse 09) eingeschraenkt. Ein Feld, das dort als
  " "nicht substituierbar" gekennzeichnet ist, wird stillschweigend
  " ignoriert - die Substitution schlaegt nicht fehl, sie wirkt nur nicht.
  " Freischalten in GB01 ist moeglich, aber ein bewusster Eingriff:
  " damit werden auch Betrags- und Steuerfelder substituierbar.

ENDFORM.
