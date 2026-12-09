import { loadEnv } from 'vite';

// A review build may use the local API, but publishing that URL would send every
// visitor's requests to their own computer. Verify the business API before deploy.
const loaded = loadEnv('production', process.cwd(), '');
const values = { ...loaded, ...process.env };
try {
  const value = values.NEXT_PUBLIC_API_URL;
  if (!value) throw new Error('Set NEXT_PUBLIC_API_URL to the hosted business API URL.');
  const api = new URL(value);
  if (api.protocol !== 'https:' || api.username || api.password || api.search || api.hash ||
      ['localhost', '127.0.0.1', '[::1]'].includes(api.hostname)) {
    throw new Error('NEXT_PUBLIC_API_URL must be a public HTTPS API URL, without credentials or query parameters.');
  }
  const response = await fetch(`${value.replace(/\/$/, '')}/api/v1/users/me`, {
    signal: AbortSignal.timeout(15000), redirect: 'error',
  });
  if (![401, 403].includes(response.status) || !response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('The business API was not verified. The standalone Hugging Face analysis probe is not the business API.');
  }
  console.log('Hosted business API verified; Workers deployment may proceed.');
} catch (error) {
  console.error(`Deployment stopped: ${error.message}`);
  process.exitCode = 1;
}
