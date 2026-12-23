import React, { useState } from 'react'
import axios from 'axios'
import UploadZone from './components/UploadZone'
import KeywordInput from './components/KeywordInput'
import RankList from './components/RankList'


const API_URL = (import.meta.env.VITE_API_URL || 'https://resume-keyword-filter.onrender.com').replace(/\/+$/, '')

export default function App() {
  const [files, setFiles]       = useState([])
  const [keywords, setKeywords] = useState([])  // [{ keyword, weight }]
  const [results, setResults]   = useState([])
  const [loading, setLoading]   = useState(false)
  const [error, setError]       = useState('')
  const [warning, setWarning]   = useState('')

  const analyze = async () => {
    setError('')
    setWarning('')
    if (!keywords.length) return setError('Please add at least one keyword.')
    if (!files.length)    return setError('Please upload at least one resume.')

    const form = new FormData()
    files.forEach(f => form.append('files', f))
    form.append('keywords', JSON.stringify(keywords))

    setLoading(true)
    setResults([])
    try {
      const { data } = await axios.post(`${API_URL}/upload`, form, { timeout: 120000 })
      if (!Array.isArray(data?.results)) {
        throw new Error('The backend returned an invalid analysis response.')
      }
      setResults(data.results)
      if (Array.isArray(data.warnings) && data.warnings.length) {
        setWarning(data.warnings.join(' '))
      }
    } catch (error) {
      const response = axios.isAxiosError(error) ? error.response : undefined
      const detail = response?.data?.detail

      if (typeof detail === 'string') {
        setError(detail)
      } else if (Array.isArray(detail)) {
        setError(detail.map(issue => issue.msg).filter(Boolean).join(' ') || 'The uploaded data is invalid.')
      } else if (response) {
        setError(response.status >= 500
          ? 'The backend could not analyze these resumes. Please try again later.'
          : `Backend request failed (${response.status}). Please check the files and keywords.`)
      } else if (axios.isAxiosError(error) && error.code === 'ECONNABORTED') {
        setError('Analysis took too long. Try fewer or smaller PDF files.')
      } else if (axios.isAxiosError(error)) {
        setError('No response from the backend. Check your connection; the service may also be waking up.')
      } else {
        setError(error instanceof Error ? error.message : 'An unexpected error occurred during analysis.')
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
              <div className="alert alert-danger d-flex align-items-center gap-2" role="alert">
                <i className="bi bi-exclamation-triangle-fill"></i> {error}
              </div>
            )}
            {warning && (
              <div className="alert alert-warning d-flex align-items-center gap-2" role="status">
                <i className="bi bi-exclamation-circle-fill"></i> {warning}
              </div>
            )}

            <div className="text-center mb-4">
              <button type="button" className="btn btn-primary btn-lg px-5" onClick={analyze} disabled={loading}>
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
