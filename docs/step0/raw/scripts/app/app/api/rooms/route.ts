import { addRoom, listRooms } from '../../../src/rooms';

export const dynamic = 'force-dynamic';

export async function GET() {
  return Response.json(listRooms());
}

export async function POST(request: Request) {
  const { name } = await request.json();
  if (!name) return Response.json({ error: 'NAME_REQUIRED' }, { status: 400 });
  return Response.json(addRoom(name), { status: 201 });
}
