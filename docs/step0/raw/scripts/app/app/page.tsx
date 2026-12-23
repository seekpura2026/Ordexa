'use client';
import { useState } from 'react';

export default function Page() {
  const [open, setOpen] = useState(false);
  const [rooms, setRooms] = useState<string[]>([]);
  async function save(form: FormData) {
    const name = String(form.get('name'));
    const res = await fetch('/api/rooms', { method: 'POST', body: JSON.stringify({ name }) });
    if (res.ok) { setRooms([...rooms, name]); setOpen(false); }
  }
  return (
    <main>
      <h1>Rooms</h1>
      <button id="open" onClick={() => setOpen(true)}>Add room</button>
      <ul>{rooms.map((r) => <li key={r}>{r}</li>)}</ul>
      {open && (
        <div role="dialog" aria-modal="true" aria-label="Add room">
          <form action={save}><label>Name <input name="name" /></label><button>Save</button></form>
        </div>
      )}
    </main>
  );
}
