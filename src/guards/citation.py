"""Citation rule and PROVISIONAL label.
Citation: a cited result file must be mode 0444 and its sha256 must appear in a manifest record (if the path is listed in a
record's "files" map, the LATEST such entry must equal disk). Append-only chain files (manifest, ledger) are exempt.
PROVISIONAL: every output is stamped PROVISIONAL at creation (write_result). It is audited only when a manifest record whose entry
starts "AUDITOR RESULTS OK" lists the file (path + sha256) in its "files" map. A report that is unaudited, or cites an unaudited
result under results/, must carry the label."""
from __future__ import annotations
import json, os, re
from pathlib import Path
from .manifest import HEX64, MANIFEST, ROOT, GuardError, rel, records, sha, verify_chain
from .types import is_type
from .dsr import NO_STATISTICAL_CLAIM

PROVISIONAL = "PROVISIONAL, NOT AUDITED"
AUDIT_RESULTS_RX = r"^AUDITOR RESULTS OK"
EXEMPT = {"prereg-registry/MANIFEST.jsonl", "prereg-registry/TRIAL_LEDGER.jsonl"}
CITE_ROOTS = ("research", "results", "audits")
CODE_ROOTS = ("src", "tests")
ROOT_DIRS = "research|results|audits|prereg-registry|history|src|tests"
CITE_EXT = ("md", "json", "csv", "txt", "log", "diff", "jsonl", "py", "parquet", "yaml", "yml", "pdf", "html", "sha256", "toml",
            "xlsx", "tsv", "ipynb")
_EXT = "|".join(CITE_EXT)
# any path-looking token that starts at a repo top dir (optionally behind ./, file:// or an absolute prefix)
PATH_TOKEN = re.compile(r"(?<![\w.-])((?:file://)?(?:\./)?(?:/[\w./-]+?/)?(?:" + ROOT_DIRS + r")/[A-Za-z0-9_./-]*)")
CITE_RX = PATH_TOKEN
_HEX = r"([0-9a-f]{8,64})(?![0-9a-f])"
SHA_TOKEN = re.compile(r"(?<![A-Za-z0-9])(?:sha256|sha)\s*[:=]?\s*[`'\"(\[]*\s*" + _HEX, re.I)
BARE_PAREN_SHA = re.compile(r"\(\s*[`'\"]?" + _HEX, re.I)

NOTE = ("not audited: treat as unverified until an 'AUDITOR RESULTS OK' manifest record lists this file's sha256; "
        "do not cite as a result without this label")


def _strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)


def _top(rel_path: str) -> str:
    return rel_path.split("/")[0]


def _unsafe_symlink_or_outside(p: Path, root: Path) -> str | None:
    """Refuse a citation whose path or any parent is a symlink, or that resolves outside the repo."""
    root = Path(root).resolve()
    p = Path(p)
    acc = Path(p.anchor) if p.is_absolute() else Path(root)
    parts = p.parts[1:] if p.is_absolute() else ((root / p).parts[1:])
    acc = Path("/")
    for part in parts:
        acc = acc / part
        try:
            if acc.is_symlink():
                return f"{p}: symlink (citations may not use symlinks)"
        except Exception:
            return f"{p}: unreadable"
    try:
        resolved = (p if p.is_absolute() else (Path(root) / p)).resolve()
        resolved.relative_to(root)
    except ValueError:
        return f"{p}: resolves outside the repository"
    except Exception:
        return f"{p}: unresolvable"
    return None


def normalize_cite_path(raw: str, root) -> str | None:
    """Strip repo root, leading ./, and collapse ..; return a repo-relative path, or None if not under root."""
    s = raw.strip().strip("`").strip("()[]")
    if s.startswith("./"):
        s = s[2:]
    root = Path(root).resolve()
    p = Path(s)
    if p.is_absolute():
        try:
            return str(p.resolve().relative_to(root))
        except Exception:
            # try as-is without resolve for reporting
            try:
                return str(Path(os.path.normpath(s)).relative_to(root))
            except Exception:
                return None
    # collapse .. without following symlinks
    rel = os.path.normpath(s)
    if rel.startswith(".."):
        return None
    return rel


