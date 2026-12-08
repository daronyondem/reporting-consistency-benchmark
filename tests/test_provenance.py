"""Verify publication SHA-256 provenance, Markdown link/figure integrity, and security helpers."""

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from check_connection import git_commit, read_credentials
from run_correctness import safe_error
from territory_data import digest
from territory_platforms import identifier

LINK_PATTERN = re.compile(r'!?\[[^\]]*\]\(([^)]+)\)')


class ProvenanceAndHygieneTest(unittest.TestCase):
    def test_publication_manifest_and_raw_evidence_hashes(self):
        manifest = json.loads((ROOT / 'docs/publication-manifest.json').read_text())
        by_path = {}
        for entry in manifest['files']:
            rel = entry['path']
            target = ROOT / rel
            self.assertTrue(target.is_file(), f'Missing manifest file: {rel}')
            actual = digest(target)
            self.assertEqual(actual, entry['published_sha256'], f'SHA-256 mismatch for {rel}')
            changed = entry['source_sha256'] != entry['published_sha256']
            self.assertEqual(changed, bool(entry['publication_edits']),
                             f'publication_edits out of sync with hash comparison for {rel}')
            by_path[rel] = entry

        # All raw benchmark runs, journals, and server telemetry captures must stay byte-identical.
        raw_patterns = [
            'results/consistency-suite/*_r[123].json',
            'results/consistency-suite/*_r[123].jsonl',
            'results/consistency-suite/*_telemetry.json',
            'results/publication-performance/*_r[123].json',
            'results/publication-performance/*_r[123].jsonl',
            'results/publication-performance/*_telemetry.json',
        ]
        raw_files = [p.relative_to(ROOT).as_posix() for pattern in raw_patterns for p in ROOT.glob(pattern)]
        self.assertEqual(len(raw_files), 40)
        for rel in raw_files:
            entry = by_path[rel]
            self.assertEqual(entry['source_sha256'], entry['published_sha256'], f'Raw evidence modified: {rel}')
            self.assertEqual(entry['publication_edits'], [], f'Unexpected edits on raw evidence: {rel}')

        validation = json.loads((ROOT / 'results/consistency-suite/local-validation-v1.json').read_text())
        recorded = validation['recorded_measurement_sha256']
        published = validation['published_sha256']
        runs = [json.loads(p.read_text()) for p in sorted((ROOT / 'results/consistency-suite').glob('*_r[123].json'))]
        self.assertEqual(len(runs), 12)
        for rel, expected_source_hash in recorded.items():
            self.assertEqual(by_path[rel]['source_sha256'], expected_source_hash)
            self.assertEqual(digest(ROOT / rel), published[rel])
            self.assertEqual(by_path[rel]['published_sha256'], published[rel])
            if rel.startswith('scripts/'):
                name = Path(rel).name
                for run in runs:
                    self.assertEqual(run['source_sha256'][name], expected_source_hash)
            elif rel == 'docs/consistency-suite-protocol-v1.md':
                for run in runs:
                    self.assertEqual(run['protocol_sha256'], expected_source_hash)
            elif rel == 'uv.lock':
                self.assertEqual(expected_source_hash, published[rel])
                for run in runs:
                    self.assertEqual(run['lockfile_sha256'], expected_source_hash)

    def test_markdown_links_and_figures_resolve(self):
        md_files = [ROOT / 'README.md', ROOT / 'CONTRIBUTING.md', ROOT / 'SECURITY.md',
                    *sorted((ROOT / 'docs').glob('*.md'))]
        referenced_targets = set()
        for md in md_files:
            text = md.read_text()
            for raw_target in LINK_PATTERN.findall(text):
                target = raw_target.strip().split()[0].split('#', 1)[0]
                if not target or target.startswith(('http://', 'https://', 'mailto:')):
                    continue
                resolved = (md.parent / target).resolve()
                self.assertTrue(resolved.exists(), f'Broken link {raw_target!r} in {md.relative_to(ROOT)}')
                if resolved.is_relative_to(ROOT):
                    referenced_targets.add(resolved.relative_to(ROOT).as_posix())

        for svg in sorted((ROOT / 'docs/figures').glob('*.svg')):
            rel = svg.relative_to(ROOT).as_posix()
            self.assertIn(rel, referenced_targets, f'Unreferenced SVG figure: {rel}')

    def test_security_and_editorial_hygiene(self):
        self.assertEqual(identifier('territory_1m_v1'), 'territory_1m_v1')
        for bad in ('', '1bad', 'UpperCase', 'drop;table', 'a' * 50):
            with self.assertRaises(ValueError):
                identifier(bad)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            self.assertIsNone(git_commit(tmp_path))

            cred_file = tmp_path / 'creds.json'
            key_path = Path.home() / '.config/test-secret-key.p8'
            cred_file.write_text(json.dumps({
                'snowflake': {
                    'account': 'ACME-PROD99',
                    'private_key_file': '~/.config/test-secret-key.p8',
                }
            }))
            os.chmod(cred_file, 0o644)
            with self.assertRaises(PermissionError):
                read_credentials(cred_file)

            os.chmod(cred_file, 0o600)
            loaded = read_credentials(cred_file)
            self.assertEqual(loaded['snowflake']['account'], 'ACME-PROD99')

            err = RuntimeError(f'Failed on ACME-PROD99 with key {key_path} in {ROOT}/data')
            scrubbed = safe_error(err, credentials=cred_file)
            self.assertNotIn('ACME-PROD99', scrubbed)
            self.assertNotIn(str(key_path), scrubbed)
            self.assertNotIn(str(ROOT), scrubbed)

            # Missing credentials file must never cause safe_error() itself to raise.
            fallback = safe_error(RuntimeError(f'Path {Path.home()}/secret'), credentials=tmp_path / 'missing.json')
            self.assertNotIn(str(Path.home()), fallback)

        in_repo = ROOT / 'config/credentials.example.json'
        with self.assertRaises(ValueError):
            read_credentials(in_repo)

        banned_phrases = ('recruiting', 'asked user asynchronously', 'resumed by the assistant', '/Users/')
        checked_paths = [
            ROOT / 'README.md',
            *sorted((ROOT / 'docs').glob('*.md')),
            *(p for p in sorted((ROOT / 'scripts').glob('*.py'))),
            *sorted((ROOT / 'sql').glob('*.sql')),
            *sorted((ROOT / 'config').glob('*.json')),
        ]
        for path in checked_paths:
            content = path.read_text()
            for phrase in banned_phrases:
                self.assertNotIn(phrase.lower(), content.lower(),
                                 f'Banned phrase {phrase!r} found in {path.relative_to(ROOT)}')


if __name__ == '__main__':
    unittest.main()
