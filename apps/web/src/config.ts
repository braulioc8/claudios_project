import type { Provider } from './api/types'

/**
 * Providers the "Conectar cuentas" screen offers a button for. Existing connections of any provider are always shown.
 * AWS is left out for now (team decision of 12-12: Supabase and Firebase first); add 'aws' here to offer it again.
 */
export const CONNECTABLE: Provider[] = ['supabase', 'firebase']
