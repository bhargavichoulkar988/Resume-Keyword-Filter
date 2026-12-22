import React, { useState } from 'react'
import axios from 'axios'
import UploadZone from './components/UploadZone'
import KeywordInput from './components/KeywordInput'
import RankList from './components/RankList'


const API_URL = import.meta.env.VITE_API_URL || 'https://resume-keyword-filter.onrender.com'

export default function App() {
  const [files, setFiles]       = useState([])
  const [keywords, setKeywords] = useState([])  // [{ keyword, weight }]
  const [results, setResults]   = useState([])
  const [loading, setLoading]   = useState(false)
  const [error, setError]       = useState('')

  const analyze = async () => {
    setError('')
    if (!keywords.length) return setError('Please add at least one keyword.')
    if (!files.length)    return setError('Please upload at least one resume.')

    const form = new FormData()
    files.forEach(f => form.append('files', f))
    form.append('keywords', JSON.stringify(keywords))

    setLoading(true)
    setResults([])
    try {
      const { data } = await axios.post(`${API_URL}/upload`, form)
      setResults(data.results)
    } catch (error) {
      const response = axios.isAxiosError(error) ? error.response : undefined
      const detail = response?.data?.detail

      if (typeof detail === 'string') {
        setError(detail)
      } else if (response) {
        setError(`Backend request failed (${response.status}). Please try again.`)
      } else {
        setError('No response from the backend. It may be waking up; please try again in a moment.')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <div className="hero">
        <h1><i className="bi bi-file-earmark-person me-2"></i>Resume Keyword Filter</h1>
        <p>Upload resumes, set keyword weights, and instantly see who ranks highest.</p>
      </div>

      <div className="container py-5">
        <div className="row justify-content-center">
          <div className="col-lg-8">

            <UploadZone files={files} setFiles={setFiles} />
            <KeywordInput keywords={keywords} setKeywords={setKeywords} />

            {error && (
              <div className="alert alert-danger d-flex align-items-center gap-2">
                <i className="bi bi-exclamation-triangle-fill"></i> {error}
              </div>
            )}

            <div className="text-center mb-4">
              <button className="btn btn-primary btn-lg px-5" onClick={analyze} disabled={loading}>
                {loading
                  ? <><span className="spinner-border spinner-border-sm me-2"></span>Analyzing...</>
                  : <><i className="bi bi-search me-2"></i>Analyze &amp; Rank</>
                }
              </button>
            </div>

            <RankList results={results} />

          </div>
        </div>
      </div>
    </>
  )
}
