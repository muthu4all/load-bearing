#!/usr/bin/env python3
"""lb-scan: suggest Load-Bearing survey scores from a code repository.

Load-Bearing surveys an existing application before AI agents start calling it.
A person scores ten checks from 0 to 4. This scanner reads a repository and
suggests scores (0-3, never 4) for the seven checks code can reveal, with the
findings behind each score. It writes a JSON file that follows the
load-bearing/scan-result 0.1 schema.

Usage:
    python lb_scan.py PATH [--out NAME.scan.json] [--md summary.md] [--context AGENTS.md] [--online]

--context writes a draft AGENTS.md: the shared brief a team and its AI coding
tools work from (stack, commands, ground rules, weak spots, TODOs for a person).

Privacy: the scanner reads files locally and never sends code anywhere.
--online only fetches public end-of-life dates from endoflife.date.

Standard library only, Python 3.9+. MIT License.
Author: Muthukumar Subramanian.
"""

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import urllib.request

TOOL_NAME = "lb-scan"
TOOL_VERSION = "0.2.0"

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT_FILE = os.path.join(HERE, "eol_snapshot.json")
EOL_API = "https://endoflife.date/api/v1/products/"

MAX_BYTES = 1024 * 1024          # skip files over 1 MB
SOON_DAYS = 548                  # 18 months
LONG_PAST_YEARS = 5              # "long out of support" for a 0 on lifecycle
FINDINGS_PER_KIND = 25           # cap repeated findings of one kind

# --------------------------------------------------------------------------
# Products tracked for end of life (slugs on endoflife.date) and our labels.
# --------------------------------------------------------------------------
PRODUCTS = {
    "nodejs": "Node.js",
    "python": "Python",
    "django": "Django",
    "eclipse-temurin": "Java (Eclipse Temurin)",
    "spring-boot": "Spring Boot",
    "apache-struts": "Apache Struts",
    "dotnet": ".NET",
    "dotnetfx": ".NET Framework",
    "php": "PHP",
    "laravel": "Laravel",
    "ruby": "Ruby",
    "rails": "Ruby on Rails",
    "go": "Go",
    "express": "Express",
    "react": "React",
    "angular": "Angular",
    "angularjs": "AngularJS",
    "vue": "Vue",
    "nextjs": "Next.js",
}

# Apache announced the end of life of Struts 1 on 2013-04-05
# (https://struts.apache.org/struts1eol-announcement.html). endoflife.date's
# v1 data only carries that date for the 1.3 line (1.2 has no date, 1.0 and
# 1.1 are missing), so every 1.x version is pinned to it here.
STRUTS1_EOL = "2013-04-05"

# Lines whose successor is a rewrite, not an upgrade: out of support here
# means "no supported successor on the same line" (a 0 on lifecycle).
DISCONTINUED_NOTES = {
    "apache-struts:1": "Struts 2 is a different framework, so moving off Struts 1 means rewriting the web layer.",
    "angularjs": "Angular (2 and later) is a different framework, so moving off AngularJS means a rewrite.",
    "python:2": "Python 3 is not compatible with Python 2, so the move is a port, not an upgrade.",
}

# --------------------------------------------------------------------------
# File classification
# --------------------------------------------------------------------------
SKIP_DIRS = {
    "node_modules", ".git", ".hg", ".svn", "vendor", "venv", ".venv", "env",
    "dist", "build", "__pycache__", ".tox", ".nox", ".mypy_cache",
    ".pytest_cache", ".idea", ".vscode", ".next", ".nuxt", ".gradle",
    ".terraform", ".cache", "bower_components", "target",
}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".avif", ".tif",
    ".tiff", ".psd", ".pdf", ".zip", ".gz", ".tgz", ".bz2", ".xz", ".7z",
    ".rar", ".jar", ".war", ".ear", ".class", ".exe", ".dll", ".so", ".dylib",
    ".o", ".a", ".lib", ".pyc", ".pyo", ".whl", ".woff", ".woff2", ".ttf",
    ".otf", ".eot", ".mp3", ".mp4", ".mov", ".avi", ".wav", ".ogg", ".webm",
    ".wasm", ".db", ".sqlite", ".sqlite3", ".bin", ".dat", ".iso", ".dmg",
    ".pkl", ".npy", ".npz", ".parquet", ".avro",
}
CODE_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".kt",
    ".scala", ".groovy", ".cs", ".vb", ".fs", ".go", ".rb", ".php", ".c",
    ".cc", ".cpp", ".cxx", ".h", ".hpp", ".rs", ".swift", ".m", ".mm",
    ".cbl", ".cob", ".cpy", ".pl", ".pm", ".sh", ".ps1", ".sql", ".jsp",
    ".aspx", ".vue", ".svelte", ".dart", ".ex", ".exs", ".erl", ".clj",
    ".lua",
}
CONFIG_EXT = {
    ".env", ".properties", ".yml", ".yaml", ".ini", ".cfg", ".conf", ".toml",
    ".json", ".xml", ".config", ".tf", ".tfvars", ".gradle", ".hcl",
}
LOCK_FILES = {
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
    "poetry.lock", "pipfile.lock", "composer.lock", "gemfile.lock", "go.sum",
    "cargo.lock", "packages.lock.json",
}
ENV_SAFE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".defaults", ".tmpl")

TEST_PATH_RE = re.compile(
    r"(?i)(^|/)(tests?|__tests__|testing)/|(^|/)src/test/|(^|/)test_[^/]+\.py$|"
    r"_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$|(Test|Tests|IT)\.(java|kt|cs|scala|groovy)$|"
    r"_spec\.rb$|Test\.php$"
)

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
CHECK_ORDER = ["lifecycle", "security", "crypto", "tests", "observability", "interfaces", "people"]
PREFIX = {"lifecycle": "EOL", "crypto": "CRY", "security": "SEC", "tests": "TST",
          "observability": "OBS", "interfaces": "INT", "people": "PPL"}

LEVEL_NAMES = {0: "Fails, no path", 1: "Fails, known path", 2: "Holds today, not for agents",
               3: "Ready for agents, with care"}

# The ten Load-Bearing checks: name and survey question.
CHECK_INFO = {
    "security": ("Security under agents", "Can an agent call this app with its own identity, only the scopes it needs, and no way to smuggle in instructions?"),
    "crypto": ("Encryption and post-quantum", "Do you know every place this app uses cryptography, and can you change the algorithms without a rewrite?"),
    "load": ("Load at agent scale", "What happens when callers multiply by 10 or 100, and some of them retry in a loop?"),
    "lifecycle": ("Dependencies and end of life", "Is anything this app stands on (runtime, framework, database, vendor) out of support, or about to be?"),
    "compliance": ("Rules that apply", "Do you know which rules apply once agents act through this app, and can you prove you meet them?"),
    "interfaces": ("What agents can reach", "Is there a safe, documented way for an agent to read and act, other than scraping screens?"),
    "data": ("Data readiness", "Is the data an agent will read correct, current, and allowed to be read for this purpose?"),
    "tests": ("Testability", "If an agent, or anyone, changes this app tomorrow, would you know it still behaves as it does today?"),
    "observability": ("Traces and receipts", "Could you replay what an agent did through this app last Tuesday, and why?"),
    "people": ("People and knowledge", "Who still understands this app well enough to say whether an agent's change is right?"),
}
ALWAYS_NOT_SEEN = ["load", "data", "compliance"]


def _ext(rel):
    base = rel.rsplit("/", 1)[-1].lower()
    if base.startswith(".env"):
        return ".env"
    return os.path.splitext(base)[1]


def _base(rel):
    return rel.rsplit("/", 1)[-1]


def is_test_path(rel):
    return bool(TEST_PATH_RE.search(rel))


def is_env_file(rel):
    b = _base(rel).lower()
    if b == ".env" or b.startswith(".env.") or b.endswith(".env"):
        return not b.endswith(ENV_SAFE_SUFFIXES)
    return False


def is_lock(rel):
    return _base(rel).lower() in LOCK_FILES


def is_code(rel):
    return _ext(rel) in CODE_EXT


def is_config(rel):
    b = _base(rel).lower()
    return _ext(rel) in CONFIG_EXT or b in ("dockerfile", "jenkinsfile", "gemfile", "pipfile", "procfile") or is_env_file(rel)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def vtuple(v):
    out = []
    for p in re.split(r"[.\-]", str(v)):
        if p.isdigit():
            out.append(int(p))
        else:
            break
    return tuple(out)


