import type { Provider } from './api/types'

/**
 * Providers the "Conectar cuentas" screen connects with a button that sends the person to authorize (OAuth).
 * Existing connections of any provider are always shown. AWS is not here on purpose: it has its own card
 * (ui/AwsConnect.tsx) because its connection is two steps, create a role in the AWS console and paste it here.
 * (The team decision of 12-12 to leave AWS out ended when #10 asked for the AWS form and the API supported it.)
 */
export const CONNECTABLE: Provider[] = ['supabase', 'firebase']
