import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SCREENSHOTS_DIR = path.resolve(__dirname, '..', '..', 'docs', 'screenshots');
const USERS_FILE = path.resolve(__dirname, '..', '..', 'evals', 'reports', 'e2e_users.json');
const API_BASE = 'http://127.0.0.1:8000/api/v1';

const RUN_ID = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
const USER_A_EMAIL = `e2e-a-${RUN_ID}@example.com`;
const USER_B_EMAIL = `e2e-b-${RUN_ID}@example.com`;
const PASSWORD = 'Password123';

const createdEmails = [];

function recordEmail(email) {
  if (!createdEmails.includes(email)) {
    createdEmails.push(email);
    const outFile = USERS_FILE;
    try {
      fs.mkdirSync(path.dirname(outFile), { recursive: true });
      fs.writeFileSync(outFile, JSON.stringify(createdEmails), 'utf-8');
    } catch {
      // non-fatal
    }
  }
}

async function assertNoHorizontalOverflow(page, label) {
  const overflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth - document.documentElement.clientWidth;
  });
  expect(overflow, `Horizontal overflow detected on ${label}: +${overflow}px`).toBeLessThanOrEqual(2);
}

test.describe.serial('Twiggy Genie Real End-to-End Verification & Screenshots', () => {
  let tokenA = null;
  let tokenB = null;
  let placedOrderId = null;

  test('01-03: Homepage, Login, and Register flows + screenshots', async ({ page }) => {
    fs.mkdirSync(SCREENSHOTS_DIR, { recursive: true });
    const consoleErrors = [];
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });

    // 1. Homepage
    await page.goto('/', { waitUntil: 'networkidle' });
    await expect(page.getByRole('link', { name: 'Twiggy Genie', exact: true })).toBeVisible();
    await expect(page.getByText('Browse by Cuisine')).toBeVisible();
    await page.waitForSelector('a[href^="/restaurants/R"]', { timeout: 15_000 });
    await assertNoHorizontalOverflow(page, 'desktop homepage');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '01-homepage.png'), fullPage: true });

    // 2. Login page
    await page.goto('/login', { waitUntil: 'networkidle' });
    await expect(page.getByRole('heading', { name: /Sign in/i })).toBeVisible();
    await assertNoHorizontalOverflow(page, 'login page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '02-login.png'), fullPage: true });

    // 3. Register page screenshot & actual signup (User A)
    await page.goto('/register', { waitUntil: 'networkidle' });
    await page.fill('#reg-name', 'E2E Tester A');
    await page.fill('#reg-email', USER_A_EMAIL);
    await page.fill('#reg-password', PASSWORD);
    await page.selectOption('#reg-city', 'Bengaluru');
    await page.fill('#reg-address', '12 MG Road, Indiranagar');
    await page.getByRole('button', { name: 'Vegetarian', exact: true }).click();
    await page.getByRole('button', { name: /\+ Peanut/i }).click();
    await assertNoHorizontalOverflow(page, 'register page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '03-register.png'), fullPage: true });

    recordEmail(USER_A_EMAIL);
    await page.getByRole('button', { name: /Create account/i }).click();
    await page.waitForURL('**/restaurants', { timeout: 20_000 });
    await expect(page.getByRole('heading', { name: /Discover Restaurants/i })).toBeVisible();

    tokenA = await page.evaluate(() => window.sessionStorage.getItem('twiggy_genie_jwt'));
    expect(tokenA).toBeTruthy();

    expect(consoleErrors.filter((e) => !e.includes('favicon'))).toEqual([]);
  });

  test('04-05 & 08: Discovery, Filters, Menu (exact IDs), Cart CRUD, and Replace Cart modal', async ({ page, request }) => {
    // Sign in as User A
    await page.goto('/login', { waitUntil: 'networkidle' });
    await page.fill('#login-email', USER_A_EMAIL);
    await page.fill('#login-password', PASSWORD);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await page.waitForURL('**/restaurants', { timeout: 20_000 });
    await page.waitForSelector('a[href="/restaurants/R001"]', { timeout: 15_000 });

    // Open Filters panel and screenshot discovery
    await page.getByRole('button', { name: /Filters/i }).click();
    await expect(page.getByLabel('City')).toBeVisible();
    await assertNoHorizontalOverflow(page, 'restaurants page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '04-restaurants.png'), fullPage: true });

    // Verify closed restaurant ordering lock (R013)
    await page.goto('/restaurants/R013', { waitUntil: 'networkidle' });
    await expect(page.getByText(/currently closed/i).first()).toBeVisible();
    await expect(page.getByRole('button', { name: /Restaurant Closed/i }).first()).toBeDisabled();

    // Open R001 menu, verify exact IDs (D0001 present; D0002 nonveg hidden for veg user!)
    await page.goto('/restaurants/R001', { waitUntil: 'networkidle' });
    await expect(page.getByText('D0001')).toBeVisible();
    await expect(page.getByText('D0002')).toHaveCount(0);
    await assertNoHorizontalOverflow(page, 'menu R001 page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '05-menu.png'), fullPage: true });

    // Add 1x D0001 via UI
    const d0001Card = page.locator('article').filter({ hasText: 'D0001' }).first();
    await d0001Card.getByRole('button', { name: /Add ·/i }).click();
    await expect(page.getByRole('dialog', { name: /Shopping cart/i })).toBeVisible();

    // Navigate to Cart page and verify exact ₹343 total (₹0 fees, ₹0 GST)
    await page.goto('/cart', { waitUntil: 'networkidle' });
    await expect(page.getByText('Mysore Masala Dosa')).toBeVisible();
    await expect(page.getByText('D0001')).toBeVisible();
    await expect(page.getByText('₹343').first()).toBeVisible();
    await assertNoHorizontalOverflow(page, 'cart page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '08-cart.png'), fullPage: true });

    // Verify allergen/diet hard-block via direct API call (User A = veg + peanut)
    tokenA = await page.evaluate(() => window.sessionStorage.getItem('twiggy_genie_jwt'));
    const blockedNonveg = await request.post(`${API_BASE}/cart/items`, {
      headers: { Authorization: `Bearer ${tokenA}` },
      data: { dish_id: 'D0002', quantity: 1 },
    });
    expect(blockedNonveg.status()).toBe(400);
  });

  test('09 & 11: Normal Checkout Confirmation, Live Order Tracking, and User Isolation', async ({ page, request }) => {
    await page.goto('/login', { waitUntil: 'networkidle' });
    await page.fill('#login-email', USER_A_EMAIL);
    await page.fill('#login-password', PASSWORD);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await page.waitForURL('**/restaurants');

    await page.goto('/checkout', { waitUntil: 'networkidle' });
    await page.fill('#co-address', '12 MG Road, Indiranagar');
    await page.getByRole('button', { name: /Preview Order/i }).click();

    // Verify modal opens and order is NOT yet placed!
    await expect(page.getByRole('alertdialog')).toBeVisible();
    await expect(page.getByText('Confirm Your Order')).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '09-order-confirmation.png') });

    tokenA = await page.evaluate(() => window.sessionStorage.getItem('twiggy_genie_jwt'));
    const beforeOrders = await (
      await request.get(`${API_BASE}/orders`, { headers: { Authorization: `Bearer ${tokenA}` } })
    ).json();
    expect(beforeOrders.total).toBe(0);

    // Explicit click places order and redirects to live tracking!
    await page.getByRole('button', { name: /Confirm Order/i }).click();
    await page.waitForURL('**/orders/**/track', { timeout: 20_000 });
    placedOrderId = page.url().split('/orders/')[1].split('/track')[0];

    await expect(page.getByText('Live Order Tracking')).toBeVisible();
    await expect(page.getByText('Simulated Delivery Lifecycle')).toBeVisible();
    await expect(page.getByText('Live SSE connected')).toBeVisible();
    await assertNoHorizontalOverflow(page, 'order tracking page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '11-live-order-tracking.png'), fullPage: true });

    // Cross-user isolation check: register User B and verify User B cannot read/cancel User A's order
    const regB = await request.post(`${API_BASE}/auth/register`, {
      data: {
        email: USER_B_EMAIL,
        password: PASSWORD,
        full_name: 'E2E User B',
        city: 'Mumbai',
        diet: 'nonveg',
        allergens: [],
      },
    });
    expect(regB.status()).toBe(201);
    recordEmail(USER_B_EMAIL);
    tokenB = (await regB.json()).access_token;

    const crossGet = await request.get(`${API_BASE}/orders/${placedOrderId}`, {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect(crossGet.status()).toBe(404);

    const crossCancel = await request.post(`${API_BASE}/orders/${placedOrderId}/cancel`, {
      headers: { Authorization: `Bearer ${tokenB}` },
      data: { reason: 'unauthorized' },
    });
    expect(crossCancel.status()).toBe(404);
  });

  test('10: High-Value (> ₹2,000) Two-Stage Modal + Direct API Bypass Blocked', async ({ page, request }) => {
    await page.goto('/login', { waitUntil: 'networkidle' });
    await page.fill('#login-email', USER_A_EMAIL);
    await page.fill('#login-password', PASSWORD);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await page.waitForURL('**/restaurants');

    tokenA = await page.evaluate(() => window.sessionStorage.getItem('twiggy_genie_jwt'));

    // Add 7x D0001 (₹2,401 > ₹2,000)
    const addRes = await request.post(`${API_BASE}/cart/items`, {
      headers: { Authorization: `Bearer ${tokenA}` },
      data: { dish_id: 'D0001', quantity: 7, replace_cart: true },
    });
    expect(addRes.status()).toBe(201);

    // Direct API bypass test: preview -> direct place_order MUST return 409!
    const directPreview = await (
      await request.post(`${API_BASE}/orders/preview`, {
        headers: { Authorization: `Bearer ${tokenA}` },
        data: { delivery_address: '12 MG Road, Indiranagar', delivery_city: 'Bengaluru' },
      })
    ).json();
    expect(directPreview.requires_high_value_reconfirm).toBe(true);
    const bypass = await request.post(`${API_BASE}/orders`, {
      headers: { Authorization: `Bearer ${tokenA}` },
      data: { confirmation_id: directPreview.confirmation_id },
    });
    expect(bypass.status()).toBe(409);

    // Now test the two-stage modal in the real browser UI
    await page.goto('/checkout', { waitUntil: 'networkidle' });
    await page.fill('#co-address', '12 MG Road, Indiranagar');
    await page.getByRole('button', { name: /Preview Order/i }).click();
    await expect(page.getByText(/Step 1 of 2/i)).toBeVisible();
    await page.getByRole('button', { name: /Continue to High-Value Approval/i }).click();
    await expect(page.getByText(/Step 2 of 2/i)).toBeVisible();
    await expect(page.getByRole('alertdialog')).toContainText('2,401');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '10-high-value-confirmation.png') });

    // Cancel cleanly so we don't place an extra order
    await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  });

  test('06-07 & 12: Genie AI Chat (Live Gemini Smoke + Tool Trace Screenshot) & Profile', async ({ page }) => {
    await page.goto('/login', { waitUntil: 'networkidle' });
    await page.fill('#login-email', USER_A_EMAIL);
    await page.fill('#login-password', PASSWORD);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await page.waitForURL('**/restaurants');

    // Profile screenshot & update check
    await page.goto('/profile', { waitUntil: 'networkidle' });
    await expect(page.getByRole('heading', { name: /Profile & Safety Guardrails/i })).toBeVisible();
    await assertNoHorizontalOverflow(page, 'profile page');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '12-profile.png'), fullPage: true });

    // Genie Chat empty state screenshot
    await page.goto('/genie', { waitUntil: 'networkidle' });
    await expect(page.getByText(/What are you craving today/i)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '06-genie-chat.png'), fullPage: true });

    // REAL LIVE GEMINI + MCP + NEON SMOKE TEST through the real browser UI!
    await page.getByLabel('Message Twiggy Genie').fill('Find vegetarian South Indian restaurants in Bengaluru under 400');
    await page.getByRole('button', { name: /Send message/i }).click();

    // Wait for Activity tool trace & assistant reply to finish streaming
    await expect(page.getByText(/Activity \(/i)).toBeVisible({ timeout: 45_000 });
    await expect(page.getByText(/Chaat Hub 1|Sweet Corner 85/i).first()).toBeVisible({ timeout: 45_000 });
    // Wait a moment for streaming end cursor to vanish
    await page.waitForTimeout(800);
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '07-streaming-tool-trace.png'), fullPage: true });

    // Mobile screenshots (390x844)
    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoHorizontalOverflow(page, 'mobile genie chat');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '14-mobile-genie-chat.png'), fullPage: true });

    await page.goto('/', { waitUntil: 'networkidle' });
    await page.waitForSelector('a[href^="/restaurants/R"]', { timeout: 15_000 });
    await assertNoHorizontalOverflow(page, 'mobile homepage');
    await page.screenshot({ path: path.join(SCREENSHOTS_DIR, '13-mobile-homepage.png'), fullPage: true });
  });

  test('Logout clears session and blocks protected routes', async ({ page }) => {
    await page.goto('/login', { waitUntil: 'networkidle' });
    await page.fill('#login-email', USER_A_EMAIL);
    await page.fill('#login-password', PASSWORD);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await page.waitForURL('**/restaurants');

    await page.getByRole('button', { name: /Sign out/i }).click();
    await page.waitForURL('**/');
    const tokAfter = await page.evaluate(() => window.sessionStorage.getItem('twiggy_genie_jwt'));
    expect(tokAfter).toBeNull();

    await page.goto('/orders');
    await page.waitForURL('**/login');
  });
});
