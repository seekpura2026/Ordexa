'use client'

import { useRouter } from 'next/navigation'
import { useState, type FormEvent } from 'react'
import { zhCN } from 'react-day-picker/locale'
import { Button } from '@/components/ui/button'
import { Calendar } from '@/components/ui/calendar'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { toast } from '@/components/ui/toast'
import { chinese, rows, states, teams } from '@/lib/rows'

const SIZE = 10
const all = '全部状态'

export default function Page() {
  const [state, setState] = useState(all)
  const [at, setAt] = useState(0)
  const [open, setOpen] = useState(false)
  const router = useRouter()
  const found = rows.filter((row) => state === all || row.state === state)
  const pages = Math.ceil(found.length / SIZE)
  return (
    <main data-main>
      <h1 className="mb-4 text-xl font-semibold">办公用品申领</h1>
      <div className="mb-4 flex flex-wrap gap-2">
        <Select value={state} onValueChange={(value) => { setState(value ?? all); setAt(0) }}>
          <SelectTrigger aria-label="状态"><SelectValue /></SelectTrigger>
          <SelectContent alignItemWithTrigger={false} role="dialog" aria-label="状态的选项">{[all, ...states].map((one) => <SelectItem key={one} value={one}>{one}</SelectItem>)}</SelectContent>
        </Select>
        <Button variant="outline" onClick={() => router.refresh()}>刷新</Button>
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger render={<Button />}>申领用品</DialogTrigger>
          <DialogContent>
            <DialogHeader><DialogTitle>申领用品</DialogTitle></DialogHeader>
            <Request done={() => { setOpen(false); toast.add({ type: 'success', title: '已提交' }) }} />
          </DialogContent>
        </Dialog>
      </div>
      <Table>
        <TableHeader><TableRow>{['单号', '物品', '部门', '领用日期', '状态'].map((name) => <TableHead key={name}>{name}</TableHead>)}</TableRow></TableHeader>
        <TableBody>
          {found.slice(at * SIZE, (at + 1) * SIZE).map((row) => (
            <TableRow key={row.id}>
              <TableCell>{row.id}</TableCell><TableCell>{row.item}</TableCell><TableCell>{row.team}</TableCell>
              <TableCell>{chinese(new Date(`${row.day}T00:00`))}</TableCell><TableCell>{row.state}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {found.length === 0 && <p className="py-8 text-center text-muted-foreground">没有这种状态的申领</p>}
      {pages > 1 && (
        <nav aria-label="翻页" className="mt-4 flex items-center justify-end gap-2">
          <Button variant="outline" disabled={at === 0} onClick={() => setAt(at - 1)}>上一页</Button>
          <span>第 {at + 1} 页，共 {pages} 页</span>
          <Button variant="outline" disabled={at === pages - 1} onClick={() => setAt(at + 1)}>下一页</Button>
        </nav>
      )}
    </main>
  )
}

function Request({ done }: { done: () => void }) {
  const [day, setDay] = useState<Date>()
  const [picking, setPicking] = useState(false)
  const [wrong, setWrong] = useState<{ item?: string; team?: string; day?: string }>({})
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const next = { item: values.get('item') ? undefined : '写上要领什么', team: values.get('team') ? undefined : '选一个部门', day: day ? undefined : '选一个日期' }
    setWrong(next)
    if (!next.item && !next.team && !next.day) done()
  }
  return (
    <form noValidate onSubmit={submit}>
      <FieldGroup>
        <Field data-invalid={!!wrong.item}>
          <FieldLabel htmlFor="item">物品</FieldLabel>
          <Input id="item" name="item" aria-invalid={!!wrong.item} aria-describedby="item-error" />
          <FieldError id="item-error">{wrong.item}</FieldError>
        </Field>
        <Field data-invalid={!!wrong.team}>
          <FieldLabel htmlFor="team">部门</FieldLabel>
          <Select name="team">
            <SelectTrigger id="team" aria-invalid={!!wrong.team} aria-describedby="team-error"><SelectValue placeholder="选部门" /></SelectTrigger>
            <SelectContent alignItemWithTrigger={false} role="dialog" aria-label="部门的选项">{teams.map((one) => <SelectItem key={one} value={one}>{one}</SelectItem>)}</SelectContent>
          </Select>
          <FieldError id="team-error">{wrong.team}</FieldError>
        </Field>
        <Field data-invalid={!!wrong.day}>
          <FieldLabel htmlFor="day">领用日期</FieldLabel>
          <Popover open={picking} onOpenChange={setPicking}>
            <PopoverTrigger render={<Button id="day" type="button" variant="outline" aria-invalid={!!wrong.day} aria-describedby="day-error" />}>{day ? chinese(day) : '选日期'}</PopoverTrigger>
            <PopoverContent aria-label="选日期" className="w-auto">
              <Calendar mode="single" locale={zhCN} defaultMonth={new Date(2026, 11)} selected={day} onSelect={(one) => { setDay(one); setPicking(false) }} />
            </PopoverContent>
          </Popover>
          <FieldError id="day-error">{wrong.day}</FieldError>
        </Field>
      </FieldGroup>
      <DialogFooter className="mt-4"><Button type="submit">提交</Button></DialogFooter>
    </form>
  )
}
