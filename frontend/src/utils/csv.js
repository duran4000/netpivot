export function csvEscape(value) {
  return `"${String(value ?? '').replace(/"/g, '""')}"`
}

export function buildCsv(headers, rows) {
  return '\ufeff' + [headers, ...rows].map((row) => row.map(csvEscape).join(',')).join('\n')
}

export function downloadCsv(filename, headers, rows) {
  const csv = buildCsv(headers, rows)
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
