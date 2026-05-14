import type { ProcessSessionRequest } from './api'

const supportedYoutubeHosts = new Set(['youtube.com', 'www.youtube.com', 'm.youtube.com'])
const channelHandlePattern = /^\/@[A-Za-z0-9._-]+(?:\/.*)?$/

export function validateChannelUrl(value: string) {
  const trimmed = value.trim()

  if (!trimmed) {
    return 'Paste a YouTube channel URL to continue.'
  }

  let parsedUrl: URL

  try {
    parsedUrl = new URL(trimmed)
  } catch {
    return 'Enter a full URL, for example https://www.youtube.com/@cspenn.'
  }

  if (!['http:', 'https:'].includes(parsedUrl.protocol)) {
    return 'Use an http or https YouTube URL.'
  }

  if (!supportedYoutubeHosts.has(parsedUrl.hostname.toLowerCase())) {
    return 'Use a youtube.com channel URL.'
  }

  if (parsedUrl.searchParams.has('v')) {
    return 'Use a channel page URL, not a single video URL.'
  }

  if (!channelHandlePattern.test(parsedUrl.pathname)) {
    return 'Use the @handle format, for example https://www.youtube.com/@cspenn.'
  }

  return null
}

export function validateSelectionValue(option: ProcessSessionRequest['option'], value: string) {
  const trimmed = value.trim()

  if (!trimmed) {
    return option === 'months'
      ? 'Enter how many months back to scan.'
      : 'Enter how many recent videos to scan.'
  }

  const parsedValue = Number(trimmed)

  if (!Number.isInteger(parsedValue) || parsedValue <= 0) {
    return option === 'months'
      ? 'Months must be a whole number greater than zero.'
      : 'Videos must be a whole number greater than zero.'
  }

  return null
}

export function getSelectionLabel(option: ProcessSessionRequest['option']) {
  return option === 'months' ? 'Months back' : 'Recent videos'
}

export function getSelectionHint(option: ProcessSessionRequest['option']) {
  return option === 'months'
    ? 'Fetch channel uploads published in the last N months. The app will estimate the video count first and ask you to narrow the range if it exceeds 20 videos.'
    : 'Fetch the latest N channel uploads. Recommended scope: max 20 videos per run.'
}

export function getSelectionSummary(option: ProcessSessionRequest['option'], value: number) {
  return option === 'months' ? `${value} month window` : `${value} recent videos`
}
