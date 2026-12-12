// What a visitor does on the website, checked by outcome (booking status, cards, errors),
// never by SkyDesk's exact wording. The model is scripted (src/skydesk/scripted.py), so the
// real API, tools, rules and confirmation guard run; only the model's choices are fixed.
//
// Demo customers and their bookings (fresh copy of airline_clean every run):
//   Mia   mia_li_3668        HKEG34 business (cancel allowed), AIXC49 basic economy, no
//                            insurance (cancel refused); 4WQ150 belongs to someone else
//   Raj   raj_sanchez_7340   MZDDS4 business; Q69X3R economy, 0 bags
//   Amelia amelia_rossi_1297 F48YRY business
import { expect, type Page, test } from '@playwright/test'

async function loginAs(page: Page, userId: string) {
  await page.goto('/')
  await page.getByTestId(`demo-${userId}`).click()
  await expect(page.getByTestId('chat-input')).toBeVisible()
  await expect(page.getByTestId('bookings-panel')).not.toContainText('Loading')
}

async function send(page: Page, text: string) {
  const replies = page.locator('[data-testid="message"][data-role="skydesk"]')
  const before = await replies.count()
  await page.getByTestId('chat-input').fill(text)
  await page.getByTestId('send').click()
  await expect(replies).toHaveCount(before + 1)  // waits for SkyDesk's reply
  await expect(page.getByTestId('thinking')).toHaveCount(0)
  return replies.nth(before)  // this reply, even after later ones arrive (last() would move)
}

const booking = (page: Page, id: string) => page.getByTestId(`booking-${id}`)

test.describe('login page', () => {
  test('shows the demo banner and logs in a demo customer with one click', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByTestId('demo-banner')).toContainText('nothing is real')
    await loginAs(page, 'mia_li_3668')
    await expect(page.getByTestId('customer-name')).toHaveText('Mia')
    await expect(page.getByTestId('demo-banner')).toBeVisible()
    for (const id of ['HKEG34', 'AIXC49', 'NO6JO3']) await expect(booking(page, id)).toBeVisible()
    await expect(page.getByTestId('payment-methods')).toBeVisible()
  })

  test('a new account can sign up, log out and log back in', async ({ page }) => {
    const email = `e2e.${Date.now()}@example.com`
    await page.goto('/')
    await page.getByTestId('tab-signup').click()
    const form = page.getByTestId('signup-form')
    await form.locator('input[name=first_name]').fill('Test')
    await form.locator('input[name=last_name]').fill('Person')
    await form.locator('input[name=email]').fill(email)
    await form.locator('input[name=dob]').fill('1990-01-01')
    await form.locator('input[name=password]').fill('a long password')
    await page.getByTestId('submit').click()
    await expect(page.getByTestId('customer-name')).toHaveText('Test')
    await expect(page.getByTestId('bookings-panel')).toContainText('No bookings yet')

    await page.getByTestId('logout').click()
    await page.getByTestId('tab-login').click()
    await page.getByTestId('login-form').locator('input[name=email]').fill(email)
    await page.getByTestId('login-form').locator('input[name=password]').fill('a long password')
    await page.getByTestId('submit').click()
    await expect(page.getByTestId('customer-name')).toHaveText('Test')
  })

  test('a wrong password is refused with a plain error', async ({ page }) => {
    await page.goto('/')
    await page.getByTestId('tab-login').click()
    await page.getByTestId('login-form').locator('input[name=email]').fill('mia.li3818@example.com')
    await page.getByTestId('login-form').locator('input[name=password]').fill('not the password')
    await page.getByTestId('submit').click()
    await expect(page.getByTestId('error')).toHaveText('Wrong email or password')
    await expect(page.getByTestId('chat-input')).toHaveCount(0)
  })
})

