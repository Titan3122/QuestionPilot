import { useRef, useState } from 'react';
import { api, uploadToS3 } from '../api.js';
import { Alert, Badge, Confirm, Empty, Field, Loading, fmtDate, useLoad } from '../components/ui.jsx';
import { validateDocument } from '../validate.js';

const CATS = ['general', 'security', 'privacy', 'infrastructure', 'legal', 'hr'];

// Screen 11 (admin): knowledge-base documents. Uploading a file with an existing name creates a new version.
export default function Documents() {
  const docs = useLoad(api.documents, [], (d) => d.items.some((x) => x.status !== 'READY' && x.status !== 'FAILED'));
  const [file, setFile] = useState(null);
  const [category, setCategory] = useState('general');
  const [fileError, setFileError] = useState('');
  const [error, setError] = useState('');
  const [ok, setOk] = useState('');
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState(null);
  const [del, setDel] = useState(null);
  const input = useRef();

  async function upload(e) {
    e.preventDefault();
    const msg = validateDocument(file);
    setFileError(msg); setOk('');
    if (msg) return;
    setBusy(true); setError('');
    try {
      const u = await api.documentUploadUrl({ filename: file.name, size: file.size, category });
      await uploadToS3(u, file);
      setOk(`${file.name} uploaded as version ${u.version}. It is being indexed and will be ready in a minute.`);
      setFile(null); input.current.value = '';
      docs.reload();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  async function show(d) {
    setError('');
    try { setDetail(await api.document(d.doc_id)); } catch (e) { setError(e.message); }
  }

  return (
    <>
      <h2>Documents</h2>
      <form className="card" onSubmit={upload} noValidate>
        <h3>Upload a document</h3>
        <Alert>{error}</Alert><Alert kind="ok">{ok}</Alert>
        <div className="cols2">
          <Field label="File (PDF, DOCX, TXT or MD, up to 20 MB)" error={fileError} hint="Uploading a file with the same name adds a new version and flags answers that relied on the old one.">
            <input ref={input} type="file" accept=".pdf,.docx,.txt,.md" onChange={(e) => { setFile(e.target.files[0] || null); setFileError(''); }} />
          </Field>
          <Field label="Category"><select value={category} onChange={(e) => setCategory(e.target.value)}>{CATS.map((c) => <option key={c}>{c}</option>)}</select></Field>
        </div>
        <button className="btn primary" style={{ marginTop: 14 }} disabled={busy}>{busy ? 'Uploading...' : 'Upload'}</button>
      </form>
      <div className="card">
        {docs.loading ? <Loading /> : docs.data?.items.length === 0 ? <Empty>No documents yet. Upload your policies to build the knowledge base.</Empty> : (
          <table>
            <thead><tr><th>Document</th><th>Category</th><th>Version</th><th>Status</th><th>Chunks</th><th>Updated</th><th /></tr></thead>
            <tbody>{docs.data?.items.map((d) => (
              <tr key={d.doc_id}>
                <td><a href="#detail" onClick={(e) => { e.preventDefault(); show(d); }}>{d.filename}</a></td>
                <td>{d.category}</td><td>v{d.current_version}</td><td><Badge value={d.status} /></td><td>{d.chunk_count}</td><td>{fmtDate(d.updated_at)}</td>
                <td><button className="btn small danger" onClick={() => setDel(d)}>Delete</button></td>
              </tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {detail && (
        <div className="card">
          <div className="row spread"><h3>{detail.filename}: version history</h3><button className="btn small" onClick={() => setDetail(null)}>Close</button></div>
          <table><thead><tr><th>Version</th><th>Status</th><th>Chunks</th><th>Uploaded by</th><th>Date</th></tr></thead>
            <tbody>{(detail.versions || []).map((v) => (
              <tr key={v.version}><td>v{v.version}</td><td><Badge value={v.status} /></td><td>{v.chunk_count}</td><td>{v.uploaded_by}</td><td>{fmtDate(v.created_at)}{v.error && <div className="field-error">{v.error}</div>}</td></tr>
            ))}</tbody></table>
        </div>
      )}
      {del && (
        <Confirm title="Delete document?" danger confirmLabel="Delete" onCancel={() => setDel(null)}
          onConfirm={async () => { try { await api.deleteDocument(del.doc_id); setDel(null); docs.reload(); } catch (e) { setError(e.message); setDel(null); } }}>
          All versions of {del.filename} are removed. Library answers that relied on it are flagged as outdated for review.
        </Confirm>
      )}
    </>
  );
}
