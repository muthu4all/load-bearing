"""Check your own JSON documents against this specification's JSON Schemas.

    pip install jsonschema
    python spec/validate.py my-tender.exam.json [more files...]
    python spec/validate.py --schema spec/schemas/exam.schema.json my-file.json
    python spec/validate.py --examples          # check every file in spec/examples

The schema is picked from the file name: "<anything>.<kind>.json", where <kind> is a schema's name
(e.g. exam, problem-card) or its first or last word (e.g. policy for autonomy-policy). Use --schema to choose one
yourself. Exits 0 if every file is valid, 1 otherwise.

Part of the Architecture Atlas by Muthukumar Subramanian (https://muthu4all.github.io/). MIT licensed.
"""
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMAS = os.path.join(HERE, "schemas")


def kinds():
    out = {}
    for path in sorted(glob.glob(os.path.join(SCHEMAS, "*.schema.json"))):
        name = os.path.basename(path)[: -len(".schema.json")]
        words = name.split("-")
        for alias in (name, words[0], words[-1]):
            out.setdefault(alias, path)
    return out


def pick(doc_path, table):
    base = os.path.basename(doc_path)
    best = None
    for alias, schema in table.items():
        if base.endswith("." + alias + ".json") and (best is None or len(alias) > len(best[0])):
            best = (alias, schema)
    return best[1] if best else None


def main(argv):
    try:
        import jsonschema
    except ImportError:
        print("This needs the jsonschema package: pip install jsonschema")
        return 2
    if not hasattr(jsonschema, "Draft202012Validator"):
        print(f"These schemas use JSON Schema 2020-12, which needs jsonschema 4 or newer (you have {jsonschema.__version__}): "
              "pip install -U jsonschema")
        return 2
    schema_path, files = None, []
    i = 0
    while i < len(argv):
        if argv[i] == "--schema":
            schema_path = argv[i + 1]; i += 2; continue
        if argv[i] == "--examples":
            files += sorted(glob.glob(os.path.join(HERE, "examples", "*.json"))); i += 1; continue
        files.append(argv[i]); i += 1
    if not files:
        print(__doc__); return 2
    table, bad = kinds(), 0
    for f in files:
        sp = schema_path or pick(f, table)
        if not sp:
            print(f"??    {f}: can't tell which schema to use; name it <anything>.<kind>.json "
                  f"(kinds: {', '.join(sorted(os.path.basename(v)[:-12] for v in set(table.values())))}) or pass --schema")
            bad += 1; continue
        schema = json.load(open(sp, encoding="utf-8"))
        doc = json.load(open(f, encoding="utf-8"))
        cls = jsonschema.validators.validator_for(schema)
        errs = sorted(cls(schema, format_checker=getattr(cls, "FORMAT_CHECKER", None)).iter_errors(doc), key=lambda e: list(e.path))
        if errs:
            bad += 1
            print(f"FAIL  {f}  ({os.path.basename(sp)}): {len(errs)} problem(s)")
            for e in errs[:20]:
                where = "/".join(str(p) for p in e.path) or "(top level)"
                print(f"     {where}: {e.message}")
        else:
            print(f"OK    {f}  ({os.path.basename(sp)})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
