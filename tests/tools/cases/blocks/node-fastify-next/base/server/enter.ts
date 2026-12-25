import type { FastifyReply, FastifyRequest } from 'fastify'
import { whoIs, type Staff } from '../lib/who.ts'
import { refuse } from './permissions.ts'

/** 写在接口的 onRequest 里：不该进的，读参数之前就回去。 */
export const enter = (operation: string) => async (request: FastifyRequest, reply: FastifyReply) => {
  const who = await whoIs(request.headers.cookie)
  const no = refuse(operation, who?.role)
  if (no) return reply.code(no).send({ error: 'no' })
  Object.assign(request, { who })
}
export const whoOf = (request: FastifyRequest) => (request as unknown as { who: Staff }).who
