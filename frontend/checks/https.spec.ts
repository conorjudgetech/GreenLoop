import { expect, report, test } from './app'

test('plain HTTP is sent on to HTTPS', async ({ request, baseURL }) => {
  const { hostname } = new URL(baseURL!)
  const answer = await request.get(`http://${hostname}/api/health`, { maxRedirects: 0 })
  expect([301, 302, 307, 308]).toContain(answer.status())
  expect(new URL(answer.headers().location)).toMatchObject({ protocol: 'https:', hostname, pathname: '/api/health' })
  report(`HTTPS: http://${hostname} answers ${answer.status()} and sends the browser to https.`)
})
