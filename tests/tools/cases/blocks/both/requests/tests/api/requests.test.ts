import { expect, test } from 'vitest'
import { api } from '../support/api'
import { tryEveryRole } from '../support/roles'

test('B-401 员工提一张申请，自己看得到，行政进不去', async () => {
  const made = await api.as('员工').post('/api/requests', { item: 'A4 纸', quantity: 5 })
  expect(made).toMatchObject({ status: 201, body: { item: 'A4 纸', quantity: 5 } })
  expect((await api.as('员工').get(`/api/requests/${made.body.id}`)).body).toMatchObject({ item: 'A4 纸' })
  expect((await api.as('行政').get('/api/requests')).status).toBe(403)
})

test('B-402 申领的接口，每个角色能不能进，和接口表一样', async () => {
  await tryEveryRole(['login', 'listRequests', 'createRequest', 'getRequest'])
})
