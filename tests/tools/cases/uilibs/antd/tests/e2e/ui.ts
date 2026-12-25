import type { Page } from '@playwright/test'

// 选项和日期格子上，Ant Design 没有能按名字找到的角色，只能认它的类名
export const option = (page: Page, name: string) => page.locator('.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option', { hasText: name })
export const calendar = (page: Page) => page.locator('.ant-picker-dropdown:not(.ant-picker-dropdown-hidden)')
export const day = (page: Page, n: number) => calendar(page).locator('.ant-picker-cell-in-view .ant-picker-cell-inner', { hasText: new RegExp(`^${n}$`) })
