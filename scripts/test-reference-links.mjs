import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import puppeteer from 'puppeteer'
import yaml from 'js-yaml'

const site = process.env.SITE_URL || 'http://127.0.0.1:5173'
const refs = yaml.load(readFileSync('public/data/tyler-procko.yaml', 'utf8')).references
const browser = await puppeteer.launch({ headless: true })
try {
  const page = await browser.newPage()
  page.on('pageerror', error => console.error(error.message))
  await page.setViewport({ width: 1440, height: 1000 })
  console.log('Checking CV preview and PDF...')
  await page.goto(`${site}/cv`, { waitUntil: 'networkidle0' })
  await page.waitForSelector('a[download][href^="blob:"]', { timeout: 60000 })
  for (const ref of refs) {
    const found = await page.$$eval('h2', (headings, name) => [...headings
      .find(h => h.textContent.trim() === 'References').parentElement.querySelectorAll('a')]
      .filter(a => a.textContent.trim() === name)
      .map(a => ({ url: a.href, color: getComputedStyle(a).color })), ref.name)
    assert.deepEqual(found, [{ url: ref.url, color: 'rgb(26, 107, 191)' }])
  }
  const pdf = await page.$eval('a[download]', async a =>
    Array.from(new Uint8Array(await (await fetch(a.href)).arrayBuffer())))
  const pdfText = Buffer.from(pdf).toString('latin1')
  writeFileSync(join(tmpdir(), 'procko-cv-references.pdf'), Buffer.from(pdf))
  assert.ok(pdfText.startsWith('%PDF'))
  for (const ref of refs) {
    assert.ok(pdfText.includes(`/URI (${ref.url})`), `PDF link missing: ${ref.name}`)
  }
  const constantine = await page.$$eval('a', links => links
    .find(a => a.textContent.trim() === 'Constantine Nicolaidis').parentElement.parentElement.textContent)
  assert.ok(constantine.includes('CEO, Apacen'))
  assert.ok(!constantine.includes('@'))

  const layout = await page.$$eval('h2', headings => {
    const grid = headings.find(h => h.textContent.trim() === 'References').nextElementSibling
    return [...grid.children].map(card => {
      const rect = card.getBoundingClientRect()
      return { x: rect.x, y: rect.y, width: rect.width, align: getComputedStyle(card).textAlign }
    })
  })
  assert.ok(layout.every(card => card.y === layout[0].y), 'All four references share one row')
  assert.ok(layout.every(card => card.align === 'left'))
  const heading = await page.$$eval('h2', headings => {
    const rect = headings.find(h => h.textContent.trim() === 'References').getBoundingClientRect()
    return { left: rect.left, right: rect.right }
  })
  assert.ok(Math.abs(layout[0].x - heading.left) < 1, 'No left inset')
  assert.ok(Math.abs(layout.at(-1).x + layout.at(-1).width - heading.right) < 1, 'No right inset')
  const referenceSection = await page.evaluateHandle(() => [...document.querySelectorAll('h2')]
    .find(h => h.textContent.trim() === 'References').parentElement)
  await referenceSection.screenshot({ path: join(tmpdir(), 'procko-cv-references-desktop.png') })

  await page.setViewport({ width: 375, height: 812 })
  const mobile = await page.$$eval('h2', headings => {
    const grid = headings.find(h => h.textContent.trim() === 'References').nextElementSibling
    return [...grid.children].map(card => {
      const rect = card.getBoundingClientRect()
      return { x: rect.x, y: rect.y, right: rect.right }
    })
  })
  assert.ok(mobile.every((card, i) => card.x >= 0 && card.right <= 375 && (!i || card.y > mobile[i - 1].y)), 'Mobile references stack without overflow')
  await referenceSection.screenshot({ path: join(tmpdir(), 'procko-cv-references-mobile.png') })

  console.log('Checking legacy CV...')
  await page.goto(`${site}/legacy/cv.html`, { waitUntil: 'networkidle0' })
  const legacy = await page.$$eval('#references h3 a', links => links.map(a => ({
    name: a.textContent.trim(), url: a.href, color: getComputedStyle(a).color,
  })))
  assert.deepEqual(legacy, refs.map(r => ({ name: r.name, url: r.url, color: 'rgb(15, 122, 252)' })))
  assert.equal(await page.$$eval('#references a[href="mailto:"]', links => links.length), 0)

  console.log('Checking résumé...')
  await page.goto(`${site}/resume`, { waitUntil: 'networkidle0' })
  assert.ok(!(await page.evaluate(() => document.body.innerText)).includes('Constantine Nicolaidis'))
  console.log('CV reference links, PDF annotations, optional email, legacy CV, and résumé checks passed.')
} finally {
  await browser.close()
}
