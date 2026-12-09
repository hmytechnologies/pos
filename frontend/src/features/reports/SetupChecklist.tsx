import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Alert, Card } from '../../components/ui'
import { apiErrors, type Schemas } from '../../lib/api'
import { checklistQuery } from './api'
import './reports.css'

const destinations: Record<Schemas['ChecklistItem']['key'], { to: string; label: string }> = {
  store_profile: { to: '/settings', label: 'Store profile' },
  tax_rates: { to: '/settings/tax', label: 'Tax rates' },
  payment_methods: { to: '/settings/receipt', label: 'Payment methods' },
  products: { to: '/products', label: 'Products' },
  users: { to: '/users', label: 'Users' },
  registers: { to: '/sell', label: 'View tills' },
}

function ChecklistError({ error, retry }: { error: unknown; retry: () => void }) {
  return <Alert>{apiErrors(error).message ?? 'Could not check setup.'} <button className="underline" onClick={retry}>Retry setup checklist</button></Alert>
}

export function SetupStatus() {
  const checklist = useQuery(checklistQuery)
  if (checklist.isPending) return <p role="status" className="mb-5 text-xs text-muted">Checking store setup...</p>
  if (checklist.isError) return <div className="mb-5"><ChecklistError error={checklist.error} retry={() => void checklist.refetch()} /></div>
  return <div className="home-setup-status">
    <p><strong>{checklist.data.ready ? 'Setup complete.' : 'Finish store setup before going live.'}</strong>{checklist.data.ready ? ' All pre-live checks are ready.' : ' Review the missing steps in your checklist.'}</p>
    <Link to="/settings/setup" className="report-text-link">{checklist.data.ready ? 'Review checklist' : 'Review setup'}</Link>
  </div>
}

export function SetupChecklist() {
  const checklist = useQuery(checklistQuery)
  return <div className="setup-checklist">
    <div className="mb-5">
      <h2 className="text-[19px] font-extrabold tracking-[-0.4px]">Setup checklist</h2>
      <p className="mt-1.5 text-xs leading-relaxed text-muted">Check the store's pre-live requirements. Each step shows what is still missing.</p>
    </div>
    {checklist.isPending && <p role="status" className="report-loading">Checking store setup...</p>}
    {checklist.isError && <ChecklistError error={checklist.error} retry={() => void checklist.refetch()} />}
    {checklist.data && <>
      <p className="mb-5 text-xs" role="status"><strong>{checklist.data.ready ? 'Ready to go live.' : 'Setup is not ready yet.'}</strong> {checklist.data.ready ? 'Every pre-live requirement is complete.' : 'Complete the missing steps below, then return to check your progress.'}</p>
      <Card>
        <ul className="setup-items">
          {checklist.data.items.map((item) => <li key={item.key}>
            <div><h3>{item.title}</h3>
              <p className={item.done ? 'text-success' : 'text-warning'}>{item.done ? 'Done' : 'Missing'}</p>
              {item.missing.length > 0 && <ul aria-label={`${item.title}: missing steps`}>{item.missing.map((missing) => <li key={missing}>{missing}</li>)}</ul>}
              {item.key === 'registers' && !item.done && <p className="setup-register-note">Register creation is not available in this app. Ask the administrator to create a till.</p>}
            </div>
            <Link to={destinations[item.key].to} className="report-text-link">{destinations[item.key].label}</Link>
          </li>)}
        </ul>
      </Card>
    </>}
  </div>
}
