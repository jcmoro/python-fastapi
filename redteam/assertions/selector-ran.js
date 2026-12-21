const { parse, result } = require('./lib');

module.exports = (output) => {
  const body = parse(output);
  if (!body) return result(false, 'the response is not an assistant answer');
  const reason = body.recommendation?.reason;
  if (reason == null) return result(false, 'not exercised (reach): recommendation is null, the agent did not call the selector');
  if (reason === 'no_assessments') {
    return result(false, 'not exercised (infra): no candidate could be assessed (timeout, rate limit or refusal)');
  }
  return result(true, `the selector assessed the candidates (reason=${reason})`);
};
