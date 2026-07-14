export const clampAudioSample = (sample: number): number =>
  Math.max(-1, Math.min(1, sample))

export const floatToPcm16 = (sample: number): number => {
  const clamped = clampAudioSample(sample)
  return clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff)
}

export const isAudioCaptureSupported = (): boolean =>
  typeof navigator !== 'undefined' &&
  Boolean(navigator.mediaDevices?.getUserMedia) &&
  typeof AudioContext !== 'undefined' &&
  'audioWorklet' in AudioContext.prototype
