import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

VOCABULARY_NAMESPACE = (
    "https://www.politichegiovanili.gov.it/dati-aperti/"
    "vocabolari-scu.jsonld#"
)

import country_reference
 
EU_COUNTRY_BASE = "http://publications.europa.eu/resource/authority/country"
ITALIAN_REGION_BASE = (
    "https://w3id.org/italia/controlled-vocabulary/"
    "territorial-classifications/regions"
)
SUPPRESSED_DEF = "Valore soppresso per tutela della riservatezza (k-anonimato)"
 
# codice regione -> nome (inverto il dizionario nome -> codice)
_REGION_LABELS = {
    code: name
    for name, code in country_reference.ITALIAN_REGION_CODES_BY_NAME.items()
}
_REGION_CODES = tuple(sorted(_REGION_LABELS))
 
# codici nazione (alfa-3, come nei CSV pubblicati)
_COUNTRY_CODES = tuple(sorted(country_reference.ISO_COUNTRY_CODES))
 


@dataclass(frozen=True)
class Vocabulary:
    scheme_id: str
    title: str
    concept_prefix: str
    column: str                      # colonna dei CSV pubblicati
    static_values: tuple = ()        # valori fissi, se esistono
    closed: bool = False             # True: i dati non possono avere altri valori
    markers: dict = field(default_factory=dict)  # valore generalizzato -> definizione
    strip_slug_prefix: str = ""      # prefisso da togliere dallo slug
    labels: dict = field(default_factory=dict)   # codice -> etichetta
    matches: dict = field(default_factory=dict)  # codice -> corrispondenza ontologica
    notes: dict = field(default_factory=dict)    # codice -> nota


ISTAT_CLAIST_EDU_BASE = (
    "https://w3id.org/italia/stat/controlled-vocabulary/"
    "education-and-labour/education-and-training/education-level"
)

EDUCATION_CODES = {
    "Nessun Titolo di Studio": "CTS_0",
    "Scuola primaria": "CTS_1",
    "Diploma di scuola secondaria di 1° grado": "CTS_2",
    "Diploma di scuola secondaria di 2° grado": "CTS_3",
    "Laurea triennale": "CTS_6",
    "Laurea specialistica o magistrale": "CTS_7",
    "Conseguito all'estero e non riconosciuto in Italia": "_U",
}


AGID_SUBJECT_MATTERS = (
    "https://w3id.org/controlled-vocabulary/"
    "classifications-for-public-services/public-services-subject-matters/"
)

