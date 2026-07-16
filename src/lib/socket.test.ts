import { afterEach, describe, expect, it, vi } from 'vitest'
import { normalizeBackendUrl, requestWebSocketUrl } from './socket'

describe('Modal session connection', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('normalizes legacy WebSocket values to the HTTP API origin', () => {
    expect(
      normalizeBackendUrl('wss://example.modal.run/v1/stream?token=do-not-keep'),
    ).toBe('https://example.modal.run')
    expect(normalizeBackendUrl('https://example.modal.run/')).toBe(
      'https://example.modal.run',
    )
  })

  it('requests a tokenized WebSocket URL for the same session ID', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          session_id: 'a22bc18a-27fe-4873-9daf-2aedb319323d',
          websocket_url: 'wss://example.modal.run/v1/stream?token=short-lived',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    await expect(
      requestWebSocketUrl(
        'wss://example.modal.run/',
        'a22bc18a-27fe-4873-9daf-2aedb319323d',
      ),
    ).resolves.toBe('wss://example.modal.run/v1/stream?token=short-lived')

    expect(fetchMock).toHaveBeenCalledWith(
      'https://example.modal.run/v1/sessions',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          session_id: 'a22bc18a-27fe-4873-9daf-2aedb319323d',
        }),
      }),
    )
  })
})
