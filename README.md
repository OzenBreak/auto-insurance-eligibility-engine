# Auto Insurance Eligibility Engine

A pure-Python, zero-dependency rules engine that evaluates auto insurance eligibility across multiple carriers, built to replace a manual, spreadsheet-driven process with a deterministic, auditable decision system.

> **Note on data:** the carrier rules shipped in this repo are **illustrative examples**, not the real underwriting guidelines of any specific agency. The original system evaluates 8 real carriers under a real binding guide; that content is proprietary to the agency and is not published here. The architecture, however, is unchanged — swap `reglas_carriers.py` for a real ruleset and the rest of the engine works as-is.

## Why this exists

Insurance eligibility rules are rarely simple yes/no checks. A real binding guide reads like: *"not allowed, exceptions may be made with 100% down"*, or *"SDIP up to 4, with no major violations"* — two independent conditions, not one. A CSR checking this manually, carrier by carrier, is slow and error-prone. This engine encodes that logic once, correctly, and returns a structured answer instead of a guess.

## What it does

Given a client profile (license history, driving record, coverage history, vehicle details), the engine evaluates each carrier and returns one of four states — not a binary yes/no:

| State | Meaning |
|---|---|
| `ELIGIBLE` | Client qualifies as-is |
| `ELIGIBLE_WITH_CONDITIONS` | Qualifies, but with a caveat (e.g. full payment required, no PIF discount) |
| `NOT_ELIGIBLE` | Disqualified by a known rule |
| `INDETERMINATE` | Either missing data (ask the client) or an undocumented rule (escalate to a human) |

Two flavors of "indeterminate" exist on purpose: a missing data point and an undocumented business rule require completely different next actions, so they're never collapsed into one generic "unknown."

## Architecture

```
Client description (natural language, optional)
        │
        ▼
   LLM extractor (local, Ollama) ── 7 defense layers against
        │                            hallucination/field confusion
        ▼
   Structured profile (dataclass, all fields Optional)
        │
        ▼
   Deterministic rules engine ── pure Python, no ML in the decision path
        │
        ▼
   Per-carrier result (4-state) + human-readable translation (EN/ES)
```

**Design principle:** the engine never returns free text — only codes (`NOT_ELIGIBLE`, reason=`INSUFFICIENT_EXPERIENCE`, value=3, required=6). Text generation (in any language) is a pure lookup against those codes. Adding a language means adding a dictionary column, not duplicating logic.

**Why an LLM is involved at all:** natural-language client descriptions need interpretation, but the *decision* never touches the model. The LLM extracts structured fields once per case; every subsequent rule evaluation is deterministic Python. This keeps the system auditable — you can always point to the exact rule and threshold that produced a result.

## Real bugs this caught (the part worth reading)

Automated tests catch logic errors. They don't catch **domain errors** — code that runs correctly but encodes the wrong business rule. Two examples found during development:

- **A rating-scale confusion that would have rejected the best possible driver.** The source data used a "Rating" column where `99`/`98` mean *zero incidents in 6/5 years* (a discount code), while `0–45` are literal penalty points. Treating `99` as a numeric score under a rule like `sdip <= 4` would reject the single best-qualified applicant possible — silently, with no error thrown.
- **A vehicle exclusion list that existed in code but was never checked.** One carrier accepts a vehicle brand broadly but excludes one specific model. The exclusion list was present in the codebase; the evaluation function simply never consulted it. A six-figure vehicle passed as eligible until a targeted test case caught it.

Both were found by adversarial test cases built specifically at rule boundaries (just-inside / just-outside every threshold), not by the unit tests passing — the unit tests passed the whole time.

## Stack

- **Language:** Python 3.x, standard library only — no external runtime dependencies
- **Local LLM:** Ollama (extraction only, never for decisions)
- **Testing:** custom assertion suite (250+ checks) covering standard cases and boundary conditions for every rule
- **Interfaces:** CLI and a lightweight `http.server`-based browser UI (no framework, no external server required)
- **Verification:** ruff, mypy, bandit, pip-audit run before every change

## What's honestly missing for production use

- No audit trail (who decided what, when, under which rule version)
- Rules live in Python/JSON, not in a business-user-editable layer without a code change
- No "last reviewed" date per carrier rule

None of these block using the engine as designed — they're the gap between "working tool" and "enterprise system," and are listed here rather than glossed over.

## Running it

```bash
python3 web.py     # browser UI, binds to 127.0.0.1 only
python3 consultar.py  # guided CLI
./verificar.sh      # full verification suite (ruff + mypy + bandit + pip-audit + tests)
```

## License

MIT. The example carrier rules in this repo are fictional and provided for demonstration only.
