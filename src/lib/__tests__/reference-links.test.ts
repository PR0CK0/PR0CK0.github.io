import { expect, it } from 'vitest'
import { buildCVData } from '../cv-data'
import { PersonSchema, ReferenceSchema } from '../schema'

it('preserves reference profile links through validation and CV generation', () => {
  const reference = {
    id: 'ref/example',
    name: 'Example Reference',
    title: 'Professor',
    organization: 'University',
    email: 'reference@example.org',
    url: 'https://www.linkedin.com/in/example-reference/',
  }
  const person = PersonSchema.parse({ id: 'person/test', name: 'Test', references: [reference] })
  const references = buildCVData(person, '2026-12-07').sections
    .find(section => section.header === 'References')?.references

  expect(references).toEqual([expect.objectContaining({
    name: reference.name,
    title: reference.title,
    organization: reference.organization,
    email: reference.email,
    url: reference.url,
  })])
})

it('allows a reference without a profile link', () => {
  const reference = { id: 'ref/plain', name: 'Unlinked Reference' }
  expect(ReferenceSchema.parse(reference)).toEqual(reference)
})
