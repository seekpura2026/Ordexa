# References, OPEN items, external items and exclusions: which one?

Sources often point at things that are not in them: "详见第 4.2 节", "见附录 B 的罚款表", a missing
attachment. Choose the entry by what the text is:

| The text… | Write | Why |
|---|---|---|
| points at content outside the given sources | `reference` | records the pointer honestly; it is not a requirement |
| leaves a question the owner must answer | `open` (+ `assumption` to move on) | blocks the tasks it touches until answered or assumed |
| names a service the product talks to (mail, payment, single sign-on) | `external` | tracks NOT_CONFIGURED / SANDBOX / LIVE_VERIFIED |
| is not a requirement at all (background, history, non-goals) | `exclusion` | accounts for the block, with a reason the owner sees |

## Coverage

A block is accounted for when a requirement, a reference, an OPEN or a conflict cites it in `blocks`,
or when an exclusion covers it (E05). SCOPE.md counts each block once: cited by requirements, then
references, then OPEN items and conflicts; then excluded; then uncovered.

## Reference fields

```
{"kind":"reference","text":"罚款标准见附录 B","target":"附录 B 罚款表","on":["R-0004"],"blocks":["prd#7a42d9e0@d1f08b33"],"blocking":true}
```

- `text`* quotes the source sentence; `target`* says what it points to.
- `blocks`: the blocks that hold the pointer; they then count as covered.
- `on`: requirements it affects (IDs, a module name, or `"*"`).
- `blocking` (default false): a blocking reference with status MISSING blocks the tasks of those
  requirements, unless a confirmed assumption covers it.
- `status`: MISSING (default) or PROVIDED. When the content arrives, register it with
  `ordexa intake add` and set `{"id":"RF-0001","status":"PROVIDED"}`.

When the owner gives an interim answer for missing content, record a decision with their words.
If the content is still missing, add an assumption that covers the reference. Never flip
`blocking` yourself to get past a missing reference.
