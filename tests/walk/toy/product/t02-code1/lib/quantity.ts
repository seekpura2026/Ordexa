/** 一次申领 1 到 99 的整数，别的都不收。 */
export function parseQuantity(input: unknown): number | null {
  return typeof input === 'number' && Number.isInteger(input) && input >= 1 && input <= 99 ? input : null
}
