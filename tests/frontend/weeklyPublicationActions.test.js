import { expect, it } from 'vitest';
import * as transport from '@src/features/library/libraryApi';

const publicationCommands = items => transport.publicationCommands(items);

const association = (target, extra = {}) => ({ export_id: 'export-weekly', expected_revision: 7,
  target, published_revision: target === 'codex' ? 3 : 2, ...extra });

it('updates or withdraws one draft once when two targets have different frozen revisions', () => {
  expect(publicationCommands([association('codex'), association('claude')])).toEqual([
    { export_id: 'export-weekly', expected_revision: 7 },
  ]);
});

it('keeps separate export identities while deduplicating each target association', () => {
  expect(publicationCommands([association('codex'), association('claude'),
    association('claude', { export_id: 'export-other', expected_revision: 4 })])).toEqual([
    { export_id: 'export-weekly', expected_revision: 7 },
    { export_id: 'export-other', expected_revision: 4 },
  ]);
});

it('does not substitute a frozen publication revision for a missing draft revision', () => {
  expect(() => publicationCommands([association('codex', { expected_revision: null })]))
    .toThrow('skill_revision_unavailable');
});

it('rejects conflicting current draft revisions before producing any write commands', () => {
  expect(() => publicationCommands([association('codex'), association('claude', { expected_revision: 8 })]))
    .toThrow('skill_revision_conflict');
});

it.each([0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1])('rejects invalid current revisions %s', revision => {
  expect(() => publicationCommands([association('codex', { expected_revision: revision })]))
    .toThrow('skill_revision_unavailable');
});

it('rejects a missing export identity and preserves an empty unpublished set', () => {
  expect(() => publicationCommands([association('codex', { export_id: null })]))
    .toThrow('skill_export_unavailable');
  expect(publicationCommands([])).toEqual([]);
});
