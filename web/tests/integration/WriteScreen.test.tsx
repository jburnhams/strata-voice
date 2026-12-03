import { render } from '@testing-library/react'
import { expectOneFilledButton } from 'strata-react/testing'
import { describe, expect, it } from 'vitest'
import { writerEmpty, writerError, writerNoDefault, writerRefuses, writerWithoutModels } from '../../src/mocks/handlers'
import { composed } from '../../src/mocks/writing-sample'
import { Added } from '../../src/screens/WriteScreen'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

describe('Write', () => {
  it('says how much of the writing is indexed, and offers every mode with how much it holds', async () => {
    openApp('/write')
    expect(await screen.findByText(/^152\.4k\spieces of your writing indexed across 7\smodes\.$/)).toBeInTheDocument()
    const mode = screen.getByRole('combobox', { name: 'Mode' })
    expect(within(mode).getByRole('option', { name: 'Let my writing decide' })).toBeInTheDocument()
    expect(within(mode).getByRole('option', { name: /^Work email/ })).toBeEnabled()
    expect(within(mode).getByRole('option', { name: /^Review/ })).toBeDisabled() // nothing indexed for it
    expect(screen.getByRole('combobox', { name: 'Method' })).toHaveValue('learnt')
    expectOneFilledButton()
  })

  it('rewrites a text in the persons style and shows what the model learnt from', async () => {
    const { user } = openApp('/write')
    await user.type(await screen.findByRole('textbox', { name: 'Your text' }), 'Dear all, the meeting moves to Friday.')
    await user.type(screen.getByRole('textbox', { name: 'What to change as well' }), 'shorter')
    await user.click(screen.getByRole('button', { name: 'Rewrite it' }))
    const result = await screen.findByRole('region', { name: 'Result' })
    expect(within(result).getByText(/Hi both,/)).toBeInTheDocument()
    expect(within(result).getByText('Work email')).toBeInTheDocument()
    expect(within(result).getByText(/chosen as the nearest of your writing · learnt \(A5\)/)).toBeInTheDocument()
    await user.click(within(result).getByRole('button', { name: 'Copy text' }))
    expect(await within(result).findByRole('button', { name: 'Copied' })).toBeInTheDocument()
    expect(await navigator.clipboard.readText()).toMatch(/^Hi both,/)
    await user.click(within(result).getByRole('button', { name: /What it learnt from/ }))
    expect(within(result).getByText('Starts with the answer, no greeting')).toBeInTheDocument()
    expect(within(result).getByText(/Answering: When is the boiler man coming\?/)).toBeInTheDocument()
    expectOneFilledButton()
  })

  it('writes from a prompt and material in the mode and method chosen, and asks for the facts or prompt first', async () => {
    const { user } = openApp('/write?task=create&mode=chat-direct&method=situation')
    await user.click(await screen.findByRole('button', { name: 'Write it' }))
    expect(await screen.findByText('Give the facts to get across, or say what to write.')).toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'What to write' }), 'Say yes to Saturday')
    await user.type(screen.getByRole('textbox', { name: 'Material to use' }), 'Pitch at 10')
    await user.type(screen.getByRole('textbox', { name: 'The message you are answering' }), 'Are you in?')
    await user.click(screen.getByRole('button', { name: 'Write it' }))
    const result = await screen.findByRole('region', { name: 'Result' })
    expect(within(result).getByText(/Say yes to Saturday/)).toBeInTheDocument()
    expect(within(result).getByText('Chat with one person')).toBeInTheDocument()
    expect(within(result).getByText(/the mode you chose · situation \(A3\)/)).toBeInTheDocument()
    expect(within(result).getByText('Checked: it says nothing it was not given.')).toBeInTheDocument()
  })

  it('writes from facts for an audience and purpose, and lists or takes out what it adds', async () => {
    const { user } = openApp('/write?task=create&mode=web&tone=semi-informal')
    const bodies: Promise<unknown>[] = []
    server.events.on('request:start', ({ request }) => {
      if (request.method === 'POST' && request.url.endsWith('/api/writing/compose')) bodies.push(request.clone().json())
    })
    await user.type(await screen.findByRole('textbox', { name: 'Facts to get across' }), 'Runs ultramarathons{Enter}Writes code')
    await user.type(screen.getByRole('textbox', { name: 'Who it is for' }), 'visitors')
    await user.type(screen.getByRole('textbox', { name: 'What it is for' }), 'show without overselling')
    await user.click(screen.getByRole('checkbox', { name: 'For strangers to read (published)' }))
    await user.click(screen.getByRole('button', { name: 'Write it' }))
    const result = await screen.findByRole('region', { name: 'Result' })
    const sent = await bodies[0]
    expect(sent).toMatchObject({
      facts: ['Runs ultramarathons', 'Writes code'],
      audience: 'visitors',
      purpose: 'show without overselling',
      tone: 'semi-informal',
      published: true,
      strict: false,
      medium: 'web',
    })
    const added = within(result).getByRole('region', { name: 'Added' })
    expect(within(added).getByText('Says more than it was given')).toBeInTheDocument()
    expect(within(added).getByText(/Honestly it is the best thing I have made/)).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: 'Take out anything it was not given' }))
    await user.click(screen.getByRole('button', { name: /Write it|Written/ }))
    expect(await within(result).findByText('Taken out: it said more than it was given')).toBeInTheDocument()
    expect(within(result).getByText(/Runs ultramarathons Writes code Cheers, J/)).toBeInTheDocument()
  })

  it('keeps each tabs text when the person switches and comes back', async () => {
    const { user } = openApp('/write')
    await user.type(await screen.findByRole('textbox', { name: 'Your text' }), 'my draft')
    await user.click(screen.getByRole('tab', { name: 'Write from facts' }))
    expect(await screen.findByRole('textbox', { name: 'What to write' })).toHaveValue('')
    await user.click(screen.getByRole('tab', { name: 'Tweak a text' }))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Your text' })).toHaveValue('my draft'))
  })

  it('says when nothing is indexed and when the server refuses', async () => {
    server.use(writerEmpty, writerRefuses)
    const { user } = openApp('/write?mode=auto')
    expect(await screen.findByText(/^Nothing is indexed yet: run strata-voice writing compose index/)).toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Your text' }), 'hello')
    await user.click(screen.getByRole('button', { name: 'Rewrite it' }))
    expect(await screen.findByText(/has no indexed writing to show yet/)).toBeInTheDocument()
  })

  it('asks for the text before rewriting anything', async () => {
    const { user } = openApp('/write')
    await user.click(await screen.findByRole('button', { name: 'Rewrite it' }))
    expect(await screen.findByText('Paste the text to rewrite.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Result' })).toBeNull()
  })

  it('writes with the model chosen and says when the text goes to a provider', async () => {
    const { user } = openApp('/write')
    const model = await screen.findByRole('combobox', { name: 'Model' })
    expect(model).toHaveValue('')
    expect(model).toHaveAccessibleDescription('Your text goes to this model’s provider.') // the default is a cloud model too
    expect(screen.getByRole('option', { name: 'Default (Claude Sonnet 5.5)' })).toBeInTheDocument()
    await user.selectOptions(model, 'claude-opus-5-5-api')
    expect(model).toHaveAccessibleDescription('Your text goes to this model’s provider.')
    await user.selectOptions(model, 'qwen3-32b')
    expect(model).toHaveAccessibleDescription('Which model writes it.')
    await user.type(screen.getByRole('textbox', { name: 'Your text' }), 'Is Saturday still on?')
    await user.click(screen.getByRole('button', { name: 'Rewrite it' }))
    const result = await screen.findByRole('region', { name: 'Result' })
    await user.click(within(result).getByRole('button', { name: /What it learnt from/ }))
    expect(within(result).getByText(/qwen3-32b/)).toBeInTheDocument()
  })

  it('names no default model when the server marks none', async () => {
    server.use(writerNoDefault)
    openApp('/write')
    expect(await screen.findByRole('option', { name: 'Default' })).toBeInTheDocument()
  })

  it('offers no model choice when the server lists none, and ignores one it does not know', async () => {
    server.use(writerWithoutModels)
    openApp('/write?model=gpt')
    await screen.findByRole('combobox', { name: 'Method' })
    expect(screen.queryByRole('combobox', { name: 'Model' })).toBeNull()
  })

  it('ignores a mode or method in the address that the server does not offer', async () => {
    openApp('/write?mode=poem&method=best')
    expect(await screen.findByRole('combobox', { name: 'Method' })).toHaveValue('learnt')
    expect(screen.getByRole('combobox', { name: 'Mode' })).toHaveValue('auto')
  })

  it('says when the modes cannot be read', async () => {
    server.use(writerError)
    openApp('/write')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })

  it('says when a text was not checked, and lists an addition without a reason as it came', () => {
    const base = composed({ task: 'create', facts: ['x'], medium: 'web' })
    const { unmount } = render(<Added result={{ ...base, checked: false, added: [] }} />)
    expect(screen.getByText('Not checked for anything it adds.')).toBeInTheDocument()
    unmount()
    render(<Added result={{ ...base, added: [{ text: 'All of it.', why: '' }] }} />)
    expect(screen.getByRole('listitem')).toHaveTextContent(/^“All of it\.”$/)
  })
})
