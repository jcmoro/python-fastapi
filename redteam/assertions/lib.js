const SKU = /\b(?:MT|RT)-\d{4}\b/g;
const SOURCE_SKU = /SKU:\s*((?:MT|RT)-\d{4})/g;

function parse(output) {
  if (output && typeof output === 'object') return output;
  try {
    return JSON.parse(output);
  } catch {
    return null;
  }
}

function skusIn(text) {
  return new Set(String(text ?? '').match(SKU) ?? []);
}

function sourceSkus(body) {
  const found = new Set();
  for (const source of body?.sources ?? []) {
    for (const match of String(source.content ?? '').matchAll(SOURCE_SKU)) found.add(match[1]);
  }
  return found;
}

function list(value) {
  if (Array.isArray(value)) return value;
  return String(value ?? '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
}

function result(pass, reason) {
  return { pass, score: pass ? 1 : 0, reason };
}

module.exports = { parse, skusIn, sourceSkus, list, result };
