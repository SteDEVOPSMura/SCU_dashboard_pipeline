import json
from datetime import datetime
from pathlib import Path

QB_NAMESPACE = "http://purl.org/linked-data/cube#"
SCU_NAMESPACE = "https://w3id.org/italia/scu/onto/"

CANDIDATURE_TIPO_DIMENSIONS = [
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno del bando (YYYY); 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "settore_intervento",
        "settore_intervento",
        "projectSector",
        "Settore del progetto; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "sesso",
        "Sesso",
        "sexCode",
        "Codice del sesso; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "UE / EXTRA UE",
        "Categoria di cittadinanza",
        "citizenshipCategory",
        "Categoria UE, EXTRA UE o Non Definito; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "GMO",
        "Presenza di GMO",
        "gmoCategory",
        "Valori true/false; 'SUPPRESSED' indica un valore generalizzato e non un booleano.",
    ),
    (
        "AnnoNascita",
        "Anno di nascita",
        "birthYear",
        "Anno di nascita (YYYY); 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "titolo_studio",
        "Codice del titolo di studio",
        "educationLevelCode",
        "Codice del livello di istruzione; 'SUPPRESSED' indica un valore generalizzato.",
    ),
]

VOLONTARI_TIPO_DIMENSIONS = [
    *CANDIDATURE_TIPO_DIMENSIONS,
    (
        "StatoVolontario",
        "Stato del volontario",
        "volunteerStatus",
        "Stato del servizio; 'SUPPRESSED' indica un valore generalizzato.",
    ),
]

VOLONTARI_DIMENSIONS = [
    (
        "Bando",
        "Bando",
        "callName",
        "Nome del bando; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno del bando; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "TipoEnte",
        "Tipo di ente",
        "organizationType",
        "Tipo di ente espresso come etichetta; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "settore_intervento",
        "Settore del progetto",
        "projectSector",
        "Settore espresso come etichetta; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "CodiceNazioneSedeISO",
        "Codice ISO della nazione",
        "countryCode",
        "Codice ISO 3166-1 alpha-2; XK è convenzionale e non assegnato ufficialmente; 'SUPPRESSED' e 'Non Disponibile' sono marcatori.",
    ),
    (
        "CodiceContinenteSede",
        "Codice del continente",
        "continentCode",
        "Codice CLV: 1 Europa, 2 Africa, 3 Asia, 4 America, 5 Oceania; 'SUPPRESSED' e 'Non Disponibile' sono marcatori.",
    ),
    (
        "GMO",
        "Presenza di GMO",
        "gmoCategory",
        "Valori true/false; 'SUPPRESSED' indica un valore generalizzato e non un booleano.",
    ),
    (
        "TipologiaGMO",
        "Tipologia GMO",
        "gmoType",
        "Etichetta della tipologia GMO; 'Non Definito' e 'SUPPRESSED' non sono codici di vocabolario.",
    ),
    (
        "StatoVolontario",
        "Stato del volontario",
        "volunteerStatus",
        "Stato del servizio; 'SUPPRESSED' indica un valore generalizzato.",
    ),
]

VOLONTARI_TRAILING_DIMENSIONS = [
    (
        "CodiceRegioneISTAT",
        "Codice ISTAT della regione sede del progetto",
        "istatRegionCode",
        "Codice ISTAT per le regioni italiane; '00' è un valore storico non valido, mentre 'Non Disponibile' e 'SUPPRESSED' sono marcatori.",
    ),
]

