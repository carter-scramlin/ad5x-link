import {test, expect} from '@playwright/test';

// Explicit fixtures verify layout, not provider availability or printer behavior.
const status = {
  mode: 'mock', connected: true, state: 'standby',
  temperatures: {extruder: {actual: 22, target: 0}, bed: {actual: 21, target: 0}},
  progress: 0, current_layer: null, filename: null, revision: '1',
  slots: [{slot: 4, lane_id: 'lane-x', material: 'PLA', color: '#75D9F3', present: null, active: false}],
};
for (const width of [360, 390, 430, 1440]) {
  test(`responsive ${width}px`, async ({page}) => {
    await page.setViewportSize({width, height: 900});
    await page.route('**/api/v1/**', route => route.fulfill({json: route.request().url().endsWith('/projects') ? [] : status}));
    await page.goto('http://127.0.0.1:18393');
    await page.getByLabel('Access token').fill('browser-test-token');
    await page.getByRole('button', {name: 'Connect', exact: true}).click();
    await expect(page.getByRole('heading', {name: 'Discover', exact: true})).toBeVisible();
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    expect(await fits()).toBeTruthy();
    await page.screenshot({path: `artifacts/discover-${width}.png`, fullPage: true});
    await page.getByRole('button', {name: 'Prepare', exact: true}).click();
    await expect(page.getByRole('button', {name: 'Slice model'})).toBeDisabled();
    expect(await fits()).toBeTruthy();
    await page.getByRole('button', {name: 'Printer', exact: true}).click();
    await expect(page.getByText('MOCK · Simulated printer', {exact: true}).first()).toBeVisible();
    await expect(page.locator('.slot')).toHaveCount(4);
    await expect(page.locator('.slot').nth(3)).toContainText('lane-x');
    await expect(page.locator('.slot').nth(3)).toContainText('Unknown');
    await expect(page.locator('.slot').nth(0)).toContainText('Unknown material');
    expect(await fits()).toBeTruthy();
    await page.screenshot({path: `artifacts/printer-${width}.png`, fullPage: true});
    await page.getByRole('button', {name: 'Use dark theme'}).click();
    await page.screenshot({path: `artifacts/printer-dark-${width}.png`, fullPage: true});
    await expect(page.getByRole('button', {name: 'Pause', exact: true})).toHaveCount(0);
    await page.getByRole('button', {name: 'Library', exact: true}).click();
    await expect(page.getByRole('heading', {name: 'Application library'})).toBeVisible();
  });
}
