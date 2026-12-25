import type { Permissions } from '../permissions.ts'

export default {
  listRequests: ['员工', '主管'],
  createRequest: ['员工', '主管'],
  getRequest: ['员工', '主管'],
} satisfies Permissions
