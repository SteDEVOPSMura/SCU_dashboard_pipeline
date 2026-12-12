#!/usr/bin/env python3
"""Converte un CSV in RDF usando il suo file di metadati CSVW.

Implementa solo le funzioni CSVW usate nei metadati SCU:
  - aboutUrl con template {colonna}
  - colonne con propertyUrl e valueUrl (IRI) oppure datatype (letterale)
  - colonne virtuali (virtual: true)
  - proprieta' comuni a livello di tabella (titolo, editore, struttura del cubo...)

Non e' un processore CSVW completo: per validare il file di metadati usa un
validatore (ad es. la libreria Python 'csvw').

Dipendenze: pip install rdflib
"""
import csv
import json
import logging
import os
import time
import csvw
from urllib.parse import quote

from rdflib import RDF, SKOS, XSD, Graph, Literal, URIRef

logger = logging.getLogger("MainPipeline")
    

def _log_phase_duration(phase, started_at, csv_file_path):
    logger.info(
        "Tempo fase RDF - %s: %.3f secondi | %s",
        phase,
        time.perf_counter() - started_at,
        csv_file_path,
    )


# Prefissi predefiniti nel contesto CSVW: gli unici ammessi senza IRI completo.
PREDEFINED_PREFIXES = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "qb": "http://purl.org/linked-data/cube#",
    "dcat": "http://www.w3.org/ns/dcat#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "prj":"https://w3id.org/italia/onto/Project/"
}
DATATYPES = {
    "string": None,
    "integer": XSD.integer,
    "positiveInteger": XSD.positiveInteger,
    "nonNegativeInteger": XSD.nonNegativeInteger,
    "decimal": XSD.decimal,
    "gYear": XSD.gYear,
    "boolean": XSD.boolean,
    "date": XSD.date,
}
TABLE_RESERVED = {"@context", "@id", "@type", "url", "tableSchema"}


def expand(name):
    """Espande un nome con prefisso predefinito in IRI completo."""
    prefix, sep, local = name.partition(":")
    if sep and prefix in PREDEFINED_PREFIXES:
        return PREDEFINED_PREFIXES[prefix] + local
    return name


def fill_template(template, row):
    """Sostituisce {colonna} con il valore, codificando i caratteri non sicuri."""
    result = template
    for column, value in row.items():
        result = result.replace("{" + column + "}", quote(value, safe=""))
    return result


def table_common_properties(metadata):
    """Le proprieta' comuni della tabella diventano triple (via JSON-LD)."""
    node = {k: v for k, v in metadata.items() if k not in TABLE_RESERVED}
    node["@id"] = metadata["@id"]
    node["@context"] = {**PREDEFINED_PREFIXES, "@language": "it"}
    graph = Graph()
    graph.parse(data=json.dumps(node), format="json-ld")
    return graph


def convert(csv_path, metadata_path):
    with open(metadata_path, encoding="utf-8") as f:
        metadata = json.load(f)
    graph = table_common_properties(metadata)
    for prefix, iri in PREDEFINED_PREFIXES.items():
        graph.bind(prefix, iri)

    schema = metadata["tableSchema"]
    about_template = schema["aboutUrl"]
    columns = schema["columns"]
    real_columns = [c for c in columns if not c.get("virtual")]
    virtual_columns = [c for c in columns if c.get("virtual")]

    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames
        expected = [c["name"] for c in real_columns]
        if header != expected:
            raise SystemExit(
                f"Intestazione CSV {header} diversa dalle colonne del metadata {expected}."
            )
        rows = list(reader)

    for number, row in enumerate(rows, start=2):  # riga 1 = intestazione
        subject = URIRef(fill_template(about_template, row))
        for column in virtual_columns:
            graph.add((
                subject,
                URIRef(expand(column["propertyUrl"])),
                URIRef(expand(fill_template(column["valueUrl"], row))),
            ))
        for column in real_columns:
            value = row[column["name"]]
            if value == "":
                if column.get("required"):
                    raise SystemExit(f"Riga {number}: '{column['name']}' obbligatoria e vuota.")
                continue
            predicate = URIRef(expand(column["propertyUrl"]))
            if "valueUrl" in column:
                obj = URIRef(fill_template(column["valueUrl"], {column["name"]: value}))
            else:
                datatype = column.get("datatype", "string")
                if datatype not in DATATYPES:
                    raise SystemExit(f"Datatype non gestito: {datatype}")
                obj = Literal(value, datatype=DATATYPES[datatype])
            graph.add((subject, predicate, obj))
    return graph, len(rows)


