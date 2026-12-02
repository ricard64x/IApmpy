import test from 'node:test'
import assert from 'node:assert/strict'
import { authorizationPresentation } from '../src/utils/securityAuthorization.js'

test('unqueried #41 never claims a missing approved domain', () => {
  const state = authorizationPresentation({}, 41)
  assert.equal(state.label, 'Autorización pendiente de verificar')
  assert.equal(state.consulted, false)
  assert.equal(state.missingDomain, false)
})

test('old Sin consultar response stays pending even with empty approved_domain', () => {
  const state = authorizationPresentation({
    authorization_status: 'Sin consultar', approved_domain: '', approved: false,
  }, 41)
  assert.equal(state.missingDomain, false)
  assert.equal(state.label, 'Autorización pendiente de verificar')
})

test('only signed backend verified response triggers missing domain notice', () => {
  const state = authorizationPresentation({
    authorization_verification: 'consulted', authorization_issue: 'missing_approved_domain',
    authorization_status: 'pendiente_o_revocada', approved_domain: '', approved: false,
  }, 41)
  assert.equal(state.missingDomain, true)
  assert.equal(state.shortLabel, 'Sin dominio aprobado')
})

test('verified matching approved scope authorizes checks', () => {
  const state = authorizationPresentation({
    authorization_verification: 'consulted', approved_domain: 'example.com', approved: true,
  }, 41)
  assert.equal(state.consulted, true)
  assert.equal(state.missingDomain, false)
  assert.equal(state.label, 'Autorizada')
})

test('consulted scope but no administrator approval stays pending', () => {
  const state = authorizationPresentation({
    authorization_verification: 'consulted', approved_domain: 'example.com', approved: false,
  }, 41)
  assert.equal(state.label, 'Pendiente de aprobación en Ñandutest')
})

test('no task linked does not imply domain failure', () => {
  const state = authorizationPresentation({}, null)
  assert.equal(state.label, 'Sin vincular')
  assert.equal(state.missingDomain, false)
})
