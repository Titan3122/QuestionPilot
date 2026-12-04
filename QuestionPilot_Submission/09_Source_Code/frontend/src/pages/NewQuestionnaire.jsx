import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, uploadToS3 } from '../api.js';
import { Alert, Field } from '../components/ui.jsx';
import { validateQuestionnaireFile } from '../validate.js';

// Screen 05: upload, confirm which columns hold the questions/answers, start processing.
export default function NewQuestionnaire() {
  const nav = useNavigate();
  const [file, setFile] = useState(null);
  const [customer, setCustomer] = useState('');
  const [fileError, setFileError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [qid, setQid] = useState('');
  const [preview, setPreview] = useState(null);
  const [sel, setSel] = useState({ sheet: '', header_row: 1, question_column: 1, answer_column: 2 });

  async function loadPreview(id, params) {
    const p = await api.previewQuestionnaire(id, params);
    setPreview(p);
    setSel({ sheet: p.sheet, header_row: p.header_row, question_column: p.question_column, answer_column: p.answer_column });
  }

  async function upload(e) {
    e.preventDefault();
    const msg = validateQuestionnaireFile(file);
    setFileError(msg);
    if (msg) return;
    setBusy(true); setError('');
    try {
      const u = await api.questionnaireUploadUrl({ filename: file.name, size: file.size, ...(customer.trim() ? { customer: customer.trim() } : {}) });
      await uploadToS3(u, file);
      setQid(u.questionnaire_id);
      await loadPreview(u.questionnaire_id);
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  async function reparse(next) {
    setSel(next); setBusy(true); setError('');
    try { await loadPreview(qid, { sheet: next.sheet, header_row: next.header_row }); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  async function start() {
    if (sel.question_column === sel.answer_column) return setError('The question and answer columns must be different.');
    setBusy(true); setError('');
    try { await api.startQuestionnaire(qid, sel); nav(`/questionnaires/${qid}`); } catch (err) { setError(err.message); setBusy(false); }
  }

  async function cancel() {
    if (qid) { try { await api.deleteQuestionnaire(qid); } catch { /* the upload is cleaned up by the lifecycle rule */ } }
    nav('/questionnaires');
  }

  if (!preview) {
    return (
      <>
        <h2>New questionnaire</h2>
        <form className="card" onSubmit={upload} noValidate style={{ maxWidth: 640 }}>
          <Alert>{error}</Alert>
          <Field label="Excel questionnaire (.xlsx, up to 5 MB)" error={fileError}>
            <input type="file" accept=".xlsx" onChange={(e) => { setFile(e.target.files[0] || null); setFileError(''); }} />
          </Field>
          <Field label="Customer name (optional)"><input value={customer} maxLength={120} onChange={(e) => setCustomer(e.target.value)} placeholder="e.g. Helios Retail" /></Field>
          <div className="row" style={{ marginTop: 18 }}>
            <button className="btn primary" disabled={busy}>{busy ? 'Uploading...' : 'Upload and preview'}</button>
            <button type="button" className="btn" onClick={() => nav('/questionnaires')}>Cancel</button>
          </div>
        </form>
      </>
    );
  }

  const cols = preview.columns || [];
  return (
    <>
      <h2>Check the detected columns</h2>
      <div className="card">
        <Alert>{error}</Alert>
        {preview.question_count === 0 && <Alert kind="warn">No questions were found with these settings. Try another sheet or header row.</Alert>}
        <div className="cols2">
          <Field label="Sheet"><select value={sel.sheet} onChange={(e) => reparse({ ...sel, sheet: e.target.value })}>{preview.sheets.map((s) => <option key={s}>{s}</option>)}</select></Field>
          <Field label="Header row"><input type="number" min={1} max={200} value={sel.header_row} onChange={(e) => setSel({ ...sel, header_row: Number(e.target.value) })} onBlur={() => reparse(sel)} /></Field>
          <Field label="Question column"><select value={sel.question_column} onChange={(e) => setSel({ ...sel, question_column: Number(e.target.value) })}>{cols.map((c, i) => <option key={i} value={i + 1}>{c || `Column ${i + 1}`}</option>)}</select></Field>
          <Field label="Answer column (answers are written here)"><select value={sel.answer_column} onChange={(e) => setSel({ ...sel, answer_column: Number(e.target.value) })}>{cols.map((c, i) => <option key={i} value={i + 1}>{c || `Column ${i + 1}`}</option>)}</select></Field>
        </div>
        <h3 style={{ marginTop: 20 }}>{preview.question_count} questions found. First rows:</h3>
        <ol>{(preview.sample || []).map((s, i) => <li key={i}>{s}</li>)}</ol>
        <div className="row" style={{ marginTop: 14 }}>
          <button className="btn primary" onClick={start} disabled={busy || preview.question_count === 0}>Start processing</button>
          <button className="btn" onClick={cancel} disabled={busy}>Cancel</button>
        </div>
      </div>
    </>
  );
}
