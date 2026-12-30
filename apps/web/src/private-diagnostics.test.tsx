// @vitest-environment node
import { afterEach, expect, it, vi } from 'vitest';
import {
  chmodSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  statSync,
  symlinkSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import type { TestCase, TestResult } from '@playwright/test/reporter';
import PrivateDiagnostics from '../e2e/private-diagnostics';

const dirs: string[] = [];
afterEach(() => {
  vi.unstubAllEnvs();
  for (const dir of dirs.splice(0))
    rmSync(dir, { recursive: true, force: true });
});
function setup() {
  const dir = mkdtempSync(join(tmpdir(), 'mock-report-'));
  dirs.push(dir);
  chmodSync(dir, 0o700);
  vi.stubEnv('CI', undefined);
  vi.stubEnv('GITHUB_ACTIONS', undefined);
  vi.stubEnv('M304_DIAGNOSTICS_DIR', dir);
  const secret =
    'https://invalid.example/?input=synthetic Cookie: session=mock CSRF: mock /private/mock';
  const file = resolve('e2e/assets.spec.ts');
  const scenario = {
    location: { file, line: 708 },
    title: secret,
    id: secret,
  } as TestCase;
  const error = {
    message: secret,
    stack: secret,
    location: { file: secret, line: 44 },
  };
  const result = {
    status: 'failed',
    stdout: [secret],
    stderr: [secret],
    error,
    errors: [error],
    attachments: [{ name: secret }],
    steps: [
      {
        category: 'expect',
        title: secret,
        error,
        steps: [],
        location: { file, line: 711 },
      },
    ],
  } as unknown as TestResult;
  const report = () => new PrivateDiagnostics().onTestEnd(scenario, result);
  return { report, dir, result };
}

it('projects only fixed fields from a simulated failure', () => {
  const { report, dir, result } = setup();
  report();
  const file = join(dir, 'failure-1.json');
  expect(statSync(dir).mode & 0o777).toBe(0o700);
  expect(statSync(file).mode & 0o777).toBe(0o600);
  const path = 'apps/web/e2e/assets.spec.ts';
  expect(JSON.parse(readFileSync(file, 'utf8'))).toEqual({
    scenario: { file: path, line: 708 },
    stage: 'assertion',
    source: { file: path, line: 711 },
    kind: 'assertion',
  });
  result.steps[0]!.category = 'synthetic free text';
  result.steps[0]!.location = undefined;
  report();
  expect(JSON.parse(readFileSync(join(dir, 'failure-2.json'), 'utf8'))).toEqual(
    {
      scenario: { file: path, line: 708 },
      stage: 'test',
      source: { file: path, line: 708 },
      kind: 'failure',
    },
  );
});

it('does not write by default, on success or on CI', () => {
  const { report, dir, result } = setup();
  vi.stubEnv('M304_DIAGNOSTICS_DIR', undefined);
  report();
  vi.stubEnv('M304_DIAGNOSTICS_DIR', dir);
  vi.stubEnv('GITHUB_ACTIONS', 'true');
  report();
  vi.stubEnv('GITHUB_ACTIONS', undefined);
  result.status = 'passed';
  report();
  expect(readdirSync(dir)).toEqual([]);
});

it('rejects repository, unsafe modes and directory aliases without disclosing paths', () => {
  const { report, dir } = setup();
  chmodSync(dir, 0o755);
  expect(report).toThrow('Private diagnostic not saved');
  chmodSync(dir, 0o700);
  const link = join(dir, 'alias');
  symlinkSync(dir, link);
  for (const path of [link, resolve('e2e'), '.']) {
    vi.stubEnv('M304_DIAGNOSTICS_DIR', path);
    expect(report).toThrow('Private diagnostic not saved');
  }
  expect(readdirSync(dir)).toEqual(['alias']);
});