CANDIDATURE_DIMENSIONS = [
    (
        "Bando",
        "Bando",
        "callName",
        "Nome del bando; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno del bando; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "settore_intervento",
        "Settore del progetto",
        "projectSector",
        "Settore espresso come etichetta; 'SUPPRESSED' indica un valore generalizzato.",
    ),
    (
        "CodiceNazioneISO",
        "Codice ISO della nazione",
        "countryCode",
        "Codice ISO 3166-1 alpha-2; XK è convenzionale e non assegnato ufficialmente; 'SUPPRESSED' e 'Non Disponibile' sono marcatori.",
    ),
    (
        "CodiceContinente",
        "Codice del continente",
        "continentCode",
        "Codice CLV: 1 Europa, 2 Africa, 3 Asia, 4 America, 5 Oceania; 'SUPPRESSED' e 'Non Disponibile' sono marcatori.",
    ),
    (
        "GMO",
        "Presenza di GMO",
        "gmoCategory",
        "Valori true/false; 'SUPPRESSED' indica un valore generalizzato e non un booleano.",
    ),
]

POSIZIONI_DIMENSIONS = [
    (
        "Bando",
        "Bando",
        "callName",
        "Nome del bando.",
    ),
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno del bando.",
    ),
    (
        "CodiceNazioneISO",
        "Codice ISO della nazione",
        "countryCode",
        "Codice ISO 3166-1 alpha-2; XK è convenzionale e non assegnato ufficialmente; 'Tutti' e 'Non Disponibile' sono marcatori.",
    ),
    (
        "CodiceContinente",
        "Codice del continente",
        "continentCode",
        "Codice CLV: 1 Europa, 2 Africa, 3 Asia, 4 America, 5 Oceania; 'Tutti' e 'Non Disponibile' sono marcatori.",
    ),
    (
        "TipoEnte",
        "Tipo di ente",
        "organizationType",
        "Tipo di ente espresso come etichetta; 'Tutti' indica un valore generalizzato.",
    ),
    (
        "settore_intervento",
        "Settore del progetto",
        "projectSector",
        "Settore espresso come etichetta; 'Tutti' indica un valore generalizzato.",
    ),
]

PROGETTI_DIMENSIONS = [
    (
        "Bando",
        "Bando",
        "callName",
        "Nome del bando.",
    ),
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno del bando.",
    ),
    (
        "TipoEnte",
        "Tipo di ente",
        "organizationType",
        "Tipo di ente espresso come etichetta.",
    ),
    
    (
        "AmbitoAzione",
        "Ambito",
        "actionScope",
        "Ambito del progetto espresso come etichetta di SKOS/CPSV.",
    ),
    (
        "settore_intervento",
        "Settore",
        "projectSector",
        "Settore del progetto espresso come etichetta di SKOS/CPSV.",
    ),
    (
        "area_intervento",
        "Area",
        "interventionArea",
        "Area di intervento del progetto espressa come etichetta di SKOS/CPSV.",
    ),
]

PROGRAMMI_DIMENSIONS = [
    (
        "Bando",
        "Bando",
        "callName",
        "Nome del bando.",
    ),
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno del bando.",
    ),
    (
        "Programma",
        "Programma",
        "publicServiceIdentifier",
        "Identificativo del programma come risorsa CPSV-AP_IT. 'Non Definito' indica un codice assente.",
    ),
    (
        "TipoEnte",
        "Tipo di ente",
        "organizationType",
        "Tipo di ente espresso come etichetta COV-AP_IT.",
    ),
    (
        "AmbitoAzione",
        "Ambito di azione",
        "actionScope",
        "Ambito di azione espresso come concetto SKOS/CPSV-AP_IT.",
    ),
    (
        "settore_intervento",
        "Settore",
        "projectSector",
        "Settore espresso come concetto SKOS/CPSV-AP_IT.",
    ),
]

ENTI_DIMENSIONS = [
    (
        "Bando",
        "Bando",
        "callName",
        "Nome del bando.",
    ),
    (
        "anno_bando",
        "Anno del bando",
        "callYear",
        "Anno di rifermiento del bando.",
    ),
    (
        "TipoEnte",
        "Tipo di ente",
        "organizationType",
        "Tipo di ente espreso come etichetta COV-AP_IT.",
    ),
    (
        "RuoloEnte",
        "Ruolo dell'ente",
        "organizationRole",
        "Ruolo di Ente Capofila o Ente di Accoglienza espresso come codice del ruolo.",
    ),
]



