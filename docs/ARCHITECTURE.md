# HERALD architecture

HERALD reads a document with fixed text patterns (not AI) and turns it into candidate claims that stay tied to the text they came from. It decides which claims may leave, and records what it refused and why. It does not decide whether a claim is true, and it does not authorize any action.

## The flow

ALPHA and OMEGA are CNS's names for a check at the entry point and a check at the exit point. HERALD uses them for its source check and its confidence check. See `README.md` for the other terms.

1. **Source (ALPHA).** A `SourceDocument` arrives with an id, its text, and a declared standing (record, attestation, derived or unknown). The source gate checks it before any extraction.
2. **Extraction and binding.** HERALD extracts domain-agnostic claims (dates, amounts, percentages, quantities, durations, references). Each claim keeps a span into the source text, the source id, a hash of the text, and the standing.
3. **Confidence and ambiguity gate (OMEGA).** Each claim is admitted for governance, refused pending a named human, or blocked. Blocked means the integrity check failed and cannot be reversed by a human.
4. **Handoff.** Admitted and refused claims, with reasons, are packaged into a `Handoff`. The handoff carries an export signature. Nothing is executed by this step. The export step re-checks each claim's citation against the document it is given, but the export does not record whether the gate ran on the strict path.

HERALD is the first of the five repositories in the evidence spine (HERALD, TIE, Conservation_Kernel, Governance_Gateway, CCC; see `README.md` section 1). Downstream, the handoff goes to TIE, then the later steps. HERALD does not call them.

## Where the trust boundary sits

The export signature is the boundary a consumer relies on. HERALD produces three versions, listed below. A legacy version 1 (no key ID) can still be verified but is never produced.

| Version | Mechanism | Who can verify | Default |
|---|---|---|---|
| Version 2 | HMAC with a key generated inside the HERALD process | Only that process | No, only when asked for by name (`in_process_export=True`) |
| Version 3 | Ed25519 signature with an operator-held private key | Any process holding the pinned public key | No, only with `legacy_v3_export=True` (being phased out) |
| Version 4 | Version 3 plus a signed identity block: handoff ID, signing time, audience, schema | Any process holding the pinned public key | Yes, the default signed form (since 0.6.0) |

Version 2 is an integrity check inside one process. It cannot be used across a process boundary. Versions 3 and 4 are the forms a separate system can check, and they are verified against keys the consumer chooses to trust.

Decision MACs in the gate use the same process-local key as version 2. They are not a cross-process guarantee.

## Two ways to wire the gates

- **`full_chain()`** places the source gate at ALPHA and the confidence gate at OMEGA in one chain. It does not check that the claims came from the document ALPHA judged. The consumer must make that link.
- **`run_governed()`** judges the document at ALPHA, extracts only if it passes, and judges every claim at OMEGA against that same document. The lineage check always runs.

## What HERALD does not own

TIE reconstruction and coverage, admission by Conservation_Kernel or Governance_Gateway, storage in CCC, CNS composition, and UAI-1 signed messages (a message format defined in the CNS repository). Each belongs to the repository named for it.

See `README.md` for the limits of each guarantee and `docs/KEY_MANAGEMENT.md` for the signing-key lifecycle.
