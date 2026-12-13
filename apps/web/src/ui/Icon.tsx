import { ICON_PATHS } from './icon-paths'

export type IconName = keyof typeof ICON_PATHS | (string & {})

/** Tabler icon (MIT). Decorative: the text next to it always says the same thing. */
export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  const paths = ICON_PATHS[name] ?? ''
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: paths }}
    />
  )
}

export const providerIcon = (provider: string): IconName =>
  ({ aws: 'brand-aws', supabase: 'brand-supabase', firebase: 'brand-firebase' })[provider] ?? 'cloud'
export const providerName = (provider: string): string =>
  ({ aws: 'AWS', supabase: 'Supabase', firebase: 'Firebase' })[provider] ?? provider