# --------------------------------------------------------------------------
# End-of-life data
# --------------------------------------------------------------------------
def fetch_product(slug, timeout=20, user_agent="lb-scan-snapshot"):
    """Fetch one product from the endoflife.date v1 API, keep only what we need."""
    req = urllib.request.Request(EOL_API + slug, headers={"User-Agent": user_agent, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cycles = []
    for r in data["result"]["releases"]:
        eol = r.get("eolFrom") or bool(r.get("isEol"))
        latest = (r.get("latest") or {}).get("name")
        cycles.append({"cycle": str(r["name"]), "eol": eol, "latest": latest})
    return {"label": PRODUCTS.get(slug, slug), "cycles": cycles}


def load_snapshot(path=None):
    with open(path or SNAPSHOT_FILE, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_eol_data(online=False, snapshot_path=None, today=None):
    """Return (products, eol_data block for the output)."""
    snap = load_snapshot(snapshot_path)
    products = dict(snap["products"])
    meta = {"source": "endoflife.date (bundled snapshot)", "as_of": snap["as_of"]}
    if online:
        failed = []
        for slug in PRODUCTS:
            try:
                products[slug] = fetch_product(slug, timeout=15, user_agent="%s/%s" % (TOOL_NAME, TOOL_VERSION))
            except Exception as exc:  # network, HTTP or parse error: keep the snapshot entry
                failed.append("%s (%s)" % (slug, exc.__class__.__name__))
        if failed:
            sys.stderr.write("lb-scan: kept bundled data for: %s\n" % ", ".join(failed))
            meta = {"source": "endoflife.date (online, partly bundled snapshot)", "as_of": snap["as_of"]}
        else:
            meta = {"source": "endoflife.date (online)", "as_of": (today or _dt.date.today()).isoformat()}
    return products, meta


def match_cycle(product, version):
    cycles = {c["cycle"]: c for c in product.get("cycles", [])}
    parts = version.split(".")
    for n in range(len(parts), 0, -1):
        cand = ".".join(parts[:n])
        if cand in cycles:
            return cycles[cand]
    return None


def eol_state(eol, today):
    """Return (state, date or None): state is eol, soon or ok."""
    if isinstance(eol, str):
        d = _dt.date.fromisoformat(eol)
        if d <= today:
            return "eol", d
        if (d - today).days <= SOON_DAYS:
            return "soon", d
        return "ok", d
    if eol is True:
        return "eol", None
    return "ok", None


def best_supported(product, today):
    """Newest cycle that is supported today, as (cycle, eol date or None, latest)."""
    best = None
    for c in product.get("cycles", []):
        state, d = eol_state(c["eol"], today)
        if state == "eol":
            continue
        key = vtuple(c["cycle"])
        if best is None or key > best[0]:
            best = (key, c["cycle"], d, c.get("latest"))
    return None if best is None else best[1:]


# --------------------------------------------------------------------------
# Version spec parsing
# --------------------------------------------------------------------------
NODE_LTS = {"argon": "4", "boron": "6", "carbon": "8", "dubnium": "10", "erbium": "12",
            "fermium": "14", "gallium": "16", "hydrogen": "18", "iron": "20", "jod": "22", "krypton": "24"}


def parse_spec(spec):
    """Return (version, is_floor) from a spec like '^16.2', '>=3.9', '~> 6.1', '16.x', 'v18'.

    A floor is a lower bound with no upper bound (>=3.9): it says what is allowed,
    not what runs, so it never drives the lifecycle score on its own.
    """
    if spec is None:
        return None, False
    s = str(spec).strip()
    if not s or s.lower() in ("*", "latest", "x", "lts", "stable", "current", "node"):
        return None, False
    if s.lower().startswith(("git", "http", "file:", "link:", "workspace:", "npm:", "${", "$")):
        return None, False
    m = re.match(r"(?i)lts/(\w+)", s)
    if m:
        return NODE_LTS.get(m.group(1).lower()), False
    best = None
    for alt in s.split("||"):
        alt = alt.strip()
        mm = re.search(r"(\d+(?:\.\d+){0,2})", alt)
        if not mm:
            continue
        floor = alt.startswith(">") and "<" not in alt
        cand = (mm.group(1), floor)
        if best is None or vtuple(cand[0]) > vtuple(best[0]):
            best = cand
    return best if best else (None, False)


def java_major(v):
    v = v.replace("_", ".")
    if v.startswith("1.") and len(v.split(".")) > 1:
        return v.split(".")[1]
    return v.split(".")[0]


# --------------------------------------------------------------------------
# Content patterns
# --------------------------------------------------------------------------
# Crypto
RE_MD5 = re.compile(r"(?i)\bmd5(?:hex|_hex|digest)?\b|MD5CryptoServiceProvider")
RE_SHA1 = re.compile(r"(?i)\bsha-?1(?:hex)?\b|SHA1(?:Managed|CryptoServiceProvider)")
RE_SHA1_SIG = re.compile(r"(?i)\bsha1with(?:rsa|ecdsa|dsa)(?:encryption)?\b|\brsa-sha1\b|\becdsa-sha1\b")
RE_SECURITY_CONTEXT = re.compile(r"(?i)passw|pwd\b|credential|\bsign")
RE_DES = re.compile(r"\bDESede\b|\bTripleDES\b|\b3DES\b|[\"']DES(?:/|[\"'])|\bDES3?\.(?:new|Create|MODE_\w+)\b|"
                    r"\bDESCryptoServiceProvider\b|(?i:\bdes(?:-ede3?)?-(?:cbc|ecb|cfb|ofb)\b|\bdes-ede3?\b)")
RE_RC4 = re.compile(r"(?i)\b(?:rc4|arcfour|arc4)\b")
RE_ECB = re.compile(r"/ECB/|\bMODE_ECB\b|\bCipherMode\.ECB\b|\bmodes\.ECB\b|(?i:\baes-\d{3}-ecb\b)")
RE_WEAK_TLS = re.compile(r"\bTLSv1(?:\.[01])?(?![.\d_])|\bTLSv1(?:_1)?_method\b|\bSSLv[23]\b|"
                         r"PROTOCOL_(?:TLSv1(?:_1)?|SSLv[23])(?![_\d])|SslProtocols\.(?:Tls|Tls11|Ssl2|Ssl3)\b|"
                         r"\bVersion(?:TLS1[01]|SSL30)\b|\bTLS_1_[01]\b")
RE_CLASSICAL = re.compile(r"\b(?:RSA|ECDSA|ECDH|ECDHE|ECIES|EdDSA|Ed25519|X25519|X448|Ed448|secp256r1|secp384r1|"
                          r"secp521r1|secp256k1|prime256v1|P-256|P-384|P-521|RS256|RS384|RS512|ES256|ES384|ES512|"
                          r"PS256|PS384|PS512)\b|elliptic\.P(?:224|256|384|521)\b|\bECDiffieHellman\w*|\bECDsa\w*|"
                          r"\brsa\.(?:generate_private_key|GenerateKey)\b|\bec\.generate_private_key\b|"
                          r"generateKeyPair(?:Sync)?\(\s*['\"](?:rsa|rsa-pss|ec|ed25519|x25519)['\"]")
RE_PQ = re.compile(r"(?i)\bML[-_]?KEM(?:[-_]?(?:512|768|1024))?\b|\bML[-_]?DSA(?:[-_]?(?:44|65|87))?\b|\bSLH[-_]?DSA\w*|"
                   r"\bkyber\d*\b|\bdilithium\d*\b|\bsphincs\w*|\bX25519MLKEM768\b|\bX25519Kyber768\w*|"
                   r"\bSecP(?:256|384)r1MLKEM\d+\b|\bliboqs\b|\boqs\.(?:KeyEncapsulation|Signature)\b")
RSA_SIZE_PATTERNS = [
    re.compile(r"rsa\.generate_private_key\([^)]*?key_size\s*=\s*(\d{3,5})", re.S),
    re.compile(r"\bRSA\.generate\(\s*(\d{3,5})"),
    re.compile(r"KeyPairGenerator\.getInstance\(\s*\"RSA\"[\s\S]{0,300}?\.initialize\(\s*(\d{3,5})"),
    re.compile(r"generateKeyPair(?:Sync)?\(\s*['\"]rsa(?:-pss)?['\"][\s\S]{0,300}?modulusLength\s*:\s*(\d{3,5})"),
    re.compile(r"\bnew\s+RSACryptoServiceProvider\(\s*(\d{3,5})"),
    re.compile(r"\bRSA\.Create\(\s*(\d{3,5})"),
    re.compile(r"\brsa\.GenerateKey\([^,()]+,\s*(\d{3,5})"),
    re.compile(r"\bgenrsa\b[^\n]*?\b(\d{3,5})\b"),
    re.compile(r"(?i)\brsa[_-]?key[_-]?(?:size|length|bits)\s*[:=]\s*(\d{3,5})"),
]
RE_CRYPTO_MODULE = re.compile(r"(?i)crypt|cipher|kms|keys?\b|keystore|signing|signer|pki|tls|security")
RE_CRYPTO_QUICK = re.compile(r"(?i)md5|sha-?1|des|rc4|arcfour|arc4|ecb|tls|ssl|rsa|ec[dk]|ed25519|x25519|x448|"
                             r"secp|prime256|p-\d{3}|[rep]s\d{3}|elliptic|kem|dsa|kyber|dilithium|sphincs|oqs|genrsa")

# Secrets
SECRET_PATTERNS = [
    ("AWS access key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "critical",
     "Deactivate the key in AWS IAM now, check CloudTrail for its use, remove it from the code and git history, and load credentials from a secrets manager or a role."),
    ("private key (PEM)", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----"), "critical",
     "Replace the key pair, remove the file from the code and git history, and keep keys in a vault or key management service."),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{22,}"), "critical",
     "Revoke the token in GitHub now, remove it from the code and git history, and use a short-lived token from a secrets manager."),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"), "critical",
     "Revoke the token in Slack now, remove it from the code and git history, and load it from a secrets manager."),
    ("Stripe live key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}"), "critical",
     "Roll the key in the Stripe dashboard now, remove it from the code and git history, and load it from a secrets manager."),
]
SECRET_QUICK = re.compile(r"AKIA|ASIA|PRIVATE KEY|gh[pousr]_|github_pat_|xox[abposr]-|_live_")
GENERIC_KEYS = r"(?:password|passwd|pwd|secret|secret[_-]?key|api[_-]?key|apikey|access[_-]?key|auth[_-]?token|access[_-]?token|client[_-]?secret|private[_-]?key)"
RE_GENERIC_ASSIGN = re.compile(r"(?i)^\s*(?:export\s+)?[\"']?([A-Za-z0-9_.\-]*?" + GENERIC_KEYS + r")[\"']?\s*[:=]\s*[\"']?([^\s\"'#,;]*)")
RE_GENERIC_XML = re.compile(r"(?i)<(" + GENERIC_KEYS + r")>([^<]+)</")
RE_GENERIC_ADDKEY = re.compile(r"(?i)<add\s+key\s*=\s*\"([^\"]*" + GENERIC_KEYS + r")\"\s+value\s*=\s*\"([^\"]*)\"")
PLACEHOLDERS = {"changeme", "change_me", "change-me", "password", "secret", "none", "null", "nil", "true", "false",
                "todo", "tbd", "placeholder", "example", "redacted", "dummy", "test", "string", "str", "boolean",
                "integer", "number", "object", "required", "optional", "undefined", "empty"}
RE_SECRETS_MANAGER = re.compile(
    r"(?i)hashicorp/vault|\bhvac\b|VAULT_ADDR|vault\s+(?:kv|read|write)\b|secretsmanager|secrets[-_ ]manager|"
    r"azure[-.]keyvault|@azure/keyvault|\bKeyVault\b|key[-_ ]vault|google[-.]cloud[-.]secret[-_]?manager|"
    r"@google-cloud/secret-manager|secretmanager\.googleapis|\bsops\b|external-secrets|sealed-?secrets|"
    r"\bdoppler\b|\binfisical\b|\bconjur\b|AWS::SecretsManager|aws_secretsmanager|ssm:GetParameter|"
    r"get_parameter\(|GetParameterCommand")

# Tests
TEST_FRAMEWORKS = [
    ("pytest", r"\bpytest\b"), ("unittest", r"\bunittest\b"), ("JUnit", r"\bjunit\b"), ("TestNG", r"\btestng\b"),
    ("Jest", r"\bjest\b"), ("Mocha", r"\bmocha\b"), ("Vitest", r"\bvitest\b"), ("Jasmine", r"\bjasmine\b"),
    ("Playwright", r"@playwright/test"), ("Cypress", r"\bcypress\b"), ("xUnit", r"\bxunit\b"), ("NUnit", r"\bnunit\b"),
    ("MSTest", r"\bmstest\b|VisualStudio\.TestTools"), ("Go testing", r"\"testing\""), ("RSpec", r"\brspec\b"),
    ("Minitest", r"\bminitest\b"), ("PHPUnit", r"\bphpunit\b"), ("Supertest", r"\bsupertest\b"),
]
TEST_FRAMEWORKS = [(n, re.compile(p, re.I)) for n, p in TEST_FRAMEWORKS]
MANIFEST_NAMES = {"package.json", "pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pom.xml", "build.gradle",
                  "build.gradle.kts", "gemfile", "composer.json", "go.mod", "pipfile"}
CI_FILES_RE = re.compile(r"(?i)^\.github/workflows/[^/]+\.ya?ml$|^\.gitlab-ci\.yml$|(^|/)jenkinsfile$|"
                         r"^azure-pipelines\.ya?ml$|^\.circleci/config\.ya?ml$|^bitbucket-pipelines\.yml$|"
                         r"^\.travis\.yml$|^\.drone\.yml$|^\.buildkite/")
RE_CI_RUNS_TESTS = re.compile(
    r"(?i)\bpytest\b|python3?\s+-m\s+(?:unittest|pytest)|\b(?:npm|yarn|pnpm|bun)\s+(?:run\s+)?(?:test|t)\b|\bjest\b|"
    r"\bvitest\b|\bmocha\b|\bmvnw?\b[^\n]*\b(?:test|verify|install|package)\b|\bgradlew?\b[^\n]*\b(?:test|check|build)\b|"
    r"\bdotnet\s+test\b|\bgo\s+test\b|\brspec\b|\brake\s+test\b|\bphpunit\b|\btox\b|\bnox\b|\bmake\s+(?:test|check)\b|\bctest\b")

# Observability
LOG_LIBS = [
    ("Python logging", r"^\s*import logging\b|^\s*from logging\b|logging\.getLogger"),
    ("structlog", r"\bstructlog\b"), ("loguru", r"\bloguru\b"), ("python-json-logger", r"pythonjsonlogger|python-json-logger"),
    ("winston", r"\bwinston\b"), ("pino", r"\bpino\b"), ("bunyan", r"\bbunyan\b"), ("morgan", r"\bmorgan\b"),
    ("log4js", r"\blog4js\b"), ("SLF4J", r"(?i)\bslf4j\b"), ("Log4j", r"(?i)\blog4j"), ("Logback", r"(?i)\blogback\b"),
    ("java.util.logging", r"java\.util\.logging"), ("Commons Logging", r"org\.apache\.commons\.logging|commons-logging"),
    ("Microsoft.Extensions.Logging", r"\bILogger\b|Microsoft\.Extensions\.Logging"), ("Serilog", r"\bSerilog\b"),
    ("NLog", r"\bNLog\b"), ("log4net", r"\blog4net\b"), ("Go slog", r"\"log/slog\""), ("zap", r"go\.uber\.org/zap"),
    ("zerolog", r"github\.com/rs/zerolog"), ("logrus", r"sirupsen/logrus"), ("Ruby Logger", r"\bLogger\.new\b|Rails\.logger"),
    ("Monolog", r"(?i)\bmonolog\b"),
]
LOG_LIBS = [(n, re.compile(p, re.M)) for n, p in LOG_LIBS]
STRUCTURED_LOGS = {"structlog", "loguru", "python-json-logger", "winston", "pino", "bunyan", "Serilog", "zap",
                   "zerolog", "Go slog", "Monolog", "logrus"}
