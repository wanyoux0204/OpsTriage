const KEY = 'it_ticket_last_created'

export function saveCreatedTicket(ticket) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(ticket))
  } catch {
    // sessionStorage 不可用时只影响演示回看，不阻断提交
  }
}

export function getLatestCreatedTicket() {
  try {
    const raw = sessionStorage.getItem(KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function getCreatedTicket(id) {
  const ticket = getLatestCreatedTicket()
  return ticket && ticket.id === id ? ticket : null
}