def _clean_token(tok: str) -> str:
    t = tok
    if t.startswith("file://"):
        t = t[len("file://"):]
    return t.rstrip(".,;:-_")


def _expand_dir(d: Path, root: Path) -> list:
    out = []
    for fp in sorted(d.rglob("*")):
        if fp.is_file() or fp.is_symlink():
            try:
                out.append(fp.relative_to(root).as_posix())
            except ValueError:
                pass
    return out


def extract_citations(text: str, root) -> list:
    """Repo-relative cited paths: any path token under a repo top dir (absolute, file://, ./, ../, backticked, with :line or #anchor),
    any known extension (.md .json .csv .parquet .yaml ...), a directory (-> every file inside, B7), and sha references
    (`sha256 `abcd…``, `sha256: abcd`, `(sha abcd)`, `(abcd1234…)`) that prefix the sha of a file under research/results/audits."""
    root = Path(root); base = root.resolve()
    found = []
    for m in PATH_TOKEN.findall(text):
        n = normalize_cite_path(_clean_token(m), root)
        if not n or n in ("", "."):
            continue
        parts = n.split("/")
        p = base / n
        if p.is_dir() and not p.is_symlink():
            if len(parts) >= 2 and parts[0] in CITE_ROOTS:      # a bare 'results/' in prose is not a citation of the whole tree
                found.extend(_expand_dir(p, base))
        elif p.is_file() or p.is_symlink() or p.suffix.lstrip(".").lower() in CITE_EXT:
            found.append(n)
    tokens = {t.lower() for t in SHA_TOKEN.findall(text)} | {t.lower() for t in BARE_PAREN_SHA.findall(text)}
    if tokens:
        for dirn in CITE_ROOTS:
            d = root / dirn
            if not d.is_dir():
                continue
            for fp in d.rglob("*"):
                if not fp.is_file() or fp.is_symlink():
                    continue
                try:
                    h = sha(fp)
                except Exception:
                    continue
                if any(h.startswith(t) for t in tokens):
                    try:
                        found.append(rel(fp, root))
                    except Exception:
                        found.append(str(fp.relative_to(root)))
    out, seen = [], set()
    for x in found:
        if x not in seen:
            out.append(x); seen.add(x)
    return out


def _key_matches(k, rel_path, root) -> bool:
    if k == rel_path:
        return True
    try:
        return rel(k, root) == rel_path
    except Exception:
        return Path(str(k)).as_posix().endswith("/" + rel_path)


def _code_frozen_shas(rel_path, manifest, root) -> list:
    """Shas listed for this path in CODE FROZEN records, latest last."""
    out = []
    for rec in records(manifest):
        if not is_type(rec, "CODE_FROZEN"):
            continue
        for k, v in (rec.get("files") or {}).items():
            if _key_matches(k, rel_path, root):
                out.append(v.get("sha256"))
    return out


def check_citation(path, manifest=MANIFEST, root=ROOT, as_run_code: bool = False) -> list:
    """Problems (empty list = conforming).
    research/, results/, audits/: must be mode 0444 and the sha must appear in a manifest record.
    src/ and tests/: exempt from 0444+manifest-sha; when as_run_code=True they must match a CODE FROZEN record.
    Manifest and ledger are always exempt."""
    n = normalize_cite_path(str(path), root) or (rel(path, root) if not str(path).startswith("/") else None)
    p = Path(path) if str(path).startswith("/") else Path(root) / (n or path)
    unsafe = _unsafe_symlink_or_outside(p, root)
    if unsafe:
        return [unsafe]
    try:
        r = rel(p, root)
    except Exception:
        r = n or str(path)
    if r in EXEMPT or Path(r).name in {"MANIFEST.jsonl", "TRIAL_LEDGER.jsonl"}:
        return []
    if not p.is_file() and not p.is_symlink():
        return [f"{r}: cited file missing"]
    if not p.is_file():
        return [f"{r}: cited file missing or not a regular file"]
    top = _top(r)
    if top in CODE_ROOTS:
        if not as_run_code:
            return []
        h = sha(p)
        listed = _code_frozen_shas(r, manifest, root)
        if not listed:
            return [f"{r}: cited as run code but appears in no CODE FROZEN record"]
        if listed[-1] != h:
            return [f"{r}: disk sha {h[:12]} != CODE FROZEN {listed[-1][:12]}"]
        return []
    if top not in CITE_ROOTS:
        return []
    pr = []
    mode = os.stat(p).st_mode & 0o777
    if mode != 0o444:
        pr.append(f"{r}: mode {mode:04o}, must be 0444")
    errs = verify_chain(manifest)
    if errs:
        return pr + [f"manifest chain broken: {errs[0]}"]
    recs = records(manifest); h = sha(p)
    listed = None
    for rec in recs:
        for k, v in (rec.get("files") or {}).items():
            if _key_matches(k, r, root):
                listed = v.get("sha256")
    if listed is not None:
        if listed != h:
            pr.append(f"{r}: disk sha {h[:12]} != latest manifest entry {listed[:12]}")
    elif not any(s == h for rec in recs for s in _strings(rec) if HEX64.match(s)):
        pr.append(f"{r}: sha {h[:12]} appears in no manifest record")
    return pr


