import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import App from './App'
import './styles/index.css'

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1, staleTime: 5000 } } })

class Boundary extends React.Component<{ children: React.ReactNode }, { err?: Error }> {
  state: { err?: Error } = {}
  static getDerivedStateFromError(err: Error) { return { err } }
  render() {
    if (this.state.err) return <div style={{ padding: 40, fontFamily: 'sans-serif' }}><h2>页面出错了</h2><pre style={{ whiteSpace: 'pre-wrap' }}>{this.state.err.message}</pre><button onClick={() => location.reload()}>刷新</button></div>
    return this.props.children
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <Boundary><QueryClientProvider client={qc}><BrowserRouter><App /></BrowserRouter></QueryClientProvider></Boundary>,
)
