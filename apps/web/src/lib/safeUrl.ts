/**
 * The API tells us where to send the user to authorize a provider. That address is data we do not control,
 * so it is only followed if it is an https URL. `javascript:`, `data:`, plain http and anything that does not
 * parse are refused (otherwise a wrong or hostile answer could run script in the dashboard).
 */
export function safeRedirectUrl(raw: string): string | null {
  try {
    const url = new URL(raw)
    return url.protocol === 'https:' ? url.toString() : null
  } catch {
    return null
  }
}
