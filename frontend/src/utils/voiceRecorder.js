// Records the microphone into a WAV file: the format every speech service accepts.

const mergeAudioChunks = chunks => {
  const totalLength = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
  const samples = new Float32Array(totalLength)
  let offset = 0
  chunks.forEach(chunk => {
    samples.set(chunk, offset)
    offset += chunk.length
  })
  return samples
}

const getAudioRms = samples => {
  if (!samples.length) return 0
  const sumSquares = samples.reduce((sum, sample) => sum + sample * sample, 0)
  return Math.sqrt(sumSquares / samples.length)
}

const encodeWav = (samples, sampleRate) => {
  const bytesPerSample = 2
  const blockAlign = bytesPerSample
  const buffer = new ArrayBuffer(44 + samples.length * bytesPerSample)
  const view = new DataView(buffer)
  const writeString = (offset, string) => {
    for (let i = 0; i < string.length; i += 1) view.setUint8(offset + i, string.charCodeAt(i))
  }

  writeString(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * bytesPerSample, true)
  writeString(8, 'WAVE')
  writeString(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * blockAlign, true)
  view.setUint16(32, blockAlign, true)
  view.setUint16(34, 16, true)
  writeString(36, 'data')
  view.setUint32(40, samples.length * bytesPerSample, true)

  let offset = 44
  samples.forEach(sample => {
    const clamped = Math.max(-1, Math.min(1, sample))
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += bytesPerSample
  })

  return new Blob([view], { type: 'audio/wav' })
}

export const createWavRecorder = async () => {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  const AudioContext = window.AudioContext || window.webkitAudioContext
  const audioContext = new AudioContext()
  const source = audioContext.createMediaStreamSource(stream)
  const processor = audioContext.createScriptProcessor(4096, 1, 1)
  const mutedOutput = audioContext.createGain()
  const chunks = []

  mutedOutput.gain.value = 0
  processor.onaudioprocess = event => {
    chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)))
  }

  source.connect(processor)
  processor.connect(mutedOutput)
  mutedOutput.connect(audioContext.destination)

  return {
    stop: async () => {
      processor.disconnect()
      mutedOutput.disconnect()
      source.disconnect()
      stream.getTracks().forEach(track => track.stop())
      await audioContext.close()
      const samples = mergeAudioChunks(chunks)
      return {
        blob: encodeWav(samples, audioContext.sampleRate),
        rms: getAudioRms(samples),
      }
    },
  }
}
