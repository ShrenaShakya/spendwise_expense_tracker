import { useEffect, useState } from 'react'
import './App.css'

function App() {
  const [status, setStatus] = useState('Checking backend...')

  useEffect(() => {
    fetch('/api/health')
      .then(response => {
        if (!response.ok) {
          throw new Error('Request failed')
        }
        return response.json()
      })
      .then(data => {
        setStatus(
          data.status === 'healthy'
            ? 'Backend connected successfully!'
            : 'Unexpected backend response'
        )
      })
      .catch(() => {
        setStatus('Backend connection failed')
      })
  }, [])

  return (
    <div>
      <h1>SpendWise</h1>
      <p>{status}</p>
    </div>
  )
}

export default App
