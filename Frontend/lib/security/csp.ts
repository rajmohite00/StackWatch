/**
 * Build the strict Content-Security-Policy header per 12-SECURITY.md §8.
 * Production uses per-request script nonces without unsafe-eval.
 */
export function buildContentSecurityPolicy(nonce: string, isProd: boolean): string {
  const scriptSrc = isProd
    ? `'self' 'nonce-${nonce}'`
    : `'self' 'nonce-${nonce}' 'unsafe-eval'`;

  // Allow connections to backend API
  const backendUrl = process.env.NEXT_PUBLIC_API_URL || "https://stackwatch-api.onrender.com";

  return [
    "default-src 'self'",
    `script-src ${scriptSrc}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: https://avatars.githubusercontent.com",
    `connect-src 'self' ${backendUrl}`,
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self' https://github.com",
  ].join("; ");
}
