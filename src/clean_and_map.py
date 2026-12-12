"""Pulizia e normalizzazione dei dataset SCU prima della pubblicazione.

Convenzioni:
- ogni funzione lavora su una copia e non modifica il DataFrame ricevuto;
- il valore 'Tutti' (prodotto dalla ricodifica per k-anonimato) passa invariato;
- un valore non previsto in un vocabolario chiuso e' un errore, non un NaN.
"""
import logging
import os

import numpy as np
import pandas as pd

from country_reference import (
    #COUNTRY_CODES_BY_NAME,
    COUNTRY_A2_TO_A3,
    ITALIAN_REGION_CODES_BY_NAME,
    normalize_country_name,
    ISO_COUNTRY_CODES
)

logger = logging.getLogger("MainPipeline")

GENERALIZED = "Tutti"
MEASURE_PREFIX = "num_"
CITIZENSHIP_COL = "cittadinanza"
CITIZENSHIP_CLASS_COL = "classe_cittadinanza"

# Codici ISTAT del vocabolario education-level di schema.gov.it
# (EST e' un codice locale per "conseguito all'estero").
EDUCATION_CODES = {
    "Nessun Titolo di Studio": "CTS_0",
    "Scuola primaria": "CTS_1",
    "Diploma di scuola secondaria di 1° grado": "CTS_2",
    "Diploma di scuola secondaria di 2° grado": "CTS_3",
    "Laurea triennale": "CTS_6",
    "Laurea specialistica o magistrale": "CTS_7",
    "Conseguito all'estero e non riconosciuto in Italia": "_U",
}

RECOGNITION_CODES = {
    "1": "Conseguito in Italia",
    "2": "Conseguito all'estero e riconosciuto in Italia",
    "3": "Conseguito all'estero e non riconosciuto in Italia",
}

# Codici CPV-AP_IT: 1 = Maschio, 2 = Femmina, 9 = N.D.
GENDER_CODES = {
    "UOMO": "M", "MASCHILE": "M", "M": "M", "MASCHIO": "M", "1": "M",
    "DONNA": "F", "FEMMINA": "F", "F": "F", "FEMALE": "F", "2": "F",
    "NON DICHIARATO": "9","9": "9",
}

BOOLEAN_VALUES = {
    "SI": "true", "SÌ": "true", "1": "true", "TRUE": "true",
    "NO": "false", "0": "false", "FALSE": "false",
}
# colonna booleana -> valore da usare se la cella e' vuota (None = errore/vuoto)
BOOLEAN_COLUMNS = {"gmo": "false"}

CITIZENSHIP_CLASSES = {
    "UE": "UE",
    "EXTRA UE": "EXTRA UE",
    "NON DEFINITO": "Non Definito",
}

EU_CITIZENSHIP_COUNTRIES = {
    "AUSTRIA", "BELGIO", "BULGARIA", "CIPRO", "CROAZIA", "DANIMARCA",
    "ESTONIA", "FINLANDIA", "FRANCIA", "GERMANIA", "GRECIA", "IRLANDA",
    "EIRE", "ITALIA", "LETTONIA", "LITUANIA", "LUSSEMBURGO", "MALTA",
    "PAESI BASSI", "POLONIA", "PORTOGALLO", "REPUBBLICA CECA", "ROMANIA",
    "SLOVACCHIA", "SLOVENIA", "SPAGNA", "SVEZIA", "UNGHERIA",
}

