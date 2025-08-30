import React, { useState } from 'react';

function App2() {
  const [isPdfUploaded, setIsPdfUploaded] = useState(false);

  const handlePdfUpload = (event) => {
    if (event.target.files.length > 0) {
      setIsPdfUploaded(true);
    }
  };

  return (
    <div style={{
      fontFamily: 'Segoe UI, Arial, sans-serif',
      background: '#f6f8fa',
      minHeight: '100vh',
      padding: '40px'
    }}>
      <div style={{
        maxWidth: '400px',
        margin: '0 auto',
        background: '#fff',
        borderRadius: '12px',
        boxShadow: '0 2px 8px rgba(0,0,0,0.07)',
        padding: '32px'
      }}>
        <h1 style={{ textAlign: 'center', color: '#2d3748', marginBottom: '24px' }}>
          PDFChatBot
        </h1>
        <label
          htmlFor="pdf-upload"
          style={{
            display: 'block',
            marginBottom: '16px',
            fontWeight: '500',
            color: '#4a5568'
          }}
        >
          Upload your PDF to start chatting:
        </label>
        <input
          id="pdf-upload"
          type="file"
          accept="application/pdf"
          onChange={handlePdfUpload}
          style={{
            marginBottom: '24px',
            width: '100%',
            padding: '8px'
          }}
        />
        {/* Chat button is hidden until a PDF is uploaded */}
        {isPdfUploaded && (
          <button
            style={{
              width: '100%',
              padding: '12px',
              background: '#3182ce',
              color: '#fff',
              border: 'none',
              borderRadius: '6px',
              fontWeight: '600',
              fontSize: '16px',
              cursor: 'pointer',
              boxShadow: '0 1px 4px rgba(49,130,206,0.12)'
            }}
          >
            Chat
          </button>
        )}
      </div>
    </div>
  );
}

export default App2;