TRACING = [
    ("OpenTelemetry", r"(?i)opentelemetry"), ("Jaeger", r"(?i)\bjaeger"), ("Zipkin", r"(?i)\bzipkin"),
    ("Datadog APM", r"\bddtrace\b|\bdd-trace\b"), ("New Relic", r"(?i)\bnewrelic\b"),
    ("Elastic APM", r"(?i)elastic-apm|elasticapm|co\.elastic\.apm"), ("AWS X-Ray", r"(?i)aws-xray|xray_recorder|aws_xray_sdk"),
    ("Application Insights", r"(?i)applicationinsights"), (".NET ActivitySource", r"\bActivitySource\b"),
    ("Sentry tracing", r"(?i)traces_?sample_?rate"), ("OpenTracing", r"(?i)opentracing"),
]
TRACING = [(n, re.compile(p)) for n, p in TRACING]
RE_PRINTS = re.compile(r"^\s*print\(|console\.(?:log|error|warn)\(|System\.(?:out|err)\.print|Console\.Write(?:Line)?\(|"
                       r"fmt\.Print|^\s*puts\s|printStackTrace\(", re.M)
RE_REQUEST_ID = re.compile(r"(?i)x-request-id|x-correlation-id|request[_-]?id|correlation[_-]?id|traceparent|\bMDC\.put")

# Interfaces
RE_OPENAPI_BODY = re.compile(r"(?m)^\s*[\"']?(?:openapi|swagger)[\"']?\s*:\s*[\"']?[23]")
RE_API_FROM_CODE = re.compile(r"(?i)\bfastapi\b|springdoc|springfox|swashbuckle|@nestjs/swagger|swagger-ui-express|"
                              r"swagger-jsdoc|drf-spectacular|drf-yasg|flasgger|\bnswag\b|swaggo")
RE_GRAPHQL_CODE = re.compile(r"(?i)apollo-server|@apollo/server|\bgraphene\b|\bstrawberry\b|graphql-java|hotchocolate|gqlgen|"
                             r"\btype\s+Query\s*\{")
RE_MCP = re.compile(r"@modelcontextprotocol/sdk|\bFastMCP\b|^\s*(?:from|import)\s+mcp(?:\.|\s|$)|io\.modelcontextprotocol|"
                    r"\bModelContextProtocol\b|^\s*mcp(?:\[[^\]]*\])?\s*(?:[=<>~!]=?.*)?$|[\"']mcp(?:\[[^\]]*\])?(?:[=<>~!][^\"']*)?[\"']", re.M)
ROUTE_PATTERNS = re.compile(
    r"\b(?:app|router|server|api|routes?)\.(?:get|post|put|patch|delete|all|route)\(\s*['\"`]/|"
    r"@(?:app|bp|blueprint|router|api|\w+_bp)\.(?:route|get|post|put|patch|delete)\(|\burlpatterns\s*=|"
    r"@(?:Get|Post|Put|Patch|Delete|Request)Mapping\b|@RestController\b|@Path\(|\[Http(?:Get|Post|Put|Patch|Delete)\b|"
    r"\bMap(?:Get|Post|Put|Patch|Delete)\(|\bhttp\.HandleFunc\(|\.(?:GET|POST|PUT|PATCH|DELETE)\(\s*\"/|"
    r"\bRoute::(?:get|post|put|patch|delete|resource|apiResource)\(")
RE_RAILS_ROUTE = re.compile(r"(?m)^\s*(?:resources?|get|post|put|patch|delete)\s+['\":]")
RE_BMS = re.compile(r"\bDFHMSD\b|\bDFHMDF\b")
RE_JCL = re.compile(r"(?m)^//\w+\s+JOB\b")
RE_STRUTS_ACTION = re.compile(r"<action\s+[^>]*path\s*=")


