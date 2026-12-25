/** 几块业务都要登记的东西，一块一个文件；这里把它们并成一张表。
 *  files 是 {文件: 它的内容}，每个文件 export default {名字: …}。两个文件登记了同一个名字，当场报错，说清是哪两个。 */
export function collect<T>(what: string, files: Record<string, { default?: Record<string, T> }>): Record<string, T> {
  const all: Record<string, T> = {}
  const from: Record<string, string> = {}
  for (const [path, file] of Object.entries(files)) {
    const place = path.replace(/^\//, '')
    if (!file.default || typeof file.default !== 'object') throw new Error(`${what}：${place} 没有 export default {名字: …}`)
    for (const [name, value] of Object.entries(file.default)) {
      if (Object.hasOwn(from, name)) throw new Error(`${what}里有两个“${name}”：${from[name]} 和 ${place}。一个名字只归一块，改掉其中一个`)
      from[name] = place
      all[name] = value
    }
  }
  return all
}
