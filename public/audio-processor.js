class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super()
    const processorOptions = options.processorOptions || {}
    this.inputRate = processorOptions.inputSampleRate || sampleRate
    this.targetRate = processorOptions.targetSampleRate || 16000
    this.frameSize = Math.round(this.targetRate * ((processorOptions.frameMs || 20) / 1000))
    this.ratio = this.inputRate / this.targetRate
    this.source = new Float32Array(0)
    this.sourcePosition = 0
    this.frame = new ArrayBuffer(this.frameSize * 2)
    this.frameView = new DataView(this.frame)
    this.framePosition = 0
    this.levelSamples = 0
    this.levelSquares = 0
    this.enabled = false

    this.port.onmessage = (event) => {
      if (event.data?.type === 'set-enabled') {
        this.enabled = Boolean(event.data.enabled)
        if (!this.enabled) this.resetAudioBuffers()
      }
    }
  }

  resetAudioBuffers() {
    this.source = new Float32Array(0)
    this.sourcePosition = 0
    this.framePosition = 0
  }

  appendSource(input) {
    const remainingIndex = Math.floor(this.sourcePosition)
    const remaining = this.source.subarray(remainingIndex)
    const next = new Float32Array(remaining.length + input.length)
    next.set(remaining)
    next.set(input, remaining.length)
    this.source = next
    this.sourcePosition -= remainingIndex
  }

  emitLevel(input) {
    for (let index = 0; index < input.length; index += 1) {
      const sample = input[index]
      this.levelSquares += sample * sample
      this.levelSamples += 1
    }

    if (this.levelSamples >= this.inputRate / 20) {
      const rms = Math.sqrt(this.levelSquares / this.levelSamples)
      this.port.postMessage({ type: 'level', value: Math.min(1, rms * 4) })
      this.levelSamples = 0
      this.levelSquares = 0
    }
  }

  emitPcmFrames() {
    while (this.sourcePosition + this.ratio <= this.source.length) {
      const outputEnd = this.sourcePosition + this.ratio
      let cursor = this.sourcePosition
      let weightedSum = 0

      // Area-weighted averaging provides a lightweight anti-aliasing filter when
      // reducing common 44.1/48 kHz microphone input to 16 kHz.
      while (cursor < outputEnd) {
        const sourceIndex = Math.floor(cursor)
        const intervalEnd = Math.min(outputEnd, sourceIndex + 1)
        weightedSum += this.source[sourceIndex] * (intervalEnd - cursor)
        cursor = intervalEnd
      }

      const averaged = weightedSum / this.ratio
      const clamped = Math.max(-1, Math.min(1, averaged))
      const pcmSample =
        clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff)
      this.frameView.setInt16(this.framePosition * 2, pcmSample, true)
      this.framePosition += 1
      this.sourcePosition = outputEnd

      if (this.framePosition === this.frameSize) {
        const completedFrame = this.frame
        this.port.postMessage({ type: 'audio', buffer: completedFrame }, [completedFrame])
        this.frame = new ArrayBuffer(this.frameSize * 2)
        this.frameView = new DataView(this.frame)
        this.framePosition = 0
      }
    }
  }

  process(inputs) {
    const input = inputs[0]?.[0]
    if (!input) return true

    this.emitLevel(input)
    if (!this.enabled) return true

    this.appendSource(input)
    this.emitPcmFrames()
    return true
  }
}

registerProcessor('pcm-capture-processor', PcmCaptureProcessor)
