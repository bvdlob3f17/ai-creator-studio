import { Navigate, Route, Routes } from 'react-router-dom'
import AppLayout from './layouts/AppLayout'
import DashboardPage from './pages/dashboard/DashboardPage'
import IntelligencePage from './pages/intelligence/IntelligencePage'
import TopicsPage from './pages/topics/TopicsPage'
import EditorPage from './pages/editor/EditorPage'
import VisualStudioPage from './pages/visual-studio/VisualStudioPage'
import PublishingPage from './pages/publishing/PublishingPage'
import CalendarPage from './pages/calendar/CalendarPage'
import TasksPage from './pages/tasks/TasksPage'
import AnalyticsPage from './pages/analytics/AnalyticsPage'
import ArticlesPage from './pages/articles/ArticlesPage'
import AssetsPage from './pages/assets/AssetsPage'
import SettingsPage from './pages/settings/SettingsPage'
import AgentWorkspacePage from './pages/agent/AgentWorkspacePage'
import ViralCasesPage from './pages/viral/ViralCasesPage'
import WechatEditorPage from './pages/wechat/WechatEditorPage'
import VideoClipperPage from './pages/video-clipper/VideoClipperPage'
import ToolsHubPage from './pages/tools/ToolsHubPage'
import KnowledgeBasePage from './pages/knowledge/KnowledgeBasePage'
import CustomerServicePage from './pages/customer-service/CustomerServicePage'
import AuthGate from './components/AuthGate'

export default function App() {
  return (
    <AuthGate>
      <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="agent" element={<AgentWorkspacePage />} />
        <Route path="intelligence" element={<IntelligencePage />} />
        <Route path="viral-cases" element={<ViralCasesPage />} />
        <Route path="topics" element={<TopicsPage />} />
        <Route path="editor" element={<EditorPage />} />
        <Route path="wechat-editor" element={<WechatEditorPage />} />
        <Route path="video-clipper" element={<VideoClipperPage />} />
        <Route path="visual-studio" element={<VisualStudioPage />} />
        <Route path="publishing" element={<PublishingPage />} />
        <Route path="calendar" element={<CalendarPage />} />
        <Route path="tasks" element={<TasksPage />} />
        <Route path="workflows" element={<Navigate to="/tasks" replace />} />
        <Route path="analytics" element={<AnalyticsPage />} />
        <Route path="articles" element={<ArticlesPage />} />
        <Route path="assets" element={<AssetsPage />} />
        <Route path="tools" element={<ToolsHubPage />} />
        <Route path="knowledge" element={<KnowledgeBasePage />} />
        <Route path="customer-service" element={<CustomerServicePage />} />
        <Route path="settings" element={<Navigate to="/settings/persona" replace />} />
        <Route path="settings/:tab" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
    </AuthGate>
  )
}