# Normalizza le descrizioni testuali del CSV (anche con varianti di spazi/apostrofi)
# verso i codici canonici AMB_01..AMB_14 prima della k-anonimizzazione.
AMBITION_TO_CODE = {
    "sostegno, inclusione e partecipazione delle persone fragili nella vita sociale e culturale del paese": "AMB_01",
    "crescita della resilienza delle comunità": "AMB_02",
    "rafforzamento della coesione sociale, anche attraverso l'incontro tra diverse generazioni e l'avvicinamento dei cittadini alle istituzioni": "AMB_03",
    "tutela del diritto alla salute per favorire l'accesso ai servizi e garantire l'autonomia e il benessere delle persone": "AMB_04",
    "tutela, valorizzazione, promozione e fruibilità dei beni artistici, culturali e ambientali": "AMB_05",
    "contrasto alla illegalità, alla violenza e alle dipendenze, anche attraverso attività di prevenzione e di educazione": "AMB_06",
    "accessibilità alla educazione scolastica, con particolare riferimento alle aree d'emergenza educativa e benessere nelle scuole": "AMB_07",
    "diffusione della cultura dello sport e promozione dell'attività motoria, al fine di migliorare la vita delle persone favorendo l'integrazione sociale": "AMB_08",
    "gestione, manutenzione, tutela e valorizzazione del territorio, con particolare riferimento alle aree caratterizzate da rischio sismico, dissesto idrogeologico e da consumo del suolo": "AMB_09",
    "promozione della cultura italiana all'estero e sostegno alle comunità di italiani all'estero": "AMB_10",
    "promozione della pace e diffusione della cultura dei diritti e loro tutela, anche per la riduzione delle ineguaglianze e delle discriminazioni": "AMB_11",
    "recupero e valorizzazione delle piccole comunità e sviluppo di quelle rurali anche attraverso l'utilizzo degli strumenti dell'agricoltura sociale": "AMB_12",
    "riqualificazione delle periferie e delle aree degradate delle città": "AMB_13",
    "tutela e valorizzazione delle risorse naturali, della biodiversità, degli ecosistemi e degli animali attraverso modelli sostenibili di consumo e sviluppo": "AMB_14",
}




# --------------------------------------------------------------------------
# Utilita'
# --------------------------------------------------------------------------

def _require_column(df, column):
    if column not in df.columns:
        raise KeyError(f"Colonna '{column}' non trovata nel DataFrame.")


def _text(series):
    """Stringa senza spazi ai bordi; le celle vuote diventano NA."""
    return series.astype("string").str.strip().replace("", pd.NA)


def _is_generalized(upper_values):
    """True dove il valore e' 'TUTTI'. Mai NA, quindi sicuro come maschera."""
    return upper_values.fillna("").eq("TUTTI")


def _measure_columns(df):
    return [c for c in df.columns if c.startswith(MEASURE_PREFIX)]


def _map_labels(df, column, mapping, *, what, key_func=None):
    """Sostituisce le etichette con i codici.

    'Tutti' passa invariato; ogni altro valore non mappato (celle vuote
    comprese) e' un errore, cosi' un'etichetta nuova non diventa un NaN
    silenzioso nel CSV pubblicato.
    """
    _require_column(df, column)
    result = df.copy()
    values = _text(result[column])
    keys = values if key_func is None else values.map(key_func, na_action="ignore")
    mapped = keys.map(mapping)
    generalized = _is_generalized(values.str.upper())

    unmapped = mapped.isna() & ~generalized
    if unmapped.any():
        unexpected = sorted(values[unmapped].fillna("<vuoto>").unique())
        raise ValueError(f"Valori non previsti per {column} ({what}): {unexpected}")

    result[column] = mapped.mask(generalized, GENERALIZED).astype("string")
    return result


# --------------------------------------------------------------------------
# Normalizzazioni per colonna
# --------------------------------------------------------------------------

def normalize_education_level(df, column_name="titolo_studio"):
    """Sostituisce le etichette del titolo di studio con i codici ISTAT."""
    return _map_labels(df, column_name, EDUCATION_CODES, what="titolo di studio")


def normalize_countries(df, column_name="nazione_sede"):
    """Converte i codici alpha-2 delle nazioni nei corrispondenti alpha-3."""
    return _map_labels(
        df, column_name, COUNTRY_A2_TO_A3,
        what="nazione_sede", key_func=normalize_country_name,
    )


