import React, { useRef, useState } from 'react'

export default function UploadZone({ files, setFiles }) {
  const inputRef = useRef()
  const [over, setOver] = useState(false)
  const [fileError, setFileError] = useState('')

  const fileKey = file => `${file.name}:${file.size}:${file.lastModified}`

  const addFiles = (incoming) => {
    const selected = [...incoming]
    const pdfs = selected.filter(f => f.name.toLowerCase().endsWith('.pdf'))
    setFileError(pdfs.length === selected.length ? '' : 'Only PDF files can be uploaded.')
    setFiles(prev => {
      const existing = new Set(prev.map(fileKey))
      return [...prev, ...pdfs.filter(file => !existing.has(fileKey(file)))]
    })
  }

  const remove = file => setFiles(prev => prev.filter(f => fileKey(f) !== fileKey(file)))

  return (
    <div className="card-panel">
      <h5 className="mb-3"><i className="bi bi-cloud-upload text-primary me-2"></i>Upload Resumes</h5>

      <div
        className={`drop-zone${over ? ' over' : ''}`}
        onClick={() => inputRef.current?.click()}
        onDragOver={e => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); addFiles(e.dataTransfer.files) }}
      >
        <i className="bi bi-file-earmark-arrow-up"></i>
        Drag &amp; drop PDF resumes here, or click to browse
        <div><small className="text-muted">Multiple files supported</small></div>
      </div>

      <input ref={inputRef} type="file" accept=".pdf" multiple hidden
        onChange={e => {
          addFiles(e.target.files)
          e.target.value = ''
        }} />

      {fileError && <div className="alert alert-danger mt-3 mb-0" role="alert">{fileError}</div>}
      <div className="mt-3">
        {files.map(f => (
          <div key={fileKey(f)} className="file-row">
            <i className="bi bi-file-earmark-pdf text-danger"></i>
            <span className="flex-grow-1">{f.name}</span>
            <small className="text-muted">{(f.size / 1024).toFixed(1)} KB</small>
            <button type="button" className="btn btn-sm btn-link text-danger p-0" onClick={() => remove(f)}>
              <i className="bi bi-x-circle"></i>
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}