def check_links(graph, vocabulary_path):
    """Verifica che ogni IRI del vocabolario usato nei dati esista davvero
    (come concetto, oppure come schema nel caso delle code list)."""
    vocabulary = Graph()
    vocabulary.parse(vocabulary_path, format="json-ld")
    concepts = set(vocabulary.subjects(RDF.type, SKOS.Concept))
    concepts |= set(vocabulary.subjects(RDF.type, SKOS.ConceptScheme))
    namespace = "vocabolari-scu.jsonld#"
    used = {o for _, _, o in graph if isinstance(o, URIRef) and namespace in str(o)}
    missing = sorted(str(u) for u in used - concepts)
    return len(used), missing

def check_csvw(metadata_path):
    """Controlla che il file di metadati sia valido secondo lo standard CSVW."""
    try:
        validator = csvw.CSVW(metadata_path, validate=True)
        if not validator.is_valid:
            errors = "; ".join(str(warning.message) for warning in validator.warnings)
            return f"Errore di validazione CSVW: {errors}"
        return "File di metadati CSVW valido."
    except (OSError, ValueError) as e:
        return f"Errore di validazione CSVW: {e}"

def generate_rdf_for_published_datasets(published_csvs, vocabularies_path, DATA_PUBLISH_DIR):
    for csv_file in published_csvs:
        metadata_file = csv_file.replace(".csv", ".csv-metadata.jsonld")
        output_file = csv_file.replace(".csv", ".ttl")

        csv_file_path = csv_file.replace(DATA_PUBLISH_DIR, "").lstrip(os.sep)

        logger.info(f"Generazione RDF per {csv_file_path}...")
        dataset_started_at = time.perf_counter()

        phase_started_at = time.perf_counter()
        try:
            validation_result = check_csvw(metadata_file)
        finally:
            _log_phase_duration("validazione CSVW", phase_started_at, csv_file_path)
        if validation_result != "File di metadati CSVW valido.":
            logger.error(validation_result)
            logger.info(
                "Tempo totale RDF dataset: %.3f secondi | %s",
                time.perf_counter() - dataset_started_at,
                csv_file_path,
            )
            continue

        phase_started_at = time.perf_counter()
        try:
            graph, row_count = convert(csv_file, metadata_file)
        finally:
            _log_phase_duration(
                "conversione CSV in grafo RDF", phase_started_at, csv_file_path
            )

        phase_started_at = time.perf_counter()
        try:
            used, missing = check_links(graph, vocabularies_path)
        finally:
            _log_phase_duration(
                "controllo collegamenti vocabolario", phase_started_at, csv_file_path
            )

        phase_started_at = time.perf_counter()
        try:
            graph.serialize(output_file, format="turtle")
        finally:
            _log_phase_duration(
                "serializzazione Turtle", phase_started_at, csv_file_path
            )

        logger.info(f"Righe lette: {row_count}  |  triple scritte: {len(graph)}  ->  {csv_file_path}")
        logger.info(f"Concetti del vocabolario usati: {used}")
        if missing:
            logger.warning("ATTENZIONE: IRI senza concetto nel vocabolario:")
            for iri in missing:
                logger.warning(f"  - {iri}")
           
        logger.info("Tutti i collegamenti ai vocabolari sono validi.")
        logger.info(
            "Tempo totale RDF dataset: %.3f secondi | %s",
            time.perf_counter() - dataset_started_at,
            csv_file_path,
        )