# --------------------------------------------------------------------------
# The scanner
# --------------------------------------------------------------------------
class Scan:
    def __init__(self, root, products, today, use_git=True):
        self.root = os.path.abspath(root)
        self.name = os.path.basename(os.path.normpath(self.root)) or "repository"
        self.products = products
        self.today = today
        self.git = use_git and self._is_git_root()
        self.ignored_files, self.ignored_dirs = self._git_ignored() if self.git else (set(), [])
        self.files_scanned = 0
        self.all_files = []          # every relative path seen (text or not)
        self.manifests = {}          # rel -> text for files the lifecycle check parses
        self.pending = []            # findings without ids yet
        self.kind_counts = {}
        self.check_findings = {c: [] for c in CHECK_ORDER}
        # crypto state
        self.cry = {"retired": [], "weak_hash": [], "weak_tls": [], "weak_rsa": [], "rsa_ok": [],
                    "classical_files": {}, "pq_files": {}, "files": set()}
        # security state
        self.sec = {"secrets": 0, "env_files": 0, "manager": set(), "codeowners": False, "security_md": False}
        # tests state
        self.tst = {"source": 0, "tests": 0, "frameworks": set(), "ci": [], "ci_runs_tests": False}
        # observability state
        self.obs = {"logs": {}, "tracing": {}, "prints": 0, "request_id": None}
        # interfaces state
        self.itf = {"openapi": [], "api_from_code": [], "graphql": [], "proto": [], "mcp": [], "routes": [],
                    "screens": [], "batch": [], "pages": []}
        # people state
        self.ppl = {"readme": None, "docs": False, "md_count": 0, "codeowners": None}

    # ---- git helpers -----------------------------------------------------
    def _git(self, *args):
        try:
            r = subprocess.run(["git"] + list(args), cwd=self.root, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode != 0:
            return None
        return r.stdout.decode("utf-8", errors="replace")

    def _is_git_root(self):
        # Git signals are used only when PATH is the top of a git repository,
        # so a folder inside a bigger repository doesn't borrow its history.
        top = self._git("rev-parse", "--show-toplevel")
        if not top:
            return False
        a = os.path.normcase(os.path.realpath(top.strip()))
        b = os.path.normcase(os.path.realpath(self.root))
        return a == b

    def _git_ignored(self):
        out = self._git("ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z")
        files, dirs = set(), []
        if out:
            for p in out.split("\0"):
                if not p:
                    continue
                if p.endswith("/"):
                    dirs.append(p)
                else:
                    files.add(p)
        return files, dirs

    def commit(self):
        if not self.git:
            return None
        out = self._git("rev-parse", "HEAD")
        if out and re.match(r"^[a-f0-9]{7,40}$", out.strip()):
            return out.strip()
        return None

    # ---- findings --------------------------------------------------------
    def add(self, check, severity, title, kind=None, file=None, line=None, detail=None, fix=None):
        kind = kind or title
        key = (check, kind)
        self.kind_counts[key] = self.kind_counts.get(key, 0) + 1
        if self.kind_counts[key] > FINDINGS_PER_KIND:
            return None
        f = {"check": check, "severity": severity, "title": title}
        if file:
            f["file"] = file
        if line:
            f["line"] = int(line)
        if detail:
            f["detail"] = detail
        if fix:
            f["fix"] = fix
        self.pending.append(f)
        self.check_findings[check].append(f)
        return f

    def _overflow_notes(self):
        for (check, kind), n in sorted(self.kind_counts.items()):
            if n > FINDINGS_PER_KIND:
                extra = n - FINDINGS_PER_KIND
                f = {"check": check, "severity": "info",
                     "title": "%d more findings like '%s' are not listed." % (extra, kind[:80])}
                self.pending.append(f)
                self.check_findings[check].append(f)

    # ---- walking ---------------------------------------------------------
    def _ignored_dir(self, rel_dir):
        rd = rel_dir + "/"
        return any(rd == d or rd.startswith(d) for d in self.ignored_dirs)

    def walk(self):
        for dirpath, dirnames, filenames in os.walk(self.root):
            rel_dir = os.path.relpath(dirpath, self.root).replace(os.sep, "/")
            rel_dir = "" if rel_dir == "." else rel_dir
            keep = []
            for d in dirnames:
                r = (rel_dir + "/" if rel_dir else "") + d
                if d.lower() in SKIP_DIRS or os.path.islink(os.path.join(dirpath, d)) or self._ignored_dir(r):
                    continue
                keep.append(d)
            dirnames[:] = sorted(keep)
            for fn in sorted(filenames):
                rel = (rel_dir + "/" if rel_dir else "") + fn
                if rel in self.ignored_files:
                    continue
                yield rel, os.path.join(dirpath, fn)

    @staticmethod
    def read_text(path):
        try:
            if os.path.getsize(path) > MAX_BYTES:
                return None
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            return None
        if b"\x00" in data[:8192]:
            return None
        return data.decode("utf-8-sig", errors="replace")

    def run(self):
        for rel, path in self.walk():
            self.all_files.append(rel)
            if _ext(rel) in BINARY_EXT or os.path.islink(path):
                continue
            text = self.read_text(path)
            if text is None:
                continue
            self.files_scanned += 1
            self.scan_file(rel, text)
        results = {}
        for check in CHECK_ORDER:
            res = getattr(self, "finish_" + check)()
            if res is not None:
                results[check] = res
        self._overflow_notes()
        return results

    # ---- per-file dispatch ----------------------------------------------
    def scan_file(self, rel, text):
        base = _base(rel).lower()
        code, config, lock = is_code(rel), is_config(rel), is_lock(rel)
        if self._is_manifest(rel):
            self.manifests[rel] = text
        if lock:
            return
        self.scan_security(rel, text, code, config)
        if code or config:
            self.scan_crypto(rel, text)
        if code or config or base in MANIFEST_NAMES or base.startswith("requirements"):
            self.scan_observability(rel, text, code)
        self.scan_interfaces(rel, text, code, config)
        self.scan_tests_file(rel, text, code)
        self.scan_people_file(rel)

    @staticmethod
    def _is_manifest(rel):
        b = _base(rel).lower()
        if b in ("package.json", ".nvmrc", ".node-version", "pyproject.toml", "runtime.txt", ".python-version",
                 "pipfile", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json", "gemfile",
                 ".ruby-version", "go.mod", "renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json"):
            return True
        if b.startswith("requirements") and b.endswith(".txt") or ("/requirements/" in "/" + rel.lower() and b.endswith(".txt")):
            return True
        if b.endswith((".csproj", ".vbproj", ".fsproj")):
            return True
        if b == "dockerfile" or b.startswith("dockerfile.") or b.endswith(".dockerfile"):
            return True
        return False

    # ======================================================================
    # crypto
    # ======================================================================
    def scan_crypto(self, rel, text):
        if not RE_CRYPTO_QUICK.search(text):
            return
        test = is_test_path(rel)
        lines = text.splitlines()
        hit = False
        for i, line in enumerate(lines, 1):
            for rx, algo in ((RE_MD5, "MD5"), (RE_SHA1, "SHA-1")):
                if rx.search(line):
                    hit = True
                    window = "\n".join(lines[max(0, i - 4):i + 3])  # 3 lines either side
                    if RE_SECURITY_CONTEXT.search(window):
                        self.cry["retired"].append(rel)
                        self.add("crypto", "high", "%s used for passwords or signatures" % algo, kind="retired-hash",
                                 file=rel, line=i,
                                 detail="%s is retired for passwords and signatures. Seen near password or signing code." % algo,
                                 fix="Hash passwords with Argon2id, scrypt or bcrypt; sign with SHA-256 or stronger; re-hash stored values on next login.")
                    else:
                        self.cry["weak_hash"].append(rel)
                        self.add("crypto", "low", "%s in use (fine for checksums, not for passwords or signatures)" % algo,
                                 kind="weak-hash", file=rel, line=i,
                                 fix="Confirm it is only a checksum; otherwise switch to SHA-256 or stronger.")
            if RE_SHA1_SIG.search(line):
                hit = True
                self.cry["retired"].append(rel)
                self.add("crypto", "high", "SHA-1 signature algorithm", kind="retired-sig", file=rel, line=i,
                         fix="Sign with SHA-256 or stronger (and plan for ML-DSA).")
            for rx, algo, fix in ((RE_DES, "DES or 3DES", "Use AES-GCM (or ChaCha20-Poly1305) through one crypto module."),
                                  (RE_RC4, "RC4", "Remove RC4; use AES-GCM or ChaCha20-Poly1305."),
                                  (RE_ECB, "ECB mode", "Use an authenticated mode such as AES-GCM.")):
                if rx.search(line):
                    hit = True
                    self.cry["retired"].append(rel)
                    self.add("crypto", "high", "%s in use (retired)" % algo, kind="retired-" + algo, file=rel, line=i, fix=fix)
            if RE_WEAK_TLS.search(line):
                hit = True
                self.cry["weak_tls"].append(rel)
                self.add("crypto", "high", "Old TLS or SSL version allowed (TLS 1.0, TLS 1.1 or SSL)", kind="weak-tls",
                         file=rel, line=i, fix="Require TLS 1.2 or later, and prefer TLS 1.3 with hybrid post-quantum key exchange.")
            m = RE_CLASSICAL.search(line)
            if m:
                hit = True
                self.cry["classical_files"].setdefault(rel, (i, m.group(0)))
            m = RE_PQ.search(line)
            if m:
                hit = True
                self.cry["pq_files"].setdefault(rel, (i, m.group(0)))
        for rx in RSA_SIZE_PATTERNS:
            for m in rx.finditer(text):
                hit = True
                bits = int(m.group(1))
                ln = line_of(text, m.start())
                self.cry["classical_files"].setdefault(rel, (ln, "RSA"))
                if bits < 2048:
                    self.cry["weak_rsa"].append(rel)
                    self.add("crypto", "high", "RSA key of %d bits generated (below 2048)" % bits, kind="weak-rsa",
                             file=rel, line=ln, fix="Use at least 3072-bit RSA now, and plan the move to ML-KEM and ML-DSA.")
                else:
                    self.cry["rsa_ok"].append(rel)
                    self.add("crypto", "info", "RSA key of %d bits generated" % bits, kind="rsa-size", file=rel, line=ln)
        if hit and not test:
            self.cry["files"].add(rel)

    def finish_crypto(self):
        c = self.cry
        classical = sorted(c["classical_files"])
        pq = sorted(c["pq_files"])
        if classical:
            first = classical[0]
            self.add("crypto", "medium", "RSA or elliptic-curve cryptography in %d file(s): quantum-vulnerable" % len(classical),
                     kind="classical", file=first, line=c["classical_files"][first][0],
                     detail="Files: %s. NIST IR 8547 lists RSA and elliptic-curve algorithms as deprecated after 2030 and disallowed after 2035."
                            % ", ".join(classical[:8]) + (" ..." if len(classical) > 8 else ""),
                     fix="Keep this list as the start of a cryptography inventory; move long-lived secrets and data to ML-KEM and ML-DSA first (harvest now, decrypt later).")
        if pq:
            first = pq[0]
            self.add("crypto", "info", "Post-quantum cryptography in use (%s)" % c["pq_files"][first][1], kind="pq",
                     file=first, line=c["pq_files"][first][0],
                     detail="Files: %s." % ", ".join(pq[:8]))
        # "Behind one wrapper": all crypto use in source code (not tests, not
        # dependency manifests) sits in a single module named like a crypto module.
        real_code = {f for f in set(classical) | set(pq) if is_code(f) and not is_test_path(f)}
        used_code = {f for f in c["files"] if is_code(f)}
        wrapper = None
        if len(real_code) == 1 and used_code <= real_code:
            only = next(iter(real_code))
            if RE_CRYPTO_MODULE.search(_base(only)) or RE_CRYPTO_MODULE.search(only.rsplit("/", 1)[0] if "/" in only else ""):
                wrapper = only
        if wrapper:
            self.add("crypto", "info", "All cryptography sits in one module", kind="wrapper", file=wrapper,
                     fix="Keep it that way: new code calls this module, never a crypto library directly.")
        bad = c["retired"] or c["weak_rsa"] or c["weak_tls"]
        anything = bad or classical or pq or c["weak_hash"]
        if not anything:
            return None
        if bad:
            score = 1
            summary = "Retired algorithms, weak keys or old TLS settings appear in the code; fixable, but there is no clean inventory yet."
        elif pq or wrapper:
            score = 3
            bits = []
            if pq:
                bits.append("post-quantum algorithms are in use")
            if wrapper:
                bits.append("cryptography sits behind one module")
            summary = "No retired algorithms found; %s." % ", and ".join(bits)
        elif classical:
            score = 2
            summary = "RSA or elliptic-curve cryptography only, no retired algorithms found; both are quantum-vulnerable."
        else:
            score = 2
            summary = "Only MD5 or SHA-1 as checksums found; no retired algorithms in password or signature code."
        return self._signal("crypto", score, "medium", summary)

    # ======================================================================
    # security
    # ======================================================================
    def scan_security(self, rel, text, code, config):
        base = _base(rel).lower()
        if base in ("codeowners",):
            self.sec["codeowners"] = True
        if base == "security.md":
            self.sec["security_md"] = True
        if base == ".sops.yaml":
            self.sec["manager"].add("SOPS")
        if is_env_file(rel):
            self.sec["env_files"] += 1
            self.add("security", "high", "A .env file is committed to the repository", kind="env-file", file=rel,
                     detail="Values are not shown. Treat everything in it as exposed.",
                     fix="Remove it from the repository and git history, add .env to .gitignore, rotate every value in it, and load settings from a secrets manager.")
        if (code or config) and RE_SECRETS_MANAGER.search(text):
            self.sec["manager"].add(rel)
        if SECRET_QUICK.search(text):
            for i, line in enumerate(text.splitlines(), 1):
                for kind, rx, sev, fix in SECRET_PATTERNS:
                    if rx.search(line):
                        self.sec["secrets"] += 1
                        self.add("security", sev, "Committed secret: %s" % kind, kind="secret-" + kind, file=rel, line=i,
                                 detail="The value is not shown here. Treat it as exposed: anyone who can read the repository has it.",
                                 fix=fix)
        if config and not base.endswith((".md", ".lock")):
            for i, line in enumerate(text.splitlines(), 1):
                for rx in (RE_GENERIC_ASSIGN, RE_GENERIC_XML, RE_GENERIC_ADDKEY):
                    m = rx.search(line)
                    if m and not looks_placeholder(m.group(2)):
                        self.sec["secrets"] += 1
                        self.add("security", "high", "Hard-coded credential in config (%s)" % m.group(1)[:60],
                                 kind="generic-secret", file=rel, line=i,
                                 detail="A literal value is assigned to a password, secret, key or token setting. The value is not shown here.",
                                 fix="Rotate it, replace it with a reference to a secrets manager or an environment variable, and remove it from git history.")
                        break

    def finish_security(self):
        s = self.sec
        if s["codeowners"]:
            self.add("security", "info", "CODEOWNERS file present", kind="codeowners")
        if s["security_md"]:
            self.add("security", "info", "SECURITY.md present", kind="security-md")
        if s["manager"]:
            files = sorted(x for x in s["manager"] if x != "SOPS")
            self.add("security", "info", "Signs of a vault or secrets manager", kind="manager",
                     file=files[0] if files else None,
                     detail=("Files: %s." % ", ".join(files[:8])) if files else "A .sops.yaml file is present.")
        if s["secrets"] or s["env_files"]:
            score = 1
            summary = "Secrets are committed to the repository; rotate them, move them to a vault and give every agent its own identity."
        elif s["manager"] and (s["codeowners"] or s["security_md"]):
            score = 3
            summary = "No committed secrets found, signs of a secrets manager, and a CODEOWNERS or SECURITY.md file; per-agent identity still needs a person to check."
        elif s["manager"]:
            score = 2
            summary = "No committed secrets found and signs of a secrets manager, but no CODEOWNERS or SECURITY.md."
        else:
            score = 2
            summary = "No committed secrets found, but no sign of a vault or secrets manager."
            self.add("security", "low", "No sign of a vault or secrets manager", kind="no-manager",
                     fix="Keep secrets in a vault (HashiCorp Vault, AWS Secrets Manager, Azure Key Vault, GCP Secret Manager or SOPS) and give each agent its own identity.")
        return self._signal("security", score, "low", summary)

    # ======================================================================
    # tests
    # ======================================================================
    def scan_tests_file(self, rel, text, code):
        base = _base(rel).lower()
        test = is_test_path(rel)
        if code:
            if test:
                self.tst["tests"] += 1
            else:
                self.tst["source"] += 1
        if (code and test) or base in MANIFEST_NAMES or (base.startswith("requirements") and base.endswith(".txt")) \
                or base.endswith((".csproj", ".vbproj", ".fsproj")):
            for name, rx in TEST_FRAMEWORKS:
                if rx.search(text):
                    self.tst["frameworks"].add(name)
        if CI_FILES_RE.search(rel):
            self.tst["ci"].append(rel)
            if RE_CI_RUNS_TESTS.search(text):
                self.tst["ci_runs_tests"] = True

    def finish_tests(self):
        t = self.tst
        fw = ", ".join(sorted(t["frameworks"])) or "none recognized"
        total = t["source"] + t["tests"]
        if t["tests"]:
            ratio = t["tests"] / float(max(1, t["source"]))
            self.add("tests", "info", "%d test file%s for %d source file%s (ratio %.2f); frameworks: %s"
                     % (t["tests"], "" if t["tests"] == 1 else "s", t["source"], "" if t["source"] == 1 else "s",
                        ratio, fw), kind="ratio")
        if t["ci"]:
            self.add("tests", "info", "CI configuration found", kind="ci", file=t["ci"][0],
                     detail="Files: %s." % ", ".join(t["ci"][:6]))
        if not t["tests"]:
            self.add("tests", "high", "No automated tests found", kind="no-tests",
                     detail="%d source files and no test files." % total,
                     fix="Record real traffic or batch outputs and pin today's behavior with characterization tests.")
            score, summary = 1, "No automated tests found, so nobody would know if a change broke today's behavior."
        elif not t["ci"]:
            self.add("tests", "medium", "No CI configuration found", kind="no-ci",
                     fix="Run the tests on every change in a pipeline (GitHub Actions, GitLab CI, Jenkins, Azure Pipelines).")
            score, summary = 2, "Tests exist but no CI configuration runs them on every change."
        elif not t["ci_runs_tests"]:
            self.add("tests", "medium", "CI configuration found, but no step that runs the tests", kind="ci-no-tests",
                     file=t["ci"][0], fix="Add a test step to the pipeline so every change runs the tests.")
            score, summary = 2, "Tests and CI exist, but the CI configuration doesn't appear to run the tests."
        else:
            score, summary = 3, "Tests exist and CI runs them on every change; a person should confirm they cover the paths agents will use."
        return self._signal("tests", score, "medium", summary)

    # ======================================================================
    # observability
    # ======================================================================
    def scan_observability(self, rel, text, code):
        if _base(rel).lower() == "readme.md":
            return
        for name, rx in LOG_LIBS:
            if name not in self.obs["logs"] and rx.search(text):
                self.obs["logs"][name] = rel
        for name, rx in TRACING:
            if name not in self.obs["tracing"] and rx.search(text):
                self.obs["tracing"][name] = rel
        if code and not is_test_path(rel):
            self.obs["prints"] += len(RE_PRINTS.findall(text))
            if self.obs["request_id"] is None:
                m = RE_REQUEST_ID.search(text)
                if m:
                    self.obs["request_id"] = (rel, line_of(text, m.start()))

    def finish_observability(self):
        o = self.obs
        if o["tracing"]:
            name, rel = sorted(o["tracing"].items())[0]
            self.add("observability", "info", "Tracing found: %s" % ", ".join(sorted(o["tracing"])), kind="tracing", file=rel)
        if o["logs"]:
            names = sorted(o["logs"])
            structured = sorted(n for n in names if n in STRUCTURED_LOGS)
            self.add("observability", "info", "Logging libraries: %s%s" % (", ".join(names),
                     ("; structured: " + ", ".join(structured)) if structured else ""), kind="logs", file=o["logs"][names[0]])
        if o["request_id"]:
            self.add("observability", "info", "Request or correlation ID handling found", kind="request-id",
                     file=o["request_id"][0], line=o["request_id"][1])
        elif o["logs"] or o["tracing"]:
            self.add("observability", "low", "No request or correlation ID handling found", kind="no-request-id",
                     fix="Log the caller's identity and a request ID on every call.")
        if o["tracing"]:
            score, summary = 3, "Distributed tracing is wired in; a person should check every agent action leaves a searchable record."
        elif o["logs"]:
            self.add("observability", "medium", "No distributed tracing found", kind="no-tracing",
                     fix="Add OpenTelemetry tracing along the path agents will use.")
            score, summary = 2, "A logging library is in use but there is no tracing across systems."
        else:
            self.add("observability", "high", "No logging library found%s" % (
                " (only %d print statements)" % o["prints"] if o["prints"] else ""), kind="no-logs",
                fix="Add a structured logging library and log the caller and a request ID on every call.")
            score, summary = 1, "No logging library found%s, so you couldn't replay what a caller did." % (
                ", only plain prints" if o["prints"] else "")
        return self._signal("observability", score, "medium", summary)

    # ======================================================================
    # interfaces
    # ======================================================================
    def scan_interfaces(self, rel, text, code, config):
        base = _base(rel).lower()
        ext = _ext(rel)
        i = self.itf
        # An OpenAPI file is recognized by its top-level openapi:/swagger: key, whatever its name.
        if ext in (".yml", ".yaml", ".json") and RE_OPENAPI_BODY.search(text[:4096]):
            i["openapi"].append(rel)
        if ext in (".graphql", ".graphqls", ".gql"):
            i["graphql"].append(rel)
        if ext == ".proto":
            i["proto"].append(rel)
        if ext == ".bms" or (code or ext in ("", ".txt", ".asm", ".mac")) and RE_BMS.search(text):
            i["screens"].append(rel)
        if ext == ".dspf":
            i["screens"].append(rel)
        if ext == ".jcl" or (ext in ("", ".txt", ".jcl") and RE_JCL.search(text)):
            i["batch"].append(rel)
        if ext in (".jsp", ".aspx") or (base == "struts-config.xml" and RE_STRUTS_ACTION.search(text)):
            i["pages"].append(rel)
        if code or config or base in MANIFEST_NAMES or base.startswith("requirements"):
            if RE_MCP.search(text) and (code or base in MANIFEST_NAMES or base.startswith("requirements")):
                i["mcp"].append(rel)
            if RE_API_FROM_CODE.search(text):
                i["api_from_code"].append(rel)
            if code and RE_GRAPHQL_CODE.search(text):
                i["graphql"].append(rel)
        if code and not is_test_path(rel):
            m = ROUTE_PATTERNS.search(text)
            if m:
                i["routes"].append((rel, line_of(text, m.start())))
            elif base == "routes.rb":
                m = RE_RAILS_ROUTE.search(text)
                if m:
                    i["routes"].append((rel, line_of(text, m.start())))

    def finish_interfaces(self):
        i = self.itf
        described = []
        for key, label, short in (("openapi", "OpenAPI or Swagger description", "OpenAPI"),
                                  ("graphql", "GraphQL schema", "GraphQL"),
                                  ("proto", "gRPC or protobuf definitions", "gRPC"),
                                  ("mcp", "MCP server code", "MCP"),
                                  ("api_from_code", "API description generated from code (e.g. FastAPI, springdoc)", "generated from code")):
            if i[key]:
                files = sorted(set(i[key]))
                described.append(short)
                self.add("interfaces", "info", "%s found" % label, kind=key, file=files[0],
                         detail="Files: %s." % ", ".join(files[:8]))
        if i["routes"]:
            rel, ln = i["routes"][0]
            self.add("interfaces", "info", "HTTP routes in %d file(s)" % len(i["routes"]), kind="routes", file=rel, line=ln)
        if i["pages"]:
            self.add("interfaces", "info", "Server-rendered pages or screen actions (%d files)" % len(i["pages"]),
                     kind="pages", file=sorted(i["pages"])[0],
                     detail="Pages built for people, not machines; agents would have to drive them like screens.")
        if described:
            base_score, why = 3, "a machine-readable API description: %s" % ", ".join(described)
        elif i["routes"]:
            self.add("interfaces", "medium", "HTTP routes but no API description", kind="no-description",
                     fix="Document the API with OpenAPI and expose read tools over MCP.")
            base_score, why = 2, "HTTP routes but no API description"
        else:
            self.add("interfaces", "high", "Nothing machine-readable found for agents to call", kind="nothing",
                     fix="Wrap it: build read-only adapters first, documented with OpenAPI.")
            base_score, why = 1, "nothing machine-readable for agents to call"
        score = base_score
        legacy = []
        if i["screens"]:
            legacy.append("3270/5250 screen maps")
            self.add("interfaces", "medium", "Screen-only interface: %d screen map file(s)" % len(i["screens"]),
                     kind="screens", file=sorted(i["screens"])[0],
                     fix="Build read-only adapters around the transactions behind these screens.")
        if i["batch"]:
            legacy.append("batch JCL")
            self.add("interfaces", "medium", "Batch-only processing: %d JCL file(s)" % len(i["batch"]),
                     kind="batch", file=sorted(i["batch"])[0],
                     fix="Expose batch results through a read API instead of files.")
        if legacy:
            score = max(1, base_score - 1)
        summary = "Found %s%s." % (why, ("; %s lower the score" % " and ".join(legacy)) if legacy else "")
        conf = "medium" if base_score >= 2 else "low"
        return self._signal("interfaces", score, conf, summary)

    # ======================================================================
    # people
    # ======================================================================
    def scan_people_file(self, rel):
        base = _base(rel)
        low = base.lower()
        if "/" not in rel and re.match(r"(?i)^readme(\.|$)", base):
            self.ppl["readme"] = rel
        if low == "codeowners" and rel.lower() in ("codeowners", ".github/codeowners", "docs/codeowners", ".gitlab/codeowners"):
            self.ppl["codeowners"] = rel
        top = rel.split("/", 1)[0].lower()
        if "/" in rel and top in ("docs", "doc", "documentation", "wiki"):
            self.ppl["docs"] = True
        if low == "mkdocs.yml":
            self.ppl["docs"] = True
        if low.endswith((".md", ".rst", ".adoc")) and not re.match(r"(?i)^(readme|changelog|license|contributing|code_of_conduct|security)", base):
            self.ppl["md_count"] += 1

    def git_authors(self):
        since = (self.today - _dt.timedelta(days=365)).isoformat()
        out = self._git("log", "--since=" + since, "--format=%ae")
        if out is None:
            return None
        counts = {}
        for line in out.splitlines():
            e = line.strip().lower()
            if e:
                counts[e] = counts.get(e, 0) + 1
        return counts

    def finish_people(self):
        p = self.ppl
        docs = p["docs"] or p["md_count"] >= 3
        if not p["readme"]:
            self.add("people", "high", "No README at the top of the repository", kind="no-readme",
                     fix="Write down what the app does, how to run it and who owns it.")
        if not p["codeowners"]:
            self.add("people", "low", "No CODEOWNERS file", kind="no-codeowners", fix="Name the owners of each part of the code.")
        if not docs:
            self.add("people", "low", "No docs folder or design notes found", kind="no-docs",
                     fix="Start a shared context pack: architecture, key flows and known traps.")
        counts = self.git_authors() if self.git else None
        n = len(counts) if counts is not None else None
        if counts is not None:
            total = sum(counts.values())
            if total:
                top_share = max(counts.values()) / float(total)
                self.add("people", "info", "%d active author(s) and %d commits in the last 12 months; the most active author made %d%% of them"
                         % (n, total, round(top_share * 100)), kind="authors",
                         detail="Counted from git history; names and emails are not recorded.")
                if top_share >= 0.5 and n > 1 and total >= 10:
                    self.add("people", "medium", "One person made %d%% of commits in the last 12 months (bus-factor risk)"
                             % round(top_share * 100), kind="bus-factor",
                             fix="Pair that person with a second maintainer and write down what they know.")
            else:
                self.add("people", "medium", "No commits in the last 12 months", kind="no-commits",
                         fix="Find out who still knows this code before agents change it.")
        if not p["readme"]:
            score, summary = 1, "No README, so what people know about this app isn't written down."
        elif counts is not None and sum(counts.values()) == 0:
            score, summary = 1, "Nobody has committed in the last 12 months, so who still knows the code is unclear."
        elif counts is not None and n <= 1:
            self.add("people", "high", "Only one active author in the last 12 months", kind="one-author",
                     fix="Pair them with a second person now and write down what they know.")
            score, summary = 1, "Only one person has worked on the code in the last 12 months."
        elif counts is not None and n <= 3:
            score, summary = 2, "Two or three people are active and a README exists."
        elif counts is not None and p["codeowners"] and docs:
            score, summary = 3, "Four or more active people, CODEOWNERS and documentation."
        elif counts is not None:
            score, summary = 2, "Four or more active people, but CODEOWNERS or documentation is missing."
        else:
            score, summary = 2, "A README exists, but git history isn't available, so active people couldn't be counted."
        return self._signal("people", score, "medium" if counts is not None else "low", summary)

    # ======================================================================
    # lifecycle
    # ======================================================================
    def components(self):
        comps = []

        def add(slug, version, rel, text=None, pos=None, floor=False, source=""):
            if not version:
                return
            comps.append({"slug": slug, "version": version, "file": rel,
                          "line": line_of(text, pos) if text is not None and pos is not None else None,
                          "floor": floor, "source": source})

        def find_pos(text, needle):
            k = text.find(needle)
            return k if k >= 0 else None

        for rel, text in sorted(self.manifests.items()):
            b = _base(rel).lower()
            try:
                if b == "package.json":
                    data = json.loads(text)
                    if not isinstance(data, dict):
                        continue
                    node = (data.get("engines") or {}).get("node") if isinstance(data.get("engines"), dict) else None
                    v, fl = parse_spec(node)
                    add("nodejs", v, rel, text, find_pos(text, '"node"'), fl, "engines.node")
                    deps = {}
                    for key in ("dependencies", "devDependencies", "peerDependencies"):
                        if isinstance(data.get(key), dict):
                            deps.update(data[key])
                    for pkg, slug in (("express", "express"), ("react", "react"), ("@angular/core", "angular"),
                                      ("angular", "angularjs"), ("vue", "vue"), ("next", "nextjs")):
                        if pkg in deps:
                            v, fl = parse_spec(deps[pkg])
                            add(slug, v, rel, text, find_pos(text, '"%s"' % pkg), fl, "dependency " + pkg)
                elif b in (".nvmrc", ".node-version"):
                    v, _ = parse_spec(text.strip().splitlines()[0] if text.strip() else "")
                    add("nodejs", v, rel, text, 0, False, b)
                elif b in (".python-version", "runtime.txt"):
                    first = text.strip().splitlines()[0] if text.strip() else ""
                    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", first)
                    if m:
                        add("python", m.group(1), rel, text, 0, False, b)
                elif b == "pyproject.toml":
                    m = re.search(r"(?m)^\s*requires-python\s*=\s*[\"']([^\"']+)", text)
                    if m:
                        v, _ = parse_spec(m.group(1))
                        add("python", v, rel, text, m.start(), True, "requires-python")
                    m = re.search(r"(?m)^\s*python\s*=\s*[\"']([^\"']+)", text)
                    if m:
                        v, _ = parse_spec(m.group(1))
                        add("python", v, rel, text, m.start(), True, "poetry python")
                    for m in re.finditer(r"(?im)[\"']?(django)\s*(?:[\"']\s*=\s*[\"'])?\s*([<>=~!^][^\"',\]]*)", text):
                        v, fl = parse_spec(m.group(2))
                        add("django", v, rel, text, m.start(), fl, "dependency django")
                elif b == "pipfile":
                    m = re.search(r"(?m)^\s*python_version\s*=\s*[\"']([^\"']+)", text)
                    if m:
                        add("python", m.group(1), rel, text, m.start(), False, "python_version")
                elif b.endswith(".txt"):
                    for m in re.finditer(r"(?im)^\s*(django|flask)\s*((?:[=<>~!]=?|===)\s*[^;#\s]+(?:\s*,\s*[=<>~!]=?\s*[^;#\s,]+)*)", text):
                        v, fl = parse_spec(m.group(2).replace("==", ""))
                        slug = m.group(1).lower()
                        add(slug, v, rel, text, m.start(), fl, "requirement " + slug)
                elif b == "pom.xml":
                    self._parse_pom(rel, text, add)
                elif b in ("build.gradle", "build.gradle.kts"):
                    self._parse_gradle(rel, text, add)
                elif b.endswith((".csproj", ".vbproj", ".fsproj")):
                    for m in re.finditer(r"<TargetFrameworks?>([^<]+)</TargetFrameworks?>", text):
                        for tfm in m.group(1).split(";"):
                            slug, v = dotnet_tfm(tfm.strip())
                            add(slug, v, rel, text, m.start(), False, "TargetFramework")
                    for m in re.finditer(r"<TargetFrameworkVersion>v?([\d.]+)</TargetFrameworkVersion>", text):
                        add("dotnetfx", m.group(1), rel, text, m.start(), False, "TargetFrameworkVersion")
                elif b == "composer.json":
                    data = json.loads(text)
                    req = data.get("require") or {}
                    if "php" in req:
                        v, fl = parse_spec(req["php"])
                        add("php", v, rel, text, find_pos(text, '"php"'), fl, "require php")
                    if "laravel/framework" in req:
                        v, fl = parse_spec(req["laravel/framework"])
                        add("laravel", v, rel, text, find_pos(text, '"laravel/framework"'), fl, "laravel/framework")
                elif b == "gemfile":
                    m = re.search(r"(?m)^\s*ruby\s+[\"']([^\"']+)", text)
                    if m:
                        v, fl = parse_spec(m.group(1))
                        add("ruby", v, rel, text, m.start(), fl, "Gemfile ruby")
                    m = re.search(r"(?m)^\s*gem\s+[\"']rails[\"']\s*,\s*[\"']([^\"']+)", text)
                    if m:
                        v, fl = parse_spec(m.group(1))
                        add("rails", v, rel, text, m.start(), fl, "gem rails")
                elif b == ".ruby-version":
                    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", text)
                    if m:
                        add("ruby", m.group(1), rel, text, 0, False, ".ruby-version")
                elif b == "go.mod":
                    m = re.search(r"(?m)^\s*toolchain\s+go(\d+\.\d+)", text) or re.search(r"(?m)^\s*go\s+(\d+\.\d+)", text)
                    if m:
                        add("go", m.group(1), rel, text, m.start(), False, "go.mod")
                elif b == "dockerfile" or b.startswith("dockerfile.") or b.endswith(".dockerfile"):
                    for m in re.finditer(r"(?im)^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", text):
                        slug, v = docker_image(m.group(1))
                        if slug:
                            add(slug, v, rel, text, m.start(), False, "Docker image")
            except (ValueError, AttributeError, TypeError):
                continue
        # Jar names, for apps that keep libraries in WEB-INF/lib or lib/
        for rel in self.all_files:
            m = re.search(r"(?i)(?:^|/)struts(2)?(?:-core)?-(\d+(?:\.\d+)+)\.jar$", rel)
            if m:
                add("apache-struts", m.group(2), rel, None, None, False, "jar file name")
            m = re.search(r"(?i)(?:^|/)spring-boot-(\d+\.\d+(?:\.\d+)?)\.jar$", rel)
            if m:
                add("spring-boot", m.group(1), rel, None, None, False, "jar file name")
        return comps

    def _parse_pom(self, rel, text, add):
        props = {}
        pm = re.search(r"<properties>(.*?)</properties>", text, re.S)
        if pm:
            for m in re.finditer(r"<([\w.\-]+)>\s*([^<]*?)\s*</\1>", pm.group(1)):
                props[m.group(1)] = m.group(2)

        def resolve(v):
            v = (v or "").strip()
            m = re.match(r"\$\{([^}]+)\}", v)
            return props.get(m.group(1), "") if m else v

        for key in ("maven.compiler.release", "java.version", "maven.compiler.source", "maven.compiler.target"):
            if props.get(key):
                v = resolve(props[key])
                if re.match(r"^\d", v):
                    add("eclipse-temurin", java_major(v), rel, text, text.find("<" + key + ">"), False, key)
                    break
        else:
            m = re.search(r"<(?:release|source)>\s*(1\.\d+|\d+)\s*</(?:release|source)>", text)
            if m:
                add("eclipse-temurin", java_major(m.group(1)), rel, text, m.start(), False, "compiler plugin")
        m = re.search(r"<parent>(?:(?!</parent>).)*?<artifactId>spring-boot-starter-parent</artifactId>(?:(?!</parent>).)*?<version>([^<]+)</version>", text, re.S)
        if m:
            add("spring-boot", resolve(m.group(1)), rel, text, m.start(), False, "spring-boot-starter-parent")
        for m in re.finditer(r"<dependency>(.*?)</dependency>", text, re.S):
            block = m.group(1)
            g = re.search(r"<groupId>\s*([^<]+?)\s*</groupId>", block)
            a = re.search(r"<artifactId>\s*([^<]+?)\s*</artifactId>", block)
            v = re.search(r"<version>\s*([^<]+?)\s*</version>", block)
            if not (g and a and v):
                continue
            g, a, v = g.group(1), a.group(1), resolve(v.group(1))
            if (g == "struts" and a == "struts") or (g == "org.apache.struts" and a in ("struts-core", "struts-taglib", "struts-extras", "struts2-core")):
                add("apache-struts", v, rel, text, m.start(), False, "%s:%s" % (g, a))
            elif g == "org.springframework.boot" and re.match(r"^\d", v):
                add("spring-boot", v, rel, text, m.start(), False, "%s:%s" % (g, a))

    def _parse_gradle(self, rel, text, add):
        m = re.search(r"JavaLanguageVersion\.of\(\s*(\d+)", text) or \
            re.search(r"(?:source|target)Compatibility\s*=\s*['\"]?(?:JavaVersion\.VERSION_)?(1[._]\d+|\d+)", text)
        if m:
            add("eclipse-temurin", java_major(m.group(1)), rel, text, m.start(), False, "Gradle Java version")
        m = re.search(r"id\s*\(?\s*['\"]org\.springframework\.boot['\"]\s*\)?\s*version\s*['\"]([^'\"]+)", text)
        if m:
            add("spring-boot", m.group(1), rel, text, m.start(), False, "Spring Boot plugin")
        for m in re.finditer(r"['\"](?:org\.apache\.struts:struts2?-core|struts:struts):([\d.]+[^'\"]*)['\"]", text):
            add("apache-struts", m.group(1), rel, text, m.start(), False, "Gradle dependency")

    def finish_lifecycle(self):
        comps = self.components()
        bot = self._update_bot()
        seen = {}
        evaluated = []
        for c in comps:
            slug = c["slug"]
            label = PRODUCTS.get(slug, slug)
            version = c["version"]
            key = (slug, version, c["floor"])
            if key in seen:
                seen[key].setdefault("also", []).append(c["file"])
                continue
            seen[key] = c
            product = self.products.get(slug)
            discontinued_note = None
            if slug == "apache-struts" and version.split(".")[0] == "1":
                rec = {"cycle": ".".join(version.split(".")[:2]), "eol": STRUTS1_EOL, "latest": "1.3.10"}
                discontinued_note = DISCONTINUED_NOTES["apache-struts:1"]
            elif product is None:
                c["state"] = "nodata"
                evaluated.append(c)
                continue
            else:
                rec = match_cycle(product, version)
                if slug == "angularjs":
                    discontinued_note = DISCONTINUED_NOTES["angularjs"]
                elif slug == "python" and version.startswith("2"):
                    discontinued_note = DISCONTINUED_NOTES["python:2"]
            if rec is None:
                c["state"] = "nodata"
                evaluated.append(c)
                continue
            state, d = eol_state(rec["eol"], self.today)
            c.update({"state": state, "eol_date": d, "cycle": rec["cycle"], "label": label,
                      "discontinued": discontinued_note if state == "eol" else None})
            if state == "eol" and d is not None:
                c["years_past"] = (self.today - d).days / 365.25
            else:
                c["years_past"] = 0.0
            c["successor"] = best_supported(product, self.today) if product and not discontinued_note else None
            evaluated.append(c)

        counting = [c for c in evaluated if c["state"] != "nodata" and not c["floor"]]
        for c in evaluated:
            label = PRODUCTS.get(c["slug"], c["slug"])
            where = {"file": c["file"], "line": c.get("line")}
            also = c.get("also")
            detail_bits = []
            if also:
                detail_bits.append("Also declared in: %s." % ", ".join(sorted(set(also))[:6]))
            if c["slug"] == "eclipse-temurin":
                detail_bits.append("Java support dates differ by vendor; these are Eclipse Temurin's.")
            if c["state"] == "nodata":
                self.add("lifecycle", "info", "%s %s detected; no end-of-life data for it" % (label, c["version"]),
                         kind="nodata", detail=" ".join(detail_bits) or None, **where)
                continue
            name = "%s %s" % (label, c["cycle"])
            since = c["eol_date"].isoformat() if c["eol_date"] else None
            succ = c.get("successor")
            succ_txt = ""
            if succ:
                succ_txt = "Upgrade to %s %s%s" % (label, succ[0], (" (supported until %s)" % succ[1].isoformat()) if succ[1] else "")
            if c["floor"]:
                if c["state"] == "eol":
                    self.add("lifecycle", "low", "The minimum allowed version, %s, is out of support" % name, kind="floor",
                             detail=" ".join(detail_bits + ["Declared as a lower bound (%s), so it may not be what runs." % c["source"]]),
                             fix="Raise the minimum version to a supported one.", **where)
                continue
            if c["state"] == "eol":
                if c.get("discontinued"):
                    self.add("lifecycle", "critical", "%s has been out of support since %s, with no supported successor on the same line"
                             % (name, since or "an unknown date"), kind="eol-dead",
                             detail=" ".join(detail_bits + [c["discontinued"]]),
                             fix="Plan to re-platform this layer; patching can't keep up.", **where)
                elif c["years_past"] > LONG_PAST_YEARS:
                    self.add("lifecycle", "critical", "%s has been out of support since %s (more than %d years)"
                             % (name, since, LONG_PAST_YEARS), kind="eol-long",
                             detail=" ".join(detail_bits) or None,
                             fix=(succ_txt + "; at this distance the jump is close to a re-platform.") if succ_txt else
                             "Plan a re-platform.", **where)
                else:
                    self.add("lifecycle", "high", "%s has been out of support since %s" % (name, since or "an unknown date"),
                             kind="eol", detail=" ".join(detail_bits) or None,
                             fix=(succ_txt + ", then survey again.") if succ_txt else "Upgrade to a supported version.", **where)
            elif c["state"] == "soon":
                self.add("lifecycle", "medium", "%s support ends on %s (within 18 months)" % (name, since), kind="soon",
                         detail=" ".join(detail_bits) or None,
                         fix=("Schedule the upgrade now. " + succ_txt + ".") if succ_txt else "Schedule the upgrade now.", **where)
            else:
                self.add("lifecycle", "info", "%s is supported%s" % (name, (" until " + since) if since else ""), kind="ok",
                         detail=" ".join(detail_bits) or None, **where)
        if bot:
            self.add("lifecycle", "info", "Automated dependency updates configured (%s)" % bot[0], kind="bot", file=bot[1])
        if not evaluated:
            return None
        if not bot:
            self.add("lifecycle", "low", "No automated dependency updates (Dependabot or Renovate)", kind="no-bot",
                     fix="Turn on Dependabot or Renovate so updates arrive as pull requests.")
        if not counting:
            return self._signal("lifecycle", 2, "low",
                                "Versions aren't pinned or have no end-of-life data, so what runs in production can't be told from the code.")
        dead = [c for c in counting if c["state"] == "eol" and (c.get("discontinued") or c["years_past"] > LONG_PAST_YEARS)]
        eol = [c for c in counting if c["state"] == "eol"]
        soon = [c for c in counting if c["state"] == "soon"]
        if dead:
            c = dead[0]
            score = 0
            summary = "%s %s is long out of support with no supported successor on the same line." % (
                PRODUCTS.get(c["slug"], c["slug"]), c["cycle"])
        elif eol:
            c = eol[0]
            score = 1
            summary = "%s %s is out of support, but a supported version exists and the upgrade path is known." % (
                PRODUCTS.get(c["slug"], c["slug"]), c["cycle"])
        elif soon:
            c = soon[0]
            score = 2
            summary = "Supported today, but %s %s support ends within 18 months%s." % (
                PRODUCTS.get(c["slug"], c["slug"]), c["cycle"], "" if bot else " and there is no automated update config")
        elif not bot:
            score = 2
            summary = "Everything detected is supported, but there is no Dependabot or Renovate config."
        else:
            score = 3
            summary = "Everything detected is supported for 18+ months and updates are automated; a person should confirm a software bill of materials exists."
        return self._signal("lifecycle", score, "medium", summary)

    def _update_bot(self):
        for rel in self.all_files:
            low = rel.lower()
            if low in (".github/dependabot.yml", ".github/dependabot.yaml"):
                return ("Dependabot", rel)
            if _base(low) in ("renovate.json", "renovate.json5", ".renovaterc", ".renovaterc.json") and \
                    (low.count("/") == 0 or low.startswith((".github/", ".gitlab/"))):
                return ("Renovate", rel)
        for rel, text in self.manifests.items():
            if _base(rel).lower() == "package.json" and rel.count("/") == 0:
                try:
                    if "renovate" in json.loads(text):
                        return ("Renovate", rel)
                except ValueError:
                    pass
        return None

    # ---- shared ----------------------------------------------------------
    def _signal(self, check, score, confidence, summary):
        return {"suggested_score": int(max(0, min(3, score))), "confidence": confidence, "summary": summary}


def looks_placeholder(v):
    v = (v or "").strip().strip("\"'")
    if len(v) < 4:
        return True
    low = v.lower()
    if v.startswith(("${", "$", "%(", "{{", "<", "#{", "@", "ENC(", "vault:", "arn:aws:secretsmanager", "secret://", "!", "{", "[")):
        return True
    if low in PLACEHOLDERS or re.fullmatch(r"[x*.\-_]+", low):
        return True
    if low.startswith(("your", "example", "dummy", "fake", "replace", "change", "insert", "put-", "todo")):
        return True
    if "environ" in low or "process.env" in low or "getenv" in low or "env(" in low or "env[" in low:
        return True
    return False


def dotnet_tfm(tfm):
    t = tfm.lower()
    if t.startswith("netstandard") or not t:
        return None, None
    m = re.match(r"netcoreapp(\d+\.\d+)", t)
    if m:
        return "dotnet", m.group(1)
    m = re.match(r"net(\d+)\.(\d+)", t)
    if m:
        return "dotnet", m.group(1)
    m = re.match(r"net(\d)(\d)(\d)?$", t)
    if m:
        if m.group(1) + m.group(2) == "35":
            return "dotnetfx", "3.5-sp1"
        return "dotnetfx", ".".join(x for x in m.groups() if x)
    return None, None


DOCKER_IMAGES = {"node": "nodejs", "python": "python", "openjdk": "eclipse-temurin", "eclipse-temurin": "eclipse-temurin",
                 "amazoncorretto": "eclipse-temurin", "adoptopenjdk": "eclipse-temurin", "golang": "go", "ruby": "ruby",
                 "php": "php", "tomcat": None}


def docker_image(ref):
    if ref.startswith("$"):
        return None, None
    ref = ref.split("@", 1)[0]
    path, _, tag = ref.rpartition(":") if ":" in ref.rsplit("/", 1)[-1] else (ref, "", "")
    name = path.rsplit("/", 1)[-1].lower()
    slug = DOCKER_IMAGES.get(name)
    if "dotnet/" in path.lower() and name in ("aspnet", "runtime", "sdk", "runtime-deps"):
        slug = "dotnet"
    if not slug or not tag:
        return None, None
    m = re.match(r"(\d+(?:\.\d+)*)", tag)
    if not m:
        return None, None
    v = m.group(1)
    if slug == "eclipse-temurin":
        v = java_major(v)
    elif slug == "dotnet":
        v = v.split(".")[0]
    return slug, v


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def scan(path, online=False, use_git=True, today=None, snapshot_path=None):
    """Scan a folder and return the scan-result document (a dict)."""
    return scan_full(path, online=online, use_git=use_git, today=today, snapshot_path=snapshot_path)[0]


def scan_full(path, online=False, use_git=True, today=None, snapshot_path=None):
    """Scan a folder; return (scan-result document, extras for the context file)."""
    if not os.path.isdir(path):
        raise ValueError("not a folder: %s" % path)
    today = today or _dt.date.today()
    products, eol_meta = load_eol_data(online=online, snapshot_path=snapshot_path, today=today)
    s = Scan(path, products, today, use_git=use_git)
    checks = s.run()

    # Sort worst first, then number ids per check prefix in that order.
    order = {c: i for i, c in enumerate(CHECK_ORDER)}
    s.pending.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], order[f["check"]], f.get("file") or "", f.get("line") or 0, f["title"]))
    counters = {}
    for f in s.pending:
        p = PREFIX[f["check"]]
        counters[p] = counters.get(p, 0) + 1
        f["id"] = "%s-%03d" % (p, counters[p])
    for check, sig in checks.items():
        ids = [f["id"] for f in s.pending if f["check"] == check]
        if ids:
            sig["finding_ids"] = ids
    findings = []
    for f in s.pending:
        out = {"id": f["id"], "check": f["check"], "severity": f["severity"], "title": f["title"]}
        for k in ("file", "line", "detail", "fix"):
            if f.get(k):
                out[k] = f[k]
        findings.append(out)

    not_seen = list(ALWAYS_NOT_SEEN) + [c for c in CHECK_ORDER if c not in checks]
    target = {"name": s.name, "files_scanned": s.files_scanned}
    commit = s.commit()
    if commit:
        target = {"name": s.name, "commit": commit, "files_scanned": s.files_scanned}
    return {
        "spec": "load-bearing/scan-result",
        "version": "0.1",
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "scanned_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
        "target": target,
        "eol_data": eol_meta,
        "checks": {c: checks[c] for c in CHECK_ORDER if c in checks},
        "not_seen": not_seen,
        "findings": findings,
    }, context_extras(s)