def clean_and_normalize_gender(df, gender_col="sesso"):
    """Normalizza il sesso verso i codici CPV-AP_IT (1, 2, 9)."""
    _require_column(df, gender_col)
    result = df.copy()
    values = _text(result[gender_col]).str.upper()
    codes = values.map(GENDER_CODES)
    generalized = _is_generalized(values)

    unknown = codes.isna() & values.notna() & ~generalized
    if unknown.any():
        logger.warning(
            "Valori di %s non riconosciuti, impostati a 9 (N.D.): %s",
            gender_col, sorted(values[unknown].unique()),
        )
    result[gender_col] = codes.fillna("9").mask(generalized, GENERALIZED).astype("string")
    return result


def map_territory_to_clv(df, region_col="Regione", unmapped_value="00"):
    """Mappa le denominazioni regionali sui codici ISTAT CLV-AP_IT.

    E' idempotente: un valore gia' convertito in codice resta com'e', cosi'
    una seconda chiamata sulla stessa colonna non lo trasforma in 'non mappato'.
    """
    _require_column(df, region_col)
    result = df.copy()
    names = (
        _text(result[region_col])
        .str.upper()
        .str.replace(r"\s+", " ", regex=True)
    )
    generalized = _is_generalized(names)
    already_coded = names.isin(
        {*ITALIAN_REGION_CODES_BY_NAME.values(), unmapped_value}
    )

    codes = names.map(ITALIAN_REGION_CODES_BY_NAME)
    codes = codes.mask(already_coded, names)
    if unmapped_value is not None:
        codes = codes.mask(codes.isna() & ~generalized, unmapped_value)
    result[region_col] = codes.mask(generalized, GENERALIZED).astype("string")
    return result


def normalize_boolean_column(df, column, null_value=None):
    """Converte indicatori si/no nei valori lessicali di xsd:boolean."""
    _require_column(df, column)
    result = df.copy()
    values = _text(result[column]).str.upper()
    normalized = values.map(BOOLEAN_VALUES)
    generalized = _is_generalized(values)

    # La validazione va fatta PRIMA di riempire i vuoti, altrimenti un valore
    # sconosciuto verrebbe sostituito da null_value e passerebbe inosservato.
    invalid = values.notna() & normalized.isna() & ~generalized
    if invalid.any():
        unexpected = sorted(values[invalid].unique().tolist())
        raise ValueError(f"Valori non validi per {column} (xsd:boolean): {unexpected}")

    normalized = normalized.mask(generalized, GENERALIZED)
    if null_value is not None:
        normalized = normalized.fillna(null_value)
    result[column] = normalized.astype("string")
    return result


def normalize_year_column(df, column):
    """Normalizza gli anni come stringhe di quattro cifre (xsd:gYear)."""
    _require_column(df, column)
    result = df.copy()
    values = _text(result[column])
    generalized = _is_generalized(values.str.upper())

    to_check = values[values.notna() & ~generalized]
    numeric = pd.to_numeric(to_check, errors="coerce")
    invalid = numeric.isna() | (numeric % 1 != 0) | ~numeric.between(1000, 9999)
    if invalid.any():
        unexpected = to_check[invalid].unique().tolist()
        raise ValueError(f"Valori non validi per {column} (xsd:gYear): {unexpected}")

    years = pd.Series(pd.NA, index=df.index, dtype="string")
    years.loc[to_check.index] = numeric.astype("Int64").astype("string")
    years.loc[generalized] = GENERALIZED
    result[column] = years
    return result

def normalize_ambito_azione_column(df, column="ambito_azione"):
    """Normalizza le ambizioni verso i codici AMB_01..AMB_14."""
    _require_column(df, column)
    result = df.copy()
    values = _text(result[column]).str.lower().str.replace("’", "'", regex=False)
    generalized = _is_generalized(values.str.upper())

    normalized = (
            values.astype(str)
            .str.strip()
            .str.lower()
            .str.rstrip(".")
            .str.replace("’", "'", regex=False)
            .str.replace(r"\s+", " ", regex=True)
            .str.replace(r"'\s+", "'", regex=True)
        )

    mapped = normalized.map(AMBITION_TO_CODE)
    unmapped = mapped.isna() & ~generalized
    if unmapped.any():
        unexpected = sorted(values[unmapped].unique().tolist())
        raise ValueError(f"Valori non previsti per {column} (ambizione): {unexpected}")

    result[column] = mapped.mask(generalized, GENERALIZED).astype("string")
    return result

