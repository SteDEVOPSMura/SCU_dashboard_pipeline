import logging
import os
import pandas as pd

logger = logging.getLogger("MainPipeline")

import numpy as np
import pandas as pd

REPLACEMENT_MAP = {
    # Vocabolari scu-voc (URI valido con concetto SKOS dedicato)
    "bando": "SUPPRESSED",
    "settore_intervento": "SUPPRESSED",
    "classe_cittadinanza": "SUPPRESSED",
    "titolo_studio": "SUPPRESSED",
    "tipo_ente": "SUPPRESSED",
    "tipologia_gmo": "SUPPRESSED",
    "nazione_sede": "SUPPRESSED",
    "stato_volontario": "SUPPRESSED",
    "regione_sede": "SUPPRESSED",
    "sesso": "SUPPRESSED",
    "titolo_studio_conseguimento": "SUPPRESSED",
    "anno_nascita": "SUPPRESSED",
}

def anonymize_low_count(
    df: pd.DataFrame, # DataFrame da anonimizzare
    group_cols: list[str], # Colonne da generalizzare per raggiungere k-anonimato
    count_col: str = "num_domande_presentate", # Colonna che contiene i conteggi
    k: int = 5, # Soglia di k-anonimato
    other_label: str = "SUPPRESSED", #valore da usare per generalizzare le colonne
) -> pd.DataFrame:
    work = df.copy().reset_index(drop=True)
    for col in group_cols:
        work[col] = work[col].astype(object)

    # Colonne fisse (non da generalizzare)
    fixed_cols = [c for c in df.columns if c not in [*group_cols, count_col]]
    leftover = []

    while True:
        # Trova le righe con conteggio < k
        under = work[work[count_col] < k]
        if under.empty:
            break

        # Prendi la riga con il conteggio minimo tra quelle sotto k
        row_idx = under[count_col].idxmin()
        row = work.loc[row_idx]
        # rimuove la riga dal pool
        pool = work.drop(index=row_idx)

        # Filtra solo righe uguali sulle colonne fisse
        mask = np.ones(len(pool), dtype=bool)
        for fcol in fixed_cols:
            r_val = row[fcol]
            p_vals = pool[fcol].to_numpy(dtype=object)
            match = pd.isna(p_vals) if pd.isna(r_val) else (~pd.isna(p_vals)) & (p_vals == r_val)
            mask &= match

        
        compat = pool.loc[mask] # applica la maschera per ottenere le righe compatibili
        low = compat[compat[count_col] < k] # seleziona le righe compatibili con conteggio < k
        cands = low if not low.empty else compat[compat[count_col] >= k].nsmallest(50, count_col)

        if cands.empty:
            leftover.append(row)
            work = work.drop(index=row_idx)
            continue

        scores = sum(
            _column_similarity(cands[c].to_numpy(dtype=object), row[c], other_label, 0.75)
            for c in group_cols
        )
        # 1) -scores: massima similarità prima; 2) count_col: a parità, conteggio minore prima
        best_pos = int(np.lexsort((cands[count_col].to_numpy(), -scores))[0])
        partner_idx = cands.index[best_pos]
        partner = work.loc[partner_idx]

        merged = row.copy() # crea una nuova riga combinando le due righe
        merged[count_col] = row[count_col] + partner[count_col]
        for c in group_cols:
            if not (pd.isna(row[c]) and pd.isna(partner[c])) and row[c] != partner[c]:
                merged[c] = other_label

        work.loc[row_idx] = merged
        work = work.drop(index=partner_idx)

    if leftover:
        work = pd.concat([work, pd.DataFrame(leftover)], ignore_index=True)

    for col in group_cols:
        if col in REPLACEMENT_MAP:
            work[col] = work[col].replace(other_label, REPLACEMENT_MAP[col.lower()])

    return work.loc[:, df.columns]


def _column_similarity(cand_col: np.ndarray, target_val, other_label: str, alt_bonus: float = 0.5) -> np.ndarray:
    """Calcola similarità per una singola colonna favorendo l'accorpamento verso other_label."""
    cand_na = pd.isna(cand_col) # Controlla se i valori del candidato sono NaN
    targ_na = pd.isna(target_val) # Controlla se il valore target è NaN

    # Entrambi NaN oppure valori uguali -> 1.0
    exact_match = (cand_na & targ_na) | (~cand_na & ~targ_na & (cand_col == target_val)) # Conta le corrispondenze esatte

    # Uno dei due è già other_label (e non sono già uguali) -> alt_bonus (es. 0.5)
    is_alt = (~cand_na & (cand_col == other_label)) | (not targ_na and target_val == other_label)
    near_alt = (~exact_match) & is_alt # Conta le corrispondenze vicine

    return np.where(exact_match, 1.0, np.where(near_alt, alt_bonus, 0.0))


