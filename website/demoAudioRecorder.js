// Each take owns its chunks. A late stop event from an old take cannot send a new one.
function recordTake(stream, onError) {
    const recorder = new MediaRecorder(stream)
    const chunks = []
    let submit
    recorder.ondataavailable = event => {
        if (event.data.size) chunks.push(event.data)
    }
    recorder.onerror = onError
    recorder.onstop = () => {
        if (submit) submit(new Blob(chunks, {type: recorder.mimeType}))
    }
    recorder.start()
    return finish => {
        submit = finish
        if (recorder.state !== 'inactive') recorder.stop()
        else if (finish) onError()
    }
}
