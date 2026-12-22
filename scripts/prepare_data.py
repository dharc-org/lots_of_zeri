"""
Prepara le triple derivate da caricare in QLever insieme ai dati originali.

Eseguito in automatico dal qlever-indexer (docker-compose.yml) prima di qlever-index:
    python3 prepare_data.py <data_dir> <out_file>
Solo libreria standard (l'immagine QLever ha python3 ma non rdflib).

###############################################################################
#  MODIFICHE AI DATI AL CARICAMENTO SU QLEVER
#
#  I file in data/ NON vengono toccati. Questo script scrive UN file in più
#  (/index/derived.ttl) che qlever-index carica insieme agli altri.
#  Solo aggiunte, nessuna tripla originale viene tolta o cambiata.
#
#  1. Set di lotti revisionati
#       <set> crm:P2_has_type zac:reviewed .
#     per ogni set raggiunto da:
#       catalogo (zac:reviewed) -P70_documents-> asta (aat:300054751)
#                               -P16_used_specific_object-> set (aat:300411307)
#     Usato da: query `lotto` (tab Lotti, revisionati in evidenza).
#     Perché: un solo salto (lotto <- set) invece di lotto -> set -> asta ->
#     catalogo per tutti i ~670k lotti a ogni richiesta.
#
#  2. Indice di ordinamento dei lotti come intero
#       <lot> zac:lot_index_value "N"^^xsd:integer .
#     da:
#       <lot> crm:P1_is_identified_by <id> .
#       <id>  crm:P2_has_type zac:lot_index ; rdfs:label "N" .
#     Usato da: `lotto` (ordine "In evidenza"), `catalogo_related_lotti`,
#     `evento_related_lotti`, `set_di_lotti` (slider prec/succ).
#     Perché: la label è una stringa; convertirla in query con xsd:integer su
#     670k lotti costa. Intero precalcolato e attaccato al lotto = nessun cast
#     e un salto in meno. Label non intera -> saltata e segnalata (il lotto
#     finisce in fondo all'ordine). La label originale resta com'è.
#     Catalogo senza alcun zac:lot_index nei dati -> posizione ricavata dal
#     numero nell'URI del lotto (<catalogo>_lot_<numero>): 1, 2, 3 ... 10, 11;
#     "12-bis" subito dopo "12"; numeri non leggibili ("I24") in coda.
###############################################################################
"""
import re
import sys
from pathlib import Path

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else DATA / "derived.ttl"
# tenere allineati a docker-compose.yml
CATALOGUES = [DATA / "zac_catalogues_metadata_8_7_2026.ttl",
              DATA / "zac_additional_catalogues_11_12_2026.ttl"]
LOT_FILES = sorted((DATA / "lots_chuncks").glob("zac_lot_descriptions_part*.nt"))

ZAC = "http://w3id.org/zac/"
AAT = "http://vocab.getty.edu/aat/"
CRM = "http://www.cidoc-crm.org/cidoc-crm/"
RDFS_LABEL = "<http://www.w3.org/2000/01/rdf-schema#label>"
XSD_INT = "<http://www.w3.org/2001/XMLSchema#integer>"
P1, P2 = f"<{CRM}P1_is_identified_by>", f"<{CRM}P2_has_type>"
P70, P16 = f"<{CRM}P70_documents>", f"<{CRM}P16_used_specific_object>"
REVIEWED, LOT_INDEX = f"<{ZAC}reviewed>", f"<{ZAC}lot_index>"
LOT_INDEX_VALUE = f"<{ZAC}lot_index_value>"
AUCTION_T, SET_T = f"<{AAT}300054751>", f"<{AAT}300411307>"

# Turtle dei cataloghi (serializzato da rdflib, nessun literal su più righe):
#   soggetto a colonna 0, "    predicato oggetto ;", liste "    p o1,\n        o2 ;"
WANTED = {"crm:P2_has_type": P2, "crm:P70_documents": P70, "crm:P16_used_specific_object": P16}
TERM = re.compile(r"zac:[^\s,;]+|aat:\d+|<[^>]+>")
# label del lot_index: "12", "12"^^xsd:..., " 12 " → 12
INT_LABEL = re.compile(r'^"\s*(\d+)\s*"')


# <http://w3id.org/zac/1003_lot_12-bis> → ("1003", "12-bis")
LOT_IRI = re.compile(r"^<" + re.escape(ZAC) + r"(.+?)_lot_(.+)>$")
MAX_LOT_NO = 99999                                 # oltre: errore di lettura (es. "70707070...")


def lot_sort_key(number: str):
    """Ordine naturale: 1, 2, 10, 12, 12-bis; non numerici in coda."""
    m = re.match(r"\d+", number)
    if m and int(m[0]) <= MAX_LOT_NO:
        return 0, int(m[0]), number[m.end():]
    return 1, 0, number


assert sorted(["10", "I24", "1", "12-bis", "100", "2", "12", "7070707070"], key=lot_sort_key) \
    == ["1", "2", "10", "12", "12-bis", "100", "7070707070", "I24"]


def iri(term: str) -> str:
    for pfx, ns in (("zac:", ZAC), ("aat:", AAT)):
        if term.startswith(pfx):
            return f"<{ns}{term[len(pfx):]}>"
    return term