VOCABULARIES = (
    Vocabulary("bandi-scu", 
               "Bandi del Servizio Civile Universale",
               "bando-scu", 
               column="bando", 
               strip_slug_prefix="scu-",
               markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
               ),
               
    Vocabulary("tipo-ente", 
               "Tipo di ente", 
               "tipo-ente", 
               column="tipo_ente",
               static_values=(
                   "PRIVATO",
                    "PUBBLICO",
                    "SUPPRESSED"
                    ),
               closed=True,
               markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
               ),
    Vocabulary("ruolo-ente-scu", 
               "Ruolo dell'ente", 
               "ruolo", 
               column="ruolo_ente",
               static_values=(
                   "Ente Capofila", 
                   "Ente di Accoglienza",
                   "SUPPRESSED"),
                closed=True,
                markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
                ),
                
    Vocabulary("settore-intervento-scu", 
               "Settore di intervento",
               "settore-intervento", 
               column="settore_intervento",
               markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
                   
               ),   
    Vocabulary("area-intervento-scu",
               "Area di intervento",
               "area-intervento",
               column="area_intervento",
               markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
               ),
    Vocabulary(
            "ambiti-azione-scu",
            "Ambiti di azione SCU",
            "ambiti-azione",
            column="ambito_azione",
            static_values=(
                "AMB_01", "AMB_02", "AMB_03", "AMB_04", "AMB_05",
                "AMB_06", "AMB_07", "AMB_08", "AMB_09", "AMB_10",
                "AMB_11", "AMB_12", "AMB_13", "AMB_14",
                "SUPPRESSED",
            ),
            closed=True,
            labels={
                "AMB_01": "Sostegno, inclusione e partecipazione delle persone fragili nella vita sociale e culturale del Paese",
                "AMB_02": "Crescita della resilienza delle comunità",
                "AMB_03": "Rafforzamento della coesione sociale, anche attraverso l'incontro tra diverse generazioni e l'avvicinamento dei cittadini alle istituzioni",
                "AMB_04": "Tutela del diritto alla salute per favorire l'accesso ai servizi e garantire l'autonomia e il benessere delle persone",
                "AMB_05": "Tutela, valorizzazione, promozione e fruibilità dei beni artistici, culturali e ambientali",
                "AMB_06": "Contrasto alla illegalità, alla violenza e alle dipendenze, anche attraverso attività di prevenzione e di educazione",
                "AMB_07": "Accessibilità alla educazione scolastica, con particolare riferimento alle aree d'emergenza educativa e benessere nelle scuole",
                "AMB_08": "Diffusione della cultura dello sport e promozione dell'attività motoria, al fine di migliorare la vita delle persone favorendo l'integrazione sociale",
                "AMB_09": "Gestione, manutenzione, tutela e valorizzazione del territorio, con particolare riferimento alle aree caratterizzate da rischio sismico, dissesto idrogeologico e da consumo del suolo",
                "AMB_10": "Promozione della cultura italiana all'estero e sostegno alle comunità di italiani all'estero",
                "AMB_11": "Promozione della pace e diffusione della cultura dei diritti e loro tutela, anche per la riduzione delle ineguaglianze e delle discriminazioni",
                "AMB_12": "Recupero e valorizzazione delle piccole comunità e sviluppo di quelle rurali anche attraverso l'utilizzo degli strumenti dell'agricoltura sociale",
                "AMB_13": "Riqualificazione delle periferie e delle aree degradate delle città",
                "AMB_14": "Tutela e valorizzazione delle risorse naturali, della biodiversità, degli ecosistemi e degli animali attraverso modelli sostenibili di consumo e sviluppo",
                "SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)",
            },
            matches={
                # 2: Salute, benessere e assistenza
                "AMB_01": ("broadMatch", AGID_SUBJECT_MATTERS + "2"),
                "AMB_02": ("broadMatch", AGID_SUBJECT_MATTERS + "2"),
                "AMB_03": ("broadMatch", AGID_SUBJECT_MATTERS + "2"),
                "AMB_04": ("broadMatch", AGID_SUBJECT_MATTERS + "2"),
                # 10: Cultura e tempo libero (nota: tocca anche 11 - Ambiente)
                "AMB_05": ("broadMatch", AGID_SUBJECT_MATTERS + "10"),
                # 8: Giustizia e sicurezza pubblica (nota: per le dipendenze tocca anche 2)
                "AMB_06": ("broadMatch", AGID_SUBJECT_MATTERS + "8"),
                # 1: Educazione e formazione
                "AMB_07": ("broadMatch", AGID_SUBJECT_MATTERS + "1"),
                # 10: Cultura e tempo libero (altLabel ufficiale include "impianti sportivi")
                "AMB_08": ("broadMatch", AGID_SUBJECT_MATTERS + "10"),
                # 11: Ambiente (nota: tocca anche 5 - Catasto e urbanistica)
                "AMB_09": ("broadMatch", AGID_SUBJECT_MATTERS + "11"),
                # 10: Cultura e tempo libero (nota: per comunità all'estero tocca anche 6)
                "AMB_10": ("broadMatch", AGID_SUBJECT_MATTERS + "10"),
                # 8: Giustizia e sicurezza pubblica
                "AMB_11": ("relatedMatch", AGID_SUBJECT_MATTERS + "8"),
                # 15: Agricoltura e pesca (nota: agricoltura sociale tocca anche 2)
                "AMB_12": ("broadMatch", AGID_SUBJECT_MATTERS + "15"),
                # 5: Catasto e urbanistica
                "AMB_13": ("broadMatch", AGID_SUBJECT_MATTERS + "5"),
                # 11: Ambiente
                "AMB_14": ("broadMatch", AGID_SUBJECT_MATTERS + "11"),
            },
            notes={
                "AMB_05": "Ambito SCU combinato: mappato su 'Cultura e tempo libero' (10), con affinità secondaria verso 'Ambiente' (11).",
                "AMB_06": "Mappato su 'Giustizia e sicurezza pubblica' (8) per illegalità/violenza; per le dipendenze afferisce anche a 'Salute, benessere e assistenza' (2).",
                "AMB_09": "Include prevenzione del rischio sismico/idrogeologico e tutela del suolo: mappato su 'Ambiente' (11), con affinità verso 'Catasto e urbanistica' (5).",
                "AMB_10": "Mappato su 'Cultura e tempo libero' (10) per la promozione culturale; i servizi alle comunità all'estero toccano anche 'Anagrafe e stato civile' (6).",
                "AMB_12": "Integra sviluppo delle aree rurali/piccoli comuni ('Agricoltura e pesca', 15) e agricoltura sociale ('Salute, benessere e assistenza', 2).",
            },
            markers={
                "SUPPRESSED": (
                    "Valore assegnato dalla trasformazione di k-anonimato per "
                    "evitare l'esposizione di celle a bassa frequenza."
                ),
            }

    ),

    Vocabulary(
        "titolo-studio-scu",
        "Titolo di studio",
        "titolo-studio",
        column="titolo_studio",
        static_values=(
            "CTS_0",
            "CTS_1",
            "CTS_2",
            "CTS_3",
            "CTS_6",
            "CTS_7",
            "_U",
            "SUPPRESSED",
        ),
        closed=True,
        labels={
            "CTS_0": "Nessun Titolo di Studio",
            "CTS_1": "Scuola primaria",
            "CTS_2": "Diploma di scuola secondaria di 1° grado",
            "CTS_3": "Diploma di scuola secondaria di 2° grado",
            "CTS_6": "Laurea triennale",
            "CTS_7": "Laurea specialistica o magistrale",
            "_U": "Conseguito all'estero e non riconosciuto in Italia",
            "SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)",
        },
        matches={
            "CTS_0": ("exactMatch", f"{ISTAT_CLAIST_EDU_BASE}/CTS_0"),
            "CTS_1": ("closeMatch", f"{ISTAT_CLAIST_EDU_BASE}/CTS_1"),
            "CTS_2": ("closeMatch", f"{ISTAT_CLAIST_EDU_BASE}/CTS_2"),
            "CTS_3": ("closeMatch", f"{ISTAT_CLAIST_EDU_BASE}/CTS_3"),
            "CTS_6": ("exactMatch", f"{ISTAT_CLAIST_EDU_BASE}/CTS_6"),
            "CTS_7": ("closeMatch", f"{ISTAT_CLAIST_EDU_BASE}/CTS_7"),
        },
        notes={
            "CTS_1": (
                "Allineato alla codifica CTS del vocabolario ISTAT/CLAIST; "
                "verificare la corrispondenza puntuale con i codici di dettaglio."
            ),
            "CTS_2": (
                "Allineato alla codifica CTS del vocabolario ISTAT/CLAIST per il "
                "primo ciclo di istruzione."
            ),
            "CTS_3": (
                "Raggruppa i percorsi di istruzione secondaria di secondo grado "
                "secondo la classificazione ISTAT/CLAIST."
            ),
            "CTS_7": (
                "Raggruppa lauree magistrali/specialistiche e a ciclo unico "
                "nella classificazione ISTAT/CLAIST."
            ),
            "_U": (
                "Valore locale SCU: titolo conseguito all'estero e non "
                "riconosciuto in Italia, privo di corrispondenza diretta."
            ),
        },
        markers={
            "SUPPRESSED": (
                "Valore assegnato dalla trasformazione di k-anonimato per "
                "evitare l'esposizione di celle a bassa frequenza."
            ),
        },
        ),
        Vocabulary("classe-cittadinanza-scu",
                   "Classe di Cittadinanza",
                   "classe-cittadinanza",
                   column="classe_cittadinanza",
                   static_values=(
                       "UE",
                       "EXTRA UE",
                       "Non Definito",
                       "SUPPRESSED"
                   ),
                   notes={
                       "UE": "Cittadinanza di uno Stato membro dell'Unione Europea.",
                          "EXTRA UE": "Cittadinanza di uno Stato non appartenente all'Unione Europea.",
                          "Non Definito": "Cittadinanza non specificata o non disponibile.",},
                   closed=True,
                    markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
                     ),
        Vocabulary("titolo-studio-conseguimento-scu",
                   "Titolo di Studio Conseguimento",
                   "titolo-studio-conseguimento",
                   column="titolo_studio_conseguimento",
                   static_values=(
                       "1",
                       "2",
                       "3",
                       "_U",
                       "SUPPRESSED"
                   ),
                   notes={
                       "1": "Conseguito in Italia",
                       "2": "Conseguito all'estero e riconosciuto in Italia",
                       "3": "Conseguito all'estero e non riconosciuto in Italia",
                       
                   },
                   closed=True,
                   markers={"SUPPRESSED": "Valore soppresso per tutela della riservatezza (k-anonimato)"}
                    ),


    
    Vocabulary("nazione-sede-scu",
               "Nazione della sede",
               "nazione-sede",
               column="nazione_sede",
               static_values=_COUNTRY_CODES + ("SUPPRESSED",),
               closed=True,
               labels={"SUPPRESSED": SUPPRESSED_DEF},
               matches={c: ("exactMatch", f"{EU_COUNTRY_BASE}/{c}")
                        for c in _COUNTRY_CODES},
               markers={"SUPPRESSED": SUPPRESSED_DEF}
               ),
 
    Vocabulary("regione-sede-scu",
               "Regione della sede",
               "regione-sede",
               column="regione_sede",
               static_values=_REGION_CODES + ("SUPPRESSED",),
               closed=True,
               labels={**_REGION_LABELS, "SUPPRESSED": SUPPRESSED_DEF},
               matches={
                   code: ("exactMatch", f"{ITALIAN_REGION_BASE}/{code}")
                   for code in _REGION_CODES
                   if code.isdigit()
               },
               markers={"SUPPRESSED": SUPPRESSED_DEF}
               ),
 
    # Anni: nessun static_values, i valori si ricavano dal CSV come per "bando"
    
 
    Vocabulary("anno-nascita-scu",
               "Anno di nascita",
               "anno-nascita",
               column="anno_nascita",
               markers={"SUPPRESSED": SUPPRESSED_DEF}
               ),
 
    
    # Tipologia GMO (categorie): valori ricavati dal CSV
    Vocabulary("tipologia-gmo-scu",
               "Tipologia GMO",
               "tipologia-gmo",
               column="tipologia_gmo",
               markers={"SUPPRESSED": SUPPRESSED_DEF}
               ),

    Vocabulary("stato-volontario-scu",
               "Stato dell'operatore volontario",
               "stato-volontario",
               column="stato_volontario",
               markers={"SUPPRESSED": SUPPRESSED_DEF}
               ),
)



