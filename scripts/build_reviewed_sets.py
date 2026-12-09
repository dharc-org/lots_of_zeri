"""
Marca come revisionati i set di lotti dei cataloghi revisionati → reviewed_sets.ttl

    <set> crm:P2_has_type zac:reviewed .

per ogni set raggiunto da: catalogo zac:reviewed -P70_documents-> asta -P16_used_specific_object-> set.
Così la query `lotto` fa un solo salto (lotto ← set) invece di lotto → set → asta → catalogo
per tutti i ~670k lotti a ogni richiesta.

Eseguito in automatico dal qlever-indexer (docker-compose.yml) prima di qlever-index.
Solo libreria standard (l'immagine QLever ha python3 ma non rdflib).
    python3 build_reviewed_sets.py <data_dir> <out_file>
"""
import re
import sys
from pathlib import Path

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else DATA / "reviewed_sets.ttl"
CATALOGUES = DATA / "zac_catalogues_metadata_8_7_2026.ttl"   # tenere allineato a docker-compose.yml
LOT_FILES = sorted((DATA / "lots_chuncks").glob("zac_lot_descriptions_part*.nt"))

ZAC = "http://w3id.org/zac/"
CRM = "http://www.cidoc-crm.org/cidoc-crm/"
P2, P70, P16 = f"<{CRM}P2_has_type>", f"<{CRM}P70_documents>", f"<{CRM}P16_used_specific_object>"
REVIEWED = f"<{ZAC}reviewed>"
AUCTION_T, SET_T = "<http://vocab.getty.edu/aat/300054751>", "<http://vocab.getty.edu/aat/300411307>"

# Turtle dei cataloghi (serializzato da rdflib): soggetto a inizio riga, predicati indentati.
# Ogni P70 è su una riga sua: "    crm:P70_documents zac:1003_auction ;"
SUBJECT = re.compile(r"^(zac:\S+|<[^>]+>)\s")
P70_LINE = re.compile(r"^\s+crm:P70_documents (zac:\S+|<[^>]+>) [;.]$")
# tipo, anche come continuazione di una lista: "    crm:P2_has_type aat:300054751 ;" / "        aat:300054751,"
TYPE_LINE = re.compile(r"^\s+(?:crm:P2_has_type )?aat:(300054751|300411307) *[;,.]$")


def iri(term: str) -> str:
    return f"<{ZAC}{term[4:]}>" if term.startswith("zac:") else term


assert iri("zac:1003_auction") == "<http://w3id.org/zac/1003_auction>"
assert P70_LINE.match("    crm:P70_documents zac:b1210_auction ;").group(1) == "zac:b1210_auction"
assert TYPE_LINE.match("    crm:P2_has_type aat:300054751 ;").group(1) == "300054751"
assert TYPE_LINE.match("        aat:300411307 .").group(1) == "300411307"
assert not TYPE_LINE.match("    crm:P14_carried_out_by aat:300054751 ;")


def main():
    reviewed, documents, uses = set(), {}, {}      # doc | doc→[asta] | asta→[set]
    types = {AUCTION_T: set(), SET_T: set()}       # stessi vincoli di tipo della vecchia query

    def add(s, p, o):
        if p == P2 and o == REVIEWED:
            reviewed.add(s)
        elif p == P2 and o in types:
            types[o].add(s)
        elif p == P70:
            documents.setdefault(s, []).append(o)
        elif p == P16:
            uses.setdefault(s, []).append(o)

    subject, p70_seen, p70_parsed = None, 0, 0
    with open(CATALOGUES, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if m := SUBJECT.match(line):
                subject = iri(m.group(1))
            if (m := TYPE_LINE.match(line)) and subject:
                add(subject, P2, f"<http://vocab.getty.edu/aat/{m.group(1)}>")
            if "crm:P70_documents" in line:
                p70_seen += 1
                if (m := P70_LINE.match(line)) and subject:
                    add(subject, P70, iri(m.group(1)))
                    p70_parsed += 1
    # formato del TTL cambiato → meglio fermare il build che marcare male
    assert p70_seen == p70_parsed, f"P70 letti {p70_parsed}/{p70_seen}: formato TTL cambiato"

    for f in LOT_FILES:                             # N-Triples: "<s> <p> <o> ." una per riga
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                parts = line.split(" ", 2)
                if len(parts) == 3 and parts[1] in (P2, P70, P16):
                    add(parts[0], parts[1], parts[2].rstrip().removesuffix(" ."))

    sets = {st for d in reviewed for a in documents.get(d, []) if a in types[AUCTION_T]
            for st in uses.get(a, []) if st in types[SET_T]}
    tmp = OUT.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        for st in sorted(sets):
            fh.write(f"{st} {P2} {REVIEWED} .\n")
    tmp.replace(OUT)                                # niente file a metà se fallisce
    print(f"{OUT}: {len(sets)} set revisionati ({len(reviewed)} cataloghi revisionati, {p70_parsed} P70)")


if __name__ == "__main__":
    main()
