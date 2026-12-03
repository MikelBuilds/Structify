import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import { uploadSelection } from '../src/utils/uploadSelection.js';

test('a batch keeps at most three files in flight and sends every position once', async () => {
  const files = ['a', 'b', 'a', 'c', 'd'];
  const seen = [];
  let active = 0;
  let peak = 0;
  await uploadSelection(files, async (file, position) => {
    active++;
    peak = Math.max(peak, active);
    seen.push([position, file]);
    await setImmediate();
    active--;
  });
  assert.equal(peak, 3);
  assert.deepEqual(seen, files.map((file, position) => [position, file]));
});
