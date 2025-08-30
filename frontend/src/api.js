import axios from 'axios'
const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'

export async function uploadPdf(file) {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await axios.post(`${API_BASE}/upload`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
  return data
}

export async function ask(question) {
  const { data } = await axios.post(`${API_BASE}/ask`, { question, top_k: 6 })
  return data
}