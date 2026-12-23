import { expect, test } from 'vitest';
import { GET, POST } from '../../app/api/rooms/route';

process.env.ROOMS_FILE = `/tmp/rooms-${process.pid}.json`;
const post = (body: unknown) =>
  POST(new Request('http://x/api/rooms', { method: 'POST', body: JSON.stringify(body) }));

test('stores a room', async () => {
  const res = await post({ name: 'Blue' });
  expect(res.status).toBe(201);
  expect(await (await GET()).json()).toEqual([{ id: 1, name: 'Blue' }]);
});