def _ascii(s):
    return s.encode("ascii", "replace").decode("ascii")


def render_terminal(result, top=8):
    t = result["target"]
    lines = []
    lines.append("%s %s - %s (%d files%s)" % (TOOL_NAME, TOOL_VERSION, t["name"], t["files_scanned"],
                                              ", commit " + t["commit"][:10] if t.get("commit") else ""))
    if result.get("eol_data"):
        lines.append("End-of-life data: %s, as of %s" % (result["eol_data"]["source"], result["eol_data"]["as_of"]))
    lines.append("")
    lines.append("%-14s %-6s %-7s %s" % ("Check", "Score", "Conf.", "Why"))
    lines.append("%-14s %-6s %-7s %s" % ("-" * 14, "-" * 5, "-" * 6, "-" * 40))
    for check, sig in result["checks"].items():
        lines.append("%-14s %-6s %-7s %s" % (check, "%d/4" % sig["suggested_score"], sig.get("confidence", ""), sig["summary"]))
    lines.append("")
    lines.append("Not seen (a person has to survey): %s" % ", ".join(result["not_seen"]))
    serious = [f for f in result["findings"] if f["severity"] != "info"]
    if serious:
        lines.append("")
        lines.append("Top findings:")
        for f in serious[:top]:
            loc = (" (%s%s)" % (f["file"], ":%d" % f["line"] if f.get("line") else "")) if f.get("file") else ""
            lines.append("  [%s] %s %s%s" % (f["severity"], f["id"], f["title"], loc))
        if len(serious) > top:
            lines.append("  ... and %d more in the JSON file" % (len(serious) - top))
    lines.append("")
    lines.append("Scanners never suggest 4: a 4 needs evidence a person has checked.")
    return _ascii("\n".join(lines))


