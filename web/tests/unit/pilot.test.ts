import { describe, expect, it } from 'vitest'
import { armName, contrastName, winRate } from '../../src/api'
import { pilotDone, pilotEmpty, pilotSummary } from '../../src/mocks/pilot-sample'
import { describePilot } from '../../src/screens/WritingCompare'

describe('the pilot in words', () => {
  it('names the arms and contrasts, and an arm it does not know as the server does', () => {
    expect(contrastName({ first: 'A3', second: 'R' })).toBe('Examples from the same situation v your real reply')
    expect(armName('A9')).toBe('A9')
  })

  it('gives a win rate with its interval, or says there is no winner yet', () => {
    expect(winRate(pilotDone.results[3].like)).toBe('89% (75% to 100%)')
    expect(winRate(pilotSummary.results[0].send)).toBe('No winner yet')
  })

  it('says how far the comparing has got', () => {
    expect(describePilot(pilotEmpty)).toBe('No pairs to compare yet.')
    expect(describePilot(pilotSummary)).toBe('3 of 150 pairs compared.')
    expect(describePilot(pilotDone)).toBe('All 150 pairs compared.')
  })
})
