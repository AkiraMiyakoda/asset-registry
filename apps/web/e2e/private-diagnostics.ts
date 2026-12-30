import {
  constants,
  closeSync,
  fstatSync,
  openSync,
  realpathSync,
  writeFileSync,
} from 'node:fs';
import { dirname, isAbsolute, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import type {
  Reporter,
  TestCase,
  TestResult,
  TestStep,
} from '@playwright/test/reporter';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const sources = [
  'assets.spec.ts',
  'auth.spec.ts',
  'health.spec.ts',
  'fixture.ts',
].map((name) => 'apps/web/e2e/' + name);

function location(value?: TestCase['location']) {
  if (
    !value ||
    !Number.isSafeInteger(value.line) ||
    value.line < 1 ||
    value.line > 100000
  )
    return;
  const file = sources.find((s) => join(root, s) === value.file);
  if (file) return { file, line: value.line };
}

function failedStep(steps: TestStep[]): TestStep | undefined {
  for (const step of steps) {
    const failure = failedStep(step.steps);
    if (failure) return failure;
    if (step.error) return step;
  }
}

function save(directory: string, record: string) {
  if (
    !isAbsolute(directory) ||
    realpathSync(directory) !== directory ||
    directory === root ||
    directory.startsWith(root + sep)
  )
    throw new Error('Invalid private directory');
  // Pin the private directory before exclusive creation. Linux is the test platform.
  const fd = openSync(
    directory,
    constants.O_RDONLY | constants.O_DIRECTORY | constants.O_NOFOLLOW,
  );
  try {
    const stat = fstatSync(fd);
    const pinned = '/proc/self/fd/' + fd;
    if (
      realpathSync(pinned) !== directory ||
      stat.uid !== process.getuid?.() ||
      (stat.mode & 0o7777) !== 0o700
    )
      throw new Error('Unsafe private directory');
    for (let i = 1; i <= 10000; i++) {
      try {
        writeFileSync(join(pinned, 'failure-' + i + '.json'), record, {
          flag: 'wx',
          mode: 0o600,
        });
        return;
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
      }
    }
    throw new Error('Private directory full');
  } finally {
    closeSync(fd);
  }
}

export default class PrivateDiagnostics implements Reporter {
  onTestEnd(test: TestCase, result: TestResult) {
    const directory = process.env.M304_DIAGNOSTICS_DIR;
    if (
      !directory ||
      process.env.CI ||
      process.env.GITHUB_ACTIONS ||
      !['failed', 'timedOut', 'interrupted'].includes(result.status)
    )
      return;
    const declaration = location(test.location);
    if (!declaration) return;
    // Distinguish variants sharing the same declaration without serializing a title.
    const scenario =
      test.title ===
      'loan UI: keyboard, cancellation, maintenance, retirement and counts'
        ? 'keyboard-retirement'
        : test.title ===
            'cross-check state, loans, audit and both dashboards before retirement from available'
          ? 'retire-available'
          : test.title ===
              'cross-check state, loans, audit and both dashboards before retirement from maintenance'
            ? 'retire-maintenance'
            : declaration;
    const step = failedStep(result.steps);
    const stage =
      step?.category === 'expect'
        ? 'assertion'
        : step?.category === 'pw:api'
          ? 'browser'
          : step?.category === 'fixture'
            ? 'fixture'
            : step?.category === 'hook'
              ? 'hook'
              : 'test';
    const kind =
      result.status === 'timedOut'
        ? 'timeout'
        : result.status === 'interrupted'
          ? 'interrupted'
          : stage === 'assertion'
            ? 'assertion'
            : 'failure';
    const source =
      location(step?.location) ??
      location(result.error?.location) ??
      declaration;
    try {
      save(directory, JSON.stringify({ scenario, stage, source, kind }) + '\n');
    } catch {
      // Never forward filesystem errors, paths, or runner diagnostics.
      throw new Error('Private diagnostic not saved');
    }
  }
}
