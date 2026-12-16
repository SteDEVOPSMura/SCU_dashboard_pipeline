import heapq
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
    row_count = len(work)
    counts = work[count_col].to_numpy(copy=True)
    active = np.ones(row_count, dtype=bool)
    versions = np.zeros(row_count, dtype=np.int64)
    pending = [
        (count, row_idx, 0)
        for row_idx, count in enumerate(counts)
        if pd.notna(count) and count < k
    ]
    heapq.heapify(pending)

    missing_value = object()
    fixed_values = [
        work[column].to_numpy(dtype=object)
        for column in fixed_cols
    ]
    fixed_keys = []
    fixed_groups = {}
    for row_idx in range(row_count):
        key = tuple(
            missing_value if pd.isna(values[row_idx]) else values[row_idx]
            for values in fixed_values
        )
        fixed_keys.append(key)
        fixed_groups.setdefault(key, []).append(row_idx)
    fixed_group_indices = {
        key: np.asarray(indices, dtype=np.intp)
        for key, indices in fixed_groups.items()
    }
    group_values = {
        column: work[column].to_numpy(dtype=object, copy=True)
        for column in group_cols
    }
    leftover = []

    while pending:
        _, row_idx, version = heapq.heappop(pending)
        if not active[row_idx] or version != versions[row_idx]:
            continue

        row = work.loc[row_idx]
        group_indices = fixed_group_indices[fixed_keys[row_idx]]
        candidates = group_indices[
            active[group_indices] & (group_indices != row_idx)
        ]
        candidate_counts = counts[candidates]
        low_mask = candidate_counts < k
        if low_mask.any():
            candidates = candidates[low_mask]
        else:
            candidates = candidates[candidate_counts >= k]
            candidate_counts = counts[candidates]
            order = np.lexsort((candidates, candidate_counts))[:50]
            candidates = candidates[order]

        if candidates.size == 0:
            leftover.append(row_idx)
            active[row_idx] = False
            continue

        scores = np.zeros(len(candidates), dtype=float)
        for column in group_cols:
            scores += _column_similarity(
                group_values[column][candidates],
                group_values[column][row_idx],
                other_label,
                0.75,
            )
        best_pos = int(
            np.lexsort(
                (np.arange(len(candidates)), counts[candidates], -scores)
            )[0]
        )
        partner_idx = int(candidates[best_pos])
        partner = work.loc[partner_idx]

        merged = row.copy()
        merged[count_col] = row[count_col] + partner[count_col]
        for column in group_cols:
            if not (
                pd.isna(row[column]) and pd.isna(partner[column])
            ) and row[column] != partner[column]:
                merged[column] = other_label

        work.loc[row_idx] = merged
        counts[row_idx] = merged[count_col]
        for column in group_cols:
            group_values[column][row_idx] = merged[column]
        active[partner_idx] = False
        versions[row_idx] += 1
        if pd.notna(counts[row_idx]) and counts[row_idx] < k:
            heapq.heappush(
                pending,
                (counts[row_idx], row_idx, int(versions[row_idx])),
            )

    active_work = work.iloc[np.flatnonzero(active)]
    if leftover:
        work = pd.concat(
            [active_work, work.iloc[leftover]],
            ignore_index=True,
        )
    else:
        work = active_work

    for col in group_cols:
        if col in REPLACEMENT_MAP:
            work[col] = work[col].replace(other_label, REPLACEMENT_MAP[col.lower()])

    return work.loc[:, df.columns]


def _column_similarity(
        cand_col: np.ndarray,
        target_val, 
        other_label: str, 
        alt_bonus: float = 0.5
        ) -> np.ndarray:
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
    force_reanonymize=True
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