def classify_citizenship(
    df,
    citizenship_col=CITIZENSHIP_COL,
    class_col=CITIZENSHIP_CLASS_COL,
):
    """Sostituisce la cittadinanza con la classe UE / EXTRA UE.

    La riaggregazione dei conteggi avviene nel passaggio finale comune.
    """
    _require_column(df, citizenship_col)
    values = _text(df[citizenship_col]).str.upper()

    category = pd.Series("EXTRA UE", index=df.index, dtype="string")
    category.loc[values.isin(EU_CITIZENSHIP_COUNTRIES)] = "UE"
    category.loc[values.fillna("NON DEFINITO").eq("NON DEFINITO")] = "Non Definito"
    category.loc[_is_generalized(values)] = GENERALIZED

    position = df.columns.get_loc(citizenship_col)
    result = df.drop(columns=[citizenship_col])
    result.insert(position, class_col, category)
    return result


def validate_citizenship_category(df, column=CITIZENSHIP_CLASS_COL):
    """Verifica i valori del vocabolario della classe di cittadinanza."""
    _require_column(df, column)
    result = df.copy()
    values = _text(result[column]).str.upper()
    canonical = values.map(CITIZENSHIP_CLASSES)

    unexpected = values[canonical.isna() & values.notna()]
    if not unexpected.empty:
        raise ValueError(
            "Valori non validi per la categoria di cittadinanza: "
            f"{sorted(unexpected.unique())}"
        )
    result[column] = canonical.astype("string")
    return result


# --------------------------------------------------------------------------
# Bandi e aggregazione
# --------------------------------------------------------------------------

def load_bando_renames(mapping_path):
    """Carica la mappa di rinomina dei bandi ('nome originale;nome rinominato')."""
    renames = {}
    with open(mapping_path, encoding="utf-8-sig") as mapping_file:
        for line_number, line in enumerate(mapping_file, start=1):
            line = line.rstrip("\r\n")
            if not line:
                continue
            if line.count(";") != 1:
                raise ValueError(
                    f"Rinomina bando non valida alla riga {line_number}: "
                    "atteso 'nome originale;nome rinominato'."
                )
            source_name, renamed_name = (v.strip() for v in line.split(";", maxsplit=1))
            if not source_name or not renamed_name:
                raise ValueError(
                    f"Rinomina bando non valida alla riga {line_number}: "
                    "nome originale e rinominato sono obbligatori."
                )
            previous = renames.get(source_name)
            if previous is not None and previous != renamed_name:
                raise ValueError(f"Il bando {source_name!r} ha rinomine in conflitto.")
            renames[source_name] = renamed_name

    if not renames:
        raise ValueError(f"Nessuna rinomina bando trovata in {mapping_path}.")
    return renames


def rename_bandi(df, renames):
    """Rinomina i bandi (la somma delle righe che coincidono e' nel passaggio finale)."""
    if "bando" not in df.columns:
        return df
    result = df.copy()
    result["bando"] = result["bando"].map(renames).fillna(result["bando"])
    return result


def aggregate_measures(df):
    """Somma le misure (colonne num_*) sulle righe con le stesse dimensioni.

    Dopo le normalizzazioni piu' etichette possono coincidere nello stesso
    codice (es. 'M' e 'UOMO'): senza questo passaggio il cubo conterrebbe
    osservazioni duplicate.
    """
    measures = _measure_columns(df)
    result = df.copy()
    for column in measures:
        result[column] = pd.to_numeric(result[column], errors="raise")

    dimensions = [c for c in result.columns if c not in measures]
    if not dimensions or not result.duplicated(subset=dimensions).any():
        return result
    if not measures:
        raise ValueError(
            "Righe duplicate nel dataset e nessuna misura 'num_*' da sommare."
        )
    grouped = result.groupby(dimensions, as_index=False, dropna=False)[measures].sum()
    return grouped.loc[:, df.columns]


