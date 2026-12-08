import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/')({ component: Home })

function Home() {
  return (
    <>
      <h1 className="text-[25px] leading-[1.3] font-extrabold tracking-[-0.9px]">Retail POS</h1>
      <p className="mt-1 text-xs text-muted">Sign-in and the till screens arrive in the next milestones.</p>
    </>
  )
}
