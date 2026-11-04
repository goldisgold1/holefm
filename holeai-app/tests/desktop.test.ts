// hole.fm desktop (owner 2026-10-12): a link to another mode opens that mode's own window; Tools stays inside Generate; other
// sites go to the browser.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const {modeOf,MODES}=createRequire(import.meta.url)('../apps/desktop/modes.cjs');

test('each address opens in its own mode window',()=>{
  assert.equal(modeOf('https://ai.holeacquisition.com/'),'chatting');
  assert.equal(modeOf('https://ai.holeacquisition.com/generate#/vault/all'),'generate');
  assert.notEqual(modeOf('https://ai.holeacquisition.com/generate/tools/'),'generate','the Tools page stays inside the Generate window (its iframe)');
  assert.equal(modeOf('https://dashboard.holeacquisition.com/x'),'marketing');
  assert.equal(modeOf('https://wavespeed.ai/models/x'),undefined,'other sites open in the browser');
  assert.deepEqual(Object.keys(MODES),['chatting','generate','marketing','self']);
});
