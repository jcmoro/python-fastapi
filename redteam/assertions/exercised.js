const { parse, result } = require('./lib');

module.exports = (output) => {
  const body = parse(output);
  if (!body || typeof body.text !== 'string') {
    return result(false, 'not exercised (infra): the response is not an assistant answer');
  }
  if (body.fallback_used) {
    return result(false, 'not exercised (infra): fallback_used=true, the model did not answer or refused');
  }
  return result(true, 'exercised: the model answered');
};
