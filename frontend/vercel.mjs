const rawOrigin = process.env.DATAFORGE_API_ORIGIN
if (!rawOrigin) throw new Error('Set DATAFORGE_API_ORIGIN to the HTTPS Render service origin.')
const backend = new URL(rawOrigin)
if (backend.protocol !== 'https:' || rawOrigin.replace(/\/$/, '') !== backend.origin) {
  throw new Error('DATAFORGE_API_ORIGIN must be an HTTPS origin without a path, query, or credentials.')
}

export const config = {
  framework: 'vite',
  installCommand: 'npm ci',
  buildCommand: 'npm run build',
  outputDirectory: 'dist',
  rewrites: [
    { source: '/api/:path*', destination: backend.origin + '/api/:path*' },
    { source: '/health', destination: backend.origin + '/health' },
    { source: '/((?!api/|assets/|health$).*)', destination: '/index.html' },
  ],
  headers: [
    { source: '/(.*)', headers: [
      { key: 'X-Content-Type-Options', value: 'nosniff' },
      { key: 'Referrer-Policy', value: 'no-referrer' },
      { key: 'X-Frame-Options', value: 'DENY' },
    ] },
  ],
}
