// The frame every screen shares: product name, side nav (a scrolling row on phones) and the main
// region, from Strata's AppShell. Nav items are React Router NavLinks, so the current screen is
// marked with aria-current. Each screen supplies its own PageHeader inside <Outlet />.
import { AudioLines, ChartColumn, Ear, FileAudio, Mic, PenLine, Server, Settings, SquarePen } from 'lucide-react'
import { Outlet } from 'react-router'
import { AppShell, type NavItem } from 'strata-react'

export const nav: NavItem[] = [
  { to: '/', label: 'Studio', icon: Mic, end: true },
  { to: '/hands-free', label: 'Hands-free', icon: Ear },
  { to: '/takes', label: 'Takes', icon: AudioLines },
  { to: '/upload', label: 'Upload', icon: FileAudio },
  { to: '/coverage', label: 'Coverage', icon: ChartColumn },
  { to: '/write', label: 'Write', icon: SquarePen },
  { to: '/writing', label: 'My writing', icon: PenLine },
  { to: '/system', label: 'System', icon: Server },
  { to: '/settings', label: 'Settings', icon: Settings },
]

/** The product's name. */
export const product = 'strata-voice'

export function Layout() {
  return (
    <AppShell product={product} nav={nav}>
      <div className="grid max-w-5xl gap-8 pb-16">
        <Outlet />
      </div>
    </AppShell>
  )
}