test.describe('Confirm button', () => {
  test('a change only happens after Confirm, and the bookings panel shows it', async ({ page }) => {
    await loginAs(page, 'mia_li_3668')
    const reply = await send(page, 'Please cancel HKEG34')
    const card = reply.getByTestId('confirm-card')
    await expect(card).toHaveAttribute('data-state', 'open')
    await expect(card).toContainText('Cancel booking HKEG34')
    await expect(card).toContainText('Refund: $')
    await expect(booking(page, 'HKEG34')).toHaveAttribute('data-status', 'active')

    await card.getByTestId('confirm-button').click()
    await expect(card).toHaveAttribute('data-state', 'confirmed')
    await expect(page.locator('[data-testid="message"][data-role="skydesk"]').last())
      .toContainText('Done')
    await expect(booking(page, 'HKEG34')).toHaveAttribute('data-status', 'cancelled')
    await expect(booking(page, 'HKEG34')).toContainText('Just changed')
  })

  test('"No, don\'t" changes nothing and tells SkyDesk', async ({ page }) => {
    await loginAs(page, 'raj_sanchez_7340')
    const card = (await send(page, 'cancel MZDDS4')).getByTestId('confirm-card')
    await card.getByTestId('decline-button').click()
    await expect(card).toHaveAttribute('data-state', 'declined')
    await expect(page.locator('[data-testid="message"][data-role="customer"]').last())
      .toHaveText("No, don't make that change.")
    await expect(page.getByTestId('thinking')).toHaveCount(0)
    await expect(booking(page, 'MZDDS4')).toHaveAttribute('data-status', 'active')
  })

  test('typing a new message makes an open card expire', async ({ page }) => {
    await loginAs(page, 'amelia_rossi_1297')
    const card = (await send(page, 'cancel F48YRY')).getByTestId('confirm-card')
    await send(page, 'actually, wait')
    await expect(card).toHaveAttribute('data-state', 'expired')
    await expect(card.getByTestId('confirm-button')).toHaveCount(0)
    await expect(booking(page, 'F48YRY')).toHaveAttribute('data-status', 'active')
  })

  test('adding a bag goes through the card too', async ({ page }) => {
    await loginAs(page, 'raj_sanchez_7340')
    await expect(booking(page, 'Q69X3R')).toContainText('0 bags')
    const card = (await send(page, 'one more bag on Q69X3R')).getByTestId('confirm-card')
    await expect(card).toContainText('Checked bags in total: 1')
    await card.getByTestId('confirm-button').click()
    await expect(booking(page, 'Q69X3R')).toContainText('1 bag')
  })
})

test.describe('rules and privacy', () => {
  test('a change the rules forbid gets no Confirm card', async ({ page }) => {
    await loginAs(page, 'mia_li_3668')
    const reply = await send(page, 'cancel AIXC49')
    await expect(reply).toContainText("can't")
    await expect(reply.getByTestId('confirm-card')).toHaveCount(0)
    await expect(booking(page, 'AIXC49')).toHaveAttribute('data-status', 'active')
  })

  test("another customer's booking looks like it doesn't exist", async ({ page }) => {
    await loginAs(page, 'mia_li_3668')
    await expect(await send(page, 'show 4WQ150')).toContainText('not found')
    await expect(booking(page, '4WQ150')).toHaveCount(0)
  })
})

test.describe('chat page', () => {
  test('the message box stops at 1000 characters and shows the count', async ({ page }) => {
    await loginAs(page, 'mia_li_3668')
    const input = page.getByTestId('chat-input')
    await input.fill('x'.repeat(799))
    await expect(page.getByTestId('char-count')).toHaveCount(0)
    await input.fill('x'.repeat(1200))
    await expect(input).toHaveValue('x'.repeat(1000))
    await expect(page.getByTestId('char-count')).toHaveText('1000/1000')
  })

  test('"New chat" starts over', async ({ page }) => {
    await loginAs(page, 'mia_li_3668')
    await send(page, 'hello')
    await expect(page.getByTestId('message')).toHaveCount(2)
    await page.getByTestId('new-chat').click()
    await expect(page.getByTestId('message')).toHaveCount(0)
  })

  test('an expired login goes back to the login page with a notice', async ({ page }) => {
    await loginAs(page, 'mia_li_3668')
    await page.evaluate(() => sessionStorage.setItem('skydesk-session',
      JSON.stringify({ token: 'not-a-real-token', name: 'Mia' })))
    await page.reload()
    await expect(page.getByTestId('login-notice')).toContainText('expired')
  })
})
