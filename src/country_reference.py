import unicodedata
import csv

EU_LIST = "src\\data\\import\\Countries-and-territories-EU-Vocabularies-Publications-Office-of-the-EU-it.csv"


def country_iri(a2):
    """Restituisce la mappa dell'IRI di un paese a partire dal codice ISO 3166-1 alpha-2."""

    a2_to_a3 = {}
    with open(EU_LIST, encoding="utf-8") as f:
        a2_to_a3 = {r["ISO 3166-1 α-2"]: r["ISO 3166-1 α-3"] for r in csv.DictReader(f)}

    
    
    return a2_to_a3

COUNTRY_A2_TO_A3 = country_iri("ISO 3166-1 α-2")
COUNTRY_A2_TO_A3["XK"] = "XKX"
COUNTRY_A2_TO_A3["_Z"] = "_Z"
ISO_COUNTRY_CODES = {
    code.strip()
    for code in COUNTRY_A2_TO_A3.values()
    if (code or "").strip() not in {"", "_Z"}
}


def normalize_country_name(value):
    """Normalizza un codice alpha-2 per la ricerca nella mappa dei paesi."""
    normalized = unicodedata.normalize("NFC", str(value)).strip()
    return " ".join(normalized.split()).upper()



ITALIAN_REGION_CODES_BY_NAME = {
        'ABRUZZO': '13',
        'BASILICATA': '17',
        'CALABRIA': '18',
        'CAMPANIA': '15',
        'EMILIA-ROMAGNA': '08',
        'EMILIA ROMAGNA': '08',
        'FRIULI VENEZIA GIULIA': '06',
        'LAZIO': '12',
        'LIGURIA': '07',
        'LOMBARDIA': '03',
        'MARCHE': '11',
        'MOLISE': '14',
        'PIEMONTE': '01',
        'PUGLIA': '16',
        'SARDEGNA': '20',
        'SICILIA': '19',
        'TOSCANA': '09',
        'TRENTINO-ALTO ADIGE': '04',
        'TRENTINO ALTO ADIGE': '04',
        'UMBRIA': '10',
        "VALLE D'AOSTA": '02',
        'VENETO': '05',
        'PROVINCIA AUTONOMA DI BOLZANO': '04',
        'PROVINCIA AUTONOMA DI TRENTO': '04',
        'NON DISPONIBILE': '_Z',
}