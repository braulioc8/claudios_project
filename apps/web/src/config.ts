import type { Provider } from './api/types'

/**
 * Providers the "Conectar cuentas" screen connects with a button that sends the person to authorize (OAuth).
 * Existing connections of any provider are always shown. AWS is not here on purpose: it has its own card
 * (ui/AwsConnect.tsx) because its connection is two steps, create a role in the AWS console and paste it here.
 * (An earlier version of this file left AWS out, Supabase and Firebase first. #61 asks for the AWS card and the API supports it.)
 */
export const CONNECTABLE: Provider[] = ['supabase', 'firebase']
