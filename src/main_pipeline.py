#!/usr/bin/env python3
"""
===============================================================================
PIPELINE DI ELABORAZIONE OPEN DATA - DIPARTIMENTO POLITICHE GIOVANILI E SCU
===============================================================================
File: main_pipeline.py
Descrizione: Orchestratore principale ETL (Extract, Transform, Load) con 
             privacy vincolata (k-anonymity k>=5 via Local Recoding),
             pubblicazione dei dataset CSV,
             controlli ISO/IEC 25012 e sistema di alerting automatico.
===============================================================================
"""

import os
import sys
import logging
import argparse
import importlib
import ftplib
from datetime import datetime

PIPELINE_LOG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "pipeline_execution.log",
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(PIPELINE_LOG_PATH, mode="w", encoding="utf-8"),
    ],
    force=True,
)
logger = logging.getLogger("MainPipeline")


def _log_uncaught_exception(exception_type, exception, traceback):
    if issubclass(exception_type, KeyboardInterrupt):
        logger.warning(
            "Interruzione non gestita della pipeline (KeyboardInterrupt).",
            exc_info=(exception_type, exception, traceback),
        )
        return
    logger.critical(
        "Errore non gestito fuori dal flusso principale.",
        exc_info=(exception_type, exception, traceback),
    )


sys.excepthook = _log_uncaught_exception

import rdf_generator

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import pandas as pd
# Import only the helpers implemented by these modules.
import clean_and_map
import anonymizer
from quality_checker import run_quality_assurance_stage
from vocabulary_generator import generate_controlled_vocabularies

# =============================================================================
# STRUTTURA DELLE DIRECTORY DI PROGETTO
# =============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "config")
QUERIES_DIR = os.path.join(BASE_DIR, "SQL")
DATA_RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
DATA_PROCESSED_DIR = os.path.join(BASE_DIR, "data", "processed")
DATA_CLEANED_DIR = os.path.join(BASE_DIR, "data", "cleaned")
DATA_ANONYMIZED_DIR = os.path.join(BASE_DIR, "data", "anonymized")
DATA_PUBLISH_DIR = os.path.join(BASE_DIR, "data", "publish")
BANDO_RENAME_PATH = os.path.join(QUERIES_DIR, "rinomina_bandi.txt")

for directory in [CONFIG_DIR, QUERIES_DIR, DATA_RAW_DIR, DATA_PROCESSED_DIR, DATA_CLEANED_DIR, DATA_ANONYMIZED_DIR, DATA_PUBLISH_DIR]:
    os.makedirs(directory, exist_ok=True)


# =============================================================================
# MODULI PIPELINE (IMPORTAZIONE O STUBS INLINE)
# =============================================================================
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(CONFIG_DIR, "pipeline_config.env"))
except ImportError:
    logger.warning("Modulo 'python-dotenv' non trovato. Le variabili d'ambiente verranno lette dal sistema.")



DATASETS_TO_PROCESS = [
    {
        "filename": "candidature.csv",
        "raw_key": "candidature",
        "anonymize": True,
        "group_cols": [
            "settore_intervento",
            "bando",
            "nazione_sede",
            "regione_sede",
        ],
    },
    {
        "filename": "candidature_tipo.csv",
        "raw_key": "candidature_tipo",
        "anonymize": True,
        "group_cols": [
            "settore_intervento",
            "classe_cittadinanza",
            "anno_nascita",
            "titolo_studio",
                        
        ],
    },
    {
        "filename": "volontari.csv",
        "raw_key": "volontari",
        "anonymize": True,
        "group_cols": [
            "settore_intervento",
            "tipo_ente",
            "nazione_sede",
            "regione_sede",
            "tipologia_gmo",
            "stato_volontario",
            "bando",
        ],
    },
    {
        "filename": "volontari_tipo.csv",
        "raw_key": "volontari_tipo",
        "anonymize": True,
        "group_cols": [
            "settore_intervento",
            "classe_cittadinanza",
            "anno_nascita",
            "titolo_studio",
            "titolo_studio_conseguimento",
        ],
    },
    {"filename": "enti.csv", "raw_key": "enti"},
    {"filename": "programmi.csv", "raw_key": "programmi"},
    {"filename": "progetti.csv", "raw_key": "progetti"},
    {"filename": "posizioni.csv", 
     "raw_key": "posizioni",
     "anonymize": False,
     "group_cols": [
         "settore_intervento",
         "tipo_ente",
         "bando",
         "nazione_sede",
         "regione_sede",
     ]},
]

