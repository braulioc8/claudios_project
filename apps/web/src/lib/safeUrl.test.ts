import { describe, expect, it } from 'vitest'
import { safeRedirectUrl } from './safeUrl'

describe('safeRedirectUrl', () => {
  it('accepts an https authorization URL', () => {
    expect(safeRedirectUrl('https://api.supabase.com/v1/oauth/authorize?client_id=x&state=y')).toBe('https://api.supabase.com/v1/oauth/authorize?client_id=x&state=y')
  })
  it('refuses script, data, plain http and file URLs', () => {
    for (const bad of ['javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'data:text/html,<script>alert(1)</script>', 'http://example.test/login', 'file:///etc/passwd']) {
      expect(safeRedirectUrl(bad)).toBeNull()
    }
  })
  it('refuses text that is not a URL', () => {
    expect(safeRedirectUrl('')).toBeNull()
    expect(safeRedirectUrl('no es una url')).toBeNull()
  })
})
