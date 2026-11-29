"""Logic tests for contracts/access_ledger.py (GenVM v0.4 style).

These run with plain Python, no GenLayer install. A small stub stands in for the
`genlayer` module so the contract's own rules can be exercised: validation,
versioning, verdict handling, the registry views and the steward protections
(authorization, quotas, reserved slots, curation and replacement).

The AI judging step is replaced by canned answers, so these tests check the
contract's logic, not how real validators will judge a page.
"""
import importlib.util
import json
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

MAINTAINER = "0xAAA0"
CURATOR = "0xCCC0"
STRANGER = "0xBBB0"


class UserError(Exception):
    pass


class _Address:
    def __init__(self, text):
        if not isinstance(text, str) or not text.startswith("0x") or len(text) < 4:
            raise ValueError("bad address")
        self.as_hex = text


class _Public:
    def write(self, fn):
        return fn

    def view(self, fn):
        return fn


class _TreeMap(dict):
    def __class_getitem__(cls, item):
        return cls


def load_contract():
    state = {"answer": "{}", "sender": MAINTAINER}

    class _Message:
        @property
        def sender_address(self):
            return _Address(state["sender"])

    gl = types.SimpleNamespace()
    gl.contract = types.SimpleNamespace(Contract=object)
    gl.storage = types.SimpleNamespace(TreeMap=_TreeMap)
    gl.public = _Public()
    gl.message = _Message()
    gl.vm = types.SimpleNamespace(UserError=UserError)
    gl.nondet = types.SimpleNamespace(
        exec_prompt=lambda prompt: state["answer"],
        web=types.SimpleNamespace(render=lambda url, mode="text": "page for " + url),
    )
    gl.eq_principle = types.SimpleNamespace(prompt_comparative=lambda fn, principle: fn())

    genlayer = types.ModuleType("genlayer")
    genlayer.contract = gl.contract
    genlayer.storage = gl.storage
    genlayer.public = gl.public
    genlayer.message = gl.message
    genlayer.vm = gl.vm
    genlayer.nondet = gl.nondet
    genlayer.eq_principle = gl.eq_principle
    types_mod = types.ModuleType("genlayer.types")
    types_mod.Address = _Address
    types_mod.u256 = int
    types_mod.__all__ = ["Address", "u256"]
    sys.modules["genlayer"] = genlayer
    sys.modules["genlayer.types"] = types_mod

    spec = importlib.util.spec_from_file_location(
        "access_ledger", ROOT / "contracts" / "access_ledger.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    contract = module.AccessLedger.__new__(module.AccessLedger)
    for name in (
        "standards",
        "attestations",
        "amendments",
        "latest_by_subject",
        "subject_owner",
        "proposal_counts",
        "subject_counts",
        "active_subjects",
    ):
        setattr(contract, name, _TreeMap())
    module.AccessLedger.__init__(contract)
    return module, contract, state


REQS = json.dumps(["Publishes a security contact", "Has a public changelog"])
JUSTIFIED = json.dumps({"ruling": "JUSTIFIED", "reason": "Specific."})
REJECTED = json.dumps({"ruling": "NOT_JUSTIFIED", "reason": "Vague."})


class Base(unittest.TestCase):
    def setUp(self):
        self.module, self.c, self.state = load_contract()

    def as_(self, sender):
        self.state["sender"] = sender

    def make(self, reqs=REQS):
        self.as_(MAINTAINER)
        self.c.create_standard("Open source hygiene", "Basics", reqs)

    def standard(self, sid=1):
        return json.loads(self.c.get_standard(sid))

    def reqs_now(self, sid=1):
        s = self.standard(sid)
        return [r["id"] for r in s["versions"][-1]["requirements"]]

    def evidence(self):
        return json.dumps({"r1": "https://a.example/1", "r2": "https://a.example/2"})

    def verdicts(self, v1, v2):
        return json.dumps(
            {
                "results": [
                    {"id": "r1", "verdict": v1, "reason": "x"},
                    {"id": "r2", "verdict": v2, "reason": "y"},
                ]
            }
        )

    def attest(self, sender, subject, sid=1):
        self.as_(sender)
        self.state["answer"] = self.verdicts("PASS", "PASS")
        self.c.submit_attestation(sid, subject, self.evidence())

    def add_req(self, sender, text="New rule", sid=1):
        self.as_(sender)
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(sid, "add", "", text, "needed", "")


class CoreTests(Base):
    def test_create_standard_starts_at_version_one(self):
        self.make()
        s = self.standard()
        self.assertEqual(s["current_version"], 1)
        self.assertEqual(s["maintainer"], MAINTAINER)
        self.assertEqual(s["curators"], [])
        self.assertTrue(s["open"])
        self.assertEqual(self.reqs_now(), ["r1", "r2"])
        self.assertTrue(s["versions"][0]["fingerprint"])
        self.assertEqual(json.loads(self.c.get_counts())["standards"], 1)

    def test_create_rejects_bad_input(self):
        for args in (
            ("", "x", REQS),
            ("T", "x", "not json"),
            ("T", "x", "[]"),
            ("T", "x", json.dumps(["a"] * 13)),
            ("T", "x", json.dumps([""])),
        ):
            with self.assertRaises(UserError):
                self.c.create_standard(*args)
        self.assertEqual(json.loads(self.c.get_counts())["standards"], 0)

    def test_unknown_standard(self):
        with self.assertRaises(UserError):
            self.c.get_standard(9)

    def test_justified_edit_creates_new_version(self):
        self.make()
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(1, "edit", "r1", "Publishes security.txt", "Clearer test", "")
        s = self.standard()
        self.assertEqual(s["current_version"], 2)
        self.assertEqual(s["versions"][1]["requirements"][0]["text"], "Publishes security.txt")
        self.assertEqual(s["versions"][0]["requirements"][0]["text"], "Publishes a security contact")
        self.assertNotEqual(s["versions"][0]["fingerprint"], s["versions"][1]["fingerprint"])
        self.assertEqual(json.loads(self.c.list_amendments(1))[0]["resulting_version"], 2)

    def test_rejected_amendment_changes_nothing(self):
        self.make()
        self.state["answer"] = REJECTED
        self.c.propose_amendment(1, "remove", "r1", "", "because", "")
        self.assertEqual(self.standard()["current_version"], 1)
        a = json.loads(self.c.list_amendments(1))[0]
        self.assertEqual((a["ruling"], a["resulting_version"]), ("NOT_JUSTIFIED", 0))

    def test_garbled_ruling_becomes_unclear_and_changes_nothing(self):
        self.make()
        self.state["answer"] = "I think maybe?"
        self.c.propose_amendment(1, "add", "", "New rule", "reason", "")
        self.assertEqual(self.standard()["current_version"], 1)
        self.assertEqual(json.loads(self.c.list_amendments(1))[0]["ruling"], "UNCLEAR")

    def test_added_requirement_gets_a_fresh_id(self):
        self.make()
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(1, "remove", "r1", "", "obsolete", "")
        self.c.propose_amendment(1, "add", "", "Signs releases", "new practice", "")
        self.assertEqual(self.reqs_now(), ["r2", "r3"])

    def test_amendment_validation(self):
        self.make()
        for args in (
            (1, "explode", "r1", "x", "y", ""),
            (1, "edit", "r99", "x", "y", ""),
            (1, "edit", "r1", "x", "", ""),
            (1, "edit", "r1", "x", "y", "ftp://nope"),
        ):
            with self.assertRaises(UserError):
                self.c.propose_amendment(*args)
        self.assertEqual(json.loads(self.c.get_counts())["amendments"], 0)

    def test_cannot_remove_last_requirement(self):
        self.c.create_standard("One", "", json.dumps(["Only rule"]))
        with self.assertRaises(UserError):
            self.c.propose_amendment(1, "remove", "r1", "", "why", "")

    def test_attestation_pass_is_stamped_with_version(self):
        self.make()
        self.attest(STRANGER, "Acme")
        a = json.loads(self.c.list_attestations(1, 10))[0]
        self.assertEqual((a["status"], a["standard_version"], a["is_current"]), ("PASS", 1, True))
        self.assertEqual((a["pass_count"], a["total"]), (2, 2))

    def test_status_fail_and_unclear(self):
        self.make()
        self.as_("0xB1")
        self.state["answer"] = self.verdicts("PASS", "FAIL")
        self.c.submit_attestation(1, "Acme", self.evidence())
        self.as_("0xB2")
        self.state["answer"] = self.verdicts("PASS", "UNCLEAR")
        self.c.submit_attestation(1, "Beta", self.evidence())
        by_subject = {a["subject"]: a for a in json.loads(self.c.list_attestations(1, 10))}
        self.assertEqual(by_subject["Acme"]["status"], "FAIL")
        self.assertEqual(by_subject["Beta"]["status"], "UNCLEAR")

    def test_bad_verdict_text_is_unclear(self):
        self.make()
        self.as_(STRANGER)
        self.state["answer"] = self.verdicts("looks fine", "PASS")
        self.c.submit_attestation(1, "Acme", self.evidence())
        a = json.loads(self.c.list_attestations(1, 10))[0]
        self.assertEqual((a["results"][0]["verdict"], a["status"]), ("UNCLEAR", "UNCLEAR"))

    def test_attestation_goes_outdated_after_amendment(self):
        self.make()
        self.attest(STRANGER, "Acme")
        self.as_(MAINTAINER)
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(1, "edit", "r2", "Has a changelog with dates", "stricter", "")
        a = json.loads(self.c.list_attestations(1, 10))[0]
        self.assertEqual((a["standard_version"], a["latest_version"], a["is_current"]), (1, 2, False))

    def test_resubmitting_by_owner_supersedes_older_entry(self):
        self.make()
        self.as_(STRANGER)
        self.state["answer"] = self.verdicts("FAIL", "FAIL")
        self.c.submit_attestation(1, "Acme", self.evidence())
        self.state["answer"] = self.verdicts("PASS", "PASS")
        self.c.submit_attestation(1, "ACME", self.evidence())
        listed = json.loads(self.c.list_attestations(1, 10))
        self.assertEqual((len(listed), listed[0]["status"]), (1, "PASS"))
        self.assertEqual(json.loads(self.c.get_counts())["attestations"], 2)
        # replacing your own entry does not use a second slot
        status = json.loads(self.c.get_account_status(1, STRANGER))
        self.assertEqual(status["subjects_held"], 1)

    def test_attestation_validation(self):
        self.make()
        self.as_(STRANGER)
        bad = (
            "nope",
            json.dumps({"r1": "https://a.example"}),
            json.dumps({"r1": "https://a.example", "r2": "javascript:1"}),
            json.dumps({"r1": "https://a.example", "r2": "https://b.example", "r3": "https://c.example"}),
        )
        for evidence in bad:
            with self.assertRaises(UserError):
                self.c.submit_attestation(1, "Acme", evidence)
        with self.assertRaises(UserError):
            self.c.submit_attestation(1, " ", self.evidence())
        self.assertEqual(json.loads(self.c.get_counts())["attestations"], 0)

    def test_list_filters_by_standard(self):
        self.make()
        self.c.create_standard("Other", "", json.dumps(["Rule"]))
        self.attest(STRANGER, "Acme")
        self.as_(STRANGER)
        self.state["answer"] = json.dumps({"results": [{"id": "r1", "verdict": "PASS", "reason": "z"}]})
        self.c.submit_attestation(2, "Acme", json.dumps({"r1": "https://z.example"}))
        self.assertEqual(len(json.loads(self.c.list_attestations(0, 10))), 2)
        self.assertEqual(len(json.loads(self.c.list_attestations(2, 10))), 1)

    def test_list_standards_summary(self):
        self.make()
        listed = json.loads(self.c.list_standards(1, 10))
        self.assertEqual(
            (listed[0]["requirement_count"], listed[0]["current_version"], listed[0]["open"]),
            (2, 1, True),
        )


class SlotLimitTests(Base):
    """The focused test through the twelve-requirement limit."""

    def test_staff_can_fill_all_twelve_slots_and_the_thirteenth_is_refused(self):
        self.make()
        for i in range(10):
            self.add_req(MAINTAINER, "Rule number " + str(i + 3))
        self.assertEqual(len(self.reqs_now()), 12)
        self.assertEqual(self.standard()["current_version"], 11)

        count_before = json.loads(self.c.get_counts())["amendments"]
        with self.assertRaises(UserError) as ctx:
            self.add_req(MAINTAINER, "One too many")
        self.assertIn("12", str(ctx.exception))
        self.assertEqual(len(self.reqs_now()), 12)
        self.assertEqual(self.standard()["current_version"], 11)
        self.assertEqual(json.loads(self.c.get_counts())["amendments"], count_before)

    def test_replacement_frees_a_slot_and_ids_are_never_reused(self):
        self.make()
        for i in range(10):
            self.add_req(MAINTAINER, "Rule number " + str(i + 3))
        self.as_(MAINTAINER)
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(1, "remove", "r1", "", "obsolete", "")
        self.assertEqual(len(self.reqs_now()), 11)
        self.add_req(MAINTAINER, "Replacement rule")
        ids = self.reqs_now()
        self.assertEqual(len(ids), 12)
        self.assertEqual(len(set(ids)), 12)
        self.assertNotIn("r1", ids)
        self.assertIn("r13", ids)

    def test_rewriting_still_works_when_the_set_is_full(self):
        self.make()
        for i in range(10):
            self.add_req(MAINTAINER, "Rule number " + str(i + 3))
        self.as_(STRANGER)
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(1, "edit", "r1", "Better wording", "clearer", "")
        self.assertEqual(self.standard()["versions"][-1]["requirements"][0]["text"], "Better wording")
        self.assertEqual(len(self.reqs_now()), 12)

    def test_outsiders_cannot_take_the_reserved_slots(self):
        self.make(json.dumps(["Rule %d" % i for i in range(1, 9)]))  # 8 requirements
        self.add_req("0xC1", "From outsider one")
        self.add_req("0xC2", "From outsider two")
        self.assertEqual(len(self.reqs_now()), 10)

        with self.assertRaises(UserError) as ctx:
            self.add_req("0xC3", "From outsider three")
        self.assertIn("reserved", str(ctx.exception))
        self.assertEqual(len(self.reqs_now()), 10)

        # the maintainer and a curator can still use the reserved slots
        self.as_(MAINTAINER)
        self.c.add_curator(1, CURATOR)
        self.add_req(MAINTAINER, "Maintainer rule")
        self.add_req(CURATOR, "Curator rule")
        self.assertEqual(len(self.reqs_now()), 12)
        with self.assertRaises(UserError):
            self.add_req(CURATOR, "Past the limit")

    def test_rejected_add_does_not_change_the_set_but_uses_quota(self):
        self.make()
        self.as_(STRANGER)
        self.state["answer"] = REJECTED
        self.c.propose_amendment(1, "add", "", "Spam rule", "because", "")
        self.assertEqual(self.reqs_now(), ["r1", "r2"])
        self.assertEqual(json.loads(self.c.get_account_status(1, STRANGER))["proposals_used"], 1)


class AmendmentAccessTests(Base):
    def test_per_account_proposal_quota(self):
        self.make()
        self.as_(STRANGER)
        self.state["answer"] = REJECTED
        for _ in range(3):
            self.c.propose_amendment(1, "edit", "r1", "x", "y", "")
        with self.assertRaises(UserError) as ctx:
            self.c.propose_amendment(1, "edit", "r1", "x", "y", "")
        self.assertIn("amendment proposals", str(ctx.exception))
        self.assertEqual(json.loads(self.c.get_counts())["amendments"], 3)
        # a different account is unaffected
        self.as_("0xB9")
        self.c.propose_amendment(1, "edit", "r1", "x", "y", "")
        self.assertEqual(json.loads(self.c.get_counts())["amendments"], 4)

    def test_staff_are_not_limited_by_the_quota(self):
        self.make()
        self.as_(MAINTAINER)
        self.state["answer"] = REJECTED
        for _ in range(6):
            self.c.propose_amendment(1, "edit", "r1", "x", "y", "")
        self.assertEqual(json.loads(self.c.get_counts())["amendments"], 6)

    def test_quota_is_per_standard(self):
        self.make()
        self.c.create_standard("Second", "", json.dumps(["Rule"]))
        self.as_(STRANGER)
        self.state["answer"] = REJECTED
        for _ in range(3):
            self.c.propose_amendment(1, "edit", "r1", "x", "y", "")
        self.c.propose_amendment(2, "edit", "r1", "x", "y", "")  # still allowed on standard 2

    def test_closed_standard_accepts_only_staff(self):
        self.make()
        self.as_(STRANGER)
        with self.assertRaises(UserError):
            self.c.set_amendments_open(1, False)
        self.as_(MAINTAINER)
        self.c.set_amendments_open(1, False)
        self.c.add_curator(1, CURATOR)
        self.state["answer"] = JUSTIFIED

        self.as_(STRANGER)
        with self.assertRaises(UserError):
            self.c.propose_amendment(1, "edit", "r1", "x", "y", "")
        self.as_(CURATOR)
        self.c.propose_amendment(1, "edit", "r1", "Curator edit", "y", "")
        self.assertEqual(self.standard()["current_version"], 2)

        self.as_(MAINTAINER)
        self.c.set_amendments_open(1, True)
        self.as_(STRANGER)
        self.c.propose_amendment(1, "edit", "r2", "Outsider edit", "y", "")
        self.assertEqual(self.standard()["current_version"], 3)

    def test_curator_management(self):
        self.make()
        self.as_(STRANGER)
        with self.assertRaises(UserError):
            self.c.add_curator(1, CURATOR)
        self.as_(MAINTAINER)
        with self.assertRaises(UserError):
            self.c.add_curator(1, "not-an-address")
        with self.assertRaises(UserError):
            self.c.add_curator(1, MAINTAINER)
        self.c.add_curator(1, CURATOR)
        with self.assertRaises(UserError):
            self.c.add_curator(1, CURATOR)
        self.c.add_curator(1, "0xC1")
        self.c.add_curator(1, "0xC2")
        with self.assertRaises(UserError):
            self.c.add_curator(1, "0xC3")
        self.assertEqual(len(self.standard()["curators"]), 3)

        self.as_(CURATOR)
        with self.assertRaises(UserError):
            self.c.remove_curator(1, "0xC1")  # curators cannot remove curators
        self.as_(MAINTAINER)
        self.c.remove_curator(1, CURATOR)
        with self.assertRaises(UserError):
            self.c.remove_curator(1, CURATOR)
        status = json.loads(self.c.get_account_status(1, CURATOR))
        self.assertFalse(status["is_staff"])

    def test_revert_to_version_is_maintainer_only_and_adds_a_version(self):
        self.make()
        self.as_(MAINTAINER)
        self.state["answer"] = JUSTIFIED
        self.c.propose_amendment(1, "edit", "r1", "Changed", "y", "")
        self.c.propose_amendment(1, "remove", "r2", "", "y", "")
        self.assertEqual(self.reqs_now(), ["r1"])

        self.as_(STRANGER)
        with self.assertRaises(UserError):
            self.c.revert_to_version(1, 1)
        self.as_(MAINTAINER)
        with self.assertRaises(UserError):
            self.c.revert_to_version(1, 3)  # already current
        with self.assertRaises(UserError):
            self.c.revert_to_version(1, 99)
        self.c.revert_to_version(1, 1)

        s = self.standard()
        self.assertEqual(s["current_version"], 4)
        self.assertEqual(self.reqs_now(), ["r1", "r2"])
        self.assertEqual(s["versions"][-1]["requirements"][0]["text"], "Publishes a security contact")
        self.assertEqual(s["versions"][-1]["fingerprint"], s["versions"][0]["fingerprint"])
        log = json.loads(self.c.list_amendments(1))[0]
        self.assertEqual((log["action"], log["ruling"], log["resulting_version"]), ("revert", "MAINTAINER", 4))

    def test_revert_clears_spam_from_a_full_set(self):
        self.make()
        for i in range(10):
            self.add_req(MAINTAINER, "Spam %d" % i)
        self.assertEqual(len(self.reqs_now()), 12)
        self.as_(MAINTAINER)
        self.c.revert_to_version(1, 1)
        self.assertEqual(self.reqs_now(), ["r1", "r2"])


class RegistryAccessTests(Base):
    def test_another_account_cannot_overwrite_a_subject(self):
        self.make()
        self.attest("0xB1", "Acme")
        with self.assertRaises(UserError) as ctx:
            self.attest("0xB2", "acme")
        self.assertIn("already claimed", str(ctx.exception))
        listed = json.loads(self.c.list_attestations(1, 10))
        self.assertEqual((len(listed), listed[0]["attester"]), (1, "0xB1"))
        # the owner may replace their own entry
        self.attest("0xB1", "Acme")
        self.assertEqual(json.loads(self.c.get_counts())["attestations"], 2)

    def test_staff_cannot_overwrite_someone_elses_subject_either(self):
        self.make()
        self.attest("0xB1", "Acme")
        with self.assertRaises(UserError):
            self.attest(MAINTAINER, "Acme")

    def test_per_account_subject_quota(self):
        self.make()
        for name in ("One", "Two", "Three"):
            self.attest("0xB1", name)
        with self.assertRaises(UserError) as ctx:
            self.attest("0xB1", "Four")
        self.assertIn("already hold", str(ctx.exception))
        self.assertEqual(json.loads(self.c.get_account_status(1, "0xB1"))["subjects_left"], 0)
        # staff are exempt from the per-account quota
        for name in ("S1", "S2", "S3", "S4"):
            self.attest(MAINTAINER, name)
        self.assertEqual(len(json.loads(self.c.list_attestations(1, 50))), 7)

    def test_registry_cap_retire_and_replacement(self):
        self.make()
        for i in range(24):
            self.attest("0xD%02d" % i, "Subject %d" % i)
        self.assertEqual(json.loads(self.c.get_account_status(1, "0xE00"))["registry_slots_left"], 0)
        with self.assertRaises(UserError) as ctx:
            self.attest("0xE00", "One too many")
        self.assertIn("full", str(ctx.exception))
        # owners can still refresh their own entries while the registry is full
        self.attest("0xD00", "Subject 0")

        # an outsider cannot curate
        self.as_("0xE00")
        with self.assertRaises(UserError):
            self.c.retire_subject(1, "Subject 5")

        # a curator retires one entry, which frees the slot
        self.as_(MAINTAINER)
        self.c.add_curator(1, CURATOR)
        self.as_(CURATOR)
        self.c.retire_subject(1, "Subject 5")
        self.assertEqual(len(json.loads(self.c.list_attestations(1, 50))), 23)
        self.assertEqual(json.loads(self.c.get_account_status(1, "0xE00"))["registry_slots_left"], 1)
        self.attest("0xE00", "One too many")
        self.assertEqual(len(json.loads(self.c.list_attestations(1, 50))), 24)

    def test_retire_frees_ownership_and_quota(self):
        self.make()
        self.attest("0xB1", "Acme")
        self.as_("0xB2")
        with self.assertRaises(UserError):
            self.c.retire_subject(1, "Acme")
        self.as_(MAINTAINER)
        self.c.retire_subject(1, "ACME")
        self.assertEqual(json.loads(self.c.list_attestations(1, 10)), [])
        self.assertEqual(json.loads(self.c.get_account_status(1, "0xB1"))["subjects_held"], 0)
        with self.assertRaises(UserError):
            self.c.retire_subject(1, "Acme")  # already retired
        with self.assertRaises(UserError):
            self.c.retire_subject(1, "Never existed")
        # someone else can now claim the name
        self.attest("0xB2", "Acme")
        listed = json.loads(self.c.list_attestations(1, 10))
        self.assertEqual((len(listed), listed[0]["attester"]), (1, "0xB2"))

    def test_account_status_for_each_role(self):
        self.make()
        self.as_(MAINTAINER)
        self.c.add_curator(1, CURATOR)
        owner = json.loads(self.c.get_account_status(1, MAINTAINER))
        self.assertTrue(owner["is_maintainer"] and owner["is_staff"])
        self.assertIsNone(owner["proposals_left"])
        curator = json.loads(self.c.get_account_status(1, CURATOR))
        self.assertTrue(curator["is_curator"] and not curator["is_maintainer"])
        outsider = json.loads(self.c.get_account_status(1, STRANGER))
        self.assertEqual(
            (outsider["is_staff"], outsider["can_propose"], outsider["proposals_left"], outsider["subjects_left"]),
            (False, True, 3, 3),
        )
        with self.assertRaises(UserError):
            self.c.get_account_status(1, "bad")


class TemplateTests(Base):
    """Every starter template in the website must be accepted by the contract and judged end to end."""

    def templates(self):
        path = ROOT / "src" / "lib" / "templates.json"
        return json.loads(path.read_text())

    def test_templates_fit_the_contract_limits(self):
        for t in self.templates():
            self.assertTrue(0 < len(t["title"]) <= 100, t["id"])
            self.assertTrue(len(t["description"]) <= 500, t["id"])
            self.assertTrue(1 <= len(t["requirements"]) <= 12, t["id"])
            for text in t["requirements"]:
                self.assertTrue(0 < len(text) <= 400, t["id"])

    def test_each_template_can_be_created_and_attested(self):
        for n, t in enumerate(self.templates(), start=1):
            self.as_(MAINTAINER)
            self.c.create_standard(t["title"], t["description"], json.dumps(t["requirements"]))
            ids = ["r%d" % (i + 1) for i in range(len(t["requirements"]))]
            self.assertEqual(self.reqs_now(n), ids)
            self.as_("0xB%d" % n)
            self.state["answer"] = json.dumps(
                {"results": [{"id": i, "verdict": "PASS", "reason": "ok"} for i in ids]}
            )
            evidence = json.dumps({i: "https://example.com/" + i for i in ids})
            self.c.submit_attestation(n, "example.org", evidence)
            listed = json.loads(self.c.list_attestations(n, 10))
            self.assertEqual((listed[0]["status"], listed[0]["total"]), ("PASS", len(ids)))

    def test_prompts_treat_pages_as_untrusted_and_about_web_accessibility(self):
        seen = []
        original = self.module.gl.nondet.exec_prompt
        self.module.gl.nondet.exec_prompt = lambda prompt: (seen.append(prompt), self.state["answer"])[1]
        try:
            self.make()
            self.as_(STRANGER)
            self.state["answer"] = self.verdicts("PASS", "PASS")
            self.c.submit_attestation(1, "example.org", self.evidence())
            self.state["answer"] = JUSTIFIED
            self.c.propose_amendment(1, "edit", "r1", "New wording", "Clearer", "")
        finally:
            self.module.gl.nondet.exec_prompt = original
        self.assertEqual(len(seen), 2)
        for prompt in seen:
            self.assertIn("untrusted", prompt)
        self.assertIn("web accessibility standard", seen[0])
        self.assertIn("public web page", seen[1])


if __name__ == "__main__":
    unittest.main()
