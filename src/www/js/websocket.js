// WebSocket connection management

const FIRST_RETRY_MS = 1000
const LONGEST_RETRY_MS = 30000

export function connectWebSocket(callbacks) {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const uri = protocol + '//' + window.location.host + window.location.pathname + 'notify'

  let retryDelay = FIRST_RETRY_MS
  let hasConnectedBefore = false

  function musicChanged() {
    if (callbacks.onMusicChanged) callbacks.onMusicChanged()
    if (callbacks.onUpdateToggleStates) callbacks.onUpdateToggleStates()
  }

  function ambienceChanged() {
    if (callbacks.onAmbienceChanged) callbacks.onAmbienceChanged()
    if (callbacks.onUpdateToggleStates) callbacks.onUpdateToggleStates()
  }

  function connect() {
    const ws = new WebSocket(uri)

    ws.addEventListener('open', () => {
      retryDelay = FIRST_RETRY_MS
      if (hasConnectedBefore) {
        // Catch up on changes missed while disconnected
        musicChanged()
        ambienceChanged()
      }
      hasConnectedBefore = true
    })

    ws.addEventListener('message', (event) => {
      switch (event.data) {
        case 'music_changed':
        case 'music_paused':
          musicChanged()
          return
        case 'ambience_changed':
        case 'ambience_paused':
          ambienceChanged()
          return
      }
    })

    // Reconnect only here. A failed connection fires "error" and then "close",
    // so reconnecting on both doubles the connections at every failed attempt.
    ws.addEventListener('close', () => {
      setTimeout(connect, retryDelay)
      retryDelay = Math.min(retryDelay * 2, LONGEST_RETRY_MS)
    })
  }

  connect()
}
