import { writeFile } from 'node:fs/promises'

const configuredOrigin = process.env.BACKEND_ORIGIN?.trim()
let backend
try {
  backend = new URL(configuredOrigin)
} catch {
  throw new Error('Set BACKEND_ORIGIN to the HTTPS origin of the FastAPI service.')
}

if (
  backend.protocol !== 'https:' ||
  backend.username ||
  backend.password ||
  backend.href !== backend.origin + '/'
) {
  throw new Error('BACKEND_ORIGIN must be an HTTPS origin without credentials, path, query or fragment.')
}

// Keep API requests ahead of the SPA fallback so failures never return index.html.
const redirects = [
  `/api/*  ${backend.origin}/api/:splat  200!`,
  '/*  /index.html  200',
]
await writeFile(new URL('../dist/_redirects', import.meta.url), redirects.join('\n') + '\n')
