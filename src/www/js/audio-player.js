// Audio player core functionality

const FIRST_RETRY_MS = 1000
const LONGEST_RETRY_MS = 30000
const STALLED_AFTER_MS = 10000
const STABLE_AFTER_S = 5

export class AudioPlayer {
  constructor(audioElement, visualizer) {
    this.audioElement = audioElement
    this.visualizer = visualizer
    this.isPlaying = false
    this.audioResource = './listen.mp3'
    
    // DOM elements
    this.playButton = document.querySelector('.play.button')
    this.volumeControl = document.getElementById('volume-control')
    this.volumeIcon = document.getElementById('volume-icon')
    this.volumePercentage = document.getElementById('volume-percentage')
    
    // Load saved volume from localStorage or use default
    const savedVolume = localStorage.getItem('morphovum_volume')
    const initialVolume = savedVolume ? parseInt(savedVolume) : 40
    this.audioElement.volume = (initialVolume / 100) ** 2  // Quadratic curve for more natural volume feel
    this.volumeControl.value = initialVolume
    this.updateVolumeDisplay(initialVolume)
    
    this.retryDelay = FIRST_RETRY_MS
    this.retryTimer = null
    this.progressTimer = null
    this.lastTime = 0
    this.lastProgressAt = 0

    this.setupEventListeners()
    this.setupReconnect()
    this.setupMediaSession()
  }
  
  setupEventListeners() {
    // Play/pause button
    this.playButton.addEventListener('click', () => this.togglePlayPause())
    
    // Volume control handlers
    this.volumeControl.addEventListener("input", () => this.handleVolumeChange())
    this.volumeControl.addEventListener("change", () => this.handleVolumeChange())
    this.volumeControl.addEventListener("click", () => this.handleVolumeChange())
    
    // Click volume icon to mute/unmute
    this.volumeIcon.addEventListener('click', () => this.toggleMute())
    
    // Mouse wheel scroll on volume control
    const playerLayout = document.querySelector('.player-layout')
    playerLayout.addEventListener('wheel', (e) => this.handleVolumeWheel(e))
    
    // Keyboard shortcuts
    this.setupKeyboardShortcuts()
  }
  
