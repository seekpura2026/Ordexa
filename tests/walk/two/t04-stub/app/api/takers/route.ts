export async function GET(): Promise<Response> {
  return Response.json({ error: 'todo' }, { status: 501 })
}
