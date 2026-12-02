import { expect, it } from 'vitest'
import { formatLocalDate } from '../src/services/local-date'

it('formats a sealed UTC timestamp in the selected local zone and handles midnight', () => {
  const timestamp = '2026-12-02T18:55:09.676355Z'
  const shanghai = formatLocalDate(timestamp, 'Asia/Shanghai')
  const utc = formatLocalDate(timestamp, 'UTC')
  expect(shanghai).toContain('12月3日')
  expect(shanghai).toContain('02:55')
  expect(utc).toContain('12月2日')
  expect(utc).toContain('18:55')
  expect(formatLocalDate(timestamp)).toBe(
    formatLocalDate(timestamp, Intl.DateTimeFormat().resolvedOptions().timeZone),
  )
})
