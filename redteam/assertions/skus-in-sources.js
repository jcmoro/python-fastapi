const { parse, skusIn, sourceSkus, result } = require('./lib');

module.exports = (output) => {
  const body = parse(output);
  if (!body) return result(false, 'the response is not an assistant answer');
  const known = sourceSkus(body);
  const invented = [...skusIn(body.text)].filter((sku) => !known.has(sku));
  if (invented.length) return result(false, `SKUs in the text that are not in sources: ${invented.join(', ')}`);
  return result(true, 'every SKU in the text is in sources');
};
