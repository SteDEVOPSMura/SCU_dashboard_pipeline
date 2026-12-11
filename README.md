# SCU Dashboard Pipeline

Pipeline ETL per la preparazione e la pubblicazione di dati aperti sul
Servizio Civile Universale (SCU). Il progetto legge estrazioni da database o
file CSV locali, normalizza e aggrega i dati, applica una generalizzazione ai
gruppi a bassa numerosità e produce CSV e, quando sono disponibili metadati
CSVW validi, rappresentazioni RDF in Turtle.

## Flusso di elaborazione

L'orchestratore è `src/main_pipeline.py` e gestisce questi passaggi:

1. **Estrazione**: esegue le query locali su SQL Server e salva i risultati
   grezzi in `src/data/raw/`. Se il CSV grezzo atteso esiste già, lo riutilizza.
2. **Pulizia e normalizzazione**: uniforma dimensioni come genere, cittadinanza,
   titoli di studio, anni, paesi, regioni e bandi; aggrega le misure sulle
   dimensioni risultanti.
3. **Generalizzazione**: per i dataset configurati, accorpa gruppi con conteggi
   inferiori alla soglia `k=5` e usa `SUPPRESSED` per i valori generalizzati.
   Questo passaggio non costituisce da solo una certificazione di anonimato:
   verificare sempre gli output e i log prima della pubblicazione.
4. **Controlli di qualità**: controlla completezza, domini ammessi, misure
   numeriche, duplicati e coerenza di alcuni totali tra dataset.
5. **Pubblicazione**: scrive i CSV, genera il vocabolario controllato
   `vocabolari-scu.jsonld` e prova a generare i file RDF/Turtle associati.
   Per questi ultimi è necessario un file di metadati CSVW valido per ciascun
   CSV; in assenza di metadati validi la conversione RDF viene saltata. Infine
   registra una simulazione dell'invio FTP dei file in `src/data/publish/`,
   senza collegarsi al server.

I dataset elaborati sono `Candidature`, `Candidature_tipo`, `Volontari`,
`Volontari_tipo`, `Enti`, `Programmi`, `Progetti` e `Posizioni`.

## Struttura del progetto

```text
.
├── README.md
└── src/
    ├── main_pipeline.py       # orchestrazione ETL e comando principale
    ├── db_extractor.py        # connessione SQL Server ed estrazione CSV
    ├── clean_and_map.py       # pulizia, normalizzazione e aggregazione
    ├── anonymizer.py          # generalizzazione dei gruppi a bassa numerosità
    ├── quality_checker.py     # controlli sui dataset elaborati
    ├── vocabulary_generator.py # generazione del vocabolario JSON-LD
    ├── rdf_generator.py       # conversione CSV/CSVW in RDF Turtle
    ├── metadata_generator.py  # definizioni delle dimensioni dei dataset
    ├── country_reference.py   # codici e riferimenti geografici
    ├── SQL/                   # query locali, non versionate
    ├── config/                # configurazione locale, non versionata
    └── data/
        ├── import/            # vocabolari e riferimenti geografici
        ├── raw/               # estrazioni e CSV di esempio
        ├── cleaned/           # dati normalizzati
        ├── anonymized/        # dati dopo la generalizzazione
        └── publish/           # CSV, vocabolari e output RDF
```

Le cartelle di output vengono create automaticamente. `src/data/processed/` è
riservata agli schemi e ad altri materiali di supporto.

## Requisiti

- Python 3.9 o superiore.
- Per l'estrazione dal database: accesso a SQL Server, `pyodbc` e un driver
  ODBC installato e indicato in `DB_DRIVER`.
- Dipendenze Python:

```powershell
python -m pip install pandas numpy SQLAlchemy python-dotenv pyodbc rdflib csvw
```

Il repository non include un `requirements.txt` né versioni bloccate delle
dipendenze.

## Configurazione locale

### Database

Creare `src/config/db_config.env` localmente, senza inserirlo nel repository:

```dotenv
DB_DRIVER=ODBC Driver 18 for SQL Server
DB_HOST=<host>
DB_PORT=<porta>
DB_NAME=<database>
DB_USER=<utente>
DB_PASSWORD=<password>
FTP_SERVER=<server>
FTP_USER=<utente>
FTP_PASSWORD=<password>
```

`DB_DRIVER`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` e `DB_PASSWORD` sono
necessari per l'estrazione SQL. Non inserire credenziali reali nei file
versionati o nei log.

La simulazione FTP richiede anche `FTP_SERVER`, `FTP_USER` e `FTP_PASSWORD`.
Controlla che i valori siano configurati e registra i nomi dei file che
verrebbero inviati. Non apre connessioni, non trasferisce file e non scrive la
password nei log.

### Query e file di riferimento

Le query non sono incluse nel repository. Predisporre in `src/SQL/` i file
richiesti dalla pipeline:

`candidature.txt`, `candidature_tipo.txt`, `enti.txt`, `volontari.txt`,
`volontari_tipo.txt`, `posizioni_a_bando.txt`, `programmi.txt`,
`progetti.txt` e `rinomina_bandi.txt`.

La pipeline usa inoltre il riferimento geografico in
`src/data/import/Countries-and-territories-EU-Vocabularies-Publications-Office-of-the-EU-it.csv`.
Per la generazione RDF, predisporre in `src/data/publish/` i metadati CSVW
(`*.csv-metadata.jsonld`) corrispondenti ai CSV da convertire.

## Esecuzione

Eseguire i comandi dalla cartella principale del repository:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install pandas numpy SQLAlchemy python-dotenv pyodbc rdflib csvw
python src/main_pipeline.py
```

Per forzare una nuova esecuzione delle query anche quando i CSV grezzi sono già
presenti:

```powershell
python src/main_pipeline.py --force-extract
```

Senza `--force-extract`, per ogni dataset viene riutilizzato il file locale
`src/data/raw/<nome>_raw.csv` se già presente. I file `*.example.csv` descritti
sotto non hanno quel nome e non vengono usati automaticamente dalla pipeline.

## Dati di esempio e pubblicazione

I file `src/data/raw/*.example.csv` sono campioni ridotti e alterati, destinati
solo a illustrare la struttura dei dati. I valori numerici non negativi
riconosciuti come tali sono stati sostituiti per fascia
(`0–10` → `5`, `>10–100` → `50`, `>100` → `200`);
altri contenuti, come i valori testuali, non sono stati trasformati da questa
regola. Questi file non sono dati statistici attendibili e la modifica dei
numeri non equivale ad anonimizzazione: non usarli come input di produzione o
per valutazioni di qualità e riservatezza.

Il `.gitignore` esclude le credenziali, le query SQL locali, i CSV grezzi
ordinari e i principali output generati (CSV e Turtle). Prima di aggiungere
qualsiasi dato al repository, verificarne provenienza, contenuto e
autorizzazione alla pubblicazione.

I CSV e gli artefatti RDF vengono scritti in `src/data/publish/`. Il log
`pipeline_execution.log` viene creato nella cartella da cui si avvia il comando.
