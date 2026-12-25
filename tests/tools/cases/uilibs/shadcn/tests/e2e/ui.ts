import type { Page } from '@playwright/test'

export const option = (page: Page, name: string) => page.getByRole('option', { name })
export const calendar = (page: Page) => page.locator('[data-slot=calendar]')
export const day = (page: Page, n: number) => calendar(page).getByRole('gridcell').getByRole('button', { name: `12月${n}日` })
