# HERALD

HERALD reads a document and uses fixed text patterns (not AI) to pull out six kinds of facts: dates, amounts, percentages, quantities, durations and references. It ties each fact to the exact text it came from and says which facts it passes on and which it holds back, and why. It does not decide whether a fact is true and does not authorize anything. It is for teams that need machine-read facts they can trace back to their source before a governance system acts on them.

**Terms used below**

- **Candidate claim:** a fact HERALD read, not yet checked by anyone downstream.
- **Standing:** what kind of document the source is: an official record, someone's statement (attestation), derived material, or unknown.
- **ALPHA / OMEGA:** CNS's names for a check at the entry point and a check at the exit point.
- **Admitted:** passed on to governance. It does not mean approved.

**Release status:** version 0.6.0 in code. **No tag and no GitHub Release exist.** Tagging is the owner's decision. Apache-2.0, copyright William N. King (see `LICENSE` and `NOTICE`).

## 1. Where this fits in ≡TACK

≡TACK is William N. King's full library of repositories. One family inside it is the evidence spine, a five-step chain that takes a document from raw text to a stored, governed record: HERALD, then TIE, then Conservation_Kernel, then Governance_Gateway, then CCC. The chain exists so that every fact a system acts on can be traced, checked and kept. HERALD is step one. It receives a source document from whoever supplies it and hands a signed export to TIE, which records it as evidence. HERALD does not call TIE or any later step. In this README, "spine" means this five-repo chain only. The three middle hand-offs of the chain (TIE to Conservation_Kernel, and the two after it) are also shipped as library functions in the Spine repository. Spine passes its own 41 tests at its pinned versions and has no running service (EXECUTED 2026-11-19 at Spine `7717f12`). Spine's `pyproject.toml` on main (`9f1e6a1`, read 2026-12-10) pins HERALD at `bd2908d`, an older commit than HERALD main.

```text
SourceDocument
   |  extract (validates the document)
   v
bind spans -> ConfidenceGate (OMEGA) -> Handoff (signed export)
                                           |
   TIE -> Conservation_Kernel -> Governance_Gateway -> CCC
   (downstream; not imported or called by this repo)

Optional: the CNS connector can run ALPHA, the source gate (check_source),
before extraction. handoff.read() does not call it.
```

**What HERALD hands on:** admitted claims and refused claims, each with its reason and provenance, packaged as a signed `Handoff`. TIE's intake reads that export. Cross-process verification requires a signed Ed25519 export (version 4, or the older version 3) and a public key the receiver pins independently. The export is signed by default (version 4). The version 2 HMAC export is process-local, cannot establish that boundary, and must be asked for by name with `in_process_export=True` (see section 4).

**What HERALD does not own:** truth of a claim, permission to act, recording evidence (TIE), admission of a root artifact (Conservation_Kernel), the admission door (Governance_Gateway), the store (CCC), and the shared gate contract (CNS). "Admitted" means only "moves on to governance."

**HERALD to TIE is separately tested.** On 2026-11-08, a version 3 (Ed25519) export made by HERALD main was checked by TIE's intake in a separate process holding only the public key. The genuine export was accepted and an altered copy was refused. The test lives in TIE as [TIE PR #47](https://github.com/wking53214/TIE/pull/47). TIE also checks a version 4 export the same way (`tests/unit/test_herald_v4_identity.py` in TIE, read on TIE main `ad1386c` on 2026-12-10). Both tests read exports HERALD made earlier and committed to TIE as fixtures, so HERALD's own CI does not show that current HERALD output still passes them. The in-process version 2 export is not covered. The later handoffs in the sequence (TIE to Conservation_Kernel, Conservation_Kernel to Governance_Gateway, and document to CCC) are not yet established as independent production handoffs.

## 2. What it does

Source → extract candidate claims → bind each claim to a span → gate on confidence and ambiguity → typed handoff.

- **Source.** A `SourceDocument` carries an id, its text, and a declared standing: record, attestation, derived or unknown. The source is judged before extraction (`source.py`).
- **Claims.** Domain-agnostic kinds only: dates, amounts, percentages, quantities, durations, references (`extract.py`, `claim.py`). A number the text calls a score is a quantity (see `docs/CALIBRATION.md` for what is and is not read). Each claim keeps a span, the source id, a text hash, and the standing (`binding.py`, `lineage.py`).
- **Boundary.** A claim whose kind is a governed determination, such as a legal or compliance judgment, is refused at construction (`boundary.py`, `CONSTITUTION.md` section 1).
- **Gate.** Each claim is admitted, refused pending a named human, or blocked. Blocked means the integrity check failed, and no human can reverse it (`gate.py`).
- **Handoff.** Admitted and refused claims, with reasons, in one signed export (`handoff.py`). Refused claims stay in the export, so a consumer can see what was held back and why.

