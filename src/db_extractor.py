
import os
import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from dotenv import load_dotenv

# Caricamento delle credenziali dal file separato
CONFIG_PATH = Path(__file__).resolve().parent / "config" / "pipeline_config.env"
load_dotenv(CONFIG_PATH)

def get_db_engine():
    """Crea il motore di connessione SQLAlchemy per SQL Server DW."""
    driver = os.getenv("DB_DRIVER")
    if driver:
        # SQLAlchemy aggiunge le parentesi ODBC: rimuove quelle eventualmente configurate.
        driver = driver.strip().strip("{}").strip()
    host = os.getenv("DB_HOST")
    port = os.getenv("DB_PORT")
    db = os.getenv("DB_NAME")
    user = os.getenv("DB_USER")
    pwd = os.getenv("DB_PASSWORD")

    required = {
        "DB_DRIVER": driver,
        "DB_HOST": host,
        "DB_PORT": port,
        "DB_NAME": db,
        "DB_USER": user,
        "DB_PASSWORD": pwd,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            "Variabili di configurazione database mancanti: " + ", ".join(missing)
        )

    try:
        port_number = int(port)
    except ValueError as exc:
        raise RuntimeError("DB_PORT deve essere un numero intero") from exc

    # URL.create esegue l'escaping corretto per driver e credenziali ODBC.
    conn_url = URL.create(
        "mssql+pyodbc",
        username=user,
        password=pwd,
        host=host,
        port=port_number,
        database=db,
        query={
            "driver": driver,
            "Encrypt": "yes",
            "TrustServerCertificate": "yes",
        },
    )
    return create_engine(conn_url, pool_pre_ping=True)

def extract_query_to_landing_zone(query_file_path: str, raw_csv_output_path: str):
    """
    Legge la query SQL dal file di testo, la esegue sul DB gestionale
    e salva il risultato grezzo nella Data Landing Zone (/app/data/raw/)
    """
    engine = get_db_engine()
    logging.info(f"Lettura ed esecuzione query SQL da: {query_file_path}")
    
    with open(query_file_path, 'r', encoding='utf-8') as f:
        sql_query = f.read()
    
    # Esecuzione query su DB e caricamento in DataFrame pandas
    df_raw = pd.read_sql_query(sql_query, engine)
    
    # Salvataggio dello stream grezzo nella Landing Zone
    df_raw.to_csv(raw_csv_output_path, index=False, encoding='utf-8')
    logging.info(f"Stream grezzo salvato in {raw_csv_output_path} ({len(df_raw)} record)")
    return df_raw