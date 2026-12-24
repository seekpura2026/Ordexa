export async function GET(): Promise<Response> {
  return Response.json({ error: 'todo' }, { status: 501 })
}

export async function POST(_request: Request): Promise<Response> {
  return Response.json({ error: 'todo' }, { status: 501 })
}
