import { describe, expect, it } from 'vitest'
import { clampAudioSample, floatToPcm16 } from './audio'

describe('PCM conversion helpers', () => {
  it('clamps samples to the valid audio range', () => {
    expect(clampAudioSample(-2)).toBe(-1)
    expect(clampAudioSample(2)).toBe(1)
    expect(clampAudioSample(0.25)).toBe(0.25)
  })

  it('converts floating point boundaries to signed 16-bit PCM', () => {
    expect(floatToPcm16(-1)).toBe(-32768)
    expect(floatToPcm16(0)).toBe(0)
    expect(floatToPcm16(1)).toBe(32767)
  })
})