def audited(path, manifest=MANIFEST, root=ROOT) -> bool:
    p = Path(path) if str(path).startswith("/") else Path(root) / path
    if not p.is_file():
        return False
    r = rel(p, root); h = sha(p)
    from .types import author_is_auditor
    return any(is_type(rec, "AUDITOR_RESULTS_OK") and author_is_auditor(rec.get("author")) and any(
        (k == r or _key_matches(k, r, root)) and (v or {}).get("sha256") == h
        for k, v in (rec.get("files") or {}).items())
               for rec in records(manifest))


def has_label(path) -> bool:
    p = Path(path)
    try:
        if p.suffix == ".json":
            o = json.loads(p.read_text())
            return isinstance(o, dict) and PROVISIONAL in str(o.get("label") or "")
        return any(PROVISIONAL in l for l in p.read_text().splitlines()[:12])
    except Exception:
        return False


def check_label(path, manifest=MANIFEST, root=ROOT) -> list:
    """Unaudited file must carry the PROVISIONAL label."""
    p = Path(path) if str(path).startswith("/") else Path(root) / path
    if not p.is_file():
        return [f"{rel(p, root)}: missing"]
    if audited(p, manifest, root) or has_label(p):
        return []
    return [f"{rel(p, root)}: unaudited but carries no PROVISIONAL label"]


def check_report(report, manifest=MANIFEST, root=ROOT, result_dirs=("results",), warnings=None) -> dict:
    """Fail if the report cites a non-conforming file, drops its own PROVISIONAL label while unaudited, or cites an unaudited
    result (under result_dirs) that itself lacks the label."""
    rp = Path(report) if str(report).startswith("/") else Path(root) / report
    if not rp.is_file():
        return {"ok": False, "problems": [f"{report}: report missing"], "cited": []}
    text = rp.read_text(errors="replace"); me = rel(rp, root)
    cited = [c for c in extract_citations(text, root) if c != me and "*" not in c]
    pr = []
    for c in cited:
        top = c.split("/")[0]
        pr += check_citation(c, manifest, root, as_run_code=(top in CODE_ROOTS))
        if top in result_dirs and (Path(root) / c).is_file():
            pr += check_label(c, manifest, root)
    pr += check_label(rp, manifest, root)
    # A report that rests on any unaudited research/results/audits file carries the label even if the report itself is audited
    # (e.g. research/TD_V1_RESULTS_2026-12-06.md has no label inside; a report citing it must add one).
    if not has_label(rp):
        for c in cited:
            if c.split("/")[0] in CITE_ROOTS and (Path(root) / c).is_file() and not audited(Path(root) / c, manifest, root):
                pr.append(f"{me}: cites unaudited {c}, so the report must carry the '{PROVISIONAL}' label")
                break
    if warnings:
        pr += check_unrelated_warnings(rp, warnings)
    return {"ok": not pr, "problems": pr, "cited": cited}