PERSONAL_COUNT_COLUMNS = {
    "candidature": "num_domande_presentate",
    "candidature_tipo": "num_domande_presentate",
    "volontari": "num_volontari",
    "volontari_tipo": "num_volontari",
}


# =============================================================================
# FUNZIONI DI SUPPORTO PER L'ORCHESTRAZIONE
# =============================================================================

def check_environment():
    """Verifica le variabili d'ambiente essenziali per la connessione DB e l'alerting."""
    logger.info("=== FASE 0: Verifica Configurazione Ambiente e Sicurezza ===")
    required_vars = ["DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "FORCE_REEXTRACT"]
    missing = [var for var in required_vars if not os.getenv(var)]
    
    if missing:
        logger.warning(f"Attenzione: Le seguenti variabili d'ambiente non sono definite: {missing}")
        logger.warning("La pipeline funzionerà in modalità simulazione/offline se i dati grezzi sono già presenti in data/raw/.")
    else:
        logger.info(f"Connessione configurata per DB: os.getenv('DB_NAME') su Host: os.getenv('DB_HOST')")

def run_extraction_stage(force_reextract=False):
    """
    Fase 1: Estrazione SQL dalle sorgenti gestionali (Helios e DOL).
    """
    logger.info("=== FASE 1: Estrazione Dati dalle Sorgenti Gestionali (Helios & DOL) ===")
    queries_map = {
        "candidature": os.path.join(QUERIES_DIR, "candidature.txt"),
        "candidature_tipo": os.path.join(QUERIES_DIR, "candidature_tipo.txt"),
        "enti": os.path.join(QUERIES_DIR, "enti.txt"),
        "volontari": os.path.join(QUERIES_DIR, "volontari.txt"),
        "volontari_tipo": os.path.join(QUERIES_DIR, "volontari_tipo.txt"),
        "posizioni": os.path.join(QUERIES_DIR, "posizioni_a_bando.txt"),
        "programmi": os.path.join(QUERIES_DIR, "programmi.txt"),
        "progetti": os.path.join(QUERIES_DIR, "progetti.txt")
    }
    
    raw_files = {}
    for key, qfile in queries_map.items():
        raw_output_path = os.path.join(DATA_RAW_DIR, f"{key}_raw.csv")
        example_output_path = os.path.join(DATA_RAW_DIR, f"{key}_raw.example.csv")
        raw_files[key] = raw_output_path

        if not force_reextract and os.path.exists(example_output_path):
            if os.path.exists(qfile):
                logger.info(f"[+] Esecuzione sql (example): {os.path.relpath(qfile)}")
            else:
                logger.info(f"[-] Esecuzione sql (example): File grezzo esistente trovato: {example_output_path}")

            raw_files[key] = example_output_path
            
        elif os.path.exists(raw_output_path) and not force_reextract:
            logger.info(f"[-] File grezzo esistente trovato: {raw_output_path}. Estrazione SQL ignorata (usa --force per rieseguire).")
        else:
            if os.path.exists(qfile):
                logger.info(f"[+] Esecuzione query SQL da {os.path.relpath(qfile)} -> {raw_output_path}")
                # Qui si invocherebbe db_extractor.extract_query_to_landing_zone(qfile, raw_output_path)
                db_extractor = importlib.import_module("db_extractor")
                db_extractor.extract_query_to_landing_zone(qfile, raw_output_path)

            else:
                logger.warning(f"[!] File di query {qfile} non trovato. Verificare la directory queries/.")
                
    return raw_files

def load_and_prepare_raw_datasets(raw_files):
    #return df(s) from files
    raw_dataframes = {}
    for dataset in DATASETS_TO_PROCESS:
        raw_key = dataset["raw_key"]
        filename = dataset["filename"]
        logger.info("[+] Caricamento dataset raw: %s", filename)
        #controllo se esiste la chiave
        if raw_key not in raw_files:
            logger.warning(f"[!] Chiave raw non trovata: {raw_key}")
            continue

        #controllo se esiste il file raw prima di apreire il dataset
        if not os.path.exists(raw_files[raw_key]):
            logger.warning(f"[!] File raw non trovato: {raw_files[raw_key]}")
            continue
        raw_df = pd.read_csv(raw_files[raw_key], keep_default_na=False)
        raw_dataframes[raw_key] = raw_df
    return raw_dataframes   

def run_anonymization_stage(raw_dataframes, force_reanonymize=True):
    """Esegue lo stage di k-anonimizzazione sui dati raw preparati."""
    logger.info("=== FASE 3: Anonimizzazione vincolata (k >= 5) ===")
    return anonymizer.run_anonymization_stage(
        raw_dataframes,
        DATASETS_TO_PROCESS,
        DATA_ANONYMIZED_DIR,
        PERSONAL_COUNT_COLUMNS,
        k=5,
        force_reanonymize=force_reanonymize
    )

def run_cleaning_stage(raw_dataframes):
    """Esegue separatamente pulizia e mapping ontologico sugli output anonimizzati."""
    logger.info("=== FASE 2: Pulizia e mapping ontologico ===")

    return clean_and_map.run_cleaning_stage(
        raw_dataframes,
        DATASETS_TO_PROCESS,
        DATA_CLEANED_DIR,
        BANDO_RENAME_PATH
    )

def run_deployment_stage(processed_files):
    """
    Fase 5: Pubblica e trasferisce solo gli output che superano i controlli.
    """
    logger.info("=== FASE 5: Pubblicazione dei dataset e dei vocabolari ===")
    if not processed_files:
        logger.error("Nessun dataset ha superato la QA; pubblicazione e FTP saltati.")
        return False

    original_csvs = []
    published_csvs = []
    vocabularies_path = os.path.join(DATA_PUBLISH_DIR, "vocabolari-scu.jsonld")
    map = []
        
    # creo il vocabolario controllato per ogni dataset pubblicato
    for filename, src_path in processed_files.items():
        if not os.path.isfile(src_path):
            raise FileNotFoundError(f"Dataset elaborato non trovato: {src_path}")
        original_csvs.append(src_path)

    map, path = generate_controlled_vocabularies(original_csvs, vocabularies_path)    
    # copio i file CSV elaborati nella cartella di pubblicazione e mappo le colonne con gli slug del vocabolario controllato

    for filename, src_path in processed_files.items():
        if not os.path.isfile(src_path):
            raise FileNotFoundError(f"Dataset elaborato non trovato: {src_path}")

        dest_csv = os.path.join(DATA_PUBLISH_DIR, filename)
        dataframe = pd.read_csv(src_path, keep_default_na=False)
        for vocab in map:
            if vocab["column"] in dataframe.columns:
                #mappa nella colonna column, dove trovi il valore mapping(value) mette mapping(slug) al posto del value
                dataframe.replace({vocab["column"]: dict(vocab["mapping"])}, inplace=True)

        # rimappo le colonne booleane a true/false in minuscolo
        bool_cols = dataframe.select_dtypes(include=["bool", "boolean"]).columns
        for col in bool_cols:
            dataframe[col] = dataframe[col].map({True: "true", False: "false"})
            
        logger.info(f"[+] Pubblicazione CSV: {filename} -> {dest_csv}")
        dataframe.to_csv(dest_csv, index=False, encoding="utf-8")
        published_csvs.append(dest_csv)

    
    logger.info(f"[+] Vocabolari controllati generati: {vocabularies_path}")
    logger.info(f"Dataset e vocabolari scritti nella cartella di pubblicazione: {DATA_PUBLISH_DIR}")

    # genera RDF per i dataset pubblicati
    try:
        valid_csvs = rdf_generator.generate_rdf_for_published_datasets(
            published_csvs,
            vocabularies_path,
            DATA_PUBLISH_DIR,
        )
    except ImportError:
        logger.exception(
            "Modulo 'rdf_generator' non disponibile; dataset non inviati."
        )
        return False

    if not valid_csvs:
        logger.error(
            "Nessun dataset ha superato i controlli CSVW e IRI; invio FTP saltato."
        )
        return False

    files_to_upload = [vocabularies_path]
    for csv_file in valid_csvs:
        files_to_upload.extend(
            (
                csv_file,
                csv_file.replace(".csv", ".csv-metadata.jsonld"),
                csv_file.replace(".csv", ".ttl"),
            )
        )

    ftp_upload(files_to_upload)
    logger.info("=== PIPELINE OPEN DATA COMPLETATA CON SUCCESSO! ===")
    return True

def ftp_upload(files):
    """Invia via FTP solo i file che hanno superato i controlli di pubblicazione."""
    required = {
        "FTP_SERVER": os.getenv("FTP_SERVER"),
        "FTP_IS_ANONYMOUS": os.getenv("FTP_IS_ANONYMOUS")
    }
    if required["FTP_IS_ANONYMOUS"] == False or required["FTP_IS_ANONYMOUS"]=='':
        required=required = {
            "FTP_SERVER": os.getenv("FTP_SERVER"),
            "FTP_USER": os.getenv("FTP_USER"),
            "FTP_PASSWORD": os.getenv("FTP_PASSWORD"),
        }

    missing = [name for name, value in required.items() if not value]
    if missing:
        logger.error("Configurazione FTP incompleta: " + ", ".join(missing))


    files = sorted(set(files))
    if not files:
        raise RuntimeError(
            "Nessun file validato da trasferire."
        )
    missing_files = [path for path in files if not os.path.isfile(path)]
    if missing_files:
        raise FileNotFoundError(
            "File validati mancanti prima dell'invio FTP: "
            + ", ".join(missing_files)
        )
    ftp = ftplib.FTP()
    try:
        ftp.connect(required["FTP_SERVER"])
        if required["FTP_IS_ANONYMOUS"]:
            ftp.login()
        else:
            ftp.login(required["FTP_USER"], required["FTP_PASSWORD"])
            ftp.set_pasv(True)

        logger.info(
            "=== FASE 6: Invio FTP a %s "
            "(connessione stabilita) ===",
            required["FTP_SERVER"],
        )
        for path in files:
            filename = os.path.basename(path)
            with open(path, "rb") as local_file:
                ftp.storbinary(f"STOR {filename}", local_file)
            logger.info("[INVIO FTP] File inviato: %s", filename)
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


# =============================================================================
# MAIN ENTRYPOINT
# =============================================================================

def main():
    logger.info("===============================================================================")
    logger.info(f"AVVIO PIPELINE DATAOPS - Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("===============================================================================")

    try:
        check_environment()

        force_extract = os.getenv("FORCE_REEXTRACT", "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        raw_files = run_extraction_stage(force_reextract=force_extract)
        using_example_data = any(
            path.lower().endswith(".example.csv") for path in raw_files.values()
        )
        raw_dataframes = load_and_prepare_raw_datasets(raw_files)
        cleaned_data, processed_files = run_cleaning_stage(raw_dataframes)
        anonym_dataframe, processed_files = run_anonymization_stage(cleaned_data)
        valid_files = run_quality_assurance_stage(
            processed_files,
            check_cross_dataset_totals=not using_example_data,
        )
        if not valid_files or not run_deployment_stage(valid_files):
            return 1
    except KeyboardInterrupt:
        logger.warning(
            "Pipeline interrotta dall'utente (KeyboardInterrupt).",
            exc_info=True,
        )
        return 130
    except Exception:
        logger.exception("Pipeline interrotta a causa di un errore.")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
