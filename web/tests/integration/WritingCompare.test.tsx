import { describe, expect, it } from 'vitest'
import { pilotAnswerFails, pilotError, pilotFinished, pilotNone, pilotPairsError, pilotTwoJudges } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { mock, server } from '../utils/server'

describe('My writing: Compare', () => {
  it('asks both questions of a blind pair from the keyboard, and the answers can be undone', async () => {
    const { user } = openApp('/writing?tab=compare')
    expect(await screen.findByRole('heading', { name: 'Which would you rather send?' })).toBeInTheDocument()
    expect(screen.getByRole('meter', { name: 'Pairs compared' })).toHaveAttribute('aria-valuetext', '3 of 150 pairs compared.')
    const talk = screen.getByRole('region', { name: 'The conversation so far' })
    expect(within(talk).getByText(/allotment on Saturday/)).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Left reply' })).getByText(/loads of room/)).toBeInTheDocument()
    expect(screen.getByText(/Chats with one person · question 1 of 2/)).toBeInTheDocument()
    await user.keyboard('1')
    expect(await screen.findByRole('heading', { name: 'Which sounds more like you?' })).toBeInTheDocument()
    expect(screen.getByText('Would rather send: left.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Change the first answer' }))
    expect(screen.getByRole('heading', { name: 'Which would you rather send?' })).toBeInTheDocument()
    await user.keyboard('3')
    await user.keyboard('2')
    expect(await screen.findByText('Answered: as good as each other to send, right for sounding like you.')).toBeInTheDocument()
    expect(await screen.findByText('Re: Q3 rota')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    expect(await screen.findByText(/allotment on Saturday/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Neither' }))
    await user.click(screen.getByRole('button', { name: 'Left' }))
    expect(await screen.findByText('Re: Q3 rota')).toBeInTheDocument()
    // Leaving the tab sends the answers still waiting.
    await user.click(screen.getByRole('tab', { name: 'Overview' }))
    await waitFor(() => expect(mock.answers).toEqual([{ id: 41, send: 'neither', like: 'left' }]))
  })

  it('says when every pair shown is answered', async () => {
    mock.pairs = mock.pairs.slice(0, 1)
    const { user } = openApp('/writing?tab=compare')
    await screen.findByRole('heading', { name: 'Which would you rather send?' })
    await user.keyboard('1')
    await user.keyboard('1')
    expect(await screen.findByText('Every pair shown is answered')).toBeInTheDocument()
  })

  it('says how to make the pairs when there are none', async () => {
    server.use(pilotNone)
    openApp('/writing?tab=compare')
    expect(await screen.findByText('No pairs to compare yet')).toBeInTheDocument()
    expect(screen.getByText(/strata-voice writing pilot draw, then draft/)).toBeInTheDocument()
  })

  it('shows the results only once every pair is answered', async () => {
    server.use(pilotFinished)
    openApp('/writing?tab=compare')
    const table = await screen.findByRole('grid', { name: 'Results by contrast' })
    const main = within(table).getByRole('row', { name: /Examples from the same situation v random examples/ })
    expect(main).toHaveTextContent('73% (54% to 89%)')
    expect(main).toHaveTextContent('5, 2')
    expect(screen.getByText('All 150 pairs compared.')).toBeInTheDocument()
    expect(screen.getByText(/gave the same answer both ways round on 112 of 150 pairs/)).toBeInTheDocument()
    expect(screen.queryByRole('meter')).toBeNull()
  })

  it('gives each model judge its own line', async () => {
    server.use(pilotTwoJudges)
    openApp('/writing?tab=compare')
    expect(await screen.findByText(/judge \(gemini-3\.5-flash-lite-api\) .* on 2 of 3 pairs/)).toBeInTheDocument()
    expect(screen.getAllByText(/gave the same answer both ways round/)).toHaveLength(2)
  })

  it('brings a pair back when its answers do not go through', async () => {
    server.use(pilotAnswerFails)
    const { user } = openApp('/writing?tab=compare')
    await screen.findByRole('heading', { name: 'Which would you rather send?' })
    await user.keyboard('1')
    await user.keyboard('2')
    expect(await screen.findByText('Re: Q3 rota')).toBeInTheDocument()
    await user.keyboard('1')
    await user.keyboard('1') // the second pair's answers send the first's, which fail, so it is back
    expect(await screen.findByText(/allotment on Saturday/)).toBeInTheDocument()
    expect(mock.answers).toEqual([])
    server.resetHandlers()
    await user.click(screen.getByRole('button', { name: 'Undo' }))
  })

  it('says the pilot or its pairs could not be read', async () => {
    server.use(pilotError)
    openApp('/writing?tab=compare')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })

  it('says the pairs could not be read', async () => {
    server.use(pilotPairsError)
    openApp('/writing?tab=compare')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
