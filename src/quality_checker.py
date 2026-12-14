import logging
import os
from decimal import Decimal, InvalidOperation
import pandas as pd
import anonymizer
import clean_and_map
import country_reference
from datetime import date

logger = logging.getLogger("MainPipeline")

EXTRA_VALUES = anonymizer.REPLACEMENT_MAP

CONTROLLED_VALUES = {
    "sesso": {"M", "F", EXTRA_VALUES["sesso"]},
    "classe_cittadinanza": {"UE", "EXTRA UE", "Non Definito", EXTRA_VALUES["classe_cittadinanza"]},
    "gmo": {"true", "false"},
    "titolo_studio": set(clean_and_map.EDUCATION_CODES.values()) | {EXTRA_VALUES["titolo_studio"]},
    "titolo_studio_conseguimento": set(clean_and_map.RECOGNITION_CODES.values()) | {EXTRA_VALUES["titolo_studio_conseguimento"]},
    "regione_sede": set(country_reference.ITALIAN_REGION_CODES_BY_NAME.values()) | {EXTRA_VALUES["regione_sede"]},
    "nazione_sede": set(country_reference.ISO_COUNTRY_CODES) | {EXTRA_VALUES["nazione_sede"]},
    "titolo_studio_conseguimento": {"1","2","3", EXTRA_VALUES["titolo_studio_conseguimento"]},

}

K_ANONYMITY_MEASURES = {
    "candidature.csv": "num_domande_presentate",
    "candidature_tipo.csv": "num_domande_presentate",
    "volontari.csv": "num_volontari",
    "volontari_tipo.csv": "num_volontari",
}

INTEGER_COLUMNS = {
    "num_domande_presentate",
    "num_posti",
    "num_posti_gmo",
    "num_volontari",
}

YEAR_COLUMNS = {
    "anno_bando",
    "anno_nascita",
}

# anno_nascita is a year column, but it can also contain the special value "SUPPRESSED" for unknown birth year, which is handled in the validation logic below.



def _sum_count_column(filepath, column):
    """Return an exact positiveInteger total for a non-empty count column."""
    df = pd.read_csv(filepath, dtype="string", keep_default_na=False)
    if df.empty:
        raise ValueError(f"dataset is empty: {filepath}")
    if column not in df.columns:
        raise ValueError(
            f"required count column '{column}' is missing from {filepath}"
        )

    total = 0
    for row_number, raw_value in enumerate(df[column], start=2):
        try:
            value = Decimal(raw_value.strip())
        except (InvalidOperation, AttributeError) as error:
            raise ValueError(
                f"invalid count in {filepath}, row {row_number}: {raw_value!r}"
            ) from error
        if not value.is_finite() or value < 0 or value != value.to_integral_value():
            raise ValueError(
                f"count must be a non-negative integer in {filepath}, "
                f"row {row_number}: {raw_value!r}"
            )
        total += int(value)
    return total


def check_totals_match(first_path, first_column, second_path, second_column):
    """Check that two CSV columns have the same exact integer total."""
    first_total = _sum_count_column(first_path, first_column)
    second_total = _sum_count_column(second_path, second_column)
    if first_total != second_total:
        raise ValueError(
            f"Aggregate total mismatch: {first_path} ({first_column})="
            f"{first_total}, {second_path} ({second_column})={second_total}"
        )
    return first_total, second_total


