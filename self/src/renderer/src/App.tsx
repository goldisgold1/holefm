import { Navigate, Route, Routes, useParams } from 'react-router-dom'
import { lazy, Suspense, useEffect, type ComponentType, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AppShell } from './components/AppShell'

// Each page loads on first visit, so the browser and the desktop shell only
// parse what is on screen.
function page<T extends Record<string, unknown>>(load: () => Promise<T>, name: keyof T) {
  return lazy(async () => ({ default: (await load())[name] as ComponentType }))
}

const CoreDashboardPage = page(() => import('./pages/CoreDashboardPage'), 'CoreDashboardPage')
const FloorMapperPage = page(() => import('./pages/MeasurementPages'), 'FloorMapperPage')
const MetricsPage = page(() => import('./pages/MeasurementPages'), 'MetricsPage')
const DriveVacuumPage = page(() => import('./pages/IdentityPages'), 'DriveVacuumPage')
const IdentityVotesPage = page(() => import('./pages/ExecutionPages'), 'IdentityVotesPage')
const SettingsPage = page(() => import('./pages/IntegrationPages'), 'SettingsPage')
const WorkspaceDatabasePage = page(() => import('./pages/WorkspaceDatabasePage'), 'WorkspaceDatabasePage')
const NativeCalendar = page(() => import('./pages/WorkspaceClonePage'), 'NativeCalendar')
const FocusHudPage = page(() => import('./pages/FocusHudPage'), 'FocusHudPage')
const FitnessPage = page(() => import('./pages/FitnessPage'), 'FitnessPage')
const TimeTrackingPage = page(() => import('./pages/TimeTrackingPage'), 'TimeTrackingPage')
const ResistancePage = page(() => import('./pages/ResistancePage'), 'ResistancePage')
const PerformancePage = page(() => import('./pages/PerformancePage'), 'PerformancePage')
const LevelingPage = page(() => import('./pages/LevelingPage'), 'LevelingPage')
const MilestoneRewardsPage = page(() => import('./pages/LevelingPage'), 'MilestoneRewardsPage')
const RewardsPage = page(() => import('./pages/LevelingPage'), 'RewardsPage')
const PriorityHistoryPage = page(() => import('./pages/PriorityHistoryPage'), 'PriorityHistoryPage')
const CompletionCelebrationOverlayPage = page(() => import('./components/CompletionCelebration'), 'CompletionCelebrationOverlayPage')
const AreasPage = page(() => import('./pages/AreasPage'), 'AreasPage')
const MorningRoutinePage = page(() => import('./pages/MorningRoutinePage'), 'MorningRoutinePage')
const SleepPage = page(() => import('./pages/SleepPage'), 'SleepPage')
const TasksProjectsPage = page(() => import('./pages/TasksProjectsPage'), 'default')
const HudMapPage = page(() => import('./pages/HudMapPage'), 'HudMapPage')
const AccountingPage = page(() => import('./pages/AccountingPage'), 'default')
const OrganizationPage = page(() => import('./pages/OrganizationPage'), 'OrganizationPage')
const AccountPage = page(() => import('./pages/AccountPage'), 'AccountPage')
const ServerAdminPage = page(() => import('./pages/ServerAdminPage'), 'ServerAdminPage')
const JoinOrganizationPage = page(() => import('./pages/OrganizationPage'), 'JoinOrganizationPage')

const coreDatabaseIds = new Set([
  'db_goals',
  'db_input_goals',
  'db_metrics',
  'db_floors',
  'db_identity_votes',
  'db_resistance',
  'db_drive_vacuum',
  'db_fitness',
  'db_meals',
  'db_areas'
])

function CoreDatabaseRoute() {
  const { databaseId } = useParams()
  return databaseId && coreDatabaseIds.has(databaseId)
    ? <WorkspaceDatabasePage />
    : <Navigate to="/" replace />
}

function Loading({ children }: { children: ReactNode }) {
  return <Suspense fallback={<div className="h-page-loading" aria-busy="true" />}>{children}</Suspense>
}

export default function App() {
  const queryClient = useQueryClient()
  useEffect(() => window.transcendence.company.onDataChanged(() => {
    for (const key of ['planning', 'workspace-records', 'entities', 'workspace', 'bootstrap', 'preset', 'command-center', 'gamification', 'company']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }), [queryClient])
  return (
    <Routes>
      <Route path="hud" element={<Loading><FocusHudPage /></Loading>} />
      <Route path="hud-map" element={<Loading><HudMapPage /></Loading>} />
      <Route path="celebration" element={<Loading><CompletionCelebrationOverlayPage /></Loading>} />
      <Route element={<AppShell />}>
        <Route index element={<Loading><CoreDashboardPage /></Loading>} />
        <Route path="database/:databaseId" element={<Loading><CoreDatabaseRoute /></Loading>} />
        <Route path="calendar" element={<Loading><NativeCalendar /></Loading>} />
        <Route path="fitness" element={<Loading><FitnessPage /></Loading>} />
        <Route path="sleep" element={<Loading><SleepPage /></Loading>} />
        <Route path="areas" element={<Loading><AreasPage /></Loading>} />
        <Route path="accounting" element={<Loading><AccountingPage /></Loading>} />
        <Route path="morning-routine" element={<Loading><MorningRoutinePage /></Loading>} />
        <Route path="time" element={<Loading><TimeTrackingPage /></Loading>} />
        <Route path="performance" element={<Loading><PerformancePage /></Loading>} />
        <Route path="priorities" element={<Loading><PriorityHistoryPage /></Loading>} />
        <Route path="tasks" element={<Loading><TasksProjectsPage /></Loading>} />
        <Route path="metrics" element={<Loading><MetricsPage /></Loading>} />
        <Route path="drive" element={<Loading><DriveVacuumPage /></Loading>} />
        <Route path="identity" element={<Loading><IdentityVotesPage /></Loading>} />
        <Route path="floors" element={<Loading><FloorMapperPage /></Loading>} />
        <Route path="resistance" element={<Loading><ResistancePage /></Loading>} />
        <Route path="leveling" element={<Loading><LevelingPage /></Loading>} />
        <Route path="levels" element={<Navigate to="/leveling" replace />} />
        <Route path="milestone-rewards" element={<Loading><MilestoneRewardsPage /></Loading>} />
        <Route path="rewards" element={<Loading><RewardsPage /></Loading>} />
        <Route path="config" element={<Navigate to="/leveling" replace />} />
        <Route path="settings" element={<Loading><SettingsPage /></Loading>} />
        <Route path="organization" element={<Loading><OrganizationPage /></Loading>} />
        <Route path="join/:code" element={<Loading><JoinOrganizationPage /></Loading>} />
        <Route path="account" element={<Loading><AccountPage /></Loading>} />
        <Route path="admin" element={<Loading><ServerAdminPage /></Loading>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
