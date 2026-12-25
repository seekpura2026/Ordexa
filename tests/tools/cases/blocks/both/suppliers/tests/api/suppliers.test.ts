import { expect, test } from 'vitest'
import { api } from '../support/api'
import { tryEveryRole } from '../support/roles'

test('B-411 行政加一家供应商，列表里读得到', async () => {
  expect((await api.as('行政').post('/api/suppliers', { name: '晨光文具批发部' })).status).toBe(201)
  expect((await api.as('行政').get('/api/suppliers')).body.items).toMatchObject([{ name: '晨光文具批发部' }])
})

test('B-412 供应商的接口，每个角色能不能进，和接口表一样', async () => {
  await tryEveryRole(['listSuppliers', 'createSupplier'])
})
