'use strict'

const byId = id => document.getElementById(id)
const transcript = byId('transcript')
const file = byId('file')
const sampleAudio = document.querySelector('audio')
let microphone = null
let pending = null

function statusLine(message, state = 'ready') {
    byId('status').textContent = message
    byId('status').dataset.state = state
}

function controls() {
    const locked = Boolean(microphone || pending)
    byId('sample').disabled = locked
    byId('upload').disabled = locked || !file.files.length
    file.disabled = locked
    byId('start').hidden = Boolean(microphone)
    byId('start').disabled = Boolean(pending)
    byId('stop').hidden = !microphone
    byId('stop').textContent = microphone?.stream ? 'Stop microphone' : 'Cancel request'
    byId('indicator').textContent = microphone
        ? (microphone.stream ? 'Microphone on' : 'Awaiting permission') : 'Microphone off'
    byId('indicator').classList.toggle('live', Boolean(microphone?.stream))
    const count = transcript.childElementCount
    byId('count').textContent = `${count} clip${count === 1 ? '' : 's'}`
    byId('hint').hidden = Boolean(count)
    byId('copy').disabled = !count
    byId('clear').disabled = !count || locked
    transcript.setAttribute('aria-busy', String(Boolean(pending)))
}

async function transcribe(blob) {
    if (pending) return
    const request = new AbortController()
    pending = request
    const timer = setTimeout(() => request.abort(), 90000)
    controls()
    statusLine('Transcribing. Please wait before speaking again…', 'busy')
    try {
        if (!blob) {
            const audio = await fetch('sample.wav', {signal: request.signal})
            if (!audio.ok) throw new Error('Sample unavailable. Try your own WAV file.')
            blob = await audio.blob()
        }
        if (!blob.size || blob.size > 16 * 1024 * 1024) {
            throw new Error('Choose a non-empty clip up to 16 MiB.')
        }
        const response = await fetch('/asr', {method: 'POST', body: blob, signal: request.signal})
        const data = await response.json().catch(() => null)
        if (pending !== request) return
        if (!response.ok || typeof data?.result !== 'string' || !data.result.trim()) {
            throw new Error(data?.error || 'No transcript returned. Check the server and try again.')
        }
        const text = document.createElement('p')
        text.dir = 'auto'
        text.textContent = data.result
        transcript.append(text)
        transcript.scrollTop = transcript.scrollHeight
        const duration = Number.isFinite(data.audio_duration) ? `${data.audio_duration.toFixed(1)} s` : 'clip'
        statusLine(`Transcribed ${duration}. ${microphone ? 'Listening again.' : 'See Transcript below.'}`)
        if (!microphone && matchMedia('(max-width: 700px), (max-height: 480px)').matches) {
            byId('results').scrollIntoView({block: 'center'})
        }
    } catch (error) {
        if (pending !== request) return
        const message = request.signal.aborted ? 'Request timed out. Try a shorter clip.'
            : error instanceof TypeError ? 'Cannot connect to the server. Check it and retry.'
            : error.message
        statusLine(message + (microphone ? ' Listening again.' : ''), 'error')
    } finally {
        clearTimeout(timer)
        if (pending === request) pending = null
        controls()
    }
}

function stop(message = 'Microphone off. Previous transcripts kept.', state) {
    if (!microphone) return
    const session = microphone
    microphone = null
    pending?.abort()
    pending = null
    session.cancel?.()
    session.stream?.getTracks().forEach(track => track.stop())
    session.context?.close()
    controls()
    statusLine(message, state)
}

async function start() {
    if (microphone || pending) return
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder || !window.AudioContext) {
        statusLine('Use a supported browser on localhost or HTTPS. You can still transcribe a file.', 'error')
        return
    }
    sampleAudio.pause()
    const session = {}
    microphone = session
    controls()
    byId('stop').focus({preventScroll: true})
    statusLine('Allow microphone access in your browser, or cancel to use a file.')
    try {
        session.context = new AudioContext()
        await session.context.resume()
        if (microphone !== session) return
        const stream = await navigator.mediaDevices.getUserMedia({audio: true})
        if (microphone !== session) {
            stream.getTracks().forEach(track => track.stop())
            return
        }
        session.stream = stream
        const failed = () => {
            if (microphone === session) stop('Microphone disconnected. Reconnect or try a file.', 'error')
        }
        stream.getAudioTracks().forEach(track => track.addEventListener('ended', failed, {once: true}))
        session.cancel = listen(stream, session.context, transcribe, statusLine, failed)
        controls()
        statusLine('Listening. Say a short sentence, then pause.')
    } catch (error) {
        if (microphone !== session) return
        stop(error.name === 'NotAllowedError'
            ? 'Microphone access denied. Allow it in site settings or try a file or sample.'
            : 'Cannot open the microphone. Check the input device or try a file.', 'error')
    }
}

byId('start').onclick = start
byId('stop').onclick = () => {
    stop()
    byId('start').focus()
}
window.addEventListener('pagehide', () => stop())
sampleAudio.onplay = () => {
    if (microphone) {
        sampleAudio.pause()
        statusLine('Stop the microphone before playing the sample.', 'error')
    }
}
byId('sample').onclick = () => transcribe()
byId('upload').onclick = () => transcribe(file.files[0])
file.onchange = () => {
    controls()
    if (file.files.length) statusLine('File selected. Choose Transcribe file to send it.')
}
byId('clear').onclick = () => {
    transcript.replaceChildren()
    controls()
    statusLine('Transcript cleared.')
}
byId('copy').onclick = async () => {
    const text = Array.from(transcript.children, item => item.textContent).join('\n')
    try {
        await navigator.clipboard.writeText(text)
        statusLine('Transcript copied.')
    } catch {
        const range = document.createRange()
        range.selectNodeContents(transcript)
        const selection = window.getSelection()
        selection.removeAllRanges()
        selection.addRange(range)
        statusLine('Text selected. Use your device’s Copy command.', 'error')
    }
}
controls()
