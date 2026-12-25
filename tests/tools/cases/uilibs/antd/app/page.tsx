'use client'

import { App, Button, DatePicker, Empty, Flex, Form, Input, Modal, Select, Table, Tag } from 'antd'
import dayjs, { type Dayjs } from 'dayjs'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { rows, states, teams, type Row } from '@/lib/rows'

const all = '全部状态'
type Values = { item: string; team: string; day: Dayjs }

export default function Page() {
  const [state, setState] = useState(all)
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<Values>()
  const { message } = App.useApp() // 不用 message.success(…)：那一种拿不到 ConfigProvider 里的颜色和随机数
  const router = useRouter()
  return (
    <main data-main>
      <h1>办公用品申领</h1>
      <Flex gap="small" wrap style={{ marginBottom: 16 }}>
        <Select aria-label="状态" value={state} onChange={setState} options={[all, ...states].map((value) => ({ value, label: value }))} />
        <Button onClick={() => router.refresh()}>刷新</Button>
        <Button type="primary" onClick={() => setOpen(true)}>申领用品</Button>
      </Flex>
      <Table<Row>
        rowKey="id"
        dataSource={rows.filter((row) => state === all || row.state === state)}
        scroll={{ x: 'max-content' }}
        pagination={{ pageSize: 10, showSizeChanger: false }}
        locale={{ emptyText: <Empty description="没有这种状态的申领" /> }}
        columns={[
          { title: '单号', dataIndex: 'id', render: (id: string) => <a id={id} href={`#${id}`}>{id}</a> },
          { title: '物品', dataIndex: 'item' },
          { title: '部门', dataIndex: 'team' },
          { title: '领用日期', dataIndex: 'day', render: (day: string) => dayjs(day).format('YYYY年M月D日') },
          { title: '状态', dataIndex: 'state', render: (value: string) => <Tag>{value}</Tag> },
        ]}
      />
      <Modal title="申领用品" open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} okText="提交" cancelText="取消">
        <Form form={form} layout="vertical" onFinish={() => { setOpen(false); form.resetFields(); void message.success('已提交') }}>
          <Form.Item label="物品" name="item" rules={[{ required: true, message: '写上要领什么' }]}><Input /></Form.Item>
          <Form.Item label="部门" name="team" rules={[{ required: true, message: '选一个部门' }]}>
            <Select placeholder="选部门" options={teams.map((value) => ({ value, label: value }))} />
          </Form.Item>
          <Form.Item label="领用日期" name="day" rules={[{ required: true, message: '选一个日期' }]}>
            <DatePicker format="YYYY年M月D日" placeholder="选日期" defaultPickerValue={dayjs('2026-12-01')} />
          </Form.Item>
        </Form>
      </Modal>
    </main>
  )
}