def _passes_k_threshold(dataframe, filename, count_col, k):
    if dataframe.empty:
        logger.error(
            "Controllo k>=%d non superato per %s: dataset vuoto. "
            "File anonimizzato non creato o riutilizzato.",
            k,
            filename,
        )
        return False
    if count_col not in dataframe.columns:
        logger.error(
            "Controllo k>=%d non eseguibile per %s: colonna '%s' mancante. "
            "File anonimizzato non creato o riutilizzato.",
            k,
            filename,
            count_col,
        )
        return False

    counts = pd.to_numeric(dataframe[count_col], errors="coerce")
    valid_counts = counts.map(
        lambda value: (
            pd.notna(value)
            and np.isfinite(value)
            and value >= k
            and value % 1 == 0
        )
    )
    if not valid_counts.all():
        logger.error(
            "Controllo k>=%d non superato per %s: %d conteggi non validi "
            "(minimo=%s). File anonimizzato non creato o riutilizzato.",
            k,
            filename,
            int((~valid_counts).sum()),
            counts.min(),
        )
        return False
    return True


def run_anonymization_stage(
    raw_dataframes,
    datasets,
    output_dir,
    count_columns,
    k=5,
    force_reanonymize=False
):
    """Anonimizza i dataset configurati prima della pulizia ontologica."""
    anonymized_dataframes = {}
    anonyized_files = {}
    
    os.makedirs(output_dir, exist_ok=True)

    for dataset in datasets:
        # se il valore anonymize è false nel DATABASE_TO_PROCESS per la chiave attuale salto:
    
        if dataset.get("anonymize", False) is False:
            logger.info(f"Anonimizzazione disabilitata per dataset: {dataset['filename']} ===")
   
            #add original dataframe to anonymized_dataframes without anonymization
            anonymized_df = raw_dataframes[dataset["raw_key"]]
            filename = dataset["filename"]

            target_path = os.path.join(output_dir, filename)
            anonymized_df.to_csv(target_path, index=False, encoding="utf-8")
            anonyized_files[filename] = target_path
                    
            anonymized_dataframes[filename] = anonymized_df
            
            continue

        filename = dataset["filename"]
        target_path = os.path.join(output_dir, filename)
        raw_key = dataset["raw_key"]
        count_col = count_columns[raw_key]
        if not force_reanonymize and os.path.exists(target_path):
            cached_df = pd.read_csv(
                target_path,
                engine="python",
                keep_default_na=False,
            )
            if not _passes_k_threshold(cached_df, filename, count_col, k):
                continue
            logger.info(f"Dataset già anonimizzato e verificato: {filename} ===")
            anonymized_dataframes[filename] = cached_df
            anonyized_files[filename] = target_path
            continue


        logger.info(f"Anonimizzazione dataset: {filename} ===")
        #controllo se esiste la chiave
        if raw_key not in raw_dataframes:
            logger.warning(f"[!] Chiave raw non trovata: {raw_key}")
            continue
        raw_df = raw_dataframes[raw_key]
        if count_col not in raw_df.columns:
            raise ValueError(
                f"La colonna di conteggio '{count_col}' richiesta per {filename} "
                "non è presente nei dati."
            )

        column_lookup = {
            "".join(char for char in column.casefold() if char.isalnum()): column
            for column in raw_df.columns
        }
        configured_group_cols = dataset["group_cols"]
        generalization_priority = [
            column_lookup[normalized]
            for column in configured_group_cols
            if (normalized := "".join(
                char for char in column.casefold() if char.isalnum()
            )) in column_lookup
        ]
        if not generalization_priority:
            raise ValueError(
                f"Nessuna colonna da generalizzare configurata per {filename} "
                "è presente nei dati."
            )
        try:
            anonymized_df = anonymize_low_count(
                raw_df,
                generalization_priority,
                count_col=count_col,
                k=k
            )

        except ValueError as error:
            logger.error(
                "Anonimizzazione k=%d non completata per %s: %s. "
                "File anonimizzato non creato.",
                k,
                filename,
                error,
            )
            continue

        # raggruppo le righe con tutte le colonne uguali tranne i conteggi "num_"
        anonymized_df = anonymized_df.groupby(
            [col for col in anonymized_df.columns if not col.startswith("num_")],
            as_index=False,
            dropna=False,
        )[count_col].sum()

        if not _passes_k_threshold(anonymized_df, filename, count_col, k):
            continue

        target_path = os.path.join(output_dir, filename)
        anonymized_df.to_csv(target_path, index=False, encoding="utf-8")
        anonyized_files[filename] = target_path
        
        anonymized_dataframes[filename] = anonymized_df

    return anonymized_dataframes, anonyized_files
