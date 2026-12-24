export async function GET(): Promise<Response> {
  return Response.json({ status: 'todo' }, { status: 501 })
}
