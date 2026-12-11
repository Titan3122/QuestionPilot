import { describe, it, expect } from 'vitest';
import { validateDocument, validateQuestionnaireFile, validateUser, validatePassword, validateAnswer, validateSettings } from './validate.js';

const f = (name, size) => ({ name, size });

describe('validation', () => {
  it('accepts supported documents and rejects others', () => {
    expect(validateDocument(f('policy.PDF', 100))).toBe('');
    expect(validateDocument(f('x.exe', 100))).toMatch(/Unsupported/);
    expect(validateDocument(f('a.txt', 0))).toMatch(/empty/);
    expect(validateDocument(f('a.txt', 21 * 1024 * 1024))).toMatch(/20 MB/);
    expect(validateDocument(null)).toMatch(/Choose/);
  });
  it('questionnaires must be small xlsx files', () => {
    expect(validateQuestionnaireFile(f('q.xlsx', 1000))).toBe('');
    expect(validateQuestionnaireFile(f('q.xls', 1000))).toMatch(/xlsx/);
    expect(validateQuestionnaireFile(f('q.xlsx', 6 * 1024 * 1024))).toMatch(/5 MB/);
  });
  it('validates users', () => {
    expect(validateUser({ email: 'a@b.co', name: 'Dana', role: 'user' })).toEqual({});
    expect(Object.keys(validateUser({ email: 'bad', name: 'D', role: 'x' }))).toEqual(['email', 'name', 'role']);
  });
  it('enforces the password policy', () => {
    expect(validatePassword('short')).toMatch(/12/);
    expect(validatePassword('alllowercase123!')).toMatch(/upper/);
    expect(validatePassword('GoodPassword123!', 'other')).toMatch(/match/);
    expect(validatePassword('GoodPassword123!', 'GoodPassword123!')).toBe('');
  });
  it('validates answers and settings', () => {
    expect(validateAnswer(' ab ')).toMatch(/3/);
    expect(validateAnswer('x'.repeat(4001))).toMatch(/4000/);
    expect(validateAnswer('Yes, encrypted.')).toBe('');
    const ok = { auto_approve_threshold: 0.8, reuse_similarity: 0.93, manual_minutes_per_question: 15, review_minutes_per_question: 4 };
    expect(validateSettings(ok)).toEqual({});
    expect(Object.keys(validateSettings({ ...ok, reuse_similarity: 0.5, auto_approve_threshold: NaN }))).toEqual(['auto_approve_threshold', 'reuse_similarity']);
    expect(validateSettings({ ...ok, library_auto_apply_threshold: 0, dedup_similarity: 0.8, full_recheck_ratio: 0.5 })).toEqual({});
    expect(Object.keys(validateSettings({ ...ok, library_auto_apply_threshold: 1.2, dedup_similarity: 0.2, full_recheck_ratio: 0 })))
      .toEqual(['library_auto_apply_threshold', 'dedup_similarity', 'full_recheck_ratio']);
  });
});
