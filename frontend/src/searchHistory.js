const STORAGE_PREFIX = 'netpivot.search.history.'
const MAX_ITEMS = 8
const MAX_LENGTH = 200

function storageKey(key) {
  return STORAGE_PREFIX + key
}

export function readSearchHistory(key, max = MAX_ITEMS) {
  if (!key) return []
  try {
    const arr = JSON.parse(localStorage.getItem(storageKey(key)) || '[]')
    if (!Array.isArray(arr)) return []
    return arr
      .filter((item) => typeof item === 'string' && item.trim())
      .map((item) => item.trim())
      .slice(0, max)
  } catch {
    return []
  }
}

export function rememberSearch(key, value, max = MAX_ITEMS) {
  const text = String(value ?? '').trim().slice(0, MAX_LENGTH)
  if (!key || !text) return readSearchHistory(key, max)
  const lower = text.toLowerCase()
  const next = [
    text,
    ...readSearchHistory(key, max + 10).filter((item) => item.toLowerCase() !== lower),
  ].slice(0, max)
  try {
    localStorage.setItem(storageKey(key), JSON.stringify(next))
  } catch {
    // 隐私模式或存储空间不足时仅忽略持久化
  }
  return next
}

export function clearSearchHistory(key) {
  if (!key) return
  try {
    localStorage.removeItem(storageKey(key))
  } catch {
    // 忽略存储异常
  }
}
