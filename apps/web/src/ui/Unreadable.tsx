import { Icon } from './Icon'

/** For a part of a view whose request failed, so it does not read as "there is nothing here". */
export const Unreadable = ({ what }: { what: string }) => (
  <p className="field-error" role="alert"><Icon name="alert-triangle" size={14} /> No pudimos leer {what}. El resto del panel funciona; usa «Actualizar» para reintentar.</p>
)
