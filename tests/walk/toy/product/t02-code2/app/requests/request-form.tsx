'use client'

import { useState } from 'react'

export function RequestForm({ item }: { item: string }) {
  const [message, setMessage] = useState('')

  async function submit(form: FormData) {
    const response = await fetch('/api/requests', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ item, quantity: Number(form.get('quantity')) }),
    })
    const body = await response.json()
    if (response.status === 201) setMessage(`申领成功，还剩 ${body.left} 支`)
    else if (response.status === 409) setMessage(`库存不够，只剩 ${body.left} 支`)
    else setMessage('数量要在 1 到 99 之间')
  }

  return (
    <form action={submit}>
      <label htmlFor="quantity">数量</label>{' '}
      <input id="quantity" name="quantity" type="number" min={1} max={99} defaultValue={1} required />{' '}
      <button type="submit">提交申领</button>
      <p role="status">{message}</p>
    </form>
  )
}