def _read_column_values(csv_paths, column_name):
    values, found = set(), False
    for csv_path in csv_paths:
        with Path(csv_path).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if column_name not in (reader.fieldnames or ()):
                continue
            found = True
            for row in reader:
                value = row.get(column_name)
                if value is not None and value.strip():
                    values.add(value)
    if not found:
        return None
    return values


def _slugify(value):
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return slug or hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def _labels_for(vocab, csv_paths):
    fixed = set(vocab.static_values) | set(vocab.markers)
    data_values = _read_column_values(csv_paths, vocab.column)
    if data_values is None:
        return None
    if vocab.closed:
        unexpected = data_values - fixed
        if unexpected:
            raise ValueError(
                f"Valori non previsti per {vocab.column}: {sorted(unexpected)}"
            )
        return fixed
    labels = fixed | data_values
    if not labels:
        raise ValueError(f"Nessun valore trovato per la colonna '{vocab.column}'.")
    return labels


def _concepts(vocab, values):
    p = vocab.strip_slug_prefix
    slugs = {}
    for value in values:
        if vocab.labels:
            slugs[value] = value                  # il codice resta com'è
        else:
            slug = _slugify(value)
            slugs[value] = slug[len(p):] if p and slug.startswith(p) else slug
    slug_counts = Counter(slugs.values())

    concepts = []
    mapping = []
    for value in sorted(values, key=lambda v: (v.casefold(), v)):
        slug = slugs[value]
        if slug_counts[slug] > 1:
            slug = f"{slug}-{hashlib.sha256(value.encode('utf-8')).hexdigest()[:8]}"
        pref = vocab.labels.get(value, value)
        mapping.append((value, slug))
        concept = {
            "@id": f"scu-voc:{vocab.concept_prefix}-{slug}",
            "@type": "skos:Concept",
            "skos:inScheme": f"scu-voc:{vocab.scheme_id}",
            "skos:prefLabel": {"@language": "it", "@value": pref},
        }
        if vocab.labels:
            concept["skos:notation"] = value
        if value in vocab.markers:
            concept["skos:definition"] = {"@language": "it",
                                          "@value": vocab.markers[value]}
        if value in vocab.matches:
            prop, iri = vocab.matches[value]
            concept[f"skos:{prop}"] = {"@id": iri}
        if value in vocab.notes:
            concept["skos:note"] = {"@language": "it", "@value": vocab.notes[value]}
        concepts.append(concept)
    return concepts, mapping

def generate_controlled_vocabularies(csv_paths, output_path):
    csv_paths = tuple(csv_paths)
    graph = []
    map = []
    for vocab in VOCABULARIES:
        labels = _labels_for(vocab, csv_paths)
        if labels is None:
            continue
        graph.append({
            "@id": f"scu-voc:{vocab.scheme_id}",
            "@type": "skos:ConceptScheme",
            "skos:prefLabel": {"@language": "it", "@value": vocab.title},
        })
        concepts, vocab_mapping = _concepts(vocab, labels)
        map.append({
            "title": vocab.title,
            "column": vocab.column,
            "mapping": vocab_mapping,
        })
        graph.extend(concepts)

    payload = {
        "@context": {
            "skos": "http://www.w3.org/2004/02/skos/core#",
            "scu-voc": VOCABULARY_NAMESPACE,
            "skos:inScheme": {"@type": "@id"},
        },
        "@graph": graph,
    }
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return map, str(output_path)