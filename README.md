# AccessLedger

Web accessibility standards that can be amended. A website or app attests to a standard with one public page per criterion (an accessibility statement, a policy, a conformance report), anyone can propose a change as guidance moves, validators rule on it, and an accepted change becomes the next version. Every attestation is stamped with the version it passed, so the registry always shows which sites are current and which are out of date.

What validators can and cannot judge: they read the text of each linked page, so requirements must be things a page can state (a published accessibility statement, policy or conformance report). They rule on what the page says, not on how the site actually behaves: colour contrast, keyboard navigation and screen-reader behavior cannot be checked this way. A page that belongs to a different site, a promise to publish later, or general claims with no specifics are ruled UNCLEAR.

Built for GenLayer Studio Next (chain 61997) in the GenVM v0.4 contract style, with fee-aware transactions for genlayer-js 2.x.

## How it works

1. **Create a standard** with up to 12 requirements (version 1), or start from one of three templates: an accessibility statement baseline, an accessible content policy, or an accessibility conformance report. You become its maintainer.
2. **Submit evidence** for a website or app: one public web page per requirement. Validators read each page and rule PASS, FAIL or UNCLEAR. The attestation records the standard's version and a fingerprint of the exact rules it was judged against.
3. **Propose an amendment** (add, rewrite or remove a requirement) with a reason and an optional supporting page. Validators rule JUSTIFIED, NOT_JUSTIFIED or UNCLEAR. Only a justified change creates a new version.
4. **Registry** shows each subject's latest attestation and whether its standard has moved on since.

Every action finishes in a single transaction and nothing is escrowed, so nothing can get stuck waiting on a timeout.

## Who can fill the shared slots

The requirement set and the registry are shared spaces, so the contract (not the website) decides who may fill them:

| Rule | Value | Enforced in |
| --- | --- | --- |
| Requirement slots per version | 12 | `_apply_change` |
| Slots only the maintainer and curators may use | the last 2 | `propose_amendment` |
| Amendment proposals per outside account, per standard | 3 (rejected ones count) | `propose_amendment` |
| Close amendments to the maintainer and curators | maintainer toggle | `set_amendments_open` |
| Curators per standard | up to 3, added by the maintainer | `add_curator`, `remove_curator` |
| Registry subjects per outside account, per standard | 3 | `submit_attestation` |
| Active registry entries per standard | 24 | `submit_attestation` |
| Replacing a registry entry | only the account that claimed the subject | `submit_attestation` |
| Freeing a registry slot | maintainer or curator retires the entry | `retire_subject` |
| Clearing unwanted requirements | maintainer restores an earlier version as a new version | `revert_to_version` |

Rewriting and removing a requirement stay open at any size, so a full set can always be replaced one slot at a time.

## Transactions and fees

`src/lib/chain.ts` follows the Studio v0.123 flow: estimate the fee for the exact call (this also simulates it, so contract rules such as quotas fail with a readable message before any fee is spent), submit with the estimated fee deposit, wait for the decision, then check that the contract call itself succeeded. Writes are sent one at a time. If a transaction id exists but its result cannot be confirmed, the site tells the person not to resubmit.

## Tests

```
python -B -m unittest tests.test_contract_logic   # 38 contract logic tests, plain Python
npm test                                          # helper tests
```

GitHub runs both on every push (`.github/workflows/ci.yml`). The contract tests stub the GenLayer module and replace the validators' AI answer with canned replies, so they check validation, versioning, access rules, quotas and the registry views. They do not check how real validators will judge a page.

`tests/test_contract_logic.py` includes a focused test that fills a standard to all 12 requirement slots, checks the 13th is refused, then frees a slot and refills it. The starter templates live in `src/lib/templates.json`; both the contract tests and the website tests check every template against the contract's limits.

## Known limits

- Evidence pages can change after judging. The attestation keeps the links and verdicts, not a copy of the page.
- `genlayer-js` is set to `>=2.0.0-0 <3` so the 2.0.0 release candidates and the final release both install. Pin it to the exact version that works for you after the first successful deploy.
- Fee estimates are made per click with `estimateTransactionFeesForWrite`, which is the development-time path. Before a public launch, generate a `fee-profile.json` as described in the GenLayer fee docs and use it instead.