  setupKeyboardShortcuts() {
    document.addEventListener('keydown', (e) => {
      // Ignore if typing in an input field
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') {
        return
      }
      
      switch(e.key) {
        case ' ': // Space - play/pause
          e.preventDefault()
          this.playButton.click()
          break
        case 'ArrowUp': // Arrow Up - volume up
          e.preventDefault()
          this.adjustVolume(5)
          break
        case 'ArrowDown': // Arrow Down - volume down
          e.preventDefault()
          this.adjustVolume(-5)
          break
        case 'm':
        case 'M': // M - mute/unmute
          e.preventDefault()
          this.volumeIcon.click()
          break
      }
    })
  }
  
  togglePlayPause() {
    if (this.isPlaying) {
      this.pause()
    } else {
      this.play()
    }
  }

  play() {
    // Initialize audio context on user interaction (required by browsers)
    this.visualizer.initAudioContext(this.audioElement)
    this.visualizer.resumeAudioContext()

    this.retryDelay = FIRST_RETRY_MS
    this.showPlaying()
    this.openStream()
  }

  pause() {
    this.showPaused()
    this.audioElement.pause()
  }

  // isPlaying means the listener wants to hear the radio. It stays true while reconnecting
  showPlaying() {
    this.isPlaying = true
    this.playButton.innerHTML = '<svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>'
    this.playButton.classList.remove('playing-icon')
    this.playButton.classList.add('paused-icon')
    if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'playing'

    this.watchProgress()
    this.visualizer.stop()
    this.visualizer.start()
  }

  showPaused() {
    this.isPlaying = false
    this.cancelRetry()
    clearInterval(this.progressTimer)
    this.playButton.innerHTML = '&#9654;'
    this.playButton.classList.remove('paused-icon', 'reconnecting')
    this.playButton.classList.add('playing-icon')
    if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'paused'
    this.showOnAir(false)

    this.visualizer.stop()
  }

  // The egg comes alive only while there is sound, not while (re)connecting
  showOnAir(onAir) {
    document.body.classList.toggle('on-air', onAir)
  }

  openStream() {
    this.cancelRetry()
    this.lastTime = 0
    this.lastProgressAt = Date.now()
    this.audioElement.src = `${this.audioResource}?${Date.now()}`
    this.audioElement.play().catch(err => {
      // The browser wants a tap first. Other failures also fire "error"
      if (err.name === 'NotAllowedError') this.pause()
    })
  }

  setupReconnect() {
    // The server closing the stream looks like the end of the track
    this.audioElement.addEventListener('ended', () => this.reconnect())
    this.audioElement.addEventListener('error', () => this.reconnect())
    this.audioElement.addEventListener('playing', () => {
      this.playButton.classList.remove('reconnecting')
      if (this.isPlaying) this.showOnAir(true)
    })

    // The phone itself can pause and resume the audio, e.g. for a call
    this.audioElement.addEventListener('pause', () => {
      const { paused, ended, error } = this.audioElement
      if (this.isPlaying && !this.retryTimer && paused && !ended && !error) this.showPaused()
    })
    this.audioElement.addEventListener('play', () => {
      if (!this.isPlaying && !this.audioElement.paused) {
        this.lastProgressAt = Date.now()
        this.showPlaying()
      }
    })

    // Don't sit out the delay once the network or the listener is back
    window.addEventListener('online', () => this.retryNow())
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState !== 'visible' || !this.isPlaying) return
      this.visualizer.resumeAudioContext()
      this.retryNow()
    })
  }

  // A lost network often fires no event at all: the audio just stops moving
  watchProgress() {
    clearInterval(this.progressTimer)
    this.progressTimer = setInterval(() => {
      if (this.retryTimer) return

      const time = this.audioElement.currentTime
      if (time !== this.lastTime) {
        this.lastTime = time
        this.lastProgressAt = Date.now()
        if (time > STABLE_AFTER_S) this.retryDelay = FIRST_RETRY_MS
      } else if (Date.now() - this.lastProgressAt > STALLED_AFTER_MS) {
        this.visualizer.resumeAudioContext()
        this.reconnect()
      }
    }, 1000)
  }

  reconnect() {
    if (!this.isPlaying || this.retryTimer) return

    this.playButton.classList.add('reconnecting')
    this.showOnAir(false)
    // Spread listeners out, so that they don't all return in the same moment
    const delay = this.retryDelay * (0.75 + Math.random() / 2)
    this.retryTimer = setTimeout(() => this.openStream(), delay)
    this.retryDelay = Math.min(this.retryDelay * 2, LONGEST_RETRY_MS)
  }

  retryNow() {
    if (!this.retryTimer) return
    this.retryDelay = FIRST_RETRY_MS
    this.openStream()
  }

  cancelRetry() {
    clearTimeout(this.retryTimer)
    this.retryTimer = null
  }

  // Lock screen, notification, headset and keyboard media buttons
  setupMediaSession() {
    // Tells iOS to keep playing while the screen is locked
    if ('audioSession' in navigator) navigator.audioSession.type = 'playback'
    if (!('mediaSession' in navigator)) return

    navigator.mediaSession.setActionHandler('play', () => this.play())
    navigator.mediaSession.setActionHandler('pause', () => this.pause())
    navigator.mediaSession.setActionHandler('stop', () => this.pause())
  }
  
  // Update volume icon based on level
  updateVolumeDisplay(value) {
    const volume = parseInt(value)
    this.volumePercentage.textContent = volume + '%'
    
    // Update icon based on volume level
    if (volume === 0) {
      this.volumeIcon.textContent = '🔇'
    } else if (volume < 33) {
      this.volumeIcon.textContent = '🔉'
    } else if (volume < 66) {
      this.volumeIcon.textContent = '🔊'
    } else {
      this.volumeIcon.textContent = '🔊'
    }
    
    // Update slider background using CSS variable (works in Firefox)
    const percentage = volume
    this.volumeControl.style.setProperty('--volume-percentage', percentage + '%')
  }
  
  // Volume control handler with Firefox delay fix
  handleVolumeChange() {
    // Use setTimeout to ensure Firefox has updated the value
    setTimeout(() => {
      const value = this.volumeControl.value
      this.audioElement.volume = (value / 100) ** 2  // Quadratic curve for more natural volume feel
      this.updateVolumeDisplay(value)
      localStorage.setItem('morphovum_volume', value)
    }, 0)
  }
  
  // Mouse wheel scroll on volume control
  handleVolumeWheel(e) {
    e.preventDefault()
    const currentVolume = parseInt(this.volumeControl.value)
    const delta = e.deltaY < 0 ? 5 : -5 // Scroll up increases, scroll down decreases
    const newVolume = Math.max(0, Math.min(100, currentVolume + delta))
    this.volumeControl.value = newVolume
    this.audioElement.volume = (newVolume / 100) ** 2
    this.updateVolumeDisplay(newVolume)
    localStorage.setItem('morphovum_volume', newVolume)
  }
  
  // Adjust volume by delta
  adjustVolume(delta) {
    const newVolume = Math.max(0, Math.min(100, parseInt(this.volumeControl.value) + delta))
    this.volumeControl.value = newVolume
    this.audioElement.volume = (newVolume / 100) ** 2
    this.updateVolumeDisplay(newVolume)
    localStorage.setItem('morphovum_volume', newVolume)
  }
  
  // Toggle mute/unmute
  toggleMute() {
    if (this.audioElement.volume > 0) {
      this.volumeIcon.dataset.previousVolume = this.volumeControl.value
      this.volumeControl.value = 0
      this.audioElement.volume = 0
      this.updateVolumeDisplay(0)
      localStorage.setItem('morphovum_volume', '0')
    } else {
      const previousVolume = this.volumeIcon.dataset.previousVolume || '40'
      this.volumeControl.value = previousVolume
      this.audioElement.volume = (previousVolume / 100) ** 2
      this.updateVolumeDisplay(previousVolume)
      localStorage.setItem('morphovum_volume', previousVolume)
    }
  }
}