For a five-minute tour of what HERALD does and refuses to do, run `python -m herald.demo`.

## 3. What it does not do

- It does not execute, authorize, or change the source.
- It does not decide whether a claim is true.
- It does not replace an LLM extraction vendor.
- It does not implement TIE reconstruction or coverage.
- The consequence-governance work is research. `HERALD_CONSEQUENCE_GOVERNANCE_RESEARCH.md` recommends keeping it out of HERALD's core, and the prototype (`experiments/consequence_governance_experiment.py`) now sits outside the `herald` package: it is not installed with HERALD, the code-hash pin does not cover it, and it is not part of the export contract. Only its own test, `Tests/test_consequence_governance_experiment.py`, uses it.

## 4. What the guarantees do and do not cover

- **Source binding.** Claims carry source identity and content hashes. The strict path (`ConfidenceGate(require_source=True)`, which `handoff.read()` uses) requires the original source document and verifies the citation before admission. The default `ConfidenceGate()` permits admission without rechecking the source, records `source_verified=False`, and logs a warning. Consumers handling consequential claims must enable `require_source=True`.
- **Handoff contents.** Claims that fail integrity verification cannot be admitted. Low-confidence claims remain refused unless the required human confirmation is supplied. Refused claims are retained in the signed handoff with their reasons. They are never presented as admitted claims.
- **Integrity is not truth.** A seal, MAC, digest or signature shows that content was not altered and, for a signature, that a trusted key made it. None of them shows that a claim is true.
- **Authority is not identity.** A `HumanConfirmation` records the name of the person who confirmed a refused claim. By default HERALD does not check that the person may confirm claims of that kind. A gate built with `authorized_confirmers=[...]` blocks a confirmation signed by anyone not on the list. That is a name match, not authentication: the consuming governance system still decides whether the name is really that person.
- **Three export versions.** Version 2 is an HMAC with a process-local key, so it can only be checked in the process that made it. Version 3 is an Ed25519 signature that any process can check with a public key the receiver pins. Signed is the default: `build` and `read` refuse to produce an export unless given `export_signing_key=` plus `audience=` (version 4) or `in_process_export=True` (version 2, asked for by name). Version 3 (no audience) needs `legacy_v3_export=True` and is being phased out by TIE. Version 4 signs a unique handoff ID, the signer's own signing time, the audience (who it is for, for example "TIE") and a schema label, so a receiver can refuse an export meant for someone else, an old one, or one it has already taken in. The signing time is the signer's claim, not an independently trusted clock. HERALD signs these; the receiver enforces them, and keeps the memory of handoff IDs it has seen. Before 0.4.0 a call with no key quietly produced version 2. HERALD has no key registry, rotation or revocation. See `docs/KEY_MANAGEMENT.md`.
- **Foreign-key refusal.** Checking a version 2 export in another process raises `ForeignKeyExportError` (a `SealIntegrityError`), which says the export came from a different process's key rather than that it was altered. `Handoff.from_dict(payload, trusted_keys=...)` loads a version 3 export through the same check.
- **Human confirmation label.** `ConfidenceGate` blocks a claim that arrives labelled `HUMAN_CONFIRMED` unless a confirmation is supplied or on file for it, or that gate itself confirmed it. The label alone is not believed. The check is per gate object and in memory; it does not check that the confirming person was entitled to confirm.
- **Boundary matching.** Governed kind names are caught after Unicode folding, a curated Cyrillic and Greek lookalike table, and separator-free matching of multi-word entries (`adverseaction`). The lookalike table is not exhaustive, and a single forbidden word hidden inside a longer separator-free word is not caught.
- **Decision MAC.** Process-local, like version 2. It is tamper-evidence within one process, not tamper-proofing.
- **Code-hash pin.** Covers every `.py` file in the `herald` package and its subpackages, by relative path and content, so a moved or nested module changes the hash. It does not cover dependencies, the runtime, or configuration. `CONSTITUTION.md` section 7 requires consumers to pin HERALD's version and code hash. A consumer enforces the pin by calling `herald.binding.require_pin(consumer, version, code_hash)` at startup (it refuses a version-only pin, and so does the ordinary `Binding.verify()` and the `binding_pin=` argument of `build()` and `read()`; the old version-only check survives only as `verify_version_only_LEGACY()`, for moving off it deliberately), or by running `python -m herald.binding check CONSUMER VERSION HASH` in a startup script or CI step; `python -m herald.binding show` prints the values to record. CNS's integration job does this: it fetches HERALD at an exact commit, verifies version and code hash before any chain runs, and runs a negative control that must refuse a wrong hash (CNS PR #180). The pin is a compatibility and integrity check, not a secure boot: HERALD's package has already been imported before a consumer can run it, it covers only the package's `.py` files, and it does not show that the consumer itself is trustworthy. It pins one build, so moving HERALD means updating that pin on purpose. No production system consumes HERALD yet.
- **Unknown standing.** The CNS connector treats unknown standing as RETRY. Plain extraction still runs on it.
- **Calibration.** It counts false confidence (blocking) and over-caution (tracked). It does not measure extraction precision, recall, or correctness on general text. See `docs/CALIBRATION.md`.

## 5. CNS connection

CNS is the shared connecting layer between ≡TACK repositories. It holds the shapes of a gate decision (PASS, RETRY, TERMINAL_BREACH), not the decisions.

- **HERALD's side:** `herald/cns_connector.py`. Optional. HERALD imports nothing from CNS unless this module is used. HERALD is not on PyPI, so install from a clone of this repository with the CNS extra (`pip install ".[cns]"` run inside the clone). The connector's error message prints the same install from this repository's address, not a bare package name, because a different package named `herald` (a notifications tool for download clients) is on the public package index.
- **CNS's side:** `cns_composition/repo_gates.py` in the CNS repository, which registers HERALD's source check at ALPHA and its confidence check at OMEGA.
- **Connection list:** CNS's `contracts/cns-links.json` records the link in both directions (two-way).
- **Built:** yes.
- **Tested:** yes. The connector tests run in the CI `cns` job against the extra pinned in `pyproject.toml` (tag v5.0.0).
- **Used on HERALD's normal path:** no. `handoff.read()` never calls CNS. Today the callers are CNS's integration harness (`chains/evidence_spine.py`), which runs one document through all five spine repos, and Spine, whose `src/spine/readers.py` imports `herald.cns_connector` and `herald.source`. Several downstream steps in CNS's harness are supplied by harness-level adapters. It shows the pieces work together under tested conditions. Neither caller is a production pipeline.

How HERALD's results map to CNS outcomes:

- **Source gate (ALPHA).** Malformed input is TERMINAL_BREACH, undeclared standing is RETRY, anything else is PASS.
- **Confidence gate (OMEGA).** Admitted claims are PASS. Refused claims are RETRY, so a named human can confirm and resubmit. Blocked or unverifiable decisions are TERMINAL_BREACH.
- **Two ways to wire the gates.** `full_chain()` puts both gates in one chain but does not check that claims came from the source ALPHA judged; the consumer must make that link. `run_governed()` always makes it. It extracts only from the judged source and passes that same source to OMEGA.
- **Design rule.** HERALD owns its checks. The connector only translates their results.

HERALD works with CNS absent. Its tests cover both cases.

## Authority and failure behavior

- **Role in the authority matrix.** Evaluation and evidence generation for extracted facts. HERALD does not define policy, enforce, authorize or authenticate a person. A signed export shows content was not altered and which key signed it. It does not show a fact is true or that anyone may act.
- **Distinct jobs.** Extraction (patterns), gating (admit, refuse pending a named human, or block), evidence generation (the signed handoff) and transport are separate code paths (`extract.py`, `gate.py`, `handoff.py`). Evidence verification is the receiver's job (TIE's intake, or `Handoff.from_dict(payload, trusted_keys=...)`).
- **Fail closed.** A claim that fails integrity is blocked, a governed-determination kind is refused at construction, and a `HUMAN_CONFIRMED` label without a confirmation on file is blocked. `build` and `read` refuse to make an export unless they are given a signing key and an audience, or the in-process kind is asked for by name (EXECUTED 2026-11-17 at `1e2bcca`).
- **Fail open or weaker defaults.** The default `ConfidenceGate()` admits without re-checking the source (it logs a warning; EXECUTED 2026-11-17). The confirmer allowlist is off unless a gate is built with `authorized_confirmers`, so by default any recorded name can confirm. A version 2 export, when asked for, is process-local and cannot cross a process boundary. The boundary check's lookalike table is not exhaustive. One consumer pins HERALD's code hash: CNS's `chains` workflow pins commit `d7054aa`, version 0.6.0 and that commit's hash (VERIFIED 2026-11-17 by computing the hash at that commit). That pin is older than HERALD main, whose hash is different (CNS's workflow still pinned `d7054aa` when read on CNS main `ebfa813` on 2026-12-10). No production system consumes HERALD.
- **Trust boundary.** The document supplier is untrusted for truth. The signing key holder is trusted for integrity. A `HumanConfirmation` is a recorded name, not a verified identity.

## 6. Status and evidence

| Item | State |
|---|---|
| Version | 0.6.0 (`pyproject.toml` and `herald/binding.py` agree) |
| Tag and GitHub Release | None. Tagging is the owner's decision. |
| Tests, without CNS | 512 passed, 0 failed. cns uninstalled. EXECUTED 2026-12-09 at `5033256` (Python 3.13). CI run 48411941727 at `897c989` (2026-12-09): 512 passed in each `test` job (Python 3.11, 3.12, 3.13). |
| Tests, with CNS | 540 passed, 0 failed. EXECUTED 2026-12-09 at `5033256` (Python 3.13) with CNS v4.4.0 installed and `HERALD_REQUIRE_CNS=1`. The `cns` CI job is the checked result: CI run 48411941727 at `897c989` (2026-12-09), 540 passed in each `cns` job (Python 3.11, 3.12, 3.13). |
| Test command | `python -m pytest Tests`. `conftest.py` leaves out (`collect_ignore`) the connector tests when cns is absent and the absence tests when it is present. It never skips a test: any skip or XPASS fails the run. |
| Lint and security | ruff 0.15.22 clean (re-run 2026-11-16 before PR #49 merged; the CI lint step also passed at `5540c6e`). bandit at the CI threshold (`-ll`, medium and above) clean. One low-severity finding, `calibration.py`: the constant `VERDICT_PASS` is flagged as a possible password string. Measured 2026-11-08 at `392dfd0`; re-checked 2026-11-10 at `63ed11b` with the same result. |
| CI on main | Green at `5540c6e` on 2026-11-16: `test` (Python 3.12) and `cns` (Python 3.11 and 3.12). The CI matrix is Python 3.11, 3.12 and 3.13 from this PR onward; before it, `test` ran on 3.12 only and `cns` on 3.11 and 3.12. Python 3.10 is unsupported (`requires-python >=3.11`). |
| Calibration | 68-case starter set: 67 pass, 0 false confidence, 1 over-caution (tracked, not blocking). Run 2027-01-02 (batches 2 to 4 add clinical-administrative, legal and astrophysics text; batch 5 adds scores). Eleven further cases are recorded as known gaps (HERALD is falsely confident on them) and asserted to still fail; see docs/CALIBRATION.md. |
| CNS pin | Optional `cns` extra, pinned to tag v5.0.0 (`pyproject.toml`). The `cns` CI jobs install it; see the row for tests with CNS. |
| Consumers | TIE reads the export as data and does not import HERALD. CNS imports HERALD in its integration harness only. Spine imports HERALD in `src/spine/readers.py` and pins it at `bd2908d` in its `pyproject.toml`. observe-perceive's `herald_ccc_adapter.py` reads the export as plain data and does not import HERALD. No production system imports HERALD. |
| Commercial status | HERALD's value depends on pairing it with a specific field (for example, lending), because its calibration set is small (68 cases). |

The code hash changes whenever a `.py` file in the `herald` package changes, so a consumer pin recorded at an older commit must be re-recorded when the consumer moves to a newer one.

## 7. Read next

- `CONSTITUTION.md`: the rules HERALD is built to keep.
- `docs/ARCHITECTURE.md`: the flow and the trust boundary, with all three export versions.
- `docs/KEY_MANAGEMENT.md`: signing keys, what HERALD provides, and what operators and consumers must arrange.
- `docs/CALIBRATION.md`: what the calibration run covers and what it does not.
- `ARCHITECTURE_GHOSTS.md`: reviewed scanner findings. None is confirmed as a defect, two carry owner decisions, one entry is unverified, and the saved scanner baseline is stale (73 of 86 entries match nothing in the latest scan).
- `HERALD_CONSEQUENCE_GOVERNANCE_RESEARCH.md`: research on consequence-aware governance. Its recommendation is not to integrate it.
- Key modules: `herald/gate.py` (confidence gate and decision MAC), `herald/handoff.py` (export and signatures), `herald/cns_connector.py` (optional CNS bridge), `herald/source.py` (source gate), `herald/lineage.py` (claim-to-source binding).

## 8. Install and minimal use

HERALD is not published to PyPI. Install from a clone (Python 3.11 or later, `cryptography` 42 or later):

```bash
git clone https://github.com/wking53214/HERALD.git && cd HERALD
pip install .
```

The example below reads one source and produces a version 4 export (Ed25519 with identity block, the default form, checkable by any process that pins the public key) and, asked for by name, a version 2 export (an HMAC under a process-local key, checkable only in the process that made it). Both admit the claims, because the source is passed to the strict gate that `handoff.read()` uses by default.

```python
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from herald import handoff
from herald.source import SourceDocument, STANDING_RECORD

doc = SourceDocument(
    source_id="loan-1",
    text="The borrower paid $1,250.00 on 2026-03-14.",
    medium="document",
    standing=STANDING_RECORD,
)

key = Ed25519PrivateKey.generate()                  # in practice, an operator-held key file
v4 = handoff.read(doc, export_signing_key=key, audience="TIE")   # version 4: Ed25519, cross-process, addressed to TIE
v2 = handoff.read(doc, in_process_export=True)      # version 2: HMAC, this process only, asked for by name
```

In production, load the signing key from the operator's PKCS#8 PEM file (see `docs/KEY_MANAGEMENT.md`) and give the receiver only the public key. The example generates a key in memory only to keep it short.

## 9. Develop and test

From a clone, in a fresh virtual environment (Python 3.11 or later):

```bash
pip install ".[dev]"
python -m pytest Tests
```

Add the CNS extra and set `HERALD_REQUIRE_CNS=1` to run the connector tests too (`pip install ".[dev,cns]"`). Checked 2026-12-09 at `925ca1a`, Python 3.13, `.[dev]` only: 512 passed in about 3 seconds. The with-CNS run was not repeated for this note; its last recorded result is in section 6.

## 10. Export fields and what a receiver must do

Top-level keys of `Handoff.to_dict()` by export version (checked 2026-12-09 by building one export of each kind from the example in section 8):

| Key | Version 2 | Version 3 | Version 4 | Signed |
|---|---|---|---|---|
| `document` (source id, standing, content hash, length, medium, segments, version, retrieved time) | yes | yes | yes | yes |
| `herald` (`version`, `code_hash`) | yes | yes | yes | yes |
| `admitted` (full claim records: kind, value, raw text, span, source hash, content hash, standing, confirmation fields) | yes | yes | yes | yes |
| `refused` (claim id, kind, raw text, span, confidence, verdict, reason, opacity flags) | yes | yes | yes | yes |
| `key_id` (`ed25519-` plus 16 hex characters for versions 3 and 4; a process-local label for version 2) | yes | yes | yes | yes |
| `identity` (`handoff_id`, `signed_at`, `audience`, `schema`) | no | no | yes | yes |
| `export_mac`, `export_mac_version` | yes | yes | yes | the signature itself and its version label |
| `prepared_at`, `bundles`, `summary` | yes | yes | yes | no (informational or derived) |

Checking the signature (`handoff.verify_export(payload, trusted_keys=...)` or `Handoff.from_dict(payload, trusted_keys=...)`) proves the signed fields are unchanged and were signed by a pinned key. For version 4 it also checks that the identity block is well formed. It does not check the audience, the signing time or whether the handoff ID was seen before (`herald/handoff.py`). Those duties belong to the receiver:

1. Pin the signer's public key independently of the export.
2. Refuse an export whose `identity.audience` is not the receiver's own name.
3. Decide how old `identity.signed_at` may be (it is the signer's claim, not a trusted clock).
4. Remember each `identity.handoff_id` and refuse a repeat.
5. Check `herald.version` and `herald.code_hash` against the pin the receiver recorded.

A receiver doing duties 1 to 4, continuing the example in section 8 (`payload = v4.to_dict()`, as it arrives at TIE). Checked 2026-12-10 at `897c989`, Python 3.13:

```python
from datetime import datetime, timedelta, timezone

from herald import handoff

public_key = key.public_key()                      # in practice, pinned from the signer, not taken from the export
trusted = {handoff.export_key_id(public_key): public_key}
seen_ids = set()                                   # in practice, a durable store

received = handoff.Handoff.from_dict(payload, trusted_keys=trusted)   # raises if altered or signed by another key
identity = payload["identity"]
if identity["audience"] != "TIE":
    raise ValueError("export is addressed to someone else")
signed_at = datetime.fromisoformat(identity["signed_at"])
if datetime.now(timezone.utc) - signed_at > timedelta(minutes=10):
    raise ValueError("export is older than this receiver accepts")
if identity["handoff_id"] in seen_ids:
    raise ValueError("export was already taken in")
seen_ids.add(identity["handoff_id"])
```

The ten-minute limit is only an example; each receiver sets its own.
