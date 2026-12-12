# References, OPEN items, external items and exclusions: which one?

Sources often point at things that are not in them: "详见第 10.1 节", "见图 F4", "按财务规范",
a missing attachment. Choose the entry by what the text is:

| The text… | Write | Why |
|---|---|---|
| points at content outside the given sources (another chapter, figure, document) | `reference` | records the pointer honestly; it is not a requirement |
| leaves a question the owner must answer | `open` (+ `assumption` to move on) | blocks the tasks it touches until answered or assumed |
| names a service or integration the product talks to (SMTP, payment gateway, SSO) | `external` | tracks NOT_CONFIGURED / SANDBOX / LIVE_VERIFIED |
| is not a requirement at all (background, history, non-goals) | `exclusion` | removes the block from coverage, with a reason the owner sees |

The block that contains the pointer still needs coverage: usually the requirement it belongs
to cites it. Write the reference in addition; never invent the missing content.

## Reference fields

```
{"kind":"reference","text":"状态流转见第 10.1 节","target":"第 10.1 节 订单状态机","on":["R-0004"],"blocking":true}
```

- `text`* quotes the source sentence; `target`* says what it points to.
- `on`: requirements it affects (IDs, a module name, or `"*"` for the whole project).
- `blocking` (default false): a blocking reference with status MISSING blocks the tasks of
  those requirements, like a blocking OPEN.
- `status`: `MISSING` (default) or `PROVIDED`. When the owner supplies the content, register it
  with `ordexa intake add` and update the reference: `{"id":"RF-0001","status":"PROVIDED"}`.

References appear in their own section of SCOPE.md and on the task cards they affect. They are
not requirements: they need no scenarios and are not counted in coverage.
