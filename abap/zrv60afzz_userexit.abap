*&---------------------------------------------------------------------*
*& SD-Faktura: Kopf- und Positionsfelder vor dem Sichern setzen
*&
*& Include RV60AFZZ (SAP-Standard-Userexit-Include, Modifikation ohne
*& Registrierung). Greift in VF01, VF04 (Sammellauf, Report SDBILLDL),
*& VF06 (Batch) und beim Rechnungssplit.
*&
*& Verwandte Includes:
*&   RV60AFZB - USEREXIT_NUMBER_RANGE (Nummernkreis/Belegart)
*&   RV60AFZC - USEREXIT_PRINT_HEAD / _ITEM (Formularaufbereitung)
*&   VOFM     - Kopierroutinen Lieferung -> Faktura (Datentransport)
*&---------------------------------------------------------------------*

FORM userexit_fill_vbrk_vbrp USING us_vbrk TYPE vbrk
                                   us_vbrp TYPE vbrp.

  DATA: lv_zterm TYPE dzterm.

* ----------------------------------------------------------------------
* Eingrenzen: nur eigene Fakturaarten und Verkaufsorganisationen
* ----------------------------------------------------------------------
  CHECK us_vbrk-fkart IN gr_fkart.
  CHECK us_vbrk-vkorg IN gr_vkorg.

* ----------------------------------------------------------------------
* Kopf: Zahlungsbedingung aus dem Kundenstamm nachziehen,
*       wenn der Auftrag keine mitgegeben hat
* ----------------------------------------------------------------------
  IF us_vbrk-zterm IS INITIAL AND us_vbrk-kunrg IS NOT INITIAL.
    SELECT SINGLE zterm FROM knvv INTO lv_zterm
           WHERE kunnr = us_vbrk-kunrg
             AND vkorg = us_vbrk-vkorg
             AND vtweg = us_vbrk-vtweg
             AND spart = us_vbrk-spart.
    IF sy-subrc = 0.
      us_vbrk-zterm = lv_zterm.
    ENDIF.
  ENDIF.

* Zuordnung fuer den spaeteren maschinellen Ausgleich fuellen
  IF us_vbrk-zuonr IS INITIAL.
    us_vbrk-zuonr = us_vbrk-xblnr.
  ENDIF.

* ----------------------------------------------------------------------
* Position: eigenes Kennzeichen / Referenzfeld setzen
* ----------------------------------------------------------------------
  IF us_vbrp-aubel IS NOT INITIAL.
    us_vbrp-zzauftragsref = |{ us_vbrp-aubel }/{ us_vbrp-aupos }|.
  ENDIF.

* ----------------------------------------------------------------------
* Hinweise
* ----------------------------------------------------------------------
* - Preise und Konditionen NICHT hier veraendern. Preisfindung gehoert in
*   Konditionssaetze, Konditionsarten und VOFM-Formeln - sonst weicht die
*   Faktura von der Konditionsanalyse ab und ist nicht mehr erklaerbar.
* - Der Userexit laeuft je Position. Stammdaten puffern, im Sammellauf
*   sind das schnell zehntausende Aufrufe.
* - Kein COMMIT WORK, keine Dialogmeldung - VF04/VF06 laufen im
*   Hintergrund und wuerden haengen bleiben.
* - Felder, die den Rechnungssplit beeinflussen (VBRK-Kopffelder), erst
*   nach Abstimmung aendern: sie wirken auf die Splitkriterien in der
*   Kopierroutine zurueck.

ENDFORM.
