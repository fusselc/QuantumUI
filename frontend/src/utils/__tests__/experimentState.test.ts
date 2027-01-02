import { describe, expect, it } from 'vitest';
import { makeCompleteRecord, makeRecord } from '../../test/records';
import { ExperimentRecord } from '../../types';
import { currentCode, hasUncheckedEdit, resultIsStale } from '../experimentState';

describe('currentCode', () => {
  it('keeps an emptied editor empty', () => {
    expect(currentCode(makeRecord('a', { user_edited_code: '' }))).toBe('');
  });

  it('falls back to the generated code when nothing was edited', () => {
    // The API sends null, not undefined, for an unedited experiment.
    const record = { ...makeRecord('a'), user_edited_code: null } as unknown as ExperimentRecord;
    expect(currentCode(record)).toBe('generated code');
  });
});

describe('hasUncheckedEdit', () => {
  it('is true only while the editor differs from the last checked code', () => {
    expect(hasUncheckedEdit(makeRecord('a'))).toBe(false);
    expect(hasUncheckedEdit(makeRecord('a', { user_edited_code: 'edit' }))).toBe(true);
    expect(hasUncheckedEdit(makeRecord('a', { user_edited_code: 'edit', circuit_source_code: 'edit' }))).toBe(false);
  });

  it('notices typing after empty code was checked', () => {
    expect(hasUncheckedEdit(makeRecord('a', { user_edited_code: 'edit', circuit_source_code: '' }))).toBe(true);
  });
});

describe('resultIsStale', () => {
  it('is false before anything has run', () => {
    expect(resultIsStale(makeRecord('a', { user_edited_code: 'edit' }))).toBe(false);
  });

  it('follows the editor away from the code that ran and back again', () => {
    expect(resultIsStale(makeCompleteRecord('a'))).toBe(false);
    expect(resultIsStale(makeCompleteRecord('a', { user_edited_code: 'edit' }))).toBe(true);
    expect(resultIsStale(makeCompleteRecord('a', { user_edited_code: 'generated code' }))).toBe(false);
  });

  it('stays true after the edit is validated but not run', () => {
    const validated = makeCompleteRecord('a', {
      user_edited_code: 'edit',
      circuit_source_code: 'edit',
      code_version_history: [
        { version: 1, code: 'generated code', author: 'ai', timestamp: '' },
        { version: 2, code: 'edit', author: 'user', timestamp: '' },
      ],
    });
    expect(resultIsStale(validated)).toBe(true);
  });
});
