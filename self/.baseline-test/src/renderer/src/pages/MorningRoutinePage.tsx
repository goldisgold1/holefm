import { MorningRoutine } from '../components/MorningRoutine'
import { PageHeader } from '../components/ui'

export function MorningRoutinePage() {
  return <div className="page">
    <PageHeader title="Morning routine" eyebrow="START YOUR DAY" description="Your WHY, then one small action at a time." />
    <MorningRoutine />
  </div>
}
