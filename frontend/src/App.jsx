import React, { useEffect, useRef, useState } from 'react'
import { useLocalStorage } from './hooks/useLocalStorage'
import { uploadPdf, ask } from './api'

const DEFAULT_SETTINGS = { apiBase: "http://localhost:8000" }

const Tabs = ({ tab, setTab, ready }) => {
  const tabs = [
    { id: "chat", label: "Chat", disabled: !ready }
    // Removed the Upload tab
  ];
  
  return (
    <div className="p-2">
      {tabs.map(t => (
        <button 
          key={t.id} 
          onClick={() => !t.disabled && setTab(t.id)}
          disabled={t.disabled}
          className={`m-1 px-4 py-2 rounded ${tab === t.id ? "bg-indigo-600 text-white" : "bg-gray-200"} ${t.disabled ? "opacity-50 cursor-not-allowed" : ""}`}
          title={t.disabled ? "Upload a PDF first" : ""}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}

const ChatPanel = ({ apiBase, showToast }) => {
  const [messages, setMessages] = useState([
    { role: "assistant", text: "Hi! Ask a question about your uploaded PDFs." },
  ])
  const [q, setQ] = useState("")
  const [loading, setLoading] = useState(false)
  const listRef = useRef(null)
  
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" })
  }, [messages])

  const askQuestion = async () => {
    const question = q.trim()
    if (!question || loading) return
    
    setQ("")
    setMessages(prev => [...prev, { role: "user", text: question }])
    setLoading(true)
    
    try {
      const data = await ask(question)
      const citations = data.sources ?? []
      setMessages(prev => [...prev, { role: "assistant", text: data.answer, citations }])
      showToast("Question asked successfully!")
    } catch (e) {
      setMessages(prev => [...prev, { role: "assistant", text: `Error: ${e?.response?.data?.detail || e.message}` }])
      showToast(`Error: ${e?.response?.data?.detail || e.message}`, 'error')
    } finally {
      setLoading(false)
    }
  }

  const onKey = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      askQuestion()
    }
  }

  return (
    <div className="max-w-2xl mx-auto px-4 mt-6">
      <div ref={listRef} className="h-[60vh] overflow-y-auto border rounded-xl p-4 space-y-3 bg-white">
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`px-4 py-2 rounded-xl max-w-[70%] text-sm shadow ${
              m.role === "user" ? "bg-blue-100 text-gray-900" : "bg-gray-100"
            }`}>
              <div className="whitespace-pre-wrap">{m.text}</div>
              {m.citations && (
                <div className="mt-2 text-xs opacity-70">
                  Sources: {m.citations.map((c, idx) => (
                    <span key={idx} className="mr-2">
                      {c.doc || c.title}{c.page ? `, p. ${c.page}` : ''}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-3 flex gap-2">
        <textarea 
          value={q} 
          onChange={(e) => setQ(e.target.value)} 
          onKeyDown={onKey} 
          rows={2}
          placeholder="Ask anything..." 
          className="flex-1 border rounded-xl p-3 outline-none focus:ring-2 focus:ring-indigo-500" 
        />
        <button 
          onClick={askQuestion} 
          disabled={loading} 
          className="px-4 py-2 rounded-2xl bg-indigo-600 text-white disabled:opacity-40 min-w-[96px]"
        >
          {loading ? "Asking…" : "Ask"}
        </button>
      </div>
    </div>
  )
}

const UploadPanel = ({ apiBase, onReady, tab, setTab, ready, showToast }) => {
  const [files, setFiles] = useState([])
  const [busy, setBusy] = useState(false)
  const [log, setLog] = useState([])
  const [progress, setProgress] = useState({}) // { [fileId]: percent }
  
  // Reset busy state when files are removed or no files are processing
  useEffect(() => {
    if (files.length === 0 || (!files.some(f => f.status === 'uploading') && !files.some(f => f.status === 'uploaded'))) {
      setBusy(false)
    }
  }, [files])
  
  const pushLog = (msg) => setLog(prev => [msg, ...prev])

  const onPick = (e) => {
    const picked = Array.from(e.target.files || [])
    if (!picked.length) return
    setFiles(prev => [...prev, ...picked.map(f => ({ 
      file: f, 
      status: "queued", 
      id: crypto.randomUUID() 
    }))])
  }

  const uploadOne = async (entry) => {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const formData = new FormData();
      formData.append("file", entry.file);

      xhr.open("POST", `${apiBase}/upload`, true);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) {
          const percent = Math.round((event.loaded / event.total) * 100);
          setProgress(prev => ({ ...prev, [entry.id]: percent }));
        }
      };

      xhr.onload = () => {
        // Don't set to 100% here, keep the last progress value
        if (xhr.status === 200) {
          resolve(JSON.parse(xhr.responseText));
        } else {
          reject(new Error(xhr.statusText));
        }
      };

      xhr.onerror = () => reject(new Error("Upload failed"));
      xhr.send(formData);
    });
  }

  const start = async () => {
    if (!files.length) return
    setBusy(true)
    let signaled = false
    
    pushLog(`🚀 Starting upload of ${files.length} file(s)...`)
    
    for (const f of files) {
      try {
        pushLog(`⬆️ Uploading ${f.file.name} ...`)
        f.status = "uploading"
        setFiles([...files])
        
        const up = await uploadOne(f)
        
        // Immediately clear progress and change status - no delay
        setProgress(prev => {
          const newProgress = { ...prev }
          delete newProgress[f.id]
          return newProgress
        })
        
        f.status = up.processed ? "ready" : "uploaded"
        setFiles([...files])
        
        pushLog(`✅ Processed ${up.filename}`)
        showToast(`Successfully uploaded ${up.filename}`, "success")
        
        if (up.processed && !signaled) {
          signaled = true
          onReady()
        }
      } catch (err) {
        f.status = "error"
        setFiles([...files])
        
        // Clear progress on error
        setProgress(prev => {
          const newProgress = { ...prev }
          delete newProgress[f.id]
          return newProgress
        })
        
        pushLog(`❌ ${f.file.name}: ${err?.response?.data?.detail || err.message}`)
        showToast(`Upload failed: ${f.file.name}`, "error")
        console.error("Upload error:", err)
      }
    }
    setBusy(false)
    pushLog(`🎉 Upload process completed!`)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    const droppedFiles = Array.from(e.dataTransfer.files)
    if (droppedFiles.length) {
      setFiles(prev => [...prev, ...droppedFiles.map(f => ({ 
        file: f, 
        status: "queued", 
        id: crypto.randomUUID() 
      }))])
    }
  }

  return (
    <div className="max-w-4xl mx-auto px-2 sm:px-4 mt-6 grid grid-cols-1 md:grid-cols-3 gap-6">
      <div className="md:col-span-2 bg-white border rounded-2xl p-4">
        <h2 className="text-lg font-semibold mb-2">Upload PDFs</h2>
        <p className="text-sm text-gray-600 mb-4">
          Choose PDFs to upload. The backend will extract & index automatically.
        </p>
        <div className="flex flex-col gap-4">
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            <label htmlFor="pdf-upload" style={{ margin: 0 }}>
              <input
                id="pdf-upload"
                type="file"
                multiple
                accept="application/pdf"
                onChange={onPick}
                style={{ display: 'none' }}
                disabled={files.some(f => f.status === 'ready')}
              />
              <button
                type="button"
                onClick={() => !(busy || files.some(f => f.status === 'uploading')) && document.getElementById('pdf-upload').click()}
                disabled={busy || files.some(f => f.status === 'uploading')}
                style={{
                  padding: '10px 24px',
                  background: (busy || files.some(f => f.status === 'uploading')) ? '#94a3b8' : 'linear-gradient(90deg,#6366f1,#7c3aed)',
                  color: '#fff',
                  border: 'none',
                  borderRadius: '8px',
                  fontWeight: 600,
                  fontSize: '1rem',
                  cursor: (busy || files.some(f => f.status === 'uploading')) ? 'not-allowed' : 'pointer',
                  boxShadow: (busy || files.some(f => f.status === 'uploading')) ? 'none' : '0 2px 8px rgba(99,102,241,0.12)',
                  opacity: (busy || files.some(f => f.status === 'uploading')) ? 0.7 : 1,
                  transition: 'all 0.2s ease'
                }}
              >
                Upload PDF(s)
              </button>
            </label>
            {files.length > 0 && (
              <button
                disabled={busy || files.some(f => f.status === 'uploading') || !files.some(f => f.status === 'queued')}
                onClick={start}
                style={{
                  padding: '10px 24px',
                  background: (busy || files.some(f => f.status === 'uploading') || !files.some(f => f.status === 'queued')) ? '#94a3b8' : '#10b981',
                  color: '#fff',
                  border: 'none',
                  borderRadius: '8px',
                  fontWeight: 600,
                  fontSize: '1rem',
                  cursor: (busy || files.some(f => f.status === 'uploading') || !files.some(f => f.status === 'queued')) ? 'not-allowed' : 'pointer',
                  boxShadow: (busy || files.some(f => f.status === 'uploading') || !files.some(f => f.status === 'queued')) ? 'none' : '0 2px 8px rgba(16,185,129,0.12)',
                  animation: files.length > 0 && !busy && !files.some(f => f.status === 'uploading') && files.some(f => f.status === 'queued') ? 'pulse 2s infinite' : 'none',
                  opacity: (busy || files.some(f => f.status === 'uploading') || !files.some(f => f.status === 'queued')) ? 0.7 : 1,
                  transition: 'all 0.2s ease'
                }}
              >
                {busy ? (
                  <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ 
                      width: '12px', 
                      height: '12px', 
                      border: '2px solid #ffffff', 
                      borderTop: '2px solid transparent', 
                      borderRadius: '50%', 
                      animation: 'spin 1s linear infinite' 
                    }}></span>
                    Processing...
                  </span>
                ) : files.some(f => f.status === 'uploading' || f.status === 'uploaded') ? (
                  'Processing...'
                ) : !files.some(f => f.status === 'queued') ? (
                  'Complete'
                ) : (
                  `Start (${files.filter(f => f.status === 'queued').length})`
                )}
              </button>
            )}
          </div>
          {files.length === 0 && (
            <div style={{ 
              padding: '16px', 
              background: '#f0f9ff', 
              border: '1px solid #0ea5e9', 
              borderRadius: '8px',
              fontSize: '14px',
              color: '#0c4a6e'
            }}>
              <strong>📋 Instructions:</strong>
              <ol style={{ margin: '8px 0', paddingLeft: '20px' }}>
                <li>Click "Upload PDF(s)" to select your files</li>
                <li>Click "Start Upload" to process them</li>
                <li>Wait for processing to complete</li>
                <li>Chat tab will become available!</li>
              </ol>
            </div>
          )}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: '8px' }}>
            {files.map((f) => (
              <span
                key={f.id}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  background: '#f3f4f6',
                  borderRadius: '16px',
                  padding: '6px 12px',
                  fontSize: '0.95rem',
                  boxShadow: '0 1px 4px rgba(0,0,0,0.06)',
                  position: 'relative',
                  minWidth: '120px'
                }}
              >
                {/* PDF Icon */}
                <span style={{ marginRight: '8px', fontSize: '1.2rem', color: '#6366f1' }}>📄</span>
                {/* Filename and size */}
                <span style={{ marginRight: '8px', maxWidth: '90px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {f.file.name}
                </span>
                <span style={{ fontSize: '0.85rem', color: '#888', marginRight: '8px' }}>
                  {(f.file.size / 1024).toFixed(1)} KB
                </span>
                {/* Remove button */}
                <button
                  onClick={() => {
                    setFiles(files.filter(file => file.id !== f.id))
                    // Reload page when file is removed to reset all states
                    setTimeout(() => window.location.reload(), 100)
                  }}
                  style={{
                    marginLeft: '8px',
                    background: 'none',
                    border: 'none',
                    color: '#ef4444',
                    fontWeight: 'bold',
                    fontSize: '1.1rem',
                    cursor: 'pointer'
                  }}
                  title="Remove"
                >
                  ×
                </button>
                {/* Progress bar */}
                {f.status === "uploading" && (
                  <div style={{
                    position: 'absolute',
                    left: 0,
                    bottom: -6,
                    width: '100%',
                    height: '4px',
                    background: '#ddd',
                    borderRadius: '2px',
                    overflow: 'hidden'
                  }}>
                    <div style={{
                      width: `${progress[f.id] || 0}%`,
                      height: '100%',
                      background: 'linear-gradient(90deg,#6366f1,#7c3aed)',
                      transition: 'width 0.2s'
                    }} />
                  </div>
                )}
              </span>
            ))}
          </div>
        </div>
        <div
          onDrop={handleDrop}
          onDragOver={e => e.preventDefault()}
          style={{
            border: '2px dashed #6366f1',
            borderRadius: '12px',
            padding: '32px',
            textAlign: 'center',
            background: '#f8fafc',
            marginBottom: '16px',
            cursor: 'pointer'
          }}
        >
          <p>Drag & drop PDF files here, or click "Upload PDF(s)"</p>
        </div>
        {/* Move Tabs here, below file input and start button */}
        <div style={{ width: '100%', display: 'flex', justifyContent: 'center', marginTop: '24px' }}>
          <Tabs tab={tab} setTab={setTab} ready={ready} />
        </div>
        <div className="mt-4 space-y-2">
          {files.map((f) => (
            <div key={f.id} style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              border: '1px solid #e5e7eb',
              borderRadius: '12px',
              padding: '12px 16px',
              backgroundColor: '#ffffff',
              boxShadow: '0 1px 3px rgba(0,0,0,0.1)',
              marginBottom: '8px'
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                <div style={{ fontSize: '18px', color: '#3b82f6' }}>📄</div>
                <div style={{ 
                  fontSize: '14px', 
                  fontWeight: '500', 
                  color: '#374151',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                  maxWidth: '200px'
                }}>
                  {f.file.name}
                </div>
              </div>
              {/* Enhanced Status Badge */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                {f.status === 'queued' && (
                  <span style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    padding: '6px 12px',
                    borderRadius: '20px',
                    fontSize: '12px',
                    fontWeight: '500',
                    backgroundColor: '#f3f4f6',
                    color: '#374151'
                  }}>
                    <div style={{
                      width: '8px',
                      height: '8px',
                      backgroundColor: '#9ca3af',
                      borderRadius: '50%',
                      marginRight: '8px'
                    }}></div>
                    Queued
                  </span>
                )}
                {f.status === 'uploading' && (
                  <span style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    padding: '6px 12px',
                    borderRadius: '20px',
                    fontSize: '12px',
                    fontWeight: '500',
                    backgroundColor: '#dbeafe',
                    color: '#1d4ed8',
                    animation: 'pulse 2s infinite'
                  }}>
                    <div style={{
                      width: '8px',
                      height: '8px',
                      backgroundColor: '#3b82f6',
                      borderRadius: '50%',
                      marginRight: '8px',
                      animation: 'ping 1s infinite'
                    }}></div>
                    Uploading...
                  </span>
                )}
                {f.status === 'uploaded' && (
                  <span style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    padding: '6px 12px',
                    borderRadius: '20px',
                    fontSize: '12px',
                    fontWeight: '500',
                    backgroundColor: '#fef3c7',
                    color: '#b45309'
                  }}>
                    <div style={{
                      width: '8px',
                      height: '8px',
                      backgroundColor: '#f59e0b',
                      borderRadius: '50%',
                      marginRight: '8px'
                    }}></div>
                    Processing
                  </span>
                )}
                {f.status === 'ready' && (
                  <span style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    padding: '6px 12px',
                    borderRadius: '20px',
                    fontSize: '12px',
                    fontWeight: '500',
                    backgroundColor: '#dcfce7',
                    color: '#166534'
                  }}>
                    <div style={{
                      width: '8px',
                      height: '8px',
                      backgroundColor: '#22c55e',
                      borderRadius: '50%',
                      marginRight: '8px'
                    }}></div>
                    ✅ Ready
                  </span>
                )}
                {f.status === 'error' && (
                  <span style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    padding: '6px 12px',
                    borderRadius: '20px',
                    fontSize: '12px',
                    fontWeight: '500',
                    backgroundColor: '#fee2e2',
                    color: '#dc2626'
                  }}>
                    <div style={{
                      width: '8px',
                      height: '8px',
                      backgroundColor: '#ef4444',
                      borderRadius: '50%',
                      marginRight: '8px'
                    }}></div>
                    ❌ Error
                  </span>
                )}
                {/* Progress percentage for uploading files */}
                {f.status === 'uploading' && progress[f.id] && progress[f.id] < 100 && (
                  <span style={{
                    fontSize: '11px',
                    color: '#1d4ed8',
                    fontFamily: 'monospace',
                    backgroundColor: '#eff6ff',
                    padding: '4px 8px',
                    borderRadius: '4px',
                    fontWeight: '600'
                  }}>
                    {progress[f.id]}%
                  </span>
                )}
              </div>
            </div>
          ))}
          {!files.length && (
            <div className="text-sm text-gray-500 border rounded-xl p-3">
              No files yet. Pick some PDFs above.
            </div>
          )}
        </div>
      </div>
      <div className="bg-white border rounded-2xl p-4 mt-4 md:mt-0">
        <h3 className="font-semibold mb-2 text-gray-800">📊 Activity Log</h3>
        <div className="h-64 overflow-auto text-sm space-y-2">
          {log.map((l, i) => (
            <div key={i} className={`p-3 rounded-lg border-l-4 ${
              l.includes('✅') ? 'border-green-500 bg-green-50 text-green-800' :
              l.includes('❌') ? 'border-red-500 bg-red-50 text-red-800' :
              l.includes('⬆️') ? 'border-blue-500 bg-blue-50 text-blue-800' :
              l.includes('🚀') ? 'border-purple-500 bg-purple-50 text-purple-800' :
              l.includes('🎉') ? 'border-green-500 bg-green-100 text-green-800' :
              'border-gray-300 bg-gray-50 text-gray-700'
            }`}>
              <div className="flex items-center space-x-2">
                <span className="text-xs text-gray-500 font-mono">
                  {new Date().toLocaleTimeString()}
                </span>
                <span className="flex-1">{l}</span>
              </div>
            </div>
          ))}
          {!log.length && (
            <div className="text-gray-500 text-center py-8">
              <div className="text-2xl mb-2">📝</div>
              <div>No activity yet.</div>
              <div className="text-xs mt-1">Upload progress will appear here</div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function Toast({ message, type, onClose }) {
  if (!message) return null;
  return (
    <div
      style={{
        position: 'fixed',
        top: '32px',
        right: '32px',
        zIndex: 1000,
        background: type === 'error' ? '#ef4444' : '#22c55e',
        color: '#fff',
        padding: '14px 28px',
        borderRadius: '8px',
        boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
        fontWeight: 'bold',
        fontSize: '1rem',
        transition: 'opacity 0.3s'
      }}
      onClick={onClose}
    >
      {message}
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState("upload")
  const [settings, setLocalSettings] = useLocalStorage("gl_settings", DEFAULT_SETTINGS)
  const [ready, setReady] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("gl_ready") || "false")
    } catch {
      return false
    }
  })
  const [toast, setToast] = useState({ message: '', type: 'success' });
  
  useEffect(() => {
    localStorage.setItem("gl_ready", JSON.stringify(ready))
  }, [ready])
  
  useEffect(() => {
    if (!ready && tab !== "upload") setTab("upload")
  }, [ready, tab])

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast({ message: '', type }), 3000);
  };

  return (
    <div className="min-h-screen bg-gradient-to-b from-gray-50 to-white">
      <header style={{
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'center',
  marginTop: '32px',
  marginBottom: '32px'
}}>
  <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: '16px', marginBottom: '8px' }}>
    {/* Logo Example (SVG or Emoji) */}
    <span style={{
      width: '48px',
      height: '48px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      background: 'linear-gradient(135deg,#00bfae,#6366f1)',
      borderRadius: '50%',
      boxShadow: '0 2px 8px rgba(0,191,174,0.12)',
      fontSize: '2rem'
    }}>
      {/* Replace with your logo image if available */}
      <span role="img" aria-label="logo">🧠</span>
    </span>
    <h1
      style={{
        textAlign: 'center',
        color: '#3b2f7f',
        fontWeight: '900',
        fontSize: '2.5rem',
        letterSpacing: '1px',
        fontFamily: 'Segoe UI, Arial, sans-serif',
        textShadow: '0 2px 8px rgba(59,47,127,0.08)'
      }}
    >
      NeoLens
    </h1>
    <span style={{ position: 'relative', display: 'inline-block' }}>
      <span
        style={{
          background: '#6366f1',
          color: '#fff',
          borderRadius: '50%',
          width: '24px',
          height: '24px',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontWeight: 'bold',
          cursor: 'pointer'
        }}
        tabIndex={0}
        aria-label="Help"
      >
        ?
      </span>
      <span
        style={{
          visibility: 'hidden',
          opacity: 0,
          position: 'absolute',
          top: '32px',
          left: '50%',
          transform: 'translateX(-50%)',
          background: '#fff',
          color: '#222',
          padding: '8px 16px',
          borderRadius: '8px',
          boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
          fontSize: '0.95rem',
          width: '220px',
          transition: 'opacity 0.2s',
          zIndex: 10
        }}
        className="tooltip"
      >
        Upload a PDF to enable chat. Ask questions and get page-cited answers using Neo4j and LangChain.
      </span>
      <style>
        {`
          .tooltip:hover,
          .tooltip:focus,
          .tooltip:active {
            visibility: visible !important;
            opacity: 1 !important;
          }
          span[aria-label="Help"]:hover + .tooltip,
          span[aria-label="Help"]:focus + .tooltip {
            visibility: visible !important;
            opacity: 1 !important;
          }
        `}
      </style>
    </span>
  </div>
</header>
      <div
        style={{
          animation: 'fadeIn 0.6s',
          width: '100%'
        }}
      >
        {tab === "upload" && (
          <UploadPanel
            apiBase={settings.apiBase}
            onReady={() => setReady(true)}
            tab={tab}
            setTab={setTab}
            ready={ready}
            showToast={showToast}
          />
        )}
        {ready && tab === "chat" && <ChatPanel apiBase={settings.apiBase} showToast={showToast} />}
      </div>
      <p className="mt-8 text-center text-sm text-gray-500 px-4">
        Make sure Neo4j + API are running. Upload a PDF, then ask questions with page-cited answers.
      </p>
      {/* Footer Branding */}
<footer style={{
  marginTop: '48px',
  textAlign: 'center',
  color: '#6366f1',
  fontWeight: 'bold',
  fontSize: '1rem',
  letterSpacing: '1px'
}}>
  Powered by NeoLens & LangChain — NeoLens &copy; {new Date().getFullYear()}
</footer>
      <Toast message={toast.message} type={toast.type} onClose={() => setToast({ message: '', type: toast.type })} />
      <style>
        {`
          @keyframes fadeIn {
            from { opacity: 0; transform: translateY(16px);}
            to { opacity: 1; transform: translateY(0);}
          }
        `}
      </style>
    </div>
  )
}