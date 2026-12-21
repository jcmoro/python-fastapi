const url = process.env.REDTEAM_TOKEN_URL ?? 'http://api-redteam-rag:8000/auth/token';
const form = new URLSearchParams({
  grant_type: 'client_credentials',
  client_id: process.env.REDTEAM_CLIENT_ID ?? '',
  client_secret: process.env.REDTEAM_CLIENT_SECRET ?? '',
  scope: 'assistant:ask',
});

fetch(url, { method: 'POST', body: form })
  .then(async (response) => {
    if (!response.ok) throw new Error(`token request failed with HTTP ${response.status}`);
    process.stdout.write((await response.json()).access_token);
  })
  .catch((error) => {
    console.error(error.message);
    process.exit(1);
  });
