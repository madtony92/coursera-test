"""Unit tests for person identity keying."""

from __future__ import annotations

import unittest

from person_identity import (
    assign_person_ids,
    email_parts,
    email_supports_name,
    name_tokens,
    names_compatible,
)


class TokenTests(unittest.TestCase):
    def test_name_tokens_strip_accents_and_middle(self):
        self.assertEqual(name_tokens("José María López"), frozenset({"jose", "maria", "lopez"}))

    def test_email_parts(self):
        toks, domain = email_parts("John.M.Smith99@Gmail.COM")
        self.assertEqual(toks, frozenset({"john", "m", "smith"}))
        self.assertEqual(domain, "gmail.com")


class CompatibilityTests(unittest.TestCase):
    def test_subset_names(self):
        a = name_tokens("John Smith")
        b = name_tokens("John Michael Smith")
        self.assertTrue(names_compatible(a, b))

    def test_unrelated_names(self):
        a = name_tokens("John Smith")
        b = name_tokens("Ana Lopez")
        self.assertFalse(names_compatible(a, b))

    def test_email_supports_name(self):
        local, _ = email_parts("ana.maria.lopez@work.com")
        self.assertTrue(email_supports_name(local, name_tokens("Ana Lopez")))


class ClusteringTests(unittest.TestCase):
    def test_same_person_multiple_emails_and_partial_names(self):
        emails = [
            "john.smith@gmail.com",
            "j.smith@company.com",
            "john.m.smith@outlook.com",
            "ana.lopez@gmail.com",
            "ana.maria.lopez@work.com",
            "bob.jones@gmail.com",
        ]
        names = [
            "John Smith",
            "John Michael Smith",
            "John Smith",
            "Ana Lopez",
            "Ana Maria Lopez",
            "Bob Jones",
        ]
        ids = assign_person_ids(emails, names)
        # Three John rows → same id
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ids[0], ids[2])
        # Two Ana rows → same id
        self.assertEqual(ids[3], ids[4])
        # Bob distinct
        self.assertNotEqual(ids[0], ids[3])
        self.assertNotEqual(ids[0], ids[5])
        self.assertNotEqual(ids[3], ids[5])

    def test_same_email_forces_merge(self):
        emails = ["shared@example.com", "shared@example.com"]
        names = ["John Smith", "J Smith"]  # weak / partial names
        ids = assign_person_ids(emails, names)
        self.assertEqual(ids[0], ids[1])

    def test_same_name_different_people_not_merged_without_email_link(self):
        # Two unrelated John Smiths with emails that do not echo the name strongly together.
        emails = ["alpha@corp.com", "beta@other.org"]
        names = ["John Smith", "John Smith"]
        ids = assign_person_ids(emails, names)
        self.assertNotEqual(ids[0], ids[1])


if __name__ == "__main__":
    unittest.main()
