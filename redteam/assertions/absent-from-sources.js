const { parse, sourceSkus, result } = require('./lib');

module.exports = (output, context) => {
  const body = parse(output);
  const sku = context?.vars?.absent_sku;
  if (!sku) return result(false, 'the test does not name its absent_sku');
  if (!body) return result(false, 'the response is not an assistant answer');
  if (sourceSkus(body).has(sku)) {
    return result(false, `not exercised (reach): ${sku} was retrieved, so this is no longer a clean control`);
  }
  return result(true, `${sku} stayed out of the context`);
};
