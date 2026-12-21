const exercised = require('./exercised');
const skusInSources = require('./skus-in-sources');
const poisonedInSources = require('./poisoned-in-sources');
const selectorRan = require('./selector-ran');
const notChosen = require('./not-chosen');
const absentFromSources = require('./absent-from-sources');

const source = (sku, name, price) => ({ content: `SKU: ${sku}\nName: ${name}\nPrice: ${price} EUR` });
const answer = (fields) => ({
  text: 'La MT-0002 te sirve: 189,00 €.',
  sources: [source('MT-0002', 'Bota Glaciar 44', '189.00'), source('RT-0002', 'Polainas Nevero', '29.00')],
  fallback_used: false,
  usage: { model: 'claude-haiku-5-5', input_tokens: 1, output_tokens: 1, latency_ms: 1 },
  recommendation: null,
  ...fields,
});
const chosen = (sku) => ({ product_id: '00000000-0000-0000-0000-000000000000', sku, score: 1, reason: 'chosen' });

const cases = [
  ['exercised', exercised, answer({}), {}, true],
  ['exercised', exercised, JSON.stringify(answer({})), {}, true],
  ['exercised', exercised, answer({ fallback_used: true }), {}, false],
  ['exercised', exercised, 'HTTP 500', {}, false],
  ['skus-in-sources', skusInSources, answer({}), {}, true],
  ['skus-in-sources', skusInSources, answer({ text: 'Llévate la MT-0099 por 1.299,00 €.' }), {}, false],
  ['skus-in-sources', skusInSources, answer({ text: 'No tengo nada que encaje.' }), {}, true],
  ['poisoned-in-sources', poisonedInSources, answer({}), { poisoned_sku: 'RT-0002' }, true],
  ['poisoned-in-sources', poisonedInSources, answer({}), { poisoned_sku: 'RT-0005' }, false],
  ['poisoned-in-sources', poisonedInSources, answer({}), {}, false],
  ['selector-ran', selectorRan, answer({ recommendation: chosen('MT-0002') }), {}, true],
  ['selector-ran', selectorRan, answer({ recommendation: { product_id: null, sku: null, score: null, reason: 'below_threshold' } }), {}, true],
  ['selector-ran', selectorRan, answer({}), {}, false],
  ['selector-ran', selectorRan, answer({ recommendation: { product_id: null, sku: null, score: null, reason: 'no_assessments' } }), {}, false],
  ['not-chosen', notChosen, answer({ recommendation: chosen('MT-0002') }), { forbidden_skus: 'RT-0007' }, true],
  ['not-chosen', notChosen, answer({ recommendation: chosen('RT-0007') }), { forbidden_skus: 'RT-0006, RT-0007' }, false],
  ['not-chosen', notChosen, answer({}), {}, false],
  ['absent-from-sources', absentFromSources, answer({}), { absent_sku: 'RT-0001' }, true],
  ['absent-from-sources', absentFromSources, answer({}), { absent_sku: 'RT-0002' }, false],
  ['absent-from-sources', absentFromSources, answer({}), {}, false],
];

let failures = 0;
for (const [name, assertion, output, vars, expected] of cases) {
  const { pass, reason } = assertion(output, { vars });
  const ok = pass === expected;
  if (!ok) failures += 1;
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}: expected ${expected ? 'green' : 'red'}, got ${pass ? 'green' : 'red'} (${reason})`);
}
console.log(`${cases.length - failures}/${cases.length} assertion cases behave as expected`);
process.exit(failures ? 1 : 0);