def _validate_dataset(filename, filepath):
    """Validate completeness, domain accuracy, consistency, and k-anonymity."""
    if not os.path.isfile(filepath):
        return {
            "issues": [f"file not found: {filepath}"],
            "warnings": [],
            "m_comp": 0.0,
            "m_acc": 0.0,
            "m_cons": 0.0,
            "rows": 0,
            "min_k": None,
        }

    df = pd.read_csv(filepath, dtype="string", keep_default_na=False)
    if df.empty:
        return {
            "issues": [f"dataset is empty: {filepath}"],
            "warnings": [],
            "m_comp": 0.0,
            "m_acc": 0.0,
            "m_cons": 0.0,
            "rows": 0,
            "min_k": None,
        }

    issues = []
    warnings = []
    cols = list(df.columns)

    # 1. COMPLETEZZA (nessuna cella vuota)
    is_empty = df.apply(lambda s: s.str.strip().eq(""))
    total_cells = df.size
    present_cells = total_cells - int(is_empty.values.sum())
    m_comp = present_cells / total_cells if total_cells else 0.0

    if m_comp < 1.0:
        empty_counts = {c: int(is_empty[c].sum()) for c in cols if is_empty[c].any()}
        issues.append(f"required values are blank: {empty_counts}")

    # 2. ACCURATEZZA (domini controllati, interi non negativi, anni)
    accuracy_checks = 0
    accuracy_passes = 0

    for col in cols:
        values = df[col].str.strip()

        if col in CONTROLLED_VALUES:
            valid = values.isin(CONTROLLED_VALUES[col])
            err_msg = f"invalid values for {col}: {sorted(values[~valid].unique().tolist())[:10]}"
        elif col in INTEGER_COLUMNS:
            num = pd.to_numeric(values, errors="coerce")
            valid = num.notna() & num.ge(0) & num.mod(1).eq(0)
            err_msg = f"{col} must be non-negative integers; invalid: {values[~valid].head(5).tolist()}"
        elif col in YEAR_COLUMNS:

            num_year = pd.to_numeric(values, errors="coerce") 
            raw_extra = EXTRA_VALUES.get(col, "SUPPRESSED")
            extra_year = str(raw_extra) if raw_extra is not None else None

            is_four_digits = values.str.fullmatch(r"\d{4}").fillna(False)

            anno = date.today().year
            in_range = num_year.between(1980, anno, inclusive="both").fillna(False)
            #is_extra = values.eq(extra_year).fillna(False) if extra_year is not None else pd.Series(False, index=values.index)

            if extra_year is not None:
                is_extra = values.astype("string").str.strip().eq(str(extra_year).strip()).fillna(False)
            else:
                is_extra = pd.Series(False, index=values.index)

            valid = (is_four_digits & in_range) | is_extra
            if not valid.all():
                err_msg = f"invalid year values for {col}: {sorted(values[~valid].unique().tolist())[:10]}"
        else:
            continue

        accuracy_checks += len(df)
        accuracy_passes += int(valid.sum())
        if not valid.all():
            issues.append(err_msg)

    m_acc = accuracy_passes / accuracy_checks if accuracy_checks else 1.0

    # 3. COERENZA (chiavi univoche sulle dimensioni e GMO <= posti totali)
    consistency_checks = 0
    consistency_passes = 0

    # dimensioni sono tutte le colonne che non iniziano con "num_"
    dimensions = [c for c in cols if not c.startswith("num_")]
    
    if dimensions:
        dup_mask = df.duplicated(subset=dimensions, keep=False)
        consistency_checks += 1
        consistency_passes += int(not dup_mask.any())
        if dup_mask.any():
            issues.append(f"{int(dup_mask.sum())} duplicate rows on dimensions")
            issues.append(f"duplicate rows: {df.loc[dup_mask, dimensions].drop_duplicates().head(5).to_dict(orient='records')}")

    if {"num_posti", "num_posti_gmo"}.issubset(cols):
        tot = pd.to_numeric(df["num_posti"], errors="coerce")
        gmo = pd.to_numeric(df["num_posti_gmo"], errors="coerce")
        valid_gmo = gmo.le(tot).fillna(False)
        consistency_checks += 1
        consistency_passes += int(valid_gmo.all())
        if not valid_gmo.all():
            issues.append(f"num_posti_gmo exceeds num_posti in {int((~valid_gmo).sum())} rows")

    m_cons = consistency_passes / consistency_checks if consistency_checks else 1.0

    # 4. K-ANONIMATO (k >= 5)
    min_k = None
    count_col = K_ANONYMITY_MEASURES.get(os.path.basename(filepath))
    if count_col and count_col in cols:
        counts = pd.to_numeric(df[count_col], errors="coerce")
        min_k = float(counts.min())
        if min_k < 5:
            issues.append(
                f"k-anonymity incomplete: {count_col} minimum={min_k:g}, "
                f"groups below k=5={int(counts.lt(5).sum())}"
            )

    return {
        "issues": issues,
        "warnings": warnings,
        "m_comp": m_comp,
        "m_acc": m_acc,
        "m_cons": m_cons,
        "rows": len(df),
        "min_k": min_k,
    }

