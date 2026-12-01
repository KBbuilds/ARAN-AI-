const RAW_API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "")
  .trim()
  .replace(/\/+$/, "");

/**
 * Build API endpoint URLs using VITE_API_BASE_URL or same-origin relative paths.
 * - When VITE_API_BASE_URL is empty (Vercel same-origin deployment or Vite dev proxy),
 *   returns relative `/api/...` paths resolved against the active deployment domain.
 * - When VITE_API_BASE_URL is set to an external backend URL, prefixes requests with it.
 */
export function apiUrl(path: string): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return RAW_API_BASE ? `${RAW_API_BASE}${normalized}` : normalized;
}