def _measure_totals(df):
    return {c: pd.to_numeric(df[c], errors="raise").sum() for c in _measure_columns(df)}


# --------------------------------------------------------------------------
# Orchestrazione
# --------------------------------------------------------------------------

def clean_and_normalize_dataset(
    df,
    gender_col="sesso",
    region_col="regione",
    region_unmapped_value="00",
    bando_renames=None,
):
    """Pulisce e normalizza un dataset.

    Ordine: rinomina bandi, normalizzazione colonna per colonna, poi un'unica
    riaggregazione finale con controllo dei totali.
    """
    totals_before = _measure_totals(df)

    if bando_renames:
        df = rename_bandi(df, bando_renames)

    if gender_col is not None:
        df = clean_and_normalize_gender(df, gender_col)

    # Ogni colonna regione una sola volta (prima 'regione_sede' veniva mappata
    # due volte, e la seconda passata cancellava i codici).
    region_columns = [region_col] if region_col is not None else []
    if "regione_sede" in df.columns and "regione_sede" not in region_columns:
        region_columns.append("regione_sede")
    for column in region_columns:
        df = map_territory_to_clv(df, column, unmapped_value=region_unmapped_value)

    if "nazione_sede" in df.columns:
        df = normalize_countries(df)

    if "ambito_azione" in df.columns:
        df = normalize_ambito_azione_column(df, "ambito_azione")

    for column, null_value in BOOLEAN_COLUMNS.items():
        if column in df.columns:
            df = normalize_boolean_column(df, column, null_value=null_value)

    if "titolo_studio" in df.columns:
        df = normalize_education_level(df, "titolo_studio")

    for column in ("anno_bando", "anno_nascita"):
        if column in df.columns:
            df = normalize_year_column(df, column)

    if CITIZENSHIP_COL in df.columns:
        df = classify_citizenship(df)
    if CITIZENSHIP_CLASS_COL in df.columns:
        df = validate_citizenship_category(df)

    df = aggregate_measures(df)

    for column, before in totals_before.items():
        if not np.isclose(df[column].sum(), before):
            raise ValueError(f"La pulizia ha alterato il totale di {column}.")
    return df


def _first_present(df, columns):
    return next((c for c in columns if c in df.columns), None)


def run_cleaning_stage(
    raw_dataframes,
    datasets,
    output_dir,
    bando_rename_path,
):
    """Pulisce i dati e salva gli output.

    Per i dataset con anonimizzazione si scrive SOLO la versione anonimizzata;
    il percorso del file di rinomina arriva dal chiamante (niente import da
    main_pipeline, che creerebbe un import circolare).
    """
    os.makedirs(output_dir, exist_ok=True)
    bando_renames = load_bando_renames(bando_rename_path)
    processed_files = {}
    cleaned_dataframes = {}

    for dataset in datasets:
        logger.info("Pulizia e normalizzazione di %s", dataset["filename"])
        filename = dataset["filename"]
        raw_key = dataset["raw_key"]
        if raw_key not in raw_dataframes:
            logger.warning("[!] Chiave raw non trovata: %s", raw_key)
            continue

        source_df = raw_dataframes[raw_key]
        target_path = os.path.join(output_dir, filename)

        try:
            cleaned = clean_and_normalize_dataset(
                source_df,
                gender_col="sesso" if "sesso" in source_df.columns else None,
                region_col=_first_present(source_df, ("Regione", "regione_sede")),
                region_unmapped_value=(
                    "Non Disponibile"
                    if raw_key in {"candidature", "volontari", "posizioni", "progetti"}
                    else "00"
                ),
                bando_renames=bando_renames,
            )
        except ValueError:
            logger.exception(
                "Pulizia di %s non riuscita; dataset escluso. "
                "Proseguo con il dataset successivo.",
                filename,
            )
            continue

        cleaned.to_csv(target_path, index=False, encoding="utf-8")
        processed_files[filename] = target_path
        cleaned_dataframes[raw_key] = cleaned
    #return datasets, processed_files

    return cleaned_dataframes, processed_files