import type { Meta, StoryObj } from '@storybook/react-vite'
import { expect, userEvent, within } from 'storybook/test'
import { writerEmpty, writerError } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Write',
  render: () => <AppAt route="/write" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** Tweaking a finished text: the text, what else to change, the mode and the method. */
export const Tweak: Story = {}
/** Writing from a prompt, material and the message being answered. */
export const Create: Story = { render: () => <AppAt route="/write?task=create" /> }
/** A rewritten text, with what the model learnt from opened beneath it. */
export const Written: Story = {
  play: async ({ canvasElement }) => {
    const screen = within(canvasElement)
    await userEvent.type(await screen.findByRole('textbox', { name: 'Your text' }), 'Dear all, the meeting moves to Friday at ten.')
    await userEvent.click(screen.getByRole('button', { name: 'Rewrite it' }))
    await userEvent.click(await screen.findByRole('button', { name: /What it learnt from/ }))
    await expect(screen.getByRole('region', { name: 'Result' })).toBeInTheDocument()
  },
}
/** Nothing indexed yet: the finding says what to run, and no mode can be chosen. */
export const NothingIndexed: Story = { beforeEach: ({ msw }) => msw.use(writerEmpty) }
/** The modes could not be read. */
export const Unreadable: Story = { beforeEach: ({ msw }) => msw.use(writerError) }
