# Architecture

Targets GenVM v0.4 (`# v0.4.0` header, `import genlayer as gl`, `gl.contract.Contract`, `gl.vm.UserError`).

## Contract (`contracts/access_ledger.py`)

State is stored as JSON strings in `TreeMap[str, str]` maps, keyed by id:

| Map | Holds |
| --- | --- |
| `standards` | title, description, maintainer, curators, open/closed flag, every version with its requirements, rules fingerprint |
| `amendments` | each proposal, its ruling, and the version it produced (0 if none) |
| `attestations` | subject, status, per-requirement verdicts, the version and fingerprint judged against |
| `latest_by_subject` | `standardId:subject` to the newest attestation id (empty once retired) |
| `subject_owner` | `standardId:subject` to the account that claimed it (empty once retired) |
| `proposal_counts` | `standardId:account` to amendment proposals used |
| `subject_counts` | `standardId:account` to registry subjects held |
| `active_subjects` | `standardId` to active registry entries |

Writes
- `create_standard(title, description, requirements_json)`
- `propose_amendment(standard_id, action, req_id, new_text, reason, evidence_url)`
- `submit_attestation(standard_id, subject, evidence_json)`
- Curation: `add_curator`, `remove_curator`, `set_amendments_open`, `retire_subject`, `revert_to_version`

Views return JSON strings: `get_counts`, `get_standard`, `get_account_status`, `list_standards`, `list_amendments`, `list_attestations`.

### Shared-slot protections
Authorization, quotas and slot reservation live in the contract, so a modified frontend cannot get around them. Outside accounts get 3 amendment proposals per standard and cannot take the last 2 requirement slots. A subject in the registry belongs to the account that first attested it; only that account can replace it, and only a maintainer or curator can retire it. `revert_to_version` lets the maintainer restore an earlier version's requirements as a new version, which clears unwanted additions without erasing history. Prompts mark page text and proposal text as untrusted data. The attestation prompt rules a page UNCLEAR when it belongs to a different site, only promises to publish something later, or makes general claims with no specifics; the amendment prompt rejects requirements about colour contrast, keyboard behavior or other live behavior that page text cannot show.

### Judging
Both judged writes run one non-deterministic block under `gl.eq_principle.prompt_comparative`. Validators must agree on the ruling or each requirement's verdict; wording of the reasons may differ. Anything outside the allowed values becomes UNCLEAR, and an UNCLEAR amendment changes nothing.

### Versioning
- Requirement ids (`r1`, `r2`, ...) never get reused, so history stays readable.
- Each version stores a SHA-256 fingerprint of its requirements. An attestation copies the fingerprint of the version it was judged under.
- An attestation is "current" when its version equals the standard's current version.

### Limits
12 requirements per version, 50 versions per standard, 24 active registry entries per standard, 3 curators, 400 characters per requirement, 3,500 characters read per evidence page.

## Site (`src/`)

Vite + React. `lib/chain.ts` holds the wallet connection and all contract calls: the chain definition is looked up by chain id, reads need no wallet, and every write estimates its fee, submits with it, waits for the decision and checks the call succeeded. `lib/helpers.ts` holds the pure logic that is unit tested, including the registry search and filters. The interface is a dark theme with a valley hero, a ranked recent list and a filterable registry table.