def run_quality_assurance_stage(processed_files, *, check_cross_dataset_totals=True):
    """Validate datasets and return only those eligible for publication."""
    logger.info("=== FASE 4: Controlli di qualità sui dataset da pubblicare ===")
    valid_files = {}
    
    for filename, filepath in processed_files.items():
        logger.info("[*] Controllo qualità su %s", filename)
        result = _validate_dataset(filename, filepath)
        for warning in result["warnings"]:
            message = f"{filename}: {warning}"
            logger.warning(message)
        if result["issues"]:
            message = f"{filename}: " + "; ".join(result["issues"])
            logger.error(
                "Qualità non superata: righe=%d M_COMP=%.4f M_ACC=%.4f "
                "M_CONS=%.4f",
                result["rows"],
                result["m_comp"],
                result["m_acc"],
                result["m_cons"],
            )
            logger.error("Dataset scartato dalla pubblicazione: %s", message)
        else:
            valid_files[filename] = filepath
            logger.info(
                "[OK]: righe=%d M_COMP=%.4f M_ACC=%.4f M_CONS=%.4f",
                
                result["rows"],
                result["m_comp"],
                result["m_acc"],
                result["m_cons"],
            )

    if not check_cross_dataset_totals:
        logger.info(
            "Confronto dei totali candidature saltato: input di esempio "
            "campionati e perturbati."
        )
    else:
        macro_filename = "candidature.csv"
        profiled_filename = "candidature_tipo.csv"
        input_keys = {
            os.path.basename(filename).casefold(): filename
            for filename in processed_files
        }
        macro_key = input_keys.get(macro_filename)
        profiled_key = input_keys.get(profiled_filename)
        macro_path = processed_files.get(macro_key) if macro_key else None
        profiled_path = processed_files.get(profiled_key) if profiled_key else None
        if macro_path or profiled_path:
            if not macro_path or not profiled_path:
                missing = profiled_filename if not profiled_path else macro_filename
                logger.warning(
                    "Confronto dei totali candidature saltato: manca %s; "
                    "i dataset presenti restano soggetti ai controlli individuali.",
                    missing,
                )
            elif macro_key not in valid_files or profiled_key not in valid_files:
                logger.warning(
                    "Confronto dei totali candidature saltato: almeno uno dei "
                    "dataset è già stato scartato dai controlli individuali."
                )
            else:
                try:
                    macro_total, profiled_total = check_totals_match(
                        macro_path,
                        "num_domande_presentate",
                        profiled_path,
                        "num_domande_presentate",
                    )
                except ValueError as error:
                    valid_files.pop(macro_key)
                    valid_files.pop(profiled_key)
                    logger.error(
                        "Dataset %s e %s scartati: controllo di invarianza "
                        "dei totali non superato: %s",
                        macro_key,
                        profiled_key,
                        error,
                    )
                else:
                    logger.info(
                        "Invarianza %s / %s: M_CONS=1.00 (totali: %d / %d)",
                        macro_key,
                        profiled_key,
                        macro_total,
                        profiled_total,
                    )

    logger.info(
        "Dataset che superano la QA: %d/%d",
        len(valid_files),
        len(processed_files),
    )
    return valid_files
