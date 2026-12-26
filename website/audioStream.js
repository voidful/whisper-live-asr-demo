// One active stream at a time. WeBAD events determine which takes get sent.
function listen(stream, context, onClip, onStatus, onError) {
    const source = context.createMediaStreamSource(stream)
    const analyser = context.createAnalyser()
    analyser.fftSize = 2048
    source.connect(analyser)
    const samples = new Float32Array(analyser.fftSize)
    const display = document.getElementById('level')
    const level = {
        volume: 0,
        sample() {
            analyser.getFloatTimeDomainData(samples)
            let sum = 0
            for (const value of samples) sum += value * value
            this.volume = Math.sqrt(sum / samples.length)
            display.value = Math.min(1, this.volume * 4)
        }
    }
    const config = {...DEFAULT_PARAMETERS_CONFIGURATION}
    const events = new AbortController()
    const options = {signal: events.signal}
    let take
    function fail() {
        if (!events.signal.aborted) onError()
    }
    function roll() {
        if (take) take()
        take = recordTake(stream, fail)
    }
    function reset() {
        try {
            roll()
        } catch {
            fail()
        }
    }
    roll()
    document.addEventListener('prespeechstart', reset, options)
    document.addEventListener('speechstart', () => {
        onStatus('Recording. Pause after the sentence to transcribe.')
    }, options)
    document.addEventListener('speechabort', () => {
        reset()
        onStatus('Too short or quiet. Speak a little louder and pause.')
    }, options)
    document.addEventListener('speechstop', () => {
        config.recordingEnabled = false
        onStatus('Finishing this clip…')
        take(async blob => {
            if (events.signal.aborted) return
            await onClip(blob)
            if (events.signal.aborted) return
            config.recordingEnabled = true
            reset()
        })
        take = null
    }, options)
    const cancel = audioDetection(config, level)
    return () => {
        events.abort()
        cancel()
        source.disconnect()
        if (take) take()
        display.value = 0
    }
}
