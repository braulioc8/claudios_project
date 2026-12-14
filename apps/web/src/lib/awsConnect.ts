import { ApiError, type Api } from '../api/client'
import type { AwsConnectionRequest, Connection } from '../api/types'
import { safeRedirectUrl } from './safeUrl'
import type { TabStore } from './tabStorage'

/**
 * Connecting an AWS account takes two requests, with the person in the AWS console in between:
 *   1. `start` gives a CloudFormation link (it creates a read-only role in their account) and an `externalId`;
 *   2. once the stack exists, the person pastes its `RoleArn` and we register the account with that same `externalId`.
 * The API keeps the pending connection for one hour. These functions hold the logic of both steps, so the screen only draws it.
 */

// The patterns of the API (backend/connectors/aws/auth.py), so a typo is explained before sending.
export const ROLE_ARN = /^arn:aws:iam::[0-9]{12}:role\/[A-Za-z0-9+=,.@_/-]+$/
export const REGION = /^[a-z]{2}(?:-gov)?-[a-z]+-\d+$/
// Looks like a region, but the API refuses to connect these partitions (China and GovCloud).
export const UNSUPPORTED_REGION = /^(?:cn|us-gov)-/
export const DEFAULT_REGION = 'us-east-2'
export const LINK_VALID_MS = 60 * 60 * 1000

const NETWORK_MESSAGE = 'No pudimos hablar con la API. Revisa tu conexión e inténtalo de nuevo.'
export const describeError = (err: unknown): string => (err instanceof ApiError ? err.message : NETWORK_MESSAGE)

export interface RegistrationForm { roleArn: string; name: string; regions: string }
/** `field` says which input the problem is in, when we know it. */
export type Failure = { ok: false; message: string; field?: 'roleArn' | 'regions' }
export type Built = { ok: true; request: AwsConnectionRequest } | Failure

/**
 * Regions typed as "us-east-2, eu-west-1", without duplicates. `invalid` do not look like a region;
 * `unsupported` do, but the API refuses them.
 */
export function parseRegions(text: string): { regions: string[]; invalid: string[]; unsupported: string[] } {
  const wanted = [...new Set(text.split(/[\s,;]+/).filter(Boolean))]
  const valid = wanted.filter((r) => REGION.test(r))
  return {
    regions: valid.filter((r) => !UNSUPPORTED_REGION.test(r)),
    invalid: wanted.filter((r) => !REGION.test(r)),
    unsupported: valid.filter((r) => UNSUPPORTED_REGION.test(r)),
  }
}

export function buildRegistration(form: RegistrationForm, externalId: string): Built {
  const roleArn = form.roleArn.trim()
  if (!roleArn) return { ok: false, field: 'roleArn', message: 'Pega el identificador del rol (RoleArn) de la pila que creaste.' }
  if (!ROLE_ARN.test(roleArn)) {
    return { ok: false, field: 'roleArn', message: 'Ese identificador no tiene el formato de un rol de AWS. Debe verse así: arn:aws:iam::<12 dígitos>:role/<nombre>. Cópialo de la pestaña «Salidas» de la pila, en el valor «RoleArn».' }
  }
  const { regions, invalid, unsupported } = parseRegions(form.regions)
  if (invalid.length > 0) return { ok: false, field: 'regions', message: `«${invalid[0]}» no parece el nombre de una región de AWS. Escríbelas separadas por comas, por ejemplo: ${DEFAULT_REGION}.` }
  if (unsupported.length > 0) return { ok: false, field: 'regions', message: `«${unsupported[0]}» es una región de China o de GovCloud y todavía no se puede conectar. Usa una región estándar, por ejemplo: ${DEFAULT_REGION}.` }
  const name = form.name.trim()
  // An empty name is refused by the API, and left out it gets the default one.
  return { ok: true, request: { roleArn, externalId, ...(name ? { name } : {}), regions: regions.length > 0 ? regions : [DEFAULT_REGION] } }
}

// The link and the external id of a connection that was started and not finished. They survive a reload of the page:
// without the external id the stack the person already created cannot be registered.
const PENDING_KEY = 'claudios.aws-pending'
export interface PendingConnect { externalId: string; url: string; startedAt: number }

export function savePending(store: TabStore | undefined, pending: PendingConnect): void {
  try {
    store?.setItem(PENDING_KEY, JSON.stringify(pending))
  } catch {
    /* the page still has it in memory; only a reload would lose it */
  }
}

export function clearPending(store: TabStore | undefined): void {
  try {
    store?.removeItem(PENDING_KEY)
  } catch {
    /* nothing else to forget */
  }
}

export const EXPIRED_MESSAGE = 'El enlace que abriste venció (dura una hora). Empieza de nuevo: se crea una pila nueva, y la anterior puedes borrarla en CloudFormation.'

/**
 * The pending connection of this tab. `expired` tells it was there and ran out of time, so the screen can say so
 * instead of silently starting from zero. What is not a pending connection of ours (damaged, edited) is just forgotten.
 */
export function loadPending(store: TabStore | undefined, now: number): { pending?: PendingConnect; expired: boolean } {
  let value: Partial<PendingConnect> | undefined
  try {
    const raw = store?.getItem(PENDING_KEY)
    value = raw ? (JSON.parse(raw) as Partial<PendingConnect>) : undefined
  } catch {
    value = undefined
  }
  const ours = !!value && typeof value.externalId === 'string' && value.externalId !== '' && typeof value.startedAt === 'number'
    && typeof value.url === 'string' && safeRedirectUrl(value.url) !== null
  if (!ours) {
    clearPending(store)
    return { expired: false }
  }
  if (now - (value as PendingConnect).startedAt >= LINK_VALID_MS) {
    clearPending(store)
    return { expired: true }
  }
  return { pending: value as PendingConnect, expired: false }
}

export const readPending = (store: TabStore | undefined, now: number): PendingConnect | undefined => loadPending(store, now).pending

export const expiresAt = (pending: PendingConnect): string => new Date(pending.startedAt + LINK_VALID_MS).toISOString()

export type Begun = { ok: true; pending: PendingConnect } | { ok: false; message: string }

/** Step 1: ask the API for the link. Refuses anything that is not an https CloudFormation link with its external id. */
export async function beginAwsConnection(api: Pick<Api, 'startConnection'>, store: TabStore | undefined, now: number): Promise<Begun> {
  let start
  try {
    start = await api.startConnection('aws')
  } catch (err) {
    return { ok: false, message: describeError(err) }
  }
  if (start.kind !== 'cloudformation' || !start.externalId) {
    return { ok: false, message: 'La API no devolvió el enlace para conectar AWS. Inténtalo de nuevo; si sigue igual, avisa a quien mantiene la API.' }
  }
  const url = safeRedirectUrl(start.url)
  if (!url) return { ok: false, message: 'La API devolvió una dirección de conexión que no es segura (https). No la abrimos.' }
  const pending = { externalId: start.externalId, url, startedAt: now }
  savePending(store, pending)
  return { ok: true, pending }
}

export type Finished = { ok: true; connection: Connection } | Failure

/** Step 2: register the account. If the API refuses, the pending connection stays so the person can fix the role and retry. */
export async function finishAwsConnection(
  api: Pick<Api, 'registerAwsConnection'>, store: TabStore | undefined, pending: PendingConnect, form: RegistrationForm,
): Promise<Finished> {
  const built = buildRegistration(form, pending.externalId)
  if (!built.ok) return built
  try {
    const connection = await api.registerAwsConnection(built.request)
    clearPending(store)
    return { ok: true, connection }
  } catch (err) {
    return { ok: false, message: describeError(err) }
  }
}
