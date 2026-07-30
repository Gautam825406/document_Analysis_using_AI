import { useCallback, useMemo, useRef, useState } from "react";
import { analyze, uploadDocument } from "./api";

const TABS = [
  ["summary", "Summary", "sparkles"], ["chat", "Ask AI", "message"],
  ["keywords", "Keywords", "hash"], ["faqs", "FAQs", "help"],
  ["entities", "Entities", "entity"],
];

function Icon({ name, size = 20 }) {
  const paths = {
    logo: <><path d="M6 3h9l4 4v14H6z"/><path d="M15 3v5h5M9 13h7M9 17h5"/><path d="m3 8 2-2"/></>,
    upload: <><path d="M12 16V4m0 0L7 9m5-5 5 5"/><path d="M5 14v5h14v-5"/></>,
    file: <><path d="M6 2h8l4 4v16H6z"/><path d="M14 2v5h5M9 13h6M9 17h4"/></>,
    sparkles: <><path d="m12 3 1.2 3.8L17 8l-3.8 1.2L12 13l-1.2-3.8L7 8l3.8-1.2z"/><path d="m18.5 14 .7 2.3 2.3.7-2.3.7-.7 2.3-.7-2.3-2.3-.7 2.3-.7zM5 14l.7 2.3L8 17l-2.3.7L5 20l-.7-2.3L2 17l2.3-.7z"/></>,
    message: <path d="M4 5h16v12H8l-4 4z"/>,
    hash: <><path d="M10 3 8 21M16 3l-2 18M4 9h16M3 15h16"/></>,
    help: <><circle cx="12" cy="12" r="9"/><path d="M9.6 9a2.5 2.5 0 1 1 3.4 2.3c-1 .5-1 1.2-1 2.2M12 17.5v.1"/></>,
    entity: <><circle cx="12" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="18" r="3"/><path d="M12 9v3M8 16l4-4 4 4"/></>,
    arrow: <path d="m9 18 6-6-6-6"/>,
    send: <><path d="m3 11 18-8-8 18-2-8z"/><path d="m11 13 10-10"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    close: <><path d="m6 6 12 12M18 6 6 18"/></>,
    book: <><path d="M4 5a3 3 0 0 1 3-3h13v17H7a3 3 0 0 0-3 3z"/><path d="M4 5v17"/></>,
    refresh: <><path d="M20 11a8 8 0 1 0-2 5"/><path d="M20 5v6h-6"/></>,
  };
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function EmptyState({ icon, title, text, action, actionText }) {
  return <div className="empty-state">
    <div className="empty-icon"><Icon name={icon} size={28} /></div>
    <h3>{title}</h3><p>{text}</p>
    {action && <button className="primary-btn" onClick={action}><Icon name="sparkles" size={17} />{actionText}<Icon name="arrow" size={16} /></button>}
  </div>;
}

function Loading({ text }) {
  return <div className="loading"><span className="loader" /><span>{text}</span></div>;
}

export default function App() {
  const inputRef = useRef(null);
  const [document, setDocument] = useState(null);
  const [activeTab, setActiveTab] = useState("summary");
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [results, setResults] = useState({});
  const [loading, setLoading] = useState("");
  const [question, setQuestion] = useState("");
  const [chat, setChat] = useState([]);
  const [openFaq, setOpenFaq] = useState(0);

  const runUpload = useCallback(async (file) => {
    setError("");
    if (!file || (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf"))) {
      setError("Please choose a PDF document."); return;
    }
    if (file.size > 20 * 1024 * 1024) {
      setError("This file is larger than the 20 MB upload limit."); return;
    }
    setUploading(true);
    try {
      const data = await uploadDocument(file);
      setDocument(data); setResults({}); setChat([]); setActiveTab("summary");
    } catch (err) { setError(err.message); }
    finally { setUploading(false); }
  }, []);

  const runAnalysis = async (kind, extra = {}) => {
    if (!document) return null;
    setError(""); setLoading(kind);
    try {
      const data = await analyze(kind, document.doc_id, extra);
      setResults((current) => ({ ...current, [kind]: data }));
      return data;
    } catch (err) {
      setError(err.message);
      if (err.status === 404) setDocument(null);
      return null;
    } finally { setLoading(""); }
  };

  const askQuestion = async (event) => {
    event.preventDefault();
    const prompt = question.trim();
    if (!prompt || loading) return;
    setQuestion(""); setChat((items) => [...items, { role: "user", text: prompt }]);
    const data = await runAnalysis("ask", { question: prompt });
    setChat((items) => [...items, data
      ? { role: "assistant", text: data.answer, sources: data.sources }
      : { role: "assistant", text: "I couldn't answer that question. Please try again.", error: true }]);
  };

  const entityGroups = useMemo(() => (results.entities?.entities || []).reduce((groups, item) => {
    (groups[item.type] ||= []).push(item.text); return groups;
  }, {}), [results.entities]);

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#" aria-label="Documind home"><span className="brand-mark"><Icon name="logo" size={25} /></span><span>documind</span></a>
      <span className="tagline">GPT-powered document intelligence</span>
      <span className="made-with">Read less · understand more</span>
    </header>

    <main>
      {!document ? <section className="landing">
        <div className="eyebrow"><span /><Icon name="sparkles" size={15} /> Your documents, understood</div>
        <h1>Turn dense documents into<br /><em>clear answers.</em></h1>
        <p className="hero-copy">Upload a PDF and let AI surface the summary, key ideas, entities, and answers you need — in seconds.</p>
        <div className={`dropzone ${dragging ? "dragging" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); runUpload(e.dataTransfer.files[0]); }}
          onClick={() => !uploading && inputRef.current?.click()} role="button" tabIndex="0"
          onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}>
          <input ref={inputRef} type="file" accept=".pdf,application/pdf" hidden onChange={(e) => runUpload(e.target.files[0])} />
          {uploading ? <Loading text="Reading and indexing your document…" /> : <>
            <div className="upload-icon"><Icon name="upload" size={27} /></div>
            <h2>Drop your PDF here</h2><p>or <span>browse from your computer</span></p>
            <small>PDF only · Maximum 20 MB</small>
          </>}
        </div>
        {error && <Alert text={error} close={() => setError("")} />}
        <div className="trust-row"><span><Icon name="check" size={15} /> Secure processing</span><i /><span><Icon name="check" size={15} /> No files stored</span><i /><span><Icon name="check" size={15} /> Source-grounded answers</span></div>
      </section> : <section className="workspace">
        <aside className="document-panel">
          <p className="section-label">Your document</p>
          <div className="document-card"><div className="pdf-icon"><Icon name="file" size={25} /></div>
            <div><strong title={document.filename}>{document.filename}</strong><span>PDF document</span></div>
            <button className="icon-btn" onClick={() => { setDocument(null); setError(""); }} aria-label="Remove document"><Icon name="close" size={17} /></button>
          </div>
          <div className="stats"><div><strong>{document.num_pages}</strong><span>Pages</span></div><div><strong>{document.num_chunks}</strong><span>Sections</span></div><div><strong>{Math.max(1, Math.round(document.char_count / 1000))}k</strong><span>Characters</span></div></div>
          <button className="replace-btn" onClick={() => inputRef.current?.click()}><Icon name="refresh" size={16} /> Replace document</button>
          <input ref={inputRef} type="file" accept=".pdf,application/pdf" hidden onChange={(e) => runUpload(e.target.files[0])} />
          <div className="privacy-note"><Icon name="book" size={18} /><p><strong>Private by design</strong><br />Your document lives only in this session.</p></div>
        </aside>

        <div className="analysis-panel">
          <div className="workspace-heading"><div><p className="section-label">Document workspace</p><h2>What would you like to know?</h2></div><span className="ready"><i /> Ready to analyze</span></div>
          <nav className="tabs" aria-label="Analysis tools">{TABS.map(([key, label, icon]) => <button key={key} className={activeTab === key ? "active" : ""} onClick={() => setActiveTab(key)}><Icon name={icon} size={18} />{label}</button>)}</nav>
          {error && <Alert text={error} close={() => setError("")} inline />}
          <div className="result-area">
            {activeTab === "summary" && (loading === "summary" ? <Loading text="Creating a clear, concise summary…" /> : results.summary
              ? <article className="prose"><ResultTitle icon="sparkles" eyebrow="AI-generated overview" title="Document summary"><button onClick={() => runAnalysis("summary")}><Icon name="refresh" size={15} /> Regenerate</button></ResultTitle><p>{results.summary.summary}</p></article>
              : <EmptyState icon="sparkles" title="Get the big picture" text="Create a clear overview of the key arguments, findings, and conclusions in this document." action={() => runAnalysis("summary")} actionText="Generate summary" />)}

            {activeTab === "chat" && <div className="chat-panel">
              {!chat.length && <EmptyState icon="message" title="Ask your document anything" text="Answers are grounded in the document and include the exact source sections used." />}
              <div className="messages">{chat.map((item, index) => <div className={`message ${item.role}`} key={index}><span className="avatar">{item.role === "user" ? "You" : <Icon name="sparkles" size={17} />}</span><div><p>{item.text}</p>{item.sources?.length > 0 && <details><summary><Icon name="book" size={15} /> {item.sources.length} sources</summary>{item.sources.map((source) => <div className="source" key={source.chunk_id}><strong>Page {source.page}</strong><span>{Math.round(source.score * 100)}% match</span><p>{source.text}</p></div>)}</details>}</div></div>)}</div>
              {loading === "ask" && <Loading text="Searching the document…" />}
              <form className="ask-form" onSubmit={askQuestion}><input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a question about this document…" aria-label="Question" /><button disabled={!question.trim() || !!loading}><Icon name="send" size={18} /></button></form>
            </div>}

            {activeTab === "keywords" && (loading === "keywords" ? <Loading text="Finding the most important ideas…" /> : results.keywords
              ? <div className="collection"><ResultTitle icon="hash" eyebrow="Core concepts" title="Key topics" /><div className="keyword-cloud">{results.keywords.keywords.map((item, i) => <span key={item} className={i < 3 ? "featured" : ""}>{item}</span>)}</div></div>
              : <EmptyState icon="hash" title="Find the key ideas" text="Extract the most important concepts and topics without reading every page." action={() => runAnalysis("keywords")} actionText="Extract keywords" />)}

            {activeTab === "faqs" && (loading === "faqs" ? <Loading text="Turning insights into useful questions…" /> : results.faqs
              ? <div className="collection"><ResultTitle icon="help" eyebrow="Quick understanding" title="Frequently asked questions" /><div className="faq-list">{results.faqs.faqs.map((item, i) => <button className={`faq ${openFaq === i ? "open" : ""}`} onClick={() => setOpenFaq(openFaq === i ? -1 : i)} key={item.question}><span>{String(i + 1).padStart(2, "0")}</span><div><strong>{item.question}</strong>{openFaq === i && <p>{item.answer}</p>}</div><b>+</b></button>)}</div></div>
              : <EmptyState icon="help" title="Anticipate the questions" text="Generate useful questions and clear answers from the document's most important content." action={() => runAnalysis("faqs")} actionText="Generate FAQs" />)}

            {activeTab === "entities" && (loading === "entities" ? <Loading text="Identifying people, places, and organizations…" /> : results.entities
              ? <div className="collection"><ResultTitle icon="entity" eyebrow="Named information" title="Entities in this document" /><div className="entity-grid">{Object.entries(entityGroups).map(([type, items]) => <div className="entity-group" key={type}><span>{type}</span>{items.map((item, index) => <p key={`${item}-${index}`}>{item}</p>)}</div>)}</div></div>
              : <EmptyState icon="entity" title="Map the named entities" text="Identify people, organizations, locations, dates, and other concrete references." action={() => runAnalysis("entities")} actionText="Extract entities" />)}
          </div>
        </div>
      </section>}
    </main>
    <footer><span>Documind</span><p>Powered by OpenAI · Read less. Understand more.</p></footer>
  </div>;
}

function Alert({ text, close, inline = false }) {
  return <div className={`alert ${inline ? "inline" : ""}`} role="alert"><span>!</span>{text}<button onClick={close}><Icon name="close" size={15} /></button></div>;
}

function ResultTitle({ icon, eyebrow, title, children }) {
  return <div className="result-title"><span><Icon name={icon} /></span><div><p>{eyebrow}</p><h3>{title}</h3></div>{children}</div>;
}
