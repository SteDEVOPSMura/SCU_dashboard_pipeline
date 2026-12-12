# SCU Dashboard Pipeline

Pipeline ETL per la preparazione e la pubblicazione di dati aperti sul
Servizio Civile Universale (SCU). Legge estrazioni da SQL Server o CSV locali,
normalizza e aggrega i dati, applica la generalizzazione configurata, esegue
controlli di qualità e produce CSV, vocabolari JSON-LD e, con metadati CSVW
validi, rappresentazioni RDF in Turtle. Al termine tenta di trasferire via FTP
i file presenti nella cartella di pubblicazione.

## Flusso di elaborazione

L'orchestratore è `src/main_pipeline.py`. La sequenza corrente è:

1. **Estrazione**: esegue le query SQL locali e salva i risultati in
   `src/data/raw/`. Se trova già un file `<dataset>_raw.csv`, lo riutilizza,
   salvo che `FORCE_REEXTRACT` sia impostata a `true`.
2. **Pulizia e normalizzazione**: uniforma dimensioni come genere,
   cittadinanza, titoli di studio, anni, paesi, regioni e bandi; aggrega le
   misure sulle dimensioni risultanti.
3. **Generalizzazione**: per i dataset configurati, accorpa gruppi con
   conteggio inferiore a `k=5` e usa `SUPPRESSED` per i valori generalizzati.
   Dopo l'aggregazione finale, il file viene scritto solo se tutti i conteggi
   sono interi, finiti e almeno pari a 5. Se l'anonimizzazione fallisce o anche
   un solo conteggio non supera il controllo, il dataset è escluso dai risultati
   dello stage e il file non viene creato né riutilizzato.
4. **Controlli di qualità**: controlla completezza, domini ammessi, misure
   numeriche, duplicati, coerenza di alcuni totali e il conteggio minimo dei
   quattro dataset soggetti al controllo k: `Candidature.csv`,
   `Candidature_tipo.csv`, `Volontari.csv` e `Volontari_tipo.csv`.
   Il controllo k legge rispettivamente `num_domande_presentate` oppure
   `num_volontari`; la soglia è `k≥5`, quindi un conteggio pari a 5 è ammesso.
5. **Pubblicazione**: scrive i CSV in `src/data/publish/`, genera
   `vocabolari-scu.jsonld` e tenta la conversione in Turtle. La conversione
   richiede metadati CSVW validi per i CSV; i metadati non validi fanno saltare
   la conversione del relativo dataset.
6. **Trasferimento FTP**: apre una connessione FTP e invia tutti i file
   regolari presenti direttamente in `src/data/publish/`, senza filtrare per
   estensione.

**Comportamento dei controlli:** il controllo k nello stage di anonimizzazione
impedisce il salvataggio e il riutilizzo del dataset non conforme. Un file
non conforme già presente nella cartella `anonymized` non viene però eliminato
dal disco; non viene restituito agli stage successivi. Gli altri problemi
rilevati dal controllo qualità vengono registrati nel log e, in generale, non
bloccano la pubblicazione. Se manca uno dei due dataset Candidature necessari
al confronto dei totali, quel confronto interrompe la pipeline. La
generalizzazione non costituisce da sola una certificazione di anonimato:
verificare i risultati prima della diffusione.

L'upload usa FTP standard, che non cifra credenziali né contenuti. Per dati
riservati, non usare FTP non cifrato: predisporre un trasporto sicuro prima di
abilitare l'invio.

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
FORCE_REEXTRACT=false
FTP_SERVER=<server>
FTP_IS_ANONYMOUS=true
FTP_USER=<utente>
FTP_PASSWORD=<password>
```

`DB_DRIVER`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` e `DB_PASSWORD` sono
necessari per l'estrazione SQL. `FORCE_REEXTRACT` controlla se forzare
l'estrazione: impostarla a `true` per rieseguire le query oppure a `false` per
riutilizzare i CSV grezzi esistenti.

Per l'upload, configurare `FTP_SERVER` e `FTP_IS_ANONYMOUS`. Il codice corrente
interpreta un valore non vuoto di `FTP_IS_ANONYMOUS` come accesso anonimo; per
questa modalità, impostarlo a `true`. `FTP_USER` e `FTP_PASSWORD` sono previsti
per l'accesso autenticato, ma quel ramo attualmente può terminare con errore:
non considerarlo operativo finché non viene corretto. La password non viene
scritta nei log. Poiché l'upload prende tutti i file presenti in `publish`,
controllare la cartella prima dell'invio e non lasciarvi backup o file non
destinati al server. Non inserire credenziali reali nei file versionati.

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

Esempio PowerShell per forzare una nuova esecuzione delle query:

```powershell
$env:FORCE_REEXTRACT = "true"
python src/main_pipeline.py
```

Per non forzare l'estrazione:

```powershell
$env:FORCE_REEXTRACT = "false"
python src/main_pipeline.py
```

Con `FORCE_REEXTRACT` falso o non impostato, la pipeline riutilizza
`src/data/raw/<nome>_raw.csv` se già presente. I file `*.example.csv` descritti
sotto non hanno quel nome e non vengono usati automaticamente.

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