def turtle_triples(lines):
    """(s, p, o) per i soli predicati WANTED, con oggetti IRI."""
    subject = pred = None
    cont = False                                   # riga precedente finita con ',' → stessa lista
    for line in lines:
        line = line.rstrip()
        if not line or line.startswith("@"):
            subject = pred = None; cont = False
            continue
        if not line[0].isspace():                  # nuovo soggetto (+ eventuale primo predicato)
            s, _, body = line.partition(" ")
            subject = iri(s)
        elif cont:
            body = None
        else:
            body = line.strip()
        if body is not None:
            p, _, objs = body.partition(" ")
            pred = WANTED.get(p)
        else:
            objs = line.strip()
        cont = line.endswith(",")
        if pred and subject:
            for o in TERM.findall(objs):
                yield subject, pred, iri(o)


_t = list(turtle_triples([
    "zac:1003_auction a crm:E7_Activity ;",
    "    crm:P2_has_type aat:300054751 ;",
    "    crm:P16_used_specific_object zac:1003,",
    "        zac:1003_lots ;",
    "    rdfs:label \"Asta, Parigi\" .",
    "zac:1003 crm:P70_documents zac:1003_auction .",
]))
assert _t == [("<http://w3id.org/zac/1003_auction>", P2, AUCTION_T),
              ("<http://w3id.org/zac/1003_auction>", P16, "<http://w3id.org/zac/1003>"),
              ("<http://w3id.org/zac/1003_auction>", P16, "<http://w3id.org/zac/1003_lots>"),
              ("<http://w3id.org/zac/1003>", P70, "<http://w3id.org/zac/1003_auction>")], _t
assert [INT_LABEL.match(x) and int(INT_LABEL.match(x)[1]) for x in
        ('"12"', '"12"^^<http://www.w3.org/2001/XMLSchema#integer>', '" 7 "', '"89-a"', '"bis"')] \
    == [12, 12, 7, None, None]


def main():
    # 1. revisionati
    reviewed, documents, uses = set(), {}, {}      # doc | doc→[asta] | asta→[set]
    types = {AUCTION_T: set(), SET_T: set()}
    # 2. lot_index
    ids_of_lot, index_ids, labels = {}, set(), {}  # id→[lotto] | id tipati lot_index | id→label grezza
    lots_of_cat = {}                               # catalogo → {numero nell'URI: lotto}

    def add(s, p, o):
        if p == P2 and o == REVIEWED:
            reviewed.add(s)
        elif p == P2 and o in types:
            types[o].add(s)
        elif p == P2 and o == LOT_INDEX:
            index_ids.add(s)
        elif p == P70:
            documents.setdefault(s, []).append(o)
        elif p == P16:
            uses.setdefault(s, []).append(o)

    p70_seen = p70_parsed = 0
    for f in CATALOGUES:
        text = f.read_text(encoding="utf-8")
        assert '"""' not in text, f"{f.name}: literal su più righe, il parser per righe non basta"
        p70_seen += text.count("crm:P70_documents")
        for s, p, o in turtle_triples(text.splitlines()):
            add(s, p, o)
            p70_parsed += p == P70
    # formato del TTL cambiato → meglio fermare il build che marcare male
    assert p70_parsed >= p70_seen, f"P70 letti {p70_parsed}/{p70_seen}: formato TTL cambiato"

    for f in LOT_FILES:                             # N-Triples: "<s> <p> <o> ." una per riga
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                parts = line.split(" ", 2)
                if len(parts) != 3:
                    continue
                s, p, o = parts[0], parts[1], parts[2].rstrip().removesuffix(" .")
                if p == P1:
                    ids_of_lot.setdefault(o, []).append(s)
                    if (m := LOT_IRI.match(s)):
                        lots_of_cat.setdefault(m[1], {})[m[2]] = s
                elif p == RDFS_LABEL and s.endswith('_index>'):   # solo candidati: le label sono milioni
                    labels[s] = o
                elif p in (P2, P70, P16):
                    add(s, p, o)

    # 1. set revisionati
    sets = {st for d in reviewed for a in documents.get(d, []) if a in types[AUCTION_T]
            for st in uses.get(a, []) if st in types[SET_T]}

    # 2. lotto → indice intero (più indici sullo stesso lotto → il minimo)
    lot_index, bad = {}, []
    for ix in index_ids:
        m = INT_LABEL.match(labels.get(ix, ""))
        if not m:
            bad.append((ix, labels.get(ix)))
            continue
        for lot in ids_of_lot.get(ix, []):
            lot_index[lot] = min(int(m[1]), lot_index.get(lot, 1 << 62))

    # cataloghi senza lot_index: posizione progressiva dal numero di lotto
    from_number = 0
    for lots in lots_of_cat.values():
        if any(lot in lot_index for lot in lots.values()):
            continue
        for pos, number in enumerate(sorted(lots, key=lot_sort_key), 1):
            lot_index[lots[number]] = pos
            from_number += 1

    tmp = OUT.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        for st in sorted(sets):
            fh.write(f"{st} {P2} {REVIEWED} .\n")
        for lot, n in sorted(lot_index.items()):
            fh.write(f'{lot} {LOT_INDEX_VALUE} "{n}"^^{XSD_INT} .\n')
    tmp.replace(OUT)                                # niente file a metà se fallisce
    print(f"{OUT}:")
    print(f"  1. {len(sets)} set revisionati ({len(reviewed)} cataloghi revisionati, {p70_parsed} P70)")
    print(f"  2. {len(lot_index)} lotti con lot_index intero ({len(index_ids)} identificativi lot_index, "
          f"{from_number} ricavati dal numero di lotto)")
    if bad:
        print(f"  ATTENZIONE: {len(bad)} lot_index senza label intera (lotti in fondo all'ordine), es. {bad[:5]}")


if __name__ == "__main__":
    main()
