export type Item = { id: string; item: string; quantity: number; name: string }

/** 一次领 50 件以上的算大宗，提交前要再问一遍，列表里标出来。 */
export const isBulk = (quantity: number) => quantity >= 50

/** 列表每行要显示的字。 */
export const row = (one: Item) => ({ ...one, amount: `${one.quantity} 件`, bulk: isBulk(one.quantity) })
