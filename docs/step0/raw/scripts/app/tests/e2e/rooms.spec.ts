import { expect, test } from '@playwright/test';

test('adds a room in the dialog', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Add room' }).click();
  await page.getByLabel('Name').fill('Blue');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('listitem')).toHaveText('Blue');
});
