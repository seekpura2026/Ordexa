import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { dirname } from 'node:path';

const file = () => process.env.ROOMS_FILE ?? 'data/rooms.json';
export type Room = { id: number; name: string };

export function listRooms(): Room[] {
  return existsSync(file()) ? JSON.parse(readFileSync(file(), 'utf8')) : [];
}

export function addRoom(name: string): Room {
  const rooms = listRooms();
  const room = { id: rooms.length + 1, name };
  mkdirSync(dirname(file()), { recursive: true });
  writeFileSync(file(), JSON.stringify([...rooms, room]));
  return room;
}