def _md_cell(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_markdown(result, top=10):
    t = result["target"]
    out = []
    out.append("# Load-Bearing scan: %s" % t["name"])
    out.append("")
    meta = "Scanned %s with %s %s, %d files" % (result["scanned_at"][:10], result["tool"]["name"], result["tool"]["version"], t["files_scanned"])
    if t.get("commit"):
        meta += ", commit `%s`" % t["commit"][:12]
    meta += "."
    if result.get("eol_data"):
        meta += " End-of-life data: %s, as of %s." % (result["eol_data"]["source"], result["eol_data"]["as_of"])
    out.append(meta)
    out.append("")
    out.append("These are suggested scores: evidence for a survey, not a verdict. A scanner never suggests 4, because a 4 needs evidence a person has checked.")
    out.append("")
    out.append("| Check | Suggested score | Why |")
    out.append("|---|---|---|")
    for check, sig in result["checks"].items():
        name = CHECK_INFO[check][0]
        sc = sig["suggested_score"]
        out.append("| %s | %d - %s (%s confidence) | %s |" % (_md_cell(name), sc, LEVEL_NAMES[sc], sig.get("confidence", "low"), _md_cell(sig["summary"])))
    out.append("")
    serious = [f for f in result["findings"] if f["severity"] != "info"]
    out.append("## Top findings")
    out.append("")
    if not serious:
        out.append("Nothing above info level.")
    for n, f in enumerate(serious[:top], 1):
        loc = (" (`%s%s`)" % (f["file"], ":%d" % f["line"] if f.get("line") else "")) if f.get("file") else ""
        out.append("%d. **%s** [%s] %s%s" % (n, f["id"], f["severity"], f["title"], loc))
        if f.get("fix"):
            out.append("   Fix: %s" % f["fix"])
    if len(serious) > top:
        out.append("")
        extra = len(serious) - top
        out.append("%d more finding%s in the JSON file." % (extra, " is" if extra == 1 else "s are"))
    out.append("")
    out.append("## What a person still has to survey")
    out.append("")
    for check in result["not_seen"]:
        name, q = CHECK_INFO[check]
        out.append("- **%s** (%s): %s" % (name, check, q))
    if "security" in result["checks"]:
        out.append("- **Security, beyond the code**: whether every agent gets its own identity, least-privilege scopes, screening for hidden instructions and an audit log. Code can't show this.")
    out.append("- **Every score above**: confirm it, and look for the evidence a 4 needs.")
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------
# Context file (Handover Pack): a draft AGENTS.md for AI coding tools
# --------------------------------------------------------------------------
AI_INSTRUCTION_FILES = ("agents.md", "claude.md", "gemini.md", ".github/copilot-instructions.md", ".cursorrules",
                        ".windsurfrules")
RE_MAKE_TARGET = re.compile(r"(?m)^(test|tests|check|build|run|start|lint|serve)\s*:")


def command_hints(s):
    """Build, run and test commands a repository's own files point to, as (purpose, command, source)."""
    top = {f.lower(): f for f in s.all_files if "/" not in f}
    fw = s.tst["frameworks"]
    cmds = []

    pkg = s.manifests.get(top.get("package.json", "\0"))
    if pkg is not None:
        try:
            data = json.loads(pkg)
        except ValueError:
            data = {}
        mgr = "pnpm" if "pnpm-lock.yaml" in top else "yarn" if "yarn.lock" in top else "npm"
        install = {"npm": "npm ci" if "package-lock.json" in top else "npm install",
                   "pnpm": "pnpm install --frozen-lockfile", "yarn": "yarn install --frozen-lockfile"}[mgr]
        cmds.append(("Install", install, "package.json"))
        scripts = data.get("scripts") if isinstance(data, dict) and isinstance(data.get("scripts"), dict) else {}
        for name, purpose in (("build", "Build"), ("test", "Test"), ("lint", "Lint"), ("start", "Run"), ("dev", "Run locally")):
            if name in scripts:
                cmd = "%s test" % mgr if name == "test" else "%s run %s" % (mgr, name)
                cmds.append((purpose, cmd, "package.json scripts.%s" % name))
    if "requirements.txt" in top:
        cmds.append(("Install", "pip install -r requirements.txt", "requirements.txt"))
    elif "pyproject.toml" in top:
        cmds.append(("Install", "pip install -e .", "pyproject.toml"))
    if "pyproject.toml" in top or "requirements.txt" in top or "setup.py" in top:
        if "pytest" in fw:
            cmds.append(("Test", "pytest", "pytest found in the test files or manifests"))
        elif "unittest" in fw:
            cmds.append(("Test", "python -m unittest", "unittest found in the test files"))
    if "pom.xml" in top:
        mvn = "./mvnw" if "mvnw" in top else "mvn"
        cmds += [("Build", mvn + " package", "pom.xml"), ("Test", mvn + " test", "pom.xml")]
    if "build.gradle" in top or "build.gradle.kts" in top:
        g = "./gradlew" if "gradlew" in top else "gradle"
        cmds += [("Build", g + " build", "build.gradle"), ("Test", g + " test", "build.gradle")]
    if "go.mod" in top:
        cmds += [("Build", "go build ./...", "go.mod"), ("Test", "go test ./...", "go.mod")]
    if any(f.endswith((".sln", ".csproj", ".vbproj", ".fsproj")) for f in top):
        cmds += [("Build", "dotnet build", "solution or project file"), ("Test", "dotnet test", "solution or project file")]
    if "gemfile" in top:
        cmds.append(("Install", "bundle install", "Gemfile"))
        if "RSpec" in fw:
            cmds.append(("Test", "bundle exec rspec", "RSpec found"))
    if "composer.json" in top:
        cmds.append(("Install", "composer install", "composer.json"))
        if "PHPUnit" in fw:
            cmds.append(("Test", "vendor/bin/phpunit", "PHPUnit found"))
    if "makefile" in top:
        text = Scan.read_text(os.path.join(s.root, top["makefile"])) or ""
        for t in sorted(set(RE_MAKE_TARGET.findall(text))):
            cmds.append(("Make", "make " + t, "Makefile target"))
    compose = [top[k] for k in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml") if k in top]
    if compose:
        cmds.append(("Run locally", "docker compose up", compose[0]))
    elif "dockerfile" in top:
        cmds.append(("Build image", "docker build .", "Dockerfile"))
    return cmds


def context_extras(s):
    """What the context file needs beyond the scan result."""
    low = {f.lower(): f for f in s.all_files}
    return {
        "commands": command_hints(s),
        "frameworks": sorted(s.tst["frameworks"]),
        "test_files": s.tst["tests"],
        "source_files": s.tst["source"],
        "ci": sorted(s.tst["ci"])[:4],
        "readme": s.ppl["readme"],
        "codeowners": s.ppl["codeowners"],
        "ai_files": [low[f] for f in AI_INSTRUCTION_FILES if f in low],
    }


def _fs(findings, check, title_start=None, severities=None):
    out = []
    for f in findings:
        if f["check"] != check:
            continue
        if title_start and not f["title"].startswith(title_start):
            continue
        if severities and f["severity"] not in severities:
            continue
        out.append(f)
    return out


def _loc(f):
    if not f.get("file"):
        return ""
    return "`%s%s`" % (f["file"], ":%d" % f["line"] if f.get("line") else "")


def render_context(result, extras, top=10):
    """A draft AGENTS.md: the shared brief a team and its AI coding tools work from.

    Facts come from the scan; what code can't show is left as TODO for a person.
    Secret values are never included, only the files that hold them.
    """
    t = result["target"]
    F = result["findings"]
    checks = result["checks"]
    o = []
    o.append("# AGENTS.md: %s" % t["name"])
    o.append("")
    stamp = "Draft written by %s %s on %s" % (result["tool"]["name"], result["tool"]["version"], result["scanned_at"][:10])
    if t.get("commit"):
        stamp += " from commit `%s`" % t["commit"][:12]
    o.append("> %s. A person must check every line and fill in each TODO before an AI tool works from this file. "
             "Facts below come from the code; anything the code can't show is marked TODO. Secret values are never copied here." % stamp)
    o.append("")
    if extras["ai_files"]:
        o.append("> This repository already has AI instruction files: %s. Merge this draft into them rather than keeping two briefs."
                 % ", ".join("`%s`" % x for x in extras["ai_files"]))
        o.append("")

    o.append("## What this app is")
    o.append("")
    o.append("- TODO: what it does, in two sentences, and who depends on it.")
    o.append("- TODO: what goes wrong for a customer or the business if it breaks.")
    o.append("- TODO: the business rules nobody may change without the owner's sign-off.")
    if extras["readme"]:
        o.append("- Start from `%s`." % extras["readme"])
    o.append("")

    o.append("## Stack and support")
    o.append("")
    life = [f for f in _fs(F, "lifecycle") if "support" in f["title"] or "detected" in f["title"]]
    if life:
        for f in life[:8]:
            o.append("- %s (%s)" % (f["title"], _loc(f)) if f.get("file") else "- %s" % f["title"])
    else:
        o.append("- TODO: runtime, framework and database versions (the scanner found none it could date).")
    o.append("")

    o.append("## Build, run and test")
    o.append("")
    if extras["commands"]:
        o.append("| Step | Command | Found in |")
        o.append("|---|---|---|")
        for purpose, cmd, src in extras["commands"]:
            o.append("| %s | `%s` | %s |" % (purpose, cmd, _md_cell(src)))
        o.append("")
        o.append("Commands are read from the repository's own files. TODO: run each once and correct it.")
    else:
        o.append("- TODO: how to build, run and test this app. The scanner found no build files it recognizes.")
    o.append("")
    tests = "%d test file%s for %d source file%s" % (extras["test_files"], "" if extras["test_files"] == 1 else "s",
                                                    extras["source_files"], "" if extras["source_files"] == 1 else "s")
    if extras["frameworks"]:
        tests += " (%s)" % ", ".join(extras["frameworks"])
    o.append("- Tests: %s." % tests)
    if extras["ci"]:
        o.append("- Pipeline: %s." % ", ".join("`%s`" % c for c in extras["ci"]))
    else:
        o.append("- Pipeline: none found. TODO: where builds and tests run, if anywhere.")
    o.append("- TODO: environments (dev, test, production), how a deploy happens and how to roll one back.")
    o.append("")

    o.append("## Where things are")
    o.append("")
    where = []
    for f in _fs(F, "interfaces"):
        if f["severity"] == "info" and f.get("file"):
            where.append("- %s: %s" % (f["title"], _loc(f)))
    wrapper = _fs(F, "crypto", "All cryptography sits in one module")
    if wrapper:
        where.append("- Cryptography: %s, and nowhere else." % _loc(wrapper[0]))
    else:
        classical = _fs(F, "crypto", "RSA or elliptic-curve")
        if classical:
            files = classical[0].get("detail", "").split(". NIST")[0].replace("Files: ", "")
            where.append("- Cryptography (RSA or elliptic curve): %s" % ", ".join("`%s`" % x.strip() for x in files.split(",") if x.strip() and x.strip() != "..."))
    for f in _fs(F, "observability"):
        if f["severity"] == "info" and f.get("file"):
            where.append("- %s: %s" % (f["title"], _loc(f)))
    o += where or ["- TODO: the main modules, and where requests and batch jobs enter."]
    o.append("- TODO: anything generated, vendored or copied in that must never be edited by hand.")
    o.append("")

    o.append("## Ground rules for AI tools in this repository")
    o.append("")
    secrets = sorted({f["file"] for f in _fs(F, "security", severities=("critical", "high")) if f.get("file")})
    rules = []
    if secrets:
        rules.append("Never open, print, copy or move secrets. These files hold secrets and must not be read by an AI tool: %s. "
                     "Removing and rotating them is a job for a person." % ", ".join("`%s`" % x for x in secrets[:8]))
    else:
        rules.append("Never open, print, copy or move secrets, keys or tokens, wherever they turn up.")
    if extras["test_files"] == 0:
        rules.append("This repository has no automated tests. Before you change behavior anywhere, add a test that records "
                     "what the code does today (a characterization test), and show it passing first.")
    else:
        rules.append("Before you change behavior, run the tests, and add one that records what the code does today if none covers it.")
    rules.append("Keep each change small, one purpose per pull request. Never push to the main branch; a person reviews and merges.")
    rules.append("Never deploy, change production settings or run migrations against a shared database. A person does that.")
    eol = [f for f in _fs(F, "lifecycle", severities=("critical", "high"))]
    if eol:
        rules.append("Don't upgrade the runtime or framework inside another change. That upgrade (%s) is planned work of its own."
                     % eol[0]["title"])
    else:
        rules.append("Don't upgrade the runtime or framework inside another change.")
    if wrapper:
        rules.append("New code calls %s for cryptography, never a crypto library directly." % _loc(wrapper[0]))
    elif "crypto" in checks:
        rules.append("Don't add or change cryptography. Ask a person who owns it.")
    rules.append("Don't add a dependency without saying why in the pull request.")
    rules.append("When you're unsure, stop and ask. Write down what you found in the pull request.")
    for n, r in enumerate(rules, 1):
        o.append("%d. %s" % (n, r))
    o.append("")

    o.append("## Known weak spots")
    o.append("")
    serious = [f for f in F if f["severity"] in ("critical", "high", "medium")]
    if serious:
        o.append("From the scan. Handle these areas with extra care, and don't fix them as a side effect of other work.")
        o.append("")
        for f in serious[:top]:
            loc = " (%s)" % _loc(f) if f.get("file") else ""
            o.append("- [%s] %s%s" % (f["severity"], f["title"], loc))
        if len(serious) > top:
            o.append("- %d more in the scan file." % (len(serious) - top))
    else:
        o.append("- Nothing above low severity in the scan. TODO: add the traps people know about.")
    o.append("")

    o.append("## Who to ask")
    o.append("")
    if extras["codeowners"]:
        o.append("- Owners by path: `%s`." % extras["codeowners"])
    o.append("- TODO: the person who knows this app best, and a second person.")
    o.append("- TODO: who approves changes to money, personal data or security.")
    if "people" in checks and checks["people"]["suggested_score"] <= 1:
        o.append("- Warning from the scan: %s" % checks["people"]["summary"])
    o.append("")

    o.append("## Pointing other AI tools here")
    o.append("")
    o.append("AGENTS.md is an open format that many AI coding tools read. If a tool on your team looks for its own file, "
             "keep this one as the single source and point to it: for example a `CLAUDE.md` holding the line `@AGENTS.md`, "
             "or Gemini CLI's context file name set to `AGENTS.md`. Check each tool's documentation.")
    o.append("")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lb_scan.py", description="Suggest Load-Bearing survey scores from a code repository. Reads files locally; never sends code anywhere.")
    ap.add_argument("path", help="folder to scan")
    ap.add_argument("--out", help="JSON output file (default: <folder name>.scan.json in the current folder; '-' for stdout)")
    ap.add_argument("--md", help="also write a one-page Markdown summary to this file")
    ap.add_argument("--context", help="also write a draft AGENTS.md context file for AI coding tools (refuses to overwrite without --force)")
    ap.add_argument("--force", action="store_true", help="let --context overwrite an existing file")
    ap.add_argument("--online", action="store_true", help="refresh end-of-life dates from endoflife.date (the only network call)")
    ap.add_argument("--no-git", action="store_true", help="don't read git history or the commit id")
    ap.add_argument("--quiet", action="store_true", help="don't print the terminal summary")
    args = ap.parse_args(argv)
    try:
        result, extras = scan_full(args.path, online=args.online, use_git=not args.no_git)
    except ValueError as exc:
        sys.stderr.write("lb-scan: %s\n" % exc)
        return 2
    doc = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    out = args.out or "%s.scan.json" % re.sub(r"[^\w.\-]+", "_", result["target"]["name"])
    if out == "-":
        sys.stdout.write(doc)
    else:
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(doc)
    if args.md:
        with open(args.md, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render_markdown(result))
    if args.context:
        if os.path.exists(args.context) and not args.force:
            sys.stderr.write("lb-scan: %s exists; not overwritten (use --force)\n" % args.context)
            return 3
        with open(args.context, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(render_context(result, extras))
    if not args.quiet and out != "-":
        print(render_terminal(result))
        wrote = [out] + [x for x in (args.md, args.context) if x]
        print("Wrote %s" % ", ".join(wrote))
    return 0


if __name__ == "__main__":
    sys.exit(main())