def stamp(content, plan_sha256: str = "", suffix: str = ".md"):
    """Return the content with the PROVISIONAL label (str for text, dict for JSON)."""
    if isinstance(content, (dict, list)):
        o = content if isinstance(content, dict) else {"data": content}
        if o.get("label", PROVISIONAL) != PROVISIONAL:
            raise GuardError("content already has a different 'label'")
        return {"label": PROVISIONAL, "label_note": NOTE, "plan_sha256": plan_sha256, **{k: v for k, v in o.items() if k not in ("label",)}}
    head = f"{PROVISIONAL}: {NOTE} (plan {plan_sha256[:12] or 'n/a'})"
    if suffix == ".md":
        return f"> **{head}**\n\n{content}"
    return f"# {head}\n{content}"


def attach_warnings(content, warnings, suffix=".md"):
    if not warnings:
        return content
    ws = [norm_warning(w) for w in warnings]
    if isinstance(content, dict):
        return {**content, "unrelated_pin_warnings": ws}
    block = "## UNRELATED PIN DRIFT\n" + "\n".join(f"- {w}" for w in ws) + "\n\n"
    return block + content


def norm_warning(w: str) -> str:
    return w if "UNRELATED PIN DRIFT" in w or "sha256 mismatch" in w or "missing" in w else f"UNRELATED PIN DRIFT: {w}"


def check_unrelated_warnings(path, warnings) -> list:
    """B10: the results file must list each warning with its exact text (as write_result writes it), not just mention the path."""
    if not warnings:
        return []
    p = Path(path)
    if not p.is_file():
        return [f"{path}: missing; must list unrelated-pin warnings"]
    text = p.read_text(errors="replace")
    listed = set()
    if p.suffix == ".json":
        try:
            o = json.loads(text)
            listed = {str(x) for x in (o.get("unrelated_pin_warnings") or [])} if isinstance(o, dict) else set()
        except Exception:
            listed = set()
        return [f"{p}: results file does not list unrelated-pin warning: {w}" for w in warnings if norm_warning(w) not in listed]
    lines = {ln[2:] if ln.startswith("- ") else ln for ln in text.splitlines()}
    return [f"{p}: results file does not list unrelated-pin warning: {w}" for w in warnings if norm_warning(w) not in lines]


def write_result(path, content, plan_sha256: str = "", warnings=None) -> str:
    """Exclusive-create the output, stamped PROVISIONAL, NOT AUDITED, then chmod 0444. Refuses to overwrite. Returns sha256."""
    p = Path(path)
    s = stamp(content, plan_sha256, p.suffix)
    s = attach_warnings(s, warnings, p.suffix)
    data = (json.dumps(s, indent=1, sort_keys=True) if isinstance(s, dict) else s).encode()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "xb") as f:
        f.write(data)
    os.chmod(p, 0o444)
    return sha(p)


def stamp_final_weights(content, plan_sha256: str = ""):
    """Stamp all-data-tuned final weights with NO STATISTICAL CLAIM (and PROVISIONAL unless already audited)."""
    note = NO_STATISTICAL_CLAIM
    if isinstance(content, (dict, list)):
        o = content if isinstance(content, dict) else {"data": content}
        o = {**o, "statistical_claim": note}
        return stamp(o, plan_sha256, ".json")
    head = f"{note} (plan {plan_sha256[:12] or 'n/a'})"
    return stamp(f"{head}\n{content}", plan_sha256)


def has_no_stat_claim(path) -> bool:
    try:
        t = Path(path).read_text()
        return NO_STATISTICAL_CLAIM in t
    except Exception:
        return False


def check_final_weights(path) -> list:
    """A file of all-data-tuned final weights that reports a Sharpe or DSR must carry NO_STATISTICAL_CLAIM."""
    p = Path(path)
    if not p.is_file():
        return [f"{path}: missing"]
    t = p.read_text()
    looks = "final weight" in t.lower() or "all-data-tuned" in t.lower() or "all_data_tuned" in t
    claims = bool(re.search(r"\b(Sharpe|DSR|deflated)\b", t, re.I))
    if looks and claims and NO_STATISTICAL_CLAIM not in t:
        return [f"{p}: all-data-tuned final weights claim a statistic without {NO_STATISTICAL_CLAIM!r}"]
    return []
