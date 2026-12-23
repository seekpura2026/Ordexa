'use client';
import { useState } from 'react';

// Known violations: an image without alt on load; an unlabelled input only in the open dialog.
export default function Bad() {
  const [open, setOpen] = useState(false);
  return (
    <main>
      <h1>Bad</h1>
      <img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width="10" height="10" />
      <button id="open" onClick={() => setOpen(true)}>Open</button>
      {open && <div role="dialog" aria-modal="true" aria-label="Form"><input name="x" /></div>}
    </main>
  );
